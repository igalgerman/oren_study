'''Red CI at the merge step (#4912 split, #6763): one CI fix round per PR head and check results, and the text of a giveup after the resolve rounds.
runner.py re-exports every name here (`from runner_redmerge import *`); runner's names are read through _R() at call time (test_runner_split.py checks it).
Tests: test_6763_red_merge_resume.py, test_journal_complete.py.'''
import json, sys

import atomic_io

def _R(): return sys.modules['runner']

__all__ = ['RedMergeAlreadyRun', 'red_merge_snapshot', 'red_merge_file', 'merge_red_state', 'red_resume_gate', 'red_integrate', 'red_resolve_prep', 'red_waiting', 'giveup_text']


class RedMergeAlreadyRun(Exception):
    '''The same PR head and check results already got their CI fix round.'''


def red_merge_snapshot(pr, log):
    '''Read the head and its gating checks together, without the PR snapshot cache.'''
    R = _R()
    repo = R.cur_repo()
    fields = ['state', 'isDraft', 'baseRefName', 'headRefOid', 'headRefName', 'statusCheckRollup', 'labels']
    rc, out = R.pr_rest.view(pr, repo, fields, lambda c: R.gh(*c[1:], log=log))
    if rc:
        raise R.GateUnreadable(f'PR #{pr}: cannot read head and checks: {out}')
    pj = json.loads(out)
    if R.precheck.held(pj): R.hold_pr(pr, log)      # #6838: before the red check: a held PR gets no CI fix round
    if not pj.get('headRefOid'):
        raise R.GateUnreadable(f'PR #{pr}: the read holds no head commit')
    checks = [
        check for check in R.merge_rules.latest_checks(R.gate_checks(pj.get('statusCheckRollup'), repo))
        if check.get('workflowName') != R.merge_rules.OWN_WORKFLOW
    ]
    results = sorted(
        (check.get('workflowName') or '', check.get('name') or check.get('context') or '',
         check.get('status') or '', check.get('conclusion') or check.get('state') or '')
        for check in checks
    )
    key = json.dumps([repo, pr, pj['headRefOid'], results])
    return pj, R.merge_rules.red_checks(checks), key


def red_merge_file(pr):
    return _R().RUNS / f'red-merge-{_R().cur_repo().replace('/', '.')}-{pr}.json'


def merge_red_state(pr, log):
    path = red_merge_file(pr)
    previous = path.read_text(encoding='utf-8') if path.exists() else ''
    pj, red, key = red_merge_snapshot(pr, log)
    if red and previous == key:
        raise RedMergeAlreadyRun(f'PR #{pr} head {pj['headRefOid'][:7]} already had a fix round for these check results')
    if previous:
        path.unlink(missing_ok=True)
    return pj, red, key


def red_resume_gate(n, pr, step, red0, sha0, log):
    '''A resume at merge whose red results already had their fix round: keep the resume point and wait.'''
    if not red_merge_file(pr).exists(): return
    try: _R().merge_red_state(pr, log)
    except (RedMergeAlreadyRun, _R().GateUnreadable):
        _R().set_resume(n, step, red0, sha0)
        raise


def red_integrate(n, pr, log, sha, kind, merge):
    '''integrate(): a red reviewed head goes to the CI fix round before any merge try, else merge() -> (rc, out).'''
    R = _R()
    kind.pop('red_start', None)
    kind.pop('red_key', None)
    if R.CFG.get('ci_merge', True) and sha:
        if why := R.not_here(): raise R.GateUnreadable(why)
        try:
            pj, red, key = R.merge_red_state(pr, log)
        except R.GateUnreadable:
            if red_merge_file(pr).exists(): raise
        else:
            if (red and pj['headRefOid'] == sha and pj.get('state') == 'OPEN'
                    and not pj.get('isDraft') and pj.get('baseRefName') == R.BRANCH):
                kind.update(ci=True, rc=6, red_start=(pj, key))
                try: import journal_events; journal_events.on_ci(R.RUNS, n, 6)      # #2895: this round skips merge_round, which reports the others
                except Exception: pass
                return 6, 'CI RED\n' + '\n'.join(red)
    rc, out = merge()
    if rc == 6:
        # CI can also turn red during the merge wait, after main was updated.
        try:
            _, red, key = R.merge_red_state(pr, log)
        except R.GateUnreadable:
            pass
        else:
            if red and set(red) == set(R.conflict_files(out)):
                kind['red_key'] = key
    return rc, out


def red_resolve_prep(n, pr, wt, log, where, kind, fixed):
    '''Before a resolve run. -> None: the red results changed, merge again with no run. Else the text to put before the prompt ('' mostly).'''
    R = _R()
    merge_first = ''
    red_key = kind.pop('red_key', '')
    if red_start := kind.get('red_start'):
        pj, red_key = red_start
        _, _, current = R.merge_red_state(pr, log)
        if current != red_key: return None
        if not R.disable_auto(pr, log):
            raise R.GateUnreadable(f'PR #{pr}: waiting for auto-merge to be disarmed')
        R.queue_merge_hold(pr, pj['headRefOid'], n)
        br = pj['headRefName']
        rc, out, new = R.mech_update(pr, br, log, **R.urgent_kw(n))
        if not rc and out.startswith('held:'):
            raise R.GateUnreadable(out)
        if rc and rc != 2:
            raise R.Blocked(R.integrate_failure(rc, out))
        if new and where == 'local':
            if R.run(['git', 'merge', '--ff-only', new], cwd=wt, log=log)[0]:
                raise R.Blocked(f'PR #{pr}: could not fast-forward the fix worktree to {new[:7]}')
        if rc == 2:
            conflicts = ', '.join(R.conflict_files(out)) or 'see merge output'
            merge_first = (f'After checking out the PR branch, fetch and merge {R.REMOTE}/{R.BRANCH} '
                           f'and resolve the conflicts ({conflicts}) before fixing CI. ')
    if red_key:
        atomic_io.write_text(red_merge_file(pr), red_key)
    if kind['ci']:
        fixed[0] = True
    return merge_first


def red_waiting(n, base0, resumed, fixed, e):
    _R().settle_waiting(n, base0, resumed, fixed, 'red merge')
    _R().set_labels(n, remove=['in-progress'])
    return f'WAITING: {e}'


def giveup_text(rc, files):
    '''Pure (#931): -> (kind, issue comment) of a giveup after the resolve rounds. Only rc 2 is a merge conflict; rc 6 lists CI check names (not files), rc 5 is a push failure.'''
    fl = ', '.join(files) or '(see log)'
    if rc == 6: return 'CI red', f'Runner: CI red after 2 fix rounds (not a merge conflict). Failing checks: {fl}'
    if rc == 5: return 'push failed', 'Runner: the push or the CI wait failed after 2 rounds (not a merge conflict); see the run log.'
    return 'merge conflicts', f'Runner: merge conflicts not resolved after 2 rounds. Conflicting files: {fl}'

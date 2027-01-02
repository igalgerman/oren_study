"""#636 The only way an orchestrator agent merges a PR by hand. It refuses a draft, a PR labelled blocked / no-automerge /
owner-merge, and a PR whose issue is owner-gated with its gate CLOSED (owner_q.py gate #n) - the same guard as the runner.
A ready PR is squash-merged directly with its head pinned, after checking main CI (#5651); while main's tests run, up to `merge_group_max` PRs that share no file with the untested commits merge too (#6540).
#6813: the runner's own merges first ask merge_group.join: 2 to 4 ready PRs of one repo are tested together once and merge together. A merge by hand (this command) is always alone.
Usage: python tools/runner/merge.py <pr>
#2972 `merge.py --sweep` (.github/workflows/merge.yml, every 15 minutes and after a VERDICT: FIX): disarms existing auto-merge requests (#5651).
It needs no live runner. The runner on the PC does the merging.
Exit: 0 merged / swept, 1 not ready (REFUSED line, no merge), 2 bad usage, 3 an armed PR was refused and its auto-merge could not be taken off.
"""
import json, re, shutil, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gate_backoff, merge_rules, placement, precheck, review_cut, reviewed_head, tester, trust, usage_monitor
import merge_rules as MR

def _R():
    """The runner, read at call time: a name the tests patch on runner (R.gh = fake) and a reloaded runner reach this code. Never a top-level `import runner`:
    runner.py imports this module, and the watchdog's reload order (watchdog.dep_order) would then load runner.py with the old merge.py."""
    if "runner" not in sys.modules: import runner
    return sys.modules["runner"]

# #5713: the merge gate, moved unchanged from runner.py; runner.py re-exports these names (`from merge import *`) and may not define or change one of them (test_approver.py).
__all__ = ['head_modified', '_marker_ranges', 'BUILT_FILES', 'head_moved', 'merge_conflict', 'auto_refused_clean', 'pr_field', 'merge_refusal', 'merge_ok_hint', 'merge_ok_labels', 'pr_issues',
           'gate_status', 'gate_refusal', '_gate', 'GATE', '_gate_approved', 'GATE_APPROVED', 'unreadable_gate', '_split_guards', '_merge_ok_state', 'MERGE_OK', '_standing_state', 'STANDING',
           'TIER_R_PATHS', 'tier_r_path', 'RE_CAP_LINE', 'caps_only_patch', 'tier_r_files', 'effective_labels', 'with_patches', '_handoff_pr', '_issue_labels', 'ISSUE_LABELS', 'FILES_LIST_MAX',
           '_approver_files_read', '_approver_files', '_approver_mark', '_approver_refused', '_approver_lost', '_approver_why_file', '_approver_rcarry', '_approver_rcarry_of',
           'approver_not_started_why', '_approver_note', '_approver_code', '_trusted', '_CARRY_MISS', '_head_codes', 'approver_head_rejected_why', '_pr_comments', '_head_rejected',
           '_approver_carried', '_approver_reject_carried', '_approver_ok', 'APPROVER_OK', 'APPROVER_UNREADABLE', '_auto_ok', 'AUTO_OK', 'unreadable_cause', 'owner_question_open_or_answered',
           'merge_block', '_merge_block', 'checks_green', 'merge_ok_post_if_green', 'SWEEP_CARDS_PER_PASS', '_SWEEP_LOOKED', 'merge_ok_sweep', '_pr_git', 'skip_model_run', '_approver_ask',
           'APPROVER_ASK', 'approver_cap_wait', 'APPROVER_CAP', '_approver_first_kind', 'APPROVER_FIRST', 'MERGE_OK_POST', '_approver_notice', 'APPROVER_NOTICE', '_owner_gate_note', 'OWNER_GATE_NOTE', 'guard_wait_line', 'MergeOkUpdated', 'review_level',
           'record_review', '_review_ok', 'REVIEW_OK', '_approved_for', 'approver_done', 'model_gate_cleared', 'merged_head', 'merged_by_kind', '_MO', 'APPROVER_WHY_HE', 'approver_why',
           '_approver_stuck', 'APPROVER_STUCK', '_approver_retry_file', '_approver_alarmed_file', 'his_reason', 'HIS_REASON', 'owner_labelled', 'approver_retrying', 'APPROVER_AGAIN_H', 'approver_again', 'approver_silent_step', 'approver_first_stuck', '_not_started_tail',
           'CARD_STUCK', 'model_gate_wait', 'MODEL_GATE_REFUSAL', 'carry_main_moves', 'merge_ok_wait', '_merge_ok_wait', 'parse_verdict', '_on_head', 'head_verdict', 'merge_ok_hold',
           '_behind_by', 'BEHIND_BY', 'main_moved_while_held', '_mark_refused', 'held_main_only_rule', '_held_main_only', 'HELD_MAIN_ONLY', 'MAIN_RED', '_main_red_safe', 'red_releases',
           'held_follows', 'held_merge_ok', 'GateUnreadable', 'MergeOkWaiting', 'GATE_CHECK', 'gate_checks', 'disable_auto', 'mech_update', 'HeldRed', 'held_red',
           'merge_round', 'ci_integrate', '_ci_integrate']

PR_FIELDS = "number,state,isDraft,mergeable,headRefOid,commits,comments,files,statusCheckRollup,autoMergeRequest"

def alarm(text, pr=None, gh=None):
    """#2972: a failed disarm is an alarm to the orchestrator (alerts.py); in the workflow it is also printed. Never raises.
    #3093: a GitHub Actions runner has no `hc` and no runner state, so alerts.py reaches no one there. In the workflow the alarm is also a PR comment (REST, the job's
    pull-requests: write), once per distinct text, which the orchestrator's PR scan reads; the run itself stays green."""
    print(f"ALARM: {text}")
    try:
        import alerts; alerts.raise_alarm("AUTO-MERGE-DISARM", "", text)
    except Exception: pass
    if pr and __import__("os").environ.get("GITHUB_ACTIONS"):
        try:
            import hashlib
            gh = gh or _R().gh
            mark = "<!-- disarm-alarm:" + hashlib.sha1(text.encode()).hexdigest()[:12] + " -->"
            path = f"repos/{{owner}}/{{repo}}/issues/{pr}/comments"
            rc, out = gh("api", path, "--jq", ".[].body")
            if rc == 0 and mark in (out or ""): return
            gh("api", "-X", "POST", path, "-f", f"body=ALARM AUTO-MERGE-DISARM (merge workflow): {text}\n{mark}")
        except Exception: pass

GENERATED = ("oren2/index.html", "oren2/cf/public/index.html")     # #3809: built copies, rebuilt by every game PR from the sources: a shared build output alone is no shared change (game-tree-ok: only path names compared, nothing is read)

def main_changed_files(since, gh, repo=None):
    """#3809: {path} changed by the commits on main made since `since` (ISO time); None when GitHub could not be read."""
    repo = repo or _R().cur_repo()
    rc, out = gh("api", f"repos/{repo}/commits?sha={_R().BRANCH}&since={since}&per_page=30", "--jq", "[.[].sha]")
    try: shas = json.loads(out) if rc == 0 else None
    except (ValueError, TypeError): shas = None
    if not isinstance(shas, list): return None
    files = set()
    for sha in shas:
        rc, out = gh("api", f"repos/{repo}/commits/{sha}", "--jq", "[.files[].filename]")
        try: fl = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): fl = None
        if not isinstance(fl, list): return None
        files |= set(fl)
    return files

def stale_ci_refusal(p, gh, repo=None):
    """#3809: '' | why. main changed one of the PR's files AFTER the PR's CI started: that CI never saw both changes together (two PRs on the same file, each green alone, broke main).
    A head with main merged in has a newer CI and passes. No shared file, no CI start time or an unreadable main = '' (nothing else is loosened)."""
    since = MR.ci_started((p or {}).get("statusCheckRollup"))
    mine = {f.get("path") for f in (p or {}).get("files") or [] if f.get("path")} - set(GENERATED)
    if not since or not mine: return ""
    changed = main_changed_files(since, gh, repo)
    shared = sorted(mine & (changed or set()))
    if not shared: return ""
    return (f"main changed {', '.join(shared[:3])}{f' (+{len(shared) - 3} more)' if len(shared) > 3 else ''} after this PR's CI started ({since}); "
            f"merge main into the branch so CI runs again on both changes")

class StaleCI(Exception):
    """Main changed a PR file after the current CI started."""


def pr_stale_ci(pr, gh, repo=None):
    """Read the current PR's files and CI before a merge or an arming. A PR that is no longer open is never stale: main's newest change may be its own."""
    with _R().ghcache.merge_reads(), _R().ghcache.live_prs():
        rc, out = gh("pr", "view", str(pr), "--json", "state,files,statusCheckRollup")
        try: p = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): p = None
        if not isinstance(p, dict) or p.get("state") in ("MERGED", "CLOSED"): return ""
        return stale_ci_refusal(p, gh, repo)


def group_refusal(gh, repo, cand, before):
    """#6813: '' | why a PR may not merge on the test of its group's candidate, read live: the candidate `cand` is not green with everything, or main's tree is not `before`, the one the
    candidate had just before this PR (so CI saw exactly this PR on exactly this main)."""
    import main_red, merge_group
    if main_red.commit_state(main_red.read_head(gh, repo, cand)) != "green": return f"the merge-group candidate {cand[:7]} is not green"
    tip = merge_group._commit(repo, _R().BRANCH)
    return "" if tip and before and tip["tree"] == before else "main is not the tree the merge-group candidate tested this PR on"

def group_merge(pr, gh, *, sha, repo, cand, before):
    """#6813: the squash merge of one PR of a tested group (only merge_group._land calls it). Its guard takes the place of the stale-CI check: the candidate's run is newer and saw the changes together."""
    if why := group_refusal(gh, repo, cand, before):
        raise StaleCI(why)
    body = f"Tested together with the other PRs of its group.\n\n{__import__('merge_group').MARK}{cand}"
    return gh("pr", "merge", str(pr), "--squash", "--body", body, "--match-head-commit", sha)

def checked_merge(pr, gh, *, auto=False, sha=None, repo=None):
    """The command boundary for squash merges and auto-merge arming."""
    if why := pr_stale_ci(pr, gh, repo):
        raise StaleCI(why)
    flags = ["--auto"] if auto else []
    pin = ["--match-head-commit", sha] if sha else []
    return gh("pr", "merge", str(pr), *flags, "--squash", *pin)


def is_armed(p): return bool((p or {}).get("autoMergeRequest"))

def disarm(pr, gh):
    """#2972: take GitHub's auto-merge off. -> '' (done) | None (retry next pass) | the error text."""
    rc, out = gh("pr", "merge", str(pr), "--disable-auto")
    if rc == 0: return ""
    return MR.disarm_error(pr, gh, (out or "").strip() or f"gh pr merge --disable-auto failed (exit {rc})")   # #3806: a cancelled call or a finished PR is no alarm

def refuse(pr, line, gh, armed=None):
    """#2972: a guard refused PR `pr`: if its auto-merge is armed (armed=None: read it) take it off, so GitHub cannot merge a head the guard refused on an old arming.
    -> (rc, line): 1 for a refusal, with the disarm outcome if attempted, or 3 + an ALARM when the disarm failed."""
    if "the tests are not green" in line: return 1, line               # pending / red checks are GitHub's own wait for an armed PR, not a guard refusal
    if armed is None:
        rc, out = gh("pr", "view", str(pr), "--json", "autoMergeRequest")
        try: armed = is_armed(json.loads(out)) if rc == 0 else True      # unreadable: try the disarm anyway (harmless when not armed)
        except (ValueError, TypeError): armed = True
    if not armed: return 1, line
    err = disarm(pr, gh)
    if err is None: return 1, f"{line} (auto-merge disarm will retry on the next pass)"
    if not err: return 1, f"{line} (auto-merge was armed: disarmed)"
    import alerts; alarm(alerts.disarm_failed_text(pr, err), pr, gh)
    return 3, f"{line} ALARM: disarm failed: {err[:200]}"

GROUP_MAX = 2      # #6540 (owner order): at most this many PRs merge on top of a main whose tests still run; config `merge_group_max` can only lower it
# #6540: a PR with one of these waits for a green main: CI, the game, deploy and database changes, and the code that merges, approves or guards (with approver's own lists in group_waits)
RE_GROUP_WAITS = re.compile(r"^(\.github/|oren2/|tools/split/)|(^|/)migrations/|\.sql$|deploy|wrangler|merge|approv|guard|main_red|runner_ci|_gate\.py$", re.I)

def group_waits(files, patches):
    """Pure (#6540): the paths of a PR's file rows (approver.file_list) that must wait for a green main, a rename by both names."""
    import approver
    names = lambda f: [x.replace("\\", "/") for x in (f.get("path"), f.get("previous")) if x]
    return sorted({p for f in files for p in names(f) if RE_GROUP_WAITS.search(p) or p.startswith(TIER_R_PATHS) or approver.owner_path(p) or approver.merge_system_path(p)}
                  | {approver.CONFIG_FILE for f in files if approver.config_change(f, patches)})

def group_shared(commits, mine):
    """Pure (#6540): the paths both the PR and an untested commit of main change; the generated copies never count (#3809)."""
    return sorted((set(mine) - set(GENERATED)) & set().union(*(c["files"] for c in commits)))

def main_group_hold(gh, pr, sha, repo):
    """#6540: main's tests still run. '' = PR `pr` may merge on top of the untested commits, else why it waits. Every doubt waits: an untested commit that is red or unknown, no green commit right
    below them, an unreadable file list, a PR head that is not green or not `sha`."""
    import main_red
    try: limit = min(GROUP_MAX, int(_R().CFG.get("merge_group_max") or 0))
    except (TypeError, ValueError): limit = 0
    if limit <= 0 or not pr or not sha: return "waiting for green main"
    files, patches, _state = _R()._approver_files_read(pr)
    if not files: return "waiting for green main (the PR's files could not be read)"
    if slow := group_waits(files, patches): return f"waiting for green main ({', '.join(slow[:3])}: never merged on an untested main)"
    rc, out = gh("pr", "view", str(pr), "--json", "headRefOid,statusCheckRollup")
    try: p = json.loads(out) if rc == 0 else {}
    except (ValueError, TypeError): p = {}
    if not isinstance(p, dict) or p.get("headRefOid") != sha or not MR.green(p): return "waiting for green main (the PR's own checks are not green on this head)"
    commits, whole = main_red.untested(gh, repo, _R().BRANCH, limit)
    if any(c["state"] == "red" for c in commits): return "a commit since the last green main is red; waiting for green main"
    if not commits or any(c["state"] not in ("pending", "replaced") or c["files"] is None for c in commits): return "waiting for green main (a commit since the last green main could not be judged)"
    if len(commits) > limit: return f"waiting for green main ({limit} PRs already merged on an untested main)"
    if not whole or commits[0]["state"] != "pending": return "waiting for green main (the last green commit was not found)"
    shared = group_shared(commits, [x for f in files for x in (f["path"], f.get("previous")) if x])
    return f"waiting for green main (it shares {', '.join(shared[:3])} with a commit still being tested)" if shared else ""

def main_lock(pr):
    """#6540: the look at main and the merge are one step: two merges at the same moment would each count without the other. All lanes, runner and watchdog, on the machine that merges.
    #6813: one lock per main: the game repo and this one never wait for each other."""
    R = _R()
    return R.FileLock("main-merge-game" if R.repos.GAME and R.cur_repo() == R.repos.GAME else "main-merge", wait=True, note=f"PR #{pr} merge", every=1)

def main_merge_hold(gh, issues, repo=None, pr=None, sha=None):
    """Hold merges until the current main passes CI, except for a dedicated repair and (#6540) for a PR `pr` (reviewed head `sha`) that main_group_hold lets in while main's tests run."""
    import main_red
    from doublework import red_p0

    R = _R()
    repo = repo or R.cur_repo()
    if repo not in (R.REPO, R.repos.GAME):
        return ""  # Other registered projects can use different CI workflows.
    with R.ghcache.live_prs(), R.ghcache.merge_reads():
        try:
            head = main_red.read_head(gh, repo, R.BRANCH)
        except (ValueError, TypeError, AttributeError):
            head = None
        status, _, _ = main_red.classify(head)
        if status == "green":
            return ""
        linked = list(dict.fromkeys(issues))
        if len(linked) == 1 and red_p0(R.ISSUE_LABELS(linked[0])):
            return ""
        why = main_group_hold(gh, pr, sha, repo) if status == "pending" else "waiting for green main"
    return why and f"main CI is {status}; {why}"


def merge_pr(pr, gh=None, block=None, sha=None):
    """Return (rc, line) for a direct, head-pinned squash merge."""
    gh = gh or _R().gh
    if why := _R().not_here(): return 1, f"REFUSED: PR #{pr}: {why}"      # #5323: before refuse(): the auto-merge may be armed by the machine that holds the merges
    if block and (why := block(pr)):          # injected guard: refuse before any gh call
        return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh)
    sha = sha or _R().pr_field(gh("pr", "view", pr, "--json", "headRefOid")[1], "headRefOid")   # #904: merge exactly the head the gate was checked for
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        return 1, f"REFUSED: PR #{pr}: cannot read the head commit"
    why = "" if block else _R().merge_block(pr, sha=sha)
    if why:
        return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh)
    if not block:                                              # #6041: hand merges need the verdict and tester result for the pinned head
        with _R().ghcache.live_prs(), _R().ghcache.merge_reads():
            rc, out = gh("pr", "view", str(pr), "--json", PR_FIELDS)
            try: reviewed = json.loads(out) if rc == 0 else None
            except (ValueError, TypeError): reviewed = None
            if not isinstance(reviewed, dict) or not reviewed.get("headRefOid"):
                return refuse(pr, f"REFUSED: PR #{pr}: cannot read the PR for review checks", gh)
            if reviewed["headRefOid"] != sha:
                return refuse(pr, f"REFUSED: PR #{pr}: head changed since it was pinned", gh)
            drc, diff = gh("pr", "diff", str(pr))
            why = MR.review_refusal(reviewed, diff if drc == 0 else "")
        if why and not why.startswith("the tests are not green"):
            return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh)
    if not block:                                              # #3809
        rc_, o = gh("pr", "view", str(pr), "--json", "autoMergeRequest,body,files,statusCheckRollup")
        try: pv = json.loads(o) if rc_ == 0 else {}
        except (ValueError, TypeError): pv = {}
        if not isinstance(pv, dict):
            pv = {}
        why = stale_ci_refusal(pv, gh)
        if why: return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh)
        if is_armed(pv):
            if err := disarm(pr, gh):
                import alerts
                alarm(alerts.disarm_failed_text(pr, err), pr, gh)
                return 3, f"REFUSED: PR #{pr}: auto-merge disarm failed: {err[:200]}"
        issues = _R().pr_issues(pv.get("body"))
    try:
        with main_lock(pr):
            if not block:
                _R().queue_merge_hold(pr, sha)
            if not block and (why := main_merge_hold(gh, issues, pr=pr, sha=sha)):
                armed = False if "autoMergeRequest" in pv else None
                return refuse(pr, f"REFUSED: PR #{pr}: {why}", gh, armed=armed)
            rc, out = checked_merge(pr, gh, sha=sha)
    except (StaleCI, GateUnreadable) as e:
        return refuse(pr, f"REFUSED: PR #{pr}: {e}", gh)
    if rc == 0:
        if not block: _R().OWNER_GATE_NOTE(pr, sha, issues)
        return 0, f"PR #{pr}: merged (squash)"
    return 1, out.strip() or f"gh pr merge failed (exit {rc})"

def armed_for_head(p):
    """Pure (#5314): did the factory's own bot arm auto-merge after the newest commit of the PR (so the runner's guard judged this head, not an older one)? Armed by hand, anything missing, or a commit list that
    may be cut (100) = False. Limit: a commit made before the arming and pushed after it looks the same; it still needs its own review PASS."""
    cs, am = p.get("commits") or [], p.get("autoMergeRequest") or {}
    at = am.get("enabledAt") or ""
    return bool(at) and trust.is_bot({"author": am.get("enabledBy") or {}}) and 0 < len(cs) < 100 and all(c.get("committedDate") and c["committedDate"] <= at for c in cs)

def sweep_armed(gh=None):
    """#2972, the mechanism that needs no live runner pass: merge.yml looks at every OPEN PR whose auto-merge is armed and applies the guard to its
    CURRENT head (draft, no review PASS / tester PASS for this head, Tier R label without the merge-OK, owner gate, stale CI: merge_rules.review_refusal + runner.merge_block + stale_ci_refusal). A refused head is
    disarmed. #5651: also disarm otherwise eligible PRs, since GitHub's auto-merge can bypass the live main CI check.
    #5694: it judges only what a GitHub runner can read. The review log is on the runner's machine, so "was it an Opus review" is not asked here (no_log=True): the runner's guard asks it at every merge.
    #5314: an owner gate that cannot be read says nothing about the PR: it does not supply a refusal reason for one the factory's bot armed for this very head (armed_for_head). A Tier R PR stays strict.
    -> (0, [lines]); a failed disarm is a ::warning:: line + an alarm, never rc 3 (#3093)."""
    gh = gh or _R().gh
    rc, out = gh("pr", "list", "--state", "open", "--limit", "100", "--json", "number")
    try: rows = json.loads(out) if rc == 0 else []
    except ValueError: rows = []
    lines = []
    for r in rows:
        pr = str(r.get("number"))
        rc, o = gh("pr", "view", pr, "--json", PR_FIELDS + ",labels,body,headRefName")
        try: p = json.loads(o) if rc == 0 else {}
        except ValueError: p = {}
        if not isinstance(p, dict) or not is_armed(p) or (p.get("state") or "OPEN").upper() != "OPEN": continue
        sha = p.get("headRefOid") or ""
        drc, diff = gh("pr", "diff", pr)
        why = MR.review_refusal(p, diff if drc == 0 else "")
        if why.startswith("the tests are not green"): why = ""      # pending / red checks: GitHub's own wait
        if not why:
            why = _R().merge_block(pr, sha=sha, no_log=True)
            if why.startswith("cannot read the owner gate of #") and armed_for_head(p): why = ""      # #5314: the last rule of merge_block; a Tier R PR's own card reads "of PR #"
        why = why or stale_ci_refusal(p, gh)     # #3809: preserve the specific reason for stale CI
        why = why or "auto-merge cannot check main CI at merge time (#5651)"
        rc2, line = refuse(pr, f"PR #{pr}: armed auto-merge refused for head {sha[:7]}: {why}", gh, True)
        if rc2 == 3: line = f"::warning::{line}"      # #3093: the alarm (alerts.py) already reached the orchestrator; the run stays green, no main-red P0 for a refusal that broke no code
        lines.append(line)
    return 0, lines

def main(argv):
    if argv == ["--sweep"]:                # #2972: only the disarm sweep (the workflow runs it with the job's own token, no App key needed)
        rc, lines = sweep_armed()
        for l in lines: print(l)
        return rc
    if len(argv) != 1 or not argv[0].lstrip("#").isdigit():
        print(__doc__); return 2
    rc, line = merge_pr(argv[0].lstrip("#"))
    print(line)
    return rc

# ==== the merge gate (#5713, from runner.py) ====
# Which PR may merge and when: labels, the owner's merge-OK, the Opus approver, the review PASS of a head, the holds, the CI integrate and every merge / arm / disarm call.

def head_modified(text):
    """Pure (#344): a failed `gh pr merge --match-head-commit` because the PR head moved after the review."""
    return "head branch was modified" in (text or "").lower()

def _marker_ranges(text):
    """(start, end) 1-based line ranges of the <<<<<<< ... >>>>>>> conflict regions in a file."""
    out, start = [], None
    for i, l in enumerate(text.splitlines(), 1):
        if l.startswith("<<<<<<<"): start = i
        elif l.startswith(">>>>>>>") and start: out.append((start, i)); start = None
    return out

BUILT_FILES = ("oren2/index.html", "oren2/cf/public/index.html")   # #3009: a rebuild of these alone is no new code

def head_moved(git, reviewed, head, main_ref):
    """Pure decision over git(args) -> (rc, stdout) (#344): how did the PR head move after the reviewed sha?
    'same' | 'main' (only merges of main, or a commit that only rebuilds BUILT_FILES; a merge's own edits only inside its conflict regions) | 'code' (anything else: re-review)."""
    if head == reviewed: return "same"
    if git(["merge-base", "--is-ancestor", reviewed, head])[0]: return "code"       # history rewritten (force-push)
    rc, out = git(["rev-list", "--parents", head, "^" + reviewed, "^" + main_ref])  # the commits the lane got, without main's own
    if rc: return "code"
    for line in out.split("\n"):
        if not line.strip(): continue
        m, *parents = line.split()
        if len(parents) < 2:                                                       # a normal commit = new code, unless it only rebuilds the built files (#3009)
            rc, files = git(["diff-tree", "--no-commit-id", "--name-only", "-r", m])
            if rc or not files.strip() or any(x not in BUILT_FILES for x in files.split()): return "code"
            continue
        if any(git(["merge-base", "--is-ancestor", p, main_ref])[0] for p in parents[1:]): return "code"   # merged something that is not main
        rc, mt = git(["merge-tree", "--write-tree", "--name-only", parents[0], *parents[1:]])
        if rc not in (0, 1) or not mt.strip(): return "code"
        auto, *rest = mt.split("\n")
        conflicted = set(x for x in rest[:rest.index("")] if x) if "" in rest else set(x for x in rest if x)
        rc, changed = git(["diff", "--name-only", auto.strip(), m])
        if rc: return "code"
        for f in [x for x in changed.split("\n") if x]:
            if f not in conflicted: return "code"                                  # an edit in a file git merged by itself
            regions = _marker_ranges(git(["show", f"{auto.strip()}:{f}"])[1])
            rc, d = git(["diff", "-U0", auto.strip(), m, "--", f])
            for h in re.findall(r"^@@ -(\d+)(?:,(\d+))? ", d, re.M):
                a, b = int(h[0]), int(h[1] or 1)
                lo, hi = (a, a) if b == 0 else (a, a + b - 1)
                if not any(s <= lo and hi <= e for s, e in regions): return "code"   # a hunk outside the conflict markers
    return "main"

def merge_conflict(text):
    """Pure (#160): does a failed `gh pr merge` output mean 'main moved, PR now conflicts'?"""
    t = (text or "").lower()
    return "conflict" in t or "not mergeable" in t or "cannot be cleanly created" in t

def auto_refused_clean(text):
    """Pure (#185): GitHub refuses `gh pr merge --auto` for a PR that is already green and clean ('clean status') -> merge directly."""
    return "clean status" in (text or "").lower()

def pr_field(js, name):
    """Pure (#911): one field of a `gh pr view --json <name>` answer (parsed here, so no -q and the cache can answer); '' when unreadable."""
    try: v = json.loads(js or "{}").get(name)
    except (ValueError, AttributeError): return ""
    return v.strip() if isinstance(v, str) else ""

def merge_refusal(js, allow_owner=False):
    """Pure (#185): `gh pr view --json isDraft,labels` -> why the runner must not merge it ('' = fine).
    #904: allow_owner = the owner's merge-OK for this head is open: the Tier R labels (no-automerge / owner-merge) no longer refuse."""
    try: d = json.loads(js or "{}")
    except ValueError: return "cannot read PR draft/labels state"
    if d.get("isCrossRepository"): return "PR comes from a fork: the runner never merges it (#5883)"
    if d.get("isDraft"): return "PR is a draft"
    bad = [l.get("name") for l in d.get("labels") or [] if l.get("name") in ("no-automerge", "blocked", "owner-merge") and not (allow_owner and l.get("name") in ("no-automerge", "owner-merge"))]   # #636: owner-merge too
    return "PR has label " + bad[0] if bad else ""

def merge_ok_hint(why):
    import merge_ok; return merge_ok.refusal_hint(why)

def merge_ok_labels(labels):
    import merge_ok; return merge_ok.owner_labels(labels)

def pr_issues(body):
    """Pure (#636): the issues a PR body names with Fixes/Closes/Resolves/Refs/Part of #n (#3060) (a batch PR names several), in order."""
    return [int(x) for x in re.findall(r"(?i)\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?|refs?|part\s+of)\s*:?\s+(?:#|" + re.escape(_R().REPO) + r"#)(\d+)", body or "")]   # #843: also `Fixes: #n` and the full ref

def gate_status(body, check, pr=None, head=None):
    """Pure (#636): check(n) -> none|open|closed|error (owner_q.merge_state). (n, status) of the first owner-gated issue of the PR whose gate is not none/open (#5314: a closed one before an unreadable one), else None."""
    read = lambda n: (n, check(n) if pr is None else check(n, pr, head))     # #3520: the approver gate needs the PR and head
    bad = [r for r in map(read, _R().pr_issues(body)) if r[1] not in ("none", "open")]
    return next((r for r in bad if r[1] == "closed"), bad[0] if bad else None)

def gate_refusal(body, check, pr=None, head=None):
    """Pure (#636): '' = fine; else the refusal of gate_status."""
    s = _R().gate_status(body, check, pr, head)
    return _R().gate_message(*s) if s else ""

def _gate(n):
    import owner_q; return owner_q.merge_gate(n)
GATE = _gate          # tests swap in a fake
def _gate_approved(n, pr=None, head=None):
    import owner_q; return owner_q.merge_gate(n, approver_ok=True, pr=pr, head=head)   # #3520
GATE_APPROVED = _gate_approved          # tests swap in a fake

def unreadable_gate(why):
    """Pure (#908): True when merge_block's refusal only means 'the gate could not be read' (never a reason to BLOCK)."""
    return why.startswith(("cannot read the owner gate", "cannot read PR", "cannot read the PR", placement.REFUSED))   # #932: also the PR labels/body/commits reads (rate limit or timeout)

def _split_guards():
    sys.path.insert(0, str(_R().HERE.parent / "split"))
    import guards; return guards

def _merge_ok_state(pr, head, issues):
    import merge_ok; return merge_ok.gate_state(pr, head, issues)
MERGE_OK = _merge_ok_state          # tests swap in a fake (#904)
def _standing_state(pr, head, issues):
    import merge_ok; return merge_ok.standing_state(pr, head, issues)
STANDING = _standing_state          # tests swap in a fake (#4523)

# #1945 ONE exception: a .github/workflows/*.yml diff that only changes timeout-minutes / retry-attempt caps (numbers; no other line, step, secret, trigger or permission) is not Tier R (caps_only_patch); it still needs the review PASS.
# #1390: paths that make a PR Tier R (owner-merge) with no label at all: the merge gate, the owner questions, the workflows, secrets
TIER_R_PATHS = (".github/workflows/", "tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/owner_q.py", "tools/runner/qwin.py",
                "tools/runner/ghauth.py", "tools/split/guards.py",
                "tools/runner/trust.py", "tools/runner/console_mirror.py", "tools/console/console_part.js")

def tier_r_path(path):
    """Pure (#1390): True for a merge-gate / owner-question / workflow / money or secrets path (#5299: the Opus approver decides it) and for the owner's fixed list (approver.owner_path: his card)."""
    p = (path or "").replace("\\", "/")
    import approver         # #2644 / #3295: stable release, hardware, outward sends, the cutover, owner scripts, privacy files and FLOW.md are labelled so the Opus approver decides them first
    return p.startswith(TIER_R_PATHS) or "secret" in p.lower() or approver.owner_path(p) or approver.moved_path(p)

# #1945: the ONE exception to the workflow Tier R path: a patch whose every changed line is a timeout-minutes / retry cap with a number
RE_CAP_LINE = re.compile(r"^\s*(timeout-minutes|max[-_]attempts|retries|retry[-_]count|attempts)\s*:\s*\d+\s*(#.*)?$", re.I)

def caps_only_patch(patch):
    """Pure (#1945): True when `patch` (a workflow's diff text) changes ONLY timeout-minutes values and retry/attempt caps (numbers) and has at
    least one such change. Any other changed line, or a missing / empty patch -> False (stays Tier R)."""
    if not patch: return False
    add, rem = [], []
    for l in patch.splitlines():
        if l[:1] in "+-" and l[:3] not in ("+++", "---"):
            m = RE_CAP_LINE.match(l[1:])
            if not m: return False
            (add if l[0] == "+" else rem).append(m.group(1).lower())
    return bool(add) and all(add.count(k) >= rem.count(k) for k in set(rem))   # a cap may be changed or added, never only removed

def tier_r_files(files, patches=None):
    """Pure (#1945): True when any file is a Tier R path, except a workflow file whose patch is caps-only AND every file of the PR is a workflow (patches = {path: patch}).
    #5713: config.toml only when its patch may change an approval, trust, merge, cap or money setting (no patch = it may)."""
    import approver
    patches = patches or {}
    paths = [(f.get("path", "") or "").replace("\\", "/") for f in files or []]
    if any(paths) and approver.needs_owner([f for f in files if f.get("path")], (), patches): return True      # #6493: whatever the approval rule gives to the owner is labelled, one list
    only_wf = bool(paths) and all(p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml")) for p in paths)   # a file outside the workflows: no exception
    for p in paths:
        if not tier_r_path(p): continue
        if only_wf and "secret" not in p.lower() and caps_only_patch(patches.get(p)): continue
        if p == approver.CONFIG_FILE and not approver.config_sensitive(patches.get(p)): continue      # #5713
        return True
    return False

def effective_labels(d, issue_labels, log=None):
    """Pure (#1390): the labels the merge guard judges = the PR's own + the Tier R labels (and keep-owner, #2837) of its issues + `owner-merge` for a Tier R path.
    `issue_labels(n)` -> list of names, or None when unreadable. -> (labels as {name:} dicts, '' | why it cannot be judged)."""
    labels = list(d.get("labels") or [])
    have = {l.get("name") for l in labels}
    def add(name):
        if name not in have: have.add(name); labels.append({"name": name})
    for n in _R().pr_issues(d.get("body")):
        names = issue_labels(n)
        if names is None: return labels, f"cannot read the PR issue labels of #{n}"
        for nm in names:
            if nm in ("no-automerge", "owner-merge", "keep-owner", _R()._MO.TASK_GATE): add(nm)     # #2837, #5299: keep-owner = the issue asks for a careful look before the merge; #6529: the task's own gate
    if have & {"keep-owner", _R()._MO.TASK_GATE}: add("owner-merge")     # #2837: keep-owner (the PR's or its issue's) never takes the no-card route; #5299: the Opus approver decides it (kind owner-label), not an owner card
    if _R().tier_r_files(d.get("files"), d.get("patches")): add("owner-merge")      # #1945: d["patches"] = {path: patch}, set by with_patches
    return labels, ""

def with_patches(pr, d, log=None):
    """#1945: when every file of the PR is a workflow, read the file patches so a caps-only diff can be told apart; #5713: also when config.toml is one of
    them (config_sensitive). A failed read leaves d without patches (-> still Tier R)."""
    import approver
    fs = d.get("files") or []
    if fs and all(f.get("path", "").startswith(".github/workflows/") for f in fs) or any(f.get("path") == approver.CONFIG_FILE for f in fs):
        try: d["patches"] = _R()._approver_files(pr, log)[1]
        except (ValueError, AttributeError, TypeError, KeyError): pass
    return d

def _handoff_pr(pr, d, log=None):
    """#3064: the nightly handoff PR (no issue, so no approver can start) skips the Opus gate; merge_rules.handoff_only is the whole rule. Never raises."""
    import merge_rules
    try:
        ref = d.get("headRefName") or ""
        if not ref.startswith("nightly/handoff-"): return False
        files, pt = _R()._approver_files(pr, log)
        return merge_rules.handoff_only(files, ref, pt)
    except Exception: return False

def _issue_labels(n, log=None):
    """The label names of issue n, plus merge_ok.TASK_GATE when its text gates the merge on the owner's answer (#6529); None = unreadable."""
    try:
        i = json.loads(_R().gh("issue", "view", str(n), "--json", "labels,body", log=log)[1] or "")
        return _R()._MO.label_names({**i, "labels": i["labels"]})
    except (ValueError, KeyError, TypeError, AttributeError): return None
ISSUE_LABELS = _issue_labels          # tests swap in a fake (#1390)

FILES_LIST_MAX = 3000  # GitHub lists at most 3000 files of a PR

def _approver_files_read(pr, log=None):
    """#1607, #4242: ALL files of the PR (paged, renames with their old path) + their patches + the state of the read: state 'ok', 'cut' (GitHub itself lists fewer files than the PR changed: more than 3000)
    or 'failed' (a gh read failed or the count differs: transient). Files None unless 'ok'. No read is repeated inside a pass (the watchdog's gh budget counts calls,
    test_watchdog_gh_budget.py): a 'failed' read is the caller's to try again on the next pass, and no owner card is made from it (merge_ok.card_info)."""
    import approver
    rc, out = _R().run(["gh", "api", f"repos/{_R().cur_repo()}/pulls/{pr}"], log=log)
    if rc: return None, {}, "failed"
    try: total, raw = json.loads(out).get("changed_files"), []
    except (ValueError, AttributeError): return None, {}, "failed"
    for page in range(1, 31):                                   # GitHub lists at most 3000 files
        rc, out = _R().run(["gh", "api", f"repos/{_R().cur_repo()}/pulls/{pr}/files?per_page={approver.PAGE}&page={page}"], log=log)
        try: js = json.loads(out) if rc == 0 else None
        except ValueError: js = None
        if not isinstance(js, list): return None, {}, "failed"
        raw += js
        if len(js) < approver.PAGE: break
    pt = {f.get("filename"): f.get("patch") for f in raw if isinstance(f, dict)}
    files = approver.file_list(raw, total)
    if files is not None: return files, pt, "ok"
    cut = isinstance(total, int) and not isinstance(total, bool) and total > FILES_LIST_MAX and len(raw) >= FILES_LIST_MAX
    return None, {}, "cut" if cut else "failed"

def _approver_files(pr, log=None):
    """#1607: ALL files of the PR + their patches. Files None (-> the owner decides) when a read fails or the count differs from the PR's changed_files."""
    files, pt, _state = _R()._approver_files_read(pr, log)
    return files, pt

def _approver_mark(pr, head, issues):
    """#1607: .runs/<n>/approver_<sha12> holds the one-time code of the approver run THIS runner started for this head (never on GitHub)."""
    return _R()._resume_file(issues[0] if issues else pr, f"approver_{(head or '')[:12]}")

def _approver_refused(pr, head, issues):
    """#4004: .runs/<n>/approver_refused_<sha12> exists when the run cap refused the approver start for this head."""
    return _R()._resume_file(issues[0] if issues else pr, f"approver_refused_{(head or '')[:12]}")

def _approver_lost(pr, head, issues):
    """#4391: .runs/<n>/approver_lost_<sha12>: the code of an approver whose start call REPORTED a failure (it may still have started): an approval carrying it still counts."""
    return _R()._resume_file(issues[0] if issues else pr, f"approver_lost_{(head or '')[:12]}")

def _approver_why_file(pr, head, issues):
    """#4631: .runs/<n>/approver_why_<sha12>: the plain reason the approver was NOT started for this head (kept even when no log file is given)."""
    return _R()._resume_file(issues[0] if issues else pr, f"approver_why_{(head or '')[:12]}")

def _approver_rcarry(pr, head, issues):
    """#4962: .runs/<n>/approver_rcarry_<sha12> holds the older head whose OWNER-ONLY approver REJECT stands for this head too (only main moved since): no new approver run."""
    return _R()._resume_file(issues[0] if issues else pr, f"approver_rcarry_{(head or '')[:12]}")

def _approver_rcarry_of(pr, head, issues):
    """#4962: the older head whose REJECT carries to `head` ('' = none). Never raises."""
    try:
        t = _approver_rcarry(pr, head, issues).read_text(encoding="utf-8").strip()
        return t if re.fullmatch(r"[0-9a-f]{40}", t) else ""
    except OSError: return ""

def approver_not_started_why(pr, head, issues):
    try: return _approver_why_file(pr, head, issues).read_text(encoding="utf-8").strip()
    except Exception: return ""

def _approver_note(pr, head, issues, log, text):
    """#4631: remember + log (and the runner log when the caller has none) why the approver start did not happen."""
    try:
        f = _approver_why_file(pr, head, issues); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text[:300], encoding="utf-8")
    except Exception: pass
    if log: _R().log_to(log, f"[runner] #4631: PR #{pr} head {(head or '')[:7]}: approver not started: {text[:200]}")
    else: _R().log_line(f"#4631: PR #{pr} head {(head or '')[:7]}: approver not started: {text[:200]}")

def _approver_code(pr, head, issues):
    try: return _R()._approver_mark(pr, head, issues).read_text(encoding="utf-8").strip()
    except OSError: return ""

def _trusted(c): return bool(_R().trust.only([c]))

_CARRY_MISS = {}          # (pr, head) -> time of the last carry check that found nothing (10 min, so a held head does not fetch on every pass)

def _head_codes(pr, head, issues):
    """#4871: the one-time codes of the approver runs of exactly this head (approver_<sha12>, approver_lost_<sha12>), [] when none."""
    out = [_R()._approver_code(pr, head, issues)]
    try: out.append(_approver_lost(pr, head, issues).read_text(encoding="utf-8").strip())
    except OSError: pass
    return [c for c in out if c]

def approver_head_rejected_why(pr, head, issues, cs=None):
    """#4871: the refusal text when this runner's approver run REJECTED exactly this head ('' otherwise; never raises). Names the rejecting head."""
    import approver
    try:
        own = _R()._head_codes(pr, head, issues)
        if not own: return f"the Opus approver rejected this change on head {old[:7]} and only main moved since (#4962)" if (old := _approver_rcarry_of(pr, head, issues)) else ""
        rej = _head_rejected(pr, head, own, cs)
        if rej is None:      # #4870: same fail-closed rule as _approver_carried: a REJECT that cannot be ruled out blocks
            return f"cannot read PR approver comments: they could not be read, a REJECT of head {head[:7]} cannot be ruled out (#4870/#5559)"      # 'cannot read PR' = unreadable_gate: retried
        if rej is True:
            return f"the Opus approver rejected head {head[:7]}: an older head's approver APPROVE does not carry to it (#4871)"
    except Exception: pass
    return ""

def _pr_comments(pr, log=None):
    """#4870: the PR's comments, or None when the read failed (rc != 0, empty or not JSON): a failed read is never 'no comments'."""
    try:
        rc, out = _R().gh("pr", "view", str(pr), "--json", "comments", log=log)[:2]
        if rc or not (out or "").strip(): return None
        cs = json.loads(out).get("comments")
        return cs if isinstance(cs, list) else None
    except Exception: return None

def _head_rejected(pr, head, own, cs=None, log=None):
    """#4871/#4870, one shared check: True when this runner's approver run (codes `own`) REJECTED exactly this head, None when the comments cannot be read, else False."""
    import approver
    if cs is None: cs = _R()._pr_comments(pr, log)
    if cs is None: return None
    return any(approver.approval_state(pr, head, cs, c, _R()._trusted) == "rejected" for c in own)

def _approver_carried(pr, head, issues, cs=None, log=None):
    """#4806 (owner, 19 Dec: answer 4 of #4788): the older head whose Opus approver APPROVE carries to `head`, or ''. It carries when only main moved since that head
    (mechsync.only_main_moved: the PR's own diff is unchanged; CI still runs on the new head), like merge_ok.carry (#1784) does for the owner's yes. Only this runner's own
    approver codes (.runs/<n>/approver_<sha12>, approver_lost_<sha12>) count. A carry is remembered (approver_carry_<sha12>) and logged once in review_log.jsonl
    (kind approver_carry). Never raises (any doubt = '')."""
    import approver, mechsync, review_log
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", head or ""): return ""
        if _approver_rcarry_of(pr, head, issues): return ""      # #4962: a carried REJECT beats any older head's APPROVE (as an own REJECT does, #4871)
        mark = _R()._approver_mark(pr, head, issues)
        done = mark.with_name(f"approver_carry_{head[:12]}")
        own = _R()._head_codes(pr, head, issues)
        if own:      # #4871: the approver ran on THIS head: its REJECT beats any older APPROVE (also a carry remembered before it)
            rej = _head_rejected(pr, head, own, cs, log)
            if rej is None: return ""      # #4870: the comments read failed: the REJECT cannot be ruled out, so no carry (fail closed)
            if rej:
                msg = f"#4871: PR #{pr}: the approver REJECTED head {head[:7]}: an older head's APPROVE does not carry to it"
                _R().log_to(log, "[runner] " + msg) if log else _R().log_line(msg)
                return ""
        if done.exists(): return done.read_text(encoding="utf-8").strip()
        codes = [f.read_text(encoding="utf-8").strip() for f in sorted(mark.parent.glob("approver_*"))
                 if re.fullmatch(r"approver_(lost_)?[0-9a-f]{12}", f.name) and not f.name.endswith(head[:12])]
        codes = [c for c in codes if c]
        if not codes: return ""
        if cs is None: cs = _R()._pr_comments(pr, log)
        if cs is None: return ""      # #4870: one read path; a failed read carries nothing
        miss_at, miss_comments = _CARRY_MISS.get((pr, head), (0, None))
        if _R().time.time() - miss_at < 600 and cs == miss_comments: return ""
        git = []
        def same(old, new):
            if not git: git.append(_R()._pr_git(pr, log))
            return mechsync.only_main_moved(git[0], old, new, f"{_R().REMOTE}/{_R().BRANCH}")
        old = approver.carried_from(pr, head, cs, codes, same, _R()._trusted)
        if not old: _CARRY_MISS[(pr, head)] = (_R().time.time(), cs); return ""
        done.write_text(old, encoding="utf-8")
        review_log.approver_carry(pr, old, head, _R().RUNS)
        msg = f"#4806: PR #{pr} head {head[:7]}: only main moved since approved head {old[:7]}: the approver's APPROVE carries (no new approver run)"
        _R().log_to(log, "[runner] " + msg) if log else _R().log_line(msg)
        return old
    except Exception: return ""

def _approver_reject_carried(pr, head, issues, cs=None, log=None):
    """#4962: the older head whose owner-card approver REJECT (#5299: severity.owner_card) carries to `head` ('' = none): only main moved since it (mechsync.only_main_moved: the PR's own diff is
    unchanged), so the owner decides the same diff and a new Opus run would only say the same again. Remembered (approver_rcarry_<sha12>) and logged once in
    review_log.jsonl (kind approver_reject_carry). Only this runner's own approver codes count. Never raises (any doubt = '': the approver runs as before)."""
    import approver, mechsync, review_log
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", head or ""): return ""
        done = _approver_rcarry_of(pr, head, issues)
        if done: return done
        mark = _R()._approver_mark(pr, head, issues)
        codes = [c for c in (f.read_text(encoding="utf-8").strip() for f in sorted(mark.parent.glob("approver_*"))
                 if re.fullmatch(r"approver_(lost_)?[0-9a-f]{12}", f.name) and not f.name.endswith(head[:12])) if c]
        if not codes: return ""
        if cs is None: cs = _R()._pr_comments(pr, log)
        if cs is None: return ""
        miss_at, miss_comments = _CARRY_MISS.get(("r", pr, head), (0, None))
        if _R().time.time() - miss_at < 600 and cs == miss_comments: return ""
        git = []
        def same(old, new):
            if not git: git.append(_R()._pr_git(pr, log))
            return mechsync.only_main_moved(git[0], old, new, f"{_R().REMOTE}/{_R().BRANCH}")
        old = approver.rejected_from(pr, head, cs, codes, same, _R()._trusted)
        if not old: _CARRY_MISS[("r", pr, head)] = (_R().time.time(), cs); return ""
        f = _approver_rcarry(pr, head, issues); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(old, encoding="utf-8")
        review_log.approver_reject_carry(pr, old, head, _R().RUNS)
        msg = f"#4962: PR #{pr} head {head[:7]}: only main moved since head {old[:7]}, whose approver REJECT (a real secret or paid limit) stands: no new approver run, the owner card says so"
        _R().log_to(log, "[runner] " + msg) if log else _R().log_line(msg)
        return old
    except Exception: return ""

def _approver_ok(pr, head, d):
    """#1607: True when tools/runner/approver.py lets an agent approval stand for this head (no owner-only reason, approved for EXACTLY this
    head by the approver run this runner started: its one-time code). No started run, a cut file list or an owner reason -> False (the owner decides).
    #4988: 'cut' = GitHub lists fewer files than the PR changed because it has more than 3000 (-> False); a file count that differs from
    changed_files below that, or any failed gh read, is a FAILED read (-> None, retried), never 'cut' (_approver_files_read).
    #4983: None (falsy: still no merge) when a GitHub read of a started run failed (file list or comments): merge_block then says 'cannot read', so the
    merge gap retries the head on its next pass instead of a 'PR has label owner-merge' refusal (PR #4972 waited an hour on one failed read)."""
    import approver
    try:
        issues = _R().pr_issues(d.get("body"))
        code = _R()._approver_code(pr, head, issues)
        if not code:
            try: code = _approver_lost(pr, head, issues).read_text(encoding="utf-8").strip()      # #4391: the start reported a failure but the session may have run
            except OSError: code = ""
        if not code and not _R()._approver_carried(pr, head, issues): return False
        files, pt, fst = _R()._approver_files_read(pr)
        if fst == "failed": return None      # #4983: a transient read failure is no 'no'
        if files is None: return False
        cs = _R()._pr_comments(pr)
        if cs is None: return None      # #4870: an unreadable comments list never lets an approval (or a carry) stand; #4983: unreadable, retry
        if code and approver.allowed(pr, head, files, d.get("labels"), pt, cs, code, _R()._trusted): return True
        return bool(_R()._approver_carried(pr, head, issues, cs)) and not approver.needs_owner(files, d.get("labels"), pt)      # #4806: an APPROVE of an older head where only main moved
    except (ValueError, AttributeError, TypeError, KeyError): return False
APPROVER_OK = _approver_ok          # tests swap in a fake (#1607)
APPROVER_UNREADABLE = "cannot read PR #%s approver check (a GitHub read failed; the next pass tries again, #4983)"      # starts with 'cannot read PR': unreadable_gate

def _auto_ok(pr, head, d):
    """#1910 (owner decision 4 Dec 2026): True when this Tier R PR needs no owner merge-OK: review PASS / PASS-NOTES for exactly this head, green CI
    and no owner reason (merge_rules.auto_merge_refusal). Any unreadable input -> False (the old owner / approver path stays)."""
    import merge_rules
    try:
        rc, js = _R().gh("pr", "view", str(pr), "--json", "number,isDraft,mergeable,headRefOid,commits,comments,files,statusCheckRollup,labels")
        p = json.loads(js) if rc == 0 else None
        drc, diff = _R().gh("pr", "diff", str(pr))
        files, pt = _R()._approver_files(pr)
        if not isinstance(p, dict) or drc or files is None or (head and p.get("headRefOid") != head): return False
        p["labels"] = d.get("labels") or p.get("labels")
        return merge_rules.auto_merge_refusal(p, diff, files, pt) == ""
    except (ValueError, AttributeError, TypeError, KeyError): return False
AUTO_OK = _auto_ok          # tests swap in a fake (#1910)

def unreadable_cause(out, rc):
    """Pure (#932, #1610): why a merge-path read gave no answer: a GitHub rate limit, a budget wait (ghcache's slow / critical guard), or the gh exit."""
    if _R().ghcache.rate_limited(out): return "GitHub rate limit"
    if "budget guard" in (out or ""): return "budget wait: " + out.strip()[:160]
    return "gh exit %s" % rc

def owner_question_open_or_answered(issues):
    """#2837: True when any issue of the PR has an owner question that gates it (owner_q.merge_state: open, closed or unreadable). The no-card rule
    then does not apply: such an answer may belong to another question (a reviewer's, a design choice), so only the merge-OK card of this head merges the PR."""
    return any(_R().GATE(n) != "none" for n in issues)

def merge_block(pr, log=None, repo=None, sha="", no_log=False):
    if why := _R().not_here(): return why      # like an unreadable gate: wait, never BLOCKED
    with _R().ghcache.merge_reads(): return _R()._merge_block(pr, log, repo, sha, no_log)     # #1610: slow mode never holds the guard's reads

def _merge_block(pr, log=None, repo=None, sha="", no_log=False):
    """#636: the one guard before any merge (runner and tools/runner/merge.py): draft, blocked / no-automerge / owner-merge, owner gate.
    #814: a GAME PR (repo=) also needs neutral commit e-mails; an INFRA PR that changes the game tree is held during the flip and
    refused after it (tools/split/guards.py). #5314: no_log=True (only the disarm sweep, never a merge) skips the Opus review rule of a PR with no Tier R label (#2644); a closed gate is not read a second time."""
    if repo and repo != _R().REPO:
        js = _R().remote.rest(_R().run, "pr", "view", pr, "--repo", repo, "--json", "isDraft,labels,isCrossRepository")[1]
        why = merge_refusal(js)
        if why: return why
        rc, out = _R().run(["gh", "api", f"repos/{repo}/pulls/{pr}/commits", "--paginate"], log=log)
        try: commits = json.loads(out) if rc == 0 else None
        except ValueError: commits = None
        return _R()._split_guards().commit_refusal(commits) if commits is not None else "cannot read the PR commits"
    rc_, js = _R().gh("pr", "view", str(pr), "--json", "isDraft,labels,body,files,headRefName,headRefOid,isCrossRepository", log=log)
    try: d = json.loads(js) if (js or "").strip() else None
    except ValueError: d = None
    if not isinstance(d, dict):                                 # #932: a rate-limited / timed-out read is not an empty PR (it would skip the label and gate checks) and never BLOCKED
        return "cannot read PR body/labels (%s)" % unreadable_cause(js, rc_)   # #1610: a budget refusal says budget wait
    if d.get("isCrossRepository"): return merge_refusal(js)      # #5883: before any other gate
    body = d.get("body") or ""
    if approver_cap_wait(pr, _R().pr_issues(body), log): return APPROVER_CAP
    eff, bad = _R().effective_labels(_R().with_patches(pr, d, log), lambda n: _R().ISSUE_LABELS(n, log), log)   # #1390: the issue's no-automerge / owner-merge and Tier R paths count without a PR label
    if bad: return bad
    try: eff, his = _R().owner_labelled(pr, eff, log)           # #6493: the approval rule itself, not only the labels
    except GateUnreadable as e: return str(e)
    d["labels"] = eff; js = json.dumps(d); allow = False; by_approver = False
    if merge_ok_labels(d.get("labels")):                        # #904: Tier R: only the owner's merge-OK for THIS head lets it through
        allow, by_approver, why = _R().owner_allow(pr, sha or d.get("headRefOid") or "", d, body, his)
        if why:
            if his and not no_log and not unreadable_gate(why): _R().MERGE_OK_POST(pr, sha or d.get("headRefOid") or "", _R().pr_issues(body), "", log)      # #6493: refused = he is asked now (once per head; no_log = GitHub's sweep, which cannot read the review log)
            return why
    elif not no_log and not _handoff_pr(pr, d, log) and not _R().model_gate_cleared(pr, sha or d.get("headRefOid") or "", _R().pr_issues(body)) and _R().MERGE_OK(pr, sha or d.get("headRefOid") or "", _R().pr_issues(body)) != "open":
        return "the review was not an Opus medium+ run on this head: the Opus approver must approve it first (#2644)"
    why = merge_refusal(js, allow_owner=allow)
    if why: return merge_ok_hint(why) if merge_ok_labels(d.get("labels")) else why     # #1301: say where the owner answers
    if _R().cur_repo() == _R().REPO:                             # #6888: only a PR of THIS repo; inside `with in_repo(GAME):` the PR read above is already the game repo's own
        why = _R()._split_guards().tree_refusal([f.get("path", "") for f in d.get("files") or []], body, d.get("headRefName") or "")
        if why: return why
    head, plain = sha or d.get("headRefOid") or "", not merge_ok_labels(d.get("labels")); import owner_q as OQ      # #5428: plain = this head needs no owner OK
    if plain: OQ.carry_first(pr, head, _R().pr_issues(body))      # #5559: a session's own merge of main carries first, so the reject check and the card drop see the older head
    why = _R().stack_refusal(_R().pr_issues(body), pr=pr, sha=head) or (plain and OQ.plain_reject_why(pr, head, _R().pr_issues(body)))     # #3047: a PR stacked on a blocker's unmerged PR waits for it; #5425: not one rebuilt from main
    if why: return why
    bad = _R().head_gate(pr, head, body, body, by_approver, plain, no_log)
    return _R().gate_message(*bad, pr, head) if bad else ""

def checks_green(checks):
    """Pure (#904): read_checks() list -> True when there are checks and every one passed (or was skipped)."""
    return bool(checks) and all((c.get("bucket") or "") in ("pass", "skipping") for c in checks)

def merge_ok_post_if_green(pr, sha, issues, title="", log=None, why=None):
    """#1349: with green checks post the merge-OK question for this head (owner_q.post de-dups: once per head). Called when the wait starts
    AND on every pass while the head is held, so checks that turn green later still get their question. Never raises (a failed read = no post now, said in the log)."""
    import merge_ok
    try:
        if not checks_green(_R().read_checks(pr, log)): return False
        if not title:
            title = json.loads(_R().gh("pr", "view", str(pr), "--json", "title", log=log)[1] or "{}").get("title") or ""
        pj = json.loads(_R().gh("pr", "view", str(pr), "--json", "number,mergeable,headRefOid,commits,comments,statusCheckRollup", log=log)[1] or "{}")
        if not isinstance(pj, dict): return False
    except _R().pr_rest.ChecksUnread as e: _R().log_to(log, f"[runner] #5949: no merge-OK card now, the next pass tries again: {e}"); return False
    except (ValueError, AttributeError, TypeError): return False
    verdict = _R().pr_resume_info(pj)["verdict"] or merge_ok.log_verdict(pr, sha, _R().RUNS)      # #2943: a head that only merged main has its PASS in the review log (carry), not in a comment; never invented
    # #3015: the latest verdict of THIS head (the sweep's rule), never the last one of any head and never an invented PASS: ensure_item posts only on PASS / PASS-NOTES
    merge_ok.ensure_item(pr, issues, sha, title, verdict, _R().cur_repo(), live=lambda: merge_ok.pr_live(pr), why=why, conflicting=lambda: merge_ok.pr_conflicting(pr))   # #1389: open PR at this head, read now; #1252: one per head; #2644: why = the card's reason (None = the area)
    return True
SWEEP_CARDS_PER_PASS = 3      # #3632: PRs looked at live per sweep pass (each ~5 gh calls: files, approver state, card); the rest are looked at by the next pass
_SWEEP_LOOKED = {}            # (pr, head) -> when the sweep last looked at it (the order of the next pass)

def merge_ok_sweep(prs, post=None, issue_labels=None, first=None, limit=SWEEP_CARDS_PER_PASS, unread=None):
    """#1769: post the merge-OK card for the CURRENT head of every open Tier R PR (label no-automerge / owner-merge, own, issue or path) that is
    not a draft, not conflicting, has green checks, a review PASS (or PASS-NOTES) on exactly this head and, when its level needs one, `TEST: PASS`.
    No live lane hold is needed: a head that moved (main merged in) gets its card here. Once per head: `post` (default merge_ok.ensure_item) de-dups.
    `prs` = `gh pr list --json number,title,labels,isDraft,mergeable,headRefOid,body,statusCheckRollup,commits,comments,files`. -> the PR numbers asked.
    #5300: `unread` (a list) gets the PRs where something could not be read (issue labels, or `post` answered None): no card is not 'none is due' there."""
    import approver, merge_ok
    default = post is None
    post = post or (lambda pr, sha, issues, title, verdict: "" if merge_ok.recorded(pr, sha) else    # #1816: a head already asked is not asked or reported again (ensure_item hands back the stored card)
                    merge_ok.ensure_item(pr, issues, sha, title, verdict, _R().cur_repo(), live=lambda: merge_ok.pr_live(pr), conflicting=lambda: merge_ok.pr_conflicting(pr), why=merge_ok.owner_only_why(pr, sha, issues)))
    if default and limit is not None:       # #3897: the full sweep (not card_now's one PR) keeps the 'last looked' times of the open PRs' current heads only
        live = {(p.get("number"), p.get("headRefOid")) for p in prs or []}
        for k in [k for k in _R()._SWEEP_LOOKED if k not in live]: del _R()._SWEEP_LOOKED[k]
    cand = []
    for p in prs or []:
        if p.get("isDraft") or (p.get("mergeable") or "").upper() == "CONFLICTING": continue
        labels, bad = _R().effective_labels(p, issue_labels or _R().ISSUE_LABELS)
        if bad and unread is not None: unread.append(p["number"])
        if bad or not merge_ok.owner_labels(labels := merge_ok.sweep_labels(p, labels, _R().pr_issues(p.get("body")))): continue      # #5680: an owner-only REJECT needs no hand-set label
        if p.get("baseRefName") not in (None, "", _R().BRANCH): continue      # #3615: stacked on another open PR: no card until it is retargeted to main
        if not merge_rules.rollup_green(p.get("statusCheckRollup")): continue   # #2893: the one rule, newest run per check
        info = _R().pr_resume_info(p)
        info["verdict"] = merge_ok.gate_verdict(info.get("verdict"), gated=merge_ok.has_task_gate(labels))      # #6529: the reviewer's 'merge it?' is asked by the merge card
        if _R().resume_of(info)[0] != "merge": continue
        level = tester.effective_level(info.get("review"), "".join(f"diff --git a/{f.get('path')} b/{f.get('path')}\n" for f in p.get("files") or []))   # #2709: the one level rule
        if tester.needs_test(level) and tester.parse_result(info.get("test"))[0] != "pass": continue
        issues = _R().pr_issues(p.get("body"))
        if not issues: continue
        if default and merge_ok.recorded(p["number"], info["sha"]): continue      # #3632: asked already (a local record): no live read at all
        if any(f.get("path") == approver.CONFIG_FILE for f in p.get("files") or []):      # #5713: its patch says whether the PR is Tier R at all (read last: only a PR that is due a card)
            labels = merge_ok.sweep_labels(p, _R().effective_labels(_R().with_patches(p["number"], dict(p)), issue_labels or _R().ISSUE_LABELS)[0], issues)
            if not merge_ok.owner_labels(labels): continue
        cand.append((p, labels, info, issues))
    if default and limit is not None and len(cand) > limit:     # #3632: the live reads per PR (files, approver state, card) are limited per pass; the longest unvisited go first
        ow = lambda iss: "owner-worker" in ((issue_labels or _R().ISSUE_LABELS)(iss[0]) or [])      # #4865: an owner-task PR has no lane that asks its card: it goes first
        cand = sorted(cand, key=lambda c: (not ow(c[3]), _R()._SWEEP_LOOKED.get((c[0]["number"], c[2]["sha"]), 0), c[0]["number"]))[:limit]
    out = []
    for p, labels, info, issues in cand:
        if approver_cap_wait(p["number"], issues): continue
        _R()._SWEEP_LOOKED[(p["number"], info["sha"])] = _R().time.time()
        if (first or _R().APPROVER_FIRST)(p["number"], labels) and merge_ok.no_card_yet(_R().approver_first_stuck(p["number"], info["sha"], issues, {"labels": labels, "title": p.get("title") or ""}), p["number"], unread): continue     # #3049: the Opus approver decides first (started here for a head it never saw); a card only when it rejected, never started or never answered
        got = post(p["number"], info["sha"], issues, p.get("title") or "", info["verdict"])
        if got is None and unread is not None: unread.append(p["number"])
        if got not in (None, ""): out.append(p["number"])
    return out

def _pr_git(pr, log=None):
    """#4870: the one fetch-then-git wiring (was copied in skip_model_run, _approver_carried and _held_main_only): fetch main and the PR branch into the
    main checkout, return git(args) -> (rc, out) over it."""
    br = pr_field(_R().gh("pr", "view", str(pr), "--json", "headRefName", log=log)[1], "headRefName")
    _R().run(["git", "fetch", "-q", _R().REMOTE, _R().BRANCH] + ([br] if br else []), cwd=str(_R().MAIN_CHECKOUT), log=log)
    return lambda a: _R().run(["git", *a], cwd=str(_R().MAIN_CHECKOUT))[:2]

def skip_model_run(pr, sha, log=None, git_factory=None, opus_only=False):
    """#4611: the one question every path asks before it starts a model run for PR head `sha` (process() review, watchdog gap review, Opus approver): is this head only clean
    merges of main on an Opus-PASSed head? -> 'same-head' | 'main-merge' (the PASS row is carried, so the merge gate is satisfied) | '' (run it). git_factory = () -> git(args) -> (rc, out) (the process() review reuses its own checkout);
    else one best-effort fetch of main and the PR branch in the main checkout, made only when an older Opus PASS exists. Never raises.
    #5719: before a review (not the approver: opus_only) the posted verdict of a review started elsewhere is logged first (_log_posted) and the question is asked once more."""
    factory = git_factory or (lambda: _R()._pr_git(pr, log))
    ask = lambda: review_cut.skip_head(pr, sha, _R().RUNS, _R().CFG, factory, f"{_R().REMOTE}/{_R().BRANCH}", opus_only=opus_only)
    try: return ask() or (ask() if not opus_only and _log_posted(pr, log) else "")
    except Exception: return ""

def _log_posted(pr, log=None):
    """#5719: a review started by hand or by the watchdog is logged by the watchdog's next pass only (hand_review). A script that merged main in between made a new head
    with no logged PASS below it: a second review started (PR 6492, 23 s after the PASS). So a PR with such a start is read here, live. -> the number of verdicts logged now."""
    import hand_review
    if not any(s["pr"] == int(pr) for s in hand_review.pending(_R().RUNS)): return 0
    rc, out = _R().pr_rest.view(pr, _R().cur_repo(), ["comments", "headRefOid"], lambda c: _R().gh(*c[1:], log=log))
    d = {} if rc else json.loads(out)
    return hand_review.settle(pr, d.get("comments") or [], head_now=d.get("headRefOid") or "", runs=_R().RUNS)

APPROVER_CAP = "approver run cap reached (#6371): waiting for the inspector"

def _approver_budget(pr, issues):
    return _R().starts.approver_budget(issues[0] if issues else pr, pr, _R().cur_repo(), _R().RUNS)

def approver_cap_wait(pr, issues, log=None):
    """A cap wait stays in force across heads. Retry the inspector send until delivered."""
    if not (budget := _approver_budget(pr, issues)).get("blocked"): return False
    if budget.get("sent"): return True
    import approver, alerts
    n = issues[0] if issues else pr
    with _R().starts.approver_lock(n, _R().RUNS):
        budget = _approver_budget(pr, issues)
        if not budget.get("blocked"): return False
        if budget.get("sent"): return True
        last = next(run for run in reversed(budget["runs"]) if run["started"])
        head, code = last["head"], last["code"]
        comments = _R()._pr_comments(pr, log)
        if comments is None: return True
        reason = "no verdict"
        if approver.approval_state(pr, head, comments, code, _R()._trusted) == "rejected":
            reason = approver.reason_sentence(approver.approver_comment(code, comments, _R()._trusted)) or "rejected without a reason"
        if alerts.send_inspector_alarm(f"PR #{pr}, task #{n}: {APPROVER_CAP}. Last run: {reason}"):
            budget["sent"] = True
            _R().starts.save_approver_budget(n, pr, _R().cur_repo(), budget, _R().RUNS)
    return True

def _approver_ask(pr, sha, issues, d, log=None):
    n = issues[0] if issues else pr
    with _R().starts.approver_lock(n, _R().RUNS):
        started = _approver_ask_locked(pr, sha, issues, d, log)
    approver_cap_wait(pr, issues, log)
    return started

def _approver_ask_locked(pr, sha, issues, d, log=None):
    """#1607: start one Opus approver per head with a private one-time code, unless an equivalent head already has a verdict to carry or an approver in flight.
    Failures are logged. An approval opens the gate and retires any owner card as moot."""
    import approver
    n = issues[0] if issues else pr
    try:
        budget = _approver_budget(pr, issues)
        if budget.get("blocked"): return False
        _R()._approver_rerun(pr, sha, issues, d.get("labels") or (), log)      # #5487
        mark = _R()._approver_mark(pr, sha, issues)
        refused = _R()._approver_refused(pr, sha, issues)
        if mark.exists() or refused.exists(): return False      # once per head (no reads on later passes); #4004: a cap-refused head is not asked again
        if _R()._approver_carried(pr, sha, issues, log=log): return False     # #4806: only main moved since an approved head: its APPROVE carries, no new approver run
        if _approver_reject_carried(pr, sha, issues, log=log): return False     # #4962: only main moved since a head whose OWNER-ONLY REJECT stands: it carries, no new approver run
        if approver.lost_answered(_R(), pr, sha, issues, log): return False      # #5114: the run whose start "failed" was alive: no second run on this head
        if old := approver.pending_equivalent(_R(), pr, sha, issues, log):
            _approver_note(pr, sha, issues, log, f"only main moved since head {old[:7]}: its approver is still pending, no new approver run"); return False
        files, pt = _R()._approver_files(pr, log)
        why = approver.needs_owner(files, d.get("labels"), pt)
        if (why_ := _R().skip_model_run(pr, sha, log, opus_only=True)) and not (files is not None and (why or _R()._MO.owner_labels(d.get("labels")) or approver.approver_first(files, d.get("labels"), pt))):      # #6000: an owner-only reason is logged below, not hidden here; #4611: only main moved on an Opus-PASSed head: its PASS is carried, no approver run; #4649 / #5937: NOT for an approver-first or owner-labelled PR (a carried Opus PASS is no approver APPROVE for this head)
            _R().log_to(log, f"[runner] #4611 #{pr}: head {sha[:7]}: {why_}: no approver run, the Opus review carries")
            _approver_note(pr, sha, issues, log, f"{why_}: only main moved on an Opus-PASSed head, the Opus review carries"); return False
        if files is None: _approver_note(pr, sha, issues, log, "the file list could not be read (retried next pass)")
        mark.parent.mkdir(parents=True, exist_ok=True)
        if why:                                                 # an empty marker = this head stays with the owner (logged once)
            if files is not None: mark.write_text("", encoding="utf-8")
            _R().log_to(log, f"[runner] #1607: PR #{pr} stays with the owner: {why}"); return False
        runs = budget.setdefault("runs", [])
        uncertain = [run for run in runs if not run["started"]]
        if uncertain:
            cs = _R()._pr_comments(pr, log)
            if cs is None: return False
            # A failed start can still answer later (#4391), even after its head moved.
            for run in uncertain:
                run["started"] = approver.approval_state(pr, run["head"], cs, run["code"], _R()._trusted) != "none"
        if sum(run["started"] for run in runs) >= _R().starts.APPROVER_MAX:
            budget["blocked"] = True
            _R().starts.save_approver_budget(n, pr, _R().cur_repo(), budget, _R().RUNS)
            return False
        live = _R().head_oid_live(pr)      # #6547: read fresh right before the start: no run for a head that moved; no marker is written. An unreadable head (not a sha) starts as before
        if re.fullmatch(r"[0-9a-f]{40}", live) and live != sha:
            _approver_note(pr, sha, issues, log, f"the PR head moved to {live[:7]}"); return False
        cwd, err = _R().pr_checkout()      # #6801: the approver starts in the PR's own repo; no checkout = no run, nothing reserved
        if err:
            _R().log_to(log, f"[runner] #6801: approver for PR #{pr} not started: {err}")
            _approver_note(pr, sha, issues, log, err); return False
        code = approver.new_code(kinds := approver.approver_kinds(files, d.get("labels"), pt))
        prompt = _R().pr_prefix(n) + approver.prompt(n, pr, sha, _R().REPO, code, _R().remote.NO_MERGE, kinds, pr_repo=_R().cur_repo())
        mark.write_text(code, encoding="utf-8")
        # Reserve before launching so a runner restart cannot lose an in-flight start.
        run = {"head": sha, "code": code, "started": True}
        runs.append(run)
        _R().starts.save_approver_budget(n, pr, _R().cur_repo(), budget, _R().RUNS)
        res = _R().remote.start(n, prompt, str(cwd),     # #3049: the kind's own rule
                           name=f"approver-{pr}", model="opus", effort="medium")
        if not (started := approver.note_start(_R(), res, pr, sha, log)):      # #5114
            if res.get("limit"): runs.pop()
            else: run["started"] = False
            _R().starts.save_approver_budget(n, pr, _R().cur_repo(), budget, _R().RUNS)
            _R().log_to(log, f"[runner] #1607: approver start for PR #{pr} failed: {res.get('error', '')[:160]}")
            _approver_note(pr, sha, issues, log, f"the start was refused: {res.get('error', '')[:160] or 'no reason given'}")
            if not res.get("limit"):                            # #4391: the start may have run although it reported a failure: keep its code, say so with PR and head
                try: _approver_lost(pr, sha, issues).write_text(code, encoding="utf-8")
                except OSError: pass
                _R().log_to(log, f"[runner] #4391: PR #{pr} head {sha[:7]}: approver start reported a failure; its code stays on record, an approval of this head still counts")
            mark.unlink(missing_ok=True)                        # #4004: a start that never ran leaves no marker that counts as a working approver
            if res.get("limit"): refused.write_text(res.get("error", "")[:200], encoding="utf-8")   # the run cap refused it: the owner card below says so (a retry would be refused again)
        if started: _approver_why_file(pr, sha, issues).unlink(missing_ok=True)
        return started
    except Exception as e:
        _R().log_to(log, f"[runner] #1607: approver for PR #{pr} not started: {type(e).__name__}: {e}")
        _approver_note(pr, sha, issues, log, f"{type(e).__name__}: {e}"); return False
APPROVER_ASK = _approver_ask          # tests swap in a fake (#1607)

def _approver_first_kind(pr, labels, log=None):
    """#3049: the kind ('' = none) when this PR is no owner card only because it is one of the three approver-first kinds; #5937: 'owner-label' = a Tier R label and no owner-only reason. '' = none, None = the file list could not be read now (#4242), '' when GitHub cuts the list (the old path); '' too for a PR whose task gates it on the owner's answer (#6529: no approver decides it)."""
    import approver
    if _R()._MO.has_task_gate(labels): return ""
    try:
        files, pt, state = _R()._approver_files_read(pr, log)
        if state == "failed": return None                      # #4242: unreadable is not 'no kind': the caller tries again next pass (None is falsy like '')
        return (approver.approver_first(files, labels, pt) or ("owner-label" if _R()._MO.owner_labels(labels) and not approver.needs_owner(files, labels, pt) else "")) if files is not None else ""
    except Exception: return None
APPROVER_FIRST = _approver_first_kind          # tests swap in a fake (#3049)

MERGE_OK_POST = merge_ok_post_if_green     # tests swap in a fake (#1349)

def _approver_notice(pr, sha, log=None):
    """#1607 Acceptance 4: a PR the approver approved has merged -> ONE console notice for the owner with the approver's plain sentences
    (the Sunday round lists it as a decision he can override). Not when the owner tapped the merge-OK himself. Once per head; never raises."""
    import approver, owner_push
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", sha or "") or not any(_R().RUNS.glob(f"*/approver_{sha[:12]}")): return False   # no approver run: no read
        d = json.loads(_R().gh("pr", "view", str(pr), "--json", "body,comments,labels", log=log)[1] or "{}")
        issues, cs = _R().pr_issues(d.get("body")), d.get("comments") or []
        code = _R()._approver_code(pr, sha, issues)
        if approver.approval_state(pr, sha, cs, code, _R()._trusted) != "approved": return False
        sent = _R()._approver_mark(pr, sha, issues).with_name(f"approver_notice_{sha[:12]}")
        if sent.exists() or _R().MERGE_OK(pr, sha, issues) == "open": return False
        files, pt = _R()._approver_files(pr, log)         # #3049: a PR of a moved kind says which kind in the notice (and that he can override); read BEFORE the marker, so a failed read loses nothing
        kind = approver.approver_first(files, d.get("labels"), pt) if files is not None else ""
        sent.write_text("sent", encoding="utf-8")
        return bool(owner_push.send(approver.notice_text(pr, approver.approver_comment(code, cs, _R()._trusted), kind), silent=True))
    except Exception as e:
        _R().log_to(log, f"[runner] #1607: approver notice for PR #{pr} not sent: {type(e).__name__}: {e}"); return False
APPROVER_NOTICE = _approver_notice          # tests swap in a fake (#1607)

def _owner_gate_note(pr, sha, issues, log=None):
    """#6493: a merged PR whose gate the owner's record opened gets ONE line that names the record and its time (merge_ok.record_line). -> True when the line stands. A failed read or
    post is tried again by the daily check (owner_merge_audit.py). Never raises."""
    import merge_ok
    try:
        rec = merge_ok.gate_record(pr, sha, issues, merged=True)
        if not isinstance(rec, dict): return False
        if rec["how"] == "standing":      # it may name the task of a PR that needed no answer of his: no line then
            d = json.loads(_R().gh("pr", "view", str(pr), "--json", "labels,body,files", log=log)[1])
            if not merge_ok_labels(_R().effective_labels(_R().with_patches(pr, d, log), lambda n: _R().ISSUE_LABELS(n, log), log)[0]): return False
        cs = _R()._pr_comments(pr, log)
        if cs is None: return False
        line = merge_ok.record_line(pr, sha, rec)
        return any((c.get("body") or "").startswith("OWNER-GATE: ") for c in _R().trust.only(cs)) or not _R().gh("pr", "comment", str(pr), "--body", line, log=log)[0]
    except Exception as e:
        _R().log_to(log, f"[runner] #6493: PR #{pr}: the owner-gate line was not written: {type(e).__name__}: {e}"); return False
OWNER_GATE_NOTE = _owner_gate_note          # tests swap in a fake (#6493)

def guard_wait_line(pr, why, reset_s):
    """Pure (#932, #1610): the log line when the merge guard could not be read: a budget wait says so; the reset time only when one is known."""
    head = f"[runner] #1610: budget wait for PR #{pr}" if "budget wait" in why else f"[runner] #932: merge guard unreadable for PR #{pr}"
    return f"{head}: {why}" + (f"; GitHub limit reset in {reset_s} s" if reset_s else "")

class MergeOkUpdated(Exception):
    """#1252: a Tier R PR was updated with main (or has a conflict) BEFORE its merge-OK question: rc/out like mech_update, new = the new head ('' = none)."""
    def __init__(self, rc, out, new): super().__init__(out); self.rc, self.out, self.new = rc, out, new

def review_level(text):
    """#3902: Pure: the reviewer's own last `TEST: Tn` line ('' when it wrote none; never the T2 default of tester.parse_level)."""
    hits = [h.upper() for h in tester.LEVEL.findall(text or "")]
    return hits[-1] if hits and hits[-1] in tester.LEVELS else ""

def record_review(pr, head, plan, kind, verdict_kind, n=None, narrow=False, review=""):
    """#2644: one review_log line: the model + effort this review really ran with (plan = review_plan), for the head it judged. Never raises.
    #3902: review = the reviewer's text; its TEST level is logged so a resume at merge from the log keeps it."""
    __import__("provider_run").note_review(_R(), n, plan)      # #5061
    try:
        import review_log; review_log.record(pr, head, (plan or {}).get("model"), (plan or {}).get("effort"), kind, verdict_kind or "", _R().RUNS, tokens=_R().TOKENS.get((n, "reviewer")), narrow=narrow, task=n, level=review_level(review), why=(plan or {}).get("why", ""), arm=(plan or {}).get("arm", ""), joined=bool((plan or {}).get("joined")),
            scope=(plan or {}).get("scope", ""), scope_reason=(plan or {}).get("scope_reason", ""), repo=(plan or {}).get("repo", ""))      # #2880; #2901: the reviewer's tokens when its comment had the line
    except Exception: pass

def _review_ok(pr, sha):
    import review_log; return review_log.opus_pass(pr, sha, _R().RUNS)
REVIEW_OK = _review_ok          # tests swap in a fake (#2644)

def _approved_for(pr, sha, issues):
    """#2644: True when this runner's own approver run approved exactly this head (the one-time code in its marker; one PR read, only when a marker exists). #5685: None (falsy: never an approval) when the comments could not be read."""
    import approver
    try:
        code = _R()._approver_code(pr, sha, issues)
        if not code: return bool(_R()._approver_carried(pr, sha, issues))      # #4806: an APPROVE of an older head where only main moved
        if (cs := _R()._pr_comments(pr)) is None: return None
        st = approver.approval_state(pr, sha, cs, code, _R()._trusted); approver_done(pr, sha, st, cs, code)
        return st == "approved" or bool(_R()._approver_carried(pr, sha, issues, cs))
    except (ValueError, AttributeError, TypeError, KeyError): return False

def approver_done(pr, sha, st, cs, code):
    """#4840: the approver's verdict for this head is on the PR: ONE review_log row kind approver_done (verdict approve | reject) with the real tokens of its
    TOKENS line (none when the comment has no line); never twice for the same head. Never raises."""
    import approver, review_log
    try:
        if st not in ("approved", "rejected"): return False
        if any(r.get("pr") == int(pr) and r.get("head") == sha and r.get("kind") == "approver_done" for r in review_log.rows(_R().RUNS)): return False
        c = approver.approver_comment(code, cs, _R()._trusted)
        return review_log.record(pr, sha, "opus", "medium", "approver_done", "approve" if st == "approved" else "reject", _R().RUNS,
                                 tokens=usage_monitor.parse_tokens([(c or {}).get("body")]))
    except Exception: return False

def model_gate_cleared(pr, sha, issues):
    """#2644: the head may merge without the owner on the review side: an Opus medium+ review PASS on exactly this head (read from the review log) OR the Opus approver approved it."""
    return bool(_R().REVIEW_OK(pr, sha)) or _R()._approved_for(pr, sha, issues)

def merged_head(pr, fallback):
    """#2644: the head that really merged (a main-sync moves it past the reviewed sha): the PR's head now, else the reviewed one. Never raises."""
    try:
        h = pr_field(_R().gh("pr", "view", str(pr), "--json", "headRefOid")[1], "headRefOid")
        return h if re.fullmatch(r"[0-9a-f]{40}", h or "") else fallback
    except Exception: return fallback

def merged_by_kind(pr, sha, issues):
    """#2644 daily count: 'owner' (an owner card was answered), 'approver' (the Opus approver cleared a non-Opus review) or 'auto'. Never raises."""
    try:
        if not pr or not sha: return "auto"
        if _R().MERGE_OK(pr, sha, issues) == "open": return "owner"
        return "auto" if _R().REVIEW_OK(pr, sha) else "approver" if _R()._approved_for(pr, sha, issues) else "auto"
    except Exception: return "auto"
_MO = __import__("merge_ok")
APPROVER_WHY_HE = {"rejected": _MO.WHY_REJECTED, "not started": f"{_MO.APPROVER_NAME} לא הצליח להתחיל",
                   "no answer": f"{_MO.APPROVER_NAME} לא ענה", _MO.AFTER_NO: _MO.WHY_AFTER_NO,      # #5685
                   "refused": f"{_MO.APPROVER_NAME} לא התחיל: מגבלת ההרצות של המשימה"}   # #4004

def approver_why(pr, sha, issues, stuck):
    """#3500: the card's why for a stuck approver; a rejection also carries the approver's own reason (one plain sentence; none readable = the plain line)."""
    return _R()._MO.rejection_why(_R()._MO.rejection_reason(pr, sha, issues)) if stuck == "rejected" else _R().APPROVER_WHY_HE[stuck]

def _approver_stuck(pr, sha, issues, now=None):
    """#2644 (review fix): why the Opus approver will NOT clear this head by itself: 'rejected' (it posted REJECT for exactly this head), 'not started'
    (a marker with its code but no approver row in the review log after APPROVER_START_MIN: remote.start failed, never retried) or 'no answer'
    (started, silent after APPROVER_ANSWER_MIN). '' = still waiting (or no approver run of ours). Never raises."""
    import approver, review_log
    try:
        if _R()._approver_refused(pr, sha, issues).exists(): return "refused"      # #4004: the run cap refused the start: stuck at once (owner card)
        if _approver_rcarry_of(pr, sha, issues): return "rejected"            # #4962: an older head's OWNER-ONLY REJECT carries (only main moved): the owner card, no new run
        code = _R()._approver_code(pr, sha, issues)
        if not code: return ""
        age = (now or _R().time.time()) - _R()._approver_mark(pr, sha, issues).stat().st_mtime
        if not any(r.get("pr") == int(pr) and r.get("head") == sha and r.get("kind") == "approver" for r in review_log.rows(_R().RUNS)):
            return "not started" if age >= _R().APPROVER_START_MIN * 60 else ""
        cs = (_R()._MO.pr_field(pr, "comments") or {}).get("comments", [])      # #4605: once per pass inside the retire pass
        st = approver.approval_state(pr, sha, cs, code, _R()._trusted); approver_done(pr, sha, st, cs, code)
        if st == "rejected": return "rejected"
        return "no answer" if st == "none" and age >= _R().APPROVER_ANSWER_MIN * 60 else ""
    except Exception: return ""
APPROVER_STUCK = _approver_stuck          # tests swap in a fake (#2644)

def _approver_retry_file(pr, head, issues):
    """#4672: .runs/<n>/approver_retry_<sha12> exists once the silent approver of this head was started again (one retry per head)."""
    return _R()._resume_file(issues[0] if issues else pr, f"approver_retry_{(head or '')[:12]}")

def _approver_alarmed_file(pr, head, issues):
    return _R()._resume_file(issues[0] if issues else pr, f"approver_retry_alarmed_{(head or '')[:12]}")

def approver_retrying(pr, head, issues):
    """#4672: True while the one retry of a silent approver runs (retried, second answer not yet missing): no owner card is due and the board's WAITS-NO-CARD skips it."""
    return _approver_retry_file(pr, head, issues).exists() and not _approver_alarmed_file(pr, head, issues).exists()

APPROVER_AGAIN_H = 6      # #5299: no owner card stands in for a missing approver: this long after a refused start or a second silent run it is asked again

def approver_answered(pr, sha, issues):
    """#5299: True when an approver run of this head left a verdict (also a late one), False when none did, None when the comments could not be read (never 'no verdict')."""
    import approver
    codes = _R()._head_codes(pr, sha, issues)
    if not codes: return False
    cs = _R()._pr_comments(pr)
    return None if cs is None else any(approver.approval_state(pr, sha, cs, c, _R()._trusted) != "none" for c in codes)

def approver_again(pr, sha, issues, now=None):
    """#5299: True when the approver of this head was refused by the run cap, or was silent twice, APPROVER_AGAIN_H hours ago: its markers are cleared, so the caller's next step starts it again.
    A verdict that arrived late stands: with one (or with unreadable comments) nothing is cleared. Never raises."""
    try:
        old = (now or _R().time.time()) - APPROVER_AGAIN_H * 3600
        refused, alarmed = _R()._approver_refused(pr, sha, issues), _approver_alarmed_file(pr, sha, issues)
        if not any(f.exists() and f.stat().st_mtime <= old for f in (refused, alarmed)): return False
        if approver_answered(pr, sha, issues) is not False: return False
        for f in (refused, alarmed, _approver_retry_file(pr, sha, issues), _R()._approver_mark(pr, sha, issues), _approver_lost(pr, sha, issues)): f.unlink(missing_ok=True)
        _R().log_line(f"#5299: PR #{pr} head {sha[:7]}: the approver is asked again ({APPROVER_AGAIN_H} h after a refused or silent run)")
        return True
    except Exception: return False

def approver_silent_step(pr, sha, issues, st, d=None, log=None):
    """#4672: a started approver that left no verdict ('no answer') is started again ONCE (fresh code; the state is '' = still working). A second silent run raises
    ONE alarm naming the PR and head, then stays 'no answer' (#5299: no owner card; approver_again asks it again hours later). Only a caller with `d` (that can start a run) acts; any other state passes through."""
    if _approver_budget(pr, issues).get("blocked"): return APPROVER_CAP
    if st != "no answer" or d is None: return st
    retry = _approver_retry_file(pr, sha, issues)
    if not retry.exists():
        retry.parent.mkdir(parents=True, exist_ok=True); retry.write_text(str(int(_R().time.time())), encoding="utf-8")
        _R()._approver_mark(pr, sha, issues).unlink(missing_ok=True); _approver_lost(pr, sha, issues).unlink(missing_ok=True)
        _R().log_to(log, f"[runner] #4672: PR #{pr} head {sha[:7]}: the approver left no verdict: started once more")
        _R().APPROVER_ASK(pr, sha, issues, d, log)
        if _approver_budget(pr, issues).get("blocked"):
            retry.unlink(missing_ok=True)
            return APPROVER_CAP
        return ""
    al = _approver_alarmed_file(pr, sha, issues)
    if not al.exists():
        al.write_text(str(int(_R().time.time())), encoding="utf-8")
        try: __import__("alerts").raise_alarm("MERGE-GAP", f"approver-{pr}-{sha[:7]}", f"WATCHDOG (#4672): the merge approver of PR #{pr} head {sha[:7]} left no verdict twice (started again once): no owner card is made (#5299), it is started again in {APPROVER_AGAIN_H} h. Who must act: the orchestrator, look at the approver run.")
        except Exception: pass
    return "no answer"

def approver_first_stuck(pr, sha, issues, d=None, log=None):
    """#3049 (fix round 4): the ONE check every moved-kind skip uses (_merge_ok_wait, merge_ok_sweep, mergegap.tier_r_step, held_merge_ok): why the Opus approver
    will NOT clear this head by itself ('not started' is never a card (#3615) but the merge-gap watchdog alarms once per head). With d (labels, title) and no approver run of ours for this head, start it now (APPROVER_ASK, once per head: a head that
    moved after the lane ended, a cloud or manual PR). Then APPROVER_STUCK, or 'not started' when this runner still holds no approver code for the head (the start
    was refused or its file read failed): never a silent wait. '' = the approver really works on this head. #5685: merge_ok.UNREAD = the approval or the owner's 'no' could not be read now: a wait like '', but nobody may retire a card or drop a hold on it."""
    if approver_cap_wait(pr, issues, log): return APPROVER_CAP
    _R()._approver_rerun(pr, sha, issues, (d or {}).get("labels") or (), log)
    if not _R()._approver_code(pr, sha, issues) and (w := _R()._MO.after_no(pr, sha, issues) if _R()._approver_carried(pr, sha, issues, log=log) else _R()._MO.UNREAD if _R()._head_codes(pr, sha, issues) and _R()._pr_comments(pr, log) is None else None) is not None: return w      # #4806: an older head's APPROVE carries (only main moved): nothing is stuck; #5685: only a lost code (#4391) is left and its verdict is unreadable: a failed read, not 'not started'
    if d is not None: approver_again(pr, sha, issues)      # #5299
    if d is not None and not _R()._approver_code(pr, sha, issues): _R().APPROVER_ASK(pr, sha, issues, d, log)
    st = _R().approver_silent_step(pr, sha, issues, _R().APPROVER_STUCK(pr, sha, issues), d, log) or ("" if _R()._approver_code(pr, sha, issues) or __import__("approver").pending_equivalent(_R(), pr, sha, issues, log) else "not started")     # #4672: one retry of a silent approver
    if st == "not started" and d is not None: _R()._approver_mark(pr, sha, issues).unlink(missing_ok=True)       # #3615: a start that never ran is retried (APPROVER_ASK once the marker is gone), never an owner card; only a caller that can ask again clears it (a status read has no side effect)
    return st or _R()._MO.after_no(pr, sha, issues)      # #5685: approved, but his 'no' to an older version holds the gate: the owner card
def _not_started_tail(pr, sha, issues, stuck):
    """#4631: ' - approver NOT started: <reason>' for the WAITING line when the start did not happen (never the bare wait)."""
    if stuck != "not started": return ""
    return " - approver NOT started: " + (approver_not_started_why(pr, sha, issues) or "no start recorded (see the runner log)")
CARD_STUCK = ("rejected", "no answer", "refused", _MO.AFTER_NO)      # #3615: the approver states that end its wait on THIS head ('not started' = start it again). #5299: whether a card is made is merge_ok.card_allowed's: only a REJECT for a real secret or paid limit, or his own 'no'

def _wait_for_approver_cap(pr, sha, issues):
    raise _R().MergeOkWaiting(f"PR #{pr}: {APPROVER_CAP}", pr=pr, sha=sha, issues=issues, model=True, equivalent_wait=True)

def _start_again(pr, sha, issues):
    """#5299: True when the approver of this head did not start and no owner card may stand in for it (merge_ok.card_allowed): the caller waits for the approver and the next pass
    tries the start again (the marker that would stop it is removed). False = a card is allowed, or the run did leave a verdict."""
    allowed, answered = _R()._MO.CARD_ALLOWED(pr, sha, issues), approver_answered(pr, sha, issues)
    if allowed is True or answered: return False
    if allowed is False and answered is False: _R()._approver_mark(pr, sha, issues).unlink(missing_ok=True)
    return True

def model_gate_wait(pr, sha, d, issues, log=None, update=None):
    """#2644: a PR with NO owner label whose review was not an Opus medium+ run on this head (docs-only Sonnet, canary, unlogged, old head): a separate Opus
    approver (#1607, logs model + effort) looks at it first. Cleared -> returns. Else start the approver (once per head); an owner-only reason makes it the owner's card
    (with the area named). Raises MergeOkWaiting(model=True): held for this head, released by the review log or the approval, no card posted for the approver wait."""
    if approver_cap_wait(pr, issues, log): _wait_for_approver_cap(pr, sha, issues)
    if _R().model_gate_cleared(pr, sha, issues) or _R().MERGE_OK(pr, sha, issues) == "open": return     # the owner's OK on the card below also clears it (as in merge_block)
    if update and (not _R()._approver_code(pr, sha, issues) or (_R().BEHIND_BY(pr, sha) or 0) > 0):   # #3830: main is merged in BEFORE the approver is asked, or when main moved while the old head's approver runs: the approver then judges the head that will merge (the new head still needs its own approval; a sync that changes nothing returns no new head, so no loop)
        rc, out, new = update()
        if rc or new: raise MergeOkUpdated(rc, out, new)
    _R().APPROVER_ASK(pr, sha, issues, d, log)
    stuck = _R().approver_silent_step(pr, sha, issues, _R().APPROVER_STUCK(pr, sha, issues), d, log)     # #4672: one retry of a silent approver, then one alarm
    if stuck == APPROVER_CAP: _wait_for_approver_cap(pr, sha, issues)
    no_code = not _R()._approver_code(pr, sha, issues)
    if (stuck == "not started" or not stuck and no_code and not __import__("approver").pending_equivalent(_R(), pr, sha, issues, log)) and _start_again(pr, sha, issues):      # #5299: model + equivalent_wait with no code = held_merge_ok lets the next pass try the start again
        raise _R().MergeOkWaiting(f"PR #{pr} waits for the Opus merge approver (head {sha[:7]}){_not_started_tail(pr, sha, issues, 'not started')}; tried again next pass", pr=pr, sha=sha, issues=issues, model=True, equivalent_wait=True)
    if stuck:                                                            # the approver rejected / never started / never answered: ONE owner card with that reason, never parked silently
        _R().log_to(log, f"[runner] #2644: PR #{pr} head {sha[:7]}: the Opus approver {stuck}: owner card")
        _R().MERGE_OK_POST(pr, sha, issues, d.get("title") or "", log, why=approver_why(pr, sha, issues, stuck))
        raise _R().MergeOkWaiting(f"PR #{pr}: the Opus approver {stuck} (head {sha[:7]}): owner card", pr=pr, sha=sha, issues=issues, owner=True)
    why = approver_not_started_why(pr, sha, issues)                       # #4349: a start that failed (not the cap) is named, not only in the log
    if no_code and not __import__("approver").pending_equivalent(_R(), pr, sha, issues, log):  # the approver may not decide this one: the owner does, with the reason on the card
        _R().MERGE_OK_POST(pr, sha, issues, d.get("title") or "", log)
        raise _R().MergeOkWaiting(f"PR #{pr}: review was not an Opus medium+ run and an owner-only area is touched: owner card (head {sha[:7]})" + (f"; approver not started: {why[:200]}" if why else ""), pr=pr, sha=sha, issues=issues, owner=True)
    raise _R().MergeOkWaiting(f"PR #{pr} waits for the Opus merge approver (review not an Opus medium+ run on head {sha[:7]})" + (f"; approver not started: {why[:200]}" if why else ""), pr=pr, sha=sha, issues=issues, model=True, equivalent_wait=no_code)

MODEL_GATE_REFUSAL = "the review was not an Opus medium+ run on this head"

def carry_main_moves(pr, br, wt, sha, log=None):
    """#2943: the PR head is not the reviewed `sha` only because main was merged into it (by the worker / resolver, maybe twice): carry the Opus review to the
    current head and return it. Anything else (new code, unreadable head): `sha` unchanged (the head loop in _ci_integrate re-reviews it, #344)."""
    cur = pr_field(_R().gh("pr", "view", str(pr), "--json", "headRefOid", log=log)[1], "headRefOid")
    if not (re.fullmatch(r"[0-9a-f]{40}", cur or "") and cur != sha): return sha
    git = lambda a: _R().run(["git", *a], cwd=wt)
    _R().run(["git", "fetch", "-q", _R().REMOTE, _R().BRANCH, br], cwd=wt, log=log)
    if _R().head_moved(git, sha, cur, f"{_R().REMOTE}/{_R().BRANCH}") != "main": return sha
    try:
        import small_review
        main = f"{_R().REMOTE}/{_R().BRANCH}"
        read = lambda a: git(a)[:2]
        scoped = small_review.carry_policy(pr, sha, cur, _R().RUNS, _R().CFG, read, main)
        if scoped is False:
            return sha
        carried = small_review.record_sync_carry(_R(), pr, sha, cur, read, proof=scoped)
        if scoped and not carried:
            return sha
    except Exception: return sha
    _R().log_to(log, f"[runner] #2943: head {sha[:7]} -> {cur[:7]} is only merges of main: the review carries")
    return cur

def merge_ok_wait(pr, sha, log=None, update=None):
    """#2972: any wait for the owner's merge-OK / the approver on the current head first takes an armed auto-merge off (it was armed for an older head), then waits."""
    try: return _R()._merge_ok_wait(pr, sha, log, update)
    except _R().MergeOkWaiting:
        _R().disable_auto(pr, log); raise

def his_reason(pr, log=None):
    """#6493: why the approval rule gives this PR to the owner (approver.needs_owner over the full file list with patches and renames; a list GitHub cuts is his), '' = not his.
    The ONE source of the merge wait, the merge guard and the gate query. An unreadable list raises GateUnreadable (tried again), never 'no'."""
    import approver
    files, pt, state = _R()._approver_files_read(pr, log)
    if state == "failed": raise GateUnreadable("cannot read PR files (a change of the owner's fixed list cannot be ruled out)")
    return approver.needs_owner(files, (), pt)
HIS_REASON = his_reason          # tests swap in a fake (#5299)

def owner_labelled(pr, labels, log=None):
    """#6493: -> (labels, his_reason): `owner-merge` is added when the PR is the owner's and no owner label says so. Raises GateUnreadable.
    #6529: `labels` = effective_labels: a PR whose task gates it on his answer is his too, whatever its files."""
    his = _R().HIS_REASON(pr, log) or ("its task says it merges only with the owner's recorded answer" if _R()._MO.has_task_gate(labels) else "")
    return (list(labels or []) + [{"name": "owner-merge"}] if his and not merge_ok_labels(labels) else labels), his

def _merge_ok_wait(pr, sha, log=None, update=None):
    """#904: Tier R PR (labels no-automerge / owner-merge) whose owner merge-OK for the reviewed head `sha` is not open yet: with green
    checks, post ONE owner-card item (merge-ok; the review PASS is a precondition of calling ci_integrate at all), then raise MergeOkWaiting
    so the run waits (no BLOCKED, no nag). Open gate / other PRs: returns."""
    import merge_ok
    rc, out = _R().gh("pr", "view", str(pr), "--json", "labels,body,title,files,baseRefName", log=log)
    try: d = json.loads(out) if rc == 0 and (out or "").strip() else None
    except ValueError: d = None
    if not isinstance(d, dict):                                 # #1610: an unread label set is not 'no Tier R label': wait, never skip to the guard
        raise GateUnreadable("cannot read PR labels for the merge-OK (%s)" % unreadable_cause(out, rc))
    if precheck.held(d): _R().hold_pr(pr, log)                  # #6838: before any card, approver or main merge
    d["labels"], bad = _R().effective_labels(_R().with_patches(pr, d, log), lambda n: _R().ISSUE_LABELS(n, log), log)   # #1390
    if bad: raise GateUnreadable(bad)
    issues = _R().pr_issues(d.get("body"))
    if approver_cap_wait(pr, issues, log): _wait_for_approver_cap(pr, sha, issues)
    if d.get("baseRefName") not in (None, "", _R().BRANCH):           # #3615: stacked on another open PR: no card, no approver; the base merges first
        raise _R().MergeOkWaiting(f"PR #{pr} is stacked on {d.get('baseRefName')}: waits for its base (head {sha[:7]})", pr=pr, sha=sha, issues=issues)
    his = _R().HIS_REASON(pr, log)
    if his and not merge_ok.owner_labels(d.get("labels")):      # #5299, #6493: `gh pr view` shows only the new names and no patches: the label makes the board and the sweep see it too
        if _R().gh("api", "-X", "POST", f"repos/{_R().cur_repo()}/issues/{pr}/labels", "-f", "labels[]=owner-merge", log=log)[0]: raise GateUnreadable(f"cannot label PR #{pr} owner-merge (its change is the owner's)")
        d["labels"] = list(d.get("labels") or []) + [{"name": "owner-merge"}]
    if not merge_ok.owner_labels(d.get("labels")):
        model_gate_wait(pr, sha, d, issues, log, update)     # #2644: Opus medium+ review on this head, or the Opus approver first
        return
    st = _R().MERGE_OK(pr, sha, issues)
    if st == "error":                                           # #4974: 3 unreadable passes in a row: 30 min before the next try (one orchestrator line)
        gate_backoff.unreadable(pr, _R().RUNS, _R().tell_orchestrator)
        raise _R().MergeOkWaiting("cannot read the owner gate of PR #%s (merge-OK)" % pr, pr=pr, sha=sha, issues=issues, unreadable=True)
    gate_backoff.readable(pr, _R().RUNS)
    if st == "open": return
    if update:                                                  # #1252: a conflict is resolved (and the new head reviewed + tested) BEFORE the question, never after
        rc, out, new = update()
        if rc or new: raise MergeOkUpdated(rc, out, new)
    if merge_ok.has_task_gate(d.get("labels")):                # #6529: the task gates it on his answer: the card, no approver and no review stands in
        _R().MERGE_OK_POST(pr, sha, issues, d.get("title") or "", log)
        raise _R().MergeOkWaiting(f"PR #{pr} waits for the owner's merge-OK: its task says so (head {sha[:7]})", pr=pr, sha=sha, issues=issues, owner=True)
    if not his and _R().AUTO_OK(pr, sha, d) and _R().model_gate_cleared(pr, sha, issues): return   # #2644: and an Opus medium+ review on this head; #1910: PASS + green CI + no owner reason: no card, no approver
    if not his and _R().APPROVER_OK(pr, sha, d): return                      # #1607: the separate Opus approver approved this exact head
    _R().APPROVER_ASK(pr, sha, issues, d, log)                        # #1607: no owner-only reason -> start the approver (once per head); else the owner's item below
    if _approver_budget(pr, issues).get("blocked"): _wait_for_approver_cap(pr, sha, issues)
    kind = _R().APPROVER_FIRST(pr, d.get("labels"), log)
    stuck = ""
    if kind:                                                     # #3049: one of the three moved kinds: the Opus approver decides, NO owner card while it works
        stuck = _R().approver_first_stuck(pr, sha, issues)            # asked just above; no code for this head = not started (a failed file read): started again next pass, never a card (#3615)
        if stuck == "not started": _R()._approver_mark(pr, sha, issues).unlink(missing_ok=True)   # #3615: retried by the APPROVER_ASK above on the next pass
        if stuck not in CARD_STUCK: raise _R().MergeOkWaiting(f"PR #{pr} waits for the Opus merge approver ({kind}, head {sha[:7]}){_not_started_tail(pr, sha, issues, stuck)}", pr=pr, sha=sha, issues=issues, model=True, kind=kind, equivalent_wait=not stuck and not _R()._approver_code(pr, sha, issues))
        _R().log_to(log, f"[runner] #3049: PR #{pr} head {sha[:7]}: the Opus approver {stuck}: owner card")
    elif (code := _R()._approver_code(pr, sha, issues)) or __import__("approver").pending_equivalent(_R(), pr, sha, issues, log):  # #2991: an approver run of ours is live for this head (no owner-only reason): wait for it, no card yet
        stuck = _R().APPROVER_STUCK(pr, sha, issues)                  # rejected / never started / never answered -> the owner's card below, with that reason
        if not stuck:
            raise _R().MergeOkWaiting(f"PR #{pr} waits for the Opus merge approver (head {sha[:7]})", pr=pr, sha=sha, issues=issues, model=True, equivalent_wait=not code)
    if stuck:
        _R().MERGE_OK_POST(pr, sha, issues, d.get("title") or "", log, why=approver_why(pr, sha, issues, stuck))
        raise _R().MergeOkWaiting(f"PR #{pr}: the Opus approver {stuck} (head {sha[:7]}): owner card", pr=pr, sha=sha, issues=issues, owner=True)
    _R().MERGE_OK_POST(pr, sha, issues, d.get("title") or "", log)
    raise _R().MergeOkWaiting(f"PR #{pr} waits for the owner's merge-OK (head {sha[:7]})", pr=pr, sha=sha, issues=issues, owner=True)

def parse_verdict(line):
    """VERDICT line -> (kind, text, extra); kind pass|notes|purple|fix|none. PURPLE extra = merge-safe|hold (no flag = hold)."""
    line = (line or "").strip()
    if re.fullmatch(r"VERDICT:\s*GREEN", line): line = "VERDICT: PASS"          # #2998: the bare colour name is a PASS; GREEN + text stays unknown
    m = re.match(r"VERDICT:\s*(PASS-NOTES|PASS|PURPLE|FIX)\b\s*(.*)$", line, re.S)
    if not m: return ("none", "", "")
    kind, text = m.group(1), m.group(2).strip()
    if kind == "PURPLE":
        flag = "hold"
        m2 = re.search(r"\s*\b(merge-safe|hold)\s*$", text)
        if m2: flag, text = m2.group(1), text[:m2.start()].strip()
        return ("purple", text, flag)
    return ({"PASS-NOTES": "notes", "PASS": "pass", "FIX": "fix"}[kind], text, "")

def _on_head(body, created, head_time, head_sha):
    """Pure: does this comment belong to the PR head? A comment that names the reviewed head (reviewed_head.py, #5475) counts only for that sha
    (a rebase or amend keeps no new commit time ordering); one that names none falls back to its time (at/after the head commit)."""
    named = reviewed_head.reviewed_head(body)
    if named is not None and head_sha: return bool(named) and head_sha.lower().startswith(named)
    return created >= (head_time or "")

def head_verdict(comments, head_time, head_sha=""):
    """Pure: last VERDICT line of the PR comments that belong to the head (its sha when the comment names one, else made at/after
    head_time, ISO UTC); '' = the head has no review."""
    return _R().remote.verdict_from([c.get("body", "") for c in _R().trust.only(comments) if _on_head(c.get("body", ""), c.get("createdAt", ""), head_time, head_sha)])[0]

def merge_ok_hold(n, e):
    """#1259: hold a readable merge-OK wait until the head moves or the gate changes. An unreadable gate retries (#908)."""
    if e.unreadable or not e.sha or not _R().CFG.get("merge_ok_hold", True): return False
    (_R().RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    _R()._resume_file(n, "merge_ok_hold").write_text(json.dumps({"pr": e.pr, "sha": e.sha, "issues": e.issues or [n], "model": bool(getattr(e, "model", False)), "kind": getattr(e, "kind", ""), "equivalent_wait": getattr(e, "equivalent_wait", False)}), encoding="utf-8")
    __import__("hygiene_flags").acted("merge_ok_hold", key=e.sha); return True

def _behind_by(pr, sha):
    """#3830: how many commits main is ahead of head `sha` (0 = up to date); None when unreadable."""
    try: rc, out = _R().gh("api", f"repos/{_R().cur_repo()}/compare/{_R().BRANCH}...{sha}", "--jq", ".behind_by")[:2]; return int((out or "").strip()) if rc == 0 else None
    except (ValueError, TypeError): return None
BEHIND_BY = _behind_by          # tests swap in a fake (#3830)

def main_moved_while_held(n, h):
    """#3830: a head held for the Opus approver while main moved on is released ONCE per head: the run then merges main in (mechsync.early_update: only when main changed a file of the PR, #5547) and a new head gets its own
    approver run at once, instead of only after the old head's approver run (two runs back to back missed the canary's 20 min). Not again for the
    same head (a sync that changes nothing must not loop). Unreadable = stays held."""
    mark = _R()._resume_file(n, "behind_released")
    if mark.exists() and mark.read_text(encoding="utf-8") == h.get("sha"): return False
    if (_R().ci_queue_why() and not _R().ci_urgent(n)) or not (_R().BEHIND_BY(h.get("pr"), h.get("sha")) or 0) > 0: return False      # #5915: held: the one release per head is not spent; #6427: urgent goes on
    mark.write_text(h.get("sha") or "", encoding="utf-8"); return True

def _mark_refused(f, h):
    """#4408: the owner answered 'not now' on this head's card: write `refused` into the hold record once, so the board and the lane line do not wait for a card. Unreadable = leave it."""
    if h.get("refused") or h.get("model"): return
    try:
        import merge_ok
        if merge_ok.refused_gate(h.get("pr"), h.get("sha"), h.get("issues") or []): h["refused"] = True; f.write_text(json.dumps(h), encoding="utf-8")
    except Exception as e: _R().log_line(f"{_R().now()} PR #{h.get('pr')}: could not mark the merge-OK hold refused (#4408): {type(e).__name__}: {e}")      # #4873: logged, not swallowed

def held_main_only_rule(git, old, new, main_ref):
    """#4870: the test a held head follows by: mechsync.pr_diff_unchanged, the SAME test merge_ok.auto_carry carries the owner's yes by (a hold that follows
    on a test the carry does not accept would keep a PR held with no carried card)."""
    return _R().mechsync.pr_diff_unchanged(git, old, new, main_ref)

def _held_main_only(pr, old, new):
    """#4611: True when PR `pr` moved from head `old` to `new` only by merging main (held_main_only_rule). Fetches main + the PR branch."""
    return held_main_only_rule(_R()._pr_git(pr), old, new, f"{_R().REMOTE}/{_R().BRANCH}")
HELD_MAIN_ONLY = _held_main_only    # tests swap in a fake (#4611)
MAIN_RED = None                     # tests swap in a fake; None = main_red_checks (#4611)

def _main_red_safe():
    """#4611: the checks red on main now ([] when unknown: then any red check releases the hold, as before)."""
    try: return (_R().MAIN_RED or _R().main_red_checks)() or []
    except Exception: return []

def red_releases(h, info):
    """#3492/#4611/#4870, the one red-check rule for a merge-OK hold (held_merge_ok and the watchdog's orphan_resumes): a red check releases it. #4611: an OWNER hold whose
    red checks are all red on main stays held (a resolver cannot fix main, #4842). An approver (model) hold is released by any red check, as #3492 had it."""
    red = info.get("ci_red") if info else None
    if not red: return False
    return bool(h.get("model")) or not set(red) <= set(_main_red_safe())

def held_follows(h, info):
    """#4611 (part 2): a head held for the OWNER's merge-OK (not an approver wait, #3830/#4806 own those) whose new head is not dirty (not CONFLICTING)
    and only merged main stays held on the new head: no retry run, no resolver. Any doubt (git unreadable) = released, as before."""
    if h.get("model") or info.get("mergeable") == "CONFLICTING" or not re.fullmatch(r"[0-9a-f]{40}", info.get("sha") or ""): return False
    try: return bool(_R().HELD_MAIN_ONLY(h.get("pr"), h.get("sha"), info["sha"]))
    except Exception: return False

def held_merge_ok(n, info, gate=None):
    """#1259: True while issue n waits for the owner's merge-OK on the same head and the gate is still closed (no new run).
    Head moved / gate open -> the hold is dropped; gate unreadable -> not held this pass (retry)."""
    f = _R()._resume_file(n, "merge_ok_hold")
    try: h = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    if not info: f.unlink(missing_ok=True); return False
    if info.get("sha") != h.get("sha"):
        if not held_follows(h, info): f.unlink(missing_ok=True); return False
        _R().log_line(f"{_R().now()} #{n}: held PR #{h.get('pr')} head {str(h.get('sha'))[:7]} -> {info['sha'][:7]} only merged main: still held for the merge-OK, no run (#4611)")
        h["sha"] = info["sha"]; h.pop("refused", None); f.write_text(json.dumps(h), encoding="utf-8")
    if _R().parse_verdict(info.get("verdict"))[0] == "fix": f.unlink(missing_ok=True); return False      # #4850: a FIX on the held head (e.g. the approver's fixable REJECT sent back to the worker): the PR gets its fix run, no wait for an OK
    if red_releases(h, info): f.unlink(missing_ok=True); return False      # #3492: a failed check on the held head: waiting for an OK is pointless, the PR gets its fix run (the merge step returns CI RED). #4611: see red_releases
    if _approver_budget(h.get("pr"), h.get("issues") or [n]).get("blocked"): return True
    if h.get("equivalent_wait") and not _R()._approver_code(h["pr"], h["sha"], h["issues"]):
        if not _R()._approved_for(h["pr"], h["sha"], h["issues"]) and __import__("approver").pending_equivalent(_R(), h["pr"], h["sha"], h["issues"]): return True
        f.unlink(missing_ok=True); return False  # #4611: the older approver answered or timed out
    if h.get("model") and not _R()._approver_code(h.get("pr"), h.get("sha"), h.get("issues") or [n]) and _R().main_moved_while_held(n, h): f.unlink(missing_ok=True); return False   # #3830; #4611: only while NO approver works on this head: an approver run on it is not thrown away (a release made a main merge, a new head, a new approver + review every time main moved: 7 heads, 14 Opus runs in 5 h)
    if h.get("model") and h.get("kind"):                     # #3049: a moved kind: an Opus review alone never releases it (the approver must approve), only the approval or a stuck approver (then the merge step posts the owner card)
        if _R()._approved_for(h.get("pr"), h.get("sha"), h.get("issues") or [n]) or _R().approver_first_stuck(h.get("pr"), h.get("sha"), h.get("issues") or [n]) not in ("", _R()._MO.UNREAD): f.unlink(missing_ok=True); return False   # no approver code for the head = stuck: the merge step asks again or posts the card
        return True
    if h.get("model"):                                       # #2644: waits for the Opus approver, no owner card; released by an Opus review on the head or the approval
        if _R().model_gate_cleared(h.get("pr"), h.get("sha"), h.get("issues") or [n]): f.unlink(missing_ok=True); return False
        if _R().APPROVER_STUCK(h.get("pr"), h.get("sha"), h.get("issues") or [n]):   # rejected / start failed / no answer: drop the hold; the merge step posts the owner card (model_gate_wait)
            f.unlink(missing_ok=True); return False
        return True
    st = (gate or _R().MERGE_OK)(h.get("pr"), h.get("sha"), h.get("issues") or [n])
    if st == "closed":
        who = h.get("pr"), h.get("sha"), h.get("issues") or [n]
        if approver_again(*who) or (_R()._approved_for(*who) and _R()._MO.CARD_ALLOWED(*who) is False): f.unlink(missing_ok=True); return False      # #5299: the merge step asks the approver again, or its APPROVE came late and nothing waits for the owner
        _R().MERGE_OK_POST(h.get("pr"), h.get("sha"), h.get("issues") or [n])     # #1349: checks that turned green after the hold started
        _mark_refused(f, h)
        return True
    if st == "open": f.unlink(missing_ok=True)
    return False

class GateUnreadable(Exception):
    """#908: the owner gate could not be read (GitHub slow under load): not the issue's fault, the merge step retries next pass."""

class MergeOkWaiting(GateUnreadable):
    """#904/#1259: hold a Tier R PR for a readable merge-OK wait, or retry on the next pass if the gate is unreadable."""
    def __init__(self, msg, pr=None, sha="", issues=(), unreadable=False, model=False, kind="", equivalent_wait=False, owner=False):
        super().__init__(msg); self.pr, self.sha, self.issues, self.unreadable, self.model, self.kind = pr, sha, list(issues), unreadable, model, kind
        self.equivalent_wait = equivalent_wait  # #4611: waiting on a different head
        self.owner = owner  # #6372: an owner card waits for him (health F3 leaves that time out)
GATE_CHECK = {"game": "tests"}   # #792: a GAME PR merges on its `tests` check; INFRA keeps its (tiny) `tools` check = all checks as today

def gate_checks(checks, repo):
    """Pure (#792): the checks that decide the merge. GAME: only the `tests` check (none yet -> 'none', never green by default); else all."""
    if _R().repos.GAME and repo == _R().repos.GAME: return [c for c in checks or [] if c.get("name") == GATE_CHECK["game"]]
    return list(checks or [])

def disable_auto(pr, log=None):
    """#185: take a PR's auto-merge off (a FIX verdict, or the runner gave up on it); harmless when it was never set.
    #2972: a failed disarm is an alarm to the orchestrator (alerts.py), never silent; -> True when done."""
    if not pr: return True
    rc, out = _R().gh("pr", "merge", str(pr), "--disable-auto", log=log)
    if rc == 0: return True
    out = merge_rules.disarm_error(pr, lambda *a: _R().gh(*a, log=log), (out or "").strip())   # #3806: a cancelled call or a closed / merged PR is no alarm: check again first
    if out is None:
        _R().log_to(log, f"[runner] PR #{pr}: auto-merge disarm will retry on the next pass")
        return False
    if not out: return True
    msg = __import__("alerts").disarm_failed_text(pr, out)
    _R().log_to(log, f"[runner] #2972: {msg}")
    try: __import__("alerts").raise_alarm("AUTO-MERGE-DISARM", f"#{pr}", msg)
    except Exception: pass
    return False

def mech_update(pr, br, log=None, urgent=False):
    """#840: before a review and before a merge: a PR behind main or with a stale build gets main merged in + a rebuild, in a temp worktree (no model).
    One runner.log line and one PR comment per push. -> (rc, text, new_sha) like update_lane; rc 2 (a conflict in another file) is left to the resolver.
    #1376: for a GAME PR the worktree is made from the GAME checkout, so the rebuild (oren2/build_talents.py) runs inside the GAME tree."""
    if not urgent and (held := _R().queue_holds_update(pr, log)): return held        # #5915; #6427: urgent = the task is urgent (urgent_kw)
    root, err = _R().mech_root()
    if not root:
        _R().log_to(log, f"[runner] #1376 #{pr}: {err}; no mechanical update")
        return 0, err, ""
    tmp = _R().Path(tempfile.mkdtemp(prefix=f"mech-{pr}-"))
    try:
        _R().run(["git", "fetch", "-q", _R().REMOTE, br], cwd=root, log=log)
        if _R().run(["git", "worktree", "add", "-q", "--detach", str(tmp / "wt"), f"{_R().REMOTE}/{br}"], cwd=root, log=log)[0]:
            return 0, "no worktree", ""
        wt = str(tmp / "wt")
        try: old_head = _R().run(["git", "rev-parse", "HEAD"], cwd=wt)[1].strip()
        except Exception: old_head = ""
        rc, out, new = _R().update_lane(wt, br, log)
        if new and not rc and old_head:                          # #1784: main merged forward and none of the PR files changed: the verdict and the merge-OK stay (no new card, no model)
            try:
                git = lambda a: _R().run(["git", *a], cwd=wt)
                if _R().mechsync.pr_files_unchanged(git, old_head, new, f"{_R().REMOTE}/{_R().BRANCH}") or _R().mechsync.pr_diff_unchanged(git, old_head, new, f"{_R().REMOTE}/{_R().BRANCH}"):      # #3596: main may change other lines of a PR file
                    import merge_ok
                    if merge_ok.carry(pr, old_head, new): _R().log_to(log, f"[runner] #1784 #{pr}: main merged forward, PR files unchanged: merge-OK of {old_head[:7]} carries to {new[:7]}")
            except Exception as e: _R().log_to(log, f"[runner] #1784 #{pr}: carry skipped ({e!r})")
        if new and not rc and old_head:
            try:
                import small_review
                small_review.record_sync_carry(_R(), pr, old_head, new, lambda a: _R().run(["git", *a], cwd=wt)[:2])
            except Exception: pass
        line = f"#{pr}: " + ("merged main + rebuilt, pushed " + new[:7] if new else "conflict in another file, to the resolver" if rc == 2 else "up to date" if not rc else f"failed ({rc}): {out.splitlines()[0][:120] if out else ''}")
        _R().log_to(log, "[runner] #840 " + line)
        if new: _R().gh("pr", "comment", str(pr), "--body", "Runner: merged main + rebuilt (no model, #840).", log=log)
        return rc, out, new
    finally:
        _R().run(["git", "worktree", "remove", "--force", str(tmp / "wt")], cwd=root)
        shutil.rmtree(tmp, ignore_errors=True)

class HeldRed(Exception):
    """#3492: the head of a PR that waits for a merge-OK has failed checks (red = their names); _ci_integrate turns it into rc 6."""
    def __init__(self, red): super().__init__(", ".join(red)); self.red = list(red)

def held_red(pr, log=None):
    """#3492: the names of the checks of PR `pr`'s current head that failed ([] = none failed or unreadable: it stays held as before)."""
    try:
        rc, out = _R().gh("pr", "view", str(pr), "--json", "statusCheckRollup", log=log)
        return merge_rules.red_checks(gate_checks(json.loads(out).get("statusCheckRollup"), _R().cur_repo())) if rc == 0 and (out or "").strip() else []
    except (ValueError, TypeError, AttributeError): return []

def merge_round(n, pr, wt, log, over, sha, started, kind):
    """One merge try of a run (process_locked's integrate()) -> (rc, out). `kind` gets rc and ci (True = red CI) for the resolver."""
    if _R().CFG.get("ci_merge", True):                    # #74: CI decides, no local full suite; #302: no PR -> rc 4, never the local integrate.sh
        rc, out = _R().ci_integrate(n, wt, log, over, sha, since=started)           # #166: takes the lock itself, only around `gh pr merge`
        kind["ci"] = rc == 6; kind["rc"] = rc
        try: import journal_events; journal_events.on_ci(_R().RUNS, n, rc)      # #2895: the CI result of this round in the factory journal
        except Exception: pass
        return rc, out
    with _R().FileLock("integrate", wait=True, note=f"#{n} local merge"):          # fallback: local merge + full suite
        if why := main_merge_hold(_R().gh, [n], repo=_R().REPO):
            _R().disable_auto(pr, log)
            raise GateUnreadable(why)
        rc, out = _R().run([_R().BASH, "tools/integrate.sh", _R().run_branch(n, pr), _R().BRANCH], cwd=_R().ROOT,
                           env={"REMOTE": _R().REMOTE, "JOBS": "4", "RUNNER": "1"}, log=log, timeout=3600)
        if rc:
            _R().run(["git", "merge", "--abort"], cwd=_R().INTEG, log=log)
        kind["rc"] = rc
        return rc, out

def ci_integrate(n, wt, log, over=None, sha="", since=None):
    """CI-based integrate (#74): update the lane with main, push, wait for the PR checks, `gh pr merge --squash`. -> (rc, out) like integrate.sh:
    0 merged (or already merged), 2 conflict, 4 no PR, 5 push failed, 6 CI red after one rerun, 7 CI timeout / merge failed (blocked, real reason in out),
    8 the head moved after the review with more than merges of main (#344: process() re-reviews the new head)."""
    if why := _R().not_here(): raise GateUnreadable(why)              # #5323: before anything of the PR is touched (its auto-merge may be the holder's)
    try: pr, br, prrepo = _R().remote.pr_where(n, run=_R().run)            # #246: the head may be a cloud worker's claude/* branch; #792: the PR may be in GAME
    except _R().remote.ReadRefused as e: raise GateUnreadable(str(e))   # #2075: 3 refused reads = retry next pass, not 'no open PR', not BLOCKED
    if not pr:
        mpr, _ = _R().remote.pr_for(n, run=_R().run, state="merged", merged_since=since)       # #2245: merged after this run started; #344: already merged (by hand / auto-merge) = done, not blocked
        if mpr: return 0, "PR #%s already merged" % mpr
        return 4, "no open PR for issue #%d" % n
    with _R().in_repo(prrepo), _R().ghcache.merge_reads():                 # #792: every PR call below (view, checks, merge, runs) goes to the PR's repo
        return _ci_integrate(n, wt, log, over, sha, pr, br)      # #1610: the whole merge path (merge-OK, guard, head, checks, state) is never held by slow mode

def _ci_integrate(n, wt, log, over, sha, pr, br):
    if not sha:
        _R().hold_if_labelled(pr, log)                           # #6838: no re-review of a held PR
        return 9, f"PR #{pr}: no reviewed head sha, refusing to merge"   # #2142: rc 9 = process() re-reviews the current head once (never STUCK, never a merge without a verdict on the head)
    sha =_R().carry_main_moves(pr, br, wt, sha, log)                 # #2943: main merged into the PR by someone else (twice, ...) since the review: the review moves with the head BEFORE any gate or mech_update reads it
    covered = True
    try:
        import review_log
        covered = review_log.head_covered(pr, sha, _R().RUNS)
    except Exception as e: _R().log_to(log, f"[runner] #4127: review gate skipped: {type(e).__name__}: {e}")
    if not covered:            # #4127: no PASS covers this head (FIX on it or an earlier head, a test-only fix round): never an owner card or approver; process() re-reviews it
        _R().hold_if_labelled(pr, log)                           # #6838: not while it is held
        _R().log_to(log, f"[runner] #4127: PR #{pr} head {sha[:7]} has no review PASS: re-review before any merge card")
        return 9, f"PR #{pr}: head {sha[:7]} has no review PASS (last verdict not PASS on this head): re-review first"
    try:
        def update_unless_red():                                 # #3492: the update merges main in and pushes a NEW head with pending checks: a red head is judged BEFORE that
            red = _R().held_red(pr, log)
            if red: raise HeldRed(red)
            _R().queue_merge_hold(pr, sha, n); return _R().mechsync.early_update(_R(), pr, br, log, **_R().urgent_kw(n))      # #5915, #5547, #6427
        try: _R().merge_ok_wait(pr, sha, log, update=update_unless_red)   # #904: a Tier R PR waits for the owner's merge-OK (raises MergeOkWaiting)
        except MergeOkUpdated as u:                              # #1252: main merged in / a conflict BEFORE the question
            if u.rc: return u.rc, u.out                          # 2 = conflict: integrate_with_resolve sends it to the resolver; the question comes after
            sha = u.new; _R().time.sleep(20)                          # the runner's own merge-main commit is the head to ask about; let GitHub start the run
            _R().merge_ok_wait(pr, sha, log)
    except (_R().MergeOkWaiting, HeldRed) as w:
        red = w.red if isinstance(w, HeldRed) else _R().held_red(pr, log)   # #3492: a held PR whose checks failed is not waiting for an OK: it goes to the fix round, like any red PR
        if not red: raise
        _R().disable_auto(pr, log); _R().log_to(log, f"[runner] #3492 #{pr}: waits for the merge-OK but checks failed ({', '.join(red[:5])}): to the fix round")
        return 6, "CI RED\n" + "\n".join(red)
    why = _R().merge_block(pr, log, sha=sha)
    _R().hold_if_refused(why, pr, log)                           # #6838
    if why ==APPROVER_CAP: _wait_for_approver_cap(pr, sha, [n])
    if unreadable_gate(why):                                     # #908: wait, retry on the next pass; never BLOCKED
        _R().log_to(log, guard_wait_line(pr, why, _R().ghcache.reset_wait())); raise GateUnreadable(why)
    if why:                                                      # #185/#636: never a draft / no-automerge / blocked / owner-merge PR, nor a CLOSED owner gate
        _R().disable_auto(pr, log); return 7, f"PR #{pr}: {why}"
    if not _R().disable_auto(pr, log):
        raise GateUnreadable(f"PR #{pr}: waiting for auto-merge to be disarmed")
    import merge_group
    if (grouped := merge_group.alone(n, pr, sha, log, over)) is not None: return grouped      # #6813: ready PRs are tested and merged together; None = alone, as below, and no group takes it meanwhile
    def queue_hold(*task):
        try: _R().queue_merge_hold(pr, sha, *task)
        except GateUnreadable: merge_group.free(pr, sha); raise      # #6813: while it waits a group may take it
    queue_hold(n); rc, out, new = _R().mech_update(pr, br, log, **_R().urgent_kw(n))      # #5915, #840 (+#991): behind main or a stale build -> main merged + rebuilt, no model; CI then runs on the combined code
    if rc: return rc, out                                        # 2 = a conflict in another file: integrate_with_resolve sends it to the resolver (#262)
    if not new: queue_hold(); merge_group.free(pr, sha)          # #6427: nothing pushed: while the queue is long even an urgent PR is never merged behind main
    if new:
        sha = new                                                # #185: the runner's own merge-main commit is the new head to match
        _R().time.sleep(20)                                           # let GitHub start the new run
    why = {"merge": "", "unread": ""}
    def real_checks():
        try: got = _R().parse_checks(json.dumps(_R().read_checks(pr, log)), _R().cur_repo())   # #792: GAME gate = `tests`
        except _R().pr_rest.ChecksUnread as e:                        # #5949: None = 'unread': waits and reads again, never 'no checks'
            if why["unread"] != str(e): _R().log_to(log, f"[runner] #5949: {e}")
            why["unread"] = str(e)
            if _R().read_refused(getattr(e, "rc", 1), getattr(e, "out", str(e))): return [{"name": "(checks not readable)", "bucket": "pending"}]   # #5829: refused for now = waited for
            return None
        why["unread"] = ""; return got
    _cached, _noted = _R().cached_checks(pr, real_checks, lambda p: _R().ghcache.pr_rollup(p, repo=_R().cur_repo())), [0]     # #911: the cache's rollup first, `gh pr checks` only at a final state / every 120 s
    def pr_command(*args): return _R().gh(*args, log=log)
    def get_checks():
        c = _cached()
        try:                                                     # #2856: a PR with no checks says why (GitHub Actions down), at most every 10 min
            why = __import__("actions_health").wait_reason(_R().ci_verdict(c), _R().time.time(), _R().RUNS)
            if why and _R().time.time() - _noted[0] > 600: _noted[0] = _R().time.time(); _R().log_to(log, f"[runner] #2856: waiting, no checks reported: {why}")
        except Exception: pass
        return c
    stamp, rerun = _R().ci_rerunner(lambda c: _R().run(c, log=log), lambda t: _R().log_to(log, t), _R().cur_repo(), br, lambda: sha, lambda rid: _R().rerun_failed(rid, _R().cur_repo(), log=log), live=lambda: _R().head_oid_live(pr))   # #2939: the failed run; the rerun as the owner login; a refused rerun is logged and not waited for; #6547: only of the current head
    def refused():
        w = _R().merge_block(pr, log, sha=sha)
        if unreadable_gate(w): raise GateUnreadable(w)           # #908: no merge now, no BLOCKED; the issue is retried next pass
        _R().hold_if_refused(w, pr, log)                         # #6838: held while CI ran: a wait, not 'gh pr merge failed'
        if w and MODEL_GATE_REFUSAL in w:                        # #2943: the gate wants an Opus review / approver on this head: start the approver (waits, never BLOCKED) instead of 'gh pr merge failed'
            _R().merge_ok_wait(pr, sha, log)                          # raises MergeOkWaiting when the approver is asked / running / an owner card
            w = _R().merge_block(pr, log, sha=sha)
        if w: why["merge"] = w[:160]; _R().log_to(log, f"[runner] #2943: PR #{pr}: merge refused: {w[:200]}")   # the real reason in the run log and the blocked note
        return w
    def merge():                                                 # #5651: check main just before the direct merge
        if (got := merge_group.alone(n, pr, sha, log, over)) is not None: why["group"] = got; return False      # #6813: others may have become ready while its CI ran; before main_lock: a group takes that one inside its own
        if refused(): return False
        try:
            with main_lock(pr):
                _R().queue_merge_hold(pr, sha)                   # #6427: main may have advanced while this head's CI ran
                if why_main := main_merge_hold(_R().gh, [n], pr=pr, sha=sha):
                    raise GateUnreadable(why_main)
                rc_, o_ = checked_merge(pr, pr_command, sha=sha)
        except GateUnreadable: merge_group.free(pr, sha); raise  # #6813: while it waits a group may take it
        if rc_ == 0 or state() == "merged": return True          # #302: another merge may have finished it a moment earlier
        why["merge"] = " ".join(o_.split())[:160]
        return "moved" if head_modified(o_) else "conflict" if merge_conflict(o_) else False
    def state():
        return _R().fresh_self().pr_state(_R().gh("pr", "view", str(pr), "--json", "state,mergeable", log=log)[1])   # #2244
    def git(a): return _R().run(["git", *a], cwd=wt)
    for _ in range(4):                                           # #344: the head moved after the PASS (a merge of main by the #262 resolver or the worker)
        cur = pr_field(_R().gh("pr", "view", str(pr), "--json", "headRefOid", log=log)[1], "headRefOid")   # #911: no -q: the cache can answer
        if re.fullmatch(r"[0-9a-f]{40}", cur) and cur != sha:       # a gh error text is not a moved head
            _R().run(["git", "fetch", "-q", _R().REMOTE, _R().BRANCH, br], cwd=wt, log=log)
            import small_review
            main = f"{_R().REMOTE}/{_R().BRANCH}"
            read = lambda a: git(a)[:2]
            scoped = small_review.carry_policy(pr, sha, cur, _R().RUNS, _R().CFG, read, main)
            if scoped is None:
                unchanged = (_R().head_moved(git, sha, cur, main) == "main"
                             or __import__("rereview").carry_if_same(git, pr, sha, cur, main, _R().RUNS))
            else:
                unchanged = scoped and small_review.record_sync_carry(_R(), pr, sha, cur, read, proof=scoped)
            if not unchanged:
                _R().disable_auto(pr, log)
                return 8, f"HEAD MOVED after the review: {cur[:7]} has no transferable review from {sha[:7]}; re-review"
            _R().log_to(log, f"[runner] #344: head {sha[:7]} -> {cur[:7]} keeps the review, waiting for CI on it")
            if scoped is None:
                try: import review_log; review_log.carry(pr, sha, cur, _R().RUNS)
                except Exception: pass
            sha = cur
        timeout_s = int(_R().CFG.get("ci_timeout_minutes", 60)) * 60
        try:
            res = _R().ci_merge(get_checks, rerun, merge, _R().time.sleep, timeout_s, stamp=stamp, ended=over, state=state, pending_poll_s=60,
                           note=lambda w: _R().log_to(log, f"[runner] #5829 #{pr}: the checks are still queued or running after {w // 60} min: waiting on"))
        except StaleCI as e:
            _R().log_to(log, f"[runner] #5451 PR #{pr}: {e}")
            if not _R().disable_auto(pr, log):
                raise GateUnreadable(f"PR #{pr}: stale CI, waiting to disarm auto-merge") from e
            queue_hold(n)
            rc, out, new = _R().mech_update(pr, br, log, **_R().urgent_kw(n))
            if rc or not new:
                if not rc: merge_group.free(pr, sha)
                raise GateUnreadable(f"PR #{pr}: stale CI, waiting for a branch update ({out})") from e
            sha = new
            _R().time.sleep(20)
            res = ("stale",)
            continue
        if "group" in why: return why["group"]                   # #6813
        if res[0] != "moved": break
    if res[0] == "stale": raise GateUnreadable(f"PR #{pr}: waiting for CI after refreshing the branch")
    if res[0] == "ended": raise _R().Ended("CI merge")
    if res[0] == "merged":
        APPROVER_NOTICE(pr, sha, log)                            # #1607: the owner hears what an agent approved for him
        _R().OWNER_GATE_NOTE(pr, sha, _R().pr_issues(_R().pr_field(_R().gh("pr", "view", str(pr), "--json", "body", log=log)[1], "body")), log)      # #6493
        return 0, "merged PR #%d" % pr
    _R().disable_auto(pr, log)                                        # #185: not merged -> a later (unreviewed) push must not auto-merge
    if res[0] == "red": return 6, "CI RED\n" + "\n".join(res[1])
    if res[0] == "conflict": return 2, "CONFLICT: main moved after green CI (gh pr merge reports merge conflicts)"
    if res[0] == "timeout" and why["unread"]: return 7, "CI checks could not be read: " + why["unread"]      # #5949: the wait ended on failed reads, not on slow tests
    return 7, "CI " + ("timed out" if res[0] == "timeout" else "green but `gh pr merge` failed" + (": " + why["merge"] if why["merge"] else ""))

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

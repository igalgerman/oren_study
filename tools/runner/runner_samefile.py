"""The same-file start rule (#2881, #5268): two issues that name one file never run at the same time; a run that only waits holds none (#5670). Split from runner.py (#4912), which re-exports
every name here (`from runner_samefile import *`); runner's names are read through _R() at call time. The pure comparison is doublework.overlap_why."""
import json, sys
import owner_order

def _R(): return sys.modules["runner"]

__all__ = ['overlap_probe', 'files_going', 'file_clash', 'pick_clashes', 'same_file_wait', 'waiting_orders']

def overlap_probe(n):
    """#2881: another running issue (in-progress, or #5343 an extra-provider run: `hand`) names the same file as n -> why text, else ''. gh unreadable -> ''."""
    try:
        rc, out = _R().gh("issue", "list", "--state", "open", "--label", "in-progress", "--limit", "50", "--json", "number,body")
        rc2, mine = _R().gh("issue", "view", str(n), "--json", "body,labels")
        if rc or rc2: return ""
        me = json.loads(mine)
        if _R().doublework.red_p0(me.get("labels")): return ""      # #5576
        running = json.loads(out)
        if _extras():      # read the `hand` list only when an extra run exists
            rc3, hand = _R().gh("issue", "list", "--state", "open", "--label", "hand", "--limit", "50", "--json", "number,body")
            if not rc3: running += [i for i in json.loads(hand) if i["number"] in _extras()]
        return _R().doublework.overlap_why(n, me.get("body", ""), [(i["number"], i.get("body", "")) for i in running if not _waits(i["number"])])
    except (OSError, ValueError, KeyError): return ""

def _extras():
    """#5343: the issues running on an extra provider (label `hand`, no `in-progress`); the label alone also marks work nobody runs."""
    import provider_run
    return set(provider_run.extras(_R().RUNS))

def _waits(n):
    """#5670: the run is past review PASS (CI, tester, merge wait; runner.mark_pass): it holds no lane (#1219) and no files. A later conflict goes to the
    resolve step; a fix round takes both back (clear_pass)."""
    return _R().FREE_AT_PASS and _R().remote.waiting_core(n, _R().RUNS, "post_pass")

def working_only(issues):
    """#5758: [(n, body)] of the in-progress issues that hold their files: not one that only waits (#5670). The one list for every reader that counts (ready_hold, gap_check, the spent-budget checks)."""
    return [(i["number"], i.get("body") or "") for i in issues if "in-progress" in _names(i) and not _waits(i["number"])]

def _names(i): return [l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or ()]

def _resumes(n): return bool(_R()._resume_file(n, "resume").exists() or _R().pending_answer(n))

def files_going(issues):
    """#5268: [(n, body)] of the issues whose files are taken: in-progress, on an extra provider (#5343), or handed to the cloud poller and not labelled yet; not one that only waits (#5670). Not a lane count."""
    import lanes
    queued = {q.get("number") for q in lanes.queued(_R().RUNS)} | _extras()
    return [(i["number"], i.get("body") or "") for i in issues if ("in-progress" in i["labels"] or i["number"] in queued) and not _waits(i["number"])]

def file_clash(issue, running):
    """#5268: why this pick must wait: an issue in `running` = [(n, body)] names the same file ('' = none). A resume (stored step, owner answer) never waits,
    nor does a red-main P0 (#5576)."""
    if _R().doublework.red_p0(issue.get("labels")): return ""
    why = _R().doublework.overlap_why(issue["number"], issue.get("body") or "", running)
    return "" if not why or _resumes(issue["number"]) else why

def pick_clashes(picks, going, skip, due=None, orders=()):
    """#5268: -> {n: why} of the picks of ONE pass that name a file of a running issue or of an earlier pick (no pick has the in-progress label yet).
    skip(n) = a pick that is not started as work (already refused, or a tester wait): it neither waits nor takes its files.
    #5343: due(n) True (its open PR is red or conflicting) = the fix run is not held; it takes its files.
    #5597: the owner's orders are checked first, and orders = [(n, body)] of the ready ones keep their files: no other task takes one while an order waits for it."""
    out, taken = {}, list(going)
    for c in sorted(picks, key=lambda c: not owner_order.is_order(c.get("labels"))):
        if skip(c["number"]): continue
        why = file_clash(c, taken)
        if not why and not owner_order.is_order(c.get("labels")) and not _R().doublework.red_p0(c.get("labels")) and not _resumes(c["number"]):
            why = _R().doublework.overlap_why(c["number"], c.get("body") or "", orders, "is an owner order that goes first and", one=True)
        if why and not (due and due(c["number"])): out[c["number"]] = why
        else: taken.append((c["number"], c.get("body") or ""))
    return out

def waiting_orders(ready, no_start, hold=None):
    """#5597: [(n, body)] of the ready owner orders that keep their files (also one that waits for a file or a core slot). Not one that cannot start now:
    in no_start (this round), refused by a start check earlier in the pass (PICK_REFUSED with another reason than the same file), or held by the pace hold."""
    out = set(no_start) | {n for n, why in _R().PICK_REFUSED.items() if _R().doublework.SAME_FILE not in why}
    return [(i["number"], i.get("body") or "") for i in ready if owner_order.is_order(i["labels"]) and i["number"] not in out and not (hold and hold(i["labels"]))]

def same_file_wait(n, body):
    """#5268: the start-time rule at the one guard every start passes (a queued or orphan start skips the pass's checks) -> why n must wait, '' = start.
    No file named = no read. A resume goes on; a second start of a running issue is left to its lock; a refused read is left to the pass's read-free checks."""
    if not _R().doublework.files_of(body): return ""
    try: why = _R().overlap_probe(n)
    except _R().remote.ReadRefused: return ""
    return "" if not why or _resumes(n) or _R().FileLock(f"issue-{n}").held_by_other() else why

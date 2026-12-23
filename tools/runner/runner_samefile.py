"""The same-file start rule (#2881, #5268): two issues that name one file never run at the same time. Split from runner.py (#4912), which re-exports
every name here (`from runner_samefile import *`); runner's names are read through _R() at call time. The pure comparison is doublework.overlap_why."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['overlap_probe', 'files_going', 'file_clash', 'pick_clashes', 'same_file_wait']

def overlap_probe(n):
    """#2881: another in-progress issue names the same file as n -> why text, else ''. gh unreadable -> ''."""
    try:
        rc, out = _R().gh("issue", "list", "--state", "open", "--label", "in-progress", "--limit", "50", "--json", "number,body")
        rc2, mine = _R().gh("issue", "view", str(n), "--json", "body")
        if rc or rc2: return ""
        return _R().doublework.overlap_why(n, json.loads(mine).get("body", ""), [(i["number"], i.get("body", "")) for i in json.loads(out)])
    except (OSError, ValueError, KeyError): return ""

def _resumes(n): return bool(_R()._resume_file(n, "resume").exists() or _R().pending_answer(n))

def files_going(issues):
    """#5268: [(n, body)] of the issues whose files are taken: in-progress, or handed to the cloud poller and not labelled yet. A label test, not a lane count."""
    import lanes
    queued = {q.get("number") for q in lanes.queued(_R().RUNS)}
    return [(i["number"], i.get("body") or "") for i in issues if "in-progress" in i["labels"] or i["number"] in queued]

def file_clash(issue, running):
    """#5268: why this pick must wait: an issue in `running` = [(n, body)] names the same file ('' = none). A resume (stored step, owner answer) never waits."""
    why = _R().doublework.overlap_why(issue["number"], issue.get("body") or "", running)
    return "" if not why or _resumes(issue["number"]) else why

def pick_clashes(picks, going, skip):
    """#5268: -> {n: why} of the picks of ONE pass that name a file of a running issue or of an earlier pick (no pick has the in-progress label yet).
    skip(n) = a pick that is not started as work (already refused, or a tester wait): it neither waits nor takes its files."""
    out, taken = {}, list(going)
    for c in picks:
        if skip(c["number"]): continue
        why = file_clash(c, taken)
        if why: out[c["number"]] = why
        else: taken.append((c["number"], c.get("body") or ""))
    return out

def same_file_wait(n, body):
    """#5268: the start-time rule at the one guard every start passes (a queued or orphan start skips the pass's checks) -> why n must wait, '' = start.
    No file named = no read. A resume goes on; a second start of a running issue is left to its lock; a refused read is left to the pass's read-free checks."""
    if not _R().doublework.files_of(body): return ""
    try: why = _R().overlap_probe(n)
    except _R().remote.ReadRefused: return ""
    return "" if not why or _resumes(n) or _R().FileLock(f"issue-{n}").held_by_other() else why

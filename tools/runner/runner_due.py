"""A task whose PR is merged and whose `Due:` time is still ahead waits for a dated live check: nothing to build, so no new worker until that time (#5455).
To build more earlier, remove or change the `Due:` line. A `Due:` line with no merged PR is a plain reminder and holds nothing; an open PR resumes.
With no `Due:` ahead, due_hold asks runner.after_hold (#5562, runner_after.py): a merged PR whose closing step did not run holds the start too, and
so does an own merged PR with only a live reading left (#6780).
New code beside runner.py (#4912), which re-exports every name here (`from runner_due import *`); runner's names are read through _R() at call time."""
import contextlib, json, sys, threading
from time import time as _clock

import due

def _R(): return sys.modules["runner"]

__all__ = ['DUE_HOLDS', 'due_hold', 'due_skip', 'due_once', 'answers_from_cache', 'cached_prs']

DUE_HOLDS = {}      # {(n, due epoch): (read at, why)}: the watchdog asks every tick, the answer costs several GitHub reads
HOLD_TTL_S, FREE_TTL_S = 600, 60      # a hold lasts days (a reopen is seen within 10 min); 'not held' can turn into a hold at any merge
_ONCE = [None]      # #5527: {n: why} inside due_once: one filler run asks GitHub once per issue, an unreadable answer included

@contextlib.contextmanager
def due_once():
    _ONCE[0] = {}
    try: yield
    finally: _ONCE[0] = None

_SAVED = threading.local()      # #5758: while this thread may not ask GitHub: .v = the last pass's holds, .prs = the cached open PRs (#5857)

@contextlib.contextmanager
def answers_from_cache(issues, prs=None):
    """#5758: inside it this thread asks GitHub nothing: due_hold answers from due_skip.json (the holds the last pass and the watchdog wrote), blocker_open from
    `issues` (the cached open list), a stacked PR and the run cap's open-PR question from `prs` (the cached PR list, #5857). For a status line: its reads ran one after another, and each refused one waited and tried again (106-200 s)."""
    R = _R(); was = getattr(R._OPEN_LIST, "v", None)
    _SAVED.v, _SAVED.prs = _saved(R), [p for p in prs or [] if p.get("state", "OPEN") == "OPEN"]; R._OPEN_LIST.v = {i["number"] for i in issues if not R.BH.never_blocks(i)}
    try: yield
    finally: _SAVED.v = _SAVED.prs = None; R._OPEN_LIST.v = was

def cached_prs():
    """#5857: the cached open PRs while this thread may not ask GitHub (inside answers_from_cache), else None: ask GitHub."""
    return getattr(_SAVED, "prs", None)

def _saved(R):
    try: d = json.loads((R.RUNS / "due_skip.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def due_hold(n, body, now=None):
    """-> '' (may start) or why issue n waits for its `Due:` time. 'Merged' = merged since the latest reopen (reopened_at: the runner's own reopen after a
    merge close is none). An unreadable GitHub answer is unknown: not started this time, never kept."""
    d = due.due_of(body)
    now = _clock() if now is None else now
    ahead = bool(d) and d[1] > now
    saved = getattr(_SAVED, "v", None)
    if saved is not None:      # no GitHub read: a Due hold counts only while its time is ahead, an after-merge hold (#5562, #6780) without one
        why = saved.get(str(n), "")
        return why if ahead or "(#5562)" in why or "(#6780)" in why else ""
    ask = (lambda: _hold(n, d, now)) if ahead else (lambda: _R().after_hold(n, now, body))      # #5562: no Due ahead: a merged PR whose closing step did not run
    once = _ONCE[0]
    if once is None: return ask()
    if n not in once: once[n] = ask()
    return once[n]

def _hold(n, d, now):
    hit = DUE_HOLDS.get((n, d[1]))
    if hit and now - hit[0] < (HOLD_TTL_S if hit[1] else FREE_TTL_S): return hit[1]
    R = _R()
    try:
        held = not R.remote.pr_for(n, run=R.run)[0] and bool(R.remote.pr_for(n, run=R.run, state="merged", merged_since=R.reopened_at(n, 1) or None)[0])
    except Exception as e:
        return f"waits: its Due time {d[0]} is ahead and its PRs are unreadable ({type(e).__name__}) (#5455)"
    why = f"waits for its live check: PR merged, Due: {d[0]} (#5455)" if held else ""
    DUE_HOLDS[(n, d[1])] = (now, why)
    return why

def due_skip(issues):
    """{n: why} of the ready issues due_hold keeps back. pass_choice leaves them out before select(): no lane, no start, no refused start.
    Each hold is logged once (state in .runs/due_skip.json, shared by the watchdog and the pass)."""
    R = _R()
    out = {i["number"]: w for i in issues if "ready-for-agent" in i["labels"] and "in-progress" not in i["labels"] and (w := due_hold(i["number"], i.get("body")))}
    if R.count_only(): return out      # #4220: a count logs nothing and leaves the state to the real pass
    try:
        p = R.RUNS / "due_skip.json"
        seen = _saved(R)
        new = {str(n): w for n, w in out.items()}
        for n, w in new.items():
            if seen.get(n) != w: R.log_line(f"{R.now()} #{n}: not started: {w}")
        if new != seen: R.RUNS.mkdir(exist_ok=True); p.write_text(json.dumps(new), encoding="utf-8")
    except OSError: pass
    return out

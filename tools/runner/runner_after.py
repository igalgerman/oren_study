"""#5562: a PR the runner's own run brought to a review PASS, then merged outside a run (held for the merge-OK, merged by hand), gets the after-merge
step (finish_issue: live check, `LIVE:` line, close) on the next pass: no model run, no lane, no counted start. Until it ran, no start path takes the
issue (runner.due_hold asks after_hold). It runs once per merged PR: finish_issue writes .runs/<n>/after_merge; only a PR merged later counts again.
New code beside runner.py (#4912), which re-exports every name here (`from runner_after import *`); runner's names are read through _R() at call time."""
import sys
from time import gmtime, strftime, time as _clock

def _R(): return sys.modules["runner"]

__all__ = ['AFTER_SEEN', 'after_hold', 'after_ran', 'after_pending', 'after_merge_step']

AFTER_SEEN = {}      # {n: (read at, why)}: every start path asks; the answer costs GitHub reads
SEEN_TTL_S = 60      # a merge can happen at any moment
DUE = "waits for the after-merge step: its reviewed PR #%s is merged (#5562)"

def _marker(n): return _R().RUNS / str(n) / "after_merge"

def after_ran(n):
    """finish_issue ran for issue n (in a run, by hand or by the step): every PR merged until now is done."""
    AFTER_SEEN.pop(n, None)
    try:
        _marker(n).parent.mkdir(parents=True, exist_ok=True)
        _marker(n).write_text(strftime("%Y-%m-%dT%H:%M:%SZ", gmtime()), encoding="utf-8")
    except OSError: pass

_PASSED = [None, set()]      # [(path, mtime, size) of stats.jsonl, its issues]: read again only when it changed

def _passed():
    """The issues a run here brought to a review PASS (local: no GitHub read for any other issue)."""
    R = _R(); p = R.RUNS / "stats.jsonl"
    try: st = p.stat(); key = (str(p), st.st_mtime_ns, st.st_size)
    except OSError: return set()
    if _PASSED[0] != key: _PASSED[:] = [key, {e.get("issue") for e in R.stats.read_events(p) if e.get("event") == "review_pass"}]
    return _PASSED[1]

def _merged_pr(n):
    """-> the number of issue n's PR that waits for the after-merge step, or None. Raises when GitHub cannot be read."""
    R = _R()
    import review_log
    if R.remote.pr_for(n, run=R.run)[0]: return None
    p = R.remote.find_pr_repo(n, run=R.run, state="merged", fields="number,mergedAt", merged_since=R.reopened_at(n, 0, strict=True) or None)[0]
    if not p: return None
    try: done = _marker(n).read_text(encoding="utf-8").strip()
    except OSError: done = ""
    if done and (p.get("mergedAt") or "") <= done: return None
    last = [r for r in review_log.rows(R.RUNS) if r.get("pr") == int(p["number"]) and r.get("kind") in ("review", "rereview")]
    return p["number"] if last and last[-1].get("verdict") in review_log.COVERED else None

def after_hold(n, now=None):
    """-> '' or why issue n gets no worker: its after-merge step is due, or GitHub cannot say (nothing is started, asked again next pass)."""
    now = _clock() if now is None else now
    hit = AFTER_SEEN.get(n)
    if hit and 0 <= now - hit[0] < SEEN_TTL_S: return hit[1]
    if n not in _passed(): return ""
    try: pr = _merged_pr(n)
    except Exception as e: return f"waits: its PRs are unreadable ({type(e).__name__}) (#5562)"
    why = DUE % pr if pr else ""
    AFTER_SEEN[n] = (now, why)
    return why

def after_pending(issues):
    """The ready issues whose after-merge step is due now (a future `Due:` holds it; an unreadable GitHub answer is not 'due')."""
    R = _R()
    import due
    ready = [i for i in issues if "ready-for-agent" in i["labels"] and not {"in-progress", "blocked", "later"} & set(i["labels"])
             and not R.NL.no_lane(i["labels"]) and not ((d := due.due_of(i.get("body"))) and d[1] > _clock())]
    if not ready: return []
    return [i for i in ready if R.after_hold(i["number"]).startswith(DUE.split("#%s")[0])]

def after_merge_step(issues):
    """Run the closing gate for every due issue, as the runner's own merge does. The rules of finish_issue do not change."""
    R = _R()
    for i in after_pending(issues):
        n = i["number"]
        try:
            with R.FileLock(f"issue-{n}"):
                live = R.live_proof_retry() if R.merged_is_game(n) else None
                closed = R.finish_issue(n, f"Merged outside a runner run; the after-merge step ran by itself (#5562).{R.merged_proof(n)}", live=live)
                if closed: R.starts.end_run(n)
                R.log_line(f"{R.now()} #{n}: after-merge step (merged outside a run): " + ("closed" if closed else "not closed, see the issue"))
        except R.Blocked: pass      # a run holds the issue: it runs the step itself
        except Exception as e: R.log_line(f"{R.now()} #{n}: after-merge step failed, the next pass tries again: {e!r}")

"""#5402, #5527: the filler part of a runner pass: fill the free lanes, one pick at a time (check it, start it, then the next), with the start checks that read
only what the decision needs. Housekeeping runs after it, in runner_house.py. New code beside runner.py (#4912), which re-exports every name here
(`from runner_fill import *`); runner's names are read through _R() at call time."""
import contextlib, sys
from concurrent.futures import ThreadPoolExecutor
import passlog as PL

def _R(): return sys.modules["runner"]

__all__ = ['once', 'as_running', 'store_resume', 'fill_lanes', 'fill_pass', 'end_fill', 'FILL_LOCK', 'FILL_CHECK_S']

FILL_CHECK_S = 420      # the start checks of one pass together: each pick starts at once, so this only keeps the pass under pass_lock_max_min (10 min)
FILL_LOCK = []          # [the 'pass' lock] while one_pass holds it for the filler

def end_fill():
    """The lanes are filled: free the 'pass' lock, so the next pass can fill lanes while this one does its housekeeping."""
    if FILL_LOCK: FILL_LOCK.pop().__exit__()

def once(refuse):
    """A refusal that asks `refuse` at most once per issue and pass: one live check per pick."""
    asked = {}
    def f(n):
        if n not in asked: asked[n] = refuse(n)
        return asked[n]
    f.first = getattr(refuse, "first", ())      # #2294: the filler checks the unread picks first
    return f

def as_running(issues, running):
    """The issue list with the picks already started (`running` = {n: where}) labelled in-progress: the next pick counts their lanes, core slots and files as taken."""
    return [{**i, "labels": i["labels"] + ["in-progress"]} if i["number"] in running and "in-progress" not in i["labels"] else i for i in issues]

def store_resume(n):
    """#295, part of the live check: issue n has an open PR with a step -> store it, so the run resumes there (pr_waits already refused a PR with no step)."""
    R = _R()
    if R._resume_file(n, "resume").exists() or R.pending_answer(n): return
    info = R.resume_lookup(n)
    if info and info.get("pr"):
        step, red = R.resume_of(info)
        if step: R.set_resume(n, step, red, info.get("sha", ""))

def fill_lanes(pick, check, start, holds_lane, first=()):
    """pick(out, running) -> [(issue, where)], local checks only; check(issue) -> True = free to start; start(issue, where). One pick at a time: check it, start it,
    pick again. `first` = issues checked before the others (the canary #5096, the picks an earlier pass left unread #2294). -> ({n: where}, numbers checked)."""
    verdict, running, out, started, queue = {}, {}, set(), set(), list(first)
    def ok(c):
        n = c["number"]
        if n not in verdict:
            verdict[n] = check(c)
            if not verdict[n]: out.add(n)
        return verdict[n]
    while True:
        offered = [(c, w) for c, w in pick(out, running) if c["number"] not in started and verdict.get(c["number"]) is not False]
        if not offered: break
        pair = next((p for p in offered if verdict.get(p[0]["number"])), None)
        if not pair:
            if queue: ok(queue.pop(0)); continue
            pair = offered[0]
            if not ok(pair[0]): continue
        c, w = pair
        started.add(c["number"]); start(c, w)
        if holds_lane(c["number"]): running[c["number"]] = w
    return running, list(verdict)

def fill_pass(issues, gv, safe, after=None):
    """The filler of one runner pass. safe(n) -> True = do not start n (the live check, asked once per issue); after = the other-provider step (#5061).
    -> {chosen, wmap, picked, dropped, drops, results}."""
    R = _R()
    chosen, wmap, dropped, drops, got = [], {}, {}, {}, []
    def pick(out, running):
        R.DUE_FILE[0] = True      # red / conflicting PRs of blocked issues: from the list housekeeping wrote, never a live read
        try:
            refuse = lambda n: n in out
            if out or running: pairs = R.pass_now(R.as_running(issues, running), gv, refuse, where=lambda n: running.get(n) or R.where_of(n), kept=running)
            else: pairs = R.pass_now(issues, gv, refuse)
        finally: R.DUE_FILE[0] = False
        drops.update({**R.PICK_REFUSED, **R.PICK_DROPPED})
        return pairs
    def check(c):
        n = c["number"]
        with PL.step(f"pick #{n}"): bad = safe(n)
        if bad: dropped[n] = R.REFUSED.get(n) or "start check"
        return not bad
    with ThreadPoolExecutor(max_workers=32) as pool:      # no herdr: the runs themselves run in this process, side by side
        def start(c, w):
            n = c["number"]
            chosen.append(c); wmap[n] = w
            with PL.step(f"start #{n}"):
                try:      # #3047: blocked only behind a PR that waits for the owner: the worker stacks on it
                    st = R.note_stack(c)
                    if st: R.log_line(f"{R.now()} #{n}: started stacked on " + ", ".join(f"#{b} (PR {v['pr']})" for b, v in sorted(st.items())) + " (waits for the owner, #3047)")
                except Exception as e: R.log_line(f"{R.now()} #{n}: stack note failed: {e!r}")
                if not (R.USE_HERDR and R.TERM): got.append(pool.submit(lambda: [(n, R.process(c, w))])); return
                try: got.append(R.start_chosen([c], {n: w}))
                except Exception as e:      # one failed start never stops the other lanes
                    R.log_line(f"{R.now()} #{n}: start failed: {e!r}"); got.append([(n, "not started (error)")])
        ready = [i for i in issues if "ready-for-agent" in i["labels"] and not {"in-progress", "blocked"} & set(i["labels"])]
        unread = getattr(safe, "first", ())
        first = [i for i in ready if R.CANARY_SLOT > 0 and "canary" in i["labels"]] + [i for m in unread for i in ready if i["number"] == m]
        holds = lambda n: not R.tester_waits(n)      # a tester wait holds no lane
        with getattr(R, "lookups_once", contextlib.nullcontext)():
            running, picked = fill_lanes(pick, check, start, holds, first)
            if after:
                for c, w in after(R.as_running(issues, running), [(c, wmap[c["number"]]) for c in chosen]):
                    if c["number"] not in wmap and c["number"] not in dropped:
                        if check(c): picked.append(c["number"]); start(c, w)
        results = [r for g in got for r in (g if isinstance(g, list) else g.result())]
    return {"chosen": chosen, "wmap": wmap, "picked": picked, "dropped": dropped, "drops": drops, "results": results}

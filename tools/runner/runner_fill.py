"""#5402, #5527: the filler part of a runner pass: fill the free lanes, one pick at a time (check it, start it, then the next), with the start checks that read
only what the decision needs. Housekeeping runs after it, in runner_house.py. New code beside runner.py (#4912), which re-exports every name here
(`from runner_fill import *`); runner's names are read through _R() at call time."""
import json, sys, threading
from concurrent.futures import ThreadPoolExecutor
import lane_count
import passlog as PL

def _R(): return sys.modules["runner"]

__all__ = ['recall_refused', 'recalled_bad', 'note_refused', 'once', 'as_running', 'store_resume', 'fill_lanes', 'fill_pass', 'held_lanes', 'name_gone', 'after_fill', 'end_fill', 'FILL_LOCK', 'FILL_CHECK_S']

FILL_CHECK_S = 420      # no new pick is checked this long after the pass began (and the checks alone take no longer): the watchdog ends a pass at pass_lock_max_min (10 min)
FILL_LOCK = []          # [the 'pass' lock] while one_pass holds it for the filler

_FILL = threading.local()      # .memo = {n: (why, final)} while this thread fills lanes (#5687)

def _memo():
    return None if _R().count_only() else getattr(_FILL, "memo", None)

def recall_refused():
    """#5687: the picks this fill already refused for good: pass_choice leaves them out before select() (and keeps their reason)."""
    out = {n for n, (_, final) in (_memo() or {}).items() if final}
    _R().PICK_REFUSED.update({n: _memo()[n][0] for n in out})
    return out

def recalled_bad():
    """The recalled picks a check refused (not a file clash): such an owner order keeps no files (#5597)."""
    return {n for n, (_, final) in (_memo() or {}).items() if final == "check"}

def note_refused(c, why, bad, going):
    """#5056: keep and log why pick c was refused; #5687: logged once per fill. Final: a check refused it, or a RUNNING task names its file.
    A clash with a pick not started yet is not final: that pick may still be refused, and then c starts."""
    R = _R(); n, memo = c["number"], _memo()
    R.PICK_REFUSED[n] = why
    if not R.count_only() and n not in (memo or {}): R.log_line(f"{R.now()} pick #{n} refused: " + why)
    if memo is not None: memo[n] = (why, "check" if n in bad else "running" if R.file_clash(c, going) else "")

def end_fill():
    """The lanes are filled: free the 'pass' lock, so the next pass can fill lanes while this one does its housekeeping."""
    if FILL_LOCK: FILL_LOCK.pop().__exit__()

def once(refuse):
    """A refusal that asks `refuse` at most once per issue and pass: one live check per pick."""
    asked = {}
    def f(n):
        if n not in asked: asked[n] = refuse(n)
        return asked[n]
    f.first = getattr(refuse, "first", ())      # #2294: among the offered picks the filler checks the unread ones first
    return f

def as_running(issues, running):
    """The issue list with the picks already started (`running` = {n: where}) labelled in-progress: the next pick counts their lanes, core slots and files as taken."""
    return [{**i, "labels": i["labels"] + ["in-progress"]} if i["number"] in running and "in-progress" not in i["labels"] else i for i in issues]

def held_lanes(issues, kept=()):
    """#3574: the lanes held now, by the one count of the pass and health C1 (lane_count.holders); `kept` = runs this pass started."""
    R = _R(); fx, fin = R.lane_fix_state(issues)
    return lane_count.holders(issues, R.RUNS, _R().time.time(), R.off_lane, R.CANARY_SLOT > 0, set(fx) | set(kept), fin)

def name_gone(issues):
    """#3574: the pass log names every started run that holds no lane, and why. -> {issue: why}."""
    R = _R(); gone = lane_count.started_gone(R.RUNS, issues, _R().time.time(), R.off_lane)
    for n, why in gone.items(): PL.note(f"started #{n} holds no lane: {why}")
    return gone

def after_fill(issues, results):
    """#3574: the lanes once the picks are started. A run that already ended (launch failed) is no start and its lane is free again. -> (lanes held, results)."""
    live = {n: "" for n, r in results if r == "started"}
    gone = name_gone(as_running(issues, live))
    kept = {n: "" for n in live if n not in gone}
    return held_lanes(as_running(issues, kept), kept), [(n, gone[n]) if r == "started" and gone.get(n, "").startswith("ended") else (n, r) for n, r in results]

def store_resume(n):
    """#295, part of the live check: issue n has an open PR with a step -> store it, so the run resumes there (pr_waits already refused a PR with no step)."""
    R = _R()
    if R._resume_file(n, "resume").exists() or R.pending_answer(n): return
    info = R.resume_lookup(n)
    if info and info.get("pr"):
        step, red = R.resume_of(info)
        if step: R.set_resume(n, step, red, info.get("sha", ""))

def fill_lanes(pick, check, start, holds_lane, first=(), late=lambda: False):
    """pick(out, running) -> [(issue, where)], local checks only; check(issue) -> True = free to start; start(issue, where). One pick at a time: check it, start it,
    then the next of the same selection; pick again only when that selection is used up or a check refused one (a selection took about 20 s on the loaded PC).
    Only a pick offered now is checked; `first` only orders the offered ones (the canary #5096, then the picks an earlier pass left unread #2294).
    late() -> True = no time for another pick (asked only after one was checked, so every pass moves on). -> ({n: where}, numbers checked, picks left unchecked)."""
    rank = {n: i for i, n in enumerate(first)}
    running, out, started, checked, queue = {}, set(), set(), [], []
    while True:
        if not queue:
            queue = sorted([(c, w) for c, w in pick(out, running) if c["number"] not in started | out], key=lambda p: rank.get(p[0]["number"], len(rank)))
            if not queue: break
        if checked and late(): break
        c, w = queue.pop(0)
        n = c["number"]
        checked.append(n)
        if not check(c): out.add(n); queue = []; continue
        started.add(n); start(c, w)
        if holds_lane(n): running[n] = w
    return running, checked, [c["number"] for c, _ in queue]

def save_pass_holds(chosen, dropped, pick_drops, now=None):
    """#6271: publish the latest PR and file refusals from a fill or a watchdog check."""
    import atomic_io
    from ready_hold import PASS_HOLDS

    R = _R()
    accepted = {c["number"] for c in chosen}
    holds = {}
    for n, why in {**pick_drops, **dropped}.items():
        if n in accepted: continue      # a provisional file clash can clear within the fill
        if why == "pr-wait" or why == "start check (pr-wait)":
            holds[n] = "pr_wait"
        elif why in ("same-file", "start check (same-file)") or R.doublework.SAME_FILE in why:
            holds[n] = "same_file"
    try:
        atomic_io.write_text(R.RUNS / PASS_HOLDS, json.dumps({"at": R.time.time() if now is None else now, "holds": holds}))
    except OSError as e:
        R.log_line(f"{R.now()} could not save pass refusals: {e!r}")


def fill_pass(issues, gv, safe, after=None):
    """The filler of one runner pass. safe(n) -> True = do not start n (the live check, asked once per issue); after = the other-provider step (#5061).
    -> {chosen, wmap, picked, dropped, drops, results}."""
    R = _R()
    chosen, wmap, dropped, drops, got = [], {}, {}, {}, []
    def pick(out, running):
        R.DUE_FILE[0] = True      # red / conflicting PRs of blocked issues: from the list housekeeping wrote, never a live read
        try:
            refuse = lambda n: n in out
            with PL.step("select"):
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
    _FILL.memo = {}
    with ThreadPoolExecutor(max_workers=32) as pool:      # no herdr: the runs themselves run in this process, side by side
        def start(c, w):
            n = c["number"]
            chosen.append(c); wmap[n] = w; lane_count.note_started(R.RUNS, n, _R().time.time())      # #3574
            with PL.step(f"start #{n}"):
                try:      # #3047: blocked only behind a PR that waits for the owner: the worker stacks on it
                    st = R.note_stack(c)
                    if st: R.log_line(f"{R.now()} #{n}: started stacked on " + ", ".join(f"#{b} (PR {v['pr']})" for b, v in sorted(st.items())) + " (waits for the owner, #3047)")
                except Exception as e: R.log_line(f"{R.now()} #{n}: stack note failed: {e!r}")
                if not (R.USE_HERDR and R.TERM): got.append(pool.submit(lambda: [(n, R.process(c, w))])); return
                try: got.append(R.start_chosen([c], {n: w}))
                except Exception as e:      # one failed start never stops the other lanes
                    R.log_line(f"{R.now()} #{n}: start failed: {e!r}"); got.append([(n, "not started (error)")])
        canary = [i["number"] for i in issues if R.CANARY_SLOT > 0 and "canary" in i["labels"]]
        first = canary + list(getattr(safe, "first", ()))
        holds = lambda n: not R.tester_waits(n)      # a tester wait holds no lane
        late = lambda: PL.age() >= R.FILL_CHECK_S
        with R.lookups_once():
            running, picked, left = fill_lanes(pick, check, start, holds, first, late)
            for n in left:      # not checked: the next pass checks them first (save_unread)
                R.REFUSED[n] = dropped[n] = "time-limit"
            if late(): PL.note(f"fill stopped: {PL.age():.0f} s since the pass began, the rest is for the next pass")
            if after and not late():
                for c, w in after(R.as_running(issues, running), [(c, wmap[c["number"]]) for c in chosen]):
                    if c["number"] not in wmap and c["number"] not in dropped:
                        if check(c): picked.append(c["number"]); start(c, w)
        _FILL.memo = None
        results = [r for g in got for r in (g if isinstance(g, list) else g.result())]
    save_pass_holds(chosen, dropped, drops)
    return {"chosen": chosen, "wmap": wmap, "picked": picked, "dropped": dropped, "drops": drops, "results": results}

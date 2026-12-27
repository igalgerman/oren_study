"""#3574 (24 Dec red): the pass and health metric C1 count lanes the same way, a "started" run that holds no lane is named in the pass log, and lanes free only because no ready task
can start are not red. Seams: runner.run_pass, runner.process, ready_hold.split, health.snapshot. GitHub, the governor and the cloud start are fakes.
Run: python3 tools/runner/test_3574_c1.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, time
import runner as R, health as H, lane_count as L, lanes, passlog as PL, ready_hold as RH, starts
starts.ON_LIMIT = None

def it(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", "pack", "P1", *labels], "title": f"t{n}", "body": "## Acceptance\n- [ ] `x` ends with y\n" + body,
                                     "createdAt": f"2026-12-01T00:00:{n % 60:02d}Z", "updatedAt": "2099-12-21T00:00:00Z", "author": {"login": "igalgerman"}}
GV = {"lanes": 4, "stop": False, "why": "ok", "pct": 10}
TASKS, WAITS_PASS = [], set()
R.DRY, R.USE_HERDR, R.TERM, R.CANARY_SLOT, R.FACTORY_MAX = False, True, "t", 0, 100
R.stats.read_events = lambda *a, **k: []
for name in ("ensure_labels", "write_queue", "ask_acceptance", "core_limit_pass", "notify_pass", "tell_orchestrator", "set_labels"): setattr(R, name, lambda *a, **k: None)
R.migrate_human = R.dedupe_open_prs = lambda: []
R.held_refuse = lambda *a, **k: (lambda n: False)
R.pr_waits = lambda n, *a, **k: False
R.fresh_probe = lambda n, now=None: ""
R.refuse_logged = lambda n: False
R.drop_over = lambda chosen, state=None: chosen
R.governor_pass = lambda *a, **k: dict(GV)
R.resume_lookup = lambda n: None
R.off_lane = lambda n: n in WAITS_PASS
R.start_waits = lambda issue: ""
R.gh = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in TASKS])) if a[:2] == ("issue", "list") else (0, "{}")
RUNS = R.RUNS
def done_worker(n): (RUNS / str(n)).mkdir(parents=True, exist_ok=True); (RUNS / str(n) / "worker1.out").write_text("RESULT: DONE x\n", encoding="utf-8")
def c1(tasks): return H.snapshot(int(time.time()), RUNS, {}, cache={"open": tasks, "prs": []}, conf={}, R=R, gh=lambda p: {}, http=lambda u: 200, allow=lambda *a, **k: False, git=lambda a: "")
def one_pass(poller):
    """One real pass; poller() = what the cloud poller does with the queue before the pass writes its report. -> (started numbers, the pass's log)."""
    started, real = [], R.start_chosen
    def lanes_window(): poller(); return 0, ""
    R.spawn_lanes = lanes_window
    def start(chosen, wmap, **k): started.extend(c["number"] for c in chosen); return real(chosen, {c["number"]: "remote" for c in chosen}, spawn_=None, terms_=list, lanes_=lanes_window)
    before = (RUNS / PL.FILE).read_text(encoding="utf-8") if (RUNS / PL.FILE).exists() else ""
    R.start_chosen = start
    try: assert R.run_pass() == 0
    finally: R.start_chosen = real
    return started, (RUNS / PL.FILE).read_text(encoding="utf-8")[len(before):]
def busy_free(log): return tuple(map(int, re.search(r"allowed, (\d+) busy, (\d+) free", log).groups()))

# 1. one count: #1 works, #2 is finished (RESULT out, no process), #3 waits past review PASS, #4 is hand work. 4 allowed: the pass says 2 busy, starts 2, and C1 shows the same 2
TASKS = [it(1, "in-progress"), it(2, "in-progress"), it(3, "in-progress"), it(4, "in-progress", "hand"), it(5), it(6), it(7)]
done_worker(2); WAITS_PASS.add(3)
started, log = one_pass(lambda: None)
assert busy_free(log) == (2, 2), f"finished and waiting runs hold no lane, hand work does: {log}"
assert started == [5, 6], started
R.total_lanes = lambda: 4
assert c1(TASKS)["lanes_busy"] == 2, c1(TASKS)["lanes_busy"]
assert "filled 2, free 0" in log and "holds no lane" not in log, log

# 2. a queued pick is a new run: the RESULT line of its earlier run must not take it out of the count (it was re-picked, reported as started and not counted)
done_worker(5)
assert lanes.is_queued(RUNS, 5) and not L.finished(RUNS, 5)
lanes.take(RUNS, 5); assert L.finished(RUNS, 5); lanes.take(RUNS, 6)

# 3. the 24 Dec 20:07 pass: started runs whose launch failed before the report. The pass said "0 free" for lanes that were free again
TASKS = [it(11), it(12), it(13), it(14)]
def poller():      # the real run end: runner.process, with the launch failing for #11 and #12
    for n in (11, 12):
        if lanes.take(RUNS, n): R.process(it(n), "remote")
R.process_one = lambda issue, where="local": "WAITING: cloud start refused (busy), held 1 h"
started, log = one_pass(poller)
assert started == [11, 12, 13, 14], started
for n in (11, 12): assert re.search(rf"started #{n} holds no lane: ended \(WAITING: cloud start refused", log), log
assert "#13 holds" not in log and "filled 2, free 2" in log, log
pj = json.loads((RUNS / "pass.json").read_text(encoding="utf-8"))
assert pj["free"] == 2, pj

# 4. a run that ends after the report is named by the next pass, once; a resume that goes past review PASS says so; a run whose label went without an end says that
lanes.take(RUNS, 13); lanes.take(RUNS, 14)
TASKS = [it(13), it(14, "in-progress")]; WAITS_PASS.add(14); GV["lanes"] = 0
R.process_one = lambda issue, where="local": "RETRY next pass: timed out"
R.process(it(13), "remote")
started, log = one_pass(lambda: None)
assert "started #13 holds no lane: ended (RETRY next pass" in log and "started #14 holds no lane: off lane" in log, log
_, log = one_pass(lambda: None); assert "holds no lane" not in log, log
L.note_started(RUNS, 13, time.time()); _, log = one_pass(lambda: None)
assert "started #13 holds no lane: no end on record" in log, log
# a second start refused by the running first one is no end
L.note_started(RUNS, 14, time.time()); L.note_end(RUNS, 14, "SKIPPED: already running (x)")
assert "ended" not in str(L.started_gone(RUNS, [it(14, "in-progress")], time.time()))

# 5. C1's colour. The only ready tasks cannot start: #21 names the running #20's file, #22 is locked by a live run, #23 is held after its own refused cloud start, #24's open PR waits
def red(): (RUNS / "usage_alarms.json").write_text(json.dumps({"active": ["IDLE"], "state": {"idle_since": time.time() - 3600}}), encoding="utf-8")
red(); R.core_held = lambda: 0
(RUNS / "issue-22.lock").write_text(f"{os.getpid()}\n\n{time.time():.0f}", encoding="utf-8")
R.record_issue_hold(23, "refused", tell=False)
R.pr_waits = lambda n, *a, **k: n == 24
held = [it(20, "in-progress", body="Edit `tools/a.py`.\n"), it(21, body="Edit `tools/a.py`.\n"), it(22), it(23), it(24)]
ctx = c1(held); v, col = H.SPECS["C1"]["fn"](ctx)
assert (v, col) == (0.25, "g"), (v, col)
for name in ("#21 same_file", "#22 locked", "#23 locked", "#24 pr_wait"): assert name in ctx["lanes_held"], ctx["lanes_held"]
why = RH.reasons(held, [], 1, runner=R)
assert why[22].startswith("locked") and why[23].startswith("locked"), why
# ... and the holder is what `health.py --text` prints on the C1 line
R.record_issue_hold = None
H.tick(time.time(), RUNS, snap=lambda now, runs, trk, **k: {**ctx, "now": now})
line = next(l for l in H.text(RUNS).splitlines() if l.startswith("C1"))
assert "#21 same_file" in line and "[g]" in line, line
# 6. a real red stays red: one more ready task that can start, the idle limit passed, lanes free
ctx = c1(held + [it(25)])
assert H.SPECS["C1"]["fn"](ctx) == (0.25, "r") and not ctx.get("lanes_held"), ctx.get("lanes_held")
print("ok #3574 C1 and the pass count the same lanes")

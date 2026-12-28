"""#2803: a normal watchdog loop is under 2 minutes: slow steps run off the main loop, step times are recorded, a slow loop alarms.
Run: python3 tools/runner/test_loop_time.py"""
import os, re, tempfile, threading, time, json; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import sys
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

logs = []; W.log = logs.append

# 1. a background step returns at once and never runs twice at once
gate, calls = threading.Event(), []
def slow(): calls.append(1); gate.wait(5)
t0 = time.time(); W.bg_step("slow_x", slow); W.bg_step("slow_x", slow)
assert time.time() - t0 < 1, "bg_step must not wait for the step"
time.sleep(0.2); assert calls == [1], calls
gate.set()
for _ in range(50):
    if not W._bg_alive("slow_x"): break
    time.sleep(0.1)
W.bg_step("slow_x", lambda: calls.append(2))
for _ in range(100):      # #3554: poll (a fixed 0.3 s sleep flaked on a loaded CI box)
    if calls == [1, 2]: break
    time.sleep(0.1)
assert calls == [1, 2], calls

# 2. the known slow steps are the background ones
assert "check_lanes" in W.BG_STEPS, W.BG_STEPS

# 3. step times are recorded; the slowest come back in order
W._times.clear(); W._main_times.clear(); W._times.update({"a": 5.0, "b": 90.0, "c": 30.0, "d": 1.0}); W._main_times.update(W._times)
assert [n for n, _ in W.slowest(2)] == ["b", "c"]

# 4. a loop over the limit alarms with the slowest steps; a normal loop is quiet
got = []
W.alarm = lambda rule, subject, text, **k: got.append((rule, text))
assert W.loop_alarm(30) is None and not got
W.loop_alarm(130)
assert got and got[0][0] == "loop-slow" and "b" in got[0][1] and "130" in got[0][1], got
assert W.LOOP_LIMIT_S == 120

# 5. tick.json carries the step times
import health_score as S
rt = R.RUNS
S.write_tick(7.5, now=1000, runs=rt, steps=[("b", 90.0)])
d = json.loads((S.H.hdir(rt) / "tick.json").read_text())
assert d["s"] == 7.5 and d["steps"] == {"b": 90.0}, d
# 6. #2803 (reopen): the long tail of steps runs in parallel background groups, so the main loop does not add them up
assert len(W.TAIL_GROUPS) >= 3 and all(W.TAIL_GROUPS), W.TAIL_GROUPS
names = [n for g in W.TAIL_GROUPS for n, _ in g]
assert len(names) == len(set(names)) and {"todo_tick", "sos_tick", "alarm_tick", "usage_tick"} <= set(names), names
ran = []; W.step = lambda name, fn, *a, **k: fn(*a, **k) if name.startswith('tail_') else ran.append(name)
t0 = time.time(); W.run_tail(); time.sleep(0.5)
assert time.time() - t0 < 1.5 and sorted(ran) == sorted(names), (sorted(set(names) - set(ran)))

# 7. #2803: every step has a time budget (step_budget.json, like d1_budget.json); a step over it is named
b = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "step_budget.json")))
assert 0 < b["default_s"] <= 30 and isinstance(b.get("steps"), dict)
assert W.budget_of("no_such_step") == b["default_s"]
W._times.clear(); W._times.update({"x1": b["default_s"] + 50, "x2": 1.0})
assert W.over_budget() == [("x1", b["default_s"] + 50)], W.over_budget()
# 8. #2803 review: a group whose TOTAL passes STEP_LIMIT_S is not abandoned (plain thread, only the inner steps are limited)
import importlib; importlib.reload(W); W.log = logs2 = []; W._bg.clear(); W._abandoned.clear()
W.STEP_LIMIT_S = 1; W.TAIL_GROUPS = None
W._tail_steps = lambda: [("s%d" % i, lambda: time.sleep(0.4)) for i in range(5)]   # 5 x 0.4 s = 2 s > the 1 s limit
t0 = time.time(); W.run_tail(); assert time.time() - t0 < 1
W.join_bg(); assert not [l for l in logs2 if "abandoned" in l or "hung" in l], logs2
assert all(("s%d" % i) in W._times for i in range(5)) and not any(k.startswith("tail_") for k in W._times), W._times

# 9. #2803 review: two groups alarm at once, no alert is lost from alerts.json
import alerts
seen, active, peak = [], [0], [0]   # peak = most alarms inside raise_alarm at the same moment (checked in the main thread)
orig_raise = alerts.raise_alarm
def slow_raise(rule, subject, text, info, tell=None, every=None):
    active[0] += 1; peak[0] = max(peak[0], active[0]); time.sleep(0.05); seen.append(rule); active[0] -= 1
    return "ok"
alerts.raise_alarm = slow_raise
W.log = lambda m: None
ths = [threading.Thread(target=W.alarm, args=("r%d" % i, "", "text%d" % i)) for i in range(8)]
[t.start() for t in ths]; [t.join(10) for t in ths]
assert peak[0] == 1, f"{peak[0]} alarms ran at the same time (the lock must serialise them)"
assert sorted(seen) == sorted("r%d" % i for i in range(8)), seen
alerts.raise_alarm = orig_raise

# 10. over-budget steps are named in the loop-slow alarm
got = []; W.alarm = lambda rule, subject, text, **k: got.append(text)
W._times.clear(); W._times["slowpoke"] = 99.0; W.loop_alarm(200)
assert "over budget: slowpoke 99 s" in got[0], got
# 11. #2803 (reopen 8 Dec): console_now_tick (34-49 s) + journal_view_tick run in ONE background step, not in the main loop
import inspect
assert "console_views_tick" in W.BG_STEPS, W.BG_STEPS
src = inspect.getsource(W.tick)
assert 'step("console_now_tick"' not in src and 'step("journal_view_tick"' not in src, "console_now_tick must not run in the main loop"
assert 'bg_step("console_views_tick"' in src

# 11b. #6378: EVERY console views run writes one line with its time and its parts, so an hour of watchdog.log gives the median over all runs
keep = (W.console_close_tick, W.console_now_tick, W.journal_view_tick); W.log = logs.append
W.console_close_tick, W.console_now_tick, W.journal_view_tick = (lambda: None), (lambda: time.sleep(0.2)), (lambda: None)
try:
    del logs[:]; W.console_views_tick(); W.console_views_tick()
    lines = [l for l in logs if l.startswith("console views ")]
    assert len(lines) == 2, logs
    m = re.fullmatch(r"console views run (\d+\.\d) s, cpu (\d+\.\d) s \(close (\d+\.\d), now (\d+\.\d), journal (\d+\.\d)\)", lines[0])
    assert m and float(m[1]) >= 0.2 and float(m[4]) >= 0.2 and float(m[3]) < 0.2 and float(m[5]) < 0.2, lines
    def boom(): raise RuntimeError("x")
    del logs[:]; W.console_now_tick = boom
    try: W.console_views_tick()
    except RuntimeError: pass
    assert [l for l in logs if l.startswith("console views run ")], "a failed run is counted too"
finally: W.console_close_tick, W.console_now_tick, W.journal_view_tick = keep

# 12. #2803 (reopen 8 Dec): todo_tick = owner_todo.tick; its item checks run in parallel (8 items x 0.3 s must take well under 2.4 s)
import owner_todo as T
items = [{"key": "k%d" % i, "check": "secret:X", "repo": "a/b", "title_he": "t"} for i in range(8)]
T.run_item = lambda it, ctx: (time.sleep(0.3), None)[1]
T.fetch = lambda c, state="open": [dict(i) for i in items]
T.CM.conf = lambda: {"url": "http://x", "read_key": "k", "push_key": "k"}
T._st = lambda: {"poll_at": 0, "seed_at": time.time(), "seen": [i["key"] for i in items], "daily": time.time(), "weekly": "x"}
T._save = lambda st: None; T.merge_ok_batch = lambda *a, **k: None
t0 = time.time(); T.tick(now=time.time(), send=lambda t: None, ctx=object())
assert time.time() - t0 < 1.5, f"owner_todo item checks must run in parallel ({time.time()-t0:.1f} s)"
# 12b. #2803 review: the parallel workers keep the watchdog's tick mode (thread-local cap copied in: one bounded try, no rate-limit sleeps)
import runner as R
seen = []
T.run_item = lambda it, ctx: (seen.append(R.ghcache.tick_cap()), None)[1]
with R.tick_mode(60): T.tick(now=time.time(), send=lambda t: None, ctx=object())
assert len(seen) == len(items) and all(x == 60 for x in seen), f"every worker must see the tick cap 60: {seen}"
assert R.ghcache.tick_cap() is None
# a gh timeout inside a worker reaches the tick's thread (its later gh calls fail at once)
T.run_item = lambda it, ctx: (setattr(R.ghcache._TICK, "gh_down", True), None)[1]
with R.tick_mode(60):
    T.tick(now=time.time(), send=lambda t: None, ctx=object())
    assert R.ghcache._TICK.gh_down is True
print("OK")

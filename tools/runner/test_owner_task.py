"""#2649 owner worker: spawn without manual step, quote rules (verified relay starts, unsure waits, no quote refused), usage log and sums, one warning, orchestrator line.
Run: python3 tools/runner/test_owner_task.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import owner_task as O
lg = os.path.join(tempfile.mkdtemp(), "o.log")
made, cmds = [], []
def mk(t, b, l): made.append((t, b, l)); return 9001
def sp(c): cmds.append(c); return 0
OWN = "UOWNER"
# dummy task: spawns a named terminal at once, issue labelled owner-now, first line says the task, quote kept
ok, line = O.start("dummy: add a hello file", "do the dummy", "local", {"via": "chat"}, OWN, mk, sp, now="2026-12-06 22:50", logpath=lg)
assert ok and "owner-task-9001" in line and cmds[0][cmds[0].index("--name") + 1] == "owner-task-9001", line
assert "owner-now" in made[0][2] and "do the dummy" in made[0][1] and "--focus" in cmds[0] and cmds[0][-1].startswith("Owner task: dummy")
# cloud: a link, no terminal
n = len(cmds); ok, line = O.start("x", "q", "cloud", {"via": "chat"}, OWN, mk, sp, logpath=lg); assert ok and "cloud" in line and len(cmds) == n
# no quote refused; Dot: verified relay starts, unsure waits, ACK without quote refused
assert not O.start("x", "", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg)[0]
dot = {"via": "dot", "user": OWN, "thread": "1", "order_thread": "1", "from_owner": True}
assert O.start("x", "go", "local", dot, OWN, mk, sp, logpath=lg)[0]
assert not O.start("x", "go", "local", dict(dot, unsure=True), OWN, mk, sp, logpath=lg)[0]
assert O.start("x", "go", "local", dict(dot, unsure=True, confirmed=True), OWN, mk, sp, logpath=lg)[0]
assert not O.start("x", "", "local", dict(dot), OWN, mk, sp, logpath=lg)[0]
assert not O.start("x", "go", "mars", {"via": "chat"}, OWN, mk, sp, logpath=lg)[0]
# usage: two runs, right sums; unknown usage is unknown, never zero
rows = O.parse_log(O.write_log(O.log_line("2026-12-06 10:00", "2026-12-06 11:30", "a", "local", 1, "#5", "merged", 100, 50, 1.5)) + "\n"
                   + O.write_log(O.log_line("2026-12-06 12:00", "2026-12-06 12:30", "b", "cloud", 2, "#6", "merged")))
u = O.usage(rows); assert (u["started"], u["hours"], u["week_pct"], u["unknown_runs"]) == (2, 2.0, 1.5, 1), u
assert "unknown" in O.log_line("a", "b", "t", "local", 1, None, "x") and O.usage(rows[1:])["week_pct"] is None
assert "1 run(s) without usage" in O.usage_text(u)
# 5 dummy workers raise the projection and give exactly one warning
st, warns = {}, 0
base = 80.0
for k in range(1, 6):
    p, basis = O.projection(40, 1.0, 40, 0.5 * k)
    w, st = O.warn(p, base, st); warns += bool(w)
assert warns == 1 and O.warn(120, base, st)[0] == "" and O.warn(50, 80, st)[1]["warned"] is False
# orchestrator line and panel row
w = [{"issue": 9001, "where": "local", "pr": "#7", "state": "running"}]
assert "owner-task-9001 (local, #9001, PR #7" in O.state_line(w) and O.panel_rows(w)[0]["kind"] == "owner-worker" and O.state_line([]) == "owner workers: none"
# #2655 lifecycle: merge -> end log line (outcome, PR) + tab closed; red -> fast_path.finish reverts the live commits
import fast_path as F
closed, reverted = [], []
lg2 = os.path.join(tempfile.mkdtemp(), "e.log")
out = O.end(9001, "DONE https://x/pull/7", "#7", "local", "dummy", "2026-12-06 22:50", ["owner-now"], ".", close=lambda c: closed.append(c) or 0, now="2026-12-06 23:00", logpath=lg2)
assert out == "merged" and closed and closed[0][-1] == "owner-task-9001", (out, closed)
row = O.parse_log(open(lg2).read())[0]
assert row["outcome"] == "merged" and row["pr"] == "#7" and row["end"] == "2026-12-06 23:00", row
closed.clear()
out = O.end(9002, "BLOCKED review failed", "#8", "local", "dummy", "2026-12-06 22:50", ["owner-now"], ".", close=lambda c: closed.append(c) or 0, now="2026-12-06 23:00", logpath=lg2,
            finish=lambda n, r, l, co: reverted.append((n, r)) or "reverted")
assert out == "reverted" and reverted == [(9002, "BLOCKED review failed")] and closed, (out, reverted)
closed.clear()  # still running (PARKED): nothing closed, nothing logged
n0 = len(open(lg2).read().splitlines())
assert O.end(9003, "PARKED", None, "local", "d", "t", ["owner-now"], ".", close=lambda c: closed.append(c), now="2026-12-06 23:00", logpath=lg2) == "waiting" and not closed
assert len(open(lg2).read().splitlines()) == n0
# follow-up: the dummy worker gets a message by hc send and the tab is in `hc ls` within TAB_SECONDS
sent = []
assert O.follow_up_cmd("hc", 9001, "and add a bye file") == ["hc", "send", "owner-task-9001", "and add a bye file"]
ticks = iter([0, 3, 7])
seen = O.wait_visible(9001, lambda: "owner-task-9001 running" if next(ticks) >= 3 else "", clock=lambda: 0, sleep=lambda s: sent.append(s))
assert seen is True and O.TAB_SECONDS == 10
assert O.wait_visible(9001, lambda: "", clock=iter([0, 4, 11]).__next__, sleep=lambda s: None) is False
# review fix: start() checks the tab in `hc ls`; a tab that never shows is said; close defaults to a real hc call (no None)
assert O.start("v", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, ls=lambda: "owner-task-9001", sleep=lambda s: None)[0]
bad = iter([0, 5, 11]).__next__
ok, line = O.start("v", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, ls=lambda: "", clock=bad, sleep=lambda s: None)
assert not ok and "not visible" in line, line
import inspect; assert inspect.signature(O.end).parameters["close"].default is None and "R.run" in inspect.getsource(O.end)
# runner.process: owner-now DONE -> one end line + one close; BLOCKED -> one revert, outcome reverted (finish not run twice)
import runner as R, fast_path as FP
calls = {"finish": 0, "close": [], "end": []}
R.process_one = lambda i, w="local": RES[0]
R.fast_files = lambda n: []; R.tell_orchestrator = lambda m: None; R.remote.find_pr = lambda *a, **k: {"number": 7}
FP.finish = lambda n, res, labels, co, files=(): calls.__setitem__("finish", calls["finish"] + 1) or ("merged" if res.startswith("DONE") else "reverted")
_end = O.end
O.end = lambda *a, **k: calls["end"].append(k["finish"]()) or _end(*a, close=lambda c: calls["close"].append(c) or 0, logpath=lg2, **k)
RES = ["DONE x"]; R.process({"number": 9005, "title": "t", "labels": ["owner-now"]})
assert calls["finish"] == 1 and calls["end"] == ["merged"] and calls["close"][-1][-1] == "owner-task-9005", calls
RES = ["BLOCKED red"]; R.process({"number": 9006, "title": "t", "labels": ["owner-now"]})
assert calls["end"][-1] == "reverted" and calls["finish"] == 2, calls
print("ok")

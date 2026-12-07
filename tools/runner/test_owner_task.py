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
print("ok")

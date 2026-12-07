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

# ---- #2654 part 2: wiring (governor warning, usage numbers, state line / panel rows / alarms)
import json, usage_entities as UE
NOW = 1_800_000_000; runs = tempfile.mkdtemp(prefix="o2654-")
lbl = lambda *n: [{"name": x} for x in n]
gh_run = {"open": [{"number": 9001, "state": "OPEN", "title": "Owner task: dummy", "labels": lbl("owner-worker", "owner-now", "in-progress")}],
          "prs": [{"number": 7, "state": "OPEN", "headRefName": "lane/9001", "title": "dummy", "body": "Fixes #9001"}]}
ws = O.workers_of(gh_run)
assert [(w["issue"], w["pr"], w["state"], w["where"]) for w in ws] == [(9001, "#7", "running", "local")], ws
# state shows the dummy worker, then its merge
assert "owner-task-9001 (local, #9001, PR #7, running)" in O.state_line(ws)
gh_done = {"open": [], "closed": [{"number": 9001, "state": "CLOSED", "labels": lbl("owner-worker")}],
           "prs": [{"number": 7, "state": "MERGED", "headRefName": "lane/9001", "mergedAt": "2026-12-07T10:00:00Z"}]}
assert "merged" in O.state_line(O.workers_of(gh_done)) and O.workers_of({"open": [], "prs": []}) == []
# alarms: a local worker without its tab = stale; a tab idle over the limit = idle; blocked = parked; a healthy one = no alarm
term = lambda st, age=0: {"owner-task-9001": {"status": st, "idle_s": age}}
assert O.reconcile(ws, term("working"), NOW) == [] and O.reconcile(ws, {}, NOW)[0]["kind"] == "stale"
assert O.reconcile(ws, term("idle", 3600), NOW)[0]["kind"] == "idle" and O.reconcile(ws, term("idle", 60), NOW) == []
bl = O.workers_of({"open": [{"number": 9001, "state": "OPEN", "labels": lbl("owner-worker", "ready-for-human")}], "prs": []})
assert O.reconcile(bl, term("idle", 60), NOW)[0]["kind"] == "parked"
# usage: the tracker's real numbers go into the log line of the run, only a known number replaces 'unknown'
lg2 = os.path.join(runs, "o2.log")
O.write_log(O.log_line("2026-12-07 09:00", None, "dummy", "local", 9001, None, "started"), lg2)
O.write_log(O.log_line("2026-12-07 09:10", None, "other", "local", 9002, None, "started"), lg2)
table = {"rows": [{"entity": "owner-task-9001", "tokens": 12345, "week_pct": 0.8}, {"entity": "orchestrator", "tokens": 99, "week_pct": 5.0}]}
assert O.fill_usage(table, lg2) == 1
r2 = O.parse_log(open(lg2).read()); assert r2[0]["tokens"] == "12345" and r2[0]["week_pct"] == "0.8" and r2[1]["week_pct"] == "unknown" and r2[1].get("tokens", "unknown") == "unknown"
assert O.fill_usage(table, lg2) == 0       # nothing new: no rewrite
u2 = O.usage(r2); assert u2["week_pct"] == 0.8 and u2["tokens"] == 12345 and u2["unknown_runs"] == 1 and "12345" in O.usage_text(u2)
# the tracker names an owner-worker session by its first prompt (issue number inside)
assert UE.classify("Owner task: dummy (issue #9001; branch lane/9001; commit with 'Fast-path: #9001' only for runner/tooling; open a PR, never merge)", {}) == "owner-task-9001"
assert UE.classify("Owner task: x", {}) == "other"
# governor: 5 workers raise the projection -> exactly ONE warning through the alarm channel, also kept for the panel
sent = []; alarm = lambda rule, subj, text, **k: sent.append((rule, subj, text))
usage = {"buckets": [{"kind": "seven_day", "pct": 40, "reset": NOW + 40 * 3600}]}
hist = [{"at": NOW - 24 * 3600, "week": 16.0}, {"at": NOW, "week": 40.0}]           # 1 %/h in total
rows5 = [O.log_line("2026-12-07 09:00", "2026-12-07 10:00", "w", "local", 9000 + k, "#1", "merged", 1, 1, 12.0) for k in range(5)]
open(os.path.join(runs, "owner_task.log"), "w").write("\n".join(rows5) + "\n")
r = O.governor_tick(NOW, usage, hist, runs, alarm, today="2026-12-07")
assert len(sent) == 1 and sent[0][0] == "OWNER-WORKER-BURN" and "WARNING owner workers" in sent[0][2], sent
r = O.governor_tick(NOW, usage, hist, runs, alarm, today="2026-12-07"); assert len(sent) == 1       # no repeat while it stays over
saved = json.load(open(os.path.join(runs, "owner_task.json"))); assert saved["warn"].startswith("WARNING owner workers") and saved["basis"] and saved["panel_rows"] == [] and "5 started" in saved["usage_line"], saved
# no workers in the log: no warning at all
runs3 = tempfile.mkdtemp(); sent.clear(); O.governor_tick(NOW, usage, hist, runs3, alarm); assert sent == []
print("ok")
# the watchdog step itself runs (the reviewer's NameError): stubbed herdr and alarm, temporary RUNS, owner_task.json is written
import watchdog as W, startup, runner as RR
W.windows = lambda: [{"name": "owner-task-9001", "state": "live", "status": "working"}]
startup._cache = lambda: gh_run
RR.RUNS = W.R.RUNS = Path_ = __import__("pathlib").Path(tempfile.mkdtemp(prefix="wd2654-")); O.RUNS = Path_
(Path_ / "usage.json").write_text(json.dumps(usage)); W._otask["last"] = 0
W.owner_task_tick()
st = json.load(open(Path_ / "owner_task.json")); assert st["workers"][0]["issue"] == 9001 and "owner-task-9001 (local" in st["state_line"] and st["alarms"] == [], st
print("ok tick")

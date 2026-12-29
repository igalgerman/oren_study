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
assert "owner-now" in made[0][2] and "do the dummy" in made[0][1] and cmds[0][-1].startswith("Owner task: dummy")
# #2791: every flag of the spawn command is one `hc run` accepts (hc_run_help.txt = recorded `hc run --help`; hc is not on CI)
import re
HELP = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "hc_run_help.txt"), encoding="utf-8").read()
KNOWN = {m[0]: bool(m[1]) for m in re.findall(r"^\s+(?:-\w, )?(--[\w-]+)( <)?", HELP, re.M)}     # flag -> takes a value
assert "--name" in KNOWN and KNOWN["--name"] and not KNOWN["--bg"] and "--focus" not in KNOWN, KNOWN
def unknown_flags(cmd):
    assert cmd[1] == "run", cmd
    i, bad = 2, []
    while i < len(cmd) and cmd[i].startswith("-"):       # options end at the program
        if cmd[i] not in KNOWN: bad.append(cmd[i])
        i += 2 if KNOWN.get(cmd[i]) else 1
    assert cmd[i] == "claude" and cmd[i + 1:-1][::2] in (["--model", "--effort", "--disallowedTools", "--settings"], ["--model", "--effort", "--settings"],
                                                         ["--model", "--settings"]), (bad, cmd[i:])      # #5717: the lean flags, --settings last
    return bad
for sid in ("", "spc1"):
    c = O.spawn_cmd("hc", 9001, "t", "local", ".", sid)
    assert unknown_flags(c) == [] and ("herdr.space=spc1" in c) == bool(sid), c
assert "update it after every step, and when your context reaches about 120k tokens (the watchdog notice, same as the control roles; after you update the file the watchdog restarts you fresh in this same tab" in c[-1] and "C:/work/Oren_study/reports/owner-task-9001-progress.md" in c[-1]
assert c[-1].endswith("keep-open <issue>.") and "10 quiet minutes" in c[-1], "#4964: the worker is told: RESULT: DONE closes the tab after 10 quiet minutes (#5200), unless the owner says keep open"
assert "read it FIRST" in c[-1], c[-1]   # #4830
# #5069: the start message and every follow-up tell the worker to go on until the goal is met; the idle nudge says it in short
for w in ("Keep going until every Acceptance line is done", "handed to the merge gate", "not a stopping point", "real owner question"): assert w in O.KEEP_GOING, w
assert c[-1].count(O.KEEP_GOING) == 1 and c[-1].count("Keep going until") == 1, ("#5068: the start message holds the keep-going rule exactly once", c[-1])
assert len(re.findall(r"^KEEP_GOING\s*=", open(O.__file__, encoding="utf-8").read(), re.M)) == 1, "#5068: one KEEP_GOING definition (two PRs each added one)"
import contextlib, io
_o = io.StringIO()
with contextlib.redirect_stdout(_o): _rc = O.main(["follow-up", "9001", "--same-task", "and add a bye file", "--dry"])
assert _rc == 0 and "and add a bye file" + O.KEEP_GOING in _o.getvalue() and _o.getvalue().count("Keep going until") == 1, _o.getvalue()
assert O.follow_up_cmd("hc", 9001, "x")[-1].count("Keep going until") == 1
assert "Go on with them now" in O.CONTINUE and "real owner question" in O.CONTINUE
assert O.progress_path(7) == "C:/work/Oren_study/reports/owner-task-7-progress.md"
assert unknown_flags(c[:2] + ["--focus"] + c[2:]) == ["--focus"]      # the check does fail on an unknown flag
# #2791: a failed spawn says why (hc's own words)
ok, line = O.start("v", "go", "local", {"via": "chat"}, OWN, mk, lambda c: (2, '{"error":"unexpected argument\n --x"}'), logpath=lg)
assert not ok and "rc=2" in line and "unexpected argument --x" in line and "\n" not in line, line
# #2791: the owner SEES a tab named owner-task-<issue>: the tab holding the terminal is renamed, success only after Herdr shows the name
import json
def herdr(tab_name="3", has=True, rename_works=True):
    st = {"name": tab_name, "calls": []}
    def run(cmd):
        st["calls"].append(cmd)
        if cmd[1] == "ls":
            tabs = [{"id": "tb0", "name": "1", "terminals": [{"name": "inspector"}]}]
            if has: tabs.append({"id": "tb9", "name": st["name"], "terminals": [{"name": "owner-task-9001"}]})
            return 0, json.dumps({"spaces": [{"id": "spc1", "name": "sw-factory", "tabs": tabs}]})
        if rename_works: st["name"] = cmd[cmd.index("--name") + 1]
        return (0, "{}") if rename_works else (1, '{"error":"no such tab"}')
    return run, st
def clk(): t = iter(range(0, 999, 4)); return lambda: next(t)
run, st = herdr()
assert O.show_tab(9001, "app", run, clk(), lambda s: None) == "" and st["name"] == "owner-task-9001"
assert ["app", "do", "tab.rename", "--id", "tb9", "--name", "owner-task-9001"] in st["calls"], st
assert "no tab holds" in O.show_tab(9001, "app", herdr(has=False)[0], clk(), lambda s: None)
assert "no such tab" in O.show_tab(9001, "app", herdr(rename_works=False)[0], clk(), lambda s: None)
assert "cannot read" in O.show_tab(9001, "app", lambda c: (1, "app not running"), clk(), lambda s: None)
ok, line = O.start("v", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, space="spc1", show=lambda n: "")
assert ok and "herdr tab owner-task-9001" in line and "herdr.space=spc1" in cmds[-1] and "focused" not in line, line
ok, line = O.start("v", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, show=lambda n: "no tab holds it")
assert not ok and "is running" in line and "no tab holds it" in line, line
assert O.parse_log(open(lg).read())[-1]["outcome"] == "started-no-tab"
# #2791 owner: the Herdr tab is optional, default yes. tab=False: no space label, Herdr not touched, still a success
asked = []
ok, line = O.start("v", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, space="spc1", show=lambda n: asked.append(n) or "x", tab=False)
assert ok and not asked and "without a Herdr tab" in line and "hc attach owner-task-9001" in line, line
assert not any(str(a).startswith("herdr.space=") for a in cmds[-1]) and unknown_flags(cmds[-1]) == [], cmds[-1]
assert O.parse_log(open(lg).read())[-1]["outcome"] == "started"
import inspect; assert inspect.signature(O.start).parameters["tab"].default is True
# #2796.1: the worker is ended with commands `hc` really has (kill + rm, as everywhere in the runner), never `hc close`
cc = O.close_cmds("hc", 9001)
assert cc == [["hc", "kill", "owner-task-9001"], ["hc", "rm", "owner-task-9001"]], cc
HC_SUBS = {"run", "kill", "rm", "send", "ls", "get", "read", "keep"}       # subcommands the runner already calls (runner.py, recover.py)
assert all(c[1] in HC_SUBS for c in cc) and "close" not in HC_SUBS
bad = [c for c in cc if c[1] not in HC_SUBS]; assert not bad
# #2796.2: the worker gets the WHOLE task, also over 160 characters
long_task = "Please change the thing " + "and then another part of the order " * 12 + "THE-END"
assert len(long_task) > 160
O.start(long_task, "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg)
assert long_task in cmds[-1][-1] and "THE-END" in cmds[-1][-1], cmds[-1][-1]
assert "\n" not in cmds[-1][-1]
# #2796.3: a started local worker's issue is `manual` (no normal lane takes it); a failed start leaves it startable; cloud stays startable
lab = []
lb = lambda n, add: lab.append((n, add))
O.start("v", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, label=lb)
assert lab == [(9001, ["hand"])], lab
lab.clear(); O.start("v", "go", "local", {"via": "chat"}, OWN, mk, lambda c: (2, "boom"), logpath=lg, label=lb)
assert lab == [], lab
lab.clear(); O.start("v", "go", "cloud", {"via": "chat"}, OWN, mk, sp, logpath=lg, label=lb)
assert lab == [(9001, ["cloud"])], lab   # #2978: `cloud` only, never `manual`: it stays startable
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

# #4105: the panel row carries the issue title
assert O.panel_rows([{"issue": 9001, "where": "local", "pr": None, "state": "running", "title": "Fix the thing"}])[0]["title"] == "Fix the thing"
assert O.workers_of({"open": [{"number": 9002, "title": "Owner job", "labels": [{"name": "owner-worker"}]}], "prs": []})[0]["title"] == "Owner job"

w4 = O.workers_of({"open": [{"number": 9003, "title": "B", "labels": [{"name": "owner-worker"}, {"name": "blocked"}]}], "prs": []})
assert w4[0]["state"] == "parked" and w4[0]["blocked"] is True and O.panel_rows(w4)[0]["blocked"] is True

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
# #6546: a held worker with a future Due line gets no parked reminder (500+ repeats on #6019); a passed Due still does
import time as _T
def held_due(at): return O.workers_of({"open": [{"number": 9001, "state": "OPEN", "labels": lbl("owner-worker", "blocked"), "body": "Due: " + _T.strftime("%Y-%m-%d %H:%M", _T.localtime(at))}], "prs": []})
assert O.reconcile(held_due(NOW + 86400), term("idle", 60), NOW) == []
assert O.reconcile(held_due(NOW - 86400), term("idle", 60), NOW)[0]["kind"] == "parked"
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
_fu = O.follow_up_cmd("hc", 9001, "and add a bye file")      # #5069: a follow-up carries the keep-going rule too
assert _fu[:3] == ["hc", "send", "owner-task-9001"] and _fu[3].startswith("and add a bye file") and "Keep going until every Acceptance line is done" in _fu[3], _fu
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
# #5224 the tab follows the owner task's where (its labels), not the poller's: the cloud-lanes poller calls process(i, "remote")
calls["close"].clear(); RES = ["DONE x"]; R.process({"number": 9007, "title": "t", "labels": ["owner-now"]}, "remote")
assert calls["close"] and calls["close"][-1][-1] == "owner-task-9007", calls
calls["close"].clear(); R.process({"number": 9008, "title": "t", "labels": ["owner-now", "cloud"]}, "local")
assert not calls["close"], "a cloud owner task has no tab here"
print("ok")
# #2887: a local worker that is finished closes its own tab (the runner never reaches `end` for no-PR tasks and skips `manual` issues)
def _i(n, labels, state="OPEN", comments=()): return {"number": n, "state": state, "labels": [{"name": x} for x in labels], "comments": [{"body": b, "author": {"login": "oren-study-bot"}} for b in comments]}
gh = {"open": [_i(8001, ["owner-worker", "manual"], comments=["working", "the report: x", "RESULT: DONE"]),       # no PR, reported done
               _i(8002, ["owner-worker", "manual"], comments=["working"]),                                          # still working
               _i(8003, ["owner-worker", "manual", "blocked"], comments=["RESULT: DONE", "QUESTION: which?"]),    # parked / waiting for the owner
               _i(8004, ["owner-worker", "manual"], comments=["RESULT: DONE https://x/pull/4"])],                  # PR open: the runner ends it
      "closed": [_i(8005, ["owner-worker", "manual"], "CLOSED"),                                                    # closed, no PR
                 _i(8006, ["owner-worker", "manual"], "CLOSED")],                                                   # manual + merged PR
      "prs": [{"number": 4, "headRefName": "lane/8004", "state": "OPEN", "body": ""}, {"number": 6, "headRefName": "lane/8006", "state": "MERGED", "body": ""}]}
gh["open"].append(dict(_i(8007, ["owner-worker", "manual"], comments=["working"]), comments=[{"body": "RESULT: DONE", "author": {"login": "stranger"}}]))   # an untrusted RESULT: DONE
ws = {w["issue"]: w for w in O.workers_of(gh)}
assert ws[8007]["state"] == "running" and O.close_finished([ws[8007]], {"owner-task-8007": {}}, lambda c: 1/0, "hc", "t", None) == []      # keeps its tab
assert [ws[k]["state"] for k in (8001, 8002, 8003, 8004, 8005, 8006)] == ["reported", "running", "parked", "running", "closed", "merged"], ws
live = {O.term_name(k): {"status": "idle", "idle_s": 3600} for k in ws}      # #4821: quiet 60 min
cl, lg4 = [], os.path.join(tempfile.mkdtemp(), "c.log")
done = O.close_finished(list(ws.values()), live, lambda c: cl.append(c) or 0, "hc", "2026-12-07 23:50", lg4)
assert done == [8001, 8005, 8006], done
assert sorted({c[-1] for c in cl}) == ["owner-task-8001", "owner-task-8005", "owner-task-8006"] and all(c[1] in ("kill", "rm") for c in cl), cl
assert [r["outcome"] for r in O.parse_log(open(lg4).read())] == ["done-no-pr", "closed", "merged"]
cl.clear(); live2 = {k: v for k, v in live.items() if k not in ("owner-task-8001", "owner-task-8005", "owner-task-8006")}
assert O.close_finished(list(ws.values()), live2, lambda c: cl.append(c) or 0, "hc", "t", lg4) == [] and not cl      # tab already gone: nothing again
assert O.close_finished(list(ws.values()), None, lambda c: cl.append(c) or 0, "hc", "t", lg4) == [] and not cl       # herdr unknown: nothing
assert O.reconcile([ws[8001]], live, 0) == []                                                                          # a reported worker is not an idle alarm
# the watchdog step itself runs (the reviewer's NameError): stubbed herdr and alarm, temporary RUNS, owner_task.json is written
import watchdog as W, startup, runner as RR
W.windows = lambda: [{"name": "owner-task-9001", "state": "live", "status": "working"}]
startup._cache = lambda: gh_run
RR.RUNS = W.R.RUNS = Path_ = __import__("pathlib").Path(tempfile.mkdtemp(prefix="wd2654-")); O.RUNS = Path_
(Path_ / "usage.json").write_text(json.dumps(usage)); W._otask["last"] = 0
W.owner_task_tick()
st = json.load(open(Path_ / "owner_task.json")); assert st["workers"][0]["issue"] == 9001 and "owner-task-9001 (local" in st["state_line"] and st["alarms"] == [], st
print("ok tick")

# #2849: the usage line says `owner workers` once and never shows 0.0 h without data
_l = O.usage_text(O.usage([]), True); assert "no hours data" in _l and "0.0 h" not in _l and "0 h" not in _l, _l
_two = O.usage_text(O.usage([]), True) + " (today); " + O.usage_text(O.usage([]), False) + " (7 days)"
assert _two.count("owner workers") == 1, _two
_run = O.usage([{"start": "2026-12-07 10:00", "end": "2026-12-07 11:30", "task": "1"}]); assert "1.5 h" in O.usage_text(_run), O.usage_text(_run)
_open = O.usage([{"start": "2026-12-07 10:00", "end": "-", "task": "1"}]); assert "no hours data" in O.usage_text(_open), "a run still going has no hours yet"

# #2916: move <running> <new>: the running worker is told to drop the part, both issues are linked
sent, said = [], []
rc, line = O.move(7001, 7002, hc="hc", run=lambda c: sent.append(c) or 0, comment=lambda n, t: said.append((n, t)))
assert rc == 0 and sent == [["hc", "send", "owner-task-7001", sent[0][3]]] and "#7002" in sent[0][3] and "drop" in sent[0][3].lower(), sent
assert {n for n, _ in said} == {7001, 7002} and all("#7001" in t and "#7002" in t for _, t in said), said
rc, line = O.move(7001, 7001, "hc", lambda c: 0, lambda n, t: None); assert rc == 2        # same issue refused
sent.clear(); rc, line = O.move(7001, 7002, "hc", lambda c: 1, lambda n, t: said.append((n, t)))
assert rc == 2 and "failed" in line       # worker not told = not moved
assert O.main(["move", "7001"]) == 2
print("ok move")

# ---- #2978: a cloud owner worker is cloud by its run record (.runs/<n>/where == remote), no `cloud` label needed; no stale/idle alarm for it
rr = tempfile.mkdtemp(prefix="o2978-")
os.makedirs(os.path.join(rr, "9101")); open(os.path.join(rr, "9101", "where"), "w").write("remote\n")
gh78 = {"open": [{"number": 9101, "state": "OPEN", "labels": lbl("owner-worker", "owner-now", "in-progress")},
                 {"number": 9102, "state": "OPEN", "labels": lbl("owner-worker", "owner-now", "in-progress")}], "prs": []}
w78 = {w["issue"]: w for w in O.workers_of(gh78, runs=rr)}
assert w78[9101]["where"] == "cloud" and w78[9102]["where"] == "local", w78
al78 = O.reconcile(list(w78.values()), {}, NOW)       # herdr knows no tab at all
assert [a["issue"] for a in al78] == [9102], al78       # only the local one is stale
# #2978 reopened: `start --where cloud` labels it cloud at once; no tab-gone alarm; no record after 15 min = one "never started"
_lab = []
_ok, _ = O.start("t", "q", where="cloud", make_issue=lambda *a: 9201, label=lambda n, a: _lab.append((n, a)), logpath=os.path.join(rr, "l.log"))
assert _ok and (9201, ["cloud"]) in _lab, _lab
import time; _c0 = 1_800_000_000
_g = {"open": [{"number": 9201, "state": "OPEN", "labels": lbl("owner-worker", "cloud"), "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_c0))}], "prs": []}
_w = O.workers_of(_g, runs=rr)
assert _w[0]["where"] == "cloud" and O.reconcile(_w, {}, _c0 + 60) == [], _w
_a = O.reconcile(_w, {}, _c0 + 16 * 60)
assert [(a["issue"], a["kind"]) for a in _a] == [(9201, "never-started")], _a
assert O.reconcile([{**_w[0], "record": True}], {}, _c0 + 3600) == []
_w3 = [{"issue": 9001, "where": "local", "pr": None, "state": "running"}]
# #3022: an open owner question = waiting for the owner: no idle alarm; a gone tab still alarms; no question = alarms as before
_wq = O.mark_waiting(_w3, {9001})
assert _wq[0]["state"] == "waiting" and O.reconcile(_wq, term("idle", 3600), NOW) == [], "waiting worker must not raise idle"
assert O.reconcile(_wq, {}, NOW)[0]["kind"] == "stale", "a gone tab still alarms"
assert O.mark_waiting(_w3, {1})[0]["state"] == "running" and O.reconcile(O.mark_waiting(_w3, {1}), term("idle", 3600), NOW)[0]["kind"] == "idle"

# ---- #3504: a finished owner worker (PR merged, issue still open for the owner's to-do step) is never 'running': it waits for the owner
gh_mo = {"open": [{"number": 9002, "state": "OPEN", "labels": lbl("owner-worker", "manual", "in-progress", "owner-action"), "title": "run the script", "comments": []}], "closed": [],
         "prs": [{"number": 8, "state": "MERGED", "headRefName": "lane/9002", "mergedAt": "2026-12-09T10:00:00Z", "body": "Fixes #9002"}]}
_mo = O.workers_of(gh_mo)
assert [(w["issue"], w["pr"], w["state"]) for w in _mo] == [(9002, "#8", "waiting-owner")], _mo
assert "running" not in O.state_line(_mo) and "waiting for the owner" in O.state_line(_mo), O.state_line(_mo)
assert O.panel_rows(_mo)[0]["state"] == "waiting-owner"
assert O.reconcile(_mo, {}, NOW) == [], "tab gone on purpose: no stale alarm"
_closed = []
assert O.close_finished(_mo, {"owner-task-9002": {"status": "idle", "idle_s": 4000}}, lambda c: _closed.append(c) or 0, "hc", "2026-12-11 12:00", os.path.join(runs, "o3.log")) == [9002]
assert _mo[0]["step"] == "run the script" and O.panel_rows(_mo)[0]["step"] == "run the script" and "run the script" in O.state_line(_mo)
# #4176: merged, issue open, NO recorded owner step = finished (not waiting for the owner); its tab is still closed
# #5068: one job, several PRs: a merged "Part of" PR never finishes the worker (it was hidden while it worked); the PR that says Fixes does
def _multi(*prs): return O.workers_of({"open": [{"number": 9004, "state": "OPEN", "labels": lbl("owner-worker", "in-progress"), "comments": []}], "closed": [],
    "prs": [{"number": k, "state": st, "headRefName": br, "body": b, "mergedAt": "x" if st == "MERGED" else None} for k, st, br, b in prs]}, runs=tempfile.mkdtemp())[0]
_part, _last = (71, "MERGED", "lane/9004", "Part of #9000\nPart of #9004"), (75, "MERGED", "lane/9004-z", "Fixes #9004")
assert _multi(_part)["state"] == "running", _multi(_part)
assert _multi(_part, (74, "OPEN", "lane/9004", "Part of #9004"))["pr"] == "#74"
assert _multi(_part, _last)["state"] == "finished" and _multi((72, "MERGED", "lane/9004", "no word"))["state"] == "finished"
_nf = O.workers_of({"open": [{"number": 9003, "state": "OPEN", "labels": lbl("owner-worker", "in-progress"), "comments": []}], "closed": [],
                    "prs": [{"number": 9, "state": "MERGED", "headRefName": "lane/9003", "mergedAt": "2026-12-09T10:00:00Z"}]})
assert [(w["issue"], w["state"]) for w in _nf] == [(9003, "finished")] and "step" not in _nf[0], _nf
assert "waiting for the owner" not in O.state_line(_nf) and O.reconcile(_nf, {}, NOW) == []
_cl = []; assert O.close_finished(_nf, {"owner-task-9003": {"status": "done", "idle_s": 4000}}, lambda c: _cl.append(c) or 0, "hc", "2026-12-14 12:00", os.path.join(runs, "o4.log")) == [9003]
# an open PR still runs
assert O.workers_of({"open": gh_mo["open"], "prs": [{"number": 8, "state": "OPEN", "headRefName": "lane/9002"}]})[0]["state"] == "running"
# #5198: a second PR open on a lane/<n>-suffix branch after the first merged = still running, tab kept
_sfx = _multi((77, "MERGED", "lane/9004", "no word"), (84, "OPEN", "lane/9004-board", "Refs #9004"))
assert (_sfx["state"], _sfx["pr"]) == ("running", "#84"), _sfx
_c6 = []; assert O.close_finished([_sfx], {"owner-task-9004": {"status": "idle", "idle_s": 4000}}, lambda c: _c6.append(c) or 0, "hc", "t", os.path.join(runs, "o7.log")) == [] and not _c6
assert _multi((77, "MERGED", "lane/9004", "no word"), (84, "OPEN", "lane/90041-board", "no word"))["state"] == "finished"      # another issue's branch
# #4821: a reported worker whose tab saw activity (the owner typing wakes it) in the last 30 min (#4964: was 60) keeps its tab; the close log line names the rule
_rp = [w for w in O.workers_of(gh) if w["issue"] == 8001]
_c4 = []; _lg5 = os.path.join(runs, "o5.log")
assert O.close_finished(_rp, {"owner-task-8001": {"status": "idle", "idle_s": 1700}}, lambda c: _c4.append(c) or 0, "hc", "t", _lg5) == [] and not _c4      # owner wrote 10 min ago: kept
assert O.close_finished(_rp, {"owner-task-8001": {"status": "working", "idle_s": 0}}, lambda c: _c4.append(c) or 0, "hc", "t", _lg5) == [] and not _c4    # owner chatting now: kept
assert O.close_finished(_rp, {"owner-task-8001": {"status": "idle"}}, lambda c: _c4.append(c) or 0, "hc", "t", _lg5) == [] and not _c4                    # idle time unknown: kept
assert O.close_finished(_rp, {"owner-task-8001": {"status": "idle", "idle_s": 1900}}, lambda c: _c4.append(c) or 0, "hc", "t", _lg5) == [8001] and _c4     # quiet over 30 min: closed
assert [r.get("rule") for r in O.parse_log(open(_lg5).read())] == ["close_finished:idle>=30min"], open(_lg5).read()
print("ok 4821")

# ---- #4910: close_finished closes a DONE tab by default, but never when work remains (parent issue open, progress file lists open items) or the owner said keep it open
_t = {"owner-task-9101": {"status": "idle", "idle_s": 4000}}
def _gh91(labels=("owner-worker",), body="", parent_open=False):
    return {"open": [{"number": 9101, "state": "OPEN", "labels": lbl(*labels), "body": body, "comments": []}] + ([{"number": 9100, "state": "OPEN", "labels": [], "comments": []}] if parent_open else []),
            "closed": [] if parent_open else [{"number": 9100, "state": "CLOSED", "labels": [], "comments": []}],
            "prs": [{"number": 91, "state": "MERGED", "headRefName": "lane/9101", "mergedAt": "2026-12-19T10:00:00Z"}]}
_none = lambda n: None
_c5 = []; assert O.close_finished(O.workers_of(_gh91(body="RESUME the work on issue 9100")), _t, lambda c: _c5.append(c) or 0, "hc", "t", os.path.join(runs, "o6.log"), progress=_none) == [9101] and _c5   # default: done = closed
_c5 = []; assert O.close_finished(O.workers_of(_gh91(body="RESUME the work on issue 9100", parent_open=True)), _t, lambda c: _c5.append(c) or 0, "hc", "t", os.path.join(runs, "o6.log"), progress=_none) == [] and not _c5   # parent open: kept
_c5 = []; assert O.close_finished(O.workers_of(_gh91(body="Parent: #9100", parent_open=True)), _t, lambda c: _c5.append(c) or 0, "hc", "t", os.path.join(runs, "o6.log"), progress=_none) == [] and not _c5
assert O.workers_of(_gh91(body="Parent: #9100", parent_open=True))[0]["parents_open"] == [9100]
_w = O.workers_of(_gh91())
for txt, kept in (("## Done\n- a\n## Next\n- b still to do\n", True), ("- [ ] wire the alarm\n- [x] the test\n", True), ("## Done\n- a\n## Next\n- none\n", False), ("- [x] all\n", False)):
    _c5 = []; r = O.close_finished(_w, _t, lambda c: _c5.append(c) or 0, "hc", "t", os.path.join(runs, "o6.log"), progress=lambda n, s=txt: s)
    assert (r == []) == kept and bool(_c5) != kept, (txt, r)
assert O.open_items("## In progress\n- the panel row\n") == ["the panel row"] and O.open_items("") == []
# keep-open label (owner): never closed until he says close
_k = O.workers_of(_gh91(labels=("owner-worker", "keep-open")))
assert _k[0]["keep"] is True
_c5 = []; assert O.close_finished(_k, _t, lambda c: _c5.append(c) or 0, "hc", "t", os.path.join(runs, "o6.log"), progress=_none) == [] and not _c5
assert O.keep_cmd("gh", 9101, True)[-2:] == ["--add-label", "keep-open"] and O.keep_cmd("gh", 9101, False)[-2:] == ["--remove-label", "keep-open"]
print("ok 4910")

# ---- #4964: a done + merged worker closes within 30 quiet minutes (the keep-open mark and open work still hold it); the restart at ~120k keeps tab name, space, model, effort
assert O.KEEP_S == 1800
_old = {"name": "owner-task-9201", "state": "live", "labels": ["role=owner-worker", "herdr.space=spc9"], "foreground": {"argv": ["claude", "--model", "opus", "--effort", "xhigh", "Owner task: x (issue #9201; ..."]}}
_rc = O.resume_cmd("hc", 9201, _old, ".")
assert _rc and unknown_flags(_rc) == [] and _rc[_rc.index("--name") + 1] == "owner-task-9201" and "herdr.space=spc9" in _rc, _rc
_i = _rc.index("claude"); assert _rc[_i:_i + 5] == ["claude", "--model", "opus", "--effort", "xhigh"], _rc
assert "(issue #9201; branch lane/9201;" in _rc[-1] and "resume of issue #9201" in _rc[-1] and "read it first" in _rc[-1] and O.progress_path(9201) in _rc[-1], _rc[-1]
import usage_entities as _UE; assert _UE.OWNER_TASK_RE.match(_rc[-1]).group(1) == "9201", "the fresh worker keeps its own usage entity"
_ro = {"name": "owner-task-9201", "state": "live", "foreground": {"argv": ["claude", "--model", "sonnet", "x"]}}
assert O.resume_cmd("hc", 9201, _ro, ".")[O.resume_cmd("hc", 9201, _ro, ".").index("claude") + 1:][:2] == ["--model", "sonnet"] and "--effort" not in O.resume_cmd("hc", 9201, _ro, "."), "no effort known: none added"
assert O.resume_cmd("hc", 9201, {"name": "owner-task-9201"}, ".") is None, "no argv: no restart"
_pr = {"name": "owner-task-9201", "foreground": {"argv": ["claude", "Owner task: x"]}}
_rp = O.resume_cmd("hc", 9201, _pr, "."); assert _rp and O._flag(_rp, "--model") == "sonnet" and O._flag(_rp, "--effort") == "medium" and "resume of issue #9201" in _rp[-1], ("an old tab with no model resumes on the labels' model (#5108)", _rp)
_ran, _lg9 = [], os.path.join(tempfile.mkdtemp(), "r.log")
assert O.restart_tab("hc", 9201, _ro, lambda c: _ran.append(c) or 0, ".", "2026-12-20 20:00", _lg9) == (True, "")
assert [c[1] for c in _ran] == ["kill", "rm", "run"] and _ran[0][-1] == _ran[1][-1] == "owner-task-9201", _ran
assert [(r["outcome"], r.get("rule")) for r in O.parse_log(open(_lg9).read())] == [("restarted", "restart:120k")]
_ran.clear(); assert O.restart_tab("hc", 9201, {"name": "x"}, lambda c: _ran.append(c) or 0, ".", "t", _lg9)[0] is False and not _ran, "nothing closed when no fresh worker can be built"
assert O.restart_tab("hc", 9201, _ro, lambda c: 1 if c[1] == "run" else 0, ".", "t", _lg9) == (False, "start rc=1")
print("ok 4964")

# #5069: the keep-going rule: in the start prompt, in a follow-up, and re-sent ONCE to an idle running worker whose progress file still lists open items
RULE = "Keep going until every Acceptance line is done and the PR is merged or handed to the merge gate"
assert RULE in O.spawn_cmd("hc", 9301, "t", "local", ".")[-1], "the start prompt says keep going"
assert "summary is not a stopping point" in O.KEEP_GOING and "real owner question" in O.KEEP_GOING and "fresh restart at a context notice" in O.KEEP_GOING, O.KEEP_GOING      # review of 5116: the restart needs the turn to end
assert RULE in O.follow_up_cmd("hc", 9301, "fix the title")[3]
# the one idle nudge is now the stuck ladder's (#5068 area f: stuck_wire sends OT.CONTINUE through follow_up_cmd after 10 idle minutes with open items), so it carries the rule, once
_nc = O.follow_up_cmd("hc", 9301, O.CONTINUE); assert _nc[:3] == ["hc", "send", "owner-task-9301"] and O.CONTINUE in _nc[3] and _nc[3].count(RULE) == 1, _nc
_sw = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stuck_wire.py"), encoding="utf-8").read()
assert "OT.follow_up_cmd(" in _sw and "OT.CONTINUE" in _sw, "the ladder's nudge goes through follow_up_cmd"
print("ok 5069")

# #5061, #5108: every start writes the task record (the board's running row says who runs it); no model named = the labels' model
import providers as _PV
_d1 = tempfile.mkdtemp(); _lg1 = os.path.join(_d1, "o.log")
assert O._start("v", "go", "local", {"via": "chat"}, OWN, lambda *a: 9301, lambda c: 0, logpath=_lg1, model="opus", effort="medium")[0]
_who = _PV.record(9301, _d1)["implementer"]; assert (_who["provider"], _who["mode"], _who["model"], _who["effort"]) == ("claude", "local", "opus", "medium"), _who
assert O._start("v", "go", "local", {"via": "chat"}, OWN, lambda *a: 9302, lambda c: 0, logpath=_lg1)[0] and _PV.record(9302, _d1)["implementer"]["model"] == "sonnet"
print("ok 5061")

# ---- #5200: the live record's foreground argv starts with the full path to claude.exe: the restart command is still built (model + effort kept, or the labels')
for _exe in (r"C:\Users\u\.local\bin\claude.exe", "/usr/local/bin/claude", r"C:\Program Files\claude\claude.cmd"):
    _fp = {"name": "owner-task-9201", "argv": ["claude", "--model", "opus"], "foreground": {"argv": [_exe, "--model", "opus", "--effort", "high", "Owner task: x"]}}
    _c = O.resume_cmd("hc", 9201, _fp, "."); assert _c and _c[_c.index("--name") + 1] == "owner-task-9201" and O._flag(_c, "--model") == "opus" and O._flag(_c, "--effort") == "high", (_exe, _c)
    _c = O.resume_cmd("hc", 9201, {"foreground": {"argv": [_exe, "Owner task: x"]}}, "."); assert _c and (O._flag(_c, "--model"), O._flag(_c, "--effort")) == ("sonnet", "medium"), ("labels' model", _c)
assert O.resume_cmd("hc", 9201, {"foreground": {"argv": [r"C:\x\node.exe", "claude-notes.txt"]}}, ".") is None, "no claude start: no restart"
print("ok 5200 full path")

# ---- #5200: a finished window closes within 30 min of its last merge: RESULT: DONE = a shorter quiet wait; the owner talking and keep-open still hold it
assert O.DONE_S <= 600 and O.KEEP_S == 1800
_w5 = O.workers_of(_gh91())
def _close(idle_s, window, ws=_w5, lg=os.path.join(runs, "o8.log")):
    cl = []; r = O.close_finished(ws, {"owner-task-9101": {"status": "idle", "idle_s": idle_s}}, lambda c: cl.append(c) or 0, "hc", "t", lg, progress=_none, window=lambda n: window)
    assert bool(cl) == bool(r); return r == [9101]
_quiet, _done = {"owner_s": float("inf"), "done": False}, {"owner_s": float("inf"), "done": True}
assert _close(660, _done), "said RESULT: DONE in the window: closed after 10 quiet minutes"
assert not _close(500, _done), "not before them"
assert not _close(660, _quiet) and _close(1900, _quiet), "no DONE: 30 quiet minutes, as before"
assert _close(660, _quiet, ws=[{**_w5[0], "reported_done": True}]), "RESULT: DONE on the issue counts too"
assert not _close(660, {"owner_s": 720.0, "done": True}) and not _close(1900, {"owner_s": 720.0, "done": True}), "the owner wrote 12 min ago: kept"
assert not _close(660, None), "window unreadable (owner unknown): the long wait"
assert not _close(4000, _done, ws=_k), "keep-open still holds it"
assert [r.get("rule") for r in O.parse_log(open(os.path.join(runs, "o8.log")).read())][0] == "close_finished:idle>=10min"
print("ok 5200 close rule")

# ---- #5200: a live terminal with no name does not stop the unregistered-tab check (4031)
_texts, _ = O.orphan_tabs([], {None: {"status": "idle", "idle_s": 4000}, "owner-task-7002": {"status": "idle", "idle_s": 4000}}, [])
assert len(_texts) == 1 and "owner-task-7002" in _texts[0], _texts
print("ok 5200 nameless")

# ---- #5200: the watchdog step itself: the idle clock survives a watchdog restart, a nameless terminal is harmless, and the window (transcript) is read
_clock = [1_900_000_000.0]
_real_time, W.time = W.time, __import__("types").SimpleNamespace(time=lambda: _clock[0], strftime=__import__("time").strftime, sleep=__import__("time").sleep)
_logs, _hc, _rows = [], [], []
W.log = _logs.append; W.alarm = lambda *a, **k: None
RR.hc = lambda *a, **k: (_hc.append(a) or (0, ""))
W.windows = lambda: list(_rows)
_rows[:] = [{"name": "owner-task-9001", "state": "live", "status": "idle"}, {"state": "live", "status": "idle"}]
RR.RUNS = W.R.RUNS = Path_ = __import__("pathlib").Path(tempfile.mkdtemp(prefix="wd5200-")); O.RUNS = Path_
def _restart_and_tick(after_s):
    _clock[0] += after_s; W._otask.clear(); W._otask.update(last=0.0, idle={}); W.owner_task_tick()
    return json.load(open(Path_ / "owner_task.json"))
startup._cache = lambda: gh_run
assert _restart_and_tick(0)["alarms"] == []
_rows_saved, _rows[:] = list(_rows), []; _restart_and_tick(60); _rows[:] = _rows_saved      # herdr unreadable once: the clock is kept
_al = _restart_and_tick(900)["alarms"]; assert [a["kind"] for a in _al] == ["idle"] and "16 min" in _al[0]["text"], ("the idle time survives a restart", _al)
assert not [l for l in _logs if "orphans" in l], _logs
print("ok 5200 idle clock")
_pj = __import__("pathlib").Path(tempfile.mkdtemp(prefix="pj5200-")); os.environ["CLAUDE_PROJECTS"] = str(_pj)
import handoff as _H, usage_entities as _UE2, datetime as _dt
_mc = W.R.CFG.get("main_checkout", str(W.R.ROOT))
_dir = _pj / _H.slug(_mc); _dir.mkdir(parents=True)
def _iso(t): return _dt.datetime.fromtimestamp(t, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def _transcript(owner_ago_s):
    first = "Owner task: run it (issue #9003; branch lane/9003; x)"
    lines = [{"type": "user", "timestamp": _iso(_clock[0] - 7200), "message": {"content": first}},
             {"type": "user", "timestamp": _iso(_clock[0] - owner_ago_s), "message": {"content": "one more thing"}},
             {"type": "assistant", "timestamp": _iso(_clock[0] - 700), "message": {"content": [{"type": "text", "text": "All merged.\nRESULT: DONE"}]}}]
    f = _dir / "s9003.jsonl"; f.write_text("".join(json.dumps(x) + "\n" for x in lines)); os.utime(f, (_clock[0] - 700,) * 2)
startup._cache = lambda: {"open": [{"number": 9003, "state": "OPEN", "labels": lbl("owner-worker"), "comments": []}], "closed": [],
                          "prs": [{"number": 9, "state": "MERGED", "headRefName": "lane/9003", "mergedAt": "2026-12-09T10:00:00Z"}]}
_rows[:] = [{"name": "owner-task-9003", "state": "live", "status": "done"}]
_restart_and_tick(60); _hc.clear()
_clock[0] += 660; _transcript(owner_ago_s=800); _restart_and_tick(0)
assert not [c for c in _hc if c[0] in ("kill", "rm")], ("the owner wrote 13 min ago: kept", _hc)
_transcript(owner_ago_s=3600); _restart_and_tick(60)
assert [c[:2] for c in _hc if c[0] in ("kill", "rm")] == [("kill", "owner-task-9003"), ("rm", "owner-task-9003")], _hc
W.time = _real_time
print("ok 5200 watchdog close")

# #5660: a server without the herdr app: `start --where local` skips the tab naming and ends as started, with its `started` log line
import runner as R, fast_path as F, recover
srv, said, app_calls = tempfile.mkdtemp(prefix="srv-test-"), io.StringIO(), []
def srv_run(cmd, **k):
    if cmd[0] == R.HERDR_APP: app_calls.append(cmd); raise FileNotFoundError(cmd[0])
    return 0, "https://github.com/o/r/issues/9100"
saved = (R.run, R.gh, R.hc, R.HERDR_APP, R.label_pick, F._owner_id, O.RUNS)
R.run, R.gh, R.HERDR_APP = srv_run, lambda *a, **k: (0, ""), os.path.join(srv, "herdr-app")
R.hc = lambda *a, **k: (0, "owner-task-9100" if a[0] == "ls" else "")
R.label_pick, F._owner_id, O.RUNS = lambda n: ("sonnet", "medium"), lambda: OWN, O.Path(srv)
with contextlib.redirect_stdout(said): rc = O.main(["start", "--where", "local", "--quote", "do the server task", "do the server task"])
rows = O.parse_log((O.Path(srv) / O.LOG).read_text(encoding="utf-8"))
R.run, R.gh, R.hc, R.HERDR_APP, R.label_pick, F._owner_id, O.RUNS = saved
assert rc == 0 and "started without a Herdr tab: hc attach owner-task-9100" in said.getvalue(), (rc, said.getvalue())
assert [r["outcome"] for r in rows] == ["started"] and not app_calls[1:], (rows, app_calls)      # the one call: the space lookup
print("ok 5660")

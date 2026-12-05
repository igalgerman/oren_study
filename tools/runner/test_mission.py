"""#2019 mission.py: one status line per owner topic, the stall alarm (ready work + 60 min without a step), the daily owner line, the credit target, and the
wiring (startup.py state, console 'now' payload). Run: python3 tools/runner/test_mission.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calendar, time
import mission as M

NOW = calendar.timegm((2026, 12, 4, 12, 0, 0))
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def op(n, labels, body="", comments=()): return {"number": n, "labels": [{"name": x} for x in labels], "body": body, "comments": list(comments)}
def cl(n, t): return {"number": n, "closedAt": iso(t)}
T = {"a": {"name": "Alpha", "issues": [1, 2, 3, 4], "owner": "orchestrator"}, "b": {"name": "Beta", "issues": [10, 11], "owner": "orchestrator"}}
cache = {"open": [op(2, ["ready-for-agent"]), op(3, ["ready-for-agent"], "Blocked by: #2"), op(4, ["ready-for-human"]), op(10, ["ready-for-human"]), op(11, ["in-progress"], "Blocked by: #10")],
         "closed": [cl(1, NOW - 30 * 60)], "prs": []}

# status line: percent, next, blocker, owner
s = M.status("a", cache, NOW, T)
assert (s["pct"], s["done"], s["total"], s["next"], s["ready"]) == (25, 1, 4, 2, 1), s
assert s["line"] == "Alpha: 25% (1/4), next #2, blocker none, owner orchestrator", s["line"]
b = M.status("b", cache, NOW, T)
assert b["ready"] == 1 and b["blocker"] == "none", b          # an in-progress issue is work in flight, not a blocker
c2 = {**cache, "open": [op(10, ["ready-for-human"]), op(11, ["ready-for-agent"], "Blocked by: #10")]}
b = M.status("b", c2, NOW, T); assert b["blocker"] == "#10 (owner)" and b["owner"] == "owner" and b["ready"] == 0, b
c3 = {**cache, "open": [op(2, ["ready-for-agent"], "Blocked by: #3"), op(3, [], "Blocked by: #2")]}
assert M.status("a", c3, NOW, T)["blocker"] == "#3"
assert M.status("a", {"open": [], "closed": [cl(n, NOW) for n in (1, 2, 3, 4)]}, NOW, T)["pct"] == 100
# real topics exist and read an empty cache without failing
assert [x["key"] for x in M.all_status({}, NOW)] == ["credit", "repos", "dot-slack"]
# last progress: close, RESULT comment, merged PR
c4 = {**cache, "open": [op(2, ["in-progress"], comments=[{"createdAt": iso(NOW - 5 * 60), "body": "RESULT: DONE x"}])], "prs": [{"mergedAt": iso(NOW - 2 * 60), "body": "Fixes #3"}]}
assert M.status("a", c4, NOW, T)["last"] == NOW - 2 * 60

# #2021 stall: ready work, no lane, 60 min -> 'start' once; a merge or a lane re-arms it; a running lane is no stall; owner-only -> ONE todo
st = {}; old = {**s, "last": NOW - 61 * 60}
assert s["startable"] == [2] and s["running"] == 0
assert M.decide_stall(NOW, {**s, "last": NOW - 59 * 60}, {}) == "no"
assert M.decide_stall(NOW, old, st) == "start" and M.decide_stall(NOW + 600, old, st) == "no", "not again"
assert M.decide_stall(NOW + 7200, {**old, "last": NOW + 100}, st) == "start", "a merge re-arms"
assert M.decide_stall(NOW, {**old, "running": 1}, {}) == "no", "a running lane: no start"
st = {}; assert M.decide_stall(NOW, {**old, "running": 1}, st) == "no" and M.decide_stall(NOW + 3000, old, st) == "no", "the lane counts as activity"
assert M.decide_stall(NOW + 3700, old, st) == "start" and M.decide_stall(NOW + 3800, old, st) == "no"
assert M.decide_stall(NOW, {**old, "ready": 0, "startable": []}, {}) == "no"
st = {}; own = {**b, "last": NOW - 90 * 60}
assert M.decide_stall(NOW, own, st) == "todo" and M.decide_stall(NOW, own, st) == "no"
assert M.decide_stall(NOW, {**old, "done": 4}, {}) == "no", "a finished topic never alarms"
assert M.topics({}) is M.TOPICS and M.topics({"mission": {"topics": {"x": {"name": "X", "issues": [5]}}}}) == {"x": {"name": "X", "issues": [5], "owner": "orchestrator"}}
import tomllib; _cfg = tomllib.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.toml"), "rb"))
assert list(M.topics(_cfg)) == ["credit", "repos", "dot-slack"] and M.topics(_cfg)["credit"]["issues"] == [1988, 2005, 2006], "the topic table is in config.toml"

# tick: a stale step starts exactly one issue (express) + one inspector line; running lane / recent merge: none; a second tick: no repeat
insp, owner, todos, started = [], [], [], []
stale = {"open": [op(2, ["ready-for-agent"]), op(10, ["ready-for-human"])], "closed": [cl(1, NOW - 3 * 3600), cl(11, NOW - 2 * 3600)], "prs": []}
st = {}
M.tick(stale, NOW, st, insp.append, owner.append, lambda k, t: todos.append((k, t)), eta_text=lambda n: "today 21:00 (3 ahead)", topics=T, start=started.append)
assert started == [2] and len(insp) == 1 and "#2" in insp[0] and "express" in insp[0], (started, insp)
assert not any("no step for" in o for o in owner) and any(o.startswith("Alpha: done today 1, next #2, ETA today 21:00") for o in owner), "the owner only gets the daily line"
assert [k for k, _ in todos] == ["b"] and len(st["lines"]) == 2 and st["daily"] == "2026-12-04"
n = len(owner); M.tick(stale, NOW + 600, st, insp.append, owner.append, lambda k, t: None, topics=T, start=started.append)
assert started == [2] and len(insp) == 1 and len(owner) == n, "second tick: no repeat"
run = {**stale, "open": [op(2, ["ready-for-agent"]), op(3, ["in-progress"]), op(10, ["ready-for-human"])]}
i2, s2 = [], []; M.tick(run, NOW, {}, i2.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=s2.append); assert not s2 and not i2, "a running lane: nothing"
recent = {**stale, "closed": [cl(1, NOW - 10 * 60)]}
M.tick(recent, NOW, {}, i2.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=s2.append); assert not s2 and not i2, "a recent merge: nothing"
def boom(_): raise OSError("hc down")
st = {}; M.tick(stale, NOW, st, boom, owner.append, lambda *a: None, topics=T, start=started.append)
insp.clear(); M.tick(stale, NOW + 60, st, insp.append, owner.append, lambda *a: None, topics=T, start=started.append); assert len(insp) == 1, "a failed send is retried"
st = {}; ob = {"open": [op(10, ["ready-for-human"]), op(11, ["ready-for-agent"], "Blocked by: #10")], "closed": [cl(1, NOW - 9000)]}
M.tick(ob, NOW, st, insp.append, owner.append, lambda k, t: todos.append((k, t)), topics={"b": T["b"]}, start=started.append)
assert len(todos) == 2 and todos[1][0] == "b" and "#10" in todos[1][1], todos
# progress: ONE line per merged topic issue (the first tick only records)
st = {}; pl = []
M.tick({"open": [op(2, ["in-progress"])], "closed": [cl(1, NOW - 600)], "prs": []}, NOW, st, pl.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=started.append); assert not pl, "first tick records"
M.tick({"open": [], "closed": [cl(1, NOW - 600), cl(2, NOW - 60)], "prs": []}, NOW + 30, st, pl.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=started.append)
assert len(pl) == 1 and "#2 merged" in pl[0] and "(2/4)" in pl[0], pl
M.tick({"open": [], "closed": [cl(1, NOW - 600), cl(2, NOW - 60)], "prs": []}, NOW + 60, st, pl.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=started.append); assert len(pl) == 1, "no repeat"
# daily line: closed today counts
ds = M.day_start(NOW); assert 0 <= NOW - ds < 86400
tl = {**M.status("a", {"open": [], "closed": [cl(1, NOW - 60)]}, NOW, T)}
assert M.daily_line(tl, ds).startswith("Alpha: done today 1, next -, ETA no ETA")

# credit target: 3 days in a row within 15 percent of the need
st = {}
def day(d, spent): return M.credit_target(st, {"need_per_day": 10.0, "spent_24h": spent}, d)
assert day("2026-12-01", 9) == (False, 1) and day("2026-12-02", 11.4) == (False, 2) and day("2026-12-03", 11.6) == (False, 0)
assert day("2026-12-04", 10) == (False, 1) and day("2026-12-05", 8.6) == (False, 2) and day("2026-12-06", 10)[0] is True

# state file + the readers (startup.py state, console 'now' payload)
M.save_state(st2 := {"lines": ["Alpha: 25% (1/4), next #2, blocker none, owner orchestrator"]})
assert M.lines() == st2["lines"] and M.console_text().startswith("Alpha")
import startup as S
assert "mission: Alpha: 25%" in S.live_state(cache={"prs": [], "open": []}, gh=lambda *a: (1, ""), runs=TMP), "startup.py state shows the mission lines"
import console_now as CN
p = CN.payload("o/r", {}, "", False, "", mission=M.console_text())
assert p["state"]["mission"].startswith("Alpha: 25%")
assert CN.payload("o/r", {}, "", False, "")["state"]["mission"] == ""
print("test_mission ok")

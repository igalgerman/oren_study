"""#3731: governor gap check every 5 min (gap_check.py). Run: python3 tools/runner/test_gap_check.py
Seams: explain() (reason codes, pure), tick() (modes OK / EXPLAINED / HELD, remedies, alerts; every effect injected), governor_cap() (the request the governor honours)."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar, json
from pathlib import Path
import gap_check as G

NOON = calendar.timegm((2026, 12, 12, 10, 0, 0))     # 12:00 Israel (UTC+2 in December)
NIGHT = calendar.timegm((2026, 12, 12, 0, 30, 0))    # 02:30 Israel

def snap(wanted=24, startable=40, running=0, tasks=None, **glob):
    """a collected snapshot; tasks = {issue: facts}; default: `startable` bare tasks (no known reason)."""
    t = tasks if tasks is not None else {n: {} for n in range(1, startable + 1)}
    return {"wanted": wanted, "startable": len(t), "running": running, "tasks": t, "global": glob}

class Env:
    """every effect injected: what was logged, alerted, remedied; the world can change between ticks."""
    def __init__(self, runs=None):
        self.runs = Path(runs or tempfile.mkdtemp(prefix="gap-")); self.logs, self.alerts, self.remedies = [], [], []
        self.world = snap(); self.fixed_by = {}              # fixed_by: remedy name -> world after that remedy
    def remedy(self, name):
        self.remedies.append(name)
        if name in self.fixed_by: self.world = self.fixed_by[name]
        return True
    def tick(self, now, **kw):
        return G.tick(now, self.runs, lambda: self.world, {n: (lambda n=n: self.remedy(n)) for n in G.REMEDIES.values()},
                      lambda text, push: self.alerts.append((text, push)), self.logs.append, settle=lambda: None, **kw)

# ---------- explain: every unstarted task gets ONE reason code ----------
s = snap(tasks={1: {"same_file": True}, 2: {"blocked_by": True}, 3: {"wait_review": True}, 4: {"wait_merge": True}, 5: {}}, frozen=False, cap=False)
ex = G.explain(s)
assert [ex["per_task"][n] for n in (1, 2, 3, 4)] == ["SAME-FILE", "BLOCKED-BY", "WAIT-REVIEW", "WAIT-MERGE"], ex
assert ex["per_task"][5] == "UNKNOWN" and ex["bad"] and ex["codes"] == ["UNKNOWN"]
g = G.explain(snap(tasks={1: {}, 2: {}}, frozen=True))
assert set(g["per_task"].values()) == {"FREEZE"} and not g["bad"]               # a global GOOD reason explains the bare tasks
for flag, code in (("pace_brake", "PACE-BRAKE"), ("usage_reset", "USAGE-RESET"), ("cap", "CAP")):
    assert set(G.explain(snap(tasks={1: {}}, **{flag: True}))["per_task"].values()) == {code}
b = G.explain(snap(tasks={1: {}, 2: {"same_file": True}}, gh_read_failed=True, poller_dead=True))
assert b["per_task"] == {1: "GH-READ-FAILED", 2: "SAME-FILE"} and b["bad"]
assert b["codes"] == ["GH-READ-FAILED", "POLLER-DEAD"], b          # the incident key: every active BAD flag, even when a task shows only the first; GOOD codes of other tasks are not in it
assert G.explain(snap(tasks={1: {}}, usage_read_failed=True))["per_task"][1] == "USAGE-READ-FAILED"
assert G.explain(snap(tasks={1: {}}, start_crash=[1]))["per_task"][1] == "START-CRASH"
# #4249: a killed pass and the factory share cap are named, never UNKNOWN
assert G.explain(snap(tasks={1: {}}, pass_killed=True))["per_task"][1] == "PASS-KILLED" and G.explain(snap(tasks={1: {}}, pass_killed=True))["bad"]
assert G.explain(snap(tasks={1: {}}, factory_cap=True))["per_task"][1] == "FACTORY-CAP" and not G.explain(snap(tasks={1: {}}, factory_cap=True))["bad"]
assert G.REMEDIES["PASS-KILLED"] == "restart_poller"
import tempfile as _tf, json as _js
_r = Path(_tf.mkdtemp(prefix="gap-pass-"))
def _pass(at, step="", code=""): (_r / "pass.json").write_text(_js.dumps({"at": at, "step": step, "code": code}))
_pass(NOON - 7200); assert G.pass_flags(_r, NOON) == {"pass_killed": True, "factory_cap": False}      # the last pass is old: it was killed
_pass(NOON - 60, step="factory cap holds 2 ready issue(s) (#1, #2), limit 40% factory starts (7 d)"); assert G.pass_flags(_r, NOON) == {"pass_killed": False, "factory_cap": True}
_pass(NOON - 60); assert G.pass_flags(_r, NOON) == {"pass_killed": False, "factory_cap": False}
assert G.pass_flags(Path(_tf.mkdtemp(prefix="gap-nopass-")), NOON) == {"pass_killed": False, "factory_cap": False}      # no file: nothing claimed
assert G.gap(snap(wanted=24, startable=40, running=0)) == 24 and G.gap(snap(wanted=5, startable=3, running=1)) == 2 and G.gap(snap(wanted=2, startable=9, running=3)) == -1

# ---------- no gap, or the first check with a gap: nothing happens ----------
e = Env(); e.world = snap(wanted=3, startable=3, running=3, tasks={})
assert e.tick(NOON)["mode"] == "OK" and not e.alerts and not e.logs
e = Env(); e.world = snap(tasks={1: {"same_file": True}})
assert e.tick(NOON)["mode"] == "OK" and not e.logs and not e.remedies           # gap > 0 once: wait for the second check

# ---------- all GOOD: EXPLAINED, request lowered to what can run, one log line, no alert ----------
e = Env(); e.world = snap(wanted=24, running=2, tasks={1: {"same_file": True}, 2: {"blocked_by": True}, 3: {}}, frozen=True)
e.tick(NOON); st = e.tick(NOON + 300)
assert st["mode"] == "EXPLAINED" and st["request"] == 2 and not e.alerts and not e.remedies, st    # frozen explains task 3 too: nothing can run beyond the running 2
assert len(e.logs) == 1 and "EXPLAINED" in e.logs[0] and "SAME-FILE" in e.logs[0]
e.tick(NOON + 600); assert len(e.logs) == 1                                      # same set: no second line
assert G.governor_cap(e.runs, NOON + 700) == 2
e.world = snap(wanted=24, running=2, tasks={1: {"same_file": True}, 2: {"blocked_by": True}, 3: {}})     # the freeze ends: task 3 is unexplained -> the set changes
e.tick(NOON + 900); assert e.logs and G.governor_cap(e.runs, NOON + 900) in (None, 2)
e = Env(); e.world = snap(wanted=24, running=1, tasks={1: {"same_file": True}, 2: {}, 3: {}}, cap=False); e.world["global"] = {}
e.world["tasks"][2] = {"core_full": True}; e.world["tasks"][3] = {"core_full": True}
e.tick(NOON); st = e.tick(NOON + 300)
assert st["mode"] == "EXPLAINED" and st["request"] == 1 and "CAP" in e.logs[0], (st, e.logs)             # a core-limit full task is a CAP reason

# the gap closes by itself: back to OK, request removed
e.world = snap(wanted=1, startable=1, running=1, tasks={}); st = e.tick(NOON + 600)
assert st["mode"] == "OK" and G.governor_cap(e.runs, NOON + 600) is None

# ---------- a BAD reason: its fixed remedy, then verify; a worked remedy ends the incident ----------
e = Env(); e.world = snap(tasks={1: {}, 2: {}}, usage_read_failed=True)
e.fixed_by["refresh_usage"] = snap(wanted=24, running=2, tasks={})
e.tick(NOON); st = e.tick(NOON + 300)
assert e.remedies == ["refresh_usage"] and st["mode"] == "OK" and not e.alerts, (e.remedies, st)
assert any("worked" in l for l in e.logs)
want = {"GH-READ-FAILED": "backoff_retry", "POLLER-DEAD": "restart_poller", "START-CRASH": "restart_poller", "USAGE-READ-FAILED": "refresh_usage", "PASS-KILLED": "restart_poller"}
assert G.REMEDIES == want, G.REMEDIES

# at most 3 per incident: three failed remedies -> HELD, one alert, request = running
e = Env(); e.world = snap(running=1, tasks={1: {}, 2: {}}, poller_dead=True)
for k in range(8): e.tick(NOON + 300 * k, )
assert e.remedies == ["restart_poller"] * 3, e.remedies
assert len(e.alerts) == 1 and "HELD" in e.alerts[0][0] and e.alerts[0][1] is True    # daytime: push allowed
st = G.load(e.runs); assert st["mode"] == "HELD" and st["request"] == 1
assert G.governor_cap(e.runs, NOON + 3000) == 1                                      # HELD: request = running, no more remedies
assert any("remedy" in l for l in e.logs)

# an UNKNOWN reason has no remedy: held at once (after the second check)
e = Env(); e.world = snap(running=0, tasks={1: {}})
e.tick(NOON); st = e.tick(NOON + 300)
assert st["mode"] == "HELD" and not e.remedies and len(e.alerts) == 1

# ---------- HELD: one reminder after 4 h, no push at night ----------
e = Env(); e.world = snap(tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NOON + 300 * k)
assert len(e.alerts) == 1
e.tick(NOON + 4 * 3600 - 600); assert len(e.alerts) == 1                              # not yet
e.tick(NOON + 4 * 3600 + 1500); assert len(e.alerts) == 2 and "still" in e.alerts[1][0].lower()
e.tick(NOON + 9 * 3600); assert len(e.alerts) == 2                                     # ONE reminder only
e = Env(); e.world = snap(tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NIGHT + 300 * k)
assert len(e.alerts) == 1 and e.alerts[0][1] is False                                # night: the alert is told, never pushed to the phone

# ---------- the incident key is the set of codes, not task ids ----------
e = Env(); e.world = snap(tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NOON + 300 * k)
assert len(e.alerts) == 1
e.world = snap(tasks={7: {}, 8: {}, 9: {}}, poller_dead=True)                         # other task ids, same codes: still the same held incident
e.tick(NOON + 3000); assert G.load(e.runs)["mode"] == "HELD" and len(e.alerts) == 1 and e.remedies == ["restart_poller"] * 3
# HELD ends when the set changes ...
e.world = snap(tasks={7: {}}, usage_read_failed=True); st = e.tick(NOON + 3300)
assert st["mode"] != "HELD" and G.governor_cap(e.runs, NOON + 3300) is None
# ... when a worker starts ...
e = Env(); e.world = snap(running=0, tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NOON + 300 * k)
assert G.load(e.runs)["mode"] == "HELD"
e.world = snap(running=1, tasks={1: {}}, poller_dead=True); st = e.tick(NOON + 2000)
assert st["mode"] == "OK" and G.governor_cap(e.runs, NOON + 2000) is None
# ... and on a manual clear
e = Env(); e.world = snap(running=0, tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NOON + 300 * k)
G.clear(e.runs); st = e.tick(NOON + 2000)
assert st["mode"] != "HELD" and G.governor_cap(e.runs, NOON + 2000) is None

# ---------- 6 remedies a day ----------
e = Env(); e.world = snap(tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NOON + 300 * k)            # incident 1: 3 remedies, HELD
G.clear(e.runs)
for k in range(6, 12): e.tick(NOON + 300 * k)        # incident 2: 3 more
G.clear(e.runs)
for k in range(12, 20): e.tick(NOON + 300 * k)       # budget of the day is used: no 7th remedy, straight to HELD
assert len(e.remedies) == 6, e.remedies
assert G.load(e.runs)["mode"] == "HELD"
e.remedies.clear(); G.clear(e.runs)
for k in range(0, 6): e.tick(NOON + 86400 + 300 * k)  # next day: the budget is back
assert e.remedies == ["restart_poller"] * 3

# ---------- the 12 Dec 15:15 case: 0 running, 24 allowed, 40 startable, reads refused, poller gone ----------
e = Env(); e.world = snap(wanted=24, running=0, tasks={n: {} for n in range(100, 140)}, gh_read_failed=True, poller_dead=True)
assert G.gap(e.world) == 24 and len(e.world["tasks"]) == 40
e.tick(NOON); e.tick(NOON + 300)
assert e.remedies == ["backoff_retry", "restart_poller"], e.remedies               # a remedy per BAD code, not silence
# never silent: after the budget the owner side hears ONE alert
for k in range(2, 8): e.tick(NOON + 300 * k)
assert len(e.alerts) == 1 and "GH-READ-FAILED" in e.alerts[0][0] and "POLLER-DEAD" in e.alerts[0][0]

# ---------- the governor honours the request, and an old one expires ----------
runs = Path(tempfile.mkdtemp()); G.save(runs, {"mode": "EXPLAINED", "request": 2, "at": NOON})
assert G.governor_cap(runs, NOON + 60) == 2 and G.governor_cap(runs, NOON + 3 * 3600) is None      # the thread died: the cap lapses
assert G.governor_cap(Path(tempfile.mkdtemp()), NOON) is None
gv = G.apply_cap({"lanes": 24, "stop": False}, runs, NOON + 60)
assert gv["lanes"] == 2 and gv["gap_uncapped"] == 24 and gv["lane_rule"].startswith("gap check")
assert G.apply_cap({"lanes": 1, "stop": False}, runs, NOON + 60)["lanes"] == 1                      # never raises the count
assert G.apply_cap({"lanes": 0, "stop": True}, runs, NOON + 60)["lanes"] == 0

# ---------- a new reasonless task after EXPLAINED: no HELD, no alert, no cap (the check's own cap may be why it did not start) ----------
e = Env(); e.world = snap(wanted=24, running=1, tasks={1: {"same_file": True}, 2: {"blocked_by": True}})
e.tick(NOON); assert e.tick(NOON + 300)["mode"] == "EXPLAINED" and G.governor_cap(e.runs, NOON + 300) == 1
e.world = snap(wanted=24, running=1, tasks={1: {"same_file": True}, 2: {"blocked_by": True}, 3: {}})      # task 3 became startable
st = e.tick(NOON + 600)
assert st["mode"] == "OK" and not e.alerts and not e.remedies and G.governor_cap(e.runs, NOON + 600) is None, (st, e.alerts)
assert "reasons changed" in e.logs[-1]
st = e.tick(NOON + 900)                                         # judged on the second check, after one uncapped pass: UNKNOWN has no remedy
assert st["mode"] == "HELD" and len(e.alerts) == 1
e = Env(); e.world = snap(wanted=24, running=1, tasks={1: {"same_file": True}, 2: {}, 3: {}}, frozen=True)
e.tick(NOON); assert e.tick(NOON + 300)["mode"] == "EXPLAINED"
e.world = snap(wanted=24, running=2, tasks={1: {"same_file": True}, 2: {}, 3: {}}, frozen=True)                   # a worker started meanwhile: still explained, no alert
assert e.tick(NOON + 600)["mode"] != "HELD" and not e.alerts

# ---------- #5151: UNKNOWN alone alerts but never lowers the lane request ----------
e = Env(); e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}})
for k in range(2): st = e.tick(NOON + 300 * k)
assert st["mode"] == "HELD" and len(e.alerts) == 1 and st["request"] is None and G.governor_cap(e.runs, NOON + 300) is None, st
assert "no lane cap" in e.alerts[0][0].lower(), e.alerts[0][0]
st = e.tick(NOON + 4 * 3600 + 600); assert len(e.alerts) == 2 and st["request"] is None and "no lane cap" in e.alerts[1][0].lower(), (st, e.alerts)
assert G.apply_cap({"lanes": 3, "stop": False}, e.runs, NOON + 4 * 3600 + 600)["lanes"] == 3
# ---------- #5151: lanes just raised and no runner pass finished since: no HELD, and the check's own cap is lifted ----------
e = Env(); e.world = {**snap(wanted=1, running=1, tasks={}), "pass_at": NOON - 60}
e.tick(NOON)
e.world = {**snap(wanted=3, running=1, tasks={1: {}, 2: {}}), "pass_at": NOON - 60}
for k in (1, 2, 3): st = e.tick(NOON + 300 * k)
assert st["mode"] == "OK" and not e.alerts and G.governor_cap(e.runs, NOON + 900) is None, (st, e.alerts)
e.world["pass_at"] = NOON + 1000                                      # a pass finished after the raise: judged again, two checks in a row
assert e.tick(NOON + 1200)["mode"] == "OK" and not e.alerts
assert e.tick(NOON + 1500)["mode"] == "HELD" and len(e.alerts) == 1
e = Env(); e.world = snap(wanted=1, running=1, tasks={}); e.tick(NOON)       # no pass ever finishes: the wait ends after RAISE_GRACE_S, never silent for ever
e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}})
for k in range(1, 8): e.tick(NOON + 300 * k)
assert len(e.alerts) == 1 and G.RAISE_GRACE_S == 900, e.alerts
e = Env(); e.world = snap(wanted=1, running=1, tasks={1: {"same_file": True}, 2: {"same_file": True}}); e.tick(NOON)   # an EXPLAINED cap never holds down raised lanes
e.world = snap(wanted=2, running=1, tasks={1: {"same_file": True}, 2: {"same_file": True}})
e.tick(NOON + 300); assert e.tick(NOON + 600)["mode"] == "OK"
e.world = {**snap(wanted=2, running=1, tasks={1: {"same_file": True}, 2: {"same_file": True}}), "pass_at": NOON + 700}
e.tick(NOON + 900); assert e.tick(NOON + 1200)["mode"] == "EXPLAINED"
e.world = {**snap(wanted=4, running=1, tasks={1: {"same_file": True}, 2: {"same_file": True}}), "pass_at": NOON + 700}
assert e.tick(NOON + 1500)["mode"] == "OK" and G.governor_cap(e.runs, NOON + 1500) is None

# ---------- #5165: a free lane that waits for a running or next pass: its own reason WAIT-PASS, never UNKNOWN / HELD, never a cap ----------
ex = G.explain(snap(tasks={1: {}, 2: {"same_file": True}}, pass_wait=True))
assert ex["per_task"] == {1: "WAIT-PASS", 2: "SAME-FILE"} and not ex["bad"], ex
assert G.explain(snap(tasks={1: {}}, pass_wait=True, poller_dead=True))["per_task"][1] == "POLLER-DEAD"      # a real fault still wins
e = Env(); e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {"same_file": True}}, pass_wait=True)
for k in range(4): st = e.tick(NOON + 300 * k)
assert st["mode"] == "OK" and "WAIT-PASS" in st["codes"] and not e.alerts and not e.remedies, (st, e.alerts)
assert st["request"] is None and G.governor_cap(e.runs, NOON + 900) is None                  # a cap would hold back the very pass it waits for
assert len(e.logs) == 1 and "WAIT-PASS" in e.logs[0], e.logs
e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}})                                           # the pass is over and nothing explains it: two checks in a row again
assert e.tick(NOON + 1200)["mode"] == "OK" and not e.alerts
assert e.tick(NOON + 1500)["mode"] == "HELD" and len(e.alerts) == 1
e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}}, pass_wait=True)                           # a HELD incident already running stays (no second alarm)
assert e.tick(NOON + 1800)["mode"] == "HELD"
e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}})
assert e.tick(NOON + 2100)["mode"] == "HELD" and len(e.alerts) == 1, e.alerts
G.clear(e.runs); e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}}, pass_wait=True)
assert e.tick(NOON + 2400)["mode"] == "OK"                                                   # a manual clear still ends it
e = Env(); e.world = snap(wanted=1, running=1, tasks={}); e.tick(NOON)                       # lanes just raised (#5151): the same reason
e.world = snap(wanted=3, running=1, tasks={1: {}, 2: {}}); assert e.tick(NOON + 300)["codes"] == ["WAIT-PASS"]

# ---------- #5453: an owner order (override / owner boost rule) is never undercut by the request ----------
import gov_rules as GR
def held(request=1):
    d = Path(tempfile.mkdtemp()); G.save(d, {"mode": "EXPLAINED", "request": request, "at": NOON, "codes": ["SAME-FILE"]}); return d
ovr = lambda mode, n=None: {"override": {"mode": mode, "n": n}}
d = held()
assert G.apply_cap({"lanes": 3, "stop": False, **ovr("lanes", 3)}, d, NOON + 60)["lanes"] == 3                  # the 23 Dec case: cap 3, request 1
assert G.apply_cap({"lanes": 5, "stop": False, **ovr("lanes", 3)}, d, NOON + 60)["lanes"] == 3                  # still lowers to the owner's number, never below
assert G.apply_cap({"lanes": 2, "stop": False, **ovr("lanes", 3)}, d, NOON + 60)["lanes"] == 2                  # never raises (core bounds / a brake already in gv)
for m in ("fast", "save"): assert G.apply_cap({"lanes": 4, "stop": False, **ovr(m)}, d, NOON + 60)["lanes"] == 4, m
assert G.apply_cap({"lanes": 3, "stop": False, **ovr("normal")}, d, NOON + 60)["lanes"] == 1                    # normal = no order
assert G.apply_cap({"lanes": 3, "stop": False, **ovr("lanes", 3)}, d, NOON + 60)["gap_uncapped"] == 3
def rule(d, kind, n, by):
    st, r, text = GR.add_rule(GR.load(d), kind, n, 3, "ordered", by, NOON, quote="q"); assert r, text
    GR.save(st, d)
d = held(); rule(d, "boost", 3, GR.OWNER)
assert G.apply_cap({"lanes": 3, "stop": False}, d, NOON + 60)["lanes"] == 3                                     # owner boost rule alone
assert G.apply_cap({"lanes": 6, "stop": False}, d, NOON + 60)["lanes"] == 3
G.save(d, {"mode": "EXPLAINED", "request": 1, "at": NOON + 4 * 3600})
assert G.apply_cap({"lanes": 3, "stop": False}, d, NOON + 4 * 3600)["lanes"] == 1                               # the rule ended
d = held(); rule(d, "boost", 3, GR.GOVERNOR)
assert G.apply_cap({"lanes": 3, "stop": False}, d, NOON + 60)["lanes"] == 1                                     # the governor agent's boost is no owner order

# ---------- collect(): the real snapshot from the gh cache and the runner files ----------
import time, runner as R, ghcache
runs = Path(os.environ["RUNNER_RUNS"]); now = time.time()
ACC = "\n## Acceptance\n- [ ] a\n- [ ] b\n- [ ] c\n"
mk = lambda n, labels, body="x": {"number": n, "labels": [{"name": l} for l in labels], "body": body + ACC, "state": "OPEN"}
ghcache._save({"ts": now, "prs": [{"number": 90, "state": "OPEN", "headRefName": "lane/11", "body": "Fixes #11", "labels": []}],
               "open": [mk(10, ["ready-for-agent"], "edit tools/runner/aa.py"), mk(11, ["ready-for-agent"]), mk(13, ["ready-for-agent", "P0", "main-red"], "edit tools/runner/aa.py"), mk(12, ["in-progress"], "edit tools/runner/aa.py")]})
(runs / "governor.json").write_text(json.dumps({"lanes": 4, "stop": False, "gap_uncapped": 6, "at": now}))
_fm = R.FACTORY_MAX; R.FACTORY_MAX = 100      # #4349: restored below; #3873: the factory cap also holds infra issues in ready_hold.split; this test is about the gap, so no cap
c = G.collect(R, now, runs)
assert c["wanted"] == 6 and c["running"] == 1 and c["startable"] == 3, c               # the uncapped number, not the capped lanes
assert c["tasks"][10].get("same_file") and c["tasks"][11].get("wait_review") and not c["tasks"][13], c["tasks"]
assert c["global"]["usage_read_failed"] and not c["global"]["gh_read_failed"], c["global"]       # no usage.json in the test runs folder
# #5453: PACE-BRAKE is a reason only while no owner override has switched the brake off
(runs / "pace.json").write_text(json.dumps({"level": "far"}))
brake = lambda: G.collect(R, now, runs)["global"]["pace_brake"]
assert brake()
(runs / "override.json").write_text(json.dumps({"mode": "lanes", "n": 3, "until": now + 3600})); assert not brake()
(runs / "override.json").write_text(json.dumps({"mode": "lanes", "n": 3, "until": now - 1})); assert brake()      # expired
(runs / "override.json").write_text(json.dumps({"mode": "normal", "until": now + 3600})); assert brake()
(runs / "override.json").unlink(); (runs / "pace.json").unlink()
assert not c["global"]["poller_dead"]                                                  # #3289: an idle-exited poller with nothing queued is not dead
import lanes; lanes.queue(runs, {"number": 11})
c = G.collect(R, now, runs); assert c["global"]["poller_dead"]              # a handed-over pick and no live poller = dead
ex = G.explain(c); assert ex["per_task"] == {10: "SAME-FILE", 11: "WAIT-REVIEW", 13: "POLLER-DEAD"} and ex["codes"] == ["POLLER-DEAD", "USAGE-READ-FAILED"], ex
(runs / "usage.json").write_text("{}"); assert not G.collect(R, now, runs)["global"]["usage_read_failed"]
# #5151: running = the lane count (lane_count.counted): a live fix round counts and is no unstarted task; a finished worker does not count
assert G.collect(R, now, runs)["pass_at"] == 0
(runs / "pass.json").write_text(json.dumps({"at": now - 30})); assert G.collect(R, now, runs)["pass_at"] == now - 30; (runs / "pass.json").unlink()
(runs / "fixlock").mkdir(exist_ok=True); (runs / "fixlock" / "13-nohead.json").write_text(json.dumps({"at": now}))
ghcache._save({**json.loads(ghcache.CACHE.read_text()), "ts": now, "prs": [{"number": 93, "state": "OPEN", "headRefName": "lane/13", "headRefOid": "abc", "body": "Fixes #13", "labels": []}]})
c = G.collect(R, now, runs); assert c["running"] == 2 and 13 not in c["tasks"], c
(runs / "12").mkdir(exist_ok=True); (runs / "12" / "worker1.out").write_text("RESULT: DONE x\n")
assert G.collect(R, now, runs)["running"] == 1
(runs / "fixlock" / "13-nohead.json").unlink(); (runs / "12" / "worker1.out").unlink()
# #5165: pass_wait = a pass is running, the last pass started work, or a run freed its lane after the last pass; each at most RAISE_GRACE_S long
wait = lambda: G.collect(R, now, runs)["global"]["pass_wait"]
pj = lambda age, idle="": (runs / "pass.json").write_text(json.dumps({"at": now - age, "idle_cause": idle}))
assert not wait()                                                  # no pass.json, no lock, nothing freed
lock = runs / "pass.lock"
lock.write_text(f"{os.getpid()}\n\n{now - 30}"); assert wait()      # a running pass
lock.write_text(f"{os.getpid()}\n\n{now - 3600}"); assert not wait()      # a hung pass is no excuse
lock.write_text(f"999999999\n\n{now - 30}"); assert not wait()      # a dead holder is no pass
lock.unlink()
pj(120); assert wait()                                             # the last pass started work: the next one takes the rest
pj(3600); assert not wait()
pj(120, "NO-START"); assert not wait()                             # it judged the lanes and started nothing
(runs / "14").mkdir(exist_ok=True); post = runs / "14" / "post_pass"; post.write_text("")
os.utime(post, (now - 60, now - 60)); assert wait()                # a lane freed after that pass: the next pass has not seen it
os.utime(post, (now - 600, now - 600)); assert not wait()          # freed before it
pj(7200, "NO-START"); os.utime(post, (now - 3600, now - 3600)); assert not wait()      # freed too long ago
post.unlink(); (runs / "pass.json").unlink()
(runs / "frozen").write_text("1"); assert G.collect(R, now, runs)["global"]["frozen"]; (runs / "frozen").unlink()
os.utime(ghcache.CACHE, None); ghcache._save({**json.loads(ghcache.CACHE.read_text()), "ts": now - 3600})
assert G.collect(R, now, runs)["global"]["gh_read_failed"]                              # an old cache = the GitHub read failed (the stale list still counts the tasks)
(runs / "governor.json").write_text(json.dumps({"lanes": 4, "stop": True})); assert G.collect(R, now, runs)["wanted"] == 0
ghcache.CACHE.unlink(); assert G.collect(R, now, runs) is None                         # no cache at all: no verdict

# ---------- #5692: a crashed start: the real remedy starts a normal runner pass (it picks the task again with every start check) and queues nothing ----------
rr = Path(tempfile.mkdtemp()); (rr / "pass.json").write_text(json.dumps({"code": "NO-START", "issues": [11, 12], "at": now}))
passes = []; _so, R.spawn_out = R.spawn_out, lambda a, **k: passes.append(a)
real = G.default_remedies(R, rr); real[G.REMEDIES["START-CRASH"]]()
assert passes == [[]] and not lanes.queued(rr), (passes, lanes.queued(rr))
with R.FileLock("pass"): real[G.REMEDIES["START-CRASH"]]()
assert passes == [[]], "a pass already runs: no second one"
R.spawn_out = _so
assert set(G.REMEDIES.values()) == set(real) and not hasattr(G, "requeue_once"), real      # every remedy a reason names exists, and no dead one is left
e = Env(); e.world = snap(tasks={1: {}}, poller_dead=True, start_crash=[1]); e.tick(NOON); e.tick(NOON + 300)
assert e.remedies == ["restart_poller"], e.remedies                                    # two reasons with the same remedy: one pass

# ---------- #3289: the request never goes below the floor of 1 ----------
e = Env(); e.world = snap(running=0, tasks={1: {}}, poller_dead=True)
for k in range(8): e.tick(NOON + 300 * k)
st = G.load(e.runs); assert st["mode"] == "HELD" and st["request"] == 1 and G.governor_cap(e.runs, NOON + 3000) == 1, st      # HELD at running 0 holds 1, never 0
e = Env(); e.world = snap(wanted=24, running=0, tasks={1: {"same_file": True}, 2: {}}, frozen=True)
e.tick(NOON); st = e.tick(NOON + 300); assert st["mode"] == "EXPLAINED" and st["request"] == 1
for reason in ("gh_read_failed", "usage_read_failed", "poller_dead"):                  # every reason code
    e = Env(); e.world = snap(running=0, tasks={1: {}}, **{reason: True})
    for k in range(8): e.tick(NOON + 300 * k)
    assert G.governor_cap(e.runs, NOON + 3000) == 1, reason
assert G.apply_cap({"lanes": 3, "stop": False}, e.runs, NOON + 3000)["lanes"] == 1
(e.runs / G.STATE).write_text(json.dumps({"mode": "HELD", "request": 0, "at": NOON}))   # an old/odd request of 0 is lifted to the floor at the governor too
assert G.apply_cap({"lanes": 3, "stop": False}, e.runs, NOON + 60)["lanes"] == 1
assert G.apply_cap({"lanes": 0, "stop": False}, e.runs, NOON + 60)["lanes"] == 0       # never raises a count (pace brake 0 stays)
assert G.apply_cap({"lanes": 3, "stop": True}, e.runs, NOON + 60)["lanes"] == 3        # a stop is not touched

# ---------- never raises: a broken read is no verdict ----------
e = Env(); e.world = None
assert e.tick(NOON)["mode"] == "OK"
# ---------- #3893: a just-started worker counts as running; an unstartable issue has a named reason ----------
NOWT = 1_000_000.0
ev = [{"event": "start", "issue": 7, "ts": NOWT - 120}, {"event": "start", "issue": 8, "ts": NOWT - 5000},
      {"event": "start", "issue": 9, "ts": NOWT - 60}, {"event": "merged", "issue": 9, "ts": NOWT - 30}]
assert G.just_started(ev, NOWT) == {7}, G.just_started(ev, NOWT)             # 8 is old, 9 already merged
open_ = [{"number": 7, "labels": ["ready-for-agent"]}, {"number": 5, "labels": ["in-progress"]}, {"number": 6, "labels": ["in-progress", "manual"]}]
assert G.running_set(open_, {7}) == {5, 7}                                   # 5 (label) + 7 (just started, label not in the cache yet); manual not counted
assert G.running_set(open_ + [{"number": 7, "labels": ["in-progress"]}], {7}) == {5, 7}   # no double count once the label shows
b = G.blocked_fact("Blocked by: #1, #2", [{"number": 1, "labels": []}])
assert b is True and G.blocked_fact("Blocked by: #3", [{"number": 1, "labels": []}]) is False
# 3 slots wanted, 1 running + 1 just started (counted), 1 blocked task named: gap 0 or only known reasons -> no HELD, no alert
e = Env(); e.world = snap(wanted=3, running=2, tasks={1: {"blocked_by": True}})
e.tick(NOON); e.tick(NOON + 300)
assert e.tick(NOON + 600)["mode"] != "HELD" and not e.alerts, e.alerts
# ---------- #3843: wording says max(running, floor), FLOOR comes from config governor_floor ----------
e = Env(); e.world = snap(tasks={1: {}}, poller_dead=True)
for k in range(6): e.tick(NOON + 300 * k)
assert "max(running, floor 1)" in e.alerts[0][0] and "held at the running count" not in e.alerts[0][0], e.alerts[0][0]
e.tick(NOON + 4 * 3600 + 1500); assert "max(running, floor 1)" in e.alerts[1][0] and "running count" not in e.alerts[1][0], e.alerts[1][0]
import localcfg
assert G.FLOOR == int(localcfg.load(G.HERE).get("governor_floor", 1)), G.FLOOR
R.FACTORY_MAX = _fm
print("test_gap_check: ok")

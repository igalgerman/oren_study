"""#2724: ready issues that cannot start (owner merge-OK on an open PR, core cap full) are not 'work ready'. Run: python3 tools/runner/test_ready_hold.py"""
import os as _o; _D = _o.path.dirname(_o.path.abspath(__file__))
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import ready_hold as RH, runner as _R; _R.FACTORY_MAX = 100   # #3766, #3873: not about the factory cap

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", *labels], "body": body, "createdAt": "2026-12-07T00:00:00Z"}
def pr(n, *labels): return {"number": 900 + n, "state": "OPEN", "headRefName": f"lane/{n}", "body": f"Fixes #{n}", "labels": [{"name": l} for l in labels]}

# a plain ready issue is startable
assert RH.split([iss(1)], [], max_core=1) == {"startable": [1], "owner": [], "core": []}
# an issue whose open PR waits for the owner's merge-OK is held by the owner, not startable
assert RH.split([iss(2)], [pr(2, "owner-merge")], max_core=1) == {"startable": [], "owner": [2], "core": []}
# the issue's own Tier R label too
assert RH.split([iss(3, "no-automerge")], [pr(3)], max_core=1)["owner"] == [3]
# #4408: the label with NO open PR holds nothing (the runner starts it); prs unknown (None) keeps the label rule
assert RH.split([iss(3, "owner-merge")], [], max_core=1) == {"startable": [3], "owner": [], "core": []}
assert RH.split([iss(3, "owner-merge")], None, max_core=1)["owner"] == [3]
# core cap full: a core issue is held by the core limit; a pack issue still starts
r = RH.split([iss(4, "core"), iss(5, "pack")], [], max_core=1, core_held=1)
assert r == {"startable": [5], "owner": [], "core": [4]}, r
# core cap free: it starts
assert RH.split([iss(4, "core")], [], max_core=1, core_held=0)["startable"] == [4]
# Blocked by an open issue: not ready at all (in none of the lists)
assert RH.split([iss(6, body="Blocked by: #1"), iss(1)], [], max_core=1) == {"startable": [1], "owner": [], "core": []}
# main cause: the largest held bucket, 'none' when nothing is held
assert RH.main_cause({"owner": 5, "core": 2, "startable": 1}) == "owner merge-OK on an open PR"
assert RH.main_cause({"owner": 0, "core": 3, "startable": 0}) == "core limit full"
assert RH.main_cause({"owner": 0, "core": 0, "startable": 4}) == "startable work (governor / pass)"
assert RH.main_cause({}) == "none"
print("ok")

# health: a free lane + only owner-held ready work is NOT an idle minute; it is counted under its holder
import health as H, time
class FakeR:
    MAX_CORE = 1
    @staticmethod
    def core_held(): return 0
    @staticmethod
    def core_limit_now(): return 1
    @staticmethod
    def gate(i): return i, []
    import runner as _r
    ready_issues = staticmethod(_r.ready_issues); lane_of = staticmethod(_r.lane_of)
cache = {"open": [{"number": 2, "labels": [{"name": "ready-for-agent"}], "body": ""}], "prs": [pr(2, "owner-merge")]}
assert H.ready_split(cache, FakeR)["owner"] == [2] and H.ready_split(cache, FakeR)["startable"] == []
cache["prs"] = []
assert H.ready_split(cache, FakeR)["startable"] == [2]
now = 1_800_000_000.0
c = {"now": now, "idle_ticks": [now - 300 * i for i in range(2)], "idle_held": [[now - 300 * i, "owner"] for i in range(5)] + [[now - 3000, "core"]]}
assert H.idle_split(c) == {"startable": 10.0, "owner": 25.0, "core": 5.0, "day": 0.0, "main": "owner merge-OK on an open PR"}, H.idle_split(c)
print("ok2")

# review fixes: the LIVE core limit, the split in state.json, the alarm names the holder
import runner as RN
assert "core_limit_now()" in open(_o.path.join(_D, "health.py")).read() and "core_limit_now()" in open(_o.path.join(_D, "watchdog.py")).read() and "R.MAX_CORE" not in open(_o.path.join(_D, "watchdog.py")).read()
r = RH.split([iss(4, "core")], [], max_core=3, core_held=3, runner=RN)       # slot ceiling 8, live limit 3 and full -> held, not startable
assert r["core"] == [4] and r["startable"] == []
import tempfile, json
from pathlib import Path
d = Path(tempfile.mkdtemp()); (d / "health").mkdir()
rows = H.tick(now=now, runs=d, snap=lambda n, r, t, **k: {"now": n, "idle_ticks": [n - 300], "idle_held": [[n - 600, "owner"], [n - 900, "owner"]]})
st = json.loads((d / "health" / "state.json").read_text())
assert st["idle_split"]["main"] == "owner merge-OK on an open PR" and st["idle_split"]["owner"] == 10.0 and st["idle_split"]["startable"] == 5.0, st.get("idle_split")
import usage_alarms as U
s = {}
_, s = U.evaluate({}, 0, [], now, s, live=(0, 1, 4, {"owner": 3, "core": 1}))
out, s = U.evaluate({}, 0, [], now + 3600, s, live=(0, 1, 4, {"owner": 3, "core": 1}))
t = [x for x in out if x[0] == "IDLE-HELD"]
assert t and "owner merge-OK on an open PR" in t[0][1] and "not the governor" in t[0][1], out
assert not [x for x in U.evaluate({}, 0, [], now + 3600, {}, live=(0, 1, 4, {}))[0] if x[0] == "IDLE-HELD"]
# #2726 notes: the hold clock stays when GitHub is unreadable (as stopped_since), and IDLE-HELD reaches the alarm path as info-only
_, s = U.evaluate({}, 0, [], now, {}, live=(0, 1, 4, {"owner": 3}))
_, s = U.evaluate({}, 0, [], now + 600, s, live=None)
assert s.get("held_since") == now, s
_, s = U.evaluate({}, 0, [], now + 700, s, live=(0, 1, 4, {}))
assert "held_since" not in s, s      # a read that shows nothing held still ends the clock
from pathlib import Path
_runs, _ur, _got = Path(tempfile.mkdtemp()), U.RUNS, []
U.RUNS = _runs
(_runs / U.STATE).write_text(__import__("json").dumps({"state": {"held_since": now - 3600}, "at": now - 60}), encoding="utf-8")
try: U.tick(tell=lambda t: None, log=lambda t: None, now=now, alarm=lambda r, sub, t, info=False: _got.append((r, info)), live=(0, 1, 4, {"owner": 3}), hist=[], frozen=False, frozen_s=lambda a, b: 0)
finally: U.RUNS = _ur
assert ("USAGE-IDLE-HELD", True) in _got, _got
# #6839: open PRs that wait on the owner's merge card are not ready issues: no IDLE-HELD ('main holder: none'), no clock
_prs = (0, 1, 4, {"owner": 0, "core": 0, "owner_prs": 2})
_, s = U.evaluate({}, 0, [], now, {}, live=_prs); f, s = U.evaluate({}, 0, [], now + 3600, s, live=_prs)
assert "IDLE-HELD" not in [r for r, _, _ in f] and "held_since" not in s, (f, s)
# ... and they are not added to the count of issues that really are held
_mix = (0, 1, 4, {"owner": 1, "core": 0, "owner_prs": 2})
_, s = U.evaluate({}, 0, [], now, {}, live=_mix); f, s = U.evaluate({}, 0, [], now + 3600, s, live=_mix)
assert "1 ready issue(s) cannot start" in dict((r, t) for r, t, _ in f)["IDLE-HELD"], f
print("ok3")

# round 2: live_idle_data keeps the 3-tuple every caller unpacks; only usage_alarms gets the held counts (live_idle_full)
import sys; sys.argv.append("--dry-run")
import watchdog as W, ghcache, ramp_check, use_it, findwork, idle_kind
fake = {"ts": __import__("time").time(), "open": [{"number": 7, "labels": [{"name": "ready-for-agent"}], "body": "", "createdAt": "2026-12-07T00:00:00Z"},
                 {"number": 8, "labels": [{"name": "ready-for-agent"}], "body": "", "createdAt": "2026-12-07T00:00:00Z"}], "prs": [pr(8, "owner-merge")]}
_view = ghcache.view; _load, _gate, _lim, _held, _tot = ghcache.load, W.R.gate, W.R.core_limit_now, W.R.core_held, W.R.total_lanes
ghcache.load = ghcache.view = lambda *a, **k: fake; W.R.gate = lambda i: (i, []); W.R.core_limit_now = lambda: 1; W.R.core_held = lambda: 0; W.R.total_lanes = lambda: 4
try:
    live, full = W.live_idle_data(), W.live_idle_full()
    assert live == (1, 0, 4), live
    assert full[:3] == live and full[4] == [7] and full[3] == {"owner": 1, "core": 0, "factory": 0}, full      # #6839: no PR count among the held issue counts
    ready, busy, lanes = live                                                              # the shape idle_tick / findwork / ramp / use_it unpack
    findwork.decide(["IDLE"], live, {})                                                    # unpacks 3: no ValueError
    ramp_check.tick(now, {"week_reset": now - 1800}, live, {}, lambda *a: None)
    called = []; use_it.retry_tick(now, {}, live, {}, lambda: called.append(1)); use_it.idle_tick(now, {}, live, now, {}, lambda *a: None)
    seen, _starve_check = [], idle_kind.check
    idle_kind.check = lambda st, busy, allowed, ready, now, why, blocking=None, last_start=None, full_at=None, names=(): seen.append((busy, ready)) or None
    try: W.idle_tick(now)
    finally: idle_kind.check = _starve_check
    assert seen == [(0, 1)], seen                                                          # idle_tick reached the check (no swallowed ValueError)
    import usage_alarms as _UA
    got, _tick, _reload, _last = [], _UA.tick, W.importlib.reload, W._ualarm["last"]
    _UA.tick, W.importlib.reload, W._ualarm["last"] = (lambda *a, **k: got.append(k["live"])), (lambda m: m), 0.0   # reload would undo the stub
    try: W.usage_alarm_tick()
    finally: _UA.tick, W.importlib.reload, W._ualarm["last"] = _tick, _reload, _last
    assert got and len(got[0]) == 5 and got[0][3]["owner"] == 1, got                       # IDLE-HELD still gets the held counts
finally:
    ghcache.view = _view; ghcache.load, W.R.gate, W.R.core_limit_now, W.R.core_held, W.R.total_lanes = _load, _gate, _lim, _held, _tot
print("ok4")

# #2730: an issue whose PR waits for the owner's merge-OK is owner-held with NO label on the PR (the runner's hold file)
r = RH.split([iss(20), iss(21)], [pr(20)], max_core=1, waits=lambda n: n == 20)
assert r == {"startable": [21], "owner": [20], "core": []}, r
import runner as _RN
(_RN.RUNS / "22").mkdir(parents=True, exist_ok=True); (_RN.RUNS / "22" / "merge_ok_hold").write_text("{}")
assert RH.split([iss(22)], [pr(22)], max_core=1, runner=_RN)["owner"] == [22]       # the default rule reads the real hold file
# #2730: LANES IDLE counts only startable work: owner-held and core-held issues are not 'ready'
fake2 = {"ts": __import__("time").time(), "open": [{"number": n, "labels": [{"name": "ready-for-agent"}] + [{"name": "core" if n == 31 else "pack"}], "body": "", "createdAt": "2026-12-07T00:00:00Z"} for n in (30, 31, 32)], "prs": [pr(30)]}
ghcache.load = ghcache.view = lambda *a, **k: fake2; W.R.gate = lambda i: (i, []); W.R.total_lanes = lambda: 4; W.R.core_held = lambda: 1; W.R.core_limit_now = lambda: 1
_rs = W.R._resume_file; W.R._resume_file = lambda n, name: (_RN.RUNS / "22" / "merge_ok_hold") if (n == 30 and name == "merge_ok_hold") else _rs(n, name)
try:
    assert W.live_idle_data() == (1, 0, 4), W.live_idle_data()        # 30 owner-held (no label), 31 core-held, only 32 is ready
    seen = []; idle_kind.check = lambda st, busy, allowed, ready, now, why, blocking=None, last_start=None, full_at=None, names=(): seen.append(ready) or None
    W.idle_tick(now); assert seen == [1], seen
finally:
    W.R._resume_file = _rs; idle_kind.check = _starve_check
    ghcache.view = _view; ghcache.load, W.R.gate, W.R.core_limit_now, W.R.core_held, W.R.total_lanes = _load, _gate, _lim, _held, _tot
print("ok5")

# #2712: F1 (ready wait) also counts only startable work: an owner-held ready issue (open Tier R PR) never starts, so its age is not a wait
from pathlib import Path
class FreeR(FakeR):
    @staticmethod
    def total_lanes(): return 3
import tempfile as _t2
_cache2 = {"open": [{"number": 2, "labels": [{"name": "ready-for-agent"}], "body": ""}, {"number": 3, "labels": [{"name": "ready-for-agent"}], "body": ""}], "prs": [pr(2, "owner-merge")]}
_st2, _rn2 = {}, Path(_t2.mkdtemp())
H.snapshot(now - 7200, _rn2, _st2, cache=_cache2, conf={}, R=FreeR)
_c2 = H.snapshot(now, _rn2, _st2, cache=_cache2, conf={}, R=FreeR)
assert set(_c2["ready_free"]) == {3}, _c2["ready_free"]          # 2 is held by the owner: no F1 clock
assert abs(H.SPECS["F1"]["fn"](_c2) - 120) < .01, H.SPECS["F1"]["fn"](_c2)
_cache2["open"] = _cache2["open"][:1]
_st3 = {}
H.snapshot(now - 7200, _rn2, _st3, cache=_cache2, conf={}, R=FreeR); _c3 = H.snapshot(now, _rn2, _st3, cache=_cache2, conf={}, R=FreeR)
assert H.SPECS["F1"]["fn"](_c3) == 0.0, "only owner-held ready work = no ready wait"
# #2726 notes: the hold clock stays when GitHub is unreadable (as stopped_since), and IDLE-HELD reaches the alarm path as info-only
_, s = U.evaluate({}, 0, [], now, {}, live=(0, 1, 4, {"owner": 3}))
_, s = U.evaluate({}, 0, [], now + 600, s, live=None)
assert s.get("held_since") == now, s
_, s = U.evaluate({}, 0, [], now + 700, s, live=(0, 1, 4, {}))
assert "held_since" not in s, s      # a read that shows nothing held still ends the clock
from pathlib import Path
_runs, _ur, _got = Path(tempfile.mkdtemp()), U.RUNS, []
U.RUNS = _runs
(_runs / U.STATE).write_text(__import__("json").dumps({"state": {"held_since": now - 3600}, "at": now - 60}), encoding="utf-8")
try: U.tick(tell=lambda t: None, log=lambda t: None, now=now, alarm=lambda r, sub, t, info=False: _got.append((r, info)), live=(0, 1, 4, {"owner": 3}), hist=[], frozen=False, frozen_s=lambda a, b: 0)
finally: U.RUNS = _ur
assert ("USAGE-IDLE-HELD", True) in _got, _got
print("ok3")

# #3118: a reason for EVERY open ready-for-agent issue, and one owner line with the same startable count
def lab(n, *labels, body=""): return {"number": n, "labels": list(labels), "body": body, "createdAt": "2026-12-07T00:00:00Z"}
_all = [iss(1, "pack"), iss(2, "in-progress"), iss(3, "blocked"), iss(4, "manual"), iss(5, "later"), iss(6, body="Blocked by: #1"),
        iss(7, "no-automerge"), iss(8, "core"), iss(9, "pack"), lab(10, "bug")]
_why = RH.reasons(_all, [pr(7)], max_core=1, core_held=1)
assert set(_why) == set(range(1, 10)), _why                                  # only ready-labelled issues; none is left without a reason
assert _why[1].startswith("startable") and _why[9].startswith("startable")
assert "running" in _why[2] and "blocked label" in _why[3] and "manual" in _why[4] and "later" in _why[5]
assert "#1" in _why[6] and "owner" in _why[7] and "core limit" in _why[8], _why
_line = RH.owner_line(_all, [pr(7)], max_core=1, core_held=1)
assert _line.startswith("2 issues can run now"), _line                      # 1 and 9 = split()["startable"]
assert RH.owner_line([iss(3, "blocked")], [], max_core=1).startswith("0 issues can run now") and "blocked label" in RH.owner_line([iss(3, "blocked")], [], max_core=1)
print("ok4")

# #3118 round 2: the idle cause names who really holds startable work while lanes are free
assert "governor allows only 2 lanes" in RH.idle_cause(allowed=2, busy=2, total=4, refusal="")
assert RH.idle_cause(allowed=4, busy=1, total=4, refusal="pc-load").startswith("the runner refuses starts: pc-load")
assert "pass" in RH.idle_cause(allowed=4, busy=1, total=4, refusal="") and "no refusal" in RH.idle_cause(allowed=4, busy=1, total=4, refusal="")
# the live report gets the REAL open PR list: an issue whose PR carries owner-merge is held, not startable
_prs = [pr(11, "owner-merge")]
assert RH.owner_line([iss(11, "pack"), iss(12, "pack")], _prs, max_core=1).startswith("1 issue can run now of 2")
assert RH.pr_view([{"number": 5, "state": "open", "head": {"ref": "lane/11"}, "body": "Fixes #11", "labels": [{"name": "owner-merge"}]}]) == \
    [{"number": 5, "state": "OPEN", "headRefName": "lane/11", "body": "Fixes #11", "labels": [{"name": "owner-merge"}]}]
assert RH.owner_held(RH.pr_view([{"number": 5, "state": "open", "head": {"ref": "lane/11"}, "body": "", "labels": [{"name": "owner-merge"}]}])) == {11}
# a cached owner line (the governor status and the idle alarm text): '' when the cache is unreadable, else the same line
assert RH.owner_line_cached(cache={"open": [{"number": 1, "labels": [{"name": "ready-for-agent"}, {"name": "pack"}], "body": ""}], "prs": []}, runner=None).startswith("1 issue can run now of 1")
assert RH.owner_line_cached(cache=None) == ""
print("ok6")

# #3643: a stale cache is not a silent STARVE: one alarm that names the last error and says the check is blind
_al = []; _alarm, _lerr = W.alarm, ghcache.last_error
W.alarm = lambda *a: _al.append(a); ghcache.last_error = lambda: "boom text"; W._ghstale.clear()
ghcache.load = ghcache.view = lambda *a, **k: {"ts": 1.0, "open": []}
try:
    assert W.gh_stale_tick(__import__("time").time()) is True and len(_al) == 1 and "boom text" in _al[0][2] and "cache stale" in _al[0][2], _al
    W.gh_stale_tick(__import__("time").time()); assert len(_al) == 1, "one per episode"
finally:
    W.alarm, ghcache.last_error, ghcache.load = _alarm, _lerr, _load; ghcache.view = _view; W._ghstale.clear()
print("ok #3643 stale alarm")

# #4408: an approver hold (model: true) is the Opus approver's, not the owner's; a refused ('not now') head is not waiting for a card; both are held, not startable
import json as _j
for n, rec in ((40, {"model": True}), (41, {"refused": True}), (42, {})):
    (_RN.RUNS / str(n)).mkdir(parents=True, exist_ok=True); (_RN.RUNS / str(n) / "merge_ok_hold").write_text(_j.dumps(rec))
r = RH.split([iss(40), iss(41), iss(42), iss(43)], [pr(40), pr(41), pr(42)], max_core=1, runner=_RN)
assert r == {"startable": [43], "owner": [42], "core": [], "approver": [40], "refused": [41]}, r
print("ok4408")
# #4408: held_merge_ok writes `refused` into the hold record when the gate is closed by a 'not now'; the next split puts it in "refused"
import merge_ok as _MO, json as _j2
(_RN.RUNS / "50").mkdir(parents=True, exist_ok=True); _f50 = _RN._resume_file(50, "merge_ok_hold")
_f50.write_text(_j2.dumps({"pr": 950, "sha": "a" * 40, "issues": [50]}))
_old_rg, _old_post = _MO.refused_gate, _RN.MERGE_OK_POST
_MO.refused_gate = lambda pr, head, issues, read=None: True; _RN.MERGE_OK_POST = lambda *a: None
try:
    assert _RN.held_merge_ok(50, {"sha": "a" * 40}, gate=lambda *a: "closed") is True
finally: _MO.refused_gate, _RN.MERGE_OK_POST = _old_rg, _old_post
assert _j2.loads(_f50.read_text()).get("refused") is True
assert RH.split([iss(50)], [pr(50)], max_core=1, runner=_RN)["refused"] == [50]
print("ok4408b")
# #4408/#4873: a stuck approver: held_merge_ok drops the model hold (the issue leaves "approver"); the owner card's hold that follows (no model key) lands in "owner"
(_RN.RUNS / "51").mkdir(parents=True, exist_ok=True); _f51 = _RN._resume_file(51, "merge_ok_hold")
_f51.write_text(_j2.dumps({"pr": 951, "sha": "b" * 40, "issues": [51], "model": True}))
assert RH.split([iss(51)], [pr(51)], max_core=1, runner=_RN)["approver"] == [51]
_old = (_RN.model_gate_cleared, _RN.APPROVER_STUCK, _RN._approver_code, _RN.main_moved_while_held)
_RN.model_gate_cleared = lambda *a: False; _RN.APPROVER_STUCK = lambda *a: True; _RN._approver_code = lambda *a: None; _RN.main_moved_while_held = lambda *a: False
try:
    assert _RN.held_merge_ok(51, {"sha": "b" * 40}) is False
finally: _RN.model_gate_cleared, _RN.APPROVER_STUCK, _RN._approver_code, _RN.main_moved_while_held = _old
assert not _f51.exists(), "the stuck approver's model hold is dropped"
assert 51 not in RH.split([iss(51)], [pr(51)], max_core=1, runner=_RN).get("approver", [])
_f51.write_text(_j2.dumps({"pr": 951, "sha": "b" * 40, "issues": [51]}))      # the merge step posts the owner card: a plain hold
_r51 = RH.split([iss(51)], [pr(51)], max_core=1, runner=_RN)
assert _r51["owner"] == [51] and "approver" not in _r51, _r51
print("ok4408c stuck approver")
# #4873: an error inside _mark_refused is logged, not swallowed silently (_f50b: issue 50's hold file again, a new record for PR 952)
_f50b = _RN._resume_file(50, "merge_ok_hold"); _f50b.write_text(_j2.dumps({"pr": 952, "sha": "c" * 40, "issues": [50]}))
def _boom(*a, **k): raise RuntimeError("gate read failed")
_MO.refused_gate = _boom
try: _RN._mark_refused(_f50b, {"pr": 952, "sha": "c" * 40, "issues": [50]})
finally: _MO.refused_gate = _old_rg
assert "gate read failed" in (_RN.RUNS / "runner.log").read_text(encoding="utf-8"), "the swallowed exception is logged"
print("ok4873 mark_refused log")

# #4429: minutes the daily budget stops a start are not startable idle time; a free floor lane still is
gv = {"auto": {"room": 0}}
assert RH.day_limit_held(gv, 1) is True and RH.day_limit_held(gv, 0) is False      # floor lane free: the floor wins over the budget
assert RH.day_limit_held({"auto": {"room": 2.5}}, 3) is False and RH.day_limit_held({}, 3) is False
assert RH.main_cause({"owner": 1, "core": 0, "day": 5, "startable": 2}) == "day limit (the daily budget stops starts)"
c = {"now": now, "idle_ticks": [now - 300 * i for i in range(2)], "idle_held": [[now - 300 * i, "day"] for i in range(4)]}
assert H.idle_split(c)["day"] == 20.0 and H.idle_split(c)["startable"] == 10.0 and H.idle_split(c)["main"].startswith("day limit"), H.idle_split(c)
print("ok #4429")

# #2712 (19 Dec step): F1 clock does not run while the daily budget stops starts (same rule as C2 #4429: held, not a wait)
import json as _j3
_cache4 = {"open": [{"number": 3, "labels": [{"name": "ready-for-agent"}], "body": ""}, {"number": 9, "labels": [{"name": "in-progress"}, {"name": "pack"}], "body": ""}], "prs": []}
_rn4 = Path(_t2.mkdtemp()); (_rn4 / "governor.json").write_text(_j3.dumps({"auto": {"room": 0}}))
_st4 = {}
_c4a = H.snapshot(now - 7200, _rn4, _st4, cache=_cache4, conf={}, R=FreeR)
assert _c4a["lanes_busy"] >= 1, _c4a["lanes_busy"]
_c4 = H.snapshot(now, _rn4, _st4, cache=_cache4, conf={}, R=FreeR)
assert H.SPECS["F1"]["fn"](_c4) == 0.0, ("day limit held = no ready wait", _c4["ready_free"])
(_rn4 / "governor.json").write_text(_j3.dumps({"auto": {"room": 2}}))      # the budget has room again: the clock starts then, not back-dated
_c4b = H.snapshot(now + 600, _rn4, _st4, cache=_cache4, conf={}, R=FreeR)
assert abs(H.SPECS["F1"]["fn"](_c4b)) < .01, H.SPECS["F1"]["fn"](_c4b)
_c4c = H.snapshot(now + 1800, _rn4, _st4, cache=_cache4, conf={}, R=FreeR)
assert abs(H.SPECS["F1"]["fn"](_c4c) - 20) < .01, H.SPECS["F1"]["fn"](_c4c)
print("ok #2712 day")

# #5222: a pick the pass refuses is counted as held with its reason: a PR stacked on an unmerged one, inside a held PR, a task at its token ceiling / run cap
import json as _j5
_old5 = (_RN.stack_refusal, _RN.run_cap.refused, _RN.trust.only)
_RN.trust.only = lambda items: list(items or [])
_RN.stack_refusal = lambda nums, *a, **k: "stacked on #60 (its PR is not merged yet); the merge waits (#3047)"
_RN._STACK_CACHE.clear()
def _done(n, base="main"):      # an open PR with a review PASS on its head: only the merge is left
    return {**pr(n), "mergeable": "MERGEABLE", "baseRefName": base, "headRefOid": "d" * 40, "commits": [{"committedDate": "2026-12-20T00:00:00Z"}],
            "comments": [{"body": "VERDICT: PASS\nTEST: T1", "createdAt": "2026-12-20T01:00:00Z"}]}
# (a) stacked record on a blocker whose PR is not merged: the pass's pr_waits refuses it, the count says why
(_RN.RUNS / "61").mkdir(parents=True, exist_ok=True); _RN._resume_file(61, "stacked_on").write_text(_j5.dumps({"60": {"pr": 960, "sha": "a" * 40}}))
# (b) its PR sits inside a held PR: the base is another lane branch, not main
for n, base in ((61, "main"), (62, "lane/60")):
    look = RH.cached_lookup([_done(n, base)], _RN)
    assert _RN.pr_waits(n, lookup=look) is True, ("the pass refuses the pick", n)
    r = RH.split([iss(n)], [_done(n, base)], max_core=1, runner=_RN)
    assert r["startable"] == [] and r["stacked"] == [n], (n, r)
    assert "1 held" in RH.text(r) and f"#{n} stacked" in RH.text(r), RH.text(r)
assert "lane/60" in RH.reasons([iss(62)], [_done(62, "lane/60")], 1, runner=_RN)[62]
assert "#60" in RH.reasons([iss(61)], [_done(61)], 1, runner=_RN)[61]
# a PR onto main with no record still starts (the merge step is real work)
assert _RN.pr_waits(63, lookup=RH.cached_lookup([_done(63)], _RN)) is False
assert RH.split([iss(63)], [_done(63)], max_core=1, runner=_RN)["startable"] == [63]
# (c) the pass's run_cap.refused (token ceiling, run cap) holds it in the count too
_RN.run_cap.refused = lambda n, labels, *a, **k: "token ceiling reached (9 of 5; group all, 3 tasks)" if n == 64 else ""
r = RH.split([iss(64), iss(65)], [], max_core=1, runner=_RN)
assert r["startable"] == [65] and r["run_cap"] == [64], r
assert "token ceiling" in RH.reasons([iss(64)], [], 1, runner=_RN)[64]
assert "#64 run_cap" in RH.text(r)
# (d) the start counters read the cached open PRs, never an empty or missing list
import ghcache as _GC
_old_load, _old_view = _GC.load, _GC.view
_GC.load = _GC.view = lambda: {"prs": [_done(62, "lane/60")]}
try:
    assert RH.startable_now([iss(62), iss(65)], 1, 0, runner=_RN) == 1
    assert _RN.ready_count([iss(62), iss(65)]) == 1
finally: _GC.load, _GC.view = _old_load, _old_view
_src5 = open(_o.path.join(_D, "runner.py"), encoding="utf-8").read()
assert _src5.count("ready_hold.split(") + _src5.count('__import__("ready_hold").split(') == 1, "only _stall_counts splits by itself; the counters go through startable_now"
assert "baseRefName" in _GC._PRS and "baseRefName" in _GC._prs(5, 5, 5)
_RN.stack_refusal, _RN.run_cap.refused, _RN.trust.only = _old5
print("ok #5222")

# #1832: a task rule 11 stopped (3 failed worker attempts, loops.retry_stopped: the pick refuses it) is not startable and does not age in F1
import loops as _L, stats as _S6, copy as _cp
_log6 = Path(_S6.LOG); _old6 = _log6.read_text(encoding="utf-8") if _log6.exists() else None
assert str(_log6).startswith(os.environ["RUNNER_RUNS"]), _log6      # the test's own log, never the live one
def _fails(n, k): return [{"ts": int(now) - 9000 + i, "issue": n, "lane": "pack", "event": "blocked", "why": "stuck"} for i in range(k)]
def _log(evs): _log6.write_text("".join(_j3.dumps(e) + "\n" for e in evs), encoding="utf-8")
_env6 = {k: os.environ.get(k) for k in ("HYGIENE_GROOM", "HYGIENE_OWNER_RULES")}
os.environ["HYGIENE_GROOM"] = "on"; os.environ["HYGIENE_OWNER_RULES"] = "on"
try:
    _log(_fails(71, 3) + _fails(72, 2))      # 71 stopped, 72 one attempt left, 73 never failed
    r = RH.split([iss(71, "pack"), iss(72, "pack"), iss(73, "pack")], [], max_core=1)
    assert r["startable"] == [72, 73] and r["stopped"] == [71], r
    assert "#71 stopped" in RH.text(r) and "1 held" in RH.text(r), RH.text(r)
    why = RH.reasons([iss(71, "pack"), iss(73, "pack")], [], 1)
    assert "rule 11" in why[71] and why[73].startswith("startable"), why
    assert RH.owner_line([iss(71, "pack"), iss(73, "pack")], [], 1).startswith("1 issue can run now of 2")
    r = RH.split([iss(71, "core"), iss(74, "core")], [], max_core=1)      # a stopped core task takes no core slot from the next one
    assert r["startable"] == [74] and r["core"] == [] and r["stopped"] == [71], r
    assert RH.split([iss(71, "pack")], [pr(71, "owner-merge")], max_core=1)["owner"] == [71], "a merge-OK hold keeps its own name"
    _sc = _RN.stall_counts([{**iss(71, "pack", body="do x\n\n## Acceptance\n- done\n"), "title": "t", "updatedAt": "2026-12-07T00:00:00Z", "author": {"login": "oren-study-bot", "is_bot": True}}])
    assert "rule 11" in _sc["held"].get(71, "") and _sc["raw"] == 0, ("the stall alarm names the holder", _sc)
    # F1 over two hours with free lanes: the stopped task has no clock, the normal one ages
    _c6 = {"open": [{"number": n, "labels": [{"name": "ready-for-agent"}, {"name": "pack"}], "body": ""} for n in (71, 73)], "prs": []}
    _only = {**_c6, "open": _c6["open"][:1]}
    def _f1(cache, st, t): return H.SPECS["F1"]["fn"](H.snapshot(t, _rn2, st, cache=_cp.deepcopy(cache), conf={}, R=FreeR))
    _s6, _s7 = {}, {}
    _f1(_c6, _s6, now - 7200); assert abs(_f1(_c6, _s6, now) - 120) < .01 and set(_s6["ready_free"]) == {"73"}, _s6["ready_free"]
    _f1(_only, _s7, now - 7200); assert _f1(_only, _s7, now) == 0.0, "only a stopped task = no ready wait"
    # it counts again once rule 11 no longer stops it: the groomer off, or its attempts cleared; the clock starts then
    os.environ["HYGIENE_GROOM"] = "off"
    r = RH.split([iss(71, "pack")], [], max_core=1); assert r["startable"] == [71] and "stopped" not in r, r
    assert _f1(_only, _s7, now + 600) == 0.0 and abs(_f1(_only, _s7, now + 1800) - 20) < .01, "ages from the moment it can start"
    os.environ["HYGIENE_GROOM"] = "on"
    assert _f1(_only, _s7, now + 2400) == 0.0, "stopped again: the clock is dropped"
    _L.mark_decided(71, _log6.parent, now)      # the groomer's decision clears the attempts
    r = RH.split([iss(71, "pack")], [], max_core=1); assert r["startable"] == [71] and "stopped" not in r, r
    assert _f1(_only, _s7, now + 3000) == 0.0 and abs(_f1(_only, _s7, now + 3600) - 10) < .01
finally:
    for k, v in _env6.items(): os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    _log6.unlink(missing_ok=True) if _old6 is None else _log6.write_text(_old6, encoding="utf-8")
print("ok #1832")

# #6271: the pass refused a pick whose cached PR cannot tell us whether it can resume.
from unittest.mock import patch
from runner_fill import save_pass_holds

_recent = time.time()
_pr_issue = iss(80, "pack", body="## Acceptance\n- Done")
_file_issue = iss(81, "pack", body="## Acceptance\n- Done")
_cut = {**pr(80), "comments_cut": True}
_cut_cache = {"ts": _recent, "open": [_pr_issue, _file_issue], "prs": [_cut]}
_live_cache = {**_cut_cache, "open": [{**i, "labels": [{"name": l} for l in i["labels"]]} for i in _cut_cache["open"]]}
_pick_drops = {81: "#82 names the same file tools/example.py"}

def _split6271():
    return RH.split(_cut_cache["open"], _cut_cache["prs"], max_core=1)

assert _split6271()["startable"] == [80, 81], "cut comments alone do not hold ready work"
with patch.object(time, "time", return_value=_recent):
    save_pass_holds([], {80: "pr-wait"}, _pick_drops)
with patch.object(_RN, "gh", side_effect=AssertionError("unexpected GitHub read")) as failed_gh, \
     patch.object(_RN.remote, "sh", side_effect=AssertionError("unexpected remote command")) as failed_remote, \
     patch.object(_RN, "total_lanes", return_value=4), patch.object(_RN, "core_held", return_value=0), \
     patch.object(ghcache, "view", return_value=_live_cache), patch.object(ghcache, "load", return_value=_live_cache), \
     patch.object(idle_kind, "check", return_value=None) as idle_check:
    split = _split6271()
    assert split.get("pr_wait") == [80] and split.get("same_file") == [81] and split["startable"] == [], split
    assert "same file" in RH.reasons(_cut_cache["open"], [_cut], 1)[81]
    # The health snapshot has separate GitHub-backed metrics. Deny their read budget for this C2 sample.
    snapshot = H.snapshot(_recent, _RN.RUNS, {}, cache=_live_cache, R=_RN, conf={},
                          gh=failed_gh, allow=lambda *a, **k: False, git=lambda *a: "")
    assert H.SPECS["C2"]["fn"](snapshot) == 0.0, snapshot
    assert W.live_idle_data() == (0, 0, 4)
    W.idle_tick(_recent)
    assert idle_check.call_args.args[3] == 0, idle_check.call_args
    failed_gh.assert_not_called()
    failed_remote.assert_not_called()

assert RH.split([_pr_issue], [_done(80)], max_core=1)["startable"] == [80], "complete PR evidence takes precedence"
with patch.object(time, "time", return_value=_recent + 600):
    assert _split6271()["startable"] == [80, 81], "expired pass refusals stop counting"
save_pass_holds([_file_issue], {}, _pick_drops)
assert _split6271()["startable"] == [80, 81], "a later fill clears holds, including a clash that resolved during the fill"
save_pass_holds([], {}, {80: "start check (pr-wait)", 81: "start check (same-file)"})
split = _split6271()
assert split.get("pr_wait") == [80] and split.get("same_file") == [81], split
save_pass_holds([], {}, {})
assert _split6271()["startable"] == [80, 81], "an empty later fill replaces the previous refusals"
print("ok #6271")

# A watchdog check can refuse every pick, leaving no runner pass to renew the hold.
with patch.object(time, "time", return_value=_recent + 1200), \
     patch.object(_RN, "PICK_WHY", ["start checks: all 1 pick(s) refused"]), \
     patch.object(_RN, "PICK_REFUSED", {80: "start check (pr-wait)"}), \
     patch.object(W, "_gov_file", return_value={}):
    W.note_all_refused([_pr_issue])
    assert _split6271().get("pr_wait") == [80]

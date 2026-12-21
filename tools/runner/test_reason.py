"""#2747: a pass that starts nothing saves the REAL reason as a code (reason.py); the stall alarm reads the saved code."""
import os, json, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import reason as X

base = dict(gv={"why": "governor text", "stop": False, "lanes": 3}, ready=4, refused={}, skipped=[], disk="", dead="", pause="", pc_busy=False, core_full=False)
def code(**kw): return X.classify(**{**base, **kw})["code"]

# each refusal branch gives its own code
assert code(disk="disk free 2 GB") == "DISK"
assert code(skipped=["start-checks"]) == "GH-REFUSED"
assert code(pause="cloud starts paused until 14:00") == "CLOUD-PAUSE"
assert code(dead="dead lanes: 2") == "DEAD-SESSIONS"
assert code(gv={"why": "week 99%", "stop": True, "lanes": 0}) == "GOV-STOP"
assert code(pc_busy=True) == "PC-LOAD"
assert code(refused={5: "pr-wait", 6: "pr-wait"}) == "PR-WAIT", "held-only case"
assert code(refused={5: "pr-wait", 6: "stale-session"}) == "STALE-SESSION"
assert code(core_full=True) == "CORE-FULL"
assert code(ready=0) == "NO-READY"
assert code() == "GOV-LANES"
assert code(gv={"why": "", "stop": False, "lanes": 3}, ready=2, busy=3) == "GOV-LANES"       # no free lane: the governor is the reason
# #3206 the incident: 1 lane allowed, 0 working, ready work, no refusal -> its own code with the exact numbers, never "no free lane"
r = X.classify(**{**base, "gv": {"why": "auto lanes", "stop": False, "lanes": 1}, "ready": 2, "busy": 0})
assert r["code"] == "NO-START" and "1 lane(s) allowed, 0 working, 2 ready" in r["text"], r
# #3206 the exact step that emptied the picks (pass_now / drop_over / read_ok_each / the start), never "unexplained" when the pass knows it
free = {**base, "gv": {"why": "auto lanes", "stop": False, "lanes": 1}, "ready": 2, "busy": 0}
r = X.classify(**{**free, "picked": []})
assert r["code"] == "NO-START" and "pass_now picked nothing" in r["text"] and "unexplained" not in r["text"], r
r = X.classify(**{**free, "picked": [7], "dropped": {7: "closed"}})
assert r["code"] == "NO-START" and "#7 dropped before start (closed)" in r["text"], r
r = X.classify(**{**free, "picked": [7], "dropped": {7: "open-pr"}})
assert "#7 dropped before start (open-pr)" in r["text"], r
r = X.classify(**{**free, "picked": [7], "dropped": {}, "results": [(7, "not started (hc run failed)")]})
assert r["code"] == "NO-START" and "start failed: #7:not started (hc run failed)" in r["text"], r
# the incident shape: picked 1, dropped by a refused read, 0 started -> GH-REFUSED naming the step AND the dropped issue
r = X.classify(**{**free, "skipped": ["fresh-work"], "picked": [7], "dropped": {7: "fresh-work: GitHub read refused"}, "results": []})
assert r["code"] == "GH-REFUSED" and "#7 dropped before start (fresh-work: GitHub read refused)" in r["text"], r
# a dropped pick names its step even when the governor count shows no free lane
assert code(gv={"why": "", "stop": False, "lanes": 1}, ready=2, busy=1, picked=[7], dropped={7: "fresh-work"}) == "NO-START"
# the runner's read_ok_each records the step per dropped pick
import runner as RR
class _Ref(Exception): pass
_sv = RR.remote.ReadRefused, RR.skip_step
try:
    RR.remote.ReadRefused = _Ref; RR.skip_step = lambda step, e: None
    def _fn(cs):
        if cs[0]["number"] == 8: raise _Ref()
        return [] if cs[0]["number"] == 9 else cs
    d = {}
    assert [c["number"] for c in RR.read_ok_each("fresh-work", [{"number": 7}, {"number": 8}, {"number": 9}], _fn, d)] == [7]
    assert d == {8: "fresh-work: GitHub read refused", 9: "fresh-work"}, d
finally:
    RR.remote.ReadRefused, RR.skip_step = _sv
print("ok #3206 NO-START names the step that emptied the picks")
r = X.classify(**{**base, "refused": {5: "pr-wait", 9: "pr-wait"}})
assert r["issues"] == [5, 9] and "#5" in r["text"], r
# a cloud pause beats the generic governor text
assert code(pause="x", refused={5: "pr-wait"}) == "CLOUD-PAUSE"
assert len({code(disk="x"), code(skipped=["a"]), code(pause="x"), code(dead="x"), code(pc_busy=True), code(core_full=True), code(ready=0)}) == 7

# saved with the pass; board.json / the file carries code + issues
import dot_snapshot as S
runs = Path(tempfile.mkdtemp())
S.write_pass(runs, 4, 0, "why", code="PR-WAIT", issues=[5, 9])
d = json.loads((runs / "pass.json").read_text(encoding="utf-8"))
assert d["code"] == "PR-WAIT" and d["issues"] == [5, 9], d
S.write_pass(runs, 4, 1, "why", code="PR-WAIT", issues=[5])
d = json.loads((runs / "pass.json").read_text(encoding="utf-8"))
assert d["code"] == "" and d["issues"] == [], "a pass that started work has no reason"

# the stall alarm uses the saved code
import idle_kind
assert X.saved(runs, now=d["at"]) == ("", [])
S.write_pass(runs, 4, 0, "why", code="CLOUD-PAUSE", issues=[7])
c, iss = X.saved(runs)
assert c == "CLOUD-PAUSE" and iss == [7]
assert X.saved(runs, now=10**12) == ("", []), "an old pass file is not a reason"
m = X.alarm_why(runs, fallback="GitHub reads limited")
assert "CLOUD-PAUSE" in m and "#7" in m, m
assert X.alarm_why(Path(tempfile.mkdtemp()), fallback="fb") == "fb"
S.write_pass(runs, 4, 0, "why", code="PR-WAIT", issues=[7])
assert X.alarm_why(runs, fallback="fb").startswith("PR-WAIT")
print("ok #2747 reason codes")

# the watchdog's idle_tick passes the saved code into the alarm text
import watchdog as W, idle_kind, runner as R
runs = Path(tempfile.mkdtemp()); sv = (R.RUNS, W.live_idle_data, W.alarm, W.push_idle_slack, R.governor_now)
try:
    R.RUNS = runs; S.write_pass(runs, 4, 0, "t", code="PR-WAIT", issues=[11])
    W.live_idle_data = lambda: (4, 0, 3); W.alarm = lambda *a: sent.append(a); W.push_idle_slack = lambda m: None; R.governor_now = lambda now=None: {"lanes": 3}
    sent = []; W._idle.clear(); W.idle_tick(now=0); W.idle_tick(now=16 * 60)
    assert sent and "PR-WAIT" in sent[0][2] and "#11" in sent[0][2], sent
finally:
    R.RUNS, W.live_idle_data, W.alarm, W.push_idle_slack, R.governor_now = sv
print("ok #2747 stall alarm reads the saved code")

# #3206 Acceptance 3: lanes below allowed with startable work for 10 min -> ONE alarm to the orchestrator AND Slack + Dot (and not before 10 min)
assert idle_kind.STARVE_MIN == 10
try:
    R.RUNS = runs
    W.live_idle_data = lambda: (2, 0, 1); W.alarm = lambda *a: sent.append(("alarm", a)); W.push_idle_slack = lambda m: sent.append(("slack-dot", m)); R.governor_now = lambda now=None: {"lanes": 1}
    sent = []; W._idle.clear(); W.idle_tick(now=0); W.idle_tick(now=9 * 60)
    assert not sent, sent
    W.idle_tick(now=10 * 60 + 1)
    assert [k for k, _ in sent] == ["alarm", "slack-dot"], sent
finally:
    R.RUNS, W.live_idle_data, W.alarm, W.push_idle_slack, R.governor_now = sv
print("ok #3206 idle alarm at 10 min reaches the orchestrator and Slack/Dot")

# the SOS stall alarm (sos_tick): a live refusal of 'other' becomes the saved pass reason
assert X.refine(Path("/nonexistent"), "other") == "other" and X.refine(Path("/nonexistent"), "disk-stop") == "disk-stop"
runs = Path(tempfile.mkdtemp()); S.write_pass(runs, 4, 0, "t", code="PR-WAIT", issues=[11])
assert X.refine(runs, "other").startswith("PR-WAIT") and X.refine(runs, "cloud-pause") == "cloud-pause" and X.refine(runs, "") == ""
import sos, lane_count
import types
sv_imp = W.importlib; W.importlib = types.SimpleNamespace(reload=lambda m: m)      # sos_tick reloads sos: keep the patched tick
sv = (R.RUNS, W._gh_read, R.stall_counts, R.stall_refuse, W._sos["last"], sos.log_tick, sos.tick, lane_count.read_working)
seen = {}
try:
    R.RUNS = runs; W._sos["last"] = 0; lane_count.read_working = lambda *a: {"n": 0, "labels": []}     # #2750: lanes known (0), so the tick gets to the world
    W._gh_read = lambda *a: (0, "[]"); R.stall_refuse = lambda: None; W._bulk_refuse = lambda issues: None
    R.stall_counts = lambda issues, refuse=None: {"raw": 3, "ready": 0, "refusal": "other"}
    sos.log_tick = lambda *a: None; sos.tick = lambda now, world, sf: seen.update(world=world) or None
    W.sos_tick([], now=1000.0)
    w = seen["world"]; assert "PR-WAIT" in repr(vars(w)) or "PR-WAIT" in repr(w), vars(w)
finally:
    R.RUNS, W._gh_read, R.stall_counts, R.stall_refuse, W._sos["last"], sos.log_tick, sos.tick, lane_count.read_working = sv; W.importlib = sv_imp
print("ok #2747 sos_tick reads the saved code")

# #3136: age of the saved reason, no pass, cloud-only lanes, one running count
import time as _t
runs = Path(tempfile.mkdtemp()); S.write_pass(runs, 4, 0, "t", now=1000, code="PC-LOAD", issues=[])
assert X.saved(runs, now=1000 + 14 * 60)[0] == "PC-LOAD"
m = X.alarm_why(runs, "fb", now=1000 + 6 * 60); assert "PC-LOAD" in m and "6 min ago" in m, m      # names its age
assert X.saved(runs, now=1000 + 16 * 60) == ("", []), "older than the starved window: not used"
m = X.alarm_why(runs, "fb", now=1000 + 27 * 60); assert m == "no runner pass for 27 min" and "PC-LOAD" not in m, m      # no pass: say that
assert X.alarm_why(Path(tempfile.mkdtemp()), "fb") == "fb", "no pass file: fallback"
# #4384: nothing startable (held by written rules) = no pass is expected: never say 'no runner pass'
m = X.alarm_why(runs, "fb", now=1000 + 27 * 60, pass_expected=False); assert "no runner pass" not in m and "no pass is expected" in m, m
assert X.refine(runs, "other", now=1000 + 27 * 60) != "no runner pass for 27 min", "refine: nothing startable"
assert X.pc_blocks(True, 1, 0) is True, "local start wanted, no cloud lane"
assert X.pc_blocks(True, 1, 3) is False and X.pc_blocks(True, 0, 0) is False and X.pc_blocks(False, 1, 0) is False, "cloud lanes allowed / no local lanes: not the PC"
assert code(pc_busy=X.pc_blocks(True, 1, 3)) == "GOV-LANES"
import lane_count
runs = Path(tempfile.mkdtemp())
iss = [{"number": n, "labels": l} for n, l in ((1, ["in-progress"]), (2, ["in-progress", "manual"]), (3, ["in-progress"]), (4, ["ready-for-agent"]))]
off = lambda n: n == 3
nums = lane_count.running(iss, runs, 5000, off)
logs = []; lane_count.tick(5000, iss, runs, logs.append, lambda *a: None, off_lane=off)
assert nums == [1] and f"working {len(nums)}" in logs[0], (nums, logs)      # the lane line and the idle alarm count the same
assert lane_count.read_working(runs, 5001)["n"] == len(nums)
print("ok #3136 idle reason age, no pass, pc-load, one count")

# #3643: refusal codes apply only when NO free startable lane is left besides the refused ones
g1 = {"why": "auto lanes", "stop": False, "lanes": 1}
r = X.classify(**{**base, "gv": g1, "ready": 26, "refused": {3572: "pr-wait"}, "busy": 1, "busy_list": [(3353, "fix round")]})
assert r["code"] == "GOV-LANES" and "#3353 (fix round)" in r["text"], r
r = X.classify(**{**base, "gv": g1, "ready": 26, "refused": {3572: "pr-wait"}, "busy": 0})
assert r["code"] not in ("GOV-LANES", "PR-WAIT"), r          # a free lane and 26 startable: the real next step, not hidden
assert X.classify(**{**base, "gv": g1, "ready": 1, "refused": {3572: "pr-wait"}, "busy": 0})["code"] == "PR-WAIT", "only the refused is ready"
assert X.classify(**{**base, "gv": g1, "ready": 1, "refused": {5: "stale-session"}, "busy": 1})["code"] == "GOV-LANES"
# #3643: pass.json keeps picked, dropped (with reason) and free slots
import dot_snapshot as DS
DS.write_pass(os.environ["RUNNER_RUNS"], 3, 0, "x", code="NO-START", issues=[7], picked=[7, 8], dropped={8: "open-pr"}, free=1)
_p = json.loads((Path(os.environ["RUNNER_RUNS"]) / "pass.json").read_text())
assert _p["picked"] == [7, 8] and _p["dropped"] == {"8": "open-pr"} and _p["free"] == 1, _p
print("ok #3643 reason and pass.json")

# #4098: the lane count the pass reasons with is the lane state's count (runs off lane hold none); a full lane is named, never only the governor text
assert X.lane_busy([4, 5, 6], lambda n: n in (4, 6)) == [5], "off-lane runs (core wait, past PASS) hold no lane"
assert X.lane_busy([], lambda n: True) == [] and X.lane_busy([7], None) == [7]
r = X.classify(**{**base, "gv": g1, "ready": 5, "busy": 1, "busy_list": [(9, "owner worker")]})
assert r["code"] == "GOV-LANES" and "1 of 1 lane(s) busy" in r["text"] and "#9 (owner worker)" in r["text"], r      # no refusal: the full-lane fallthrough names who holds it
r = X.classify(**{**base, "gv": g1, "ready": 5, "busy": len(X.lane_busy([4], lambda n: True))})
assert r["code"] == "NO-START" and "1 lane(s) allowed, 0 working, 5 ready" in r["text"], r      # the incident: the only 'busy' run was off lane, so the lane is free and the text says so
print("ok #4098 lane count in the reason")

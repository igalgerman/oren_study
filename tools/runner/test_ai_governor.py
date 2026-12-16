"""#707 AI governor on recorded situations. Run: python3 tools/runner/test_ai_governor.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, subprocess, sys
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R
import ai_governor as A

NOW = 1_800_000_000.0
core = lambda **k: {"lanes": 4, "stop": False, "n_lo": 1, "n_hi": 9, "c": 94.0, "ready": 9, "week_pct": 40.0, "pct": None, "mode": "week-only", "why": "week 40%", **k}
adv = lambda **k: {"at": NOW - 60, "valid_min": 60, "reason": "r", **k}

# week ahead: fewer lanes, hold
a, ref = A.apply_ai(core(), adv(lanes=1, mode="hold"), NOW); assert a["lanes"] == 1 and a["mode"] == "hold" and not ref, (a, ref)
# week behind with work ready: sprint, more lanes within N_hi
a, ref = A.apply_ai(core(), adv(lanes=7, mode="sprint", order=[701, 702]), NOW); assert a["lanes"] == 7 and a["mode"] == "sprint" and a["order"] == [701, 702] and not ref
# lanes above N_hi refused
a, ref = A.apply_ai(core(), adv(lanes=20), NOW); assert a["lanes"] == 9 and ref == ["lanes 20 > N_hi 9"], ref
# empty queue: N_hi = busy lanes, no new lanes
a, ref = A.apply_ai(core(lanes=2, n_hi=2, ready=0), adv(lanes=5, mode="sprint"), NOW); assert a["lanes"] == 2 and ref
# core stop: lanes advice refused
a, ref = A.apply_ai(core(stop=True, lanes=0), adv(lanes=3), NOW); assert a["lanes"] == 0 and ref
# C never raised, lowering fine
a, ref = A.apply_ai(core(), adv(c=97), NOW); assert a["c"] == 94.0 and "C 97 > core C 94" in ref[0]
a, ref = A.apply_ai(core(), adv(c=90), NOW); assert a["c"] == 90.0 and not ref
# raise below a floor refused (reviewer/design -> opus; effort below medium; below inbox label)
lab = lambda n: ["model:opus", "effort:high"] if n == 5 else ["design"]
a, ref = A.apply_ai(core(), adv(**{"raise": [{"issue": 5, "model": "sonnet", "effort": "medium"}, {"issue": 6, "model": "sonnet"}, {"issue": 7, "model": "opus", "effort": "high"}, {"issue": 8, "effort": "low"}]}), NOW, lab)
assert [r["issue"] for r in a["raise"]] == [7] and len(ref) == 4, (a, ref)
a, ref = A.apply_ai(core(), adv(actions=[{"kind": "role_model", "role": "reviewer", "model": "haiku"}, {"kind": "role_model", "role": "reviewer", "model": "opus", "effort": "high"},
                                          {"kind": "orchestrator_idle"}, {"kind": "format_disk"}, {"kind": "stop_run"}]), NOW)
assert [x["kind"] for x in a["actions"]] == ["role_model", "orchestrator_idle"] and len(ref) == 3, (a, ref)
# stale / invalid -> core alone
assert A.apply_ai(core(), adv(at=NOW - 91 * 60, valid_min=500, lanes=2), NOW)[0] is None
assert A.apply_ai(core(), adv(at=NOW - 3601, lanes=2), NOW)[0] is None
assert A.apply_ai(core(), None, NOW)[0] is None and A.parse("no json") is None and A.parse("x {bad} y") is None
assert A.parse('ok ```{"lanes": 3}```') == {"lanes": 3}

# triggers: hourly, plan change, limit near, queue jump, 3 FIX, entity alarm; nothing else
st = {"at": NOW - 600, "ready": 9, "mode": "week-only"}
ctx = {"fix_1h": 0, "entity_alarm": False}
assert A.trigger(core(), st, NOW, ctx) is None
assert A.trigger(core(), {**st, "at": NOW - 3600}, NOW, ctx) == "hourly"
assert "plan changed" in A.trigger(core(mode="5h+week"), st, NOW, ctx, cuts=False)
assert A.trigger(core(week_pct=91.5), st, NOW, ctx, cuts=False) == "limit near" and A.trigger(core(pct=90.0), st, NOW, ctx, cuts=False) == "limit near"
assert A.trigger(core(ready=14), st, NOW, ctx, cuts=False) == "ready queue jumped" and A.trigger(core(ready=13), st, NOW, ctx, cuts=False) is None
assert A.trigger(core(), st, NOW, {**ctx, "fix_1h": 3}, cuts=False) and A.trigger(core(), st, NOW, {**ctx, "entity_alarm": True}, cuts=False) == "entity alarm"

# the step with a fake claude: ok -> stored + overlay applies + logged; failure/bad JSON/timeout -> core alone with the exact why
logs = []; R.log_line = lambda l: logs.append(l)
class P:
    def __init__(s, out="", rc=0): s.stdout, s.stderr, s.returncode = out, "", rc
def fake(out="", rc=0, exc=None):
    def f(cmd, **k):
        fake.cmd = cmd
        if exc: raise exc
        return P(out, rc)
    return f
c = core()
A.RUN = fake(json.dumps({"lanes": 5, "mode": "sprint", "order": [701], "reason": "behind", "valid_min": 60}))
assert A.maybe_start(c, NOW, background=False) == "hourly"
assert fake.cmd[fake.cmd.index("--model") + 1] == "sonnet" and fake.cmd[fake.cmd.index("--effort") + 1] == "medium" and "haiku" not in fake.cmd
gv = A.overlay(c, NOW + 5); assert gv["lanes"] == 5 and "AI governor: 5 lanes, sprint (9 ready), #701 first" in gv["why"], gv["why"]
assert any(l.endswith("AI governor: 5 lanes, sprint (9 ready), #701 first: behind") for l in logs), logs
assert "AI governor: 5 lanes" in R.governor_text({**gv, "need": 1.0, "stop": False})
n = len(logs); A.overlay(c, NOW + 6); assert len(logs) == n                   # logged once per decision
A.RUN = fake(json.dumps({"lanes": 20, "reason": "x"})); A._running["v"] = False
A.step(c, {}, NOW + 7200, "t"); A.overlay(c, NOW + 7201); assert "AI governor refused: lanes 20 > N_hi 9" in " ".join(logs)
assert A.maybe_start(c, NOW + 7300, background=False) is None                 # not again within the hour
for bad in (fake("not json"), fake("", rc=1), fake(exc=subprocess.TimeoutExpired("claude", 180)), fake(exc=OSError("nope"))):
    A.RUN = bad; A.step(c, {}, NOW + 20000, "t")
    gv = A.overlay(c, NOW + 20001); assert gv["lanes"] == c["lanes"] and gv["why"].endswith(f"AI governor down: last step {A._hm(NOW + 20000)} failed, core alone"), gv["why"]   # #1386: a FAILED step
A.RUN = fake(json.dumps({"lanes": 2, "reason": "r", "valid_min": 30})); A.step(c, {}, NOW + 30000, "t")
assert A.overlay(c, NOW + 30001)["lanes"] == 2
_w = A.overlay(c, NOW + 30000 + 31 * 60)["why"]      # stale decision (#1386): not 'down'; it names the time of the last step and that the decision is only old
assert f"AI governor: decision from {A._hm(NOW + 30000)} is old (decision older than 30 min" in _w and "down" not in _w and _w.endswith("core alone"), _w
assert A.overlay(c, NOW + 30000)["lanes"] == 2 and A._running["v"] is False

# usage-per-entity file: read when present, ignored when missing
assert A.entity_info(NOW) is None and A.context(c, NOW)["entity"] is None and not A.context(c, NOW)["entity_alarm"]
(R.RUNS / "usage_by_entity.json").write_text(json.dumps({"alarm": "issue #9 loops", "rows": []}))
assert A.entity_info(NOW)["alarm"] and A.context(c, NOW)["entity_alarm"] and "alarm" in A.prompt(c, A.context(c, NOW), [])

# the AI order sits after express/P0 in the queue
R.AI_ORDER.clear(); R.AI_ORDER.update({702: 0, 701: 1})
mk = lambda n, *l: {"number": n, "labels": list(l), "createdAt": "2026-01-01"}
q = sorted([mk(701), mk(702), mk(703, "P0"), mk(704, "express")], key=R.queue_key); assert [i["number"] for i in q] == [704, 703, 702, 701]
R.AI_ORDER.clear()
print("ok #707 AI governor")

# #1218 usage cuts 3: canary 6 h (#4344 row 12: once a day, 1440 min), desk ping 24 h, governor at most hourly + records its own usage, cloud-clock gone, a switch turns it back
import canary as CA, desks as DK
assert R.CFG["canary_minutes"] == 1440 and R.CFG["desk_probe_hours"] == 24 and R.CFG["usage_cuts_3"] is True
assert CA.gap_minutes({"usage_cuts_3": True, "canary_minutes": 360}) == 360 and CA.gap_minutes({"usage_cuts_3": False, "canary_minutes": 360}) == 60
assert DK.probe_hours({"usage_cuts_3": True, "desk_probe_hours": 24}) == 24 and DK.probe_hours({"usage_cuts_3": False, "desk_probe_hours": 24}) == 12
assert not (Path(__file__).parents[2] / ".github" / "workflows" / "cloud-clock.yml").exists()
# governor: even a trigger (limit near, queue jump) waits for the hour; the old behaviour comes back with the switch
st = {"at": NOW - 600, "ready": 9, "mode": "week-only"}
hot = core(week_pct=95.0, ready=20)
assert A.trigger(hot, st, NOW, ctx) is None and A.trigger(hot, st, NOW, {**ctx, "entity_alarm": True}) is None
assert A.trigger(hot, st, NOW, ctx, cuts=False) == "limit near"
assert A.trigger(hot, {**st, "at": NOW - 3600}, NOW, ctx) == "hourly"
# throttling is silent: no state change, so no "AI governor down" fallback because of the interval
A.RUN = fake(json.dumps({"lanes": 3, "reason": "r", "valid_min": 60})); A._running["v"] = False
A.step(c, {}, NOW + 50000, "hourly"); u = A._load("ai_governor_usage.json", [])
assert u[-1]["at"] == NOW + 50000 and u[-1]["ok"] is True and "secs" in u[-1], u
st2 = A._load("ai_governor_state.json", {}); assert not st2["down"]
assert A.maybe_start(c, NOW + 50100, background=False) is None and A._load("ai_governor_state.json", {}) == st2
assert "AI governor down" not in A.overlay(c, NOW + 50200)["why"]
A.RUN = fake("", rc=1); A.step(c, {}, NOW + 60000, "hourly"); assert A._load("ai_governor_usage.json", [])[-1]["ok"] is False
print("ok usage cuts 3")

# #1386: why the hourly step did not start. A step that began and never finished (hung claude, or a pass process that ended with its daemon thread)
# was invisible: `at` is written only at the end and the process-local flag stayed set. Now: `started` is stored first, a lost step is logged once,
# the flag is released, a retry follows after RETRY_S, no second step runs beside a live one, and two silent intervals give ONE line with the reason.
RR = R.RUNS
for f in ("ai_governor_state.json", "ai_governor.json", "ai_governor_hist.json"):
    try: (RR / f).unlink()
    except OSError: pass
logs.clear(); A._running.update(v=False, t=0.0)
T = NOW + 100000
A.RUN = fake(json.dumps({"lanes": 3, "reason": "r", "valid_min": 60})); A.step(c, {}, T, "hourly")               # a good step at T
assert A._load("ai_governor_state.json", {})["started"] is None
# 1) the next hourly step starts, but its process dies before it finishes (the thread never reaches step()'s end): only `started` is stored
orig_step = A.step; A.step = lambda *a, **k: (_ for _ in ()).throw(SystemExit)       # stands for a killed process / hung call
try: A.maybe_start(c, T + 3600, background=False)
except SystemExit: pass
A.step = orig_step; A._running["v"] = True                                           # the thread is stuck: the flag stays set
s1 = A._load("ai_governor_state.json", {}); assert s1["started"] == T + 3600 and s1["at"] == T, s1
assert A.maybe_start(c, T + 3700, background=False) is None                          # a live step is never doubled (within LOST_S)
assert not any("lost" in l for l in logs), logs
# 2) past LOST_S: ONE 'lost' line with the start time, the flag is released, but the retry waits RETRY_S since the lost start
assert A.maybe_start(c, T + 3600 + A.LOST_S + 1, background=False) is None and A._running["v"] is False
lost = [l for l in logs if "counted as lost" in l]; assert len(lost) == 1 and f"started {A._hm(T + 3600)}" in lost[0], logs
A.maybe_start(c, T + 3600 + A.LOST_S + 60, background=False); assert len([l for l in logs if "counted as lost" in l]) == 1     # once
# (the same, when the flag is gone because the process restarted: the state alone tells; also exactly once)
A._running.update(v=False, t=0.0); logs.clear(); A.maybe_start(c, T + 3600 + A.LOST_S + 90, background=False)
assert [l for l in logs if "counted as lost" in l] == [] and A._load("ai_governor_state.json", {})["lost"] == T + 3600
(RR / "ai_governor_state.json").write_text(json.dumps({"at": T, "started": T + 3600, "down": False}), encoding="utf-8")      # a restart: no flag, no `lost` mark yet
logs.clear(); A.maybe_start(c, T + 3600 + A.LOST_S + 90, background=False)
assert len([l for l in logs if "never finished" in l and A._hm(T + 3600) in l]) == 1, logs
# 3) after RETRY_S a new step starts, finishes and clears the flags
A.RUN = fake(json.dumps({"lanes": 2, "reason": "r2", "valid_min": 60}))
assert A.maybe_start(c, T + 3600 + A.RETRY_S + 1, background=False) == "hourly"
s3 = A._load("ai_governor_state.json", {}); assert s3["started"] is None and s3["at"] == T + 3600 + A.RETRY_S + 1 and not s3["down"], s3
# 4) the in-process flag alone (a hung call in this process) is released after LOST_S and logged
A._running.update(v=True, t=T + 20000); logs.clear()
assert A.maybe_start(c, T + 20000 + 100, background=False) is None and A._running["v"] is True
A.maybe_start(c, T + 20000 + A.LOST_S + 1, background=False); assert A._running["v"] is False and any("counted as lost" in l for l in logs), logs
# 5) no finished step for two intervals while the runner runs (pass after pass, steps throttled): ONE line with the reason, not one per pass
A._running.update(v=False, t=0.0)
for f in ("ai_governor_state.json",):
    (RR / f).write_text(json.dumps({"at": T, "ready": 9, "mode": "week-only", "down": False}), encoding="utf-8")
logs.clear(); tt = T + 2 * 3600 + 5
st5 = A._load("ai_governor_state.json", {}); A.trigger = lambda *a, **k: None          # (a step that is due is handled above; here nothing fires)
for k in range(5): A.maybe_start(c, tt + k * 60, background=False)
silent = [l for l in logs if "no step for" in l]; assert len(silent) == 1 and "not due yet" in silent[0] and A._hm(T) in silent[0], logs
print("ok #1386 missing hourly step")

# #2228: the watchdog refreshes a stale decision (older than 60 min); not startable -> the core plan, ONE log line per stale decision
A._save("ai_governor_state.json", {"at": NOW - 4000}); logs.clear()
started = []; A.maybe_start = lambda core, now, background=True: started.append(now) or "hourly"
assert A.refresh_stale(core(), NOW) == "started" and started == [NOW]
A.maybe_start = lambda core, now, background=True: None
assert A.refresh_stale(core(), NOW) == "logged" and A.refresh_stale(core(), NOW + 60) is None
assert sum("core plan used" in l for l in logs) == 1, logs
A._save("ai_governor_state.json", {"at": NOW - 600}); assert A.refresh_stale(core(), NOW) is None      # fresh: nothing
print("ok #2228 stale AI decision refresh")

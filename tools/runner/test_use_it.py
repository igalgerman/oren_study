# #2282: "use it or lose it": week budget left + under 3 h to the reset -> lanes up even when a pass was skipped; short retry; idle alarm. python3 tools/runner/test_use_it.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import use_it as U

T = 1_800_000_000.0
def gv(**k): return {"lanes": 1, "n_hi": 3, "week_pct": 95.0, "week_reset": T + 3600, "stop": False, "why": "core", "rule": "core", **k}
CFG = {"governor_ceiling": 17}

# 5% left, 60 min to reset, 27 ready -> lanes raised to the ceiling in ONE pass (above n_hi too: the unused budget is lost)
g = U.apply(gv(), T, 27, CFG); assert g["lanes"] == 17 and g["rule"] == "use it or lose it" and "use it or lose it" in g["why"], g
assert U.apply(gv(), T, 4, CFG)["lanes"] == 4                                   # never more lanes than ready work
assert U.apply(gv(lanes=6), T, 3, CFG)["lanes"] == 6                            # never lowers
g = U.apply(gv(lanes=0, pace_brake=True), T, 9, CFG); assert g["lanes"] == 9 and not g.get("pace_brake")   # the pace brake does not waste the budget
# untouched: 3 h or more left, stop (5h / week hard stop), no budget left, nothing ready, unknown ready, no week reading
for x, r in [(gv(week_reset=T + 3 * 3600 + 1), 27), (gv(stop=True), 27), (gv(week_pct=100.0), 27), (gv(), 0), (gv(), None), (gv(week_pct=None), 27), (gv(week_reset=T - 5), 27)]:
    assert U.apply(x, T, r, CFG) == x, x
assert U.apply(gv(), T, 27, {**CFG, "use_it_h": 0}) == gv()                     # switched off

# the short retry: a skipped pass (rate limit / budget guard) is retried at once, every 60 s while the window is open and lanes are free
st, calls = {}, []
def retry(): calls.append(1)
lv = (27, 0, 17)                                                                 # ready, busy, lanes
st = U.retry_tick(T, gv(lanes=17), lv, st, retry, CFG); assert len(calls) == 1
st = U.retry_tick(T + 30, gv(lanes=17), lv, st, retry, CFG); assert len(calls) == 1      # not within 60 s
st = U.retry_tick(T + 61, gv(lanes=17), lv, st, retry, CFG); assert len(calls) == 2
U.retry_tick(T + 200, gv(lanes=17), (27, 17, 17), st, retry, CFG); assert len(calls) == 2  # all lanes busy: nothing to retry
U.retry_tick(T + 200, gv(week_reset=T + 5 * 3600, lanes=17), lv, {}, retry, CFG); assert len(calls) == 2   # window not open
# the old governor.json says 0 lanes (pace brake) and 27 are ready: the rule would allow 17 -> retry (gated by the would-be lanes, not the old count)
U.retry_tick(T + 300, gv(lanes=0, pace_brake=True), (27, 0, 0), {}, retry, CFG); assert len(calls) == 3
U.retry_tick(T + 300, gv(lanes=2), (27, 2, 2), {}, retry, CFG); assert len(calls) == 4                       # 2 busy of 2 old lanes, the rule allows 17
# a NEW usage read skips the 60 s wait
st = U.retry_tick(T + 400, gv(lanes=17), lv, {"retry_at": T + 390}, retry, CFG); assert len(calls) == 4
U.retry_tick(T + 400, gv(lanes=17), lv, {"retry_at": T + 390}, retry, CFG, new_read=True); assert len(calls) == 5
isn, st = U.new_read(T - 30, {}, T); assert isn and st["read_seen"] == T - 30
isn, st = U.new_read(T - 30, st, T + 10); assert not isn                                                     # the same read is not new twice
isn, st = U.new_read(T + 20, st, T + 25); assert isn
isn, _ = U.new_read(T - 300, {}, T); assert not isn                                                          # an old read is not acted on
assert not U.owner_route(Path(os.environ["RUNNER_RUNS"]), T)

# alarm: lanes allowed > 3, ready > 5, busy = 0 for over 10 min; the text has the usage read age
al = []
def alarm(rule, text): al.append((rule, text))
st = U.idle_tick(T, gv(lanes=17), (27, 0, 17), T - 70 * 60, {}, alarm)
assert not al                                                                   # the clock starts
st = U.idle_tick(T + 11 * 60, gv(lanes=17), (27, 0, 17), T - 59 * 60, st, alarm)
assert len(al) == 1 and "70 min old" in al[0][1], al                               # age of the usage read is in the text
assert "27 ready" in al[0][1] and "17 lanes" in al[0][1], al
st = U.idle_tick(T + 12 * 60, gv(lanes=17), (27, 0, 17), T, st, alarm); assert len(al) == 1      # once, not every tick
for lv_, x in [((27, 1, 17), gv(lanes=17)), ((5, 0, 17), gv(lanes=17)), ((27, 0, 3), gv(lanes=3))]:   # busy, ready too low, lanes too low: clock resets
    s2 = U.idle_tick(T, x, lv_, T, {"idle0_since": T - 3600}, alarm); assert "idle0_since" not in s2, (lv_, s2)
# reacts within 2 min of a new usage read: the tick decides on a read younger than 2 min
assert U.fresh_read(T - 100, T) and not U.fresh_read(T - 130, T)
print("test_use_it: ok")

# wiring: ONE simulated governor_pass (dry) with a synthetic usage.json: 5% of the week left, 60 min to the reset, 27 ready, the pace brake on -> lanes started in that ONE pass
sys.argv.append("--dry-run")
import runner as R, ghcache, json, time
from datetime import datetime, timezone
def iso(t): return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
now = time.time()
R.RUNS.mkdir(exist_ok=True)
(R.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": 95.0, "at": iso(now - 30), "week_reset": iso(now + 3600)}))
R.CFG["governor_ceiling"] = 17
_pace = R.pace_step
R.pace_step = lambda gv, now: {**gv, "lanes": 0, "pace_brake": True, "why": "pace brake"}     # the daily pace brake is ON (the stuck case of the owner report)
g = R.governor_pass(0, now=now, ready=27, models={})
assert g["lanes"] == 17 and g.get("rule") == "use it or lose it", g
R.CFG["use_it_h"] = 0                                                                  # switched off: the same input gets the normal plan, not 17 by this rule
R.pace_step = lambda gv, now: {**gv, "lanes": 0, "pace_brake": True, "why": "pace brake"}
g0 = R.governor_pass(0, now=now, ready=27, models={}); assert g0.get("rule") != "use it or lose it" and g0["lanes"] == 0, g0
R.CFG.pop("use_it_h"); R.pace_step = _pace
# the owner login is NOT global: ghauth does not know the window, only the launch read (ghcache.use_it_read) may use it, and the #911 guard still holds
import ghauth
assert not hasattr(ghauth, "use_it_owner")
env = {"GH_TOKEN": "x"}; ghauth.apply(["gh", "api"], env, tok=lambda: "app"); assert env["GH_TOKEN"] == "app", env
cmd = ["gh", "issue", "list"]
assert not ghcache.owner_allowed(cmd)
with ghcache.use_it_read(): assert ghcache.owner_allowed(cmd)
assert not ghcache.owner_allowed(cmd)
(R.RUNS / "use_it_owner.json").write_text(json.dumps({"until": now + 100}))
assert U.owner_route(R.RUNS, now) and not U.owner_route(R.RUNS, now + 200)
print("test_use_it wiring: ok")

# RED fix: the window's launch read passes the budget guard even when the app is critical (only merger/canary read), and it is a REST list in gh-list shape
import budget
cmd2 = ["gh", "api", "repos/x/y/issues?state=open"]
_al = budget.allow; budget.allow = lambda *a, **k: (False, "critical")
try:
    assert not ghcache.read_allowed(cmd2)[0]
    with ghcache.use_it_read(): assert ghcache.read_allowed(cmd2)[0] and ghcache.read_allowed(["gh", "issue", "list"])[0]
finally: budget.allow = _al
fake = [{"number": 7, "labels": [{"name": "ready-for-agent"}], "created_at": "c", "updated_at": "u", "title": "t", "body": None, "user": {"login": "me"}}, {"number": 8, "pull_request": {}, "labels": []}]
rc, txt = U.rest_issues("x/y", lambda c: (0, json.dumps(fake)))
r = json.loads(txt); assert rc == 0 and len(r) == 1 and r[0]["number"] == 7 and r[0]["labels"] == [{"name": "ready-for-agent"}] and r[0]["author"] == {"login": "me"} and r[0]["body"] == "", r
assert U.rest_issues("x/y", lambda c: (1, "no"))[0] == 1
print("test_use_it budget guard + REST: ok")

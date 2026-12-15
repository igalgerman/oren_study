"""#1380 the 24 hour watch check after the cutover (#797, first Acceptance point): one test per item, the restart + ONE alarm,
the by-hand run, the nightly line and the watchdog step. Run: python3 tools/runner/test_cutover_watch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time
import cutover_watch as W, repos

I, G, D = repos.INFRA, repos.GAME, repos.DATA
H = 3600
NOW = 1_800_000_000.0
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
OK, PENDING, FAIL, UNKNOWN = W.OK, W.PENDING, W.FAIL, W.UNKNOWN

# ---- item 1: deploys from GAME green ----
run = lambda ago, concl="success": {"created_at": iso(NOW - ago), "run_started_at": iso(NOW - ago), "updated_at": iso(NOW - ago + 300), "status": "completed", "conclusion": concl}
S = NOW - 10 * H        # the watch started 10 h ago
assert W.game_deploys([run(2 * H)], S, False)[0] == OK
assert W.game_deploys([run(2 * H), run(3 * H, "failure")], S, False)[0] == FAIL
assert W.game_deploys([run(2 * H), run(3 * H, "cancelled")], S, False)[0] == OK, "a cancelled run is not a failed deploy"
assert W.game_deploys([run(20 * H, "failure")], S, False)[0] == PENDING, "a failed run from before the window does not count; nothing in the window yet"
assert W.game_deploys([], S, False)[0] == PENDING and W.game_deploys([], S, True)[0] == FAIL, "no deploy at all: pending, then FAIL at 24 h"
assert W.game_deploys(None, S, False)[0] == UNKNOWN

# ---- item 2: the game canary (the daily canary workflow in GAME) ----
assert W.game_canary([run(3 * H)], S, False)[0] == OK
assert W.game_canary([run(3 * H, "failure")], S, True)[0] == FAIL
assert W.game_canary([], S, False)[0] == PENDING and W.game_canary([], S, True)[0] == FAIL
assert W.game_canary(None, S, True)[0] == UNKNOWN

# ---- item 3: the infra canary (.runs/canary.json) ----
assert W.infra_canary({"last_ok": NOW - H}, S, False)[0] == OK
assert W.infra_canary({"last_ok": NOW - H, "fail": {"n": 7, "step": "pr", "at": NOW - 2 * H}}, S, False)[0] == FAIL
assert W.infra_canary({"last_ok": NOW - H, "run": {"n": 7, "alarmed": ["pr"]}}, S, False)[0] == FAIL
assert W.infra_canary({"last_ok": NOW - 30 * H}, S, False)[0] == PENDING and W.infra_canary({"last_ok": NOW - 30 * H}, S, True)[0] == FAIL
assert W.infra_canary(None, S, False)[0] == UNKNOWN
# #3363: a canary that does not start says why (canary.py "blocked"), and the item shows it
_s, _d = W.infra_canary({"last_ok": 1, "blocked": {"why": "governor STOP", "at": S + 10}}, S + 100, False)
assert _s == PENDING and "governor STOP" in _d, (_s, _d)

# ---- item 4: merges in both repos ----
assert W.merges({I: 3, G: 1}, False)[0] == OK
assert W.merges({I: 3, G: 0}, False)[0] == PENDING and W.merges({I: 3, G: 0}, True)[0] == FAIL
assert W.merges({I: 3, G: None}, True)[0] == UNKNOWN

# ---- item 5: the access check (#795) ----
assert W.access({I: [], G: [], D: []})[0] == OK
st, d = W.access({I: [], G: ["claude-app: the Claude app does not list the repo"], D: []}); assert st == FAIL and G in d, d
assert W.access({I: ["deploy-switch: DEPLOY_ENABLED is on in neither INFRA nor GAME"], G: [], D: []})[0] == OK, "the switch has its own item"
assert W.access(None)[0] == UNKNOWN

# ---- item 6: exactly one deploy switch on (#815) ----
assert W.deploy_switch({I: False, G: True})[0] == OK and W.deploy_switch({I: True, G: False})[0] == OK
assert W.deploy_switch({I: True, G: True})[0] == FAIL and W.deploy_switch({I: False, G: False})[0] == FAIL
assert W.deploy_switch({I: False, G: None})[0] == UNKNOWN
# #3363: an unreadable switch says in one line which repo and why (no token with the right can read Actions variables)
st_, d_ = W.deploy_switch({I: None, G: True}, {I: "cannot read"})
assert st_ == UNKNOWN and I in d_ and "Actions variables" in d_ and "\n" not in d_, d_

# ---- item 7: no open `Deploy failed` issue ----
assert W.deploy_failed(["Something else"])[0] == OK
assert W.deploy_failed(["Deploy failed", "x"])[0] == FAIL
assert W.deploy_failed(None)[0] == UNKNOWN

# ---- item 8: the GitHub budget alarm is quiet (#329, #1105) ----
assert W.budget({"level": "normal"}, S)[0] == OK and W.budget(None, S)[0] == OK, "no state file = no alarm ever raised"
assert W.budget({"level": "slow"}, S)[0] == OK, "slow is not an alarm"
assert W.budget({"level": "critical"}, S)[0] == FAIL
assert W.budget({"level": "normal", "stalls": [[NOW - 5 * H, NOW - 4 * H]]}, S)[0] == FAIL, "a stall inside the window"
assert W.budget({"level": "normal", "stalls": [[NOW - 40 * H, NOW - 39 * H]]}, S)[0] == OK, "a stall before the window"
assert W.budget({"level": "slow", "stall_at": NOW - 40 * H}, S)[0] == OK, "#2017 an old open stall_at before the start: no fail"
assert W.budget({"level": "slow", "stall_at": NOW - 2 * H}, S)[0] == FAIL, "#2017 a new stall_at after the start: fail"
assert W.budget({"level": "slow", "stall_at": NOW - 40 * H, "stall_sent": True}, S)[0] == FAIL, "#4263 an alerted stall still open crosses the start: fail"

# ---- item 9: CI minutes per repo ----
st, d = W.ci_minutes({I: 120.0, G: 80.0, D: 0.0}, {I: False, G: False, D: True}); assert st == OK and f"{G}: 80" in d, d
assert W.ci_minutes({I: 10.0, G: 5.0, D: W.PRIVATE_DAY_MIN + 1}, {I: False, G: False, D: True})[0] == FAIL, "a private repo over its share of the free quota"
assert W.ci_minutes({I: None, G: 5.0}, {I: False, G: False})[0] == UNKNOWN
assert W.ci_minutes_of([run(H), run(2 * H)]) == 10.0, "two runs of 5 min"

# ---- by hand: every item printed, exit code ----
GOOD = {"game-deploys": (OK, "1 deploy"), "game-canary": (OK, ""), "infra-canary": (OK, ""), "merges": (OK, ""), "access": (OK, ""),
        "deploy-switch": (OK, ""), "deploy-failed": (OK, ""), "budget": (OK, ""), "ci-minutes": (OK, "")}
assert set(GOOD) == set(W.ITEMS) and len(W.ITEMS) == 9
txt = W.report(GOOD, S, NOW); assert all(i in txt for i in W.ITEMS) and "10 h of 24" in txt, txt
assert W.exit_code(GOOD) == 0 and W.exit_code({**GOOD, "merges": (PENDING, "")}) == 0 and W.exit_code({**GOOD, "access": (FAIL, "x")}) == 1

# ---- tick: restart + ONE alarm, recovery, completion ----
def ticks(res, **kw):
    told, sent, logs = [], [], []
    W.tick(told.append, logs.append, send=sent.append, check=lambda start, now, final: res, **kw)
    return told, sent
W.stop()
assert W.tick(lambda *_: 1 / 0, lambda *_: None, check=lambda *a: 1 / 0, now=NOW) is None, "not started: nothing runs, nothing alarms"
assert W.line(W.load(), NOW).startswith("24h watch: not started")
W.start(NOW - 10 * H)
t, s = ticks(GOOD, now=NOW); assert t == [] and s == [] and W.load()["start"] == NOW - 10 * H, "green and young: quiet, the clock keeps running"
assert "10 h of 24" in W.line(W.load(), NOW)
bad = {**GOOD, "game-deploys": (FAIL, "1 failed run")}
t, s = ticks(bad, now=NOW + 60)
assert len(t) == 1 and len(s) == 1 and "game-deploys" in t[0], (t, s)
st = W.load(); assert st["start"] == NOW + 60 and st["restarts"] == 1 and st["failing"] == ["game-deploys"], st
t, s = ticks(bad, now=NOW + 120); assert t == [] and s == [], "the same failure again: no second alarm"
st = W.load(); assert st["start"] == NOW + 120 and st["restarts"] == 1, "still failing: the 24 hours stay held at now"
bad2 = {**bad, "access": (FAIL, "x")}
t, s = ticks(bad2, now=NOW + 180); assert len(t) == 1 and "access" in t[0] and "game-deploys" not in t[0], "a NEW failing item alarms once"
t, s = ticks(GOOD, now=NOW + 240); assert t == [] and W.load()["failing"] == [], "recovered: quiet, the clock runs from the last failure"
assert W.load()["start"] == NOW + 180 or W.load()["start"] == NOW + 180 + 0, W.load()
# unknown items neither fail nor finish the day
st0 = W.load()["start"]
t, s = ticks({**GOOD, "access": (UNKNOWN, "")}, now=st0 + 25 * H); assert t == [] and not W.load().get("done"), "an unreadable item holds the day open"
# complete: 24 h of green
t, s = ticks(GOOD, now=st0 + 25 * H); assert len(t) == 1 and "24" in t[0] and W.load().get("done"), t
t, s = ticks(bad, now=st0 + 26 * H); assert t == [] , "done is final: no more checks"
assert "green" in W.line(W.load(), st0 + 26 * H)
# a pending item at 24 h is a failure that restarts the day
W.stop(); W.start(NOW - 25 * H)
pend = {**GOOD, "merges": (FAIL, "no merge in GAME")}
t, s = ticks(pend, now=NOW); assert len(t) == 1 and W.load()["start"] == NOW

# ---- real check() wiring over a fake gh: every reader asked once, one broken reader = unknown, nothing written ----
asked = []
def fake_gh(path):
    asked.append(path)
    if "/actions/workflows/deploy.yml/runs" in path or "/actions/workflows/canary-daily.yml/runs" in path: return {"workflow_runs": [run(2 * H)]}
    if "/actions/runs?" in path: return {"workflow_runs": [run(H)]}
    if "/pulls?" in path: return [{"merged_at": iso(NOW - H)}, {"merged_at": None}, {"merged_at": iso(NOW - 99 * H)}]
    if path.endswith("/issues?state=open&per_page=100"): return [{"title": "Other"}, {"title": "Deploy failed", "pull_request": {}}]
    return None
RUNS = os.environ["RUNNER_RUNS"]
open(os.path.join(RUNS, "canary.json"), "w").write(json.dumps({"last_ok": NOW - H}))
access = {r: [] for r in (I, G, D) if r}
reports = {I: {"deploy": False, "visibility": "public"}, G: {"deploy": True, "visibility": "public"}, D: {"deploy": None, "visibility": "private"}}
res = W.run_check(S, NOW, False, gh=fake_gh, read_access=lambda: (access, reports))
assert set(res) == set(W.ITEMS), res
assert res["game-deploys"][0] == OK and res["game-canary"][0] == OK and res["infra-canary"][0] == OK and res["merges"][0] == OK, res
assert res["access"][0] == OK and res["deploy-switch"][0] == OK and res["deploy-failed"][0] == OK, res
assert res["deploy-failed"][0] == OK, "a PR titled Deploy failed is not the issue"
assert not any(p for p in asked if "-X" in p), "read-only"
assert W.run_check(S, NOW, False, gh=lambda p: None, read_access=lambda: (None, {}))["game-deploys"][0] == UNKNOWN

# ---- nightly line + watchdog step are wired ----
W.stop(); assert W.night_line(check=lambda *a: GOOD, now=NOW).startswith("24h watch: not started")
W.start(NOW - 5 * H); nl = W.night_line(check=lambda *a: bad, now=NOW); assert "game-deploys" in nl and "24h watch" in nl, nl
here = os.path.dirname(__file__)
assert "cutover_watch_tick" in open(os.path.join(here, "watchdog.py"), encoding="utf-8").read()
assert "cutover_watch" in open(os.path.join(here, "nightly.py"), encoding="utf-8").read()
# the cutover flip starts the clock, the way back stops it
import sys; sys.path.insert(0, os.path.join(here, "..", "split"))
import deploy_flip as F
W.stop(); F.note_watch(False, 0, "flipped: deploy on in X, off in Y"); assert W.load().get("start")
F.note_watch(True, 0, "flipped: deploy on in Y, off in X"); assert not W.load().get("start")
W.stop(); F.note_watch(False, 1, "refused: x"); F.note_watch(False, 0, "nothing to do: deploy is already on in X only"); assert not W.load().get("start"), "only a real flip starts it"
print("cutover_watch tests ok")

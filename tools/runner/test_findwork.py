"""#2005 find-work trigger: UNDERUSE / IDLE / BEHIND with fewer ready issues than free lanes, or credit spend under 70% of the needed daily spend ->
ONE grooming issue (ready-for-agent) + the credit-lane jobs are named + ONE owner push, at most once per 3 h; never raises lanes or caps.
Run: python3 tools/runner/test_findwork.py"""
import os, tempfile, json; os.environ["OREN_TEST"] = "1"
from pathlib import Path
import findwork as F

T0, H = 1_800_000_000, 3600
LIVE_FEW = (1, 2, 6)          # 1 ready, 2 busy of 6 lanes: 4 free lanes > 1 ready
LIVE_FULL = (5, 2, 4)         # 5 ready, 2 free lanes: enough work
CRED_OK = {"status": "on pace", "need_per_day": 6.9, "spent_24h": 6.5, "balance": 100.0, "avg_cost": 1.5}
CRED_LOW = {"status": "behind", "need_per_day": 6.9, "spent_24h": 2.0, "balance": 100.0, "avg_cost": 1.5}      # 29% of the need: under 70%
CRED_MID = {"status": "behind", "need_per_day": 6.9, "spent_24h": 5.0, "balance": 100.0, "avg_cost": 1.5}      # 72%: behind (< 90%) but not under 70%
CRED_NONE = {"status": "unknown", "need_per_day": 0.0, "spent_24h": 0.0, "balance": 0.0, "avg_cost": 1.5}

# --- the rule (pure)
assert F.decide(["UNDERUSE"], LIVE_FEW, CRED_OK) == {"groom": True, "credit": False, "why": ["UNDERUSE with 1 ready issue(s) and 4 free lane(s)"]}
for rule in ("IDLE", "BEHIND"): assert F.decide([rule], LIVE_FEW, CRED_OK)["groom"], rule
assert F.decide(["OVERUSE"], LIVE_FEW, CRED_OK) is None and F.decide(["STOPPED"], LIVE_FEW, CRED_OK) is None      # only the three starving rules
assert F.decide(["UNDERUSE"], LIVE_FULL, CRED_OK) is None, "enough ready issues for the free lanes: no find-work"
assert F.decide(["UNDERUSE"], (4, 2, 6), CRED_OK) is None, "4 ready = 4 free lanes: not fewer"
assert F.decide(["UNDERUSE"], None, CRED_OK) is None and F.decide([], LIVE_FEW, CRED_OK) is None
assert F.decide(["UNDERUSE"], LIVE_FEW, CRED_OK, groom_open=True) is None, "an open grooming issue: no second one"
d = F.decide([], LIVE_FULL, CRED_LOW); assert d and d["credit"] and not d["groom"], d                  # credit spend under 70% of the need
assert F.decide([], LIVE_FULL, CRED_MID) is None, "72% of the need is not under 70%"
assert F.decide([], LIVE_FULL, CRED_NONE) is None
assert F.usd_estimate(CRED_LOW) == 4.9 and F.usd_estimate(CRED_OK) == 0.4 and F.usd_estimate({**CRED_LOW, "spent_24h": 9.0}) == 0.0     # never above the needed pace

# --- the tick: files ONE grooming issue, STARTS a credit job, sends ONE push that says only what really happened, at most once per 3 h
def go(now, alarms=("UNDERUSE",), live=LIVE_FEW, credit=CRED_LOW, runs=None, job="post_merge_audit", filed_rc=0, groom_open=False):
    runs = runs or tempfile.mkdtemp(prefix="fw-"); pushes, filed, started, logs = [], [], [], []
    def file_issue(title, body): filed.append((title, body)); return filed_rc, "https://x/issues/9"
    def start(): started.append(1); return job            # job None = what credit_jobs.tick returns when jobs are off, the lane is busy or a job runs
    r = F.tick(now, runs, {}, pushes.append, file_issue, alarms, live, credit, start, log=logs.append, groom_open=groom_open)
    return r, pushes, filed, runs, started, logs
r, pushes, filed, runs, started, _ = go(T0)
assert r and len(pushes) == 1 and len(filed) == 1 and started, (r, pushes, filed)
t, b = filed[0]; assert t.startswith("Find work") and "groom" in b.lower() and "ready-for-agent" in b and "never raise" in b.lower(), (t, b)
assert "started credit-lane job post_merge_audit" in pushes[0] and "4.90 USD" in pushes[0] and "UNDERUSE" in pushes[0] and "queued" not in pushes[0], pushes[0]
r2, p2, f2, _, s2, _ = go(T0 + 2 * H, runs=runs); assert r2 is None and not p2 and not f2 and not s2, "once per 3 h"
r3, p3, f3, _, _, _ = go(T0 + 3 * H + 60, runs=runs); assert r3 and len(p3) == 1 and len(f3) == 1 and f3[0][0] != filed[0][0], "after 3 h again, a new title (the filing helper refuses a repeated one)"
# credit only: no grooming issue, one push with the job really started and the USD estimate
r4, p4, f4, _, _, _ = go(T0, alarms=(), live=LIVE_FULL, credit=CRED_LOW); assert r4 and not f4 and len(p4) == 1 and "started credit-lane job post_merge_audit" in p4[0] and "4.90 USD" in p4[0], (p4, f4)
# #2005 review fix: credit low but NO job could start (jobs off / none enabled / lane busy): no push, nothing "queued", no 3 h clock, a retry only after 15 min
r4b, p4b, f4b, rr4, _, lg = go(T0, alarms=(), live=LIVE_FULL, credit=CRED_LOW, job=None)
assert r4b is None and not p4b and not f4b and any("no credit-lane job could start" in m for m in lg) and not json.loads((Path(rr4) / "findwork.json").read_text()).get("at"), (p4b, lg)
_, p4c, _, _, s4c, _ = go(T0 + 60, runs=rr4, alarms=(), live=LIVE_FULL, credit=CRED_LOW, job=None); assert not s4c and not p4c, "no retry within 15 min (no push every 5 min either)"
_, p4d, _, _, s4d, _ = go(T0 + 20 * 60, runs=rr4, alarms=(), live=LIVE_FULL, credit=CRED_LOW); assert s4d and "started credit-lane job" in p4d[0], "retry after 15 min, the job starts now"
# both paths but no job starts: the push names only the grooming issue, never a credit job
r4e, p4e, f4e, _, _, _ = go(T0, credit=CRED_LOW, job=None); assert r4e and len(p4e) == 1 and "credit-lane" not in p4e[0] and "grooming" in p4e[0] and r4e["credit"] is False and len(r4e["why"]) == 1, (p4e, r4e)
# an earlier grooming issue still open: no second one while the alarms keep firing
r4f, p4f, f4f, _, _, _ = go(T0, groom_open=True, credit=CRED_OK); assert r4f is None and not f4f and not p4f
# nothing to do: no push, no file, no state
r5, p5, f5, rr, _, _ = go(T0, alarms=(), live=LIVE_FULL, credit=CRED_OK); assert r5 is None and not p5 and not f5 and not (Path(rr) / "findwork.json").exists()
# a failed filing is not reported as done; it is retried later (not at once)
r6, p6, f6, rr6, _, _ = go(T0, filed_rc=1, credit=CRED_OK); assert not p6 and len(f6) == 1, (p6, f6)
r7, p7, f7, _, _, _ = go(T0 + 60, runs=rr6, filed_rc=1, credit=CRED_OK); assert not f7, "no retry within 15 min"
r8, p8, f8, _, _, _ = go(T0 + 20 * 60, runs=rr6, credit=CRED_OK); assert len(f8) == 1 and len(p8) == 1, "retry after 15 min, now it works"
# it only queues work: the module has no lane or cap setting
src = Path(F.__file__).read_text(encoding="utf-8"); assert "max_budget_usd" not in src.replace("never touches max_budget_usd", "") and "lanes_mode" not in src
print("test_findwork: ok")

# --- #2734: a grooming task (no code) that ends DONE with no PR is closed by the runner, any other issue still blocks
assert F.is_groom_title("Find work: groom the backlog (2026-12-07 12:00)") and not F.is_groom_title("Fix the map") and not F.is_groom_title(None)
assert F.GROOM_PREFIX == "Find work: groom"
_rs = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py"), encoding="utf-8").read(); _k = _rs.index("worker said DONE but no open PR")
assert "is_groom_title" in _rs[_k - 2200:_k], "runner: the grooming task is closed before the Blocked line"
assert "worker said DONE but no open PR" in _rs[_k:_k + 100], "other issues still block"
# the task text: the Acceptance list goes into the issue body (a comment is not read)
assert "under '## Acceptance'" in F.BODY and "comment is not read" in F.BODY
print("ok #2734 grooming task without a PR")

# --- #2738: a health-regression DONE with a finding and no PR goes to the orchestrator (not STUCK); other DONE-without-PR still blocks
H = "Health regression: F4 issue to merge, median 24 h (min) (drift)"
assert F.is_health_regression_with_finding(H, "RESULT: DONE no PR needed: shown as expected, drift is one slow day")
assert not F.is_health_regression_with_finding(H, "RESULT: DONE"), "no finding"
assert not F.is_health_regression_with_finding(H, "RESULT: STUCK x")
assert not F.is_health_regression_with_finding("Fix the map", "RESULT: DONE no PR needed")
assert not F.is_health_regression_with_finding(None, None)
_h = _rs.index("is_health_regression_with_finding"); _blk = _rs[_h:_rs.index("is_health_expected_no_pr")]
assert "tell_orchestrator" in _blk and "needs-orchestrator" in _blk and '"issue", "close"' not in _blk, "runner: tells the orchestrator, never closes"
print("ok #2738 health regression without a PR")

T4314 = 1_800_000_000
# #4314: a groom issue closes only when a comment lists the issue numbers made ready
assert F.groom_close_ok(["Groomed: made ready #4301, #4302"]) and F.groom_close_ok(["x", "RESULT: DONE\nready: #12"])
assert not F.groom_close_ok([]) and not F.groom_close_ok(["Grooming done, nothing to list"]) and not F.groom_close_ok(["see https://x/issues/ no number"])
# groom is skipped when ticket_groom ran in the last 24 h and found nothing
rg = tempfile.mkdtemp(prefix="fwg-")
assert not F.groom_skip(rg, T4314)
(Path(rg) / "ticket_groom.json").write_text(json.dumps({"at": T4314 - 3 * 3600, "nothing": True}))
assert F.groom_skip(rg, T4314) and not F.groom_skip(rg, T4314 + 25 * 3600)
(Path(rg) / "ticket_groom.json").write_text(json.dumps({"at": T4314 - 3 * 3600, "nothing": False})); assert not F.groom_skip(rg, T4314)
(Path(rg) / "ticket_groom.json").write_text(json.dumps({"at": T4314 - 3 * 3600, "nothing": True}))
r9, p9, f9, _, _, _ = go(T4314, runs=rg, credit=CRED_OK); assert r9 is None and not f9, "groom skipped after an empty ticket_groom run"

# --- #3657: a `Health:` issue whose worker ended DONE EXPECTED with no PR is closed by the runner (no STUCK)
HE = "Health: C6 issues to merge, median 24 h"
assert F.is_health_expected_no_pr(HE, "RESULT: DONE EXPECTED (no PR)")
assert F.is_health_expected_no_pr(HE, "RESULT: DONE expected: reading is as designed")
assert not F.is_health_expected_no_pr(HE, "RESULT: DONE https://github.com/x/pull/1"), "a real PR result is not EXPECTED"
assert not F.is_health_expected_no_pr(HE, "RESULT: STUCK expected")
assert not F.is_health_expected_no_pr("Fix the map", "RESULT: DONE EXPECTED")
assert not F.is_health_expected_no_pr(None, None)
_k = _rs.index("is_health_expected_no_pr"); _blk = _rs[_k:_rs.index("worker said DONE but no open PR")]
assert '"issue", "close"' in _blk, "runner closes the Health: issue before the Blocked line"
print("ok #3657 EXPECTED without a PR closes")

# --- #4016: DONE "no change needed" with a stated reason closes the task with that reason; a plain DONE with no PR stays blocked
OK = "RESULT: DONE no change needed: all 8 notes are already on main (checked each file)"
assert F.no_change_reason(OK) == "all 8 notes are already on main (checked each file)", F.no_change_reason(OK)
assert F.no_change_reason("RESULT: DONE no changes needed - #1 exists in a.py, #2 exists in b.py").startswith("#1 exists")
assert F.no_change_reason("RESULT: DONE nothing to change: the guard already covers every path in x.py")
assert F.no_change_reason("RESULT: DONE") == "", "plain DONE: still blocked"
assert F.no_change_reason("RESULT: DONE no change needed") == "", "no reason stated: still blocked"
assert F.no_change_reason("RESULT: DONE no change needed.") == "" and F.no_change_reason("RESULT: DONE no change needed: ok") == "", "a bare word is no reason"
assert F.no_change_reason("RESULT: STUCK no change needed: it is all there already on main") == ""
assert F.no_change_reason("RESULT: DONE https://github.com/x/pull/1") == "" and F.no_change_reason(None) == ""
_k = _rs.index("no_change_reason"); _blk = _rs[_k:_rs.index("worker said DONE but no open PR")]
assert '"issue", "close"' in _blk and "reason" in _blk, "runner closes the issue with the reason before the Blocked line"
print("ok #4016 no change needed closes")

# --- #6430: the runner gives the stop the title and the result, so it can leave these ends uncounted
assert 'hold_rules.worker_ran(sys.modules[__name__], n, issue.get("title"), res)' in _rs
assert F.is_normal_end_without_pr("x", OK) and not F.is_normal_end_without_pr("x", "RESULT: DONE") and not F.is_normal_end_without_pr("Find work: groom x", "RESULT: STUCK y")
print("ok #6430 normal ends without a PR")

"""#4220: (1) a count-only pass (stall alarm) writes no 'pick #n refused' line; (2) a failed launch leaves no bare 'Runner: started'
comment; (3) an issue whose merged PR is older than its latest reopen is still parked at the run cap.
Run: python3 tools/runner/test_4220_runner_faults.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import runner as R; R.FACTORY_MAX = 100
R.remote._sleep = lambda s: None   # #5547: no real retry waits in the test (they made the CI job slow)

ok = lambda n: {"number": n, "labels": ["ready-for-agent", "pack"], "title": "t", "body": "do x\n\n## Acceptance\n- done\n",
                "author": {"login": "oren-study-bot", "is_bot": True}, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z"}
gv = {"lanes": 2, "stop": False}
_sv = (R.local_lanes_now, R.lanes_now, R.refusal_state, R.dead_state, R.core_held, R.pcload.busy, R.governor_now, R.log_line)
R.local_lanes_now = lambda busy, local=None: 0
R.lanes_now = lambda *a, **k: 2
R.refusal_state = lambda: {}; R.dead_state = lambda: {}; R.core_held = lambda: 0; R.pcload.busy = lambda runs, now=None: False
R.governor_now = lambda *a, **k: dict(gv)
lines = []; R.log_line = lines.append
try:
    # (1) count-only passes: the stall alarm's two counts
    R.stall_ready([ok(1), ok(2)], refuse=lambda n: n == 1)
    R._pass_now_cached([ok(1), ok(2)], lambda n: n == 1)
    assert not [l for l in lines if "refused" in l], lines
    # the real pass still logs the refusal (#3873 kept)
    R.pass_now([ok(1), ok(2)], gv, refuse=lambda n: n == 1)
    assert any("#1" in l and "refused" in l for l in lines), lines
finally:
    R.local_lanes_now, R.lanes_now, R.refusal_state, R.dead_state, R.core_held, R.pcload.busy, R.governor_now, R.log_line = _sv

# (2) a failed launch: the 'started' comment gets one line saying the launch failed; a launched worker gets none
calls = []
_sv2 = (R.gh, R.set_labels, R.tell_orchestrator, R.remote_worker, R.take_answer, R.remote_resume)
R.gh = lambda *a, **k: (calls.append(a), (0, ""))[1]
R.set_labels = lambda *a, **k: None; R.tell_orchestrator = lambda *a, **k: None
bodies = lambda n: [c[4] for c in calls if c[:3] == ("issue", "comment", str(n))]
iss = lambda n: {"number": n, "labels": ["ready-for-agent", "pack"], "title": "t", "body": "## Acceptance\n- x\n"}
try:
    def no_session(*a, **k): raise R.Blocked("cloud start failed: no session")
    R.remote_worker = no_session
    R.process_locked(iss(901), "remote")
    b = bodies(901)
    assert b[0].startswith("Runner: started") and "launch failed" in b[-1] and sum("launch failed" in x for x in b) == 1, b
    def flaky(*a, **k): raise TimeoutError("gh timed out")        # a transient error: back in the queue with no other comment
    R.remote_worker = flaky
    out = R.process_locked(iss(902), "remote")
    assert "launch failed" in bodies(902)[-1], (out, bodies(902))
    def up_then_fail(n, *a, on_start=None, **k):                   # the worker session came up, then the run failed: no launch line
        on_start({"session": "s1", "url": "u"}); raise R.Blocked("worker gave no RESULT line")
    R.remote_worker = up_then_fail
    R.process_locked(iss(903), "remote")
    assert not any("launch failed" in x for x in bodies(903)), bodies(903)
    # the owner answered a QUESTION: the answer goes to the same live session (no on_start call): no launch line (review of #4934)
    resumed_with = []
    R.take_answer = lambda n: "use option A"
    R.remote_resume = lambda n, lane, bug, session, answer, *a, **k: (resumed_with.append((session, answer)), "RESULT: STUCK worker stuck")[1]
    (R.RUNS / "905").mkdir(parents=True, exist_ok=True)
    (R.RUNS / "905" / "remote.json").write_text('{"session": "s1", "url": "u"}', encoding="utf-8")
    R.process_locked(iss(905), "remote")
    assert resumed_with == [("s1", "use option A")], resumed_with
    assert not any("launch failed" in x for x in bodies(905)), bodies(905)
finally:
    R.gh, R.set_labels, R.tell_orchestrator, R.remote_worker, R.take_answer, R.remote_resume = _sv2

# (3) run cap: a merged PR older than the latest reopen (the runner's own reopen after a failed LIVE check, minutes after the merge) is not 'already merged'
import json
MERGED = "2026-12-15T01:00:00Z"
EV = [{"event": "closed", "created_at": "2026-12-15T01:00:05Z"}, {"event": "reopened", "created_at": "2026-12-15T01:04:00Z"}]
asked, capped, stats_ = [], [], []
def pr_for(n, run=None, state="open", repo=None, merged_since=None):
    asked.append(merged_since)
    return (None, "") if merged_since and MERGED < merged_since else (77, "lane/904")
_sv3 = (R.gh, R.remote.pr_for, R.run_cap.on_cap, R.stat, R.tell_orchestrator)
R.gh = lambda *a, **k: (0, json.dumps(EV)) if a[:2] == ("api", "repos/" + R.REPO + "/issues/904/timeline?per_page=100&page=1") else (0, "")   # #4052: the timeline, paged
R.remote.pr_for = pr_for
R.run_cap.on_cap = lambda n, why, **k: (capped.append(n), "replanned")[1]
R.stat = lambda n, *a, **k: stats_.append((n, k.get("cause")))
R.tell_orchestrator = lambda *a, **k: None
try:
    R.limit_park(904, 5, "worker")
    assert capped == [904] and (904, "already_merged") not in stats_, (capped, stats_, asked)
    assert asked == ["2026-12-15T01:04:00Z"], asked
    # never reopened: the merged PR still counts (#2472 kept)
    EV[:] = [{"event": "closed", "created_at": "2026-12-15T01:00:05Z"}]; capped.clear(); asked.clear()
    R.limit_park(904, 5, "worker")
    assert capped == [] and (904, "already_merged") in stats_, (capped, stats_)
finally:
    R.gh, R.remote.pr_for, R.run_cap.on_cap, R.stat, R.tell_orchestrator = _sv3
print("ok #4220 runner faults")

"""#5544: a review held for still-pending tests resumes by itself. A PR whose tests are queued or running is not blocked: the lane is released, a later pass
starts it once the checks finished; only after a long limit one alarm says how long the CI queue is. Run: python3 tools/runner/test_5544_pending_tests.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, prfake

H1, H2 = "a" * 40, "b" * 40
BASE = {"state": "OPEN", "isDraft": False, "labels": [{"name": "pack"}], "body": "Summary\nFixes #7", "mergeable": "MERGEABLE", "files": []}
RUNNING = {**BASE, "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "QUEUED", "conclusion": ""}]}
GREEN = {**BASE, "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]}

R.ghcache.budget.level = lambda: "normal"
R.flaky_rerun = lambda *a, **k: {}
labels, said, told = [], [], []
R.set_labels = lambda n, add=(), remove=(): labels.append((n, list(add), list(remove)))
R.log_to = lambda log, t: said.append(t)
R.tell_orchestrator = told.append
R.stat = lambda *a, **k: None
R.head_oid_live = lambda pr: H1
R.pending_answer = lambda n: False
state = {"pj": RUNNING, "sha": H1}
def gh(*a, **k):
    if a and a[0] == "api" and "actions/runs" in a[1]:
        return 0, json.dumps({"total_count": 22 if "queued" in a[1] else 11})
    if a[:2] == ("api", f"repos/{R.cur_repo()}/pulls/5"):
        if state["sha"] is None: return 1, "read failed"
        rc, out = prfake.answer(a[1], state["pj"])
        pr = json.loads(out)
        pr["head"]["sha"] = state["sha"]
        return rc, json.dumps(pr)
    return prfake.gh(state["pj"])(*a, **k)
R.gh = gh
INFO = {"pr": 5, "sha": H1, "mergeable": "MERGEABLE", "verdict": "", "test": ""}
lookup = lambda n: dict(INFO)
C = [{"number": 7, "labels": ["ready-for-agent"]}]

# 1. the gate says TestsPending (still a Blocked with the #3676 words), and the run turns it into a wait: no blocked / needs-orchestrator label, lane released
try: R.tests_gate(7, 5, sleep=lambda s: None, max_wait_s=60); raise AssertionError("a pending check never starts a review")
except R.TestsPending as e: err = e
assert err.pr == 5 and "#3676" in str(err)
got = R.tests_wait(7, "pack", err, None)
assert got.startswith("WAITING:"), got
assert not any("blocked" in add or "needs-orchestrator" in add for _, add, _ in labels), labels
assert any("in-progress" in rm and "ready-for-agent" in add for _, add, rm in labels), labels

# 2. while pending: no run starts for it and it takes no lane slot; no alarm yet
assert R.open_pr_resumes(C, lookup) == []
assert R.pr_waits(7, lookup=lookup) is True
assert told == []

# 3. after the long limit: ONE alarm that names the CI queue; still held, still not blocked
hold = R._resume_file(7, "tests_hold")
h = json.loads(hold.read_text()); h["since"] -= R.TESTS_HOLD_ALARM_S + 60; h["checked"] = 0; hold.write_text(json.dumps(h))
assert R.open_pr_resumes(C, lookup) == []
h = json.loads(hold.read_text()); h["checked"] = 0; hold.write_text(json.dumps(h))
assert R.open_pr_resumes(C, lookup) == []
assert len(told) == 1 and "#7" in told[0] and "22 queued" in told[0] and "11 running" in told[0], told

# 4. the checks finish: the next pass drops the hold and starts the review by itself
state["pj"] = GREEN
h = json.loads(hold.read_text()); h["checked"] = 0; hold.write_text(json.dumps(h))
assert R.pr_waits(7, lookup=lookup) is False
assert not hold.exists()
assert R.open_pr_resumes(C, lookup) == C and R.take_resume(7) == "review"

# 5. A failed lookup or an empty sha cannot start a worker or restart the alarm.
state["pj"] = RUNNING
for incomplete, live_sha in ((None, None), ({**INFO, "sha": ""}, H1), (INFO, "")):
    told.clear()
    R.tests_wait(7, "pack", err, None)
    h = json.loads(hold.read_text())
    since = h["since"] - R.TESTS_HOLD_ALARM_S - 60
    hold.write_text(json.dumps({**h, "since": since}))
    state["sha"] = live_sha
    assert R.open_pr_resumes(C, lambda n: incomplete) == []
    assert R.pr_waits(7, lookup=lambda n: incomplete)
    assert json.loads(hold.read_text())["since"] == since
    assert len(told) == 1 and "22 queued" in told[0], told
    assert R.take_resume(7) == ""
    state["pj"] = GREEN
    state["sha"] = H1
    h = json.loads(hold.read_text())
    hold.write_text(json.dumps({**h, "checked": 0}))
    assert R.open_pr_resumes(C, lookup) == C and R.take_resume(7) == "review"
    state["pj"] = RUNNING

# #5314: the auto-wait pass asks twice in one go: first from the cached PR list (its comments can be cut: no info), then live. The first look read no checks,
# so it must not answer the second one: the wait mark of canary #653 never ended. Two complete looks still share one read.
reads, real_view = [], R.pr_rest.view
R.pr_rest.view = lambda *a, **k: (reads.append(a[2]), real_view(*a, **k))[1]
state["pj"] = RUNNING
R.tests_wait(7, "pack", err, None)
assert R.held_tests(7, None) and R.held_tests(7, INFO) and R.held_tests(7, INFO) and R.held_tests(7, None)
assert ["statusCheckRollup" in f for f in reads] == [False, True], reads
state["pj"] = GREEN
h = json.loads(hold.read_text()); hold.write_text(json.dumps({**h, "checked": 0}))
assert R.held_tests(7, None) and not R.held_tests(7, INFO) and not hold.exists()
R.pr_rest.view = real_view; state["pj"] = RUNNING

# A confirmed moved head or closed PR still releases the hold.
R.tests_wait(7, "pack", err, None)
assert not R.held_tests(7, {**INFO, "sha": H2}) and not hold.exists()
R.tests_wait(7, "pack", err, None)
state["pj"] = {**RUNNING, "state": "CLOSED"}
assert not R.held_tests(7, None) and not hold.exists()
state["pj"] = RUNNING

# 6. the pre-check's own "still running" answer (#3906) is the same wait, not a block
try: R.precheck_text(7, 5); raise AssertionError("pending")
except R.TestsPending: pass

# 7. the run's own handler comes before the Blocked handler
src = open(R.__file__, encoding="utf-8").read()
assert src.index("except TestsPending as e") < src.index("    except Blocked as e:\n        if starts.hit(n)")
print("ok")

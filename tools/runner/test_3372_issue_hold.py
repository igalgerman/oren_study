"""#3372: a cloud start refusal tied to one issue holds only that issue (1 h); other refusals keep the global pause.
Run: python3 tools/runner/test_3372_issue_hold.py"""
import os, sys, tempfile, pathlib; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R
R.RUNS = pathlib.Path(tempfile.mkdtemp(prefix="runs3372-")); told = []; R.tell_orchestrator = told.append

# classification
assert R.issue_specific("The command line is too long.") and R.issue_specific("TOOLONG: prompt is 40000 chars") and R.issue_specific("Error: missing description")
assert not R.issue_specific("Error: usage limit") and not R.issue_specific("Error: login revoked") and not R.issue_specific("some unknown text")

# 1. issue-specific: holds only #7 for 1 h, names it, one orchestrator note, no global pause
assert R.record_issue_hold(7, "The command line is too long.", now=1000) is True
assert R.record_issue_hold(7, "The command line is too long.", now=1100) is False       # one note per hold
assert len(told) == 1 and "#7" in told[0] and "too long" in told[0], told
assert R.issue_held(7, now=1200) and not R.issue_held(8, now=1200)
assert not R.issue_held(7, now=1000 + R.REFUSE_PAUSE_S)                                  # released after 1 h
assert not R.remote_paused(R.refusal_state(), 1200)                                      # other cloud starts go on
# held issue is skipped by the pick, others start
import time; R.record_issue_hold(7, "x too long: command line is too long", now=time.time())
GV = {"lanes": 5, "stop": False, "pace_far": False}
def mk(n): return {"number": n, "labels": ["ready-for-agent", "pack"], "title": f"t{n}", "body": "## Acceptance\n1. x", "createdAt": "2026-12-12T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
picks = R.pass_choice([mk(7), mk(8)], 0, 5, GV, 0, lambda n: R.issue_held(n), off=lambda n: False)
got = [c["number"] for c, _ in picks]; assert got == [8], got

# 2. not issue-specific: the global pause and the login probe path stay
assert R.refusal_pauses("Error: usage limit") is True
R.record_refusal(9, "Error: usage limit", now=2000)
assert R.remote_paused(R.refusal_state(), 2100)
print("ok")

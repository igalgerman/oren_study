"""#4672: an Opus approver that leaves no verdict is retried ONCE by script; a second empty run raises ONE alarm naming the PR and head, then the owner card.
(`verdict=none` in the journal is only the start row of the run, review_log.record at launch; it is no parsed-empty result.)
Run: python3 tools/runner/test_approver_retry.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import runner as R

H = "c" * 40; ISS = [4300]; PR = 4657
D = {"labels": [], "title": "t"}
asked, alarms, n = [], [], [0]
def fake_ask(pr, sha, issues, d, log=None):
    asked.append(sha); m = R._approver_mark(pr, sha, issues); m.parent.mkdir(parents=True, exist_ok=True); n[0] += 1; m.write_text("code%d" % n[0], encoding="utf-8"); return True
R.APPROVER_ASK = fake_ask
R.gh = lambda *a, **k: (0, '{"comments": []}')      # #5685: readable, no verdict yet (a failed read is its own state)
import alerts
alerts.raise_alarm = lambda rule, subject, text, *a, **k: alarms.append((rule, subject, text))
stuck = ["no answer"]
R.APPROVER_STUCK = lambda pr, sha, issues: stuck[0]
fake_ask(PR, H, ISS, D); asked.clear(); OLD = R._approver_code(PR, H, ISS)

# 1st empty run: no card state, no alarm, a NEW run (new code) is started
st = R.approver_first_stuck(PR, H, ISS, D)
assert st == "" and len(asked) == 1 and alarms == [], (st, asked, alarms)
assert R._approver_code(PR, H, ISS) not in ("", OLD), "the retry uses a fresh one-time code"
assert R.approver_retrying(PR, H, ISS), "mid-retry is visible (the board's WAITS-NO-CARD skips it)"
# still silent on the next pass: the retry is not repeated, still no alarm while the new run is within its time (stuck says '')
stuck[0] = ""
assert R.approver_first_stuck(PR, H, ISS, D) == "" and len(asked) == 1 and alarms == []
# 2nd empty run: ONE alarm naming PR and head, then the owner card state; a third pass does not alarm again
stuck[0] = "no answer"
assert R.approver_first_stuck(PR, H, ISS, D) == "no answer" and len(asked) == 1
assert len(alarms) == 1 and str(PR) in alarms[0][2] and H[:7] in alarms[0][2], alarms
assert R.approver_first_stuck(PR, H, ISS, D) == "no answer" and len(alarms) == 1, alarms
assert not R.approver_retrying(PR, H, ISS), "after the alarm it is no longer mid-retry"
# other states are untouched
stuck[0] = "rejected"; assert R.approver_first_stuck(PR, "d" * 40, ISS, D) == "rejected"
print("test_approver_retry: ok")

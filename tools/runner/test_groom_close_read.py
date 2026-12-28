"""#5182: the groom still-check reads the comments LIVE (REST), never the shared cache (up to 180 s old: the worker's list, posted a minute
before, was not in it: #5181, #5035); a failed read is retried, and a read that stays unreadable says so. Run: python3 tools/runner/test_groom_close_read.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R

LIST = [{"body": "Made ready: #12, #13"}]
def fake(answers, calls):
    def gh(*a, **k):
        calls.append((a, getattr(R.ghcache._TICK, "nomemo", False)))
        if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": []})     # the stale cached answer: the list is not in it yet
        return answers.pop(0) if len(answers) > 1 else answers[0]
    return gh

orig, sleep = R.gh, R.poll_sleep
waits = []
R.poll_sleep = waits.append
try:
    calls = []; R.gh = fake([(0, json.dumps(LIST))], calls)
    assert R.groom_close_why(7) == "", "the list comment exists: the task closes"
    assert calls[0][0][0] == "api" and f"repos/{R.REPO}/issues/7/comments" in calls[0][0][1] and calls[0][1], "a live REST read, past the pass memo"
    # a failed or unreadable read is retried
    for bad in ((1, "HTTP 502"), (0, "not json")):
        calls = []; R.gh = fake([bad, (0, json.dumps(LIST))], calls); waits.clear()
        assert R.groom_close_why(7) == "" and len(calls) == 2 and waits, bad
    # still unreadable: the reason says the read failed, not that the list is missing
    calls = []; R.gh = fake([(1, "HTTP 502")], calls)
    why = R.groom_close_why(7)
    assert len(calls) == 3 and "could not be read" in why and "closes only when" not in why, why
    # read fine, no list: the old rule
    R.gh = fake([(0, json.dumps([{"body": "done"}]))], [])
    assert "closes only when a comment lists" in R.groom_close_why(7)
finally: R.gh, R.poll_sleep = orig, sleep
assert "groom_close_why(n)" in open(R.__file__, encoding="utf-8").read().split("is_groom_title(issue.get")[1][:300], "the run loop uses it"
print("test_groom_close_read: ok")

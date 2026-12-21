# #4974: a PR number named in a PR body is no issue (no unreadable gate), and an owner gate that stays unreadable backs off.
# python3 tools/runner/test_gate_backoff.py
import json, os, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as R, owner_q as OQ, gate_backoff as GB
from pathlib import Path

RUNS = Path(os.environ["RUNNER_RUNS"])
NOT_FOUND = json.dumps({"data": {"repository": {"issue": None}, "rateLimit": {"cost": 1}}, "errors": [{"type": "NOT_FOUND", "path": ["repository", "issue"], "message": "Could not resolve to an Issue with the number of 4586."}]})
NO_REPO = json.dumps({"data": {"repository": None}, "errors": [{"type": "NOT_FOUND", "path": ["repository"], "message": "Could not resolve to a Repository"}]})
RATE = json.dumps({"errors": [{"type": "RATE_LIMIT", "message": "API rate limit exceeded"}]})

# ---- the cause: not_an_issue is True only for 'the repository exists, no issue has that number' ----
assert OQ.not_an_issue(NOT_FOUND)
for bad in (NO_REPO, RATE, "", None, "gh: HTTP 502", "[]", json.dumps({"data": {"repository": {"issue": None}}}),
            json.dumps({"data": {"repository": {"issue": None}}, "errors": [{"type": "NOT_FOUND", "path": ["repository", "issue"]}, {"type": "FORBIDDEN", "path": ["repository"]}]})):
    assert not OQ.not_an_issue(bad), bad

orig = OQ._read_retry
try:
    OQ._read_retry = lambda call, args, tries=None: (1, NOT_FOUND)
    OQ.LAST_WHY = ""
    assert OQ.comments(4586, gh=lambda *a: (1, "")) == [], "a PR number has no comments: no question gates it, the gate is readable"
    OQ._read_retry = lambda call, args, tries=None: (1, RATE)
    assert OQ.comments(4587, gh=lambda *a: (1, "")) is None, "a rate limit stays unreadable"
    OQ._read_retry = lambda call, args, tries=None: (1, NO_REPO)
    assert OQ.comments(4588, gh=lambda *a: (1, "")) is None, "a missing repository (token trouble) stays unreadable"
finally: OQ._read_retry = orig
tries = []
assert OQ._read_retry(lambda *a: (tries.append(1), (1, NOT_FOUND))[1], ["x"]) == (1, NOT_FOUND) and len(tries) == 1, "no issue of that number: no retries"

# ---- the back-off: a single unreadable read retries at once; 3 in a row wait 30 min with ONE alarm ----
told = []; T0 = 1_000_000.0
assert not GB.backing_off(4943, RUNS, T0) and not GB.any_waiting(RUNS, T0)
assert GB.unreadable(4943, RUNS, told.append, T0) == 1
assert not GB.backing_off(4943, RUNS, T0 + 1), "a single error retries at once"
assert GB.unreadable(4943, RUNS, told.append, T0 + 300) == 2 and not GB.backing_off(4943, RUNS, T0 + 301)
assert not told
assert GB.unreadable(4943, RUNS, told.append, T0 + 600) == 3
assert GB.backing_off(4943, RUNS, T0 + 601) and GB.any_waiting(RUNS, T0 + 601) and len(told) == 1 and "4943" in told[0]
assert GB.backing_off(4943, RUNS, T0 + 600 + 1799) and not GB.backing_off(4943, RUNS, T0 + 600 + 1801), "next try after 30 min"
assert GB.unreadable(4943, RUNS, told.append, T0 + 2500) == 4 and GB.backing_off(4943, RUNS, T0 + 2501) and len(told) == 1, "still unreadable: waits again, no second alarm"
assert not GB.backing_off(4944, RUNS, T0 + 601), "another PR is not affected"
GB.readable(4943, RUNS)
assert not GB.backing_off(4943, RUNS, T0 + 2501) and not (RUNS / GB.FILE).exists(), "a readable gate clears it"
assert GB.unreadable(4943, RUNS, told.append, T0 + 5000) == 1 and not GB.backing_off(4943, RUNS, T0 + 5001), "the count starts again"
GB.readable(4943, RUNS)
(RUNS / GB.FILE).write_text("not json"); assert not GB.backing_off(4943, RUNS, T0) and not GB.any_waiting(RUNS, T0), "a broken state file = no back-off"
(RUNS / GB.FILE).unlink()

# ---- the runner: _merge_ok_wait counts the misses; the pass starts nothing for a backing-off PR ----
import time
R.gh = lambda *a, **k: (0, json.dumps({"labels": [{"name": "owner-merge"}], "body": "Fixes #4172", "title": "t", "files": [], "baseRefName": R.BRANCH}))
R.effective_labels = lambda *a, **k: (["owner-merge"], "")
R.with_patches = lambda pr, d, log=None: d
sent = []; R.tell_orchestrator = sent.append
R.MERGE_OK = lambda pr, head, issues: "error"
for k in range(3):
    try: R._merge_ok_wait(4943, "a" * 40); raise AssertionError("must raise")
    except R.MergeOkWaiting as e: assert e.unreadable
assert len(sent) == 1 and GB.backing_off(4943, RUNS)
info = {"pr": 4943, "verdict": "PASS", "mergeable": "MERGEABLE", "sha": "a" * 40}
lookup = lambda n: info
assert R.gate_backoff_wait(4172, lookup) and R.pr_waits(4172, lookup=lookup), "no lane slot for it"
assert R.open_pr_resumes([{"number": 4172}], lookup) == [], "no start during the back-off"
R.MERGE_OK = lambda pr, head, issues: "open"
R._merge_ok_wait(4943, "a" * 40)                            # the gate was READ (open): the count is gone
assert not GB.backing_off(4943, RUNS) and not (RUNS / GB.FILE).exists()
print("OK test_gate_backoff")

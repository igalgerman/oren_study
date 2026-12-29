# #4974: a PR number named in a PR body is no issue (no unreadable gate), and an owner gate that stays unreadable backs off.
# python3 tools/runner/test_gate_backoff.py
import json, os, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as R, owner_q as OQ, gate_backoff as GB
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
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
    OQ._read_retry = lambda call, args, tries=None: (1, NOT_FOUND) if args[0] == "graphql" else (0, json.dumps({"number": 4586}))
    OQ.LAST_WHY = ""
    assert OQ.comments(4586, gh=lambda *a: (1, "")) == [], "a PR number has no comments: no question gates it, the gate is readable"
    OQ._read_retry = lambda call, args, tries=None: (1, RATE)
    assert OQ.comments(4587, gh=lambda *a: (1, "")) is None, "a rate limit stays unreadable"
    OQ._read_retry = lambda call, args, tries=None: (1, NO_REPO)
    assert OQ.comments(4588, gh=lambda *a: (1, "")) is None, "a missing repository (token trouble) stays unreadable"
finally: OQ._read_retry = orig
tries = []
assert OQ._read_retry(lambda *a: (tries.append(1), (1, NOT_FOUND))[1], ["x"]) == (1, NOT_FOUND) and len(tries) == 1, "no issue of that number: no retries"

# ---- #4956: the real gh output is the JSON answer PLUS gh's own error line (runner.run returns stdout + stderr) ----
def not_found(n, sep="\n"):
    msg = f"Could not resolve to an Issue with the number of {n}."
    return json.dumps({"data": {"repository": {"issue": None}}, "errors": [{"type": "NOT_FOUND", "path": ["repository", "issue"], "message": msg}]}) + sep + "gh: " + msg + "\n"
assert OQ.not_an_issue(not_found(3983)) and OQ.not_an_issue(not_found(3983, sep="")), "gh's matching error line after the answer"
for bad in (not_found(3983) + "gh: HTTP 502\n", NOT_FOUND + "\ngh: HTTP 502", NOT_FOUND + "\ngh: Could not resolve to an Issue with the number of 9.",
            "gh: HTTP 502\n" + not_found(3983)):
    assert not OQ.not_an_issue(bad), bad

import contextlib, io, merge_ok as MO
QI, ARCH, ISSUE, PRN, HEAD = 205, 206, 4956, 3983, "b" * 40
CARD = {"id": "c1", "body": f"<!-- owner-q:{'a' * 12} -->\n<!-- owner_q -->\n<!-- gates: #{ISSUE} -->\n**#{ISSUE}** ?", "createdAt": "2026-12-20T10:00:00Z",
        "url": "https://github.com/o/r/issues/205#issuecomment-1", "author": {"login": OQ.OWNER}}
def page(nodes): return (0, json.dumps({"data": {"repository": {"issue": {"comments": {"totalCount": len(nodes), "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}}}}}))
def world(fail=None, confirm=None):
    """A fake gh: the questions issue + archive, issue ISSUE, and PRN which is a pull request. fail = {number: (rc, text)}; confirm = the answer of the PR read."""
    def fake(*a):
        if a[1] == "graphql":
            n = int(next(x for x in a if str(x).startswith("n="))[2:])
            if n in (fail or {}): return fail[n]
            if n == QI: return page([CARD])
            if n in (ARCH, ISSUE): return page([])
            return 1, not_found(n)
        n = int(a[1].rsplit("/", 1)[1])
        assert "/pulls/" in a[1], a
        if confirm: return confirm
        return (0, json.dumps({"number": n})) if n == PRN else (1, json.dumps({"message": "Not Found", "status": "404"}) + "gh: Not Found (HTTP 404)")
    return fake

old = OQ.GH, OQ.READ_SLEEP, OQ.GATE_BACKOFF, R.gh, OQ._state
OQ.READ_SLEEP, OQ.GATE_BACKOFF = lambda s: None, ()
R.gh = lambda *a, **k: (1, "no live reads in a test")
OQ._state = lambda: {"issue": QI, "archives": [ARCH]}
def gate(issues, **kw):
    OQ.CACHE.unlink(missing_ok=True); OQ.GH = world(**kw)
    err = io.StringIO()
    with contextlib.redirect_stderr(err): st = MO.gate_state(9999, HEAD, issues)
    return st, err.getvalue()
try:
    assert gate([ISSUE, PRN])[0] == "closed", "the PR number is skipped; the unanswered question of the issue still keeps the merge closed"
    assert gate([PRN])[0] != "error", "a PR number alone is readable"
    for name, kw, n in (("rate limit", {"fail": {PRN: (1, RATE + "gh: API rate limit exceeded")}}, PRN), ("timeout", {"fail": {PRN: (124, "timeout")}}, PRN),
                        ("missing repository", {"fail": {PRN: (1, NO_REPO + "gh: Could not resolve to a Repository")}}, PRN),
                        ("confirmation read fails", {"confirm": (124, "timeout")}, PRN), ("confirmation is about another number", {"confirm": (0, json.dumps({"number": 1}))}, PRN),
                        ("the questions issue does not resolve", {"fail": {QI: (1, not_found(QI))}, "confirm": (0, json.dumps({"number": QI}))}, QI),
                        ("an archive does not resolve", {"fail": {ARCH: (1, not_found(ARCH))}, "confirm": (0, json.dumps({"number": ARCH}))}, ARCH)):
        st, log = gate([ISSUE, PRN], **kw)
        assert st == "error", (name, st)
        assert f"#{n}" in OQ.LAST_WHY, (name, OQ.LAST_WHY)
        assert f"#{n}" in log, (name, log)
    st, log = gate([4000])
    assert st == "error" and "#4000" in OQ.LAST_WHY and "#4000" in log, ("unknown or deleted number", st, OQ.LAST_WHY, log)
finally: OQ.GH, OQ.READ_SLEEP, OQ.GATE_BACKOFF, R.gh, OQ._state = old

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

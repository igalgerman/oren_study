# #1997: a fix round never carries an empty point list; with no reviewer points the points come from the failing checks (name + log tail);
# no points and no failing checks = no fix round; a worker QUESTION about a missing list never becomes an owner card.
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as r

tail = "\n".join(f"line {i}" for i in range(100)) + "\nFAIL tools/runner/test_selfreload.py: assertion"
# red CI, no reviews: the prompt names the failing check and holds the log tail (max N lines)
pts, why = r.fix_points("", [("tools-tests", tail)], max_lines=5)
assert why == "" and "tools-tests" in pts and "test_selfreload.py" in pts and "line 10" not in pts and len(pts.splitlines()) <= 7, pts
assert r.fix_points("VERDICT: FIX a; b", [("x", "t")]) == ("VERDICT: FIX a; b", "")          # reviewer points win
# the log tail goes through the secret/name filter
r.SECRETS.append("sekret-value-123")
assert "sekret-value-123" not in r.fix_points("", [("c", "token sekret-value-123")])[0]
r.SECRETS.pop()
# an empty list is refused: no review, no failing check -> no round, one log line, no session started
for bad in ("", "  \n"):
    pts, why = r.fix_points(bad, [])
    assert pts == "" and "no fix round" in why, why
    try: r.remote_fix_prompt(7, bad); raise AssertionError("empty prompt accepted")
    except ValueError: pass
started = []
logs = []; real_log = r.log_line; r.log_line = logs.append
res = r.remote_fix(7, "s1", "", lambda s, t: started.append("send") or {"ok": True}, lambda *a, **k: started.append("start") or {"ok": True}, lambda: {"state": "done", "line": "x"},
                   lambda s: None, lambda: 0, failing=lambda: [])
r.log_line = real_log
assert res.startswith("RESULT: STUCK") and started == [] and any("no fix round" in l for l in logs), (res, started, logs)
# the points come from the PR's latest VERDICT: FIX comment before the failing checks; a PASS verdict gives none
assert r.fix_points("", [("x", "t")], latest="VERDICT: FIX wrong colour; no test") == ("VERDICT: FIX wrong colour; no test", "")
real_gh = r.gh
r.gh = lambda *a, **k: (0, '{"comments":[{"body":"VERDICT: FIX wrong colour; no test","createdAt":"2026-01-01T00:00:00Z","author":{"login":"igalgerman"}}]}')
fx = r.latest_fix_verdict(5)
r.gh = lambda *a, **k: (0, '{"comments":[{"body":"VERDICT: PASS","createdAt":"2026-01-01T00:00:00Z","author":{"login":"igalgerman"}}]}')
ps = r.latest_fix_verdict(5)
r.gh = real_gh
assert "wrong colour" in fx and ps == "", (fx, ps)
# remote_fix with no reviewer text builds the points from the failing checks
sent = []
res = r.remote_fix(7, "s1", "", lambda s, t: sent.append(t) or {"ok": True}, None, lambda: {"state": "done", "line": "RESULT: DONE https://p"}, lambda s: None, lambda: 0,
                   failing=lambda: [("tools-tests", tail)])
assert res == "RESULT: DONE https://p" and "tools-tests" in sent[0], sent
# a QUESTION about a missing point list goes to the orchestrator, never to an owner card
assert r.missing_list_question("QUESTION: the fix round came with no points list, which points should I fix?")
assert not r.missing_list_question("QUESTION: should the button be red or blue?")
cards, told = [], []
import owner_q
real = (owner_q.post, r.tell_orchestrator, r.set_labels, r.gh)
owner_q.post = lambda *a, **k: cards.append(a); r.tell_orchestrator = told.append; r.set_labels = lambda *a, **k: None; r.gh = lambda *a, **k: (0, "")
try: r.park_remote(7, "QUESTION: the fix list is empty, which points do I fix?")
except r.Parked: pass
assert cards == [] and told, (cards, told)
try: r.park_remote(7, "QUESTION: red or blue button?")
except r.Parked: pass
assert len(cards) == 1
owner_q.post, r.tell_orchestrator, r.set_labels, r.gh = real
# #2618: a bare "VERDICT: FIX" (no point after it) and the runner's own placeholder are NOT points; the failing checks are read instead
for bare in ("VERDICT: FIX", "VERDICT: FIX  \n", "FIX", "VERDICT: FIX see the last VERDICT comment on PR #5"):
    assert not r.has_points(bare), bare
    pts, why = r.fix_points(bare, [])
    assert pts == "" and "no fix round" in why, (bare, pts)
    pts, why = r.fix_points(bare, [("tools-tests", "FAIL test_x")])
    assert "tools-tests" in pts and "test_x" in pts, pts
assert r.has_points("VERDICT: FIX wrong colour") and r.has_points("a real point\nVERDICT: FIX")
# #2618: a resume at fix with no real point starts the review, not a fix round
assert r.fix_resume("VERDICT: FIX see the last VERDICT comment on PR #5", {}) == ("review", "", "")
assert r.fix_resume("VERDICT: FIX", {"verdict": "VERDICT: FIX"}) == ("review", "", "")
assert r.fix_resume("VERDICT: FIX a point", {})[0] == "fix"
print("ok fix points")
# #2682: a --cloud-fix with no points and no review of the head refuses (even with failing checks); the review of the head's FIX gives the points
import json as _j
def _pv(comments, head="2026-12-01T10:00:00Z"):
    return _j.dumps({"number": 5, "mergeable": "MERGEABLE", "headRefOid": "abc1234", "commits": [{"committedDate": head}], "comments": comments})
_gh = r.gh
_started = []
_st = lambda n, t, c, **k: _started.append(t) or {"ok": True, "url": "u"}
_cj = lambda: r.cloud_job(7, "fix", "", pr_for=lambda k: (5, "lane/7"), start=_st)
r.gh = lambda *a, **k: (0, _pv([]))
out = _cj(); assert out.startswith("refused") and "review" in out and not _started, out        # no review at all
r.failing_check_points = lambda *a, **k: [("tools-tests", "FAIL test_x")]
out = _cj(); assert out.startswith("refused") and not _started, out                            # failing checks alone start nothing
r.gh = lambda *a, **k: (0, _pv([{"body": "VERDICT: FIX", "createdAt": "2026-12-01T11:00:00Z", "author": {"login": "igalgerman"}}]))
assert _cj().startswith("refused") and not _started                                            # a bare FIX holds no point
r.gh = lambda *a, **k: (0, _pv([{"body": "wrong colour\nVERDICT: FIX wrong colour", "createdAt": "2026-12-01T09:00:00Z", "author": {"login": "igalgerman"}}]))
assert _cj().startswith("refused") and not _started                                            # a FIX for an older head does not count
r.gh = lambda *a, **k: (0, _pv([{"body": "wrong colour\nVERDICT: FIX wrong colour", "createdAt": "2026-12-01T11:00:00Z", "author": {"login": "igalgerman"}}]))
assert r.head_fix_points(5) and "wrong colour" in r.head_fix_points(5)
r.gh = _gh
print("ok 2682")

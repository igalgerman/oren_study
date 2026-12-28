"""#5904: the pre-check names a PR that quietly tests less (deleted test file, net loss of checks, new skip), unless the body says `Tests removed: <why>`.
Log mode (default) only records. Run: python3 tools/runner/test_precheck_weakened.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import weakened as W, precheck as P, runner as R, prfake

def f(path, patch="", status="modified", prev=None):
    return {"filename": path, "status": status, "patch": patch, **({"previous_filename": prev} if prev else {})}
def lines(sign, *ls): return "@@ -1 +1 @@\n" + "\n".join(sign + l for l in ls)
OLD = ("import x", "assert x.a() == 1", "assert x.b() == 2", "print('ok')")

# delete
got = W.findings([f("tools/runner/test_x.py", lines("-", *OLD), "removed")])
assert len(got) == 1 and "deleted test file" in got[0] and "tools/runner/test_x.py" in got[0], got
assert W.findings([f("tools/runner/x.py", lines("-", *OLD), "removed"), f("docs/test_plan.md", "", "removed")]) == [], "not a test file"
assert W.findings([f("oren2/tests/old.test.js", "", "removed")]), "no patch: still a deletion"

# move and rename are no removal: GitHub's rename, a delete + add of the same text, checks moved between two tests
assert W.findings([f("tools/test_new.py", "", "renamed", "tools/runner/test_x.py")]) == []
assert W.findings([f("tools/runner/test_x.py", lines("-", *OLD), "removed"), f("tools/test_y.py", lines("+", *OLD), "added")]) == []
assert W.findings([f("tools/test_a.py", lines("-", "assert x.a() == 1", "assert x.b() == 2")), f("tools/test_b.py", lines("+", "assert x.a() == 1", "assert x.b() == 2"))]) == []
assert W.findings([f("tools/x_old.py", "", "renamed", "tools/test_x.py")]), "renamed out of the tests: CI no longer runs it"
got = W.findings([f("tools/runner/test_x.py", lines("-", *OLD), "removed"), f("tools/test_y.py", lines("+", *OLD[:2]), "added"), f("tools/test_z.py", lines("+", "assert 1"), "added")])
assert got, "half the text gone is no move"

# Synthetic patches model the shapes and test paths reported for the first log window.
runner_loss = f("tools/runner/test_runner.py", lines("-", *(
    "assert priority_of(item) == 1  # #5720 ladder order",
    "assert select(pool) == expected",
)))
todo_loss = f("tools/runner/test_owner_todo.py", lines("-", *(
    "assert entry is None  # #4083",
    "assert result == expected",
)))
for pr, changes, message in (
    (5844, [f("tools/test_old.py", lines("-", *OLD), "removed")], "deleted test file"),
    (5754, [runner_loss, f("tools/runner/test_5720_ladder.py", lines("+", *(
        f"assert rung_of({i}) == expected" for i in range(31)
    )), "added")], "2 fewer check(s) in tools/runner/test_runner.py"),
    (5853, [todo_loss, f("tools/runner/test_needs_you_4083.py", lines("+", *(
        f"assert audit({i}) == expected" for i in range(28)
    )), "added")], "2 fewer check(s) in tools/runner/test_owner_todo.py"),
    (6288, [f("tools/test_old.py", lines("+", "@unittest.skip('later')"))], "new skip"),
):
    verdict = P.weak_fails({"test_files": changes})
    assert verdict and message in verdict[0], (pr, verdict)

# #6036 removed two issue-labelled checks from walk.test.js and rewrote them in hush.test.js.
source = f("oren2/tests/walk.test.js", lines("-",
    "ok('#5924 hush removes Hebrew from errors', require('../ci/hush').hush(input) === expected);",
    "ok('#5924 escaped text is redacted', redacted === expected);",
))
destination = f("oren2/ci/hush.test.js", lines("+",
    "assert.equal(hush(input), expected);",
    "assert.equal(hush(encoded), expected);",
), "added")
assert W.findings([source, destination]) == [], "#6036"
helper = "tools/runner/scenarios_5523/new_case.py"
source = f("tools/runner/test_5523_scenarios.py", lines("-", "assert result == expected"))
assert W.findings([source, f(helper, lines("+", "assert run() == expected"), "added")]) == [], "#5774"
assert W.relevant(helper)
assert W.findings([
    f("tools/runner/test_source.py", lines("-", "assert 'review_claim.take(' in source")),
    f("tools/runner/test_5578_review_claim.py", lines("+", "assert claim_is_taken()", "assert another_claim_is_refused()"), "added"),
]) == [], "#5620"

got = W.findings([runner_loss, todo_loss])
assert got == [
    "2 fewer check(s) in tools/runner/test_runner.py",
    "2 fewer check(s) in tools/runner/test_owner_todo.py",
], got

got = W.findings([
    f("tools/runner/test_5523_scenarios.py", lines("-", "assert a()", "assert b()")),
    f(helper, lines("+", "assert run_a()"), "added"),
    f("tools/runner/test_5523_extra.py", lines("-", "assert c()")),
])
assert got == [
    "1 fewer check(s) in tools/runner/test_5523_scenarios.py",
    "1 fewer check(s) in tools/runner/test_5523_extra.py",
], got

# net loss of checks in an existing test; a rewritten check is none; a commented-out check is a loss
got = W.findings([f("oren2/tests/a.test.js", "@@\n-  ok('a', x);\n-  ok('b', y);\n+  ok('a', x || true);")])
assert len(got) == 1 and "1 fewer check" in got[0] and "a.test.js" in got[0], got
assert W.findings([f("oren2/tests/a.test.js", "@@\n-  ok('a', x);\n+  ok('a', y);")]) == []
assert W.findings([f("tools/test_a.py", "@@\n-assert x\n+# assert x")])
assert W.findings([f("tools/a.py", "@@\n-assert x")]) == [], "an assert in product code is no test"

# new skip
for path, line in (("oren2/tests/a.test.js", "  test.skip('a', fn)"), ("oren2/tests/a.test.js", "  it.skip('a')"), ("tools/test_a.py", "@unittest.skip('later')"),
                   ("tools/test_a.py", "@pytest.mark.skipif(True, reason='x')"), ("tools/test_a.py", "if os.name != 'nt': print('skip'); sys.exit(0)"),
                   ("oren2/tests/quarantine.txt", "chess-phone")):
    got = W.findings([f(path, "@@\n+" + line)])
    assert len(got) == 1 and "new skip" in got[0], (path, line, got)
assert W.findings([f("tools/test_a.py", "@@\n-@unittest.skip('later')\n+@unittest.skip('still later')")]) == [], "an old skip reworded is not new"
assert W.findings([f("tools/test_a.py", "@@\n+assert r == 'skipped' and not R.SKIPPED")]) == [], "the word alone is no skip"
assert W.findings([f("oren2/tests/quarantine.txt", "@@\n+# a comment")]) == []
# a brand-new test that skips on some platform tests no less than main did (false alarm seen on real merged PRs); a moved test that gains a skip does
SK = 'if os.name == "nt": print("skip"); sys.exit(0)'
assert W.findings([f("tools/test_new.py", lines("+", SK), "added")]) == []
got = W.findings([f("tools/runner/test_x.py", lines("-", *OLD), "removed"), f("tools/test_y.py", lines("+", SK, *OLD), "added")])
assert got == ["new skip in tools/test_y.py"], got
# a game suite taken off the list is a test no longer run
got = W.findings([f("oren2/tests/run.sh", '@@\n-SUITES=(math-logic reading "chess desktop")\n+SUITES=(math-logic "chess desktop")')])
assert len(got) == 1 and "reading" in got[0], got
assert W.findings([f("oren2/tests/run.sh", '@@\n-SUITES=(a b)\n+SUITES=(b a c)')]) == []

# the pre-check: log (default) passes, on refuses, off is silent, the body line allows
BAD = [f("tools/runner/test_x.py", lines("-", *OLD), "removed")]
PR = {"body": "Fixes o/r#7", "labels": [], "statusCheckRollup": [], "files": [{"path": "tools/runner/test_x.py", "additions": 0, "deletions": 4}], "test_files": BAD}
assert P.check(PR, 7) == [] and P.run(PR, 7) is None
assert len(P.check(PR, 7, tests="on")) == 1 and "Tests removed:" in P.check(PR, 7, tests="on")[0]
assert P.run(PR, 7, {"precheck_tests": "on"}).startswith("VERDICT: FIX") and P.run(PR, 7, {"precheck_tests": "off"}) is None
ok = {**PR, "body": "Fixes o/r#7\n\nTests removed: the module it tested is gone"}
assert P.check(ok, 7, tests="on") == [] and P.weak_fails(ok) == []
assert P.weak_fails({**PR, "body": "Fixes o/r#7\nTests removed:\n"}), "an empty reason is no reason"

# the runner fetches the diff, records in log mode, refuses when on
class Files:
    def __init__(self, pr): self.base = prfake.gh(pr)
    def __call__(self, *a, **k):
        if a[0] == "api" and a[1].split("?")[0].endswith("/pulls/5/files") and "page=1" in a[1]:
            return 0, json.dumps([{**x, "additions": 0, "deletions": 4} for x in BAD])
        return self.base(*a, **k)
seen, orig = [], (R.gh, R.stat, P.issue_info, dict(R.CFG))
try:
    R.gh = Files({**PR, "test_files": None}); P.issue_info = lambda n, gh=None: {"labels": [], "body": ""}
    R.stat = lambda n, lane, event, **k: seen.append((n, event, k))
    assert R.precheck_text(7, 5) is None
    assert [(n, e, k["pr"]) for n, e, k in seen] == [(7, "precheck_weak", 5)] and "test_x.py" in seen[0][2]["found"], seen
    seen.clear(); R.CFG["precheck_tests"] = "off"; assert R.precheck_text(7, 5) is None and seen == []
    R.CFG["precheck_tests"] = "on"; assert R.precheck_text(7, 5).startswith("VERDICT: FIX") and seen == []
finally:
    R.gh, R.stat, P.issue_info = orig[:3]; R.CFG.clear(); R.CFG.update(orig[3])

# every reviewer is told to judge the reason
_of = R._open_followups; R._open_followups = lambda: []
try:
    for prompt in (R.review_prompt(7, 5), R.remote_review_prompt(7, 5), R.api_review_prompt(7, 5)):
        assert "Tests removed:" in prompt and "judge the reason" in prompt
finally: R._open_followups = _of

# the 3-day log report: once, one line per flagged PR
import nightly as N
day, posts = 86400, []
st = {"precheck_weak_since": -3 * day, "precheck_weak_posted": True}
ev = [{"event": "precheck_weak", "ts": t, "pr": p, "found": w} for t, p, w in ((-10, 99, "old window"), (10, 1, "deleted test file a"), (20, 1, "deleted test file a"), (30, 2, "new skip in b"))]
N.weak_log_report(st, ev, 0, "log", posts.append); N.weak_log_report(st, ev, 2 * day, "log", posts.append); assert posts == []
N.weak_log_report(st, ev, 3 * day, "log", posts.append)
assert len(posts) == 1 and "#99:" not in posts[0] and "2 PRs" in posts[0] and "#1: deleted test file a" in posts[0] and "#2: new skip in b" in posts[0] and 'precheck_tests = "on"' in posts[0] and "1 in 10" in posts[0], posts
N.weak_log_report(st, ev, 4 * day, "log", posts.append); assert len(posts) == 1
st2 = {}; N.weak_log_report(st2, ev, 0, "on", posts.append); assert st2 == {}
print("ok #5904")

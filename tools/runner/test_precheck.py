"""#1755: the deterministic pre-check before the Opus review: fail -> FIX text for the worker, no review; pass -> None (the review is unchanged);
never approves. Run: python3 tools/runner/test_precheck.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import precheck as P, runner as R

def f(path, a=1, d=0): return {"path": path, "additions": a, "deletions": d}
GOOD = {"isDraft": False, "labels": [{"name": "pack"}], "body": "Summary\nFixes o/r#7", "files": [f("tools/runner/x.py", 40, 2), f("oren2/index.html", 9000), f("oren2/cf/public/index.html", 9000)],
        "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "kidname", "status": "IN_PROGRESS", "conclusion": ""}]}
# pass: none of the checks fire (a pending check is no failure; the huge built files are not counted)
assert P.check(GOOD, 7) == [] and P.run(GOOD, 7) is None
# each rule fails with its own plain reason
def bad(**k): return P.check({**GOOD, **k}, 7)
assert any("CI check failed: tests" in x for x in bad(statusCheckRollup=[{"name": "tests", "conclusion": "FAILURE"}]))
assert any("too big" in x for x in bad(files=[f("a.py", 6000, 1)])) and not any("too big" in x for x in bad(files=[f("a.py", 6000)]))
assert P.check({**GOOD, "files": [f("a.py", 6001)]}, 7, max_lines=0) == [], "cap 0 = off"
assert any("node_modules" in x for x in bad(files=[f("oren2/node_modules/x/y.js")])) and any("package" in x for x in bad(files=[f("package-lock.json")]))
assert any("only one of" in x for x in bad(files=[f("oren2/index.html")]))
assert any("Fixes #7" in x for x in bad(body="no link")) and not bad(body="Closes #7") and any("Fixes #7" in x for x in bad(body="Fixes #77"))
assert any("blocked" in x for x in bad(labels=[{"name": "blocked"}]))
# the FIX text is a normal RED verdict the runner's loop understands, says no review was started, and a pass text never exists
txt = P.run({**GOOD, "body": ""}, 7)
kind, text, _ = R.parse_verdict(txt)
assert kind == "fix" and "pre-check" in text and "Fixes #7" in text and "never approves" in txt
assert P.run({**GOOD, "body": ""}, 7, ) and P.run({**GOOD, "body": ""}, 7, {"precheck": False}) is None, "switch off"
assert R.parse_verdict(P.verdict_text(["x"]))[0] == "fix" and all(R.parse_verdict(P.verdict_text(["x"]))[0] != k for k in ("pass", "notes", "purple"))
# runner wiring: gh read -> text or None; unreadable / error -> None (the review starts as before, never blocked by the pre-check)
orig = R.gh
try:
    R.gh = lambda *a, **k: (0, json.dumps({**GOOD, "body": ""}))
    assert R.precheck_text(7, 5).startswith("VERDICT: FIX")
    R.gh = lambda *a, **k: (0, json.dumps(GOOD)); assert R.precheck_text(7, 5) is None
    R.gh = lambda *a, **k: (1, ""); assert R.precheck_text(7, 5) is None
    R.gh = lambda *a, **k: (0, "not json"); assert R.precheck_text(7, 5) is None
finally: R.gh = orig
# the review branch order in the run loop: the pre-check sits before the API lane and the cloud review
src = open(R.__file__, encoding="utf-8").read()
assert src.index("precheck_text(n, pr, log)) is not None") < src.index("(api := api_review(n, pr, red") < src.index("elif where == \"remote\":                  # #134"), "pre-check before every review start"
print("test_precheck: ok")

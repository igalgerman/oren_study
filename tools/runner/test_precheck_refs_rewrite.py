"""#5349: when the ONLY pre-check finding is a closing word where `Refs` is needed, the script rewrites the word itself and the review starts (no
model run); if GitHub still lists the issue in closingIssuesReferences, the PR goes back as before. Run: python3 tools/runner/test_precheck_refs_rewrite.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import precheck as P, runner as R, prfake

INFO = {"labels": ["main-red"], "body": ""}
def pr(body, **k): return {"body": body, "labels": [], "files": [], "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}], **k}

# pure: only the closing word next to THIS issue is rewritten
assert P.refs_rewrite(pr("Summary\nFixes #7\nFixes #8"), 7, INFO) == "Summary\nRefs #7\nFixes #8"
assert P.refs_rewrite(pr("closes: o/r#7 and resolved #7"), 7, INFO) == "Refs o/r#7 and Refs #7"
assert P.refs_rewrite(pr("Fixes #77, Refs #7"), 7, INFO) is None, "nothing to rewrite"
assert P.refs_rewrite(pr("Fixes #7"), 7, {"labels": [], "body": ""}) is None, "a closing word is allowed"
assert P.refs_rewrite(pr("Fixes #7"), 7, None) is None
assert P.refs_rewrite(pr("Fixes #7", labels=[{"name": "blocked"}]), 7, INFO) is None, "another finding too: the fix round handles both"
assert P.refs_rewrite(pr("Fixes the crash of #7"), 7, INFO) is None, "a wording the script cannot rewrite safely"

# runner: rewrite, check closingIssuesReferences, start the review
def run(closing):
    d = pr("Fixes #7", labels=[]); calls = []
    base = prfake.gh(lambda: d, calls=calls)
    def gh(*a, **k):
        if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": "main-red"}], "body": ""})
        if a[:2] == ("pr", "edit"): calls.append(a); d["body"] = a[a.index("--body") + 1]; return 0, ""
        if a[:2] == ("pr", "view") and a[-1] == "closingIssuesReferences":
            calls.append(a); return seq.pop(0) if len(seq) > 1 else seq[0]
        return base(*a, **k)
    if isinstance(closing, list): seq = list(closing)
    else: seq = [closing]
    orig = R.gh; R.gh = gh
    try: return R.precheck_text(7, 5), d["body"], calls
    finally: R.gh = orig

R.poll_sleep = lambda s: None
def refs(*nums): return 0, json.dumps({"closingIssuesReferences": [{"number": n, "url": f"https://github.com/{R.REPO}/issues/{n}"} for n in nums]})
text, body, calls = run(refs(8))
assert text is None and body == "Refs #7", (text, body)
assert [c[:2] for c in calls if c[0] == "pr"] == [("pr", "edit"), ("pr", "view")]
assert not [c for c in calls if c[:2] == ("pr", "comment")], "no FIX comment"
for still in (refs(7), (1, "HTTP 502")):
    text, body, _ = run(still)
    assert text and text.startswith("VERDICT: FIX") and "write `Refs #7`" in text, (still, text)
# a failed read, or the old link still shown right after the edit, is read again
for first in ((1, "HTTP 502"), refs(7)):
    text, _, calls = run([first, refs()])
    assert text is None and len([c for c in calls if c[:2] == ("pr", "view")]) == 2, (first, text)
print("test_precheck_refs_rewrite: ok")

"""#5857: find_pr answers but the `gh pr view` after it is refused: resume_lookup raises ReadRefused (retry later). It gave a PR without a number, so an orphan lost
its first-seen time and a start check took the issue as free. Run: python3 tools/runner/test_5857_lookup_refused.py"""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, remote

PR = {"number": 9, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "x", "commits": [], "comments": [], "headRefName": "lane/7"}
answer = [None]
R.gh = lambda *a, **k: answer[0] if a[:2] == ("pr", "view") else (0, json.dumps({"comments": []}))
def look(rc, out, find=9):
    answer[0] = (rc, out); R.find_pr = lambda n: find
    try: return R.resume_lookup(7)
    except remote.ReadRefused as e: return "refused: " + str(e)

assert look(0, json.dumps(PR))["pr"] == 9
assert look(0, json.dumps({**PR, "isDraft": True})) is None, "a draft PR is still no resume"
assert look(1, "", find=None) is None, "no open PR is still None, nothing more is read"
assert "budget guard" in look(1, "GitHub budget guard: retry in 2 s")
assert look(1, "").startswith("refused"), "no text at all is a refusal too"
assert look(0, "<html>").startswith("refused"), "an unreadable answer is not 'no open PR'"
# an auto-resume pass that meets it ends its look-ups for this pass, the issue stays as it was
answer[0] = (1, "GitHub budget guard"); R.find_pr = lambda n: 9; R.SKIPPED.clear()
assert R.resume_lookup_safe(7) is None and "resume" in R.SKIPPED
# not remembered as an answer inside one fill pass
with R.lookups_once():
    assert look(1, "x").startswith("refused") and look(0, json.dumps(PR))["pr"] == 9
print("ok #5857 a refused PR read is a refusal")

"""#2271 tests for restread.py: reads by REST/git, gh-shaped answers, state works with GraphQL refused. Run: python3 tools/runner/test_restread.py"""
import os, sys, json, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import restread as RR, startup as S

calls = []
def api(path):
    calls.append(path)
    if "/pulls?" in path: return 0, json.dumps([{"number": 3, "title": "T", "draft": True}, {"number": 4, "title": "U", "draft": False}])
    if "/issues?" in path: return 0, json.dumps([{"number": 1, "labels": [{"name": "pack"}]}, {"number": 3, "labels": [], "pull_request": {}}])
    if path.endswith("/issues/7"): return 0, json.dumps({"number": 7, "state": "closed", "labels": [{"name": "P2"}]})
    return 1, ""
R = "o/r"
assert RR.open_prs(api, R) == [{"number": 3, "title": "T", "isDraft": True}, {"number": 4, "title": "U", "isDraft": False}]
assert RR.open_issues(api, R) == [{"number": 1, "labels": [{"name": "pack"}]}], "PRs listed among issues are dropped"
assert RR.issue(7, api, R) == {"number": 7, "state": "CLOSED", "labels": [{"name": "P2"}]} and RR.issue(8, api, R) is None
assert all(c.startswith("repos/") for c in calls), "every read is a REST path: " + str(calls)
# try_gh: the gh read shapes the runner uses become REST; others stay on the old path (None)
rc, out = RR.try_gh(["pr", "list", "--state", "open", "--limit", "100", "--json", "number,title,isDraft"], api, R); assert rc == 0 and json.loads(out)[0]["isDraft"] is True
rc, out = RR.try_gh(["issue", "view", "7", "--json", "state"], api, R); assert rc == 0 and json.loads(out)["state"] == "CLOSED"
assert RR.try_gh(["pr", "list", "--state", "open", "--json", "number,statusCheckRollup"], api, R) is None, "a field REST list lacks stays on gh"
assert RR.try_gh(["issue", "list", "--state", "all", "--json", "number,labels"], api, R) is None
assert RR.try_gh(["issue", "comment", "7", "--body", "x"], api, R) is None and RR.try_gh(["pr", "merge", "7"], api, R) is None, "write paths untouched"
assert RR.try_gh(["issue", "view", "9", "--json", "state"], api, R)[0] == 1
# git reads: 0 API calls
git = lambda a: (0, "Fix x (#12)\nMerge noise\nAdd y (#11)\n") if a[0] == "log" else (0, "abc\trefs/heads/lane/5\ndef\trefs/heads/lane/9\n")
assert RR.merged_pr_numbers(git) == [12, 11] and RR.lane_heads(git) == {"lane/5": "abc", "lane/9": "def"}
assert RR.merged_pr_numbers(lambda a: (1, "")) is None and RR.lane_heads(lambda a: (1, "")) is None
# startup state with GraphQL refused: R.gh would fail, REST answers
import startup; S._cache = lambda: None
RR.open_prs = lambda *a, **k: [{"number": 3, "title": "T", "isDraft": False}]
RR.open_issues = lambda *a, **k: [{"number": 1, "labels": [{"name": "pack"}]}]
RR.issue = lambda *a, **k: {"number": 1, "state": "OPEN", "labels": []}
import runner; runner.gh = lambda *a, **k: (1, "GraphQL: refused")
t = S.live_state(runs=tempfile.mkdtemp()); assert "open PRs: 1" in t and "open issues: 1 (pack 1)" in t, t
print("ok #2271 restread")

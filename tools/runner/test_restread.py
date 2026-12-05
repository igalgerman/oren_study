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
assert [{k: p[k] for k in ("number", "title", "isDraft")} for p in RR.open_prs(api, R)] == [{"number": 3, "title": "T", "isDraft": True}, {"number": 4, "title": "U", "isDraft": False}]
assert [{k: i[k] for k in ("number", "labels")} for i in RR.open_issues(api, R)] == [{"number": 1, "labels": [{"name": "pack"}]}], "PRs listed among issues are dropped"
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
# #2271 acceptance 2: the watchdog's list reads go by REST; merged PRs by git; counted GraphQL calls before/after one tick's reads
import watchdog as W
tick = [("issue", "list", "--state", "open", "--limit", "200", "--json", "number,labels,createdAt,updatedAt,title,body"),
        ("issue", "list", "--state", "open", "--limit", "200", "--json", "number,labels,createdAt,title"),
        ("pr", "list", "--state", "open", "--json", "number,title,updatedAt"),
        ("pr", "list", "--state", "open", "--json", "number,isDraft,statusCheckRollup")]       # the last one stays gh (checks are not in REST)
import importlib; importlib.reload(RR); W.RR = RR     # the startup test above patched open_issues
gql = []; rest = []
def _fake_gh(*a, **k): return gql.append(a) or (0, "[]")
_fake_gh.__module__ = "runner"; runner.gh = _fake_gh
RR._api_default = lambda path: (rest.append(path) or (0, json.dumps([])))
for a in tick: W._gh_read(*a)
before, after = len(tick), len(gql)
print(f"GraphQL calls per tick reads: before {before}, after {after} (REST calls {len(rest)})")
assert before - after >= 3 and after <= before / 2 + 1 and after == 1, (before, after)
got = json.loads(RR.try_gh(list(tick[0]), lambda p: (0, json.dumps([{"number": 1, "labels": [], "title": "t", "body": "b", "created_at": "c", "updated_at": "u"}])))[1])
assert got == [{"number": 1, "labels": [], "title": "t", "body": "b", "createdAt": "c", "updatedAt": "u"}], got
# merged PRs from git, wired in remote.find_pr_repo: no `gh pr view` when git knows the PR merged
import remote
assert RR.merged_pr_known(12, git) and not RR.merged_pr_known(99, git)
seen = []
import restfake
def fakerun(cmd): return restfake.wrap(_fakerun)(cmd)
def _fakerun(cmd):
    seen.append(cmd)
    if cmd[0] == "git": return 0, "Fix x (#12)\n"
    if cmd[:3] == ["gh", "issue", "view"]: return 0, json.dumps({"comments": [{"body": "RESULT: DONE https://github.com/o/r/pull/12", "author": {"login": "x"}, "createdAt": "2026-01-01T00:00:00Z"}]})
    if cmd[:3] == ["gh", "pr", "view"]: return 0, "{}"
    return 0, "[]"
got = remote.find_pr_repo(5, run=fakerun, state="merged", fields="number", line="RESULT: DONE https://github.com/%s/pull/12" % remote.REPO)
assert got == ({"number": 12}, remote.REPO), got
assert not any(c[:3] == ["gh", "pr", "view"] for c in seen), seen
# a GAME PR #12 must not be 'merged' because INFRA main has '(#12)'
import repos
game = [r for r in repos.both(remote.REPO) if r != remote.REPO]
if game:
    seen.clear()
    got = remote.find_pr_repo(5, run=fakerun, state="merged", fields="number", line="RESULT: DONE https://github.com/%s/pull/12" % game[0])
    assert got == (None, None), got
    assert any(c[:3] == ["gh", "pr", "view"] for c in seen), seen
print("ok #2271 wiring")

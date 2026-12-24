"""#2438 tests: `gh pr view|list` reads go by REST (pr_read), lanes.py / remote.py use no GraphQL gh subcommand, starvation alarm.
Run: python3 tools/runner/test_pr_read.py"""
import os, sys, json, re, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pr_read as P

seen = []
def gh(cmd):
    seen.append(cmd); path = next(x for x in cmd[2:] if x.startswith("repos/"))
    assert "graphql" not in cmd
    if path.endswith("/pulls/7"): return 0, json.dumps({"number": 7, "title": "T", "body": "Fixes #5", "state": "closed", "merged_at": "m", "draft": False,
        "labels": [{"name": "pack"}], "head": {"ref": "lane/5", "sha": "abc"}, "created_at": "c", "updated_at": "u", "html_url": "h", "user": {"login": "x"}})
    if "/issues/7/comments" in path: return 0, json.dumps([{"user": {"login": "igalgerman"}, "body": "RESULT: DONE", "created_at": "t1"}])
    if "/pulls/7/commits" in path: return 0, json.dumps([{"sha": "abc", "commit": {"committer": {"date": "d1"}, "message": "m\n\nbody"}}])
    if "/pulls?" in path: return 0, json.dumps([{"number": 7, "state": "closed", "merged_at": "m", "draft": False, "labels": [], "head": {"ref": "lane/5", "sha": "a"}, "body": "b"},
                                                 {"number": 8, "state": "open", "merged_at": None, "draft": True, "labels": [], "head": {"ref": "lane/6", "sha": "b"}, "body": ""}])
    return 1, "nope"
R = "o/r"
rc, out = P.read(["gh", "pr", "view", "7", "--repo", R, "--json", "number,state,mergedAt,comments,commits,isDraft,headRefName"], gh, R)
d = json.loads(out); assert rc == 0 and d["state"] == "MERGED" and d["mergedAt"] == "m" and d["isDraft"] is False and d["headRefName"] == "lane/5", d
assert d["comments"][0]["author"]["login"] == "igalgerman" and d["comments"][0]["createdAt"] == "t1" and d["commits"][0]["committedDate"] == "d1", d
rc, out = P.read(["gh", "pr", "list", "--repo", R, "--state", "all", "--limit", "100", "--json", "number,state,headRefName,mergedAt,body"], gh, R)
assert [p["number"] for p in json.loads(out)] == [7, 8] and json.loads(out)[1]["state"] == "OPEN", out
rc, out = P.read(["gh", "pr", "list", "--repo", R, "--head", "lane/5", "--state", "merged", "--json", "number"], gh, R)
assert [p["number"] for p in json.loads(out)] == [7] and any("head=o%3Alane%2F5" in " ".join(c) or "head=o:lane%2F5" in " ".join(c) or "head=o:lane/5" in " ".join(c) for c in seen), seen
# not REST: checks, files, mergeable, search, writes -> None (old path)
for bad in (["gh", "pr", "view", "7", "--json", "autoMergeRequest"], ["gh", "pr", "list", "--search", "x", "--json", "number"], ["gh", "pr", "list", "--json", "number,statusCheckRollup"],
            ["gh", "pr", "merge", "7"], ["gh", "pr", "comment", "7", "--body", "x"]):
    assert P.read(bad, gh, R) is None, bad
# #2438 review (2): checks, files and mergeable are served from REST too (pr_rest builds them)
_g0 = gh
def gh(cmd):
    path = next(x for x in cmd[2:] if x.startswith("repos/"))
    if path.endswith("/pulls/7/files?per_page=100&page=1"): return 0, json.dumps([{"filename": "a.py", "additions": 2, "deletions": 1}])
    if "/actions/runs" in path: return 0, json.dumps({"workflow_runs": [{"check_suite_id": 9, "name": "tests"}]})
    if "/check-runs" in path: return 0, json.dumps({"check_runs": [{"name": "t1", "status": "completed", "conclusion": "success", "check_suite": {"id": 9}}]})
    return _g0(cmd)
rc, out = P.read(["gh", "pr", "view", "7", "--repo", R, "--json", "mergeable,files,statusCheckRollup"], gh, R)
d = json.loads(out); assert rc == 0 and d["mergeable"] == "UNKNOWN" and d["files"][0]["path"] == "a.py" and d["statusCheckRollup"][0]["conclusion"] == "SUCCESS" and d["statusCheckRollup"][0]["workflowName"] == "tests", d
# a refused REST read answers rc!=0 (the caller sees a failed read, never an absent PR)
assert P.read(["gh", "pr", "view", "99", "--repo", R, "--json", "number"], gh, R)[0] == 1
print("ok pr_read")

# acceptance (21:10 comment): lanes.py, remote.py and tester.py name no GraphQL-backed gh subcommand (issue/pr view|list); their reads are `gh api repos/...` (REST)
here = os.path.dirname(os.path.abspath(__file__))
for f in ("lanes.py", "remote.py", "tester.py", "runner.py"):
    src = open(os.path.join(here, f), encoding="utf-8").read()
    bad = re.findall(r'"gh",\s*"(?:issue|pr)",\s*"(?:view|list)"', src) + re.findall(r'"gh",\s*"api",\s*"graphql"', src)
    assert not bad, f"{f}: GraphQL-backed gh call: {bad}"
print("ok #2438 grep: no gh issue/pr view|list, no graphql in lanes.py remote.py tester.py")

# runtime: every command the lane paths send is `gh api repos/...`
import remote as r
raw_seen = []
def gh_all(cmd):
    path = next((x for x in cmd[2:] if x.startswith("repos/")), "")
    if "/issues/" in path and "/comments" in path or "/pulls?" in path or "/issues?" in path: return 0, "[]"
    if "/pulls/" in path and not path.endswith("/pulls/7") and "/commits" not in path: return 0, json.dumps({"number": int(path.split("/pulls/")[1].split("?")[0]), "head": {}, "state": "open"})
    if "/issues/" in path: return 0, json.dumps({"number": 5, "state": "open", "labels": []})
    return gh(cmd)
def run_rest(cmd):
    ref = list(map(str, cmd)); raw_seen.append(ref)
    assert ref[:2] == ["gh", "api"] and "graphql" not in ref, f"GraphQL call: {ref}"
    return gh_all(ref)
r.status(5, run=run_rest); r.review_status(7, run=run_rest, repo=R); r.cloud(run=run_rest, now=1)
r.find_pr_repo(5, run=run_rest, state="all", line="RESULT: DONE https://github.com/" + R + "/pull/7", fields="number,state,headRefName,body,commits")
import tester; tester.status(7, run=run_rest)
assert raw_seen and all(c[:2] == ["gh", "api"] for c in raw_seen), raw_seen
print("ok #2438 remote reads are REST:", len(raw_seen), "calls")

# review (3): a refused read is tried again on REST, the issue is not skipped
_s0 = r._sleep; r._sleep = lambda s: None
tries = []
def refuse_once(cmd):
    path = next((x for x in cmd[2:] if x.startswith("repos/")), "")
    if "/issues/5/comments" in path and not tries: tries.append(1); return 1, "GraphQL: exceeds 500,000 nodes / API rate limit already exceeded"
    if path.endswith("/issues/5"): return 0, json.dumps({"number": 5, "state": "open", "labels": []})
    if "/issues/5/comments" in path: return 0, json.dumps([{"user": {"login": "igalgerman"}, "body": "RESULT: DONE https://x/pull/1", "created_at": "t"}])
    return 0, "[]"
st = r.status(5, run=refuse_once)
assert tries == [1] and st["state"] == "done", (tries, st)          # the first comments read was refused; the retry answered and the issue finished
assert r.rest(lambda c: (1, "refused"), "issue", "view", 5, "--json", "comments")[0] == 1, "two refusals: a failed read, not an empty issue"
r._sleep = _s0
print("ok #2438 refused read retried on REST")

# #5041: a PR number read as an issue (REST cannot answer) runs the plain gh command once: an answer or a clean 'not an issue', never a refused read
def pr_as_issue(plain):
    calls = []
    def run(cmd):
        calls.append(cmd[:3])
        if cmd[:2] != ["gh", "api"]: return plain
        return (0, json.dumps({"number": 3962, "state": "closed", "pull_request": {}})) if cmd[2].endswith("/issues/3962") else (0, "[]")
    return calls, run
slept = []; r._sleep = slept.append
ans = json.dumps({"comments": [{"body": "RESULT: DONE https://x/pull/1"}]})
calls, run = pr_as_issue((0, ans))
assert r.rest(run, "issue", "view", 3962, "--json", "comments") == (0, ans) and calls.count(["gh", "issue", "view"]) == 1 and not slept, (calls, slept)
calls, run = pr_as_issue((1, "API rate limit exceeded"))          # the plain gh call fails too: still 'not an issue', not a failed read
assert r.rest(run, "issue", "view", 3962, "--json", "comments") == (0, "{}") and calls.count(["gh", "issue", "view"]) == 1 and not slept, (calls, slept)
assert r.find_pr_repo(3962, run=run, state="all") == (None, None)          # no ReadRefused
assert r.pr_where(3962, run=run, state="all") == (None, None, None) and not slept, slept          # no 3 tries
# a real issue that neither REST nor gh can read stays a failed read
assert r.rest(lambda c: (0, "not json") if c[:2] == ["gh", "api"] else (1, "boom"), "issue", "view", 5, "--json", "comments")[0] == 1
assert r.rest(lambda c: (1, "boom"), "issue", "view", 5, "--search", "x", "--json", "comments") == (1, "boom")
r._sleep = _s0
print("ok #5041 a PR number read as an issue is answered")

# starvation alarm: lanes running < allowed and ready work waiting for 10 min (#3206)
import idle_kind
st = {}
assert idle_kind.check(st, running=3, allowed=8, ready=10, now=0) is None
assert idle_kind.check(st, running=3, allowed=8, ready=10, now=9 * 60) is None
m = idle_kind.check(st, running=3, allowed=8, ready=10, now=10 * 60); assert m and "3" in m and "8" in m and "10" in m, m
assert idle_kind.check(st, running=3, allowed=8, ready=10, now=11 * 60) is None, "one alarm per episode"
assert idle_kind.check(st, running=8, allowed=8, ready=10, now=12 * 60) is None and st == {}, "recovered: reset"
assert idle_kind.check(st, running=3, allowed=8, ready=0, now=13 * 60) is None, "no ready work: no alarm"
m = idle_kind.check(st, running=2, allowed=8, ready=4, now=15 * 60, why="read refused"); assert m is None
m = idle_kind.check(st, running=2, allowed=8, ready=4, now=36 * 60, why="read refused"); assert m and "read refused" in m
st = {}; idle_kind.check(st, running=0, allowed=3, ready=16, now=0, blocking=2354)
m = idle_kind.check(st, running=0, allowed=3, ready=16, now=31 * 60, blocking=2354); assert m and "blocking issue #2354" in m, m      # #2543
st = {}; idle_kind.check(st, running=1, allowed=3, ready=16, now=0, blocking=2354)
assert "blocking" not in idle_kind.check(st, running=1, allowed=3, ready=16, now=31 * 60, blocking=2354)
print("ok #2438 starve")

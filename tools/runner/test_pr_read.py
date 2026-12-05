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
for bad in (["gh", "pr", "view", "7", "--json", "statusCheckRollup"], ["gh", "pr", "view", "7", "--json", "files"], ["gh", "pr", "list", "--search", "x", "--json", "number"],
            ["gh", "pr", "merge", "7"], ["gh", "pr", "comment", "7", "--body", "x"], ["gh", "pr", "view", "7", "--json", "mergeable"]):
    assert P.read(bad, gh, R) is None, bad
# a refused REST read answers rc!=0 (the caller sees a failed read, never an absent PR)
assert P.read(["gh", "pr", "view", "99", "--repo", R, "--json", "number"], gh, R)[0] == 1
print("ok pr_read")

# acceptance: the reads of lanes.py (poller) and remote.py (status, find_pr_repo, review_status, cloud) reach `gh` only as REST (gh api repos/...), never GraphQL
import ghcache as G, remote as r
G.read_allowed = lambda *a, **k: (True, "")
G.answer = lambda *a, **k: None
raw_seen = []
def run_rest(cmd):
    ref = list(map(str, cmd))
    def raw():
        raw_seen.append(list(ref))
        assert ref[:2] == ["gh", "api"] and "graphql" not in ref, f"GraphQL call: {ref}"
        return gh(ref)
    return G.call(ref, raw, now=1)
def gh2(cmd):
    path = next(x for x in cmd[2:] if x.startswith("repos/"))
    if "/pulls/" in path and "/commits" not in path: return gh(cmd) if path.endswith("/pulls/7") else (0, json.dumps({"number": 5, "head": {}}))
    if "/pulls?" in path: return 0, "[]"
    if "/issues/" in path and "/comments" in path: return 0, "[]"
    if "/issues?" in path: return 0, "[]"
    return gh(cmd)
_gh_orig = gh
def gh(cmd, _o=_gh_orig):
    path = next((x for x in cmd[2:] if x.startswith("repos/")), "")
    if "/issues/" in path and "/comments" in path or "/pulls?" in path or "/issues?" in path: return 0, "[]"
    if "/pulls/" in path and not path.endswith("/pulls/7") and "/commits" not in path: return 0, json.dumps({"number": int(path.split("/pulls/")[1].split("?")[0]), "head": {}, "state": "open"})
    return _o(cmd)
r.status(5, run=run_rest); r.review_status(7, run=run_rest, repo=R); r.cloud(run=run_rest, now=1)
r.find_pr_repo(5, run=run_rest, state="all", line="RESULT: DONE https://github.com/" + R + "/pull/7", fields="number,state,headRefName,body")
assert raw_seen and all(c[:2] == ["gh", "api"] for c in raw_seen), raw_seen
print("ok #2438 remote reads are REST:", len(raw_seen), "calls")

# starvation alarm: lanes running < allowed and ready work waiting for 15 min
import starve as S
st = {}
assert S.check(st, running=3, allowed=8, ready=10, now=0) is None
assert S.check(st, running=3, allowed=8, ready=10, now=14 * 60) is None
m = S.check(st, running=3, allowed=8, ready=10, now=15 * 60); assert m and "3" in m and "8" in m and "10" in m, m
assert S.check(st, running=3, allowed=8, ready=10, now=16 * 60) is None, "one alarm per episode"
assert S.check(st, running=8, allowed=8, ready=10, now=17 * 60) is None and st == {}, "recovered: reset"
assert S.check(st, running=3, allowed=8, ready=0, now=18 * 60) is None, "no ready work: no alarm"
m = S.check(st, running=2, allowed=8, ready=4, now=20 * 60, why="read refused"); assert m is None
m = S.check(st, running=2, allowed=8, ready=4, now=36 * 60, why="read refused"); assert m and "read refused" in m
print("ok #2438 starve")

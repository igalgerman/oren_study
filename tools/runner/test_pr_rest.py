"""#2274: the heavy `gh pr view --json commits,comments,files,statusCheckRollup` reads go over REST (gh's own GraphQL query asks for >500,000 nodes);
the GraphQL queries we write ourselves stay under the node limit. Run: python3 tools/runner/test_pr_rest.py"""
import json, os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #3420: never the live .runs
os.environ["OREN_TEST"] = "1"   # test_watchdog_guard: before any runner module is imported
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pr_rest

# ---- 1. which commands are taken over
ok = lambda *a: pr_rest.parse(["gh", "pr", "view", *a])
assert ok("5", "--json", "number,commits,comments,files,statusCheckRollup") == ("5", None, ["number", "commits", "comments", "files", "statusCheckRollup"])
assert ok("5", "--repo", "o/r", "--json", "comments")[1] == "o/r"
assert ok("5", "--json", "state,headRefOid") is None                 # light fields: gh (and the cache) as before
assert ok("5", "--json", "comments", "--jq", ".comments") is None    # a flag we cannot honour: gh as before
assert ok("5", "--json", "comments,nope") is None                    # a field REST does not build: gh as before
assert pr_rest.parse(["gh", "issue", "view", "5", "--json", "comments"]) is None

# ---- 2. the answer is built from REST only (no graphql call) and has gh's shape
SHA = "a" * 40
def fake(argv):
    assert argv[:2] == ["gh", "api"] and "graphql" not in argv, argv
    p = argv[2]
    if p.endswith("/pulls/5"): return 0, json.dumps({"number": 5, "state": "open", "draft": False, "merged": False, "mergeable": True,
                                                    "head": {"sha": SHA}, "user": {"login": "u"}})
    if "/pulls/5/files" in p: return 0, json.dumps([{"filename": "a/b.py", "additions": 1, "deletions": 2}])
    if "/pulls/5/commits" in p: return 0, json.dumps([{"sha": SHA, "commit": {"committer": {"date": "2026-12-05T10:00:00Z"}, "message": "x\n\ny"}}])
    if "/issues/5/comments" in p: return 0, json.dumps([{"user": {"login": "u"}, "body": "VERDICT: PASS", "created_at": "2026-12-05T10:05:00Z", "html_url": "h"}])
    if "/check-runs" in p: return 0, json.dumps({"total_count": 1, "check_runs": [{"name": "tools", "status": "completed", "conclusion": "success", "check_suite": {"id": 7}}]})
    if "/actions/runs" in p: return 0, json.dumps({"workflow_runs": [{"check_suite_id": 7, "name": "ci"}]})
    return 1, "unexpected " + p
rc, out = pr_rest.view("5", None, ["number", "state", "isDraft", "mergeable", "headRefOid", "commits", "comments", "files", "statusCheckRollup"], fake)
assert rc == 0, out
d = json.loads(out)
assert d["state"] == "OPEN" and d["isDraft"] is False and d["mergeable"] == "MERGEABLE" and d["headRefOid"] == SHA, d
assert d["commits"] == [{"oid": SHA, "committedDate": "2026-12-05T10:00:00Z", "messageHeadline": "x"}], d["commits"]
assert d["comments"] == [{"author": {"login": "u"}, "body": "VERDICT: PASS", "createdAt": "2026-12-05T10:05:00Z", "url": "h"}], d["comments"]
assert d["files"] == [{"path": "a/b.py", "additions": 1, "deletions": 2}], d["files"]
assert d["statusCheckRollup"] == [{"__typename": "CheckRun", "name": "tools", "workflowName": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}], d["statusCheckRollup"]
# #5924: an edited comment is marked, so approver.py never counts it
def edited(argv):
    if "/issues/5/comments" in argv[2]: return 0, json.dumps([{"user": {"login": "u"}, "body": "x", "created_at": "2026-12-05T10:05:00Z", "updated_at": "2026-12-05T11:00:00Z"}])
    return fake(argv)
import approver
assert approver._edited(json.loads(pr_rest.view("5", None, ["comments"], edited)[1])["comments"][0])
assert not approver._edited(d["comments"][0])
# the merge rules read it like a gh answer
import merge_rules
assert merge_rules.green(d)
# a failing read -> rc != 0 (the caller treats it as unreadable, never as green)
assert pr_rest.view("5", None, ["comments"], lambda a: (1, "boom"))[0] != 0
# paging: a full page asks for the next one
calls = []
def paged(argv):
    if argv[2].endswith("/pulls/5"): return fake(argv)
    calls.append(argv[2]); n = int(re.search(r"&page=(\d+)", argv[2]).group(1))
    return 0, json.dumps([{"user": {"login": "u"}, "body": str(i), "created_at": "t", "html_url": "h"} for i in range(100 if n == 1 else 3)])
rc, out = pr_rest.view("5", None, ["comments"], paged)
assert len(json.loads(out)["comments"]) == 103 and len(calls) == 2, calls

# ---- 3. the GraphQL queries we write stay under GitHub's 500,000 node limit (the largest PR / issue list they can ask for)
def nodes(q):
    """GitHub's count: every connection multiplies by its first/last of all its parents; the total is the sum over connections (+ the root)."""
    total, stack, i, mult = 1, [], 0, 1
    toks = re.finditer(r"\((?:[^()]*?)\b(?:first|last):\s*(\d+)[^()]*\)\s*(?:@\w+\([^)]*\))?\s*\{|\{|\}", q)
    for m in toks:
        s = m.group(0)
        if s == "}": mult = stack.pop() if stack else 1
        else:
            stack.append(mult)
            if s != "{": mult *= int(m.group(1)); total += mult
    return total
import ghcache, console_state, owner_q
for name, q in (("ghcache._Q", ghcache._Q), ("console_state._QUERY", console_state._QUERY), ("owner_q._CQ", owner_q._CQ)):
    n = nodes(q); assert n < 500000, f"{name}: {n} nodes (limit 500,000)"
assert nodes("{a(first:100){b(first:100){c(first:100){d}}}}") >= 1000000     # the counter sees the shape that blew the limit
print("ok")

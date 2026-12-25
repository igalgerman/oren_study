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
    if "/check-runs" in p: return 0, json.dumps({"total_count": 1, "check_runs": [{"name": "tools", "status": "completed", "conclusion": "success", "started_at": "2026-12-05T10:01:00Z",
                                                                                          "details_url": "https://github.com/o/r/actions/runs/70/job/1", "check_suite": {"id": 7}}]})
    if "/actions/runs" in p: return 0, json.dumps({"workflow_runs": [{"check_suite_id": 7, "name": "ci"}]})
    return 1, "unexpected " + p
rc, out = pr_rest.view("5", None, ["number", "state", "isDraft", "mergeable", "headRefOid", "commits", "comments", "files", "statusCheckRollup"], fake)
assert rc == 0, out
d = json.loads(out)
assert d["state"] == "OPEN" and d["isDraft"] is False and d["mergeable"] == "MERGEABLE" and d["headRefOid"] == SHA, d
assert d["commits"] == [{"oid": SHA, "committedDate": "2026-12-05T10:00:00Z", "messageHeadline": "x"}], d["commits"]
assert d["comments"] == [{"author": {"login": "u"}, "body": "VERDICT: PASS", "createdAt": "2026-12-05T10:05:00Z", "url": "h"}], d["comments"]
assert d["files"] == [{"path": "a/b.py", "additions": 1, "deletions": 2}], d["files"]
assert d["statusCheckRollup"] == [{"__typename": "CheckRun", "name": "tools", "workflowName": "ci", "status": "COMPLETED", "conclusion": "SUCCESS",
                                   "startedAt": "2026-12-05T10:01:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/70/job/1"}], d["statusCheckRollup"]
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

# ---- 4. #5949: the places that list a PR's checks, against gh 2.45.0 (`pr checks` has no --json there): the real runner.run, only the gh program is fake.
# The CI wait of the merge step is the scenario `old_gh_checks` of test_5523_scenarios.py.
import subprocess
import runner as R, merge_ok, owner_auto, review_log, budget
ck = lambda *a: pr_rest.parse_checks(["gh", "pr", "checks", *a])
assert ck("5", "--json", "name,bucket", "--repo", "o/r") == ("5", "o/r", ["name", "bucket"])
assert ck("5") is None and ck("5", "--watch") is None and ck("5", "--json", "name,nope") is None      # what REST does not build: gh as before
assert pr_rest.parse_checks(["gh", "pr", "view", "5", "--json", "name"]) is None

def check(name, status, conclusion, at="2026-12-25T01:00:00Z", run=70, suite=7):
    return {"name": name, "status": status, "conclusion": conclusion, "started_at": at, "details_url": f"https://github.com/o/r/actions/runs/{run}/job/1", "check_suite": {"id": suite}}
GH = {"runs": [], "down": False, "logs": []}
def old_gh(argv, *a, **k):
    a_, done = [str(x) for x in argv], lambda rc, out="", err="": subprocess.CompletedProcess(argv, rc, out, err)
    if a_[0] != "gh": return done(1, "", "not faked")
    if a_[1:3] == ["pr", "checks"]: return done(1, "", "unknown flag: --json\n\nUsage:  gh pr checks [<number> | <url> | <branch>] [flags]")
    if a_[1:3] == ["run", "view"]: GH["logs"].append(a_[3]); return done(0, f"log of {a_[3]}")
    path = next((x for x in a_ if x.startswith("repos/")), "")
    if "/check-runs" in path: return done(1, "", "gh: Server Error (HTTP 500)") if GH["down"] else done(0, json.dumps({"check_runs": GH["runs"]}))
    if "/actions/runs" in path: return done(0, json.dumps({"workflow_runs": [{"check_suite_id": 7, "name": "tests"}, {"check_suite_id": 8, "name": "tests"}]}))
    if path.endswith("/pulls/5"): return done(0, json.dumps({"number": 5, "state": "open", "head": {"sha": SHA, "ref": "lane/7"}, "title": "t", "mergeable": True}))
    if "/pulls/5/" in path or "/issues/5/" in path: return done(0, "[]")
    return done(1, "", "gh: Not Found (HTTP 404)")
subprocess.run = old_gh
budget.graphql_room = lambda *a, **k: False
R.time.sleep = lambda s: None
def world(*runs, down=False): GH.update(runs=list(runs), down=down, logs=[])
def unread(f):
    try: f()
    except pr_rest.ChecksUnread as e: assert "cannot read the checks of PR #5" in str(e) and "HTTP 500" in str(e), e; return True
    return False
OK_, BAD, SKIP = check("tests", "completed", "success"), check("tools", "completed", "failure", run=71), check("reuse", "completed", "skipped")

# the shared reader: gh's buckets, and only the newest run of a check
world(OK_, BAD, SKIP, check("bench", "completed", "cancelled"), check("shard", "queued", None), check("odd", "completed", "timed_out"), check("n", "completed", "neutral"), check("s", "completed", "stale"))
assert {c["name"]: c["bucket"] for c in R.read_checks(5)} == {"tests": "pass", "tools": "fail", "reuse": "skipping", "bench": "cancel", "shard": "pending", "odd": "fail", "n": "skipping", "s": "pending"}
for order in (1, -1):
    world(*[check("tests", "completed", "success", at="2026-12-25T02:00:00Z", suite=8), check("tests", "completed", "cancelled")][::order])
    assert [c["bucket"] for c in R.read_checks(5)] == ["pass"], "an older cancelled run does not count"
world(); assert R.read_checks(5) == [], "a PR with no checks is an empty list"
world(OK_, down=True); assert unread(lambda: R.read_checks(5)), "a failed read is no empty list"

# the merge-OK card after green
log = Path(tempfile.mkdtemp()) / "log"; cards = []
merge_ok.ensure_item, merge_ok.log_verdict = lambda *a, **k: cards.append(a[0]), lambda *a, **k: "VERDICT: PASS"
card = lambda: R.merge_ok_post_if_green(5, SHA, [7], title="t", log=str(log))
world(OK_, SKIP); assert card() is True and cards == [5]
world(OK_, BAD); assert card() is False and cards == [5]
assert "cannot read the checks" not in log.read_text(encoding="utf-8")
world(OK_, down=True); assert card() is False and cards == [5] and "cannot read the checks of PR #5" in log.read_text(encoding="utf-8")

# the failed-check names and logs of a fix round
world(OK_, BAD); assert R.failing_check_points(5) == [("tools", "log of 71")] and GH["logs"] == ["71"]
world(OK_); assert R.failing_check_points(5) == []
world(BAD, down=True); assert unread(lambda: R.failing_check_points(5))

# the CI evidence of an owner card
ev = lambda: owner_auto.gather_evidence({"pr": 5, "head": SHA}, live=lambda: ("OPEN", SHA))["ci"]
world(OK_); assert ev() == "green"
world(BAD); assert ev() == "not green"
world(OK_, down=True); assert ev() == "unreadable", ev()

# an owner's yes carried to a new head: a failed read is tried again
R.mech_root, R.pr_issues, R._approved_for = lambda *a, **k: (tempfile.gettempdir(), ""), lambda b: [7], lambda *a, **k: True
merge_ok.auto_carry, merge_ok.card_heads, merge_ok.carry_map = lambda *a, **k: False, lambda *a: ["b" * 40], lambda *a: {}
merge_ok.soft_carry = lambda pr, head, qcs, git, main, approved, green: approved() and green()
merge_ok.chain, review_log.carry = lambda *a, **k: ["x", "b" * 40], lambda *a, **k: None
world(OK_, down=True); assert merge_ok.auto_carry_live(5, SHA, []) is False
world(OK_); assert merge_ok.auto_carry_live(5, SHA, []) is True, "the failed read was remembered as 'not green'"
print("ok")

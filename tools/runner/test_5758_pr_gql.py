"""#5758: one PR is read by one GraphQL point while that budget has room, else by REST, with the same answer. Run: python3 tools/runner/test_5758_pr_gql.py"""
import json, os, sys, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import budget, ghcache, pr_rest

F = ["number", "url", "title", "body", "state", "isDraft", "mergeable", "headRefOid", "headRefName", "baseRefName", "createdAt", "updatedAt", "mergedAt", "closedAt",
     "author", "labels", "isCrossRepository"]
REST = {"number": 5, "html_url": "u5", "title": "t", "body": "b", "state": "open", "merged": False, "draft": False, "mergeable": True, "created_at": "c", "updated_at": "d",
        "merged_at": None, "closed_at": None, "head": {"ref": "lane/1", "sha": "a" * 40, "repo": {"full_name": "o/r"}}, "base": {"ref": "main", "sha": "b" * 40,
        "repo": {"full_name": "o/r"}}, "user": {"login": "x[bot]"}, "labels": [{"name": "pack"}]}
GQL = {"number": 5, "url": "u5", "title": "t", "body": "b", "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "createdAt": "c", "updatedAt": "d", "mergedAt": None,
       "closedAt": None, "headRefName": "lane/1", "headRefOid": "a" * 40, "baseRefName": "main", "headRepository": {"nameWithOwner": "o/r"},
       "baseRepository": {"nameWithOwner": "o/r"}, "author": {"__typename": "Bot", "login": "x"}, "labels": {"nodes": [{"name": "pack"}]}}
BOT = {"viewer": {"login": "b[bot]"}}

# #5376: a joined name makes GitHub refuse every GraphQL PR read; the fake answers here cannot see that
words = pr_rest._PR_Q.replace("{", " ").replace("}", " ").split()
assert "headRefName" in words and "headRefOid" in words, words

def read(rest=None, gql=None, gql_answer=None):
    """-> (the view, the calls made): 'graphql' and 'rest'."""
    calls = []
    def call(argv):
        if "graphql" in argv:
            calls.append("graphql")
            return gql_answer or (0, json.dumps({"data": {**BOT, "repository": {"pullRequest": {**GQL, **(gql or {})}}}}))
        calls.append("rest"); return 0, json.dumps({**REST, **(rest or {})})
    rc, out = pr_rest.view("5", "o/r", F, call); assert rc == 0, out
    return json.loads(out), calls

def room(left, age=0, pool="graphql"): budget._save({"_pools": {"app": {pool: [left, 5000, time.time() - age]}}})

# no reading, a low one, an old one, only a core one: REST as before
want, calls = read(); assert calls == ["rest"], calls
for kw in ({"left": 2400}, {"left": 4900, "age": 9999}, {"left": 4900, "pool": "core"}): room(**kw); assert read()[1] == ["rest"], kw
# room: one GraphQL call, no REST call, the same answer
room(4000); assert read() == (want, ["graphql"]), read()
for rest, gql in (({"mergeable": False}, {"mergeable": "CONFLICTING"}), ({"mergeable": None}, {"mergeable": "UNKNOWN"}), ({"draft": True}, {"isDraft": True}),
                  ({"state": "closed", "closed_at": "e"}, {"state": "CLOSED", "closedAt": "e"}),
                  ({"state": "closed", "merged": True, "merged_at": "m", "mergeable": None}, {"state": "MERGED", "mergedAt": "m", "mergeable": "UNKNOWN"}),
                  ({"head": {**REST["head"], "repo": {"full_name": "z/r"}}}, {"headRepository": {"nameWithOwner": "z/r"}}),
                  ({"head": {**REST["head"], "repo": None}}, {"headRepository": None}), ({"user": {"login": "h"}}, {"author": {"__typename": "User", "login": "h"}})):
    got, calls = read(rest, gql); assert calls == ["graphql"], gql
    budget._save({}); assert read(rest)[0] == got, gql
    room(4000)
# any doubt: REST answers
for bad in ((1, "refused"), (0, "not json"), (0, '{"data":{"repository":{"pullRequest":null}}}'), (0, '{"data":null}'),
            (0, json.dumps({"data": {**BOT, "repository": {"pullRequest": {**GQL, "number": 6}}}}))):
    assert read(gql_answer=bad) == (want, ["graphql", "rest"]), bad
# a real answer's low count stops the next one
low = {"cost": 1, "remaining": 100, "limit": 5000, "resetAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 900))}
assert read(gql_answer=(0, json.dumps({"data": {**BOT, "repository": {"pullRequest": GQL}, "rateLimit": low}})))[1] == ["graphql"]
assert read()[1] == ["rest"]
# the count of a real GraphQL answer is used although REST answers (core) report a newer count of the same token every second
now = time.time()
budget._save({}); budget.observe_gql("app", 4400, 5000, now + 900, now=now - 20); budget.observe("app", 4000, 5000, now=now, pool="core")
assert read()[1] == ["graphql"]
budget._save({}); budget.observe_gql("app", 4400, 5000, now - 1, now=now - 20); assert read()[1] == ["rest"]      # past its reset: unknown
# a refused GraphQL budget (the count can still show room after a secondary limit) is not asked; a refused REST budget does not matter here
room(4000); ghcache.mark_limited("app", "secondary rate limit", res="graphql"); assert read()[1] == ["rest"]
ghcache.LIMITED.unlink(); ghcache.mark_limited("app", "secondary rate limit", res="core"); assert read()[1] == ["graphql"]
ghcache.LIMITED.unlink()
# the query never waits for a limit to end
seen = []
def waits(argv): seen.append(("graphql" in argv, ghcache.waiting_allowed())); return (1, "secondary rate limit") if "graphql" in argv else (0, json.dumps(REST))
assert pr_rest.view("5", "o/r", F, waits)[0] == 0 and seen == [(True, False), (False, True)], seen
# the count belongs to the login that answered, and the points are logged
for login, who in (("b[bot]", "app"), ("someone", "owner")):
    budget._save({}); room(4000); ghcache.CALLS.write_text("")
    read(gql_answer=(0, json.dumps({"data": {"viewer": {"login": login}, "repository": {"pullRequest": GQL}, "rateLimit": low}})))
    assert list(budget._load()["_gql"]) == [who], (login, budget._load())
    assert " cost pr graphql_cost=1 " in ghcache.CALLS.read_text()
print("ok")

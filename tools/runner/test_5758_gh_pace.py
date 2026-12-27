"""#5758: the GitHub budget guard follows the time left to the reset: on pace late in the hour = normal, so the runner keeps starting lanes. Run: python3 tools/runner/test_5758_gh_pace.py"""
import os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import budget as B
T = 1_800_000_000
def at(left, mins, reset=True):
    B.STATE.unlink(missing_ok=True); B.observe("app", left, 5000, now=T, reset=T + mins * 60 if reset else None); return B.level(now=T)
H = "HTTP/2 200\nX-Ratelimit-Limit: 5000\nX-Ratelimit-Remaining: 1372\nX-Ratelimit-Reset: %d\nX-Ratelimit-Resource: %s\n\n[]"
assert B.header_reset(H % (T, "core")) == T and B.header_reset(H % (T, "search")) is None and B.header_reset("[]") is None
assert at(1372, 15) == "normal", "24 Dec 20:00: 27% left, 15 min to go"
assert at(1372, 15, reset=False) == "slow", "reset unknown: the full limits, as before"
assert at(1372, 60) == "slow" and at(900, 60) == "critical", "a full hour to go: the full limits"
assert at(400, 15) == "slow" and at(200, 15) == "critical", "far off pace is still held late in the hour"
assert at(100, 1) == "critical" and at(400, 1) == "normal", "the last minutes keep a small reserve (MIN_SHARE)"
assert at(1372, -1) == "slow", "a reset that passed says nothing: the full limits until a new reading"
# a newer reading without a reset keeps the known one; the GraphQL answer is not scaled
at(4000, 15); B.observe("app", 1372, 5000, now=T); assert B.level(now=T) == "normal"
B.observe_gql("app", 1500, 5000, T + 900, T); assert B.level(now=T) == "slow"
# slow: the runner reads every 3 s (a pass gets through), another reader waits its 30 s
at(400, 15); assert B.allow("runner", "app", T)[0] and not B.allow("runner", "app", T + 1)[0] and B.allow("runner", "app", T + 3)[0]
assert B.allow("view", "app", T)[0] and not B.allow("view", "app", T + 20)[0]
# both pools of one refresh count: a low GraphQL pool never hides behind a scaled core one, and the refusal names the pool that refused
def two(core, gql, mins=15):
    B.STATE.unlink(missing_ok=True); B.observe("app", 5000, 5000, now=T, reset=T + mins * 60)
    B.observe_rate({"core": [core, 5000], "graphql": [gql, 5000]}, "app", now=T); return B.level(now=T)
assert two(850, 900) == "critical", "core 17% is on pace, GraphQL 18% is not"
assert "(app:graphql)" in B.allow("view", "app", T)[1], B.allow("view", "app", T)
two(850, 900); assert B.pool(now=T) == "app:core" and B.low_pool(now=T) == "app:graphql", "the usage note names the pool that decided"
assert two(3000, 900) == "critical" and two(1372, 4500) == "normal"
two(850, 900); B.observe("app", 840, 5000, now=T + 60); assert B.level(now=T + 60) == "critical", "a newer core header does not drop the GraphQL count"
assert B.level(now=T + B.GQL_MAX_AGE + 1) == "normal", "an old GraphQL count is dropped"
# GitHub counts one token's REST reads in several budgets by address (25 Dec 00:12): each path is held by its own budget only
P, I = "repos/{o}/{r}/pulls/{n}", "repos/{o}/{r}/issues/{n}"
def groups(pulls, issues, mins=60, at=T, apart=24):
    B.STATE.unlink(missing_ok=True); B.observe("app", issues, 5000, now=at, reset=at + mins * 60, path=I); B.observe("app", pulls, 5000, now=at, reset=at + mins * 60 + apart, path=P)
groups(56, 2532)
assert B.allow("view", "app", T, path=I) == (True, ""), "issue reads go on while the pulls budget is empty"
assert not B.allow("runner", "app", T, path=P)[0] and "(app:core)" in B.allow("runner", "app", T, path=P)[1], "a pulls read is held"
for _ in range(3):                                                                    # the order of the answers no longer decides
    B.observe("app", 2531, 5000, now=T, reset=T + 3600, path=I); assert B.level("app", T, P) == "critical" and B.level("app", T, I) == "normal"
    B.observe("app", 55, 5000, now=T, reset=T + 3624, path=P); assert B.level("app", T, P) == "critical" and B.level("app", T, I) == "normal"
assert B.level("app", T, "repos/{o}/{r}/labels") == "critical" and B.level("app", T) == "critical" and B.level(now=T) == "critical", "unknown path / no path: the lowest"
B.observe("app", 54, 5000, now=T, reset=T + 3625, path="repos/{o}/{r}/labels")          # 1 s of jitter is the same budget
assert len(B._load()["_groups"]["app"]) == 2 and B._load()["_paths"]["app"]["repos/{o}/{r}/labels"] == B._load()["_paths"]["app"][P]
groups(56, 2532, mins=5); N = T + 5 * 60 + 10                                           # the issues hour is over, the pulls one is not (24 s apart)
assert B.level("app", N, I) == "normal" and B.level("app", N, P) == "critical"
assert B.level("app", N + 20, P) == "normal", "its own reset passed: a new budget"
groups(2532, 56, mins=5); B.observe("app", 56, 5000, now=T, reset=T + 3000, path="repos/{o}/{r}/labels")      # P's hour ends, a third budget is empty and still runs
E = T + 5 * 60 + 24; assert B.level("app", E + 1, P) == "normal" and B.level("app", E + B.FRESH_S - 30, P) == "normal", "just after its reset: a new budget"
assert B.level("app", E + B.FRESH_S + 31, P) == "critical", "no count came back since its reset: held like a path never seen, not allowed for ever"
B.observe("app", 4000, 5000, now=E + 400, reset=E + 3900, path=P); assert B.level("app", E + 400, P) == "normal", "its own new count decides again"
groups(56, 2532, mins=5)
B.observe("app", 100, 5000, now=N + 20, reset=N + 3620, path=P); assert B.level("app", N + 20, P) == "critical" and len(B._load()["_groups"]["app"]) == 1
# GraphQL has its own budget: an empty REST group does not hold it, and a low GraphQL pool still holds every read as before
groups(56, 2532); assert B.level("app", T, "graphql") == "normal"
B.observe_gql("app", 500, 5000, T + 900, T); assert B.level("app", T, "graphql") == "critical" and B.level("app", T, I) == "critical"
# a state file from before the groups, and a reading without a path, work as before
B.STATE.unlink(missing_ok=True); B.observe("app", 900, 5000, now=T, reset=T + 3600); assert "_groups" not in B._load() and B.level("app", T, I) == "critical" and B.pct("app", T) == 18
# the read cache asks with the address of the call, and stores the answer under it
import ghcache as G
G.RUNS.mkdir(parents=True, exist_ok=True); groups(56, 2532, at=(now := int(__import__("time").time())))
G.caller_of = lambda cmd: "view:api"
R_ = "repos/a/b/"
assert G.read_allowed(["gh", "api", R_ + "issues/7?per_page=1"], "app", now)[0] and not G.read_allowed(["gh", "api", R_ + "pulls/7"], "app", now)[0]
assert G.read_allowed(["gh", "api", "graphql", "-f", "query=query{viewer{login}}"], "app", now)[0]
cmd = ["gh", "api", R_ + "commits/main/status"]
ans = f"HTTP/2.0 200 OK\nX-Ratelimit-Limit: 5000\nX-Ratelimit-Remaining: 2000\nX-Ratelimit-Reset: {now + 3601}\nX-Ratelimit-Resource: core\n\n{{}}"
assert G.cond_run(cmd, (cmd[2], False, None), "app", lambda: (0, ans), now)[0] == 0
d = B._load(); assert d["_paths"]["app"]["repos/{o}/{r}/commits/main/status"] == d["_paths"]["app"][I] and d["_groups"]["app"][str(now + 3600)][0] == 2000, d
print("ok")

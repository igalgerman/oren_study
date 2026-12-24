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
print("ok")

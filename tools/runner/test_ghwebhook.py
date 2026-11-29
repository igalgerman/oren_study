# Unit test for ghwebhook.py (#1110): python tools/runner/test_ghwebhook.py
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghwebhook as W

NOW = 1_800_000_000
conf = lambda: {"url": "https://site.test/", "push_key": "p", "read_key": "r"}
calls = []
def fake(events, code=200):
    def http(method, url, key):
        calls.append((method, url, key)); return code, {"events": events}
    return http

assert W.pull(NOW, http=fake([]), conf=lambda: None) is None, "no console.json -> no pull"
assert W.live(NOW) is False and W.should_refresh(10, NOW) is True, "not live: polling as before"
assert W.pull(NOW, http=fake([], 500), conf=conf) is None and W.live(NOW) is False, "a failed pull is not live"
assert W.pull(NOW, http=fake([]), conf=conf) == 0 and W.live(NOW) is False, "reachable but no event ever: not live (cannot prove the webhook works)"
assert W.pull(NOW, http=fake([{"id": 3}, {"id": 5}]), conf=conf) == 2 and W.live(NOW) is True
assert calls[-1][1].endswith("/api/gh-events?since=0") and calls[-1][2] == "r"
assert W.should_refresh(5, NOW) is True, "an unseen event -> refresh now"
W.refreshed()
assert W.should_refresh(5, NOW) is False, "live, nothing new, cache young -> skip"
assert W.should_refresh(W.SLOW_S, NOW) is True, "live: still refresh every SLOW_S"
assert W.pull(NOW + 60, http=fake([]), conf=conf) == 0 and calls[-1][1].endswith("since=5"), "cursor moves on"
assert W.live(NOW + 60 + W.LIVE_PULL_S + 1) is False, "pulls stopped -> back to polling"
assert W.live(NOW + 60 + W.LIVE_EVENT_S + 1) is False, "pull ok but no event for a day -> back to polling"
assert W.pull(NOW + 61, http=fake([{"id": "x"}, "junk", {}]), conf=conf) == 0, "junk rows are ignored"
print("OK ghwebhook")

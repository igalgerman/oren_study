"""#2724: ready issues that cannot start (owner merge-OK on an open PR, core cap full) are not 'work ready'. Run: python3 tools/runner/test_ready_hold.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import ready_hold as RH

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", *labels], "body": body, "createdAt": "2026-12-07T00:00:00Z"}
def pr(n, *labels): return {"number": 900 + n, "state": "OPEN", "headRefName": f"lane/{n}", "body": f"Fixes #{n}", "labels": [{"name": l} for l in labels]}

# a plain ready issue is startable
assert RH.split([iss(1)], [], max_core=1) == {"startable": [1], "owner": [], "core": []}
# an issue whose open PR waits for the owner's merge-OK is held by the owner, not startable
assert RH.split([iss(2)], [pr(2, "owner-merge")], max_core=1) == {"startable": [], "owner": [2], "core": []}
# the issue's own Tier R label too
assert RH.split([iss(3, "no-automerge")], [], max_core=1)["owner"] == [3]
# core cap full: a core issue is held by the core limit; a pack issue still starts
r = RH.split([iss(4, "core"), iss(5, "pack")], [], max_core=1, core_held=1)
assert r == {"startable": [5], "owner": [], "core": [4]}, r
# core cap free: it starts
assert RH.split([iss(4, "core")], [], max_core=1, core_held=0)["startable"] == [4]
# Blocked by an open issue: not ready at all (in none of the lists)
assert RH.split([iss(6, body="Blocked by: #1"), iss(1)], [], max_core=1) == {"startable": [1], "owner": [], "core": []}
# main cause: the largest held bucket, 'none' when nothing is held
assert RH.main_cause({"owner": 5, "core": 2, "startable": 1}) == "owner merge-OK on an open PR"
assert RH.main_cause({"owner": 0, "core": 3, "startable": 0}) == "core limit full"
assert RH.main_cause({"owner": 0, "core": 0, "startable": 4}) == "startable work (governor / pass)"
assert RH.main_cause({}) == "none"
print("ok")

# health: a free lane + only owner-held ready work is NOT an idle minute; it is counted under its holder
import health as H, time
class FakeR:
    MAX_CORE = 1
    @staticmethod
    def core_held(): return 0
    @staticmethod
    def gate(i): return i, []
    import runner as _r
    ready_issues = staticmethod(_r.ready_issues); lane_of = staticmethod(_r.lane_of)
cache = {"open": [{"number": 2, "labels": [{"name": "ready-for-agent"}], "body": ""}], "prs": [pr(2, "owner-merge")]}
assert H.ready_split(cache, FakeR)["owner"] == [2] and H.ready_split(cache, FakeR)["startable"] == []
cache["prs"] = []
assert H.ready_split(cache, FakeR)["startable"] == [2]
now = 1_800_000_000.0
c = {"now": now, "idle_ticks": [now - 300 * i for i in range(2)], "idle_held": [[now - 300 * i, "owner"] for i in range(5)] + [[now - 3000, "core"]]}
assert H.idle_split(c) == {"startable": 10.0, "owner": 25.0, "core": 5.0, "main": "owner merge-OK on an open PR"}, H.idle_split(c)
print("ok2")

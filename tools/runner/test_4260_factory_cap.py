"""#4260: area:game counts as game in the factory cap; the cap alone holding all ready work for 30 min raises FACTORY-CAP.
Run: python3 tools/runner/test_4260_factory_cap.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, usage_alarms as U

# 1. side_of
assert R.side_of(["area:game", "pack", "P2"]) == "game", "area:game + pack is game"
assert R.side_of(["pack", "P2"]) == "infra" and R.side_of(["core"]) == "game" and R.side_of(["game"]) == "game"
assert R.side_of(["infra", "area:game"]) == "infra", "an explicit infra label still wins"

# 2. the pass reason names the cap and the held count: proved by test_3873_cap_reason.py (#3873)

# 3. alarm: only the cap holds ready work (startable 0, factory held 3), lanes free, for 30 min
now = 1_000_000.0
live = (0, 1, 4, {"factory": 3})
out, st = U.evaluate({}, 0, [], now, {}, live=live)
assert not [x for x in out if x[0] == "FACTORY-CAP"], "not yet"
out, st = U.evaluate({}, 0, [], now + 29 * 60, st, live=live)
assert not [x for x in out if x[0] == "FACTORY-CAP"], "29 min: not yet"
out, st = U.evaluate({}, 0, [], now + 31 * 60, st, live=live)
a = [x for x in out if x[0] == "FACTORY-CAP"]
assert a and "3 ready issue(s)" in a[0][1] and "factory_max_pct" in a[0][1] and a[0][2] is False, out
assert not [x for x in out if x[0] == "IDLE-HELD"], "one alarm, not two"
# the cap plus an owner hold: IDLE-HELD still names the owner part only
out, _ = U.evaluate({}, 0, [], now + 31 * 60, {"held_since": now}, live=(0, 1, 4, {"owner": 2, "factory": 3}))
assert [x for x in out if x[0] == "IDLE-HELD"] and "owner" in [x for x in out if x[0] == "IDLE-HELD"][0][1], out
# startable work or no free lane clears the clock
_, st2 = U.evaluate({}, 0, [], now + 40 * 60, st, live=(2, 1, 4, {"factory": 3}))
assert "factory_since" not in st2
_, st3 = U.evaluate({}, 0, [], now + 40 * 60, st, live=(0, 4, 4, {"factory": 3}))
assert "factory_since" not in st3
# watchdog passes the factory count
assert '"factory": len(sp.get("factory", []))' in open(os.path.join(os.path.dirname(__file__), "watchdog.py")).read()
print("ok #4260 factory cap")

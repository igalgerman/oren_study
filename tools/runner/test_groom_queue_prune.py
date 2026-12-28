"""#5228: the groomer's night queue drops numbers that are not open issues; the 26 h alarm counts only open tasks it can judge now.
Run: python3 tools/runner/test_groom_queue_prune.py. No gh, no model (OREN_TEST)."""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_events as GE, groom_fake as K
from groom_fake import NOW, issue

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

K.flags(groom="on")
G.IO["world"] = lambda: {}
G.IO["events"] = lambda: []
G.IO["tokens_today"] = lambda t: 0

def tick(queued, cache):
    """One tick on a fresh runs folder with `queued` numbers queued 27 h ago. -> (queue numbers left, alarm texts)."""
    runs = Path(tempfile.mkdtemp(prefix="groom-runs-"))
    G._write(runs / G.STATE, {"queue": {str(n): {"ts": NOW - 27 * 3600, "why": "blocked"} for n in queued}})
    alarms = []
    GE.tick(NOW, runs, cache=cache, alarm=lambda s, x: alarms.append(x))
    return sorted(int(k) for k in G._read(runs / G.STATE, {}).get("queue") or {}), alarms

def blocked_by(n, b): return {**issue(n), "body": f"Blocked by: #{b}"}

# closed (10) and a PR number (11) leave the queue; the open one (1) stays and is named by the alarm
q, al = tick([1, 10, 11], {"open": [issue(1)], "closed": [{**issue(10), "state": "CLOSED"}]})
check("closed and PR numbers are removed", q == [1], q)
check("open and old: one alarm, counting only it", len(al) == 1 and "1 task(s)" in al[0] and "#1)" in al[0], al)

# only closed numbers queued: the queue empties and nothing is alarmed
q, al = tick([10], {"open": [issue(1)], "closed": []})
check("closed only: no alarm", q == [] and al == [], (q, al))

# deferred by the blocked-chain rule (4 is 3 deep): stays queued, not counted
chain = [issue(1), blocked_by(2, 1), blocked_by(3, 2), blocked_by(4, 3)]
q, al = tick([4], {"open": chain, "closed": []})
check("deferred: kept in the queue, no alarm", q == [4] and al == [], (q, al))
q, al = tick([4, 3], {"open": chain, "closed": []})
check("deferred is not counted beside a judgeable one", q == [3, 4] and len(al) == 1 and "1 task(s)" in al[0] and "#3)" in al[0], (q, al))

# an empty or unreadable open list removes nothing (and a partial one too)
for name, cache in (("empty", {"open": [], "closed": []}), ("no key", {}), ("unreadable", {"open": None}), ("partial", {"open": [issue(1)], "open_complete": False})):
    q, _ = tick([1, 10], cache)
    check(f"{name} cache removes nothing", q == [1, 10], q)

# A tight week pauses the alarm clock while event triggers still queue tasks.
hour = 3600
world = {"flow": {}}
runs = K.setup(G, K.FakeGH([issue(1), issue(2)]), world=world,
               propose=lambda t: (False, "claude exit 1: down", 0))
week = {"week_pct": 95.0, "week_projected": 130.0}
G.IO["week"] = lambda: week
before_wait = {"ts": NOW - 27 * hour, "why": "blocked"}
G._write(runs / G.STATE, {"queue": {"1": before_wait}})

def queue_alarms():
    return [message for name, message in K.ALARMS if name == "groom-queue"]

G.tick(NOW, runs)
world["flow"]["two_fix_verdicts"] = [2]
G.tick(NOW + 30 * hour, runs)
G.tick(NOW + 60 * hour, runs)
check("no queue alarm across days of intentional waiting", queue_alarms() == [], queue_alarms())
expected_queue = {"1": before_wait, "2": {"ts": NOW + 30 * hour, "why": "fix2"}}
queue = G._read(runs / G.STATE, {}).get("queue")
check("wait preserves entries and their original timestamps and reasons", queue == expected_queue, queue)

week = {"week_pct": 40.0, "week_projected": 80.0}
G.tick(NOW + 85 * hour, runs)
check("no queue alarm 25 h after the last waiting tick", queue_alarms() == [], queue_alarms())
G.tick(NOW + 87 * hour, runs)
alarms = queue_alarms()
check("both tasks count 27 h after the last waiting tick", len(alarms) == 1 and "2 task(s)" in alarms[0], alarms)
G.tick(NOW + 87 * hour + 60, runs)
check("queue alarm only once on the same day", len(queue_alarms()) == 1, queue_alarms())
G.tick(NOW + 111 * hour, runs)
check("still unjudged: queue alarm returns the next day", len(queue_alarms()) == 2, queue_alarms())

if fails: print("FAIL\n- " + "\n- ".join(fails)); sys.exit(1)
print("OK")

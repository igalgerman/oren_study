"""#4371 P0 watch. Run: python3 tools/runner/test_p0_watch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p0_watch as P
H = 3600
alarms = []; al = lambda rule, subject, text: alarms.append((rule, subject, text))
def issue(n, *labels, body=""): return {"number": n, "labels": [{"name": l} for l in ("P0",) + labels], "body": body}
def run(cache, t, st): return P.tick(cache=cache, alarm=al, now=t, st=st)

# no ready label: alarm after 2 h, naming the reason
st = {}; c = {"open": [issue(1)], "prs": []}
assert run(c, 0, st) == [] and run(c, 2 * H - 1, st) == [] and alarms == []
assert run(c, 2 * H, st) == [1] and alarms[0][0] == "P0-NO-WORKER" and "no ready-for-agent label" in alarms[0][2], alarms
# the same reason is not repeated
assert run(c, 5 * H, st) == [] and len(alarms) == 1
# the reason changes -> named again
c = {"open": [issue(1, "ready-for-agent")], "prs": []}
assert run(c, 6 * H, st) == [1] and "lanes full" in alarms[-1][2]
# a worker runs: forgotten; a new gap starts a new 2 h clock
c = {"open": [issue(1, "ready-for-agent", "in-progress")], "prs": []}; assert run(c, 7 * H, st) == [] and st == {}
c = {"open": [issue(1, "ready-for-agent")], "prs": []}; assert run(c, 8 * H, st) == [] and run(c, 9 * H, st) == []
# parked / blocked / waiting PR reasons
alarms.clear(); st = {}
c = {"open": [issue(2, "parked"), issue(3, "blocked"), issue(4, "ready-for-agent", body="Blocked by: #3"), issue(5, "ready-for-agent"), issue(6, "ready-for-agent", "ready-for-agent"), {"number": 7, "labels": [{"name": "P1"}]}],
     "prs": [{"number": 50, "state": "OPEN", "headRefName": "lane/5"}]}
run(c, 0, st); assert sorted(run(c, 2 * H, st)) == [2, 3, 4, 5, 6]
txt = {a[1]: a[2] for a in alarms}
assert "parked" in txt["#2"] and "blocked" in txt["#3"] and "Blocked by" in txt["#4"] and "PR #50" in txt["#5"] and "lanes full" in txt["#6"], txt
assert "#7" not in txt                                         # not a P0
# A scheduled reading is quiet until its Due time, then the normal timer applies.
from datetime import datetime
deadline = datetime(2030, 1, 2, 12).timestamp()
alarms.clear(); st = {}
c = {"open": [issue(9, "verifying", body="Due: 2030-01-02 12:00")]}
assert run(c, deadline - 3 * H, st) == []
assert run(c, deadline - H, st) == [] and alarms == []
assert run(c, deadline + 1, st) == []
assert run(c, deadline + 1 + 2 * H, st) == [9]
assert alarms[-1][0] == "P0-NO-WORKER"
# state on disk, no cache = None
assert P.tick(cache={}, alarm=al, now=1) is None
P.tick(cache={"open": [issue(8)], "prs": []}, alarm=al, now=0); assert "8" in P._load()
import alarm_names as AN; assert AN.name_he("P0-NO-WORKER") != AN.GENERIC
print("p0_watch tests OK")

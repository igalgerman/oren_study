# #4957: the day rule. Replays the 17-18 Dec pattern (tasks 4345, 3893, 3978: a waiting PR re-entered every ~5 min as a no-model resume run,
# merge-OK / owner-gate waits) and the 20 Dec pattern (4172, 4233: an unreadable owner gate = RETRY every ~5 min). Both are the same path:
# a run entry whose wait is refunded (#1662), so starts.take / the cap of 6 never counted them. Run: python3 tools/runner/test_4957_day_rule.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4957-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json, calendar; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as r, starts, israel_time

RUNS = r.RUNS
alarms = []
DAY_PARK = starts.ON_DAY
starts.ON_DAY = lambda n, lim: alarms.append((n, lim))
T0 = calendar.timegm((2026, 12, 18, 0, 5, 0))            # 18 Dec 02:05 Israel (UTC+2)
entry = lambda n, t, labels=(): starts.take_day(n, labels, runs=RUNS, lim=5, now=t)

def replay(n, t0, times, labels=()):
    """-> how many entries started; the rest were refused with LimitHit."""
    ok = 0
    for i in range(times):
        try: entry(n, t0 + i * 300, labels); ok += 1
        except starts.LimitHit: pass
    return ok

# the task 3893 pattern: 68 entries in one day, one every 5 min: exactly 5 start, the 6th is refused, ONE alarm
assert replay(3893, T0, 68) == 5 and alarms == [(3893, 5)], alarms
# the 4345 pattern (48 entries): the refund of every waiting run kept the cap-6 count at 0, the day count does not
assert replay(4345, T0, 6) == 5 and (4345, 5) in alarms
for _ in range(25):                                      # the old path: take + settle_waiting refund, count flat, never refused
    b = starts.count(3978, RUNS); starts.take(3978, "review-3978", runs=RUNS, lim=6); starts.refund(3978, b, RUNS, "merge-OK")
assert starts.count(3978, RUNS) == 0
# the 4172 / 4233 pattern (RETRY on an unreadable gate, 57 and 38 entries on 20 Dec)
T20 = calendar.timegm((2026, 12, 20, 9, 20, 0))
assert replay(4172, T20, 57) == 5 and replay(4233, T20, 38) == 5
assert [a[0] for a in alarms].count(4172) == 1 and [a[0] for a in alarms].count(4233) == 1
# the refusal is a LimitHit: the run function returns PARKED, no worker, no model
try: entry(3893, T0 + 3600); raise AssertionError("still refused the same Israel day")
except starts.LimitHit as e: assert "more than 5" in str(e)
# the next Israel day starts at 0 (21:59 UTC = 23:59 Israel, 22:01 UTC = 00:01 Israel next day)
assert israel_time.day(calendar.timegm((2026, 12, 18, 21, 59, 0))) == "2026-12-18" and israel_time.day(calendar.timegm((2026, 12, 18, 22, 1, 0))) == "2026-12-19"
assert replay(3893, calendar.timegm((2026, 12, 18, 22, 1, 0)), 5) == 5
# normal tasks: 5 entries a day are fine; the canary is exempt; lim 0 = off; a desk (n 0) is no issue
assert replay(5001, T0, 5) == 5 and not [a for a in alarms if a[0] == 5001]
assert replay(653, T0, 30, labels=["canary"]) == 30
starts.take_day(0, runs=RUNS, lim=5); starts.take_day(5002, runs=RUNS, lim=0)
# end_run / reset (every finished run) do not give the day count back; a hand `starts.py reset` does
starts.end_run(3893, RUNS); starts.reset(3893, RUNS)
try: entry(3893, calendar.timegm((2026, 12, 18, 22, 2, 0))); raise AssertionError("6th of the day after end_run/reset")
except starts.LimitHit: pass
starts._day_file(3893, RUNS).unlink()
entry(3893, calendar.timegm((2026, 12, 18, 22, 3, 0)))

# the runner's park: blocked + manual, one comment, one alarm line to the orchestrator, no planner / diagnosis issue
labels, said, told = [], [], []
r.set_labels = lambda n, add=(), remove=(): labels.append((n, tuple(add), tuple(remove)))
r.gh = lambda *a, **k: said.append(a) or (0, "")
r.tell_orchestrator = lambda t: told.append(t)
r.day_park(4172, 5)
assert labels == [(4172, ("blocked", "manual"), ("in-progress", "ready-for-agent"))] and len(said) == 1 and len(told) == 1 and told[0].startswith("DAYCAP #4172")
assert DAY_PARK is r.day_park
print("ok")

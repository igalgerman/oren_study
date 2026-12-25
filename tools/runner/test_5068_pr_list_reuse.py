"""#5068 (pure: imports pr_list only): the open-PR heavy fields are read ONCE for all readers of the watchdog, not once per step.
(1) a second read inside pr_list.reusing makes no per-PR call, for 3 and for 20 PRs; outside it every read is live (the merge path); (2) two threads reading together share one refill
(single flight); (3) a changed merge state (checks done/failed, conflict) reads that PR again and only it.
Run: python3 tools/runner/test_5068_pr_list_reuse.py"""
import json, os, sys, threading, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = __import__("tempfile").mkdtemp(prefix="runs-test-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr_list as PL

FIELDS = "number,updatedAt,headRefOid,labels,statusCheckRollup,comments,commits,files"

STATE = {}   # PR number -> its mergeStateStatus now

def fake(n, views, delay=0.0):
    """A GitHub that refuses the heavy list as too large (the real answer for 22 PRs) and answers each `pr view` for one PR."""
    def gh(*a, **k):
        if a[:2] == ("pr", "list"):
            f = a[a.index("--json") + 1].split(",")
            if "comments" in f: return 1, "GraphQL: This query exceeds the maximum limit of 500,000 nodes"
            return 0, json.dumps([{**{x: [] for x in f}, "number": i, "updatedAt": "T", "headRefOid": f"{i:040x}", "mergeStateStatus": STATE.get(i, "CLEAN")} for i in range(1, n + 1)])
        if a[:2] == ("pr", "view"):
            views.append(int(a[2])); time.sleep(delay)
            return 0, json.dumps({x: [] for x in a[a.index("--json") + 1].split(",")})
        return 1, "?"
    return gh

def reset(): PL._heavy.clear(); PL._small["until"] = 0.0

# 1. reuse: the second read makes no per-PR call; the count does not grow with the PRs; outside reusing every read is live
bad = []
for n in (3, 20):
    reset(); views = []; gh = fake(n, views)
    with PL.reusing(90):
        PL.read(gh, FIELDS); first = len(views); views.clear()
        PL.read(gh, FIELDS); PL.read(gh, "number,updatedAt,headRefOid,comments")
    if first != n or views: bad.append((n, first, len(views)))
    views.clear(); PL.read(gh, FIELDS); PL.read(gh, FIELDS)
    if len(views) != 2 * n: bad.append((n, "outside reusing is live", len(views)))
assert not bad, bad

# 1b. a reader that asks for neither updatedAt nor the head (red_stale, name_redo), or for other heavy fields, reuses too, and gets only what it asked for
reset(); views = []; gh = fake(20, views)
with PL.reusing(90):
    PL.read(gh, "number,updatedAt,headRefOid,comments"); views.clear()
    a = PL.read(gh, "number,labels,commits,comments"); b = PL.read(gh, "number,files,statusCheckRollup")
assert not views, f"{len(views)} per-PR reads by readers that did not ask for updatedAt"
assert set(a[0]) == {"number", "labels", "commits", "comments"} and set(b[0]) == {"number", "files", "statusCheckRollup"}, (a[0], b[0])

# 2. single flight: two readers started together make ONE refill (n views, not 2n)
reset(); views = []; gh = fake(10, views, delay=0.03)
def reader():
    with PL.reusing(90): PL.read(gh, FIELDS)
ts = [threading.Thread(target=reader) for _ in range(3)]
[t.start() for t in ts]; [t.join() for t in ts]
assert len(views) == 10, ("three readers, one refill", len(views))

# 3. the merge state is part of the signature: checks finishing or failing (BLOCKED) or a conflict (DIRTY) reads THAT PR again, the rest stays; the caller never sees the field it did not ask for
reset(); views = []; gh = fake(20, views)
with PL.reusing(300):
    first = PL.read(gh, FIELDS); views.clear()
    STATE[7] = "BLOCKED"
    second = PL.read(gh, FIELDS)
assert views == [7], views
assert all("mergeStateStatus" not in p for p in first + second), "added for the reuse only"
STATE.clear()

# 3b. the wait for the other reader ran out: only the changed PR is read, an old but unchanged entry is used (never a second full refill)
reset(); views = []; gh = fake(20, views); wait0, PL.FLIGHT_WAIT_S = PL.FLIGHT_WAIT_S, 0.05
with PL.reusing(300):
    PL.read(gh, FIELDS); views.clear()
    for k, v in list(PL._heavy.items()): PL._heavy[k] = v._replace(at=v.at - 900)      # read 15 min ago: past the normal reuse
    STATE[7] = "BLOCKED"; PL._flights[""].acquire()
    try: waited = PL.read(gh, FIELDS)
    finally: PL._flights[""].release()
    assert views == [7] and len(waited) == 20, (views, waited and len(waited))
    views.clear(); PL.read(gh, FIELDS); assert len(views) == PL.REFILL_MAX, ("with the lock the 300 s reuse holds again, a part per pass (#5930)", len(views))
PL.FLIGHT_WAIT_S = wait0; STATE.clear()

# 4. a PR that cannot be read still makes the whole read unreadable (None), and the lock is free after it
reset(); bad_gh = lambda *a, **k: (1, "x") if a[:2] == ("pr", "view") else fake(5, [])(*a)
with PL.reusing(90): assert PL.read(bad_gh, FIELDS) is None
assert PL._flights[""].acquire(timeout=1); PL._flights[""].release()

# 5. one lock per repo: a refill of one repo never holds up a reader of the other
reset(); views = []; PL._flights["o/one"].acquire(); t0 = time.time()
with PL.reusing(90): assert len(PL.read(fake(3, views), FIELDS, repo="o/two")) == 3 and time.time() - t0 < 5
PL._flights["o/one"].release()

# 6. GraphQL refused (only it has the merge state): the list is read again without that field, unchanged PRs are still reused, and nothing is unreadable
reset(); views = []; good = fake(4, views)
no_state = lambda *a, **k: (1, "API rate limit exceeded") if a[:2] == ("pr", "list") and "mergeStateStatus" in a[a.index("--json") + 1] else good(*a)
with PL.reusing(300):
    PL.read(good, FIELDS); views.clear()
    got = PL.read(no_state, FIELDS)
assert got and len(got) == 4 and not views, (got and len(got), views)
# 5. an entry in the form of older code (a step that was still running over a reload wrote it) is read again, it never fails the reader
reset(); views = []; gh = fake(3, views)
with PL.reusing(90):
    PL.read(gh, FIELDS); views.clear(); k = next(k for k in PL._heavy if k[1] == 2); PL._heavy[k] = tuple(PL._heavy[k])
    assert len(PL.read(gh, FIELDS)) == 3 and views == [2], views
# 7. #5930: many unchanged stale PRs: one pass (several steps) re-reads only REFILL_MAX of them, the oldest first; the next pass takes the next part; a live read (merge path) reads all
reset(); views = []; gh = fake(30, views)
def age(sec):
    for k, v in list(PL._heavy.items()): PL._heavy[k] = v._replace(at=v.at - sec)
with PL.reusing(300):
    PL.read(gh, FIELDS)
    for k, v in list(PL._heavy.items()): PL._heavy[k] = v._replace(at=v.at - 400 - (31 - k[1]) * 10)      # PR 1 is the oldest
    PL.new_pass(); views.clear()
    a = PL.read(gh, FIELDS); b = PL.read(gh, FIELDS)
    assert len(a) == 30 and len(b) == 30 and sorted(views) == list(range(1, PL.REFILL_MAX + 1)), ("one bounded part per pass, oldest first", sorted(views))
    PL.new_pass(); views.clear(); PL.read(gh, FIELDS)
    assert sorted(views) == list(range(PL.REFILL_MAX + 1, 2 * PL.REFILL_MAX + 1)), ("the next pass takes the next oldest", sorted(views))
    # 8. #5930: no reused field is older than WAITED_REUSE_S: all of those are read again, whatever the part; the merge path still reads live
    age(PL.WAITED_REUSE_S); PL.new_pass(); views.clear(); PL.read(gh, FIELDS)
    assert len(views) == 30, ("past WAITED_REUSE_S every PR is read", len(views))
views.clear(); PL.read(gh, FIELDS, reuse_s=0); assert len(views) == 30, ("the merge path reads live", len(views))
PL._pass["at"] = float("inf")

# 9. #5930: the lock is held the whole time and the step budget is 60 s: the wait ends early enough for the fallback to get the list
import ghcache
reset(); views = []; good = fake(20, views)
with PL.reusing(300): PL.read(good, FIELDS)
STATE[7] = "BLOCKED"; views.clear()
clock = [1000.0]
class Held:
    """a lock that is never free: a timed wait costs its whole timeout on the step's clock"""
    def locked(self): return True
    def acquire(self, blocking=True, timeout=-1): clock[0] += timeout; return False
    def release(self): raise AssertionError("never held")
def budgeted(*a, **k):      # as runner.run: with under 1 s of the step budget left no gh call is made
    if ghcache.quick_left() < 1: return 124, "skipped: no time left for GitHub (quick budget spent)"
    clock[0] += 2; return good(*a)
clock0, ghcache._clock = ghcache._clock, lambda: clock[0]
lock0 = PL._flights[""]; PL._flights[""] = Held()
try:
    with ghcache.quick(60), PL.reusing(300): got = PL.read(budgeted, FIELDS)
finally: ghcache._clock = clock0; PL._flights[""] = lock0; STATE.clear()
assert got and len(got) == 20 and views == [7], ("a list inside the step budget", got and len(got), views)

print("ok #5068 pr_list reuse: shared, single flight, merge state in the signature")

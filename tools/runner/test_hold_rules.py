"""#5280: a task is held for no progress, not only for many runs; an automatic second chance; three steps of escalation; one board line per held task.
Run: python3 tools/runner/test_hold_rules.py"""
import os, sys, json, tempfile, time
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-hold-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_DIAGNOSIS"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import due  # load runner before installing the test hooks below
import starts, run_cap, hold_rules as H
starts.day_limit = lambda: 0

NOW = 1_800_000_000
fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

stops, told, logged = [], [], []
H.STOP = lambda n, why: stops.append((n, why)) or "replanned"
H.TELL = told.append
H.LOG = logged.append
run_cap.HAS_PR = lambda n: False

def stopped(fn):
    try: fn()
    except starts.LimitHit: return True
    return False

# ---------- 1. two worker or fix runs in a row with no new commit stop the task, even below the limits
check(not stopped(lambda: H.ran(1, head="aaa")), "a run with a new commit does not stop")
check(not stopped(lambda: H.ran(1, head="aaa")), "one run with no new commit does not stop")
check(stopped(lambda: H.ran(1, moved=False)), "two runs in a row with no new commit must stop")
check(stops and stops[-1][0] == 1 and "no new commit" in stops[-1][1], f"stop reason: {stops}")
check(not stopped(lambda: H.ran(2, head="")) and stopped(lambda: H.ran(2, head="")), "two worker runs with no branch at all stop")
check(not stopped(lambda: H.ran(3, head=None)) and not stopped(lambda: H.ran(3, head=None)), "an unreadable head is never counted")
H.ran(4, moved=False); H.ran(4, moved=True)
check(not stopped(lambda: H.ran(4, moved=False)), "progress between two empty runs starts the count again")

# ---------- 2. the same review point still open after two runs stops the task
def review(n, *lines):
    H.reviewed(n, "\n".join(lines), "VERDICT: FIX x")
A = "FINDING: 2 @a.py:1 the total is wrong [test: t]"
B = "FINDING: 2 @b.py:2 the name is wrong [test: t]"
H.ran(5, moved=True); review(5, A, B)
H.ran(5, moved=True); review(5, A)
H.ran(5, moved=True)
check(stopped(lambda: review(5, A.replace(":1 ", ":9 "))), "the same point after two more runs must stop")
check("same review point" in stops[-1][1], f"stop reason: {stops[-1]}")
H.ran(6, moved=True); review(6, A); H.ran(6, moved=True); review(6, B); H.ran(6, moved=True)
check(not stopped(lambda: review(6, A)), "a point that was closed in between does not stop")
H.ran(7, moved=True); review(7, A)
check(not stopped(lambda: (review(7, A), review(7, A), review(7, A))), "a review seen again with no work run between is not counted")

# ---------- 3. second chance, once: progress + starts limit = 50% more, one log line
H.ran(10, moved=True)
for _ in range(4): starts.take(10, "worker", runs=RUNS, lim=4)
del logged[:]
check(run_cap.refused(10, [], lim=4) == "", "the dispatcher does not refuse a task that will get its second chance")
for _ in range(2): starts.take(10, "worker", runs=RUNS, lim=4)
check(starts.count(10) == 6 and len(logged) == 1 and "50%" in logged[0], f"6 starts of 4 with one log line: {starts.count(10)} {logged}")
check(stopped(lambda: starts.take(10, "worker", runs=RUNS, lim=4)), "the 7th start of 4 is refused")
starts.take(11, "worker", runs=RUNS, lim=1); H.ran(11, moved=False)
check(stopped(lambda: starts.take(11, "worker", runs=RUNS, lim=1)), "no progress = no second chance")

# ---------- the token ceiling: 50% more; owner-order: warns only up to 2x
def events(n, used):
    rows = [{"event": "merged", "issue": k, "ts": NOW} for k in (901, 902, 903)]
    rows += [{"role": "worker", "issue": k, "ts": NOW, "input": 100, "output": 0} for k in (901, 902, 903)]
    rows.append({"role": "worker", "issue": n, "ts": NOW, "input": used, "output": 0})
    (RUNS / "stats.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    run_cap._cache.clear()
run_cap.NOW = lambda: NOW          # ceiling = 3 x 100 = 300
H.ran(12, moved=True); events(12, 310)
check(run_cap.refused(12, []) == "", "progress: the dispatcher lets the task go over the ceiling once")
starts.take(12, "fix", runs=RUNS)
events(12, 449); starts.take(12, "fix", runs=RUNS)
events(12, 450)
check(stopped(lambda: starts.take(12, "fix", runs=RUNS)), "at 150% of the ceiling it stops")
del logged[:]; events(13, 599)
check(run_cap.refused(13, ["owner-order"]) == "", "owner order: under 2x the ceiling only warns")
starts.take(13, "worker", runs=RUNS); starts.take(13, "worker", runs=RUNS)
check(sum("ceiling" in x for x in logged) == 1, f"one warning line: {logged}")
events(13, 600)
check("token ceiling" in run_cap.refused(13, ["owner-order"]), "owner order: 2x the ceiling holds")
H.ran(13, moved=False)
check(stopped(lambda: H.ran(13, moved=False)), "owner order: the no-progress stop still holds")

# ---------- 4. hit 1 = 50% more, hit 2 = the planner, hit 3 = the orchestrator within 60 minutes
calls = []
ad = dict(set_labels=lambda n, add=(), remove=(): True, file_issue=lambda t, b: 999, start_planner=lambda d, n, p: calls.append(p) or True,
          comment=lambda n, t: None, runs=RUNS)
starts._write(20, {"count": 6, "extended": NOW, "ext_on": True, "np_still": 2, "parked": NOW})
check(run_cap.on_cap(20, "x", now=NOW, **ad) == "replanned" and "split what is left" in calls[-1], "second hit: the planner splits what is left")
run_cap.release(20, now=NOW)
d = starts._read(20)
check(d.get("extended") and not d.get("ext_on") and not d.get("np_still"), f"after the re-spec no second extension and a fresh no-progress count: {d}")
del told[:]
check(run_cap.on_cap(20, "x", now=NOW, **ad) == "parked-final", "third hit: held")
check(len(told) == 1 and "60 minutes" in told[0] and "owner" not in told[0].lower(), f"third hit tells the orchestrator: {told}")
labels = [{"number": 20, "labels": ["blocked", "parked-final"]}]
run_cap.watchdog_tick(labels, NOW + 1800, **ad)
check(len(told) == 1, "nothing more before 60 minutes")
automatic_due = "Due: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(NOW + 24 * 3600))
run_cap.watchdog_tick([dict(labels[0], body=automatic_due + f" ({due.SET_BY})")], NOW + 3700, **ad)
check(len(told) == 2 and "OVERDUE" in told[1], f"after 60 minutes it is asked again: {told}")

# A new, deliberately scheduled Due holds the reminder until that date.
reading_at = NOW + 24 * 3600
dated_hold = dict(labels[0], body=automatic_due)
run_cap.watchdog_tick([dated_hold], NOW + 7400, **ad)
run_cap.watchdog_tick([dated_hold], NOW + 11000, **ad)
check(len(told) == 2, f"a dated hold decision stops repeated overdue lines: {told}")
run_cap.watchdog_tick([dated_hold], reading_at + 1, **ad)
check(len(told) == 3 and "OVERDUE" in told[-1], f"the reminder resumes after the date: {told}")

# ---------- 5. one line per held task: which limit, since when, what happens next
starts._write(30, {"stage": "replanned", "stage_at": NOW, "why": "no progress: two runs"})
starts._write(31, {"stage": "parked-final", "stage_at": NOW, "why": "token ceiling reached", "decide_by": NOW + 3600})
issues = [{"number": k, "labels": [{"name": "blocked"}]} for k in (30, 31, 32)] + [{"number": 33, "labels": []}]
starts._write(33, {"stage": "replanned", "stage_at": NOW, "why": "x"})
lines = H.board_lines(RUNS, issues)
check(len(lines) == 2 and lines[0].startswith("#30") and "אין התקדמות" in lines[0] and "מאז" in lines[0] and "הבא:" in lines[0], f"board: {lines}")
check(len(lines) == 2 and "תקרת טוקנים" in lines[1] and "המתזמר" in lines[1], f"board: {lines}")

# ---------- the worker run: the head of its PR, else of its pushed branch
class R:
    REMOTE, ROOT = "origin", "."
    out = (0, "")
    def find_pr(self, n): return None
    def branch_of(self, n): return f"lane/{n}"
    def run(self, cmd, cwd=None): return self.out
r = R()
H.worker_ran(r, 40)
check(stopped(lambda: H.worker_ran(r, 40)), "two worker runs that pushed nothing stop")
r.out = (1, "")
check(not stopped(lambda: (H.worker_ran(r, 41), H.worker_ran(r, 41))), "a failed git read is not counted")

# ---------- #6430: a normal end without a PR is no run without progress
r.out = (0, "")
def work(n, res, title="Fix the thing"): H.worker_ran(r, n, title, res)
NONE = "RESULT: DONE no change needed: every point is already on main (checked)"
for n, title, res in ((50, "Fix the thing", NONE), (51, "Health regression: F3", "RESULT: DONE the metric is as expected"),
                      (52, "Health: F3", "RESULT: DONE EXPECTED the reading is as designed"), (53, "Find work: groom the backlog", "RESULT: DONE")):
    check(not stopped(lambda: (work(n, res, title), work(n, res, title))), f"two normal ends without a PR do not stop: {title} / {res}")
for n, res in ((54, "RESULT: DONE"), (55, "RESULT: STUCK cannot do it"), (56, "")):
    check(not stopped(lambda: work(n, res)) and stopped(lambda: work(n, res)), f"the stop still holds: {res!r}")
check(not stopped(lambda: work(57, "RESULT: STUCK x")) and not stopped(lambda: work(57, NONE)) and stopped(lambda: work(57, "RESULT: DONE")),
      "a normal end is not counted and does not clear the count")
r.find_pr = lambda n: 7
r.head_oid_live = lambda pr: "abc"
work(58, NONE)
check(not stopped(lambda: work(58, NONE)) and stopped(lambda: work(58, NONE)), "with an open PR it is no end without a PR: counted")

if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok: test_hold_rules")

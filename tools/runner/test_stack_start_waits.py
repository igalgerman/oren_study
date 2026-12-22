"""#3109: start_waits (the start guard) lets through an issue whose open blockers all wait for the owner (stacked, #3047);
select, ready_hold.split and start_waits give the same answer. Run: python3 tools/runner/test_stack_start_waits.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, ready_hold as RH; R.FACTORY_MAX = 100   # #3766

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "body": body, "createdAt": "2026-12-01T00:00:00Z", "title": f"t{n}"}
def hold(n, pr=900):
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "merge_ok_hold").write_text(json.dumps({"pr": pr, "sha": "a" * 40, "issues": [n]}))

logs, labels = [], []
open_issues = {10, 13}
R.blocker_open = lambda m: m in open_issues
R.find_pr = lambda n: None
R.set_labels = lambda n, remove=(), add=(): labels.append((n, tuple(remove)))
R.log_line = lambda t: logs.append(t)

hold(10)
backlog = [iss(10, "in-progress", "no-automerge"), iss(11, body="Blocked by: #10")]
# the three agree: #11 is startable
assert [c["number"] for c in R.select(backlog, 2, open_nums=R.pending_nums(backlog))] == [11]
assert RH.split(backlog, [], 1, runner=R)["startable"] == [11]
assert R.start_waits(backlog[1]) == "", "the guard must let a stacked issue through"
assert not logs and not labels, (logs, labels)
# review fix 1: a start outside the pass (process / run_issue / poller) also writes stacked_on, so the merge guard holds the PR
assert R.stacked_on(11) == {10: {"pr": 900, "sha": "a" * 40}}, R.stacked_on(11)
assert "stacked on #10" in R.stack_refusal([11], state=lambda b: "OPEN", labels=lambda b: [], merged=lambda b, v: False)
R._resume_file(11, "stacked_on").unlink()
R.issue_by_number = lambda n: backlog[1]; R.ensure_labels = lambda: None
R.process = lambda issue, where="local": "DONE"; R.print = lambda *a, **k: None
R.run_issue(11)
assert R.stacked_on(11) == {10: {"pr": 900, "sha": "a" * 40}}, "run_issue must write stacked_on"
R._resume_file(11, "stacked_on").unlink()
# the pass wrote stacked_on, then the guard still lets it through even if the hold file is gone (the stack was decided at the start)
R.note_stack(backlog[1]); R._resume_file(10, "merge_ok_hold").unlink()
assert R.start_waits(backlog[1]) == ""
# a plain open blocker still waits
r = R.start_waits(iss(12, body="Blocked by: #13"))
assert r.startswith("WAITING") and "#13" in r, r
# one covered, one plain open blocker: waits (names only the plain one)
hold(10); r = R.start_waits(iss(14, body="Blocked by: #10, #13"))
assert r.startswith("WAITING") and "#13" in r and "#10" not in r, r
print("ok stack_start_waits")

# Acceptance 3-5: a guard refusal is remembered; the ready count drops that issue for 10 min; repeated refusals raise the SOS
import sos, time, reason
logs.clear(); labels.clear()
R.start_waits(iss(12, body="Blocked by: #13"))
assert R.guard_refused(12) and not R.guard_refused(99)
assert R.stall_refuse(waits=lambda n: False, probe=lambda n: False)(12), "the stall/ready count must drop an issue the guard refused"
assert R.guard_refused(12, now=time.time() + 11 * 60) is False                     # forgotten after 10 min
for _ in range(2): R.start_waits(iss(12, body="Blocked by: #13"))
rows = sos.starts(R.RUNS)[-3:]
assert len(rows) == 3 and all(not r["ok"] for r in rows), rows
b = sos.blocker(1000, {}, 0, 1, rows, None, None)
assert b and "start guard refused" in b, b                                          # SAME_N identical refusals = SOS blocker text
print("ok stack_start_waits (guard memory)")

# SOS idle clock (acceptance 5): 0 lanes + ready work for 30 min = blocker text and idle_since set
st = {}
assert sos.blocker(0, st, 0, 1, [], None, None) is None and st["idle_since"] == 0
assert "no lane has run for 30 min" in sos.blocker(30 * 60, st, 0, 1, [], None, None)
import watchdog as W
assert W.STEP_LIMITS["sos_tick"] > 120
print("ok sos idle clock")

# review fix 2: ready_hold.split (lane count ready, stall notice) leaves a just-refused issue out of startable
sp = RH.split([iss(30), iss(31)], [], 5, runner=R)
assert sp["startable"] == [30, 31], sp
R.note_guard_refusal(30, "waits for #99 (open blocker)")
sp = RH.split([iss(30), iss(31)], [], 5, runner=R)
assert sp["startable"] == [31] and 30 in sp["guard"], sp
print("ok split skips guard-refused")

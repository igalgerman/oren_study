"""#3047: work that waits for the owner is not work and must not stop other work from starting.
Run: python3 tools/runner/test_stack_blocked.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, ready_hold as RH; R.FACTORY_MAX = 100   # #3766
from pathlib import Path

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "body": body, "createdAt": f"2026-12-0{n % 9 + 1}T00:00:00Z", "title": f"t{n}"}
def hold(n, pr=900):
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "merge_ok_hold").write_text(json.dumps({"pr": pr, "sha": "a" * 40, "issues": [n]}))
def unhold(n): R._resume_file(n, "merge_ok_hold").unlink(missing_ok=True)

# Acceptance 5: ALL ready work waits for the owner (#10's PR holds the owner merge-OK) and #11 is blocked only behind it: #11 starts.
hold(10)
backlog = [iss(10, "no-automerge", "in-progress"), iss(11, body="Blocked by: #10"), iss(12, body="Blocked by: #11")]
assert R.owner_waiting() == {10: {"pr": 900, "sha": "a" * 40}}, R.owner_waiting()
picks = R.select(backlog, 2, open_nums=R.pending_nums(backlog))
assert [c["number"] for c in picks] == [11], [c["number"] for c in picks]        # #12 waits behind #11, which has no PR yet: a chain is NOT stacked
assert RH.split(backlog, [], 1, runner=R)["startable"] == [11]                    # the status / alarm counts #11 as startable work

# a blocker that is open and NOT waiting for the owner still blocks
unhold(10)
b2 = [iss(10), iss(11, body="Blocked by: #10")]
assert [c["number"] for c in R.select(b2, 2, open_nums=R.pending_nums(b2))] == [10]

# one waiting blocker and one plain open blocker: still blocked (not safe)
hold(10); b3 = [iss(10, "in-progress"), iss(13), iss(11, body="Blocked by: #10, #13")]
assert [c["number"] for c in R.select(b3, 3, open_nums=R.pending_nums(b3))] == [13]

# the worker is told to stack on the blocker's PR head; the marker is written once
unhold(10); hold(10, pr=2988)
c = iss(11, body="Blocked by: #10")
assert R.note_stack(c) == {10: {"pr": 2988, "sha": "a" * 40}}
t = R.remote_worker_prompt(11, "pack")
assert "pull/2988/head" in t and "#10" in t and "stack" in t.lower(), t[-900:]
assert "pull/" not in R.remote_worker_prompt(77, "pack")                           # an ordinary issue: no stack note
# no waiting blocker -> no marker
assert R.note_stack(iss(14, body="Blocked by: #99")) == {}

# the merge guard: a stacked PR is refused while its blocker is still open, allowed once it is closed
state = {10: "OPEN"}
assert "stacked on #10" in R.stack_refusal([11], state=lambda b: state[b], labels=lambda b: [], merged=lambda b, v: False)
assert R.stack_refusal([11], state=lambda b: "CLOSED", labels=lambda b: [], merged=lambda b, v: False) == ""
assert R.stack_refusal([11], state=lambda b: "OPEN", labels=lambda b: ["later"], merged=lambda b, v: False) == ""    # 'later' counts as done (#465)
assert R.stack_refusal([77], state=lambda b: "OPEN", labels=lambda b: [], merged=lambda b, v: False) == ""           # never stacked: no guard

# Acceptance 4: the status names why: ready issues blocked behind another issue are listed with the waiting blocker
bl = RH.blocked([iss(10, "in-progress"), iss(21, body="Blocked by: #20"), iss(20, "later", body="")], runner=R)
assert bl == {}, bl                                                               # 'later' blocker = done
hold(10); unhold(10)
bl = RH.blocked([iss(20, "in-progress"), iss(21, body="Blocked by: #20")], runner=R)
assert bl == {21: "blocked behind #20 (running)"}, bl
bl = RH.blocked([iss(20), iss(21, body="Blocked by: #20")], runner=R)
assert bl == {21: "blocked behind #20 (not started)"}, bl
# stall_counts lists them as holders, so the held notice (sos.held_tick) names them
import trust
acc = lambda i: {**i, "body": i["body"] + "\n## Acceptance\n1. x", "author": {"login": trust.OWNER}}
sc = R.stall_counts([acc(iss(20, "in-progress")), acc(iss(21, body="Blocked by: #20"))])
assert sc["held"].get(21) == "blocked behind #20 (running)", sc
import sos
msg = sos.held_message({21: "blocked behind #20 (running)"}, 30)
assert "#21: blocked behind #20" in msg
print("ok stack_blocked")

"""Approver lifetime cap through the merge gate, cloud start and merge-gap pass."""
import functools
import json
import os
import subprocess
import time
from pathlib import Path
import sys
import tempfile

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6371-")
os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")

import fakegh
fakegh.install()
import mergegap
import runner as R

TASK, PR, OTHER = 6371, 9001, 9002
HEADS = [str(i) * 40 for i in range(1, 9)]
FILES = [{"path": "tools/runner/merge.py"}]
DATA = {"labels": [], "body": f"Fixes #{TASK}", "files": FILES}
launches = []
comments = []
start_window = ["Created cloud session https://claude.ai/code/session_test"]

def terminal(cmd, env=None):
    if cmd[1] == "run":
        launches.append(cmd)
    return 0, start_window[0] if cmd[1] == "read" else ""

R.remote.start = functools.partial(R.remote.start, run=terminal)
R.remote.gitid.email = lambda: "fixture@example.invalid"
R._pr_comments = lambda *a, **k: comments
R._approver_carried = lambda *a, **k: ""
R._approver_files = lambda *a, **k: (FILES, {})
R.skip_model_run = lambda *a, **k: ""
R.gh = lambda *a, **k: (1, "")  # no issue prefetch in this launch fixture
R._pr_git = lambda *a, **k: lambda *a, **k: (1, "")
R.starts.HEAD_OF = lambda n, what: current_head[0]
current_head = [""]

def ask(pr, head):
    current_head[0] = head
    return R.APPROVER_ASK(pr, head, [TASK], DATA)

sent, attempted, alarms, cards = [], [], [], []
delivery_fails = [True]

def send(*args, **kwargs):
    assert args[:2] == ("send", "inspector"), args
    attempted.append(args[2])
    if delivery_fails[0]:
        return 0, "dropped by the spam gate (#4162): fixture"
    sent.append(args[2])
    return 0, ""

R.hc = send
R.MERGE_OK_POST = lambda *a, **k: cards.append(a)
R._trusted = lambda comment: True
for head in HEADS[:2]:
    assert ask(PR, head), head
R.starts.end_run(TASK)
assert ask(PR, HEADS[2])
last_code = R._approver_code(PR, HEADS[2], [TASK])
comments.append({"body": f"The acceptance check failed.\napprover PR #{PR} head {HEADS[2]} REJECT {last_code}"})
assert not ask(PR, HEADS[3]), "the fourth head must not launch"
assert len(launches) == 3 and len(attempted) == 1 and not sent
assert ask(OTHER, HEADS[4]), "another PR of the task has its own budget"

def gh(*args, **kwargs):
    if args[:2] == ("pr", "view"):
        return 0, json.dumps({**DATA, "headRefOid": current_head[0]})
    if args[:2] == ("issue", "view"):
        return 1, ""
    assert args[:2] == ("issue", "list"), args
    return 0, "[]"

R.gh = gh
R.not_here = lambda: ""
R.ISSUE_LABELS = lambda *a, **k: []
now = time.time()
when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 4 * 3600))

def gap(head, labels):
    row = {
        **DATA, "number": PR, "labels": [{"name": label} for label in labels],
        "headRefName": f"lane/{TASK}", "headRefOid": head, "mergeable": "MERGEABLE",
        "statusCheckRollup": [{"conclusion": "SUCCESS", "status": "COMPLETED"}],
        "commits": [{"committedDate": when}],
        "comments": [{"body": "TEST: T0\nVERDICT: PASS", "createdAt": when,
                      "author": {"login": "igalgerman"}}],
    }
    assert mergegap.stalled([row], now), "fixture must be eligible for the merge-gap pass"
    def must_not_merge(*args):
        raise AssertionError(f"capped PR was sent to merge: {args}")
    mergegap.tick(
        gh, must_not_merge, lambda *a: alarms.append(a), R.RUNS / "test-gap.json",
        now=now, read_prs=lambda: [row], card=lambda *a: cards.append(a),
    )

R.starts.end_run(TASK)
delivery_fails[0] = False
gap(HEADS[3], ["owner-merge"])
assert len(sent) == 1 and len(attempted) == 2, attempted
assert all(piece in sent[0] for piece in (f"PR #{PR}", f"task #{TASK}", "The acceptance check failed"))
current_head[0] = HEADS[3]
assert R.APPROVER_CAP in R.merge_block(PR)
try:
    R._merge_ok_wait(PR, HEADS[3])
except R.MergeOkWaiting as waiting:
    assert R.APPROVER_CAP in str(waiting)
else:
    raise AssertionError("capped PR cleared the merge gate")
for head in HEADS[3:6]:
    assert not ask(PR, head)
    gap(head, [])
assert len(launches) == 4 and len(sent) == 1 and not cards and not alarms
assert not R.starts.hit(TASK)
assert not R._approver_refused(PR, HEADS[3], [TASK]).exists()
assert R._MO.post_refusal(PR, HEADS[3], "VERDICT: PASS", "", None, None, issues=[TASK]) == R.APPROVER_CAP

# The existing CLI resets all budgets. The current head can start on the next pass.
subprocess.run([sys.executable, str(Path(R.starts.__file__)), "reset", str(TASK)], check=True)
current_head[0] = HEADS[5]
R.approver_first_stuck(PR, HEADS[5], [TASK], DATA)
assert len(launches) == 5
start_window[0] = "Error: request timed out"
assert not ask(PR, HEADS[6])
start_window[0] = "Created cloud session https://claude.ai/code/session_test"
assert ask(PR, HEADS[6])
assert R.approver_silent_step(PR, HEADS[6], [TASK], "no answer", DATA) == ""
assert len(launches) == 8, "one failed launch, two regular starts and one silent retry after reset"
assert not ask(PR, HEADS[7])
assert len(launches) == 8 and len(sent) == 2 and "no verdict" in sent[-1], sent
assert not cards and not alarms

# A failure that later answers counts even after its head has moved.
start_window[0] = "Error: request timed out"
other_heads = [c * 40 for c in "abcd"]
assert not ask(OTHER, other_heads[0])
lost = R._approver_lost(OTHER, other_heads[0], [TASK]).read_text()
comments.append({"body": f"The run answered.\napprover PR #{OTHER} head {other_heads[0]} REJECT {lost}"})
start_window[0] = "Created cloud session https://claude.ai/code/session_test"
assert ask(OTHER, other_heads[1])
assert ask(OTHER, other_heads[2])
assert not ask(OTHER, other_heads[3])
assert len(launches) == 11 and len(sent) == 3 and f"PR #{OTHER}" in sent[-1]
print("test_6371_approver_cap: ok")

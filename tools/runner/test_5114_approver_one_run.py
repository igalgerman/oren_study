"""#5114: a started approver run is never reported lost while it is alive: a slow cloud start is one run per head, and a run whose start reported
a failure but that already answered is not started again. Run: python3 tools/runner/test_5114_approver_one_run.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(); os.environ["RUNS_DIR"] = os.environ["RUNNER_RUNS"]
import remote, review_log
import runner as R

# remote.start: the window still shows no session and no error after the wait = still starting (pending), not lost; an error line = a real failure
def fake(window):
    return lambda cmd: (0, window if cmd[1] == "read" else "")
slow = remote.start(5, "t", ".", run=fake(""), name="approver-5", sleep=lambda s: None)
assert not slow["ok"] and slow.get("pending") is True, slow
bad = remote.start(5, "t", ".", run=fake("Error: create failed"), name="approver-5", sleep=lambda s: None)
assert not bad["ok"] and not bad.get("pending"), bad

logs, starts, comments = [], [], []
R.log_to = lambda log, msg: logs.append(msg)
R.skip_model_run = lambda *a, **k: ""
R._approver_files = lambda pr, log=None: ([{"path": "oren2/talents.js", "status": "modified"}], None)
R._approver_carried = R._approver_reject_carried = lambda *a, **k: ""
R._pr_comments = lambda pr, log=None: list(comments)
R._trusted = lambda c: True
R._MO.pr_field = lambda pr, field: {"comments": list(comments)}
D, H = {"labels": []}, "a" * 40
R.head_oid_live = lambda pr: H

def start_with(res):
    def start(n, task, cwd, **kw):
        starts.append(task); return dict(res)
    R.remote.start = start

# same head, slow start, only one approver run
start_with(slow)
assert R._approver_ask(50, H, [5], D) is True
for _ in range(3): R._approver_ask(50, H, [5], D)
assert len(starts) == 1, starts
assert R._approver_code(50, H, [5]) in starts[0]
assert [r for r in review_log.rows(R.RUNS) if r.get("pr") == 50 and r.get("kind") == "approver"], "a pending start counts as started"
assert R._approver_stuck(50, H, [5], now=R._approver_mark(50, H, [5]).stat().st_mtime + R.APPROVER_START_MIN * 60 + 1) == "", "never 'not started' while alive"

# the start reported a failure, yet the run posted its verdict: taken over, no second run
starts.clear(); start_with(bad)
assert R._approver_ask(51, H, [6], D) is False and len(starts) == 1
code = R._approver_lost(51, H, [6]).read_text(encoding="utf-8")
comments[:] = [{"body": f"approver PR #51 head {H} REJECT {code}", "createdAt": "2026-12-21T15:00:00Z"}]
assert R._approver_ask(51, H, [6], D) is False and len(starts) == 1, starts
assert R._approver_code(51, H, [6]) == code and R._approver_stuck(51, H, [6]) == "rejected"

# that verdict cannot be read now: no new run on a guess
starts.clear(); R._approver_mark(51, H, [6]).unlink(); R._pr_comments = lambda pr, log=None: None
assert R._approver_ask(51, H, [6], D) is False and starts == []

# a real failure with no verdict is started again, as before
R._pr_comments = lambda pr, log=None: []
assert R._approver_ask(51, H, [6], D) is False and len(starts) == 1
print("ok #5114 one approver run per head")

# #6547: the head is read fresh before a run starts: moved = no run for the old head, no marker left
starts.clear(); start_with(slow)
R.head_oid_live = lambda pr: "b" * 40
assert R._approver_ask(52, H, [7], D) is False and starts == [] and not R._approver_mark(52, H, [7]).exists(), starts
R.head_oid_live = lambda pr: H          # still the head: it starts
assert R._approver_ask(52, H, [7], D) is True and len(starts) == 1
R.head_oid_live = lambda pr: ""         # unreadable is not 'moved': as before
assert R._approver_ask(53, H, [8], D) is True and len(starts) == 2
print("ok #6547 no approver run for an old head")

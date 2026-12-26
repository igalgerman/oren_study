"""#2051: a run the runner ends before the session's TOKENS comment (the issue closed / PR merged under it, or the quiet-PR rule) still waits
the token grace, so its run line is not stamped with zero tokens (resolve runs of 22 Dec, 16 and 90 s late). Run: python3 tools/runner/test_2051_late_tokens.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-2051c-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import runner as R
R.RUNS = Path(RUNS)
last = lambda: json.loads((Path(RUNS) / "stats.jsonl").read_text().splitlines()[-1])
ok_start = lambda *a: {"ok": True}
clock = [0]
sleep = lambda s: clock.__setitem__(0, clock[0] + s)
LATE = "Resolve worker: nothing to resolve.\nRESULT: DONE https://p\n`TOKENS: input=94 output=17 cache_read=455`"

def session(first):
    """get_status: the first poll is `first`; the session's comment lands only two polls later."""
    polls = [0]
    def get():
        polls[0] += 1
        return dict(first, comments=[LATE] if polls[0] >= 3 else [])
    return get

# 1. a resolve whose issue closed / PR merged under it: still ends as Ended, and its resolve_done line has the late tokens
R.stat(1, "pack", "start")
try: R.remote_task(1, "resolve", ok_start, session({"state": "working", "line": ""}), sleep, lambda: clock[0], ended=lambda: True)
except R.Ended: pass
else: raise AssertionError("an ended resolve must still raise Ended")
R.stat(1, "pack", "resolve_done", where="remote"); assert (last()["input"], last()["cache_read"]) == (94, 455), last()

# 2. a resolve ended by the quiet-PR rule waits too
by_pr = {"state": "done", "line": f"RESULT: DONE https://p ({R.remote.BY_PR})"}
R.stat(2, "pack", "start"); R.remote_task(2, "resolve", ok_start, session(by_pr), sleep, lambda: clock[0])
R.stat(2, "pack", "resolve_done", where="remote"); assert last()["input"] == 94, last()

# 3. a fix round ended by the quiet-PR rule waits too
R.stat(3, "pack", "start"); R.remote_fix(3, "", "1. fix the button", lambda *a: {"ok": False}, ok_start, session(by_pr), sleep, lambda: clock[0])
R.stat(3, "pack", "fix_done", where="remote"); assert last()["input"] == 94, last()
# A completion marker can reach the runner before a token-only follow-up comment.
def delayed_report(line):
    comments = [line]
    def get():
        snapshot = list(comments)
        if len(comments) == 1:
            comments.append("TOKENS: input=94 output=17 cache_read=455")
        return {"state": "done", "line": line, "body": line, "comments": snapshot}
    return get

reports = (
    (4, "worker_done", "RESULT: DONE https://p"),
    (5, "fix_done", "RESULT: DONE https://p"),
    (6, "review_fix", "VERDICT: FIX point"),
    (7, "review_pass", "VERDICT: PASS"),
    (8, "test_pass", "TEST: PASS"),
    (9, "test_fail", "TEST: FAIL repro"),
    (10, "resolve_done", "RESULT: DONE https://p"),
    (12, "worker_done", "RESULT: DONE"),
)
assert {event for _, event, _ in reports} == set(R.usage_monitor.RUN_ROLE), "exercise token collection for every run kind"
for n, event, line in reports:
    R.stat(n, "pack", "start")
    status = delayed_report(line)
    clk = lambda: clock[0]
    if n == 4:
        R.remote_resume(n, "pack", False, "session", "yes", ok_start, ok_start, status, sleep, clk)
    elif n == 5:
        R.remote_fix(n, "", "1. fix the button", ok_start, ok_start, status, sleep, clk)
    elif n in (6, 7):
        sent = []
        R.remote_review(n, n, "", lambda _, prompt, cwd: sent.append(prompt) or ok_start(),
                        status, sleep, clk, task="Read the diff and post the verdict.")
    elif n in (8, 9):
        R.remote_tester(n, n, "T2", lambda *a, **k: ok_start(), status, sleep, clk)
    elif n == 10:
        R.remote_task(n, "resolve", ok_start, status, sleep, clk)
    else:
        from unittest.mock import patch
        with patch.object(R, "gh", return_value=(0, "{}")):
            R.remote_worker(n, "review", False, ok_start, status, sleep, clk, labels=[R.OWNER_ORDER])
    R.stat(n, "pack", event, where="remote")
    assert tuple(last()[key] for key in ("input", "output", "cache_read")) == (94, 17, 455), last()
    if n in (6, 7):
        assert "run_tokens.py" in sent[0], sent

# An interrupted resolver still writes a resolve_done row. Use its last reported
# usage if it already posted a checkpoint, even without a completion marker.
def resolving():
    return {"state": "working", "comments": ["TOKENS: input=94 output=17 cache_read=455"]}

R.remote_task(11, "resolve", ok_start, resolving, sleep, lambda: clock[0], timeout_s=0)
R.stat(11, "pack", "resolve_done", where="remote")
assert last()["input"] == 94, last()

for n, timing, outcome in (
    (13, {"timeout_s": 0}, "wall cap"),
    (14, {"poll_s": 60, "life": lambda: "unchanged", "dead_s": 60}, "stopped"),
):
    result = R.remote_fix(n, "", "1. fix the button", ok_start, ok_start, resolving,
                          sleep, lambda: clock[0], **timing)
    assert result.startswith("RESULT: STUCK") and outcome in result, result
    R.stat(n, "pack", "fix_done", where="remote")
    assert tuple(last()[key] for key in ("input", "output", "cache_read")) == (94, 17, 455), last()
print("ok")

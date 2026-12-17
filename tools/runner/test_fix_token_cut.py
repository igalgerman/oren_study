"""#4355 token cut 3: fewer and shorter fix runs. Each rule with a fake run.
1. a clean merge of main is done by script before the fix model run (no fix round only for it)
2. a fix run has a turn cap + early compaction in its prompt, and a wall cap so a runaway stops
3. a second round within ~5 min resumes the same session (a failed send is retried once) instead of a cold start
Run: python3 tools/runner/test_fix_token_cut.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as R

REVIEW = "VERDICT: FIX narrow the check to words after HANDOFF SAVED"
OK = lambda: {"state": "done", "line": "RESULT: DONE https://p"}

# 1. merge of main by script first
calls = []
def fake_update(pr, br, log=None): calls.append(("update", pr, br)); return 0, "", "abc1234"
assert R.fix_premerge(7, 12, "lane/7", fake_update) == "merged"          # clean merge pushed, no model
assert calls == [("update", 12, "lane/7")]
assert R.fix_premerge(7, 12, "lane/7", lambda *a, **k: (0, "", "")) == "current"          # nothing to merge
assert R.fix_premerge(7, 12, "lane/7", lambda *a, **k: (2, "conflict", "")) == "conflict"  # conflict: the fix run resolves it with its points
def boom(*a, **k): raise RuntimeError("x")
assert R.fix_premerge(7, 12, "lane/7", boom) == "failed"                  # never raises, the fix round goes on

# 2. turn cap + early compaction in the prompt; wall cap for the run
p = R.remote_fix_prompt(7, REVIEW)
assert f"at most {R.FIX_MAX_TURNS} turns" in p and "/compact" in p, p[-600:]
assert R.FIX_MAX_TURNS > 0 and 3600 < R.FIX_WALL_S < 3 * 3600
seen = {}
def waiter(get_status, sleep, clock, timeout_s, *a, **k): seen["t"] = timeout_s; return {"state": "timeout"}
orig = R.wait_remote; R.wait_remote = waiter
try:
    res = R.remote_fix(7, "s", REVIEW, lambda s, t: {"ok": True}, lambda *a, **k: {"ok": True}, OK, lambda s: None, lambda: 0, timeout_s=3 * 3600)
finally: R.wait_remote = orig
assert seen["t"] == R.FIX_WALL_S and res.startswith("RESULT: STUCK"), (seen, res)

# 3. warm resume: same session, one retry of a failed send inside the window
def round_(sends_ok, warm):
    sent, started = [], []
    def send(s, t): sent.append(s); return {"ok": sends_ok.pop(0)}
    start = lambda n, t, cwd, **k: started.append(n) or {"ok": True}
    R.remote_fix(7, "session_A", REVIEW, send, start, OK, lambda s: None, lambda: 0, warm=warm)
    return len(sent), len(started)
assert round_([False, True], True) == (2, 0)      # warm: the failed send is retried once, no cold start
assert round_([False], False) == (1, 1)           # cold (older than the window): old behaviour
assert round_([True], True) == (1, 0)
assert R.fix_warm(1000.0, 1000.0 + 299) and not R.fix_warm(1000.0, 1000.0 + 301) and not R.fix_warm(None, 5.0)
print("test_fix_token_cut: ok")

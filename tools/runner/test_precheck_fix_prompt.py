"""#2771: a pre-check fix round reaches the cloud worker WITH its points (failed check names + reproduce commands), and a round with an
empty list is never started, on the pre-check path too. Run: python3 tools/runner/test_precheck_fix_prompt.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import precheck as P, runner as R, remote

GOOD = {"labels": [], "body": "Fixes #7", "files": [], "statusCheckRollup": []}
def red(name): return {**GOOD, "statusCheckRollup": [{"name": name, "conclusion": "FAILURE"}]}

# 1. every failed check names a reproduce command (also a check with no entry in HINTS)
for name in ("tools", "tests", "check", "kidname", "some-new-check"):
    t = P.run(red(name), 7)
    assert name in t and "reproduce:" in t, (name, t)

# 2. the launched cloud prompt holds the points, also when the line limit is tight (the points come before the long rules)
pc = P.run(red("kidname"), 7)
assert R.has_points(pc)
sent = []
old = remote.MAX_CMD_CHARS
try:
    for lim in (8191, 4000):
        remote.MAX_CMD_CHARS = lim
        sent.clear()
        remote.launch(7, R.remote_fix_prompt(7, pc), ".", run=lambda cmd, **k: sent.append(cmd) or (0, ""))
        argv = [c for c in sent[-1]][-1]
        assert "kidname" in argv and "reproduce:" in argv, (lim, argv[:300])
finally: remote.MAX_CMD_CHARS = old

# 3. a pre-check text with no point is no point list: no fix round is started
empty = "VERDICT: FIX pre-check (no review was started): \nFix these points, leave the build green and push; the review follows when the pre-check passes. The pre-check never approves a PR."
assert not R.has_points(empty)
try: P.verdict_text([]); raise AssertionError("empty pre-check text accepted")
except ValueError: pass
started = []
res = R.remote_fix(7, "s1", empty, lambda s, t: started.append("send") or {"ok": True}, lambda *a, **k: started.append("start") or {"ok": True},
                   lambda: {"state": "done", "line": "x"}, lambda s: None, lambda: 0)
assert res.startswith("RESULT: STUCK") and not started, (res, started)

# 4. the pre-check text is also posted on the PR, so the worker and a resume find the points there
src = open(R.__file__, encoding="utf-8").read()
assert 'gh("pr", "comment", str(pr), "--body", redact(scrub.scrub(text)), log=log)' in src
print("test_precheck_fix_prompt: ok")

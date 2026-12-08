# #2859: every blocked run writes a reason (run log + issue); unknown cause says "unknown" + the last failing command. python3 tools/runner/test_block_reason.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import runner as r

# pure: a known reason is kept
assert r.block_reason("CI red: build", "") == "CI red: build"
# no reason: "unknown" + last failing command from the log tail
t = "$ npm test\nok\n$ git push origin lane/1\nerror: failed to push\n[runner] exit 1"
x = r.block_reason("", t)
assert x.startswith("unknown") and "git push origin lane/1" in x, x
assert r.block_reason("   ", "") .startswith("unknown") and "no command" in r.block_reason(None, ""), "never nothing"

# path: block() writes the reason to the issue comment and the run log (empty reason)
calls = []; r.gh = lambda *a, **k: (calls.append(a), (0, ""))[1]
r.tell_orchestrator = lambda *a, **k: None; r.tell_all = lambda *a, **k: None
log = os.path.join(tempfile.mkdtemp(), "run.log"); open(log, "w").write(t)
r.block(77, "", log)
body = " ".join(str(c) for c in calls if "comment" in c)
assert "unknown" in body and "git push origin lane/1" in body, body
assert "unknown" in open(log).read(), "reason in the run log"

# path: resolve giveup also logs its reason
r.log_giveup(77, log, "merge conflicts", "x"); assert "merge conflicts" in open(log).read()
print("ok")

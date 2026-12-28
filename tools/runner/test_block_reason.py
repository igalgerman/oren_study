# #2859: every blocked run writes a reason (run log + issue); unknown cause says "unknown" + the last failing command. python3 tools/runner/test_block_reason.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import runner as r
r.remote._sleep = lambda s: None   # #5547: no real retry waits in the test (they made the CI job slow)

# pure: a known reason is kept
assert r.block_reason("CI red: build", "") == "CI red: build"
# no reason: "unknown" + last failing command from the log tail
t = "$ npm test\nok\n$ git push origin lane/1\nerror: failed to push\n[runner] exit 1"
x = r.block_reason("", t)
assert x.startswith("unknown") and "git push origin lane/1" in x, x
assert r.block_reason("   ", "") .startswith("unknown") and "no command" in r.block_reason(None, ""), "never nothing"

# path: block() writes the reason to the issue comment and the run log (empty reason)
calls = []; r.gh = lambda *a, **k: (calls.append(a), (0, ""))[1]
r.tell_orchestrator = lambda *a, **k: None
log = os.path.join(tempfile.mkdtemp(), "run.log"); open(log, "w").write(t)
r.block(77, "", log)
body = " ".join(str(c) for c in calls if "comment" in c)
assert "unknown" in body and "git push origin lane/1" in body, body
assert "unknown" in open(log).read(), "reason in the run log"

# path: resolve giveup also logs its reason
r.log_giveup(77, log, "merge conflicts", "x"); assert "merge conflicts" in open(log).read()

# every other blocking path writes its reason to .runs/<n>/run.log (#2859 Acceptance 1)
def rl(n): 
    f = r.RUNS / str(n) / "run.log"; return f.read_text() if f.exists() else ""
r.set_labels = lambda *a, **k: None
r.issue_labels = lambda n: []
r.tell_orchestrator = lambda *a, **k: None
r.park_issue(11, "win", "just a menu", 0); assert "no QUESTION" in rl(11), "park_issue (no question)"
r.pending_question = lambda t: "QUESTION: x"
r.park_issue(12, "win", "QUESTION: x", 0); assert "waits for the owner" in rl(12), "park_issue (question)"
r.park_remote.__globals__["missing_list_question"] = lambda l: True
try: r.park_remote(13, "QUESTION: missing list")
except Exception: pass
assert "missing fix point list" in rl(13), "park_remote missing-list"
r.park_remote.__globals__["missing_list_question"] = lambda l: False
try: r.park_remote(14, "QUESTION: q")
except Exception: pass
assert "parked (cloud)" in rl(14), "park_remote question"
_g = r.gh; r.gh = lambda *a, **k: (0, '{"labels":[],"comments":[],"state":"OPEN"}') if a[:2] == ("issue", "view") else (0, "")
r.finish_issue(15, "done", live=(None, "live check n/a")); assert "live check did not run" in rl(15), "live check not run"; r.gh = _g
r.limit_park(16, 5, "worker"); assert "model starts" in rl(16), "limit_park"
r.block_stuck(17, 6); assert "no runner process" in rl(17), "stuck sweep"
r.ask_owner(18, 1, "q?", "hold"); assert "owner question" in rl(18), "reviewer hold"

# run stats never record an empty reason (run_issue except Blocked path uses block_reason first)
import inspect
src = inspect.getsource(r.process_locked)
assert 'why_ = block_reason(str(e)' in src and 'stat(n, lane, "blocked", why=why_' in src, "stats get the computed reason"
print("ok")

# #5883: neither the run log nor a session screen is copied into the public issue comment
calls.clear(); open(log, "w").write("output-line-zzz\n$ git push origin lane/1\nerror: failed\n")
r.block(78, "CI red: build", log)
body = " ".join(str(c) for c in calls if "comment" in c)
assert "CI red: build" in body and "output-line-zzz" not in body, body
r.issue_labels = lambda n: []; r.set_labels = lambda *a, **k: None
r.pending_question = lambda t: next((l for l in t.splitlines() if l.startswith("QUESTION:")), "")
for screen in ("screen-line-zzz\n", "screen-line-zzz\nQUESTION: which one?\n"):
    calls.clear(); assert r.park_issue(79, "w79", screen, 0)
    body = " ".join(str(c) for c in calls if "comment" in c)
    assert "w79" in body and "screen-line-zzz" not in body, body
    assert ("QUESTION: which one?" in body) == ("QUESTION:" in screen), body      # #264: the question line itself stays: without it the issue reads as 'no question'
print("ok #5883 no output in comments")

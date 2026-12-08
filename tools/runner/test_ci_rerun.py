# Tests for #2939: the one rerun of a failed check really reruns the FAILED run, and a refused rerun does not wait.
# python3 tools/runner/test_ci_rerun.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import fakegh; fakegh.install()
import runner as r

H1, H2 = "a" * 40, "b" * 40
def run_(i, concl, status="completed", sha=H1, attempt=1): return {"databaseId": i, "status": status, "conclusion": concl, "headSha": sha, "attempt": attempt, "workflowName": "w%d" % i}

# --- the run that gets rerun is the one that failed (issue 2856: the newest run was a green `bench`)
runs = [run_(9, "success"), run_(8, "failure"), run_(7, "failure")]
assert r.pick_failed_run(runs, H1)["databaseId"] == 8                      # newest FAILED run, not the newest run
assert r.pick_failed_run([run_(9, "success")], H1) is None                 # nothing failed: nothing to rerun
assert r.pick_failed_run([run_(9, "failure", sha=H2), run_(8, "failure")], H1)["databaseId"] == 8   # only the run of the current head
assert r.pick_failed_run([run_(5, "timed_out")], H1)["databaseId"] == 5
assert r.pick_failed_run([run_(5, "failure", status="in_progress")], H1) is None   # not finished: cannot be rerun
assert r.pick_failed_run(runs, "")["databaseId"] == 8                      # no sha known: newest failed

# --- a refused rerun is logged as refused and reported False
def _mk(list_out, rerun_rc=0, rerun_out=""):
    cmds, say = [], []
    def call(cmd):
        cmds.append(cmd)
        return (rerun_rc, rerun_out) if "rerun" in cmd else (0, list_out)
    stamp, rerun = r.ci_rerunner(call, lambda t: say.append(t), "o/r", "lane/1", lambda: H1)
    return stamp, rerun, cmds, say
import json
L = json.dumps(runs)
stamp, rerun, cmds, say = _mk(L)
assert rerun() is True
assert ["gh", "run", "rerun", "8", "--failed", "--repo", "o/r"] in cmds, cmds
assert any("reran" in s and "run 8" in s for s in say)
stamp, rerun, cmds, say = _mk(L, 1, "run 8 cannot be rerun; Resource not accessible by integration")
assert rerun() is False                                                    # refused: not silently done
assert any("refused" in s.lower() and "Resource not accessible" in s for s in say), say
stamp, rerun, cmds, say = _mk(json.dumps([run_(9, "success")]))
assert rerun() is False and not any("rerun" in c for c in cmds) and any("no failed run" in s for s in say)   # nothing to rerun is not 'done' either
stamp, rerun, cmds, say = _mk("not json")
assert rerun() is False                                                    # an unreadable list is not 'done'

# --- stamp follows the failed run that was picked (a green workflow finishing does not change it)
st = {"runs": json.dumps([run_(9, "success", "in_progress"), run_(8, "failure")])}
stamp = r.ci_rerunner(lambda c: (0, st["runs"]), lambda t: None, "o/r", "lane/1", lambda: H1)[0]
a = stamp(); st["runs"] = json.dumps([run_(9, "success"), run_(8, "failure")]); assert stamp() == a
st["runs"] = json.dumps([run_(9, "success"), run_(8, None, "in_progress", attempt=2)]); assert stamp() != a   # the rerun started

# --- ci_merge: a refused rerun goes on at once (no waiting for a new run), the red goes to the fix round
def _ck(*b): return [{"name": "c%d" % i, "bucket": x} for i, x in enumerate(b)]
def _cm(seq, rerun_result, **kw):
    it, log = iter(seq), []
    def rr(): log.append("rerun"); return rerun_result
    out = r.ci_merge(lambda: next(it), rr, lambda: log.append("merge") or True, lambda s: log.append("sleep"), **kw)
    return out, log
assert _cm([_ck("fail"), _ck("fail")], False) == (("red", ["c0"]), ["rerun"])      # refused: no sleep, red at once
stamps = iter(["a"] * 40)
assert _cm([_ck("fail")] * 40, False, stamp=lambda: next(stamps)) == (("red", ["c0"]), ["rerun"])   # even with a stamp: no stale wait
assert _cm([_ck("fail"), _ck("pending"), _ck("pass")], True)[0] == ("merged",)      # a real rerun: waits as before
assert _cm([_ck("fail"), _ck("pending"), _ck("pass")], None)[0] == ("merged",)      # old callers returning None: as before

# --- the rerun call itself runs as the owner login (the App token is what GitHub refuses); the list stays on the normal call
seen = []
stamp, rerun = r.ci_rerunner(lambda c: (0, L), lambda t: None, "o/r", "lane/1", lambda: H1, call_rerun=lambda c: seen.append(c) or (0, ""))
assert rerun() is True and seen == [["gh", "run", "rerun", "8", "--failed", "--repo", "o/r"]], seen
_orig_run = r.run; _calls = []
r.run = lambda cmd, **kw: _calls.append((cmd, kw)) or (0, "")
try: r.owner_run(["gh", "run", "rerun", "8"], log=None)
finally: r.run = _orig_run
assert _calls and _calls[0][1].get("env") == {r.ghauth.OWNER: "1"}, _calls          # owner marker set
e = {"GH_TOKEN": "app-token", r.ghauth.OWNER: "1"}; c = ["gh", "run", "rerun", "8"]
r.ghauth.apply(c, e, cfg=r.CFG); assert "GH_TOKEN" not in e and r.ghauth.OWNER not in e   # and apply() drops the App token for it
src = open(r.__file__, encoding="utf-8").read()
assert "call_rerun=lambda c: owner_run(c, log=log)" in src                              # _ci_integrate wires it
print("test_ci_rerun: ok")

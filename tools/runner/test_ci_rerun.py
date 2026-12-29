# Tests for #2939: the one rerun of a failed check really reruns the FAILED run, and a refused rerun does not wait.
# python3 tools/runner/test_ci_rerun.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import fakegh; fakegh.install()
import runner as r

H1, H2 = "a" * 40, "b" * 40
def run_(i, concl, status="completed", sha=H1, updated="2026-12-27T00:00:00Z"):
    return {"databaseId": i, "status": status, "conclusion": concl, "headSha": sha, "updatedAt": updated}

# --- the run that gets rerun is the one that failed (issue 2856: the newest run was a green `bench`)
runs = [run_(9, "success"), run_(8, "failure"), run_(7, "failure")]
assert r.pick_failed_run(runs, H1)["databaseId"] == 8                      # newest FAILED run, not the newest run
assert r.pick_failed_run([run_(9, "success")], H1) is None                 # nothing failed: nothing to rerun
assert r.pick_failed_run([run_(9, "failure", sha=H2), run_(8, "failure")], H1)["databaseId"] == 8   # only the run of the current head
assert r.pick_failed_run([run_(5, "timed_out")], H1)["databaseId"] == 5
assert r.pick_failed_run([run_(5, "failure", status="in_progress")], H1) is None   # not finished: cannot be rerun
assert r.pick_failed_run(runs, "")["databaseId"] == 8                      # no sha known: newest failed

# --- a refused rerun is logged as refused and reported False
def _mk(list_out, rerun_rc=0, rerun_out="", list_rc=0):
    reran, say = [], []
    def call(cmd):
        fields = set(cmd[cmd.index("--json") + 1].split(","))
        supported = {"databaseId", "status", "conclusion", "headSha", "updatedAt", "workflowName"}
        if fields - supported:
            return 1, f"Unknown JSON field: {sorted(fields - supported)[0]!r}"
        return list_rc, list_out
    def rerun_call(rid): reran.append(rid); return rerun_rc, rerun_out      # the rerun itself (rerun_failed in the runner)
    stamp, rerun = r.ci_rerunner(call, lambda t: say.append(t), "o/r", "lane/1", lambda: H1, rerun_call)
    return stamp, rerun, reran, say
import json
L = json.dumps([run_(10, "failure", sha=H2), *runs])
stamp, rerun, reran, say = _mk(L)
assert rerun() is True and reran == [8], (reran, say)                             # the FAILED run 8, not the newest run 9
assert any("reran" in s and "run 8" in s for s in say)
stamp, rerun, reran, say = _mk(L, 1, "run 8 cannot be rerun; Resource not accessible by integration")
assert rerun() is False                                                    # refused: not silently done
assert any("refused" in s.lower() and "Resource not accessible" in s for s in say), say
stamp, rerun, reran, say = _mk(json.dumps([run_(9, "success")]))
assert rerun() is False and reran == [] and any("no failed run" in s for s in say)   # nothing to rerun is not 'done' either
for list_rc, list_out in [(1, "HTTP 503"), (0, "not json"), (0, "{}")]:
    stamp, rerun, reran, say = _mk(list_out, list_rc=list_rc)
    assert rerun() is False and reran == []
    assert any("failed to read run list" in s for s in say), say
    assert all("no failed run" not in s for s in say), say

# --- #6547: the PR head moved past the sha this wait is for -> the old commit's run is never run again (None = wait for the new head's checks)
for now_head in (H2, ""):
    reran, say = [], []
    _s, rerun = r.ci_rerunner(lambda c: (0, L), lambda t: say.append(t), "o/r", "lane/1", lambda: H1, lambda rid: reran.append(rid) or (0, ""), live=lambda: now_head)
    assert rerun() is None and reran == [] and any("not run again" in s for s in say), (now_head, reran, say)
reran = []
_s, rerun = r.ci_rerunner(lambda c: (0, L), lambda t: None, "o/r", "lane/1", lambda: H1, lambda rid: reran.append(rid) or (0, ""), live=lambda: H1)
assert rerun() is True and reran == [8]
# the flaky rerun (#3676) reads the head fresh, never the cache; moved or unreadable = no rerun, judged real
saved = (r.ghcache.budget.level, r.head_oid, r.head_oid_live, r.run, r.gh, r.remote.pr_where, r.severity.rerun_probe, r.rerun_failed)
r.ghcache.budget.level = lambda *a, **k: "normal"
r.head_oid, r.head_oid_live = lambda pr: H1, lambda pr: ""
r.run = r.gh = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call without a head"))
assert r.flaky_rerun(1, 77, ["tests"]) == {"flaky": [], "real": ["tests"]}
picked = []
r.head_oid_live = lambda pr: H2
r.remote.pr_where = lambda n, run=None: (77, "lane/1", "o/r")
r.severity.rerun_probe = lambda names, rerun, *a: rerun()
r.run, r.rerun_failed = lambda c, **k: (0, L), lambda rid, *a, **k: picked.append(rid) or (0, "")
r.flaky_rerun(1, 78, ["tests"])
assert picked == [10], picked          # run 10 is the failed run of the live head H2; 8 belongs to the cached one
r.ghcache.budget.level, r.head_oid, r.head_oid_live, r.run, r.gh, r.remote.pr_where, r.severity.rerun_probe, r.rerun_failed = saved

# --- stamp follows the failed run that was picked (a green workflow finishing does not change it)
st = {"runs": json.dumps([run_(9, None, "in_progress"), run_(8, "failure")])}
stamp, rerun = r.ci_rerunner(lambda c: (0, st["runs"]), lambda t: None, "o/r", "lane/1", lambda: H1, lambda rid: (0, ""))
old = stamp()
assert old and rerun() is True
later = "2026-12-27T00:00:30Z"
st["runs"] = json.dumps([run_(9, "success", updated=later), run_(8, "failure")])
assert stamp() == old
st["runs"] = json.dumps([run_(9, "success"), run_(8, None, "in_progress", updated=later)])
assert stamp() != old
# A fast rerun may have failed again by the first poll, with the same status and conclusion.
st["runs"] = json.dumps([run_(9, "success"), run_(8, "failure", updated=later)])
assert stamp() != old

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

# #6056: a missing-check streak starts over after a pending check or a failed read.
assert _cm([[], _ck("pending"), _ck("pending"), [], _ck("pass")], True,
           timeout_s=60, poll_s=30)[0] == ("merged",)
assert _cm([None, None, [], [], []], True, timeout_s=60, poll_s=30) == (
    ("timeout",), ["sleep"] * 4)
assert _cm([None, _ck("fail"), None, None, None], True, timeout_s=60, poll_s=30) == (
    ("timeout",), ["sleep", "rerun", "sleep", "sleep", "sleep"])

# --- the rerun call itself: straight through the scrubbing run(), as the owner login (the App token is what GitHub refuses)
_orig_run = r.run; _calls = []
r.run = lambda cmd, **kw: _calls.append((cmd, kw)) or (1, "refused")
try: out = r.rerun_failed(8, "o/r", log="L")
finally: r.run = _orig_run
assert out == (1, "refused"), out                                                    # run()'s answer is passed back as it is
assert _calls == [(["gh", "run", "rerun", "8", "--failed", "--repo", "o/r"], {"log": "L", "env": {r.ghauth.OWNER: "1"}})], _calls
e = {"GH_TOKEN": "app-token", r.ghauth.OWNER: "1"}; c = ["gh", "run", "rerun", "8"]
r.ghauth.apply(c, e, cfg=r.CFG); assert "GH_TOKEN" not in e and r.ghauth.OWNER not in e   # and apply() drops the App token for it
# _ci_integrate wires rerun_failed as the rerun call (the list stays on the normal call)
import inspect
src = inspect.getsource(r._ci_integrate)
assert "ci_rerunner(" in src and "rerun_failed(rid, _R().cur_repo(), log=log)" in src, "_ci_integrate must rerun through rerun_failed"
# the rerun command is a literal argument of run() itself: test_no_gh_bypass passes in substance, not by a variable's name
sys.path.insert(0, str(r.ROOT / "tools")); import test_no_gh_bypass as B
assert B.scan("runner.py", inspect.getsource(r.ci_rerunner)) == [] and "\"gh\", \"run\", \"rerun\"" not in inspect.getsource(r.ci_rerunner)
assert B.scan("runner.py", inspect.getsource(r.rerun_failed)) == []
print("test_ci_rerun: ok")

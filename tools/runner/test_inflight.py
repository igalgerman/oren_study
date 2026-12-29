"""#364: a run in flight picks up merged fixes (fresh import of the status helpers when the file changed on disk), and a
watchdog safety net resumes a quiet PR (20+ min, no new commit, no VERDICT, no review running) at review.
Run: python3 tools/runner/test_inflight.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import json, sys, time, types
from pathlib import Path
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as r
import watchdog as W

d = Path(tempfile.mkdtemp(prefix="mods-test-")); sys.path.insert(0, str(d))
def write(name, src, bump=0):
    p = d / f"{name}.py"; p.write_text(src, encoding="utf-8")
    t = time.time() + bump; os.utime(p, (t, t)); return p

# ---- fresh(): unchanged file -> same module; changed -> reloaded; half-written -> old code kept, retried next poll ----
write("zz_status", "def status():\n    return {'state': 'working'}\n")
import zz_status
logs = []
assert r.fresh(zz_status, logs.append) is zz_status and r.fresh(zz_status).status() == {"state": "working"}
write("zz_status", "def status(:\n", 5)
assert r.fresh(zz_status, logs.append).status() == {"state": "working"}          # broken file: keep the old helper, no crash
write("zz_status", "def status():\n    return {'state': 'done', 'line': 'RESULT: DONE (new helper)'}\n", 10)
assert r.fresh(zz_status, logs.append).status()["state"] == "done"               # fixed file: the next poll loads it
assert any("zz_status" in m for m in logs), logs
print("ok fresh reload")

# ---- the wait loop: a fix merged mid-wait -> the very next poll uses the new helper ----
write("zz_wait", "def status():\n    return {'state': 'working'}\n")
import zz_wait
polls = [0]
def sleep(_):
    polls[0] += 1
    if polls[0] == 2: write("zz_wait", "def status():\n    return {'state': 'done', 'line': 'RESULT: DONE by new code'}\n", 20)
    if polls[0] > 5: raise AssertionError("never picked up the new helper")
st = r.wait_remote(lambda: r.fresh(zz_wait).status(), sleep, time.time, 3600, 1)
assert st["line"] == "RESULT: DONE by new code" and polls[0] == 2, (st, polls)
print("ok code change mid-wait -> new helper used")

# ---- __main__ (runner.py started as a script) is loaded as a fresh copy, never re-executed as __main__ ----
p = write("zz_script", "X = 1\nif __name__ == '__main__': raise SystemExit('ran main')\n")
fake_main = types.ModuleType("__main__"); fake_main.__file__ = str(p); fake_main.X = 1
assert r.fresh(fake_main) is fake_main                                              # first look: stamped
write("zz_script", "X = 2\nif __name__ == '__main__': raise SystemExit('ran main')\n", 30)
assert r.fresh(fake_main).X == 2 and r.fresh(fake_main).X == 2                     # the copy is kept for the next polls
print("ok fresh copy of a script")

# ---- #378: runner.py itself running as __main__ ('runner' not in sys.modules): fresh copy loads, no KeyError('runner') ----
import shutil
rd = Path(tempfile.mkdtemp(prefix="selfcopy-test-")); rp = rd / "runner.py"; shutil.copy(r.__file__, rp); shutil.copy(r.HERE / "config.toml", rd / "config.toml")
me = types.ModuleType("__main__"); me.__file__ = str(rp)
logs = []
assert r.fresh(me, logs.append) is me                                               # first look: stamped
t = time.time() + 40; os.utime(rp, (t, t))
saved = sys.modules.pop("runner")                                                   # as in a live run: runner is __main__ only
try:
    new = r.fresh(me, logs.append)
finally:
    sys.modules["runner"] = saved
assert new is not me and hasattr(new, "fresh_self") and hasattr(new, "issue_over"), logs
assert not any("not reloaded" in m for m in logs) and sum("reloaded runner.py" in m for m in logs) == 1, logs
print("ok runner.py as __main__ reloads (#378)")

# ---- #6469: a reload mid-run must not give the run's exceptions new classes: the old `except Ended` still catches what the fresh copy raises ----
for name in ("Ended", "EndedMerged", "Blocked", "MainRedWaiting", "TestsPending", "Parked", "Refused", "Dead"):
    assert getattr(new, name) is getattr(r, name), f"#6469: {name} of the reloaded runner is another class"
try: raise new.Ended("CI wait")            # raised through _R(): the reloaded runner
except r.Ended: pass                       # process_locked of the run started before the reload
import importlib, run_exc
importlib.reload(run_exc)               # the watchdog's reload_all reloads every module, this one too
assert run_exc.Ended is r.Ended and run_exc.TestsPending is r.TestsPending, "#6469: a reload of the classes' own module must keep them"
print("ok #6469 exception classes survive a reload")

# ---- #378: a file that stays broken logs once per change on disk, never once per poll ----
write("zz_broken", "X = 1\n")
import zz_broken
r.fresh(zz_broken); write("zz_broken", "X = (\n", 50); logs = []
for _ in range(5): assert r.fresh(zz_broken, logs.append).X == 1
assert len(logs) == 1 and "not reloaded" in logs[0], logs
write("zz_broken", "X = 3\n", 60)
assert r.fresh(zz_broken, logs.append).X == 3 and r.fresh(zz_broken, logs.append).X == 3 and len(logs) == 2, logs
print("ok one log line per change, not per poll (#378)")

# ---- the runner's own wait loops go through fresh() (status, review status, issue_over) ----
src = (Path(r.__file__)).read_text(encoding="utf-8")
body = src[src.index("def process_locked"):src.index("def close_windows")]
assert "lambda: remote.status(" not in body and "lambda: remote.review_status(" not in body, "status helpers must be called through fresh()"
assert "fresh_remote().status(" in body and "fresh_remote().review_status(" in body and ".issue_over(n, started)" in body
print("ok wait loops use fresh helpers")

# ---- pure: phase of a run from the stats events ----
E = lambda n, ev, ts: {"issue": n, "event": ev, "ts": ts}
ev = [E(7, "start", 1), E(7, "worker_done", 2), E(8, "start", 3), E(7, "review_fix", 4), E(9, "start", 1), E(9, "worker_done", 5)]
assert r.run_phase(ev, 7) == "review_fix" and r.run_phase(ev, 8) == "start" and r.run_phase(ev, 9) == "worker_done" and r.run_phase(ev, 1) == ""
print("ok run_phase")

# ---- pure: is a quiet PR due for the safety net? ----
NOW = 1_800_000_000
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def PJ(created_min=30, commit_min=25, comments=(), state="OPEN", mergeable="MERGEABLE", draft=False):
    return {"number": 354, "state": state, "isDraft": draft, "mergeable": mergeable, "headRefOid": "abc", "createdAt": iso(NOW - created_min * 60),
            "commits": [{"committedDate": iso(NOW - commit_min * 60)}], "comments": list(comments)}
assert r.net_due(PJ(), "start", NOW)                                                # the 7 stuck PRs: quiet, no VERDICT, worker phase
assert not r.net_due(PJ(), "review_fix", NOW)                                       # #1259: a fix that pushed may still be working: its own wait ends it
assert not r.net_due(PJ(created_min=15), "start", NOW)                              # PR younger than 20 min
assert not r.net_due(PJ(commit_min=5), "start", NOW)                                # a new commit: still working
assert not r.net_due(PJ(), "worker_done", NOW) and not r.net_due(PJ(), "fix_done", NOW)   # a review is running
assert not r.net_due(PJ(comments=[{"body": "VERDICT: FIX x", "createdAt": iso(NOW - 60)}]), "start", NOW)   # the head has a VERDICT
assert not r.net_due(PJ(state="MERGED"), "start", NOW) and not r.net_due(PJ(draft=True), "start", NOW)
assert not r.net_due(PJ(mergeable="CONFLICTING"), "start", NOW)                     # conflicts: #262 resolves those
print("ok net_due")

# ---- watchdog net_tick with fakes: PR quiet 20 min -> the run is ended and the issue resumes at review ----
ts = [{"name": "run-354", "state": "live", "address": "w:1"}, {"name": "run-355", "state": "live", "address": "w:2"},
      {"name": "issue-354", "state": "live", "address": "w:3"}]
events = [E(354, "start", 1), E(355, "start", 1), E(355, "worker_done", 2)]
calls = {"kill": [], "gh": [], "said": []}
def gh(*a, **kw):
    calls["gh"].append(a)
    if a[:2] == ("pr", "view"): return 0, json.dumps(PJ())
    return 0, ""
def hc(*a, **kw): calls["kill"].append(a); return 0, ""
done = W.net_tick(ts, now=NOW, gh=gh, hc=hc, say=calls["said"].append, events=events, find_pr=lambda n: 354 if n == 354 else 400)
assert done == [354], done                                                          # 355 is in review: left alone
assert calls["kill"] == [("kill", "w:1")], calls["kill"]
assert (r.RUNS / "354" / "resume").read_text() == "review"
assert any(a[:3] == ("issue", "edit", "354") and "in-progress" in a and "ready-for-agent" in a for a in calls["gh"]), calls["gh"]
assert any(a[:3] == ("issue", "comment", "354") for a in calls["gh"]) and calls["said"]
calls["kill"].clear()
assert W.net_tick(ts, now=NOW + 60, gh=gh, hc=hc, say=calls["said"].append, events=events, find_pr=lambda n: 354) == []
assert calls["kill"] == []                                                          # same head: never twice
print("ok net_tick: quiet PR -> review starts")

# #2244: a net_tick in the review_fix phase never ends a run (a fix that pushed may still be working: #1259)
calls = {"kill": [], "gh": [], "said": []}
ev_fix = [E(356, "start", 1), E(356, "worker_done", 2), E(356, "review_fix", 3)]
ts_fix = [{"name": "run-356", "state": "live", "address": "w:9"}]
assert W.net_tick(ts_fix, now=NOW, gh=gh, hc=hc, say=calls["said"].append, events=ev_fix, find_pr=lambda n: 354) == []
assert calls["kill"] == [] and not any(a_[:2] == ("issue", "edit") for a_ in calls["gh"]), calls
print("ok net_tick: review_fix phase left alone")

# #2244: every herdr end state counts as finished; the ci_merge state() closure reads pr_state from the fresh runner
import recover as _rc
for st_ in ("finished", "exited", "dead", "failed"):
    assert _rc.finished([{"state": st_, "address": "a"}]) == ["a"], st_
assert _rc.finished([{"state": "live", "address": "a"}, {"state": "done", "address": "b"}]) == []
_src = Path(r.__file__).with_name("merge.py").read_text(encoding="utf-8")      # #5713
assert "return _R().fresh_self().pr_state(" in _src, "#2244: ci_merge state() must use fresh_self().pr_state"
print("ok finished + fresh pr_state")

# #289: a virtual run-<n> (a lane of the ONE poller, no address) is not killed: the poller is asked to stop that lane
import lanes as _L
calls = {"kill": [], "gh": [], "said": []}
(r.RUNS / "356").mkdir(parents=True, exist_ok=True)
events356 = [E(356, "start", 1)]
done = W.net_tick([{"name": "run-356", "state": "live", "status": "working", "virtual": True}], now=NOW, gh=gh, hc=hc,
                  say=calls["said"].append, events=events356, find_pr=lambda n: 356)
assert done == [356] and calls["kill"] == [] and _L.stopped(r.RUNS, 356), (done, calls["kill"])
assert (r.RUNS / "356" / "resume").read_text() == "review"
# the watchdog's checks see the poller's lanes as live run-<n> rows
_L.write_state(r.RUNS, os.getpid(), {357})
assert "run-357" in [t["name"] for t in W.run_rows([{"name": "orchestrator", "state": "live"}])]
(r.RUNS / "lanes.json").unlink()
print("ok #289 net_tick stops a poller lane")

# ---- #1195: two modules that change at once reload TOGETHER (new ghcache never meets an old budget) ----
write("zz_g_low", "def log_line(calls): return 'old'\n")
write("zz_g_top", "import zz_g_low\ndef run(): return zz_g_low.log_line(1)\n")
import zz_g_low, zz_g_top
G = [zz_g_low, zz_g_top]
r.fresh_group(G)                                                   # first look: stamps
write("zz_g_low", "def log_line(calls, saved=None): return 'new'\n", 5)
write("zz_g_top", "import zz_g_low\ndef run(): return zz_g_low.log_line(1, saved=2)\n", 5)
logs = []
g = r.fresh_group(G, logs.append)
assert g[1].run() == "new" and len(logs) == 1 and "zz_g_low.py, zz_g_top.py together" in logs[0], logs
assert r.fresh_group(G, logs.append)[1].run() == "new" and len(logs) == 1   # unchanged: no reload
# one of two broken -> neither is half-loaded: both keep the old code
write("zz_g_low", "def log_line(calls, saved=None): return 'newer'\n", 9)
write("zz_g_top", "def run(:\n", 9)
g = r.fresh_group(G, logs.append)
assert g[0].log_line(1) == "new" and "not reloaded yet" in logs[-1], logs
print("ok #1195 group reload")

# ---- #2591: a module the reloaded one imports (ghauth with remote) reloads in the same pull ----
write("zz_h_auth", "def apply(cmd): return 'old'\n")
write("zz_h_remote", "import zz_h_auth\ndef sh(): return zz_h_auth.apply('x')\n")
import zz_h_auth, zz_h_remote
for _m in (zz_h_auth, zz_h_remote): _m._loaded_mtime = r._file_mtime(_m)
assert r.reload_closure([zz_h_remote]) == [zz_h_remote]            # nothing changed: just the root
write("zz_h_auth", "def apply(cmd, cfg=None): return 'new'\n", 5)  # the pull changes the signature ...
write("zz_h_remote", "import zz_h_auth\ndef sh(): return zz_h_auth.apply('x', cfg=1)\n", 5)   # ... and its caller
cl = r.reload_closure([zz_h_remote])
assert [m.__name__ for m in cl] == ["zz_h_auth", "zz_h_remote"], cl   # dependency first, both
g = r.fresh_group(cl, logs.append)
assert g[-1].sh() == "new", "remote and ghauth reload together"
# only the dependency changed: it still comes along with the root
write("zz_h_auth", "def apply(cmd, cfg=None): return 'newer'\n", 9)
assert [m.__name__ for m in r.reload_closure([zz_h_remote])] == ["zz_h_auth", "zz_h_remote"]
# a forced reload reloads even when nothing changed
r.fresh_group(r.reload_closure([zz_h_remote]), logs.append)
n0 = len(logs); r.fresh_group([zz_h_auth, zz_h_remote], logs.append, force=True)
assert len(logs) == n0 + 1, logs
# the crash handler: one retry after a full reload, then blocked
_src = Path(r.__file__).read_text(encoding="utf-8")
assert "n not in _MISMATCH_RETRIED" in _src and "fresh_remote(force=True)" in _src
print("ok #2591 closure reload + one retry")

# ---- #2591 review: stamp gap + forced full reload ----
write("zz_i_auth", "def apply(cmd): return 'old'\n")
write("zz_i_remote", "import zz_i_auth\ndef sh(): return zz_i_auth.apply('x')\n")
import zz_i_auth, zz_i_remote
for _m in (zz_i_auth, zz_i_remote): _m._loaded_mtime = r._file_mtime(_m)   # both stamped when the runner imports them
write("zz_i_auth", "def apply(cmd, cfg=None): return 'new'\n", 5)            # a pull changes both before any fresh_remote() call
write("zz_i_remote", "import zz_i_auth\ndef sh(): return zz_i_auth.apply('x', cfg=1)\n", 5)
assert r.fresh_group(r.reload_closure([zz_i_remote]), logs.append)[-1].sh() == "new"
# nothing changed: force still brings every local import
assert [m.__name__ for m in r.reload_closure([zz_i_remote], force=True)] == ["zz_i_auth", "zz_i_remote"]
assert [m.__name__ for m in r.reload_closure([zz_i_remote])] == ["zz_i_remote"]
assert "stamp_closure([_budget, ghcache, remote])" in Path(r.__file__).read_text(encoding="utf-8")   # stamped at import
assert "reload_closure([budget, ghcache, remote], force=force)" in Path(r.__file__).read_text(encoding="utf-8")
print("ok #2591 stamp gap + forced closure")

# ---- #2591 re-review: every closure module is stamped at import, not a hand-kept list ----
import issue_rest, pr_read, doublework, scrub
for _m in (issue_rest, pr_read, doublework, scrub, r.ghauth, r.remote):     # the real runner import stamped them all
    assert getattr(r._FRESH.get(_m.__file__, _m), "_loaded_mtime", None) is not None, _m.__name__
# a dependency no list names (like issue_rest) changes together with remote: both reload
write("zz_j_issue", "def read(): return 'old'\n")
write("zz_j_remote", "import zz_j_issue\ndef rest(): return zz_j_issue.read()\n")
import zz_j_issue, zz_j_remote
zz_j_remote._loaded_mtime = r._file_mtime(zz_j_remote)                       # only the root stamped by hand ...
r.stamp_closure([zz_j_remote])                                               # ... the closure stamp reaches the dependency
assert zz_j_issue._loaded_mtime == r._file_mtime(zz_j_issue)
write("zz_j_issue", "def read(cfg=None): return 'new'\n", 5)
write("zz_j_remote", "import zz_j_issue\ndef rest(): return zz_j_issue.read(cfg=1)\n", 5)
cl = r.reload_closure([zz_j_remote])
assert [m.__name__ for m in cl] == ["zz_j_issue", "zz_j_remote"], cl
assert r.fresh_group(cl, logs.append)[-1].rest() == "new"
# the live case of the review: issue_rest and remote both newer -> both in the reload
_ir = r._FRESH.get(issue_rest.__file__, issue_rest); _rm = r._FRESH.get(r.remote.__file__, r.remote)
_old = (_ir._loaded_mtime, _rm._loaded_mtime)
try:
    _ir._loaded_mtime -= 10; _rm._loaded_mtime -= 10
    import budget
    names = [m.__name__ for m in r.reload_closure([budget, r.ghcache, r.remote])]
    assert "issue_rest" in names and names.index("issue_rest") < names.index("remote"), names
finally: _ir._loaded_mtime, _rm._loaded_mtime = _old
print("ok #2591 closure stamped at import (issue_rest with remote)")

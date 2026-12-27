"""#2878: a restart request on the cloud lanes poller never holds new cloud picks longer than a few minutes; a queued pick is waiting, not working;
the drain holder is named in ONE alarm (SOS); no issue is ever run by two pollers. Run: python3 tools/runner/test_lanes_drain.py"""
import json, os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import lanes as L
import sos as S

T0 = 1_800_000_000
OLD, NEW = 77, 88
alive = lambda p: p in (OLD, NEW)

# ---- 1. the drain is bounded: a long lane keeps the old poller up, the queued pick still starts (on a new poller) within DRAIN_MAX_S ----
runs = Path(tempfile.mkdtemp(prefix="lanes-drain-"))
clock, pending, retired_calls, done_old = [T0], [], [], []
L.queue(runs, {"number": 11})
def nap_old(s):
    clock[0] += s
    if clock[0] == T0 + 10:                                   # the lane #11 runs; the watchdog asks the poller to restart, and #13 arrives
        L.request_restart(runs, OLD, now=clock[0]); L.queue(runs, {"number": 13})
    if clock[0] > T0 + 3600: raise SystemExit("old poller never exited")
    if retired_calls and pending: pending.pop(0)()            # the long lane ends only after the poller retired
asked_at = {}
def on_retire():
    retired_calls.append(clock[0])
    # at this moment: the old poller no longer owns lanes.json, its running lane is still held, the pick is still queued
    assert not (runs / "lanes.json").exists() and (runs / f"lanes.{OLD}.json").exists()
    assert L.held(runs, alive) == {11, 13}, L.held(runs, alive)
    # the new poller (a second process) starts on the new code and takes the queued pick while #11 still runs
    seen = []
    L.serve(runs, lambda i: seen.append(i["number"]) or "RESULT: DONE", lambda n, r: done_old.append(("new", n)), pid=NEW, alive=alive,
            clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s), idle_s=20, start=lambda fn: fn())
    assert seen == [13], seen                                   # #11 is not run a second time by the new poller
served = L.serve(runs, lambda i: "RESULT: DONE", lambda n, r: done_old.append(("old", n)), pid=OLD, alive=alive, clock=lambda: clock[0], sleep=nap_old,
                 start=lambda fn: pending.append(fn), on_retire=on_retire)
assert len(retired_calls) == 1, retired_calls
assert 10 + L.DRAIN_MAX_S <= retired_calls[0] - T0 <= 10 + L.DRAIN_MAX_S + L.STEP_S, retired_calls[0] - T0   # a few minutes, not the longest lane
assert L.DRAIN_MAX_S <= 300
assert ("new", 13) in done_old and ("old", 11) in done_old and served == 1, (done_old, served)
assert L.queued(runs) == [] and not list(runs.glob("lanes*.json")) and not (runs / "lanes_restart").exists(), list(runs.iterdir())
print("ok #2878 bounded drain")

# ---- 2. no drain bound before the limit: the picks wait, nothing retires early ----
r2 = Path(tempfile.mkdtemp()); c2, p2, calls2 = [T0], [], []
L.queue(r2, {"number": 1})
def nap2(s):
    c2[0] += s
    if c2[0] == T0 + 10: L.request_restart(r2, OLD, now=c2[0]); L.queue(r2, {"number": 2})
    if c2[0] >= T0 + 10 + L.DRAIN_MAX_S - L.STEP_S and p2: p2.pop(0)()      # the lane ends just before the limit
    if c2[0] > T0 + 3600: raise SystemExit("never exited")
L.serve(r2, lambda i: "RESULT: DONE", lambda n, r: None, pid=OLD, alive=alive, clock=lambda: c2[0], sleep=nap2, start=lambda fn: p2.append(fn), on_retire=lambda: calls2.append(1))
assert calls2 == [] and [i["number"] for i in L.queued(r2)] == [2]           # ended by itself: the pick waits for the next poller as before
print("ok #2878 no early retire")

# ---- 3. a request for a dead poller is dropped; for a live other poller it is kept (the retired poller keeps draining) ----
r3 = Path(tempfile.mkdtemp())
L.request_restart(r3, OLD, now=T0)
assert L.restart_asked(r3, NEW, alive) is False and (r3 / "lanes_restart").exists()      # OLD is alive: NEW must not erase its request
assert L.restart_asked(r3, OLD, alive) is True
assert L.restart_asked(r3, NEW, lambda p: False) is False and not (r3 / "lanes_restart").exists()   # OLD is dead: dropped
(r3 / "lanes_restart").write_text("77", encoding="utf-8")                                  # the old file format (a bare pid) still works
assert L.restart_asked(r3, OLD, alive) is True
print("ok #2878 restart request")

# ---- 4. no issue is ever run by two pollers ----
r4 = Path(tempfile.mkdtemp())
L.write_state(r4, OLD, {5}, T0, T0, retired=True)                                         # OLD (retired) still runs #5
L.queue(r4, {"number": 5})                                                                # a second hand-over of the same issue
ran, c4, steps = [], [T0], []
def nap4(sec):
    c4[0] += sec; steps.append(list(ran))
    if len(steps) == 5: L.clear_state(r4, OLD)                                           # OLD's #5 ends only now
    if len(steps) > 200: raise SystemExit("never exited")
L.serve(r4, lambda i: ran.append(i["number"]) or "x", lambda n, r: None, pid=NEW, alive=lambda p: p == NEW or (p == OLD and len(steps) < 5), clock=lambda: c4[0], sleep=nap4, idle_s=30, start=lambda fn: fn())
assert all(x == [] for x in steps[:5]) and ran == [5], (steps[:6], ran)                  # NEW starts #5 only after OLD ended it, never while OLD runs it
assert L.queued(r4) == []
print("ok #2878 never two pollers")

# ---- 5. a queued pick is waiting, not working ----
r5 = Path(tempfile.mkdtemp())
L.write_state(r5, NEW, {3}, T0, T0); L.queue(r5, {"number": 4})
rows = {r["name"]: r for r in L.virtual(r5, alive)}
assert rows["run-3"]["status"] == "working" and rows["run-4"]["status"] == "waiting", rows
assert L.is_queued(r5, 4) and not L.is_queued(r5, 3)
import runner as R; R.FACTORY_MAX = 100   # #3766
L.queue(R.RUNS, {"number": 90001})
assert R.off_lane(90001) is False                                 # #2878 review: a queued pick STILL holds a lane for the lane and core limits (lanes.serve has no cap)
L.take(R.RUNS, 90001)
print("ok #2878 waiting not working")

# ---- 6. one alarm names the poller drain as the holder ----
r6 = Path(tempfile.mkdtemp())
L.write_state(r6, OLD, {11, 12}, T0, T0 - 7200); L.request_restart(r6, OLD, now=T0 - 1800)
L.queue(r6, {"number": 20}); os.utime(r6 / "lanes" / "20.json", (T0 - 1500, T0 - 1500))
txt = S.drain_holder(r6, alive, T0)
assert txt and "drain" in txt and "#20" in txt and str(OLD) in txt and "2 lane" in txt, txt
assert S.drain_holder(r6, alive, T0 - 1450) is None                                         # a pick that waited a few seconds is no alarm
assert S.drain_holder(r6, lambda p: False, T0) is None                                      # the poller is gone: no holder
r7 = Path(tempfile.mkdtemp()); L.write_state(r7, OLD, {1}, T0, T0 - 100); L.queue(r7, {"number": 20}); os.utime(r7 / "lanes" / "20.json", (T0 - 1500, T0 - 1500))
assert S.drain_holder(r7, alive, T0) is None                                                # no restart asked: not a drain
class IO:
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.sent, self.logs, self.drain = 2, 1, [], None, 0, [], [], txt
    def send(self, t): self.sent.append(t); return 0
    def log(self, t): self.logs.append(t)
    def kill(self, p): pass
    def restart(self, p): pass
io = IO(); st = Path(tempfile.mkdtemp()) / "sos.json"
assert S.tick(T0, io, st) == "raised" and len(io.sent) == 1 and "drain" in io.sent[0] and "#20" in io.sent[0], io.sent
assert S.tick(T0 + 60, io, st) == "held" and len(io.sent) == 1                              # ONE alarm, not one per tick
io.drain = None
print("ok #2878 drain alarm")

# ---- 7. review: a queued remote pick still counts as busy and toward the core limit; spawn_lanes never starts a third poller ----
def _iss(n, lab, ip=False): return {"number": n, "labels": lab + (["in-progress"] if ip else []), "createdAt": "2026-12-01T00:00:00Z", "body": "x", "title": "t"}
L.queue(R.RUNS, {"number": 90010})
off = {n for n in (90010,) if R.off_lane(n)}
assert off == set(), off                                                                    # the `off` set of select() / core_limit_pass / the watchdog lane check holds no queued pick
q = [_iss(90010, ["core", "ready-for-agent"], ip=True), _iss(90011, ["core", "ready-for-agent"]), _iss(90012, ["pack", "ready-for-agent"])]
assert R.select(q, 1, 1, off=off) == [], "one lane, held by the queued pick: nothing else starts"
assert [i["number"] for i in R.select(q, 2, 1, off=off)] == [90012], "max_core 1 held by the queued core pick: only the pack issue starts"
L.take(R.RUNS, 90010)
calls = []
def _fake_run(cmd, **k):
    if "get" in cmd: return 0, "{}"
    calls.append(cmd[cmd.index("--name") + 1]); return (1, "name_taken")
_saved = (R.USE_HERDR, R.TERM, R.run, R.CFG.get("parent"))
R.USE_HERDR, R.TERM, R.run, R.CFG["parent"] = True, "x", _fake_run, "p"
L.write_state(R.RUNS, os.getpid(), {7}, T0, T0, retired=True)                               # one retired poller alive
rc, out = R.spawn_lanes()
assert calls == ["lanes", "lanes-b"] and "name_taken" in out, (calls, out)                  # lanes-b taken (a poller still starting): stop there, no `lanes-c`
R.USE_HERDR, R.TERM, R.run, R.CFG["parent"] = _saved
L.clear_state(R.RUNS, os.getpid())
print("ok #2878 review fixes")

# ---- 2982. on Windows the liveness check never calls os.kill(pid, 0) (it would terminate the process); it asks tasklist ----
import subprocess
class _R:
    def __init__(s, out): s.stdout = out
_saved_w = (os.name, os.kill, subprocess.run)
def _no_kill(*a): raise AssertionError("os.kill must not be used on Windows (#2982)")
try:
    os.name, os.kill = "nt", _no_kill
    subprocess.run = lambda cmd, **kw: _R("python.exe   4242 Console   1   10 K\n" if "4242" in " ".join(cmd) else "INFO: No tasks are running\n")
    assert L._alive(4242) is True and L._alive(999) is False and L._alive("x") is False
finally:
    os.name, os.kill, subprocess.run = _saved_w
print("ok #2982 windows alive check")

# ---- #3000. a failed replacement start is logged once with the reason, and tried again by itself while a pick waits and no primary poller is live ----
r8 = Path(tempfile.mkdtemp()); c8, p8, lg8, tries = [T0], [], [], []
L.queue(r8, {"number": 30})
def nap8(s):
    c8[0] += s
    if c8[0] == T0 + 10: L.request_restart(r8, OLD, now=c8[0]); L.queue(r8, {"number": 31})
    if c8[0] > T0 + 3600: raise SystemExit("never exited")
    if len(tries) >= 3 and p8: p8.pop(0)()
def on_retire8():
    tries.append(c8[0])
    if len(tries) == 1: raise OSError("hc missing")                      # the first start fails with an exception
    if len(tries) == 2: return (1, "boom")                               # the second one with a bad answer
    L.serve(r8, lambda i: "RESULT: DONE", lambda n, r: None, pid=NEW, alive=alive, clock=lambda: c8[0], sleep=lambda s: c8.__setitem__(0, c8[0] + s), idle_s=20, start=lambda fn: fn())
    return (0, "")
L.serve(r8, lambda i: "RESULT: DONE", lambda n, r: None, pid=OLD, alive=alive, clock=lambda: c8[0], sleep=nap8, start=lambda fn: p8.append(fn), on_retire=on_retire8, log=lg8.append)
assert len(tries) == 3 and tries[1] - tries[0] >= L.RETIRE_RETRY_S, tries      # retried by itself until the replacement took the queue
assert len(lg8) == 2 and "hc missing" in lg8[0] and "boom" in lg8[1], lg8     # one line per failed start, with the reason
assert L.queued(r8) == [], L.queued(r8)

# a start that answers (0, "") but leaves no poller: the retry says so, once per retry
r9 = Path(tempfile.mkdtemp()); c9, p9, lg9, t9 = [T0], [], [], []
L.queue(r9, {"number": 50})
def nap9(s):
    c9[0] += s
    if c9[0] == T0 + 10: L.request_restart(r9, OLD, now=c9[0]); L.queue(r9, {"number": 51})
    if c9[0] > T0 + 3600: raise SystemExit("never exited")
    if len(t9) >= 2 and p9: p9.pop(0)()
def on_retire9():
    t9.append(c9[0])
    if len(t9) >= 2: L.serve(r9, lambda i: "RESULT: DONE", lambda n, r: None, pid=NEW, alive=alive, clock=lambda: c9[0], sleep=lambda s: c9.__setitem__(0, c9[0] + s), idle_s=20, start=lambda fn: fn())
    return (0, "")
L.serve(r9, lambda i: "RESULT: DONE", lambda n, r: None, pid=OLD, alive=alive, clock=lambda: c9[0], sleep=nap9, start=lambda fn: p9.append(fn), on_retire=on_retire9, log=lg9.append)
assert len(t9) == 2 and len(lg9) == 1 and "rc 0" in lg9[0] and "no primary poller is live" in lg9[0], (t9, lg9)
print("ok #3000 retire retry + log")

# ---- #3000. spawn from a retired poller opens lanes-b when `lanes` is taken: the real hc answers (rc 1, text with name_taken in any shape) ----
for ans in ("name_taken", 'error: name_taken lanes', '{"ok": false, "error": "name_taken"}', "Error: Name Taken"):
    calls = []
    def _fr(cmd, _ans=ans, **k):
        if "get" in cmd: return 0, "{}"
        nm = cmd[cmd.index("--name") + 1]; calls.append(nm); return (1, _ans) if nm == "lanes" else (0, "started")
    R.USE_HERDR, R.TERM, R.run, R.CFG["parent"] = True, "x", _fr, "p"
    L.write_state(R.RUNS, os.getpid(), {7}, T0, T0, retired=True)
    rc, out = R.spawn_lanes()
    assert calls == ["lanes", "lanes-b"] and rc == 0, (ans, calls, rc)
    L.clear_state(R.RUNS, os.getpid())
R.USE_HERDR, R.TERM, R.run, R.CFG["parent"] = _saved
# the retire hook hands back spawn_lanes' answer (lanes.serve logs the failure, tested above)
_sl = R.spawn_lanes; R.spawn_lanes = lambda: (1, "no window")
assert R.retire_start() == (1, "no window"); R.spawn_lanes = _sl
print("ok #3000 lanes-b spawn")

# ---- #3144. three retired pollers hold lanes, lanes-b, lanes-c: the replacement starts under the next free name; all names taken = a failed start naming the cause ----
import shutil
def _held(taken):
    calls = []
    def _f(cmd, **k):
        if "get" in cmd: return 0, "{}"
        nm = cmd[cmd.index("--name") + 1]; calls.append(nm); return (1, "name_taken") if nm in taken else (0, "started")
    return calls, _f
R.USE_HERDR, R.TERM, R.CFG["parent"] = True, "x", "p"
_pids = [91001, 91002, 91003]                                   # fake pids (CI's parent pid can be 1 or equal: not three distinct live ones)
for k, pid in enumerate(_pids): L.write_state(R.RUNS, pid, {7 + k}, T0, T0, retired=True)
calls, R.run = _held({"lanes", "lanes-b", "lanes-c"})
_al = R.pid_alive; R.pid_alive = lambda p: True
rc, out = R.spawn_lanes(); R.pid_alive = _al
assert rc == 0 and calls == ["lanes", "lanes-b", "lanes-c", "lanes-d"], (rc, calls)
calls, R.run = _held(set(R.POLLER_NAMES))                       # every allowed name held: a failure (not name_taken) that names the cause
for pid in (2, 3, 4):
    L.write_state(R.RUNS, pid, {50 + pid}, T0, T0, retired=True)
import alerts as _A, alarm_names as _AN
_al, _ra, _raised = R.pid_alive, _A.raise_alarm, []; R.pid_alive = lambda p: True
_ap = Path(tempfile.mkdtemp()) / "alerts.json"; _told = []
_A.raise_alarm = lambda rule, subject, text, **k: _raised.append((rule, _ra(rule, subject, text, path=_ap, orch_state="live", health={}, tell=lambda t: _told.append(t) or 0)))
R.spawn_lanes(); calls.clear()                                  # #5692: running out of names is ONE alarm, sent at once, however often the pass tries again
rc, out = R.spawn_lanes(); R.pid_alive, _A.raise_alarm = _al, _ra
assert _raised == [("POLLER-NAMES", "told"), ("POLLER-NAMES", "suppressed")] and len(_told) == 1 and "lanes-e" in _told[0], (_raised, _told)
assert "POLLER-NAMES" in _AN.RULE_HE
assert rc == 1 and "name_taken" not in out and "all lanes poller names taken" in out, (rc, out)
for pid in _pids + [2, 3, 4]: (R.RUNS / f"lanes.{pid}.json").unlink(missing_ok=True)
R.run = _saved[2]; R.USE_HERDR, R.TERM, R.CFG["parent"] = _saved[0], _saved[1], _saved[3]
import sos as _S
_rs = Path(tempfile.mkdtemp())                                   # the failed start reaches the SOS with its cause (start_chosen path and retire path)
for _ in range(3): _S.note_start(_rs, False, "not started (hc run failed): " + out)
_b = _S.blocker(T0, {}, 0, 0, _S.starts(_rs), None, 0)
assert _b and "all lanes poller names taken" in _b, _b
_sv = {k: getattr(R, k) for k in ("set_labels", "set_where", "RUNS")}
R.set_labels = lambda *a, **k: None; R.set_where = lambda *a: None; R.RUNS = Path(tempfile.mkdtemp())
for _n in (1, 2, 3): R.start_chosen([{"number": _n}], {_n: "remote"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (rc, out))
_b = _S.blocker(T0, {}, 0, 0, _S.starts(R.RUNS), None, 0)
assert _b and "all lanes poller names taken" in _b, _b            # start_chosen keeps the hc answer for the SOS
for k, v in _sv.items(): setattr(R, k, v)
print("ok #3144 next free name")

# ---- #3144. a retired poller that only runs post-PASS runs (no lane held) ends, so it frees its window name ----
runs3 = Path(tempfile.mkdtemp(prefix="lanes-pass-")); c3, log3 = [T0], []
L.queue(runs3, {"number": 21})
def nap3(s):
    c3[0] += s
    if c3[0] == T0 + 10: L.request_restart(runs3, OLD, now=c3[0]); L.queue(runs3, {"number": 22})
    if c3[0] > T0 + 3600: raise SystemExit("retired poller never ended")
pend3, handed = [], []
L.serve(runs3, lambda i: "RESULT: DONE", lambda n, r: None, pid=OLD, alive=alive, clock=lambda: c3[0], sleep=nap3, start=lambda fn: pend3.append(fn),
        on_retire=lambda: (0, "started"), log=log3.append, post_pass=lambda n: True,
        hand_over=lambda iss: handed.extend(i["number"] for i in iss) or True)
assert c3[0] - T0 <= 10 + L.DRAIN_MAX_S + L.PASS_END_S + 2 * L.STEP_S, c3[0] - T0     # not 30 min
assert not list(runs3.glob("lanes*.json")) and any("handed over" in t for t in log3), (list(runs3.iterdir()), log3)
assert handed == [21] and [i["number"] for i in L.queued(runs3)] == [21, 22], (handed, L.queued(runs3))     # the post-PASS run is re-queued (resume step stored first), no thread just dies
# a run that cannot be resumed (hand_over False) keeps the poller up
runs4 = Path(tempfile.mkdtemp(prefix="lanes-pass2-")); c4 = [T0]; L.queue(runs4, {"number": 31})
def nap4(s):
    c4[0] += s
    if c4[0] == T0 + 10: L.request_restart(runs4, OLD, now=c4[0]); L.queue(runs4, {"number": 32})
    if c4[0] > T0 + 600: raise SystemExit("stop")
try:
    L.serve(runs4, lambda i: "RESULT: DONE", lambda n, r: None, pid=OLD, alive=alive, clock=lambda: c4[0], sleep=nap4, start=lambda fn: None,
            on_retire=lambda: (0, "started"), post_pass=lambda n: True, hand_over=lambda iss: False)
    assert False, "must not end"
except SystemExit as e: assert str(e) == "stop"
print("ok #3144 retired post-PASS ends")

# ---- #3144 A2. hand_over_run hands over only runs whose head has PASS and TEST: PASS (step merge); a review or tester still running keeps the run; all checked before any resume file ----
import trust as _T
_sv = {k: getattr(R, k) for k in ("find_pr", "gh", "RUNS")}; _tl = _T.login
_T.login = lambda c: "igalgerman" if isinstance(c, dict) else ""
R.RUNS = Path(tempfile.mkdtemp(prefix="handover-"))
_HEAD = "2026-12-09T10:00:00Z"
def _pj(*bodies):
    return json.dumps({"number": 900, "mergeable": "MERGEABLE", "headRefOid": "a" * 40, "commits": [{"committedDate": _HEAD}],
                       "comments": [{"body": b, "createdAt": f"2026-12-09T10:0{k + 1}:00Z"} for k, b in enumerate(bodies)]})
_prs = {}
R.find_pr = lambda n: 900 + n; R.gh = lambda *a, **k: (0, _prs[int(a[2]) - 900])
_prs[61] = _pj()                                                   # review still running: no VERDICT yet
assert R.hand_over_run([{"number": 61}]) is False and not (R.RUNS / "61" / "resume").exists()
_prs[62] = _pj("TEST: T1\nVERDICT: PASS")                         # PASS, tester still running: kept
assert R.hand_over_run([{"number": 62}]) is False and not (R.RUNS / "62" / "resume").exists()
_prs[63] = _pj("TEST: T1\nVERDICT: PASS", "TEST: PASS all good")  # PASS + TEST: PASS: only the merge wait left
assert R.hand_over_run([{"number": 63}, {"number": 61}]) is False and not (R.RUNS / "63" / "resume").exists()   # one not ready: nothing written
assert R.hand_over_run([{"number": 63}]) is True and (R.RUNS / "63" / "resume").read_text() == "merge"
_prs[64] = _pj("VERDICT: FIX A1: do x")                            # a fix round is a worker stage: kept
assert R.hand_over_run([{"number": 64}]) is False
for k, v in _sv.items(): setattr(R, k, v)
_T.login = _tl
print("ok #3144 hand_over_run only PASS + TEST: PASS")

# ---- #3007. the parent window is gone (hc get -> not_found): the poller starts without --parent; a live parent is still passed ----
_NF = "{'error':{'hint':'see `hc ls --all`','kind':'not_found','message':'no terminal \\'%s\\''}}"   # real hc answer (exit 3), checked on the herdr PC (#3007)
def _mk(live, run_fail_with_parent=False):
    calls = []
    def _r(cmd, **k):
        calls.append(cmd)
        if "get" in cmd: return (0, '{"name": "p"}') if live else (3, _NF % "no-such-window")
        if "run" in cmd and run_fail_with_parent and "--parent" in cmd: return (3, _NF % "t10mb")
        return (0, "started")
    return calls, _r
for live in (True, False):
    calls, _r = _mk(live)
    R.USE_HERDR, R.TERM, R.run, R.CFG["parent"] = True, "x", _r, "gone-or-live"
    rc, out = R.spawn_lanes()
    runs_ = [c for c in calls if "run" in c]
    assert rc == 0 and len(runs_) == 1 and ("--parent" in runs_[0]) == live, (live, calls)
calls, _r = _mk(True, run_fail_with_parent=True)       # an unknown refusal with a parent: retried once without it
R.run = _r; rc, out = R.spawn_lanes()
assert rc == 0 and "--parent" not in [c for c in calls if "run" in c][-1], calls
R.USE_HERDR, R.TERM, R.run, R.CFG["parent"] = _saved
print("ok #3007 gone parent")

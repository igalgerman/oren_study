"""#2595: a stalled factory is an SOS: detected deterministically, handed to the orchestrator as ONE standing task re-sent every 10 min,
cleared when a lane runs; a stale poller is restarted by the watchdog by itself. Run: python3 tools/runner/test_sos.py"""
import os, tempfile, time; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import sos as S

MIN = 60
T0 = 1_800_000_000
sf = lambda: Path(tempfile.mkdtemp()) / "sos.json"

class IO:
    """The world the tick reads; every call is recorded."""
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.sent, self.killed, self.restarted, self.logs, self.rc = 0, 3, [], None, 0, [], [], [], [], 0
    def send(self, t): self.sent.append(t); return self.rc
    def kill(self, pid): self.killed.append(pid)
    def restart(self, pid): self.restarted.append(pid)
    def log(self, t): self.logs.append(t)
def tick(io, now, f): return S.tick(now, io, f)

# --- 0. the governor stop (#6897)
assert S.weekly_stop_hold({"stop": True, "at": T0}, T0 + MIN)
assert not S.weekly_stop_hold({"stop": True, "at": T0}, T0 + 61 * MIN)
assert not S.weekly_stop_hold({"stop": False, "at": T0}, T0)
assert not S.weekly_stop_hold({"stop": True}, T0) and not S.weekly_stop_hold(None, T0)

# --- 1. blockers (pure)
st = {}
assert S.blocker(T0, st, 0, 3, [], None, 0) is None                       # first sight: the 30 min clock only starts now
assert S.blocker(T0 + 29 * MIN, st, 0, 3, [], None, 0) is None
b = S.blocker(T0 + 30 * MIN, st, 0, 3, [], None, 0)
assert b and "30" in b and "ready" in b                                   # no lane for 30 min while ready work exists
st = {}; S.blocker(T0, st, 0, 3, [], None, 0)
assert S.blocker(T0 + 40 * MIN, st, 1, 3, [], None, 0) is None and st["idle_since"] is None   # a lane runs: the clock resets
st = {}; S.blocker(T0, st, 0, 0, [], None, 0)
assert S.blocker(T0 + 90 * MIN, st, 0, 0, [], None, 0) is None            # no ready work: idle is fine
errs = [{"at": T0 + i, "ok": False, "err": f"hc run failed rc 1 (window {i})"} for i in range(3)]
b = S.blocker(T0, {}, 1, 3, errs, None, 0)
assert b and "same error" in b and "hc run failed" in b                    # every start failing with the same error (numbers do not matter)
assert S.blocker(T0, {}, 1, 3, errs[:2], None, 0) is None                  # two are not enough
assert S.blocker(T0, {}, 1, 3, errs + [{"at": T0 + 9, "ok": True, "err": ""}], None, 0) is None   # a later success breaks the streak
assert S.blocker(T0, {}, 1, 3, errs[:2] + [{"at": 5, "ok": False, "err": "other"}], None, 0) is None
assert S.blocker(T0, {}, 1, 3, [], (4242, T0 - 100, 0), T0 + 5) is None    # a stale poller the watchdog has not tried to restart yet: it fixes it itself, no SOS
kst = {"killed_pid": 4242, "killed_at": T0 - 6 * MIN, "killed_started": T0 - 100}   # #4667: same pid AND same start time
b = S.blocker(T0, kst, 1, 3, [], (4242, T0 - 100, 0), T0 + 5)
assert b and "4242" in b and "older than the code" in b and "still up" in b   # the kill did not take: SOS
assert S.blocker(T0, {"killed_pid": 4242, "killed_at": T0 - 2 * MIN, "killed_started": T0 - 100}, 1, 3, [], (4242, T0 - 100, 0), T0 + 5) is None   # within the grace
assert S.blocker(T0, kst, 1, 3, [], (4242, T0 + 10, 0), T0 + 5) is None
# the FIRST blocker is named first (stale poller before the others)
b = S.blocker(T0, dict(kst), 0, 3, errs, (4242, T0 - 100, 0), T0 + 5)
assert "4242" in b and "same error" not in b

# --- 2/5. a stalled factory: raised, repeated every 10 min (not closed by a receipt), cleared when a lane starts
f, io = sf(), IO()
assert tick(io, T0, f) == "ok" and not io.sent
assert tick(io, T0 + 29 * MIN, f) == "ok" and not io.sent
assert tick(io, T0 + 30 * MIN, f) == "raised" and len(io.sent) == 1
assert "SOS" in io.sent[0] and "standing" in io.sent[0] and "ready" in io.sent[0] and "hard-stop" in io.sent[0]
assert tick(io, T0 + 35 * MIN, f) == "held" and len(io.sent) == 1          # not before 10 min
assert tick(io, T0 + 40 * MIN, f) == "repeated" and len(io.sent) == 2
assert tick(io, T0 + 50 * MIN, f) == "repeated" and len(io.sent) == 3      # again, with nobody receipting
assert "SOS #1 " in io.sent[2]                                              # a small counter, not an epoch
io.lanes = 1                                                                # a lane runs, but no issue started since the SOS opened
io.starts = [{"at": T0 + 5 * MIN, "ok": True, "err": ""}]                   # (an old start, before the SOS) does not count
assert tick(io, T0 + 52 * MIN, f) == "held" and len(io.sent) == 3
assert tick(io, T0 + 60 * MIN, f) == "repeated" and len(io.sent) == 4 and "no lane has run" in io.sent[-1]   # still open: re-sent with the last blocker
io.starts.append({"at": T0 + 61 * MIN, "ok": True, "err": ""})              # an issue really started
assert tick(io, T0 + 62 * MIN, f) == "cleared" and "cleared" in io.sent[-1].lower() and len(io.sent) == 5
assert tick(io, T0 + 72 * MIN, f) == "ok" and len(io.sent) == 5            # silent after it clears
io.lanes = 0
assert tick(io, T0 + 73 * MIN, f) == "ok"                                  # a NEW stall needs its own 30 minutes
assert tick(io, T0 + 103 * MIN, f) == "raised" and len(io.sent) == 6 and "SOS #2 " in io.sent[-1]

# a failed send is retried next tick, never counted as sent; a reload keeps the state (file)
f2, io2 = sf(), IO(); io2.rc = 1
tick(io2, T0, f2); assert tick(io2, T0 + 30 * MIN, f2) == "raised" and len(io2.sent) == 1
io2.rc = 0; assert tick(io2, T0 + 31 * MIN, f2) == "raised" and len(io2.sent) == 2
assert tick(io2, T0 + 32 * MIN, f2) == "held"

# no ready work and no blocker: an open SOS clears too
f3, io3 = sf(), IO(); tick(io3, T0, f3); tick(io3, T0 + 31 * MIN, f3); io3.ready = 0
assert tick(io3, T0 + 32 * MIN, f3) == "cleared"

# --- 4. a stale poller is restarted by the watchdog by itself, with a log line, no owner, never cutting a live lane
f4, io4 = sf(), IO(); io4.lanes = 1; io4.poller = (4242, T0 - 100, 0); io4.code = T0 + 5   # idle poller (no running lane)
assert tick(io4, T0, f4) == "ok" and io4.killed == [4242] and not io4.sent  # killed at once; a restart that works needs no SOS
assert any("4242" in l and "restart" in l for l in io4.logs)
io4.poller = (5000, T0 + 60, 0)                                             # the new poller is younger than the code
assert tick(io4, T0 + 120, f4) == "ok" and io4.killed == [4242] and not io4.sent
io5 = IO(); io5.lanes = 1; io5.poller = (4242, T0 - 100, 0); io5.code = T0 + 5; f5 = sf()
tick(io5, T0, f5); tick(io5, T0 + 60, f5); assert io5.killed == [4242]     # a poller that is still up after the kill: no kill loop within 30 min
assert tick(io5, T0 + 6 * MIN, f5) == "raised" and "still up" in io5.sent[-1]   # the kill did not take: SOS to the orchestrator
tick(io5, T0 + 31 * MIN, f5); assert io5.killed == [4242, 4242]
# a BUSY stale poller (live lane threads) is never killed: it is asked to exit once its lanes finish
f6, io6 = sf(), IO(); io6.lanes = 2; io6.poller = (4242, T0 - 100, 2); io6.code = T0 + 5
assert tick(io6, T0, f6) == "ok" and io6.killed == [] and io6.restarted == [4242] and not io6.sent
assert any("4242" in l and "finish" in l for l in io6.logs)
tick(io6, T0 + 2 * MIN, f6); tick(io6, T0 + 40 * MIN, f6); assert io6.killed == [] and io6.restarted == [4242]   # asked once, never killed
# #5692: at most one request an hour, whoever is asked: a second poller, and the same one with the same start error twice; both are asked on a later check
f6b, io6b = sf(), IO(); io6b.lanes = 2; io6b.poller = (51, T0 - 100, 2); io6b.code = T0 + 5
tick(io6b, T0, f6b); io6b.poller = (52, T0 + 1, 2)
for k in range(1, 30): tick(io6b, T0 + k * 2 * MIN, f6b)
assert io6b.restarted == [51], io6b.restarted
assert sum("(pid 52)" in l for l in io6b.logs) == 1, io6b.logs                 # the wait is one log line, not one per check
tick(io6b, T0 + 60 * MIN, f6b); assert io6b.restarted == [51, 52]
twice = lambda t: [{"at": t - 60, "ok": False, "err": "old code"}, {"at": t - 30, "ok": False, "err": "old code"}]
io6b.starts = twice(T0 + 70 * MIN); tick(io6b, T0 + 70 * MIN, f6b); assert io6b.restarted == [51, 52], "the repeated-start-error path waits for the hour too"
io6b.starts = twice(T0 + 120 * MIN); tick(io6b, T0 + 120 * MIN, f6b); assert io6b.restarted == [51, 52, 52]
f6c, io6c = sf(), IO(); io6c.lanes = 2; io6c.poller = (61, T0 - 100, 2); io6c.code = T0 + 5; io6c.retired = 3
io6c.starts = twice(T0); tick(io6c, T0, f6c); assert io6c.restarted == [], "never while 3 retired pollers are alive, also not after start errors"
io6c.retired = 1; tick(io6c, T0 + 2 * MIN, f6c); assert io6c.restarted == [61], "the skipped request is made on a later check"
io6.poller = (4242, T0 - 100, 0); tick(io6, T0 + 42 * MIN, f6); assert io6.killed == [4242]   # its lanes finished but it is still up: now an idle kill

# --- 3. an open SOS never goes silent: the stale poller's kill took (no blocker), 0 lanes, ready work, stall clock < 30 min -> re-sent with the last blocker
f7, io7 = sf(), IO(); io7.poller = (4242, T0 - 100, 0); io7.code = T0 + 5
tick(io7, T0, f7); assert io7.killed == [4242]
assert tick(io7, T0 + 6 * MIN, f7) == "raised"                             # still up after the kill
io7.poller = None                                                           # now dead; nothing runs yet
assert tick(io7, T0 + 8 * MIN, f7) == "held"
assert tick(io7, T0 + 16 * MIN, f7) == "repeated" and "4242" in io7.sent[-1]   # kept blocker text, every 10 min
assert tick(io7, T0 + 26 * MIN, f7) == "repeated" and len(io7.sent) == 3

# --- 1. the real failing start path: refused cloud starts (the lanes `done` texts) raise the SOS; it clears only after a real start
assert S.start_failed("WAITING: cloud start refused (rate limited 429), no local lane free")
assert S.start_failed("BLOCKED: lanes error TypeError('x')") and S.start_failed("BLOCKED: runner error KeyError('y')")
assert S.start_failed("RESULT: STUCK cloud start failed: boom") and not S.start_failed("RESULT: DONE https://x/pull/1")
assert not S.start_failed("WAITING: cloud session silent 30 min, back in the queue (auto-resume 1/2)")
r8 = Path(tempfile.mkdtemp()); f8, io8 = sf(), IO(); io8.lanes = 1          # a lane window is live the whole time
for i, res in enumerate([f"WAITING: cloud start refused (session limit {i}), no local lane free" for i in range(3)]):
    if S.start_failed(res): S.note_start(r8, False, res, now=T0 + i * MIN)
io8.starts = S.starts(r8)
assert tick(io8, T0 + 3 * MIN, f8) == "raised" and "same error" in io8.sent[-1] and "cloud start refused" in io8.sent[-1]
S.note_start(r8, True, now=T0 + 5 * MIN); io8.starts = S.starts(r8)        # a worker session really started (runner save_session)
assert tick(io8, T0 + 6 * MIN, f8) == "cleared"

# runner.py records starts where they really happen: failures in the lanes `done`, ok when the cloud session starts, never a queued cloud pick
import runner as R, inspect
assert "sos.start_failed(res)" in inspect.getsource(R.main)
src_r = (Path(__file__).parent / "runner.py").read_text(encoding="utf-8")
assert "def save_session(s):" in src_r and "sos.note_start(RUNS, True)" in src_r.split("def save_session(s):", 1)[1].split("def utc", 1)[0]
_sv = {k: getattr(R, k) for k in ("set_labels", "set_where", "RUNS")}
r9 = Path(tempfile.mkdtemp()); R.set_labels = lambda *a, **k: None; R.set_where = lambda *a: None; R.RUNS = r9
try:
    res9 = R.start_chosen([{"number": 901}, {"number": 902}], {901: "remote", 902: "local"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (1, "name_taken"))
    assert res9 == [(901, "started"), (902, "started")], res9
    assert len(S.starts(r9)) == 1 and S.starts(r9)[0]["ok"]                 # only the local run-902 spawn; the queued cloud pick is no start
    R.start_chosen([{"number": 903}], {903: "remote"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (1, "hc down"))
    assert S.starts(r9)[-1]["ok"] is False                                  # the lanes window could not start: a failed start
finally:
    for k, v in _sv.items(): setattr(R, k, v)

# --- start recording (what runner.py calls)
runs = Path(tempfile.mkdtemp())
for i in range(12): S.note_start(runs, False, f"hc run failed rc {i}", now=T0 + i)
rows = S.starts(runs); assert len(rows) == 10 and rows[-1]["err"].startswith("hc run failed")
S.note_start(runs, True, now=T0 + 20); assert S.starts(runs)[-1]["ok"] is True

# lanes.py records when the poller started; poller_info reads it back
import lanes
r2 = Path(tempfile.mkdtemp()); lanes.write_state(r2, os.getpid(), {1}, T0 + 500, T0)
assert S.poller_info(r2, lambda p: True) == (os.getpid(), float(T0), 1) and S.poller_info(r2, lambda p: False) is None

# the poller honours a restart request: no new pick while its lanes run, exits when they finish, the queue stays for the next poller
r3 = Path(tempfile.mkdtemp()); pending, done_ = [], []
lanes.queue(r3, {"number": 11}); lanes.queue(r3, {"number": 12})
clock = [T0]
def nap(s):
    clock[0] += s
    if len(pending) == 2 and not lanes.restart_asked(r3, 77):
        lanes.request_restart(r3, 77); lanes.queue(r3, {"number": 13})     # asked while #11/#12 run; #13 arrives
    elif lanes.restart_asked(r3, 77) and pending: pending.pop(0)()           # one lane finishes per step
    if clock[0] > T0 + 3600: raise SystemExit("serve never exited")
pending_start = lambda fn: pending.append(fn)
served = lanes.serve(r3, lambda i: "RESULT: DONE", lambda n, r: done_.append(n), pid=77, clock=lambda: clock[0], sleep=nap, start=pending_start)
assert served == 2 and sorted(done_) == [11, 12], (served, done_)          # both running lanes ended normally (no kill)
assert [i["number"] for i in lanes.queued(r3)] == [13]                      # the new pick waits for the poller on the new code
assert not (r3 / "lanes_restart").exists() and not (r3 / "lanes.json").exists()
lanes.request_restart(r3, 1); assert lanes.restart_asked(r3, 2) is False and not (r3 / "lanes_restart").exists()   # a request for another poller is dropped


# --- #2729: the ready count applies the same start filters as run_pass (read-only)
import runner as R
held = R.stall_refuse(waits=lambda n: n == 1, probe=lambda n: "a cloud session works on it" if n == 2 else "")
assert held(1) and held(2) and not held(3)                   # PR waits / fresh work: no ready work for the alarm
assert R.stall_refuse(waits=lambda n: False, probe=lambda n: "")(5) is False

# the watchdog wires it in
src = (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
assert "sos_tick" in src and "import sos" in src
assert "_bulk_refuse(" in src.split("def sos_tick")[1].split("def pool_wait_tick")[0]   # #2729, #3153
# pre-filters (#800 untrusted, #186 no Acceptance): a ready issue run_pass would drop is no ready work
_seen = []
R.pass_now = lambda issues, gv=None, refuse=None: (_seen.append(issues), [(i, "remote") for i in issues if "ready-for-agent" in i["labels"]])[1]
_mk = lambda n, body: {"number": n, "labels": ["ready-for-agent"], "title": "t", "body": body, "author": {"login": "oren-study-bot", "is_bot": True}, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z"}
assert R.stall_ready([_mk(1, "do x\n\n## Acceptance\n- done\n"), _mk(2, "no acceptance here")]) == 1      # #2: demoted by gate()
assert R.stall_ready([_mk(2, "no acceptance here")]) == 0
assert "author" in src.split("def _sos_issues")[1].split("def pool_wait_tick")[0] and "R.stall_counts(" in src.split("def sos_tick")[1].split("def pool_wait_tick")[0]

# --- #2740: a stall caused by the runner's own refusal is an SOS that names the refusal
st = {}; S.blocker(T0, st, 0, 0, [], None, 0, raw=3, refusal="cloud-pause")        # raw ready work, nothing startable (7 Dec: revoked login pause)
b = S.blocker(T0 + 30 * MIN, st, 0, 0, [], None, 0, raw=3, refusal="cloud-pause")
assert b and "cloud-pause" in b and "3 ready" in b, b
st = {}; S.blocker(T0, st, 0, 0, [], None, 0, raw=0, refusal="")
assert S.blocker(T0 + 90 * MIN, st, 0, 0, [], None, 0, raw=0, refusal="") is None  # only owner merge-OK waits: raw is 0, no SOS
f10, io10 = sf(), IO(); io10.ready, io10.raw, io10.refusal = 0, 2, "cloud-pause"
tick(io10, T0, f10); assert tick(io10, T0 + 31 * MIN, f10) == "raised" and "cloud-pause" in io10.sent[-1]
f11, io11 = sf(), IO(); io11.ready, io11.raw, io11.refusal = 0, 0, ""
tick(io11, T0, f11); assert tick(io11, T0 + 60 * MIN, f11) == "ok" and not io11.sent

# the tick log: one capped row per call
lr = Path(tempfile.mkdtemp())
for i in range(25): S.log_tick(lr, {"ts": T0 + i, "lanes": 0}, cap=20)
rows = S.tick_rows(lr); assert len(rows) == 20 and rows[-1]["ts"] == T0 + 24 and rows[0]["ts"] == T0 + 5
row = S.tick_row(T0, ["run-1"], 1, 3, 0, "cloud-pause", {"idle_since": T0 - 60}, "why")
assert set(row) >= {"ts", "tabs", "lanes", "raw", "ready", "refusal", "idle_since", "blocker"} and row["refusal"] == "cloud-pause"

# runner: raw / startable / refusal code (replay of the 7 Dec cloud-start pause, PC load, disk stop)
import runner as R
_ok = lambda n, body="do x\n\n## Acceptance\n- done\n", labels=("ready-for-agent",): {"number": n, "labels": list(labels), "title": "t", "body": body, "author": {"login": "oren-study-bot", "is_bot": True}, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z"}
R.pass_now = lambda issues, gv=None, refuse=None: []                         # the pause makes pass_now 0
_sv2 = (R.refusal_state, R.dead_state, R.diskwatch.stop_lanes_now, R.pcload.busy)
try:
    R.refusal_state = lambda: {"at": time.time(), "error": "login revoked", "issue": 5}; R.dead_state = lambda: {}
    R.diskwatch.stop_lanes_now = lambda runs: False; R.pcload.busy = lambda runs, now=None: False
    c = R.stall_counts([_ok(1), _ok(2)], refuse=lambda n: False)
    assert c["raw"] == 2 and c["ready"] == 0 and c["refusal"] == "cloud-pause", c
    R.refusal_state = lambda: {}; R.pcload.busy = lambda runs, now=None: True
    _gn = R.governor_now
    R.governor_now = lambda now=None: {"lanes": 0, "stop": False}
    assert R.stall_counts([_ok(1)], refuse=lambda n: False)["refusal"] == "other"      # #4031: 0 lanes (day limit): no start is wanted, PC load is not named
    R.governor_now = lambda now=None: {"lanes": 2, "stop": False}; R.refusal_state = lambda: {"at": time.time(), "error": "refused", "issue": 5}; _ll, R.LOCAL_LANES = R.LOCAL_LANES, 1
    _rc = R.stall_counts([_ok(1)], refuse=lambda n: False)["refusal"]; assert _rc.endswith("+pc-load"), _rc      # a lane allowed, the cloud paused: the waiting start is local
    R.governor_now = _gn; R.refusal_state = lambda: {}; R.LOCAL_LANES = _ll
    R.pcload.busy = lambda runs, now=None: False; R.diskwatch.stop_lanes_now = lambda runs: True
    assert R.stall_counts([_ok(1)], refuse=lambda n: False)["refusal"] == "disk-stop"
    R.diskwatch.stop_lanes_now = lambda runs: False
    assert R.stall_counts([_ok(1)], refuse=lambda n: False)["refusal"] == "other"   # nothing known refuses, still nothing starts
    c = R.stall_counts([_ok(1, labels=("ready-for-agent", "owner-merge")), _ok(2)], refuse=lambda n: n == 2)   # owner merge-OK / PR waits: not ready work
    assert c["raw"] == 0 and c["refusal"] == "", c
    # #4384: issues held only by the factory start cap are not ready work for SOS; the hold is named once in `held`
    import ready_hold as _rh; _svs = _rh.split
    _rh.split = lambda *a, **k: {"startable": [], "core": [], "owner": [], "factory": [1, 2]}
    try:
        c = R.stall_counts([_ok(1), _ok(2)], refuse=lambda n: False)
        assert c["raw"] == 0 and c["refusal"] == "" and c["held"][1] == "factory start cap (#3766)", c
    finally: _rh.split = _svs
finally:
    R.refusal_state, R.dead_state, R.diskwatch.stop_lanes_now, R.pcload.busy = _sv2
wsrc = src.split("def sos_tick")[1].split("def pool_wait_tick")[0]
assert "log_tick" in wsrc and "stall_counts" in wsrc and wsrc.index("if issues is None:") > wsrc.index("log_tick") or wsrc.count("log_tick") >= 2   # also the failed GitHub read logs a row

# --- #2746 held-only backlog: ONE notice with the holders after 30 min, never an SOS; one startable issue still raises SOS
hf, sent = sf(), []
H = {7: "PR waits for the owner merge-OK", 9: "core limit full"}
send = lambda t: sent.append(t) or 0
assert S.held_tick(T0, H, 0, 0, 0, hf, send) == "ok" and not sent                     # the clock starts
assert S.held_tick(T0 + 29 * MIN, H, 0, 0, 0, hf, send) == "ok" and not sent
assert S.held_tick(T0 + 30 * MIN, H, 0, 0, 0, hf, send) == "raised" and len(sent) == 1
assert "#7" in sent[0] and "merge-OK" in sent[0] and "#9" in sent[0] and "core limit" in sent[0] and "SOS" not in sent[0] and "broken" not in sent[0].lower().replace("not broken", "")
assert S.held_tick(T0 + 90 * MIN, H, 0, 0, 0, hf, send) == "held" and len(sent) == 1   # one notice per idle spell
assert S.held_tick(T0 + 95 * MIN, H, 1, 0, 0, hf, send) == "ok"                        # a lane runs: re-armed
assert S.held_tick(T0 + 96 * MIN, H, 0, 0, 0, hf, send) == "ok" and len(sent) == 1
assert S.held_tick(T0 + 200 * MIN, {}, 0, 0, 0, hf, send) == "ok"                       # nothing held: nothing to say
hf2 = sf(); S.held_tick(T0, H, 0, 1, 1, hf2, send)                                      # one startable issue (raw/ready > 0): not a held-only backlog
assert S.held_tick(T0 + 40 * MIN, H, 0, 1, 1, hf2, send) == "ok" and len(sent) == 1
st = {}; S.blocker(T0, st, 0, 1, [], None, 0)
assert S.blocker(T0 + 30 * MIN, st, 0, 1, [], None, 0)                                  # the startable one idle 30 min: SOS as before
c = R.stall_counts([_ok(1, labels=("ready-for-agent", "owner-merge")), _ok(2)], refuse=lambda n: n == 2)
assert c["raw"] == 0 and set(c["held"]) == {1, 2} and c["held"][1] and c["held"][2] and c["held"][1] != c["held"][2], c

print("test_sos: ok")

# --- #2750: one definition of a working lane for SOS
# a leftover tab of a finished run does not count, so it cannot reset the idle timer
fin = lambda n: n == 7
n_, nums_ = S.lane_view(["run-7"], {"n": 0, "labels": []}, fin)
assert n_ == 0 and not nums_, (n_, nums_)
st = {}; S.blocker(T0, st, n_, 0, [], None, 0, raw=2)
assert S.blocker(T0 + 31 * MIN, st, n_, 0, [], None, 0, raw=2) is not None          # the finished tab did not hold the idle timer back
# an in-progress cloud issue with no tab is a lane
n_, nums_ = S.lane_view([], {"n": 1, "labels": [9]}, fin)
assert n_ == 1 and nums_ == {"9"}, (n_, nums_)
n_, _ = S.lane_view(["run-5"], {"n": 2, "labels": [5, 9]}, fin); assert n_ == 2     # tab + cloud lane, no double count
# a stale / unreadable GitHub cache with no live tab is 'unknown' (None), not 0; a live tab still counts
assert S.lane_view([], None, fin)[0] is None
assert S.lane_view(["run-5"], None, fin)[0] == 1
assert S.lane_view(["run-7"], None, fin)[0] is None                                  # only a finished tab and no cache: unknown
# a mismatch between the tab count and the working count longer than 10 min writes ONE line
ms = {}
assert S.mismatch(ms, 1, 0, T0) is None and S.mismatch(ms, 1, 0, T0 + 9 * MIN) is None
m1 = S.mismatch(ms, 1, 0, T0 + 10 * MIN); assert m1 and "tabs 1" in m1 and "working 0" in m1, m1
assert S.mismatch(ms, 1, 0, T0 + 20 * MIN) is None                                   # once per mismatch
assert S.mismatch(ms, 1, 1, T0 + 21 * MIN) is None and not ms                        # agreement re-arms
assert S.mismatch(ms, 1, None, T0 + 30 * MIN) is None and not ms                     # unknown is no mismatch
src2 = (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8").split("def sos_tick")[1].split("def pool_wait_tick")[0]
assert "sos.lane_view(" in src2 and "sos.mismatch(" in src2
print("sos #2750 ok")


# --- #3153: the bulk refusal gives the SAME answer as the per-issue stall_refuse on the same data, with calls that do not grow with the ready count
import time as _t, remote as RM, doublework as DW, repos as RP
NOW = 1.8e9
iso = lambda ago: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(NOW - ago))
BOT = {"login": "oren-study-bot"}
start = lambda ago: {"body": "Runner: started (pack lane, remote).", "createdAt": iso(ago), "author": BOT}
IC = {   # n -> comments
    101: [], 102: [], 103: [], 104: [start(300)],                       # 104: live cloud session (started 5 min ago, no RESULT)
    105: [], 106: [], 107: [],
    108: [start(9000), {"body": "RESULT: DONE https://github.com/{}/pull/900".format(RM.REPO), "createdAt": iso(8000), "author": BOT}],    # RESULT-line claude/* PR, waits (no step)
}
OPEN = {"number": 0, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "h", "commits": [], "comments": [{"body": "VERDICT: PURPLE owner decides", "createdAt": "2026-12-09T00:00:00Z", "author": {"login": "igalgerman"}}], "headRefName": ""}
PRS = {RM.REPO: [
    {**OPEN, "number": 700, "headRefName": "lane/102-2", "createdAt": "2026-12-01T00:00:00Z"},     # lane/<n>-<k>
    {**OPEN, "number": 701, "headRefName": "lane/102-3", "createdAt": "2026-12-02T00:00:00Z"},
    {**OPEN, "number": 900, "headRefName": "claude/github-issue-108-xyz"},
    {**OPEN, "number": 902, "headRefName": "claude/unrelated-branch", "body": "Fixes " + RM.REPO + "#111"},     # found by the Fixes line in its body
    {**OPEN, "number": 901, "headRefName": "lane/103", "isDraft": True},                           # a draft: no resume, not a wait
]}
HEADS = [("lane/105", "sha105"), ("claude/github-issue-106-ab", "sha106")]
DATES = {"sha105": iso(600), "sha106": iso(99999)}                                    # 105: fresh branch (missing locally until fetched); 106: old
ISSUES = [{"number": n, "labels": ["ready-for-agent"] + (["in-progress"] if n == 107 else []), "comments": c,
           "body": "Acceptance\n- edit tools/runner/foo.py" if n in (106, 107, 110) else ""} for n, c in IC.items()]
ISSUES.append({"number": 111, "labels": ["ready-for-agent"], "comments": [], "body": ""})
ISSUES.append({"number": 110, "labels": ["ready-for-agent"], "comments": [], "body": "Acceptance\n- edit tools/runner/foo.py"})   # 110 overlaps in-progress #107, 106 too
PRS_BY_ISSUE = {n: p for n, p in ((102, PRS[RM.REPO][1]), (108, PRS[RM.REPO][2]), (111, PRS[RM.REPO][3]))}    # what find_pr gives the old path (newest lane/<n>-<k>; RESULT-line PR)
def old_world():
    sv = (R.resume_lookup, R.overlap_probe, RM.branch_dates, RM.live_session, R.pending_answer)
    R.resume_lookup = lambda n: R.pr_resume_info(PRS_BY_ISSUE[n]) if n in PRS_BY_ISSUE else None
    R.overlap_probe = lambda n: DW.overlap_why(n, next(i["body"] for i in ISSUES if i["number"] == n), [(i["number"], i["body"]) for i in ISSUES if "in-progress" in i["labels"]])
    RM.branch_dates = lambda n, run=None, git=None: [(h, DATES[sha]) for h, sha in HEADS if DW.is_issue_branch(h, n)]
    RM.live_session = lambda n, run=None, now=None: DW.live_session(next(i["comments"] for i in ISSUES if i["number"] == n), NOW, RM.current_run, RM.state_from, RM._epoch)
    R.pending_answer = lambda n: False
    return sv
sv = old_world(); _real_time = _t.time; _t.time = lambda: NOW
try:
    old = R.stall_refuse()
    old_ans = {i["number"]: bool(old(i["number"])) for i in ISSUES}
finally:
    R.resume_lookup, R.overlap_probe, RM.branch_dates, RM.live_session, R.pending_answer = sv; _t.time = _real_time
_calls = []
def _date(sha): _calls.append(sha); return DATES[sha]
bulk = R.stall_refuse_bulk(ISSUES, PRS, HEADS, _date, now=NOW)
new_ans = {i["number"]: bool(bulk(i["number"])) for i in ISSUES}
assert old_ans == new_ans, (old_ans, new_ans)                                          # same decision per issue
assert new_ans == {101: False, 102: True, 103: False, 104: True, 105: True, 106: True, 107: False, 108: True, 110: True, 111: True}, new_ans
# 102: lane/102-2 + -3 waits (no step); 104: live session; 105: fresh branch; 106 / 110: overlap with in-progress #107 (107 is itself: no); 108: RESULT-line PR waits
assert len(_calls) == 2, _calls                                                        # one date read per branch, not per issue
# more ready issues: the date reads do not grow
many = ISSUES + [{"number": 200 + j, "labels": ["ready-for-agent"], "comments": [], "body": ""} for j in range(10)]
_calls.clear(); b2 = R.stall_refuse_bulk(many, PRS, HEADS, _date, now=NOW); [b2(i["number"]) for i in many]
assert len(_calls) == 2, _calls
# the GAME repo list is used when set: a lane/<n> PR there counts
g = R.stall_refuse_bulk(ISSUES, {RM.REPO: [], "game/repo": [{**OPEN, "number": 5, "headRefName": "lane/101"}]}, [], _date, now=NOW)
assert g(101) is True
both_ = R.stall_refuse_bulk(ISSUES, {RM.REPO: [{**OPEN, "number": 5, "headRefName": "lane/101"}], "game/repo": [{**OPEN, "number": 6, "headRefName": "lane/101"}]}, [], _date, now=NOW)
assert both_(101) is False                                                             # lane/<n> in both repos = ambiguous: find_pr gives None
print("ok #3153 bulk = per-issue")

# a failed PR-list read is no 'no PRs': the ready count is 0 (not the raw count) and the issues stay out of the tick (refuse_unreadable), like the per-issue ReadRefused
import watchdog as W
rd = [{"number": 300 + j, "labels": [{"name": "ready-for-agent"}, {"name": "pack"}], "body": "## Acceptance\n- x", "createdAt": "2026-12-01T00:00:00Z", "title": "t", "comments": [], "author": {"login": "igalgerman"}} for j in range(3)]
rd = [{**i, "labels": [l["name"] for l in i["labels"]]} for i in rd]
sv_gr, sv_log = (R.remote.rest1, R.run), W.log; W.log = lambda *a: None
def _reads(rc, out): R.remote.rest1 = lambda run, *a: (rc, out); R.run = lambda cmd, **kw: (rc, out)
try:
    _reads(0, "[]")
    ok_c = R.stall_counts(rd, W.refuse_unreadable(W._bulk_refuse(rd)))
    _reads(1, "API rate limit exceeded")
    W._pr_snap_last.clear()           # #4172: a good snapshot up to SNAP_KEEP_S old would answer; here no good read is kept
    bad_c = R.stall_counts(rd, W.refuse_unreadable(W._bulk_refuse(rd)))
    assert bad_c["ready"] == 0 and bad_c["raw"] == 0, bad_c          # unknown = not counted (the old per-issue ReadRefused answer), not 'no PRs'
    assert ok_c["raw"] == 3, ok_c                                    # the same issues count when the read works
    _reads(0, "not json")
    assert R.stall_counts(rd, W.refuse_unreadable(W._bulk_refuse(rd)))["ready"] == 0
finally: (R.remote.rest1, R.run), W.log = sv_gr, sv_log
print("ok #3153 failed read = unknown")
# --- #3153 (review RED): _bulk_refuse reads EACH repo with exactly one --repo (R.gh would add a second, cur_repo = both lists INFRA); gh/git calls do not grow with the ready count
import json as _j
def _bulk_world(n_ready):
    argv, gits = [], []
    def fake_run(cmd, **kw):
        argv.append(list(cmd))
        if "pulls" in " ".join(cmd) and "/commits" not in " ".join(cmd): return 0, _j.dumps([])
        return 0, "[]"
    sv = (R.run, RM.git_run)
    R.run = fake_run; RM.git_run = lambda a, **kw: (gits.append(list(a)), (0, ""))[1]
    W._pr_snap_last.clear()                                   # #4172: each world reads its own list (no snapshot kept from the one before)
    git_cache = W._sos_git.copy()
    W._sos_git.update(at=0, heads=None)
    try:
        iss = [{"number": 300 + j, "labels": ["ready-for-agent"], "comments": [], "body": ""} for j in range(n_ready)]
        W._bulk_refuse(iss)
    finally:
        R.run, RM.git_run = sv
        W._sos_git.update(git_cache)
    return argv, gits
a1, g1 = _bulk_world(1); a9, g9 = _bulk_world(9)
repos_ = RP.both(RM.REPO)
pr_reads = [c for c in a1 if c[:3] == ["gh", "pr", "list"]]
assert [c[c.index("--repo") + 1] for c in pr_reads] == list(repos_), pr_reads      # one read per repo, each with its OWN single --repo
assert all(c.count("--repo") <= 1 for c in a1)                                                                       # never two --repo in one call
assert len(a9) == len(a1) and len(g9) == len(g1), (len(a1), len(a9), len(g1), len(g9))                                                    # calls do not grow with the ready count
print("ok #3153 bulk reads one --repo per repo")

# #4384: ready work held only by the factory start cap = ONE held notice naming the rule, no SOS stall
import tempfile as _tf4384, pathlib as _pl4384
_sent = []; _f = _pl4384.Path(_tf4384.mkdtemp()) / "h.json"
_h = {7: "factory start cap (#3766)"}
for _t in (1000, 1000 + 20 * 60, 1000 + 40 * 60): S.held_tick(_t, _h, 0, 0, 0, _f, lambda m, *a, **k: _sent.append(m))
assert len(_sent) == 1 and "factory start cap" in _sent[0], _sent
print("ok #4384 factory-cap hold named once")

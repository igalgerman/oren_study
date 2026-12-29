"""#4587 fix round 6: answers_tick (30 of 31 slow passes, 33-85 s), qwin_tick and topics_tick (20-83 s) ran in the main loop, so every
other step waited for them. They run on their own threads: answers_tick then qwin_tick on ONE (both work on the owner-question state),
topics_tick on another. No step is dropped. Run: python3 tools/runner/test_4587_owner_lane.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import sys, threading
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R, owner_q as OQ

# ---------- 1. a tick does not wait for the slow owner-question and topics steps ----------
ran, gate, started = [], threading.Event(), threading.Event()
def rec(name):
    def f(*a, **k): ran.append(name); return [] if name == "windows" else None
    return f
for n in ["fresh", "ghcache_tick", "windows", "check_windows", "resume_tick", "check_lanes", "check_intake", "check_control", "cleanup",
          "reap_tick", "stuck_tick", "net_due_tick", "conflicts_tick", "pc_tick", "console_state_tick", "console_tick", "console_msgs_tick"]:
    setattr(W, n, rec(n))
W.run_tail = lambda: None
# Only the background jobs under test should compete with the main tick.
# Health, server and handoff work can otherwise fill the live-step cap
# before the assertions about owner-question ordering run.
bg_step = W.bg_step
W.bg_step = lambda name, *a, **k: bg_step(name, *a, **k) if name == "topics_tick" else None
def slow_answers(*a, **k): ran.append("answers_tick"); started.set(); gate.wait(20); ran.append("answers_done")
W.OQ.answers_tick = slow_answers
W.qwin_tick = rec("qwin_tick")
W.topics_tick = rec("topics_tick")
W.log = lambda m: None
R.hc_json = lambda *a, **k: {}
W.tick()                                     # must return while answers_tick is still running
assert started.wait(10), ran
assert "conflicts_tick" in ran and "pc_tick" in ran and "answers_done" not in ran, ran
assert "qwin_tick" not in ran, ("qwin_tick runs after answers_tick, never beside it", ran)
W.tick()                                     # a second loop never starts a second answers_tick beside the first
assert ran.count("answers_tick") == 1, ran
gate.set(); W.join_bg()
assert ran.index("answers_done") < ran.index("qwin_tick") and "topics_tick" in ran, ran
for n in ("answers_tick", "qwin_tick", "topics_tick"):
    assert n in W._times and n not in W._main_times, ("timed, and not counted as a main-loop step", n, W._main_times)

# ---------- 2. two threads saving the owner-question state at once: both saves work, the file stays whole ----------
both, real_fsync, errors = threading.Barrier(2), os.fsync, []
def held_fsync(fd):
    real_fsync(fd); both.wait(10)            # both temp files are written before either one replaces the state
OQ.os.fsync = held_fsync
def save(v):
    try: OQ._save({"seen": v})
    except Exception as e: errors.append(repr(e))
ts = [threading.Thread(target=save, args=(v,)) for v in (1, 2)]
[t.start() for t in ts]; [t.join(20) for t in ts]
OQ.os.fsync = real_fsync
assert not errors, errors
assert OQ._state().get("seen") in (1, 2), OQ._state()
print("ok #4587 owner-question and topics steps off the main loop")

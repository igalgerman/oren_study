"""#5847: the overloaded server. Large files are parsed once, step threads do not pile up, fewer retired pollers,
stack dumps on a signal, fewer malloc arenas, and a memory safeguard with one alarm. Run: python3 tools/runner/test_5847_overload.py"""
import json, os, sys, tempfile, threading, time
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stats as S

RUNS = Path(os.environ["RUNNER_RUNS"])

def counting(module):
    """Replace module.json by a proxy that counts the parses. -> (the list of parsed texts, undo)"""
    real, seen = module.json, []
    class J:
        dumps = staticmethod(real.dumps)
        @staticmethod
        def loads(t, *a, **k): seen.append(t); return real.loads(t, *a, **k)
    module.json = J
    return seen, lambda: setattr(module, "json", real)

def line(n): return json.dumps({"ts": n, "issue": n, "lane": "pack", "event": "start"}) + "\n"

# ---------- 1. stats.read_events: one parse per line ----------
f = RUNS / "stats.jsonl"; f.write_text(line(1) + line(2), encoding="utf-8")
seen, undo = counting(S)
a = S.read_events(f); b = S.read_events(f)
assert [e["issue"] for e in a] == [1, 2] and a == b and len(seen) == 2, seen      # two reads of an unchanged file = one parse
assert a is not b; a.append({}); assert len(S.read_events(f)) == 2               # each caller has its own list
seen.clear()
with open(f, "a", encoding="utf-8") as h: h.write(line(3))
assert [e["issue"] for e in S.read_events(f)] == [1, 2, 3] and len(seen) == 1, seen   # an append parses only the new line
# a torn last line is not kept: it is read again when it is whole
with open(f, "a", encoding="utf-8") as h: h.write(line(4)[:10])
assert [e["issue"] for e in S.read_events(f)] == [1, 2, 3]
with open(f, "a", encoding="utf-8") as h: h.write(line(4)[10:])
assert [e["issue"] for e in S.read_events(f)] == [1, 2, 3, 4]
f.write_text(line(7) + line(8) + line(9) + line(10) + line(11), encoding="utf-8")     # rewritten in place, longer: parsed afresh
assert [e["issue"] for e in S.read_events(f)] == [7, 8, 9, 10, 11]
f.write_text(line(5), encoding="utf-8")
assert [e["issue"] for e in S.read_events(f)] == [5]
undo(); f.unlink(); assert S.read_events(f) == []

# ---------- 1b. the GitHub cache: the read-only readers share one parse ----------
import ghcache as G
G.CACHE.parent.mkdir(parents=True, exist_ok=True)
G.CACHE.write_text(json.dumps({"ts": time.time(), "open": [{"number": 1}]}), encoding="utf-8")
seen, undo = counting(G)
v = G.view(); assert G.view() is v and v["open"][0]["number"] == 1
assert G.freshness()[0] == "ok" and G.freshness()[0] == "ok"
assert len(seen) == 1, len(seen)
mine = G.load(); mine["open"] = []; assert G.view()["open"]                     # load() is still a private copy
undo()

# ---------- 2. step threads do not pile up ----------
sys.argv.append("--dry-run")
import watchdog as W
logs = []; W.log = logs.append; W.alarm = lambda *a, **k: None
assert W.MAX_LIVE_STEPS == 4 and W.MAX_STEP_SKIPS == 5
gate = threading.Event(); ran = []
def slow(): gate.wait(30)
for i in range(4): W.step(f"slow{i}", slow, limit=0.05)                          # four abandoned steps still run
assert W.live_steps() == 4
def fake(name): W.step(name, ran.append, name, limit=5)
for _ in range(W.MAX_STEP_SKIPS): fake("plain")
assert ran == [] and len([l for l in logs if "plain" in l and "skipped" in l]) == 1, logs   # one log line per step per hour
fake("plain"); assert ran == ["plain"], ran                                      # no starvation: after MAX_STEP_SKIPS skips it goes
fake("plain"); assert ran == ["plain"]                                           # and it waits again
ran.clear()
for name in sorted(W.LIVE_PR_STEPS | W.FEED_STEPS): fake(name)                   # never skipped
assert ran == sorted(W.LIVE_PR_STEPS | W.FEED_STEPS), ran
ran.clear(); t = threading.Thread(target=fake, args=("lane_count_tick",), name=W.FAST_THREAD); t.start(); t.join()
assert ran == ["lane_count_tick"], ran                                           # the fast pass is never skipped
# #6045: health_tick is never left out for the limit (health.beat went stale), and never runs twice at once
ran.clear(); done = threading.Event()
def health(): ran.append("health_tick"); done.wait(30)
def until(ok):
    end = time.monotonic() + 10
    while not ok() and time.monotonic() < end: time.sleep(0.01)
    assert ok(), (ran, logs)
assert W.live_steps() == W.MAX_LIVE_STEPS
W.bg_step("health_tick", health, limit=1); until(lambda: ran)                    # it starts at the first ask
assert not [l for l in logs if "health_tick" in l and "skipped" in l], logs
W.bg_step("health_tick", health, limit=1); assert W._bg_alive("health_tick") and ran == ["health_tick"], ran      # still going: no second one
# the live watchdog held up to 16 threads (limit 12): a background step is ONE thread, not a waiter plus a worker
assert [t.name for t in threading.enumerate() if "health_tick" in t.name] == ["tick-bg-health_tick"], threading.enumerate()
assert W.live_steps() == W.MAX_LIVE_STEPS + 1                                                                    # and it still counts for the cap
W.sweep_bg_steps(); assert "health_tick" not in W._abandoned                                                      # inside its limit: left alone
time.sleep(1.1); W.sweep_bg_steps(); W.sweep_bg_steps()
assert "health_tick" in W._abandoned and len([l for l in logs if "health_tick abandoned after 1 s" in l]) == 1, logs   # abandoned once at its limit, still going
W.bg_step("health_tick", health, limit=1); assert ran == ["health_tick"], ran                                     # still no second one
exits = []; real_exit, W._exit = W._exit, exits.append
W.sweep_bg_steps(); assert exits == []
W.sweep_bg_steps(time.time() + W.STEP_HUNG_EXIT_S); assert exits == [3], (exits, logs)                            # hung for good: the loop exits
W._exit = real_exit
done.set(); W.join_bg()
W.bg_step("health_tick", health, limit=1); W.join_bg(); assert ran == ["health_tick"] * 2, ran                    # it ended: the next ask runs, the limit still reached
assert W.live_steps() == W.MAX_LIVE_STEPS
gate.set()
for t, _ in list(W._abandoned.values()): t.join(5)
ran.clear(); fake("after"); assert ran == ["after"] and W.live_steps() == 0

# ---------- 3. fewer retired pollers ----------
import lanes, sos
def io(pid, retired, sent):
    class IO: pass
    o = IO(); o.poller, o.code, o.starts, o.retired, o.log, o.restart, o.kill = (pid, 100.0, 2), 200.0, [], retired, logs.append, sent.append, sent.append
    return o
assert sos.RETIRED_MAX == 2 and sos.RESTART_GAP_S == 3600
sent, st = [], {}
sos.poller_step(10000, io(11, 2, sent), st); assert sent == []                     # 2 retired: no new restart request
sos.poller_step(10000, io(11, 1, sent), st); assert sent == [11]                   # it stays pending and is applied later
sos.poller_step(10000 + 3599, io(12, 0, sent), st); assert sent == [11]            # not within an hour of the last one
sos.poller_step(10000 + 3600, io(12, 0, sent), st); assert sent == [11, 12]

# a retired poller loops every 30 s, not 10 (the fake clock serve takes)
def drive(retire):
    runs = Path(tempfile.mkdtemp(prefix="runs-lanes-")); clock, slept, release = [1000.0], [], []
    lanes.queue(runs, {"number": 1}); jobs = []
    def sleep(s):
        slept.append(s); clock[0] += s
        if len(slept) == 1:
            if retire: lanes.request_restart(runs, 77, now=clock[0] - lanes.DRAIN_MAX_S); lanes.queue(runs, {"number": 2})
        if len(slept) == 3: jobs.pop(0)(); (runs / "lanes" / "2.json").unlink(missing_ok=True)
    lanes.serve(runs, lambda i: "ok", lambda n, r: None, pid=77, clock=lambda: clock[0], sleep=sleep, idle_s=20,
                start=jobs.append, alive=lambda p: True, on_retire=None)
    return slept
assert lanes.RETIRED_STEP_S == 30
assert drive(False)[1] == 10 and drive(True)[1] == 30, (drive(False), drive(True))

# ---------- 4 + 5. a stack dump on SIGUSR1; few malloc arenas ----------
import procs, signal
if hasattr(signal, "SIGUSR1"):
    path = procs.dump_stacks_on_signal(RUNS)
    assert path == RUNS / f"stacks-{os.getpid()}.log"
    os.kill(os.getpid(), signal.SIGUSR1); time.sleep(0.2)
    assert "most recent call first" in path.read_text() and "test_5847_overload" in path.read_text()
class Libc:
    calls = []
    def mallopt(self, what, n): self.calls.append((what, n)); return 1
assert procs.limit_arenas(libc=Libc()) is True and Libc.calls == [(-8, 2)]           # M_ARENA_MAX = 2
both = []; real = procs.limit_arenas, procs.dump_stacks_on_signal
procs.limit_arenas, procs.dump_stacks_on_signal = lambda: both.append("arenas"), lambda r: both.append(r)
procs.long_running(RUNS); procs.limit_arenas, procs.dump_stacks_on_signal = real
assert both == ["arenas", RUNS]
if sys.platform.startswith("linux"):
    assert procs.limit_arenas() is True and procs.rss_mb() > 1
src = Path(__file__).resolve().parent
for f, where in (("watchdog.py", "def main():"), ("runner.py", 'if "--lanes" in sys.argv:')):   # both long-living processes call both, at their start
    body = (src / f).read_text(encoding="utf-8").split(where, 1)[1][:2500]
    assert "procs.long_running(" in body, f

# ---------- 6a. the watchdog's memory safeguard ----------
exits, alarms = [], []
W._exit = exits.append; W.alarm = lambda rule, subject, text, **k: alarms.append((rule, k.get("every"), text))
assert W.MAX_RSS_MB == 800
assert W.memory_tick(900) is False and exits == []                                   # one high tick: no exit
assert W.memory_tick(500) is False and W.memory_tick(900) is False and exits == []   # not in a row: no exit
with W.R.FileLock("integrate", note="test"):                                         # never while the merge lock is held
    assert W.memory_tick(900) is False and W.memory_tick(900) is False and exits == []
assert W.memory_tick(900) is True and exits == [3]                                   # two in a row (lock free now): exit 3
assert W.restarts_today() == 1 and alarms[-1][:2] == ("OVERLOAD", 60) and "1 today" in alarms[-1][2], alarms
assert any("900 MB" in l and "exit" in l for l in logs)
assert W.memory_tick(500) is False
assert W.memory_tick(900) is False and exits == [3]
assert W.memory_tick(900) is True and exits == [3, 3]                               # exactly two high ticks without the lock
assert "W.memory_tick()" in (src / "watchdog.py").read_text(encoding="utf-8").split("W.turn()", 1)[1][:200]   # between ticks

# ---------- 6b. a heavy poller drains if it can retire and keeps picking if it cannot ----------
def heavy_drive():
    runs = Path(tempfile.mkdtemp(prefix="runs-lanes-")); lanes.queue(runs, {"number": 1})
    clock, started, said = [1000.0], [], []
    def sleep(s): clock[0] += s; assert clock[0] < 9000, "never ends"
    lanes.serve(runs, lambda i: "ok", lambda n, r: None, pid=77, clock=lambda: clock[0], sleep=sleep, idle_s=20,
                start=lambda fn: (started.append(1), fn()), alive=lambda p: True, heavy=lambda: True, log=said.append)
    return started, said, lanes.is_queued(runs, 1)
started, said, waiting = heavy_drive()
assert started == [] and waiting and any("memory" in l for l in said), (started, said)   # it asks itself to exit: the next pass starts a fresh one

runs = Path(tempfile.mkdtemp(prefix="runs-lanes-"))
for pid in (91, 92): lanes.write_state(runs, pid, {pid}, 1000, 1000, retired=True)
lanes.queue(runs, {"number": 1})
clock, jobs, finished = [1000.0], [], []
def sleep_with_running_lane(seconds):
    if clock[0] == 1000:
        assert len(jobs) == 1, jobs
        lanes.queue(runs, {"number": 2})
    elif len(jobs) == 2:
        while jobs: jobs.pop(0)()
    clock[0] += seconds
    assert clock[0] < 1100, "queued pick stalled behind a heavy poller with two retired pollers alive"

lanes.serve(runs, lambda issue: "ok", lambda n, _: finished.append(n), pid=77,
            clock=lambda: clock[0], sleep=sleep_with_running_lane, idle_s=20,
            start=jobs.append, alive=lambda pid: True, heavy=lambda: clock[0] > 1000)
assert finished == [1, 2] and not lanes.is_queued(runs, 2), finished

# ---------- 6c. one overload alarm from the pcload samples ----------
import pcload
def p(pid, name, mb, cmd=""): return {"pid": pid, "ppid": 1, "name": name, "rss": mb * 1024 ** 2, "cmd": cmd}
quiet = [p(1, "python3", 300, "python watchdog.py"), p(2, "python3", 300, "python runner.py --lanes"), p(3, "claude", 900)]
st = {}
def look(now, procs_=quiet, load=2.0, abandoned=0, restarts=0): return pcload.overload(procs_, st, now, load, 4, abandoned, restarts, 1, {})
assert look(0) is None
assert look(100, load=9) is None and look(699, load=9) is None                        # over 2x the processors, not yet 10 minutes
t = look(700, load=9, restarts=2); assert "load 9.0" in t and "claude" in t and "2 today" in t and "Top 3" in t, t
assert look(800) is None and look(900, load=9) is None                                # the 10 minutes start again
t = look(1000, [p(1, "python3", 801)]); assert "watchdog" in t and "801 MB" in t, t
t = look(1000, [p(2, "python3", 601, "python runner.py --lanes")]); assert "poller" in t and "601 MB" in t, t
assert look(1000, abandoned=5) is None and "6 abandoned steps" in look(1000, abandoned=6)
seen = []
pcload.tick([], log=logs.append, notify=logs.append, now=5000, sample={"cpu": 1, "ram_free": 50, "procs": quiet}, runs=RUNS, st={}, watch=lambda s, now: seen.append((len(s["procs"]), now)))
assert seen == [(3, 5000)]
del alarms[:]; W._abandon_times[:] = [time.time()] * 6 + [time.time() - 4000]
W.overload_watch({"procs": quiet}, time.time())
assert alarms and alarms[0][:2] == ("OVERLOAD", 60) and "6 abandoned steps" in alarms[0][2], alarms

print("test_5847_overload ok")

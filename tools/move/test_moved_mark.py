#!/usr/bin/env python3
"""#5326: while the factory is on another machine (the mark .runs/moved_away.json) nothing here starts it: runner, watchdog, recover, heartbeat check.
Every case is a new process, as after a restart of the machine; every outside command is answered here and logged. The panel's own check: tools/mods/oren-lanes.
Run: python3 tools/move/test_moved_mark.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNNER = Path(__file__).resolve().parent.parent / "runner"
sys.path.insert(0, str(RUNNER))

def drive(prog, args):
    """In a child: the real main() of one start point with every outside command faked and logged."""
    import urllib.request
    def fake(cmd, **kw):
        c = list(map(str, cmd))
        with open(Path(os.environ["RUNNER_RUNS"]).parent / "calls", "a", encoding="utf-8") as f: f.write(" ".join(c)[:200] + "\n")
        return subprocess.CompletedProcess(c, 0, '{"terminals": []}' if "ls" in c else "[]", "")
    def no_net(*a, **k): raise OSError("no network in this test")
    class Started:
        def __init__(self, cmd, **kw): fake(cmd)
    subprocess.run, subprocess.Popen, urllib.request.urlopen = fake, Started, no_net
    time.sleep = lambda s: None
    m = __import__(prog); sys.argv = [f"{prog}.py", *args]
    if prog == "watchdog": m.start_fast = lambda: None; m.tick = lambda: fake(["TICK"]) and sys.exit(0)
    return m.main()

if "--drive" in sys.argv:
    k = sys.argv.index("--drive"); sys.exit(drive(sys.argv[k + 1], sys.argv[k + 2:]))

import freeze as F

def start(prog, *args, moved, prepare=lambda runs: None):
    """-> (exit code, output, [outside commands])."""
    t = Path(tempfile.mkdtemp(prefix="moved-")); runs = t / "runs"; runs.mkdir(); prepare(runs)
    if moved: F.set_moved(runs, "server")
    env = {**os.environ, "RUNNER_RUNS": str(runs), "HOME": str(t), "OREN_HOME": str(t / "private")}
    p = subprocess.run([sys.executable, __file__, "--drive", prog, *args], env=env, capture_output=True, text=True, timeout=120)
    calls = (t / "calls").read_text(encoding="utf-8").splitlines() if (t / "calls").exists() else []
    if moved: assert F.moved(runs) == "server", "only `back` takes the mark away"
    return p.returncode, p.stdout + p.stderr, calls

def stale_beat(runs):      # a watchdog that stopped long ago, seen once already: the heartbeat check restarts it now
    old = int(time.time()) - 3600; (runs / "watchdog.beat").write_text(str(old)); (runs / "beatcheck.json").write_text(json.dumps({"seen": old}))

def checked_just_now(runs):      # #5715: the moved machine's code and tool checks are not due (their own test: tools/runner/test_away_care.py)
    stale_beat(runs); (runs / "away_care.json").write_text(json.dumps({"code_at": time.time(), "tools_at": time.time()}))

CASES = [("runner", (), None), ("runner", ("42",), None), ("runner", ("--lanes",), None), ("watchdog", ("--once",), None), ("watchdog", (), None),
         ("recover", (), None), ("recover", ("--open",), None), ("recover", ("refresh", "inbox"), None), ("beatcheck", (), checked_just_now)]
for prog, args, prep in CASES:
    rc, out, calls = start(prog, *args, moved=True, prepare=prep or (lambda r: None))
    assert rc == 0 and calls == [], (prog, args, rc, out[-600:], calls)
    assert "server" in out, f"{prog} says where the factory is: {out[-300:]}"
# the same starts without the mark do reach the terminal tool, so the cases above can fail
for prog, args, prep in (("runner", (), None), ("watchdog", (), None), ("recover", (), None), ("beatcheck", (), stale_beat)):
    rc, out, calls = start(prog, *args, moved=False, prepare=prep or (lambda r: None))
    assert calls, (prog, rc, out[-600:])

# a watchdog that is running when the mark appears ends by itself; a role start that is under way gives up
r = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(r)
import recover as RC, types
F.set_moved(r, "server")
assert RC.start_control(types.SimpleNamespace(RUNS=r, CFG={}), "inbox") != 0
import watchdog as W
W.start_fast = W.stamps = lambda: None; W.tick = lambda: sys.exit("ticked")
W.R.RUNS = r; W.loop(False)

# unfreezing does not lift the mark, and a mark that cannot be read still counts (never both sides on)
(r / "frozen").write_text("x"); F.unfreeze(r); assert F.is_frozen(r) and F.moved(r) == "server" and "server" in F.why_off(r)
(r / "moved_away.json").write_text("{torn"); assert F.moved(r) and F.is_frozen(r)
F.clear_moved(r); assert not F.moved(r) and not F.is_frozen(r) and F.why_off(r) == ""
print("test_moved_mark: all ok")

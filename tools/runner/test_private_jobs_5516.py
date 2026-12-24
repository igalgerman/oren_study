#!/usr/bin/env python3
"""#5516: on a server the factory's watchdog runs no job that reads the play log (they have their own user and timers there, tools/move/data_user.py):
one log line, no alarm; on the PC nothing changes. Run: python3 tools/runner/test_private_jobs_5516.py"""
import os, sys, tempfile
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="private-jobs-"))
os.environ["RUNNER_RUNS"] = str(T / "runs")
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = str(T / "home")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import watchdog as W, nightly, link, report_registry as RG
R = W.R
link.load_cfg = lambda: R.CFG      # the settings file of this "machine"

logs, alarms, ran = [], [], []
W.log = logs.append; W.alarm = lambda *a, **k: alarms.append(a)
STEPS = ("game_health_tick", "game_health_weekly_tick", "game_retro_tick")
NOW = 1_800_000_000.0

# 1. the server: none of the three steps runs, one log line for all of them, no alarm
R.CFG["this_machine"] = "server"
for _ in range(2):
    for n in STEPS: W.step(n, ran.append, n)
assert ran == [], ran
# 2. the daily play-log archive inside nightly_tick
assert nightly.playlog_if_due(logs.append, now=NOW, run=lambda argv: ran.append(argv) or 0) is None and ran == [], ran
skip = [l for l in logs if "#5516" in l]
assert len(skip) == 1 and len(logs) == 1, logs
assert alarms == [], alarms
# 3. no REPORT-MISSING alarm for the two reports that the factory there does not write
told = []
reg = {n: r for n, r in RG.load().items() if n in ("game_retro", "game_health_weekly")}
assert len(reg) == 2
RG.tick(NOW, {}, lambda *a: ("ok", []), "o/r", lambda *a: told.append(a), reg=reg, root=T, runs=T / "runs")
assert told == [], told
# 4. the PC: all of them run as before
R.CFG["this_machine"] = "pc"
for n in STEPS: W.step(n, ran.append, n)
assert ran == list(STEPS), ran
RG.tick(NOW, {}, lambda *a: ("ok", []), "o/r", lambda *a: told.append(a), reg=reg, root=T, runs=T / "runs")
assert len(told) == 2, told
assert nightly.playlog_if_due(logs.append, now=NOW, run=lambda argv: 0) == 0
print("ok: private jobs (#5516)")

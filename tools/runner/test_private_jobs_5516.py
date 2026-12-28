#!/usr/bin/env python3
"""#5516: on a server the factory's watchdog runs no job that reads the play log (they have their own user and timers there, tools/move/data_user.py):
one log line; #5698: while those timers are off, one alarm a day and one owner card; on the PC nothing changes. Run: python3 tools/runner/test_private_jobs_5516.py"""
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
# 3. the owner cards made on the server name the right machine, in all four places that write the paste sentence (and the hand-written seed steps)
import types
import owner_action as OA, owner_apply as AP, owner_todo as OT, script_gate as SG, owner_run as OR
R.CFG.update(this_machine="server", owner_python="/usr/bin/python3", main_checkout="/srv/game/a")
OR._py._cfg = lambda: R.CFG
sent = []
def fake_run(argv, **k):
    sent.append(argv[argv.index("--steps") + 1]); return types.SimpleNamespace(returncode=0, stdout="", stderr="")
real_run, AP.subprocess.run = AP.subprocess.run, fake_run      # one subprocess module: script_gate's too
_reg0 = OR.load_registry; OR.load_registry = lambda path=None: [dict(e, status="pending") if e["id"] in ("3381", "3385") else e for e in _reg0(path)]      # this suite tests the paste sentence, not the live status of these two
def cards(sid):
    f = next(e["file"] for e in OR.load_registry() if e["id"] == sid)
    del sent[:]
    AP._todo(f"owner script {f}"); SG._add_card("T", "needs you", f); SG._add_card("T", "needs an administrator", f)
    return sent + [OT.expand_steps([f"ONE_COMMAND:{sid}"])[0], OA.card("infra", "o/i", 1, "w", f)["steps_he"][-1]]
pc_script, other = cards("3385"), cards("3381")      # 3385 is pc_only in the registry, 3381 is not
assert len(pc_script) == len(other) == 5, (pc_script, other)
for s in pc_script:
    assert "במחשב (לא בשרת)" in s and "PowerShell" in s and "python tools/owner_run.py --only 3385" in s and "/srv/game" not in s and "/usr/bin" not in s, s
for s in other:
    assert "בטרמינל בשרת" in s and "PowerShell" not in s and "/usr/bin/python3 /srv/game/a/tools/" in s, s
w = OT.expand_steps(["להדביק ב-PowerShell וללחוץ Enter: {{PYTHON}} {{MAIN}}/tools/owner_run.py --only 3381"])[0]
assert w == "להדביק בטרמינל בשרת (לא במחשב) וללחוץ Enter: /usr/bin/python3 /srv/game/a/tools/owner_run.py --only 3381", w
R.CFG["this_machine"] = "pc"
assert all("בשרת" not in s and "PowerShell" in s for s in cards("3385") + cards("3381"))
AP.subprocess.run = real_run

R.CFG["this_machine"] = "pc"
for n in STEPS: W.step(n, ran.append, n)
assert ran == list(STEPS), ran
RG.tick(NOW, {}, lambda *a: ("ok", []), "o/r", lambda *a: told.append(a), reg=reg, root=T, runs=T / "runs")
assert len(told) == 2, told
assert nightly.playlog_if_due(logs.append, now=NOW, run=lambda argv: 0) == 0

# 5. #5698: on a server with the play-data timers off, ONE named alarm a day reaches the orchestrator; on the PC, or with the timers on, none
import private_jobs as PJ, alerts, owner_todo as OT, json
TIMERS = [f"play-data-{j}.timer" for j in ("archive", "digest", "health", "review", "weekly")]
def shown(result="success", active="inactive", ended="Thu 2026-12-24 10:01:00 UTC"): return f"Result={result}\nActiveState={active}\nExecMainExitTimestamp={ended}\n"
def units(enabled=TIMERS, health=shown()):
    def run(argv):
        if argv[:2] == ["systemctl", "is-enabled"]: return (0, "enabled\n") if argv[2] in enabled else (1, "disabled\n")
        if argv[:3] == ["systemctl", "show", "play-data-health.service"]: return 0, health
        raise AssertionError(argv)
    return run
server, pc = {"this_machine": "server"}, {"this_machine": "pc"}
sent, state = [], T / "alerts.json"
def alarm(rule, subject, text, **kw):
    return alerts.raise_alarm(rule, subject, text, path=state, now=clock[0], tell=lambda t: sent.append(t) or 0, orch_state="live", health={}, digest_h=0, **kw)
clock = [NOW]
for minutes in range(0, 24 * 60, 30):
    clock[0] = NOW + minutes * 60
    PJ.tick(server, alarm, run=units(enabled=()), now=clock[0])
assert len(sent) == 1 and "play-data" in sent[0], sent
assert json.loads(state.read_text(encoding="utf-8"))["items"].keys() == {"PLAY-JOBS-OFF|play-data"}
clock[0] = NOW + 24 * 3600 + 60
PJ.tick(server, alarm, run=units(enabled=TIMERS[:4]), now=clock[0])      # one timer off is enough, next day
assert len(sent) == 2, sent
del sent[:]
clock[0] += 48 * 3600
PJ.tick(server, alarm, run=units(), now=clock[0])
PJ.tick(pc, alarm, run=units(enabled=()), now=clock[0] + 7200)
assert sent == [], sent
assert any(n == "play_jobs_tick" for n, _ in W._tail_steps()), "the watchdog tick runs it"

# 6. #5698: the one owner card (seed list) and its done check, which reads the timers
seed = [x for x in json.loads(OT.SEED.read_text(encoding="utf-8")) if x.get("issue") == 5698]
assert len(seed) == 1 and seed[0]["check"] == "play-timers", seed
item = OT.seed_item(seed[0], "o/r")
cmd = "ssh -t -o User=root factory python3 -B ~factory/factory/a/tools/move/data_user.py --factory factory"
assert any(cmd + " --check" in s for s in item["steps_he"]), item["steps_he"]
done = lambda cfg, run: OT.run_check("play-timers", "o/r", OT.Ctx(cfg=cfg, run=run))
assert done(server, units()) is True
assert done(server, units(enabled=TIMERS[:4])) is False
assert done(server, units(health=shown("exit-code", "failed"))) is False   # a key or the Claude login is missing: the job fails (test_data_user.py)
assert done(server, units(health=shown(ended=""))) is False             # never ran yet
assert done(server, units(health=shown(active="activating"))) is False     # still running: it may yet fail
assert "--check" in item["steps_he"][1] and "nothing to change" in item["steps_he"][1], "step 2 ends with a clean check"
assert done(pc, units()) is None      # the PC cannot read the server's timers: stays open
print("ok: private jobs (#5516, #5698)")

# #6165: failed and missing daily copies share a single alarm, using only
# service status. A successful current copy and the PC are quiet.
from datetime import datetime, timezone

today = datetime(2026, 12, 26, 8, tzinfo=timezone.utc).timestamp()
clock[0] = today
sent.clear()


def saves_units(result="success", finished=None, enabled=True, active="inactive"):
    def run(argv):
        if argv == ["systemctl", "is-enabled", "play-data-saves-copy.timer"]:
            return (0, "enabled") if enabled else (1, "disabled")
        assert argv[:4] == ["systemctl", "--timestamp=unix", "show", "play-data-saves-copy.service"], argv
        stamp = f"@{int(finished)}" if finished is not None else ""
        return 0, f"Result={result}\nActiveState={active}\nExecMainExitTimestamp={stamp}\n"
    return run


from unittest.mock import patch

with patch.object(PJ.time, "clock_gettime", return_value=60):
    PJ.saves_tick(server, alarm, run=saves_units(), now=today)
assert not sent, sent
assert PJ.saves_ready(server, saves_units("exit-code", active="activating"), today) is None

with patch.object(PJ.time, "clock_gettime", return_value=100000):
    for i, system in enumerate((saves_units("exit-code", today), saves_units(),
                                saves_units(finished=today - 86400), saves_units(enabled=False))):
        clock[0] = today + i * 3600
        assert PJ.saves_ready(server, system, clock[0]) is False
        PJ.saves_tick(server, alarm, run=system, now=clock[0])
    assert sent == ["The daily private family saves copy failed or is missing."], sent
    clock[0] += 86400
    PJ.saves_tick(server, alarm, run=saves_units(finished=clock[0]), now=clock[0])
    PJ.saves_tick(pc, alarm, run=saves_units(enabled=False), now=clock[0] + 7200)
    assert len(sent) == 1, sent
    clock[0] += 3600
    PJ.saves_tick(server, alarm, run=saves_units(), now=clock[0])
    assert len(sent) == 2 and sent[1].startswith(sent[0]), sent

    seed = [x for x in json.loads(OT.SEED.read_text(encoding="utf-8")) if x.get("issue") == 6165]
    assert len(seed) == 1 and seed[0]["check"] == "saves-copy", seed
    item = OT.seed_item(seed[0], "o/r")
    assert sum("ssh -t " in line for line in item["steps_he"]) == 1
    assert all(len(line) <= 200 for line in item["steps_he"])  # console API limit
    # run_check reads the real clock: pin it, so the test passes on any date
    with patch.object(PJ.time, "time", return_value=clock[0]):
        assert OT.run_check("saves-copy", "o/r", OT.Ctx(cfg=server, run=saves_units(finished=clock[0]))) is True
    print("ok: saves copy alarm and setup card")

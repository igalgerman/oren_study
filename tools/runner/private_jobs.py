"""#5516: which machine's factory runs the jobs that read the play log. The PC (this_machine "pc", or none set) runs them as before. On any other machine
(a server, after tools/move/switch.py) they belong to the game project's own user with its own key and timers (tools/move/data_user.py): the factory there
skips them with one log line. #5698: while those timers are not on, one alarm a day goes to the orchestrator (tick, watchdog step play_jobs_tick), and
the owner's one setup card (owner_todo_seed.json) closes by ready()."""
import subprocess, sys, time
from pathlib import Path
import link

STEPS = frozenset(("game_health_tick", "game_health_weekly_tick", "game_retro_tick"))   # watchdog steps
REPORTS = frozenset(("game_retro", "game_health_weekly"))                               # their entries in reports.toml
_said = False
CHECK_S = 3600                                                                          # how often tick() asks systemd
_checked = 0.0

def machine(cfg=None):
    return str((link.load_cfg() if cfg is None else cfg).get("this_machine") or "pc")

def on_pc(cfg=None): return machine(cfg) == "pc"

def skip(cfg, log):
    """-> True when this factory does not run the play-log jobs; says so once per process."""
    global _said
    if on_pc(cfg): return False
    if not _said:
        _said = True
        log(f"play-log jobs skipped on machine {machine(cfg)} (#5516): their own user and timers run them (tools/move/data_user.py); while those are off, play_jobs_tick alarms (#5698)")
    return True

def _run(argv):
    """-> (rc, output)."""
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout

def timers_on(run=_run):
    d = str(Path(__file__).resolve().parents[1] / "move")
    if d not in sys.path: sys.path.append(d)
    import data_user      # the one list of the jobs
    return all(run(["systemctl", "is-enabled", f"play-data-{j}.timer"])[0] == 0 for j in data_user.JOBS)

def tick(cfg, alarm, run=_run, now=None):
    """#5698: on a server with a play-data timer not on, raise the alarm; `every` holds it to one a day."""
    global _checked
    now = time.time() if now is None else now
    if on_pc(cfg) or now - _checked < CHECK_S: return None
    _checked = now
    if timers_on(run): return None
    return alarm("PLAY-JOBS-OFF", "play-data", f"the play-data timers are not enabled on machine {machine(cfg)}: no game health check, daily archive, parent digest "
                 "or play review runs. Setup: the to-do card of #5698 (tools/move/data_user.py, docs/agents/two-machines.md).", every=24 * 60)

def ready(cfg=None, run=_run):
    """#5698, the card's done check: True when every timer is on AND the last hourly health job has ended and succeeded (it fails while
    a key or the Claude login is missing, data_jobs.setup_gap: the factory user cannot look into that folder itself). None on the PC, which cannot read the server's timers."""
    if on_pc(cfg): return None
    if not timers_on(run): return False
    rc, out = run(["systemctl", "show", "play-data-health.service", "-p", "Result", "-p", "ActiveState", "-p", "ExecMainExitTimestamp"])
    if rc: return None
    got = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    return got.get("Result") == "success" and got.get("ActiveState") == "inactive" and bool(got.get("ExecMainExitTimestamp"))


def saves_ready(cfg, run=_run, now=None):
    """The factory sees only systemd status and the last completion time."""
    if on_pc(cfg):
        return None
    from datetime import timedelta
    from israel_time import now_il

    if run(["systemctl", "is-enabled", "play-data-saves-copy.timer"])[0] != 0:
        return False
    rc, out = run(["systemctl", "--timestamp=unix", "show", "play-data-saves-copy.service",
                   "-p", "Result", "-p", "ActiveState", "-p", "ExecMainExitTimestamp"])
    if rc:
        return False
    status = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if status.get("ActiveState") == "activating":
        return None
    stamp = status.get("ExecMainExitTimestamp", "")
    if status.get("Result") == "success" and stamp in ("", "n/a"):
        if hasattr(time, "CLOCK_BOOTTIME") and time.clock_gettime(time.CLOCK_BOOTTIME) < 6 * 60:
            return None
    if status.get("Result") != "success":
        return False
    local = now_il(now)
    # Give the timer and service until 07:00 to finish the 06:40 copy.
    due = (local - timedelta(hours=7)).date()
    try:
        finished = int(stamp.removeprefix("@"))
    except ValueError:
        return False
    return now_il(finished).date() >= due


_saves_checked = 0.0


def saves_tick(cfg, alarm, run=_run, now=None):
    """Raise a single daily alarm for a disabled, missed or failed backup."""
    global _saves_checked
    now = time.time() if now is None else now
    if on_pc(cfg) or now - _saves_checked < CHECK_S:
        return None
    ready = saves_ready(cfg, run, now)
    if ready is None:
        return None
    _saves_checked = now
    if not ready:
        return alarm("SAVES-COPY", "family-saves", "The daily private family saves copy failed or is missing.",
                     every=24 * 60)

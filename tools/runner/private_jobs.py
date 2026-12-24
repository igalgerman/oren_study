"""#5516: which machine's factory runs the jobs that read the play log. The PC (this_machine "pc", or none set) runs them as before. On any other machine
(a server, after tools/move/switch.py) they belong to the game project's own user with its own key and timers (tools/move/data_user.py): the factory there
skips them with one log line and no alarm."""
import link

STEPS = frozenset(("game_health_tick", "game_health_weekly_tick", "game_retro_tick"))   # watchdog steps
REPORTS = frozenset(("game_retro", "game_health_weekly"))                               # their entries in reports.toml
_said = False

def machine(cfg=None):
    return str((link.load_cfg() if cfg is None else cfg).get("this_machine") or "pc")

def on_pc(cfg=None): return machine(cfg) == "pc"

def skip(cfg, log):
    """-> True when this factory does not run the play-log jobs; says so once per process."""
    global _said
    if on_pc(cfg): return False
    if not _said:
        _said = True
        log(f"play-log jobs skipped on machine {machine(cfg)} (#5516): their own user and timers run them (tools/move/data_user.py)")
    return True

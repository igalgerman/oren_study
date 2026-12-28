"""#5317: the Linux side of the two scheduled tasks (recover.py, beatcheck.py): one systemd USER service + timer per task, in ~/.config/systemd/user.
write() only puts the two files there; enable() switches the timer on; remove() switches it off and deletes our files (what the job started keeps running)."""
import os
from pathlib import Path
import localcfg, israel_time

def unit_dir(env=None):
    env = os.environ if env is None else env
    return Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"

def _q(s, command=False):
    """One quoted systemd value: % starts a specifier, and in a command $ starts a variable."""
    s = str(s).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return '"' + (s.replace("$", "$$") if command else s) + '"'

def service_text(what, python, script, path):
    """KillMode=process: the job starts the terminals and the watchdog and ends; systemd must not stop them with it.
    PATH: a user service gets a bare one, without the folders of claude and gh. TZ: the job reads Israel time (#5688)."""
    return (f"[Unit]\nDescription={what}\n\n[Service]\nType=oneshot\nKillMode=process\nEnvironment={_q('PATH=' + path)}\nEnvironment={_q('TZ=' + israel_time.ZONE)}\n"
            f"ExecStart={_q(python, True)} {_q(script, True)}\n")

def timer_text(what, when):
    return f"[Unit]\nDescription={what}\n\n[Timer]\n{when}\n\n[Install]\nWantedBy=timers.target\n"

def user_path(env, hc=None):
    """#5515: the PATH of a unit. The shell that installs may have a short one (switch.py installs over ssh), so the user's own program
    folders go in front: ~/.local/bin always (the Claude update installs there, tool_update.py), ~/bin when it is there; the folder of
    the terminal tool named in the settings (hc) goes last."""
    path = (env.get("PATH") or os.defpath).split(os.pathsep)
    home = env.get("HOME")
    mine = [f"{home}/.local/bin", *([f"{home}/bin"] if os.path.isdir(f"{home}/bin") else [])] if home else []
    hc = localcfg.load().get("hc", "") if hc is None else hc
    tail = [os.path.dirname(hc)] if os.path.isabs(hc) and os.path.isfile(hc) else []
    return os.pathsep.join(dict.fromkeys([*mine, *path, *tail]))

def write(d, unit, what, python, script, when, env=None, hc=None):
    d = Path(d); d.mkdir(parents=True, exist_ok=True)
    path = user_path(os.environ if env is None else env, hc)
    for name, text in ((f"{unit}.service", service_text(what, python, script, path)), (f"{unit}.timer", timer_text(what, when))):
        (d / name).write_text(text, encoding="utf-8", newline="\n")

def enable(run, unit, now):
    """now = the timer also runs from this moment; else from the next start of the machine. -> rc"""
    return (run(["systemctl", "--user", "daemon-reload"], timeout=60)[0]
            or run(["systemctl", "--user", "enable", *(["--now"] if now else []), f"{unit}.timer"], timeout=60)[0])

def remove(run, d, unit):
    """-> rc: not 0 when the timer was on and systemctl could not switch it off (it may run until the next start; the files are gone)."""
    d = Path(d); link = d / "timers.target.wants" / f"{unit}.timer"; was_on = link.is_symlink()
    rc = run(["systemctl", "--user", "disable", "--now", f"{unit}.timer"], timeout=60)[0]
    for p in (link, d / f"{unit}.timer", d / f"{unit}.service"): p.unlink(missing_ok=True)
    run(["systemctl", "--user", "daemon-reload"], timeout=60)
    return rc if was_on else 0

def flags(argv):
    """The switches both installers take after --install / --remove."""
    return dict(write_only="--write-only" in argv, remove="--remove" in argv)

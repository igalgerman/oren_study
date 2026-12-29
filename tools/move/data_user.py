#!/usr/bin/env python3
"""#5516 (server move): the game project's own user for the play log, apart from the software factory. It has its own folder, its own read key, its own copy
of the code and its own timers; the factory user, the roles and the workers cannot read any of it. Only its jobs (tools/move/data_jobs.py) read the play log.

On the server, from the factory's checkout:
    sudo python3 tools/move/data_user.py --check      dry run: changes nothing, prints what a run would do and what is missing
    sudo python3 tools/move/data_user.py              does it; a second run prints `nothing to change`
    sudo python3 tools/move/data_user.py --update     also moves its copy of the code to the newest main (with --check: only says from which version to which)
Its copy of the code never updates by itself (#5980): the jobs run the version the last run of this command left there.
The normal setup prints what only the owner can put in. The owner's --saves-copy option runs the existing hidden Cloudflare read-token prompt
as play-data and starts the first backup.
Test with fakes: tools/move/test_data_user.py"""
import argparse, os, re, stat, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import playlog
import saves_copy

USER = saves_copy.USER
FACTORY_RULES = {"(codex) NOPASSWD: ALL": "codex", "(agy) NOPASSWD: ALL": "agy"}
HOME = f"/home/{USER}"
CODE = f"{HOME}/code"                       # its own clone, moved only by --update: the factory user cannot change what runs with the data
PRIVATE = f"{HOME}/private"                 # the private data folder of tools/playlog.py for that user (its OREN_HOME)
KEY = f"{PRIVATE}/read.env"                 # one line: LOG_READ_KEY=...
PARENT = f"{PRIVATE}/diag.key"              # the parent key: only it can write the health page (tools/game_health.put_page)
ROOT = Path(__file__).resolve().parents[2]
UNITS = "/etc/systemd/system"
JOBS = {"archive": "*-*-* 06:10 Asia/Jerusalem", "digest": "*-*-* 06:25 Asia/Jerusalem", "health": "hourly",
        "review": "*-*-* 23:30 Asia/Jerusalem", "weekly": "Sun *-*-* 20:30 Asia/Jerusalem"}

def service(job):
    if job == "saves-copy":
        return f"""# written by tools/move/data_user.py
[Unit]
Description=Daily private family saves copy
Wants=network-online.target
After=network-online.target
StartLimitIntervalSec=15min
StartLimitBurst=3

[Service]
Type=oneshot
User={USER}
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
TimeoutStartSec=180
Restart=on-failure
RestartSec=45s
ExecStart=/usr/bin/python3 -B {CODE}/tools/saves_copy.py
"""
    return f"""# written by tools/move/data_user.py
[Unit]
Description=Play-data job {job}

[Service]
Type=oneshot
User={USER}
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
TimeoutStartSec=3900
Environment=TZ=Asia/Jerusalem OREN_HOME={PRIVATE} PATH={HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin
EnvironmentFile=-{KEY}
ExecStart=/usr/bin/python3 {CODE}/tools/move/data_jobs.py {job}
"""

def timer(job, when):
    # Recheck the private file after a reboot, which resets systemd's service status.
    boot_check = "\nOnBootSec=2min" if job == "saves-copy" else ""
    return f"""# written by tools/move/data_user.py
[Unit]
Description=Play-data job {job}

[Timer]
OnCalendar={when}
Persistent=true{boot_check}

[Install]
WantedBy=timers.target
"""

def _run(argv):
    """-> (rc, output)."""
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout + p.stderr

class Failed(Exception): pass

class Setup:
    def __init__(self, factory, check, run, root, url, update=False):
        self.factory, self.check, self._run, self.root, self.url, self.update, self.changed = factory, check, run, Path(root), url, update, 0

    def at(self, path): return self.root / path.lstrip("/")

    def ok(self, argv):
        rc, out = self._run(argv)
        if rc != 0: raise Failed(" ".join(argv) + "".join(f"\n  {l}" for l in out.strip().splitlines()[-3:]))
        return out

    def do(self, what, *cmds):
        if not self.check:
            for c in cmds: self.ok(c)
        self.changed += 1; print(("WOULD " if self.check else "CHANGED ") + what)

    def closed(self):
        """Refuse, before any change, when the factory user could read the data anyway."""
        if self.factory in (USER, "root"): raise Failed(f"the factory must not run as {self.factory}. Nothing changed.")
        def look(user, allowed_rules=()):
            """Check groups and passwordless sudo rules, then return the accepted rules."""
            bad = [g for g in self.ok(["id", "-nG", user]).split() if g in (USER, "root", "disk", "docker", "lxd")]
            if bad: raise Failed(f"{user} is in the group {bad[0]}, which can read the play-log folder: take it out (sudo gpasswd -d {user} {bad[0]}). Nothing changed.")
            rules = [line.strip() for line in self._run(["sudo", "-n", "-l", "-U", user])[1].splitlines() if "NOPASSWD" in line]
            for rule in rules:
                if rule not in allowed_rules:
                    raise Failed(f"{user} may use sudo without a password, so it can read everything: remove the rule {rule!r} in /etc/sudoers. Nothing changed.")
            return rules
        for rule in look(self.factory, FACTORY_RULES):
            look(FACTORY_RULES[rule])

    def folder(self, path):
        p = self.at(path)
        if p.is_dir() and stat.S_IMODE(p.stat().st_mode) == 0o700: return
        self.do(f"folder {path}: only {USER} can open it", ["install", "-d", "-o", USER, "-g", USER, "-m", "0700", path])

    def code(self):
        if not self.at(f"{CODE}/.git").exists(): return self.do(f"its own copy of the code from {self.url}", ["runuser", "-u", USER, "--", "git", "clone", "-q", self.url, CODE])
        if not self.update: return
        git = ["runuser", "-u", USER, "--", "git", "-C", CODE]
        new = self.ok([*git, "ls-remote", self.url, "refs/heads/main"]).split()
        if not new or not re.fullmatch(r"[0-9a-f]{40}", new[0]): raise Failed("the newest version of the code was not found. The code was not changed.")
        old = self.ok([*git, "rev-parse", "HEAD"]).strip()
        if old != new[0]: self.do(f"code {old[:10]} -> {new[0][:10]}", [*git, "fetch", "-q", self.url, "refs/heads/main"], [*git, "checkout", "-q", "--detach", new[0]])

    def unit(self, name, text):
        p = self.at(f"{UNITS}/{name}")
        if p.exists() and p.read_text(encoding="utf-8") == text: return False
        if not self.check: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); p.chmod(0o644)
        self.do(f"unit {name}"); return True

    def apply(self):
        self.closed()
        if not re.fullmatch(r"https://[^@\s]+", self.url): raise Failed("the code address must be a plain https:// address with no login in it. Nothing changed.")
        if self._run(["id", "-nG", USER])[0] != 0: self.do(f"user {USER}", ["useradd", "--system", "--create-home", "--home-dir", HOME, "--shell", "/usr/sbin/nologin", USER])
        self.folder(HOME); self.folder(PRIVATE)
        self.code()
        jobs = {**JOBS, "saves-copy": saves_copy.CALENDAR}
        written = [self.unit(f"play-data-{j}.{kind}", text) for j, when in jobs.items() for kind, text in (("service", service(j)), ("timer", timer(j, when)))]
        if any(written) and not self.check: self.ok(["systemctl", "daemon-reload"])
        for j in jobs:
            name = f"play-data-{j}.timer"
            if self._run(["systemctl", "is-enabled", name])[0] != 0: self.do(f"timer {name} on", ["systemctl", "enable", "--now", name])

    def close_key(self, path, name):
        key = self.at(path)
        if stat.S_IMODE(key.stat().st_mode) == 0o600: return
        if not self.check: key.chmod(0o600)
        self.do(f"the {name} key: only {USER} can read it", ["chown", f"{USER}:{USER}", path])

    def missing(self):
        """What is not ready and only a person can put in. -> the lines."""
        out, key = [], self.at(KEY)
        if not key.is_file():
            out.append(f"MISSING the read key: run `sudo -u {USER} sh -c 'umask 077; cat > {KEY}'`, type LOG_READ_KEY=<the read key>, press Enter, then Ctrl-D")
        else: self.close_key(KEY, "read")
        if not self.at(PARENT).is_file():      # #5698
            out.append(f"MISSING the parent key (the game health page on the site): run `sudo -u {USER} sh -c 'umask 077; cat > {PARENT}'`, type the parent key, press Enter, then Ctrl-D")
        else: self.close_key(PARENT, "parent")
        if self._run(["runuser", "-u", USER, "--", "sh", "-c", "command -v claude"])[0] != 0:
            out.append(f"MISSING claude for {USER} (the review jobs): install it where every user finds it (/usr/local/bin)")
        if not self.at(f"{HOME}/.claude/.credentials.json").is_file():
            out.append(f"MISSING the Claude login of {USER} (the review jobs): run `sudo -u {USER} -H claude` and log in")
        for f, held in ((f"/home/{self.factory}/{playlog.HOME.name}/diag.key", lambda t: True), (str(ROOT / ".env"), lambda t: "LOG_READ_KEY" in t)):
            p = self.at(f)
            if p.is_file() and held(p.read_text(encoding="utf-8", errors="replace")): out.append(f"MISSING closed key: the factory must not hold the play-log key, remove it from {f}")
        return out

def address(run):
    """The https address of this checkout's origin."""
    rc, out = run(["git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), "remote", "get-url", "origin"])
    return re.sub(r"^(?:ssh://)?git@([^:/]+)[:/]", r"https://\1/", out.strip()) if rc == 0 else ""

def main(argv, run=_run, root="/", euid=None, url=None, interactive=subprocess.call):
    ap = argparse.ArgumentParser(prog="data_user.py", allow_abbrev=False, description="the play log's own user on a server")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--update", action="store_true", help="move the jobs' copy of the code to the newest main")
    ap.add_argument("--saves-copy", action="store_true", help="set up the timers and prompt for the family backup's D1 read token")
    ap.add_argument("--factory", default=os.environ.get("SUDO_USER"), help="the factory user (default: who ran sudo)")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if (os.geteuid() if euid is None else euid) != 0: print("run it with sudo (also --check: it reads closed folders)"); return 1
    if not a.factory or not re.fullmatch(r"[a-z_][a-z0-9_-]*", a.factory): print("which user is the factory? run with sudo from that user, or add --factory NAME"); return 1
    s = Setup(a.factory, a.check, run, root, address(run) if url is None else url, a.update)
    try:
        s.apply()
        if a.saves_copy:
            if a.check:
                print("CHECK: would run the private read-token setup and start the family saves copy.")
                return int(bool(s.changed))
            command = ["runuser", "-u", USER, "--", "env", f"OREN_HOME={PRIVATE}", "/usr/bin/python3", "-B",
                       f"{CODE}/tools/owner_scripts/2635_cf_read_token.py"]
            if interactive(command) != 0:
                return 1
            s.ok(["systemctl", "reset-failed", "play-data-saves-copy.service"])
            s.ok(["systemctl", "start", "play-data-saves-copy.service"])
            print("Family saves copy complete.")
            return 0
        missing = s.missing()
    except Failed as e: print(f"FAILED {e}"); return 1
    if not s.changed: print("nothing to change")
    for line in missing: print(line)
    return 1 if missing or (a.check and s.changed) else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Owner script (#6183): set up Google's Antigravity CLI (`agy`) on the server, under its own user, and log it in (docs/agents/antigravity.md).
Run it as root, from the PC (PowerShell):  ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/6183_agy_server.py
It makes: the user `agy` (closed home, in no shared or admin group), the program in /opt/agy/<version> (the maker's release, checksum checked), the sudo
rule factory -> agy, and AI credit overages off. Then it shows one address: open it in your browser, sign in with the Google account of the plan
and paste the code here. agy.json goes into the factory user's private data folder only after the launcher's `check` says PASS.
#6184 Last it writes agy's rules, its hook and its settings and locks them: they and the folders around them belong to root, so the agy user cannot change them
(tools/runner/agy_safety.py; the files that were there are kept as <name>.before-lock).
#6185 Between the two it makes the folder of agy's task runs, /srv/agy-work (outside agy's home, closed to other users), and names it in agy.json
(the agy.json from before is kept beside it as agy.json.before-work-<time>, its path is printed).
No task runs on agy because of this: [providers.agy] stays off. It stores no password. A second run does only what is missing (a lost login too).
Test with fakes: tools/test_owner_script_6183.py
  --check   dry run: changes nothing, prints what a run would do and, once set up, whether the login is good and AI credit overages are off
  --undo    logs agy out, takes back the lock, the sudo rule and the settings, puts the folder of the runs aside; the user and the program stay
Any other flag stops with exit code 2 before any change."""
import argparse, json, os, stat, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (ROOT / "tools" / "setup", ROOT / "tools" / "runner"): sys.path.insert(0, str(p))

FACTORY, AGY, BIN = "factory", "agy", "/opt/agy"
WORK = "/srv/agy-work"
SUDOERS = "etc/sudoers.d/factory-agy"
RULE = f"{FACTORY} ALL=({AGY}) NOPASSWD: ALL\n"
STATE = "etc/factory-agy-setup.json"
ONE = f"ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/{Path(__file__).name}"

PROFILE_PATH = "etc/apparmor.d/factory-agy"
PROFILE_BACKUP = "etc/factory-agy.apparmor.before"
PROFILE = """abi <abi/4.0>,
include <tunables/global>

profile factory-agy /opt/agy/*/agy flags=(unconfined) {
  userns,
  include if exists <local/factory-agy>
}
"""

class Failed(Exception): pass

def _run(argv, show=False):
    """-> (rc, output). show = the program talks to the terminal itself (the login's address, the pasted code)."""
    how = {} if show else {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    try: p = subprocess.run(argv, timeout=1200, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **how)
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, (p.stdout or b"").decode("utf-8", "replace")

def _web(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "factory-setup"}), timeout=600) as r: return r.read()
    except OSError: return None

class Setup:
    def __init__(self, check, run, root, get): self.check, self.run, self.root, self.get, self.changed, self.exe = check, run, Path(root), get, 0, ""

    def path(self, p): return self.root / str(p).lstrip("/")

    def ok(self, *argv):
        rc, out = self.run([str(a) for a in argv], False)
        if rc != 0: raise Failed(" ".join(map(str, argv)) + "".join(f"\n  {l}" for l in out.strip().splitlines()[-5:]))
        return out

    def say(self, what): self.changed += 1; print(("WOULD " if self.check else "CHANGED ") + what, flush=True)

    def note(self, key, value=True):
        """value None = the key goes."""
        f = self.path(STATE); f.parent.mkdir(parents=True, exist_ok=True); part = f.with_name(f.name + ".part")
        part.write_text(json.dumps({k: v for k, v in {**self.state(), key: value}.items() if v is not None}, indent=1), encoding="utf-8"); os.chmod(part, 0o644)      # the factory user reads "done" (owner_todo)
        os.replace(part, f)

    def state(self):
        try: return json.loads(self.path(STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}

    def home(self, name):
        rc, out = self.run(["getent", "passwd", name], False)
        return out.strip().split(":")[5] if rc == 0 else None

    def settings_file(self):
        import agy_launch, scrub
        return self.path(self.home(FACTORY)) / scrub.HOME.name / agy_launch.SETTINGS

    def launcher(self, mode, settings, show=False):
        """agy_launch.py as the factory's user (it goes on to the agy user by the sudo rule)."""
        return self.run(["runuser", "-u", FACTORY, "--", "env", f"HOME={self.home(FACTORY)}", f"AGY_SETTINGS={settings}", sys.executable, "-B",
                         str(ROOT / "tools" / "runner" / "agy_launch.py"), mode], show)

    def look(self):
        """Read only, before any change."""
        import server_users
        if not self.home(FACTORY): raise Failed("this machine has no factory user: set the server up first (docs/setup.md). Nothing changed.")
        f = self.path(SUDOERS)
        if f.exists() and not (f.is_file() and f.read_text(encoding="utf-8") == RULE): raise Failed(f"/{SUDOERS} is there with other content. Nothing changed.")
        if self.home(AGY):
            more = set(self.ok("id", "-nG", AGY).split()) & (server_users.ADMIN | {server_users.SHARED, FACTORY})
            if more: raise Failed(f"the user {AGY} is in the group {', '.join(sorted(more))}: take it out first. Nothing changed.")
        real = self.settings_file()
        if real.is_file():
            try: self.exe = str(json.loads(real.read_text(encoding="utf-8"))["agy"])
            except (ValueError, KeyError, TypeError): raise Failed(f"{real} is not readable as settings. Nothing changed.")

    def user(self):
        if self.home(AGY): return
        self.say(f"the user {AGY}, its home closed to other users")
        if not self.check: self.ok("useradd", "-m", "-s", "/bin/bash", AGY); self.ok("chmod", "750", self.path(self.home(AGY)))

    def program(self):
        import agy_launch as A
        done = [self.exe] if self.exe else [f"{BIN}/{d.name}/agy" for d in sorted(self.path(BIN).glob("*.*.*"), key=lambda d: d.stat().st_mtime, reverse=True)]
        self.exe = next((e for e in done if self.path(e).is_file()), "")
        if self.exe: return
        self.say(f"the latest agy program in {BIN}/<version>")
        if self.check: return
        rel = A.release(self.get, os.uname().machine)
        if not rel: raise Failed("the list of agy releases is not readable")
        try: data = A.fetch(self.get, rel)
        except A.Refused as e: raise Failed(str(e))
        self.ok("install", "-d", "-o", FACTORY, "-g", FACTORY, "-m", "755", self.path(BIN))
        exe = A.save(data, self.path(BIN), rel["version"])
        self.ok("chown", "-R", f"{FACTORY}:{FACTORY}", exe.parent)
        self.exe = f"{BIN}/{rel['version']}/agy"

    def sudo_rule(self):
        f = self.path(SUDOERS)
        if f.is_file(): return
        self.say(f"the sudo rule: {FACTORY} may start programs as {AGY}")
        if self.check: return
        tmp = self.path("etc/factory-agy.sudoers.part"); tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(RULE, encoding="utf-8"); os.chmod(tmp, 0o440)
        try: self.ok("visudo", "-cf", tmp)
        except Failed: tmp.unlink(); raise
        f.parent.mkdir(parents=True, exist_ok=True); os.replace(tmp, f); self.note("sudoers")

    def settings(self):
        real = self.settings_file(); have = real.is_file() and json.loads(real.read_text(encoding="utf-8"))["agy"] == self.exe
        if have:
            rc, out = self.launcher("check", real); print(out.strip())
            if rc == 0: return
            if rc == 3: raise Failed("an agy run is going: run the same command again later")
        self.say("AI credit overages off, log in to Antigravity, and only when the launcher's check says PASS write agy.json in the private data folder")
        if self.check: return
        use = real
        if not have:
            use = real.with_name("agy.json.new")
            if not real.parent.is_dir(): self.ok("install", "-d", "-o", FACTORY, "-g", FACTORY, "-m", "700", real.parent)
            use.write_text(json.dumps({"user": AGY, "agy": self.exe}, indent=1), encoding="utf-8"); os.chmod(use, 0o600)
            self.ok("chown", f"{FACTORY}:{FACTORY}", use)
        rc, out = self.launcher("credits-off", use)
        if rc != 0: raise Failed("AI credit overages could not be set to off: " + out.strip())
        if self.launcher("status", use)[0] != 0:      # 0 only when the login is on disk too: `agy login --status` alone can say yes on an empty home
            print("\nSign in to Antigravity now: open the address below in your browser, sign in, and paste the code here.\n", flush=True)
            if self.launcher("login", use, True)[0] != 0: raise Failed("the Antigravity login did not finish: run the same command again")
        rc, out = self.launcher("check", use); print(out.strip())
        if rc != 0: raise Failed("the launcher's check says FAIL" + ("" if have else ": agy stays off"))
        if not have: os.replace(use, real)
        self.note("settings")

    def work(self):
        """#6185 the folder every task run of agy works in: the factory's, open to agy's group and to nobody else, outside agy's home (where its login is)."""
        real, d = self.settings_file(), self.path(WORK)
        cfg = json.loads(real.read_text(encoding="utf-8")) if real.is_file() else {}
        if d.is_symlink(): raise Failed(f"{WORK} is a link: look at it first")
        if cfg.get("work") == WORK and d.is_dir() and self.state().get("work"): return
        self.say(f"the folder of agy's task runs, {WORK}, named in agy.json")
        if self.check: return
        if real.is_file():      # the backup comes before any change of this step; a new name each time, so an older backup is never written over
            keep = real.with_name(f"{real.name}.before-work-{int(time.time())}")
            with os.fdopen(os.open(keep, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as h: h.write(real.read_bytes())
            self.ok("chown", f"{FACTORY}:{FACTORY}", keep); print(f"Backup of the settings: {keep}", flush=True)
        if not d.parent.is_dir(): self.ok("install", "-d", "-m", "755", d.parent)
        self.ok("install", "-d", "-o", FACTORY, "-g", AGY, "-m", "2770", d)
        part = real.with_name("agy.json.part"); part.unlink(missing_ok=True)
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as h: h.write(json.dumps({**cfg, "work": WORK}, indent=1))
        self.ok("chown", f"{FACTORY}:{FACTORY}", part); os.replace(part, real); self.note("work")

    def owned(self, who, p):
        """root changes the owner of the thing itself, never of what a link points to; after that only root can swap it."""
        self.ok("chown", "-h", who, p)
        if p.is_symlink(): raise Failed(f"{p} is a link: nothing is written through it. Look at it first")

    def is_locked(self, home):
        import agy_safety as G
        def same(p, text):
            try: return not p.is_symlink() and p.read_text(encoding="utf-8") == text
            except (OSError, ValueError): return False
        return all(same(home / p, t) for p, t in G.files(str(self.home(AGY)), str(Path(self.exe).parents[1])).items()) and all((home / d).stat().st_mode & stat.S_ISVTX for d in G.DIRS)

    def lock_files(self, home):
        """#6184 outermost folder first: root's, with the sticky bit, so the agy user can add files (its login, its log) but not replace or move root's.
        Before the first change `locking` notes which of the files were there, so a run stopped anywhere in here can be taken back."""
        import agy_safety as G
        if self.state().get("locking") is None: self.note("locking", [p for p in G.files("", "") if os.path.lexists(home / p)])
        had = self.state()["locking"]
        for d in (home / x for x in G.DIRS):
            if not d.exists() and not d.is_symlink(): d.mkdir()
            self.owned(f"root:{AGY}", d); os.chmod(d, 0o1770)
        for p, text in G.files(str(self.home(AGY)), str(Path(self.exe).parents[1])).items():
            f = home / p; keep, part = f.with_name(f.name + ".before-lock"), f.with_name(f.name + ".part")
            if p in had and os.path.lexists(f) and not os.path.lexists(keep): os.replace(f, keep)      # the agy user's own, not an older lock's
            part.unlink(missing_ok=True)
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640), "w", encoding="utf-8") as h: h.write(text)
            self.owned(f"root:{AGY}", part); os.chmod(part, 0o640); os.replace(part, f)

    def unlock_files(self, home):
        """Also after a lock that stopped halfway. First root takes each folder (never through a link), so nothing is swapped while the files are put back."""
        import agy_safety as G
        had, mine = self.state().get("locking") or [], []
        for d in G.DIRS:
            q = home / d
            if (d and q.parent not in mine) or not os.path.lexists(q): continue
            self.ok("chown", "-h", f"root:{AGY}", q)
            if q.is_symlink(): self.ok("chown", "-h", f"{AGY}:{AGY}", q); continue
            if q.is_dir(): os.chmod(q, 0o1770); mine.append(q)
        for p in G.files("", ""):
            f = home / p
            if f.parent not in mine: continue
            keep = f.with_name(f.name + ".before-lock"); f.with_name(f.name + ".part").unlink(missing_ok=True)
            if os.path.lexists(keep): self.ok("chown", "-h", f"{AGY}:{AGY}", keep); os.replace(keep, f)
            elif p not in had: f.unlink(missing_ok=True)      # in `had` with nothing kept = the lock did not reach it: it is still the agy user's own
        for q in reversed(mine): os.chmod(q, 0o750); self.ok("chown", "-h", f"{AGY}:{AGY}", q)
        self.note("locked", None); self.note("locking", None)

    def lock(self):
        home = self.home(AGY) and self.path(self.home(AGY))
        if self.state().get("locked") and self.is_locked(home): return
        self.say("agy's rules, hook and settings, locked: they belong to root, the agy user cannot change them")
        if self.check: return
        self.lock_files(home)
        rc, out = self.launcher("check", self.settings_file())
        if rc != 0: self.unlock_files(home); raise Failed("agy does not work with the locked files, so they are taken back: " + out.strip())
        self.note("locked")

    def apparmor(self):
        profile, backup = self.path(PROFILE_PATH), self.path(PROFILE_BACKUP)
        if not profile.parent.is_dir():
            return
        if profile.is_symlink() or backup.is_symlink():
            raise Failed("the agy AppArmor profile or backup is a symlink")
        state = self.state()
        same = profile.is_file() and profile.read_text(encoding="utf-8") == PROFILE
        if same and state.get("apparmor_loaded"):
            return
        self.say("the AppArmor user namespace profile for /opt/agy/*/agy")
        if self.check:
            return
        if backup.exists() and not state.get("apparmor_had_profile"):
            raise Failed("an untracked agy AppArmor backup already exists")
        part = self.path("etc/factory-agy.apparmor.part")
        with part.open("x", encoding="utf-8") as f:
            f.write(PROFILE)
        try:
            self.ok("apparmor_parser", "-Q", part)
            if "apparmor_had_profile" not in state:
                self.note("apparmor_had_profile", profile.exists())
            if self.state()["apparmor_had_profile"] and not backup.exists():
                os.replace(profile, backup)
            os.replace(part, profile)
            self.ok("apparmor_parser", "-r", profile)
            self.note("apparmor_loaded")
        finally:
            part.unlink(missing_ok=True)

    def undo_apparmor(self):
        state = self.state()
        if "apparmor_had_profile" not in state:
            return
        profile, backup = self.path(PROFILE_PATH), self.path(PROFILE_BACKUP)
        if profile.is_symlink() or backup.is_symlink():
            raise Failed("the agy AppArmor profile or backup is a symlink")
        if profile.exists() and profile.read_text(encoding="utf-8") == PROFILE:
            if state.get("apparmor_loaded"):
                self.ok("apparmor_parser", "-R", profile)
                self.note("apparmor_loaded", None)
            profile.unlink()
        elif profile.exists() and (backup.exists() or not state["apparmor_had_profile"]):
            raise Failed("the agy AppArmor profile changed after setup")
        if backup.exists():
            self.ok("apparmor_parser", "-r", backup)
            os.replace(backup, profile)
        self.note("apparmor_had_profile", None)

    def apply(self):
        self.look(); self.user(); self.program(); self.sudo_rule(); self.settings(); self.work(); self.lock(); self.apparmor()
        if not self.check and not self.state().get("done"): self.note("done")

    def undo(self):
        if not self.state(): print("This script made nothing here. Nothing changed."); return
        real = self.settings_file(); new = real.with_name("agy.json.new")      # new = a run that stopped before its check passed, maybe after the login
        use = next((f for f in (real, new) if f.is_file()), None)
        if use:
            out = self.launcher("logout", use)[0] == 0
            print("agy is logged out." if out else "agy could NOT be logged out: its login stays in the closed home of its user.")
        if (self.state().get("locked") or self.state().get("locking") is not None) and self.home(AGY): self.unlock_files(self.path(self.home(AGY))); print("The lock is taken back: agy's rule files are as they were before.")
        if real.is_file(): os.replace(real, real.with_name("agy.json.off")); print(f"Settings put aside: {real}.off (agy is off)")
        if new.is_file(): new.unlink(); print("The settings of the unfinished run are removed.")
        if self.path(SUDOERS).is_file() and self.path(SUDOERS).read_text(encoding="utf-8") == RULE: self.path(SUDOERS).unlink(); print("The sudo rule is removed.")
        if self.state().get("work") and self.path(WORK).is_dir():
            old = self.path(f"{WORK}.old-{int(time.time())}"); os.replace(self.path(WORK), old); print(f"The folder of the runs is put aside: {old}")
        self.undo_apparmor()
        self.path(STATE).unlink()
        print("Undone. The user agy and the program stay.")

def main(argv, run=_run, root="/", euid=None, get=_web):
    ap = argparse.ArgumentParser(prog=Path(__file__).name, allow_abbrev=False, description="set up the Antigravity CLI on the server")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="log out, take back the lock, the sudo rule and the settings")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if (getattr(os, "geteuid", lambda: -1)() if euid is None else euid) != 0:
        print(f"This needs root on the server. On the PC, in PowerShell: {ONE}")
        print("Nothing changed."); return 0 if a.check else 1
    s = Setup(a.check, run, root, get)
    try: s.undo() if a.undo else s.apply()
    except (Failed, OSError) as e: print(f"FAILED {e}\nIt stopped here. Run the same command again after the fix, or add --undo."); return 1
    if a.undo: return 0
    if not s.changed: print("Already done: agy is set up on this server.")
    elif a.check: print("CHECK only: nothing changed.")
    else: print("ALL PASSED. Undo: add --undo to the same command.")
    return 0

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100, #4113
    except ModuleNotFoundError: pass
    sys.exit(main(sys.argv[1:]))

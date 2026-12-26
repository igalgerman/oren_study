#!/usr/bin/env python3
"""Owner script (#5755, part of #5676; the browser and the reviewer and tester roles: #6174): set up the Codex user on the server, so Codex runs there as it did on the PC (docs/agents/codex.md, "On Linux").
Run ONCE, as root, from the PC (PowerShell):  ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/5755_codex_server.py
It makes: the user `codex` and the group `factory-codex` (tools/setup/server_users.py), bubblewrap and its AppArmor profile, the work folder
/srv/codex-work, the Codex program and its code-mode host in /opt/codex/<version> (#5997), the sudo rule factory -> codex, and codex.json in the factory user's private data folder. It shows one login address and code:
open it in your browser and sign in with the Codex account. The settings file goes into place only after the launcher's `check` says PASS; then
Playwright and its Chromium in /opt/codex-browser (#6174: a tester run plays the game), the workers and reviewers go to the provider router (Claude +
Codex: owner script 5061), the testers too when the launcher's `tools` says PASS, and the factory is restarted once if it lacks the new group.
It stores no key and no password. A second run does only what is missing. Test with fakes: tools/test_owner_script_5755.py
  --check   dry run: changes nothing, prints what a run would do (needs root to look; without root it only says so)
  --undo    takes back the sudo rule, the settings and the router switch; the work folder is renamed aside; the users and programs stay
Any other flag stops with exit code 2 before any change."""
import argparse, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (ROOT / "tools" / "setup", ROOT / "tools" / "runner"): sys.path.insert(0, str(p))

FACTORY, CODEX, SHARED = "factory", "codex", "factory-codex"
WORK, BIN = "/srv/codex-work", "/opt/codex"
PAIR = ("codex-code-mode-host", "codex")      # #5997: one release, one folder; Codex starts the host from its own folder
SUDOERS = "etc/sudoers.d/factory-codex"
RULE = f"{FACTORY} ALL=({CODEX}) NOPASSWD: ALL\n"
STATE = "etc/factory-codex-setup.json"
PROFILE = "etc/apparmor.d/bwrap-userns-restrict"
EXTRA = "usr/share/apparmor/extra-profiles/bwrap-userns-restrict"
OWN_PROFILE = ("abi <abi/4.0>,\ninclude <tunables/global>\nprofile bwrap /usr/bin/bwrap flags=(unconfined) {\n  userns,\n"
               "  include if exists <local/bwrap>\n}\n")
PLAYWRIGHT = "1.63.0"
ONE = f"ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/{Path(__file__).name}"

class Failed(Exception): pass

def private():
    """The name of the private data folder in a user's home (tools/runner/scrub.py, the one definition)."""
    import scrub
    return scrub.HOME.name

def _run(argv, show=False):
    """-> (rc, output). show = the program talks to the terminal itself (the login's address and code)."""
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=None if show else subprocess.PIPE, stderr=None if show else subprocess.STDOUT,
                            timeout=1200, env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, (p.stdout or b"").decode("utf-8", "replace")

def _web(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "factory-setup"}), timeout=600) as r: return r.read()

def fetch(version, machine, get=_web):
    """-> (version, {name: program}): Codex and its host of that release (None = the latest), from its maker's release page."""
    import tool_update as TU
    try:
        if not version: version = json.loads(get("https://api.github.com/repos/openai/codex/releases/latest"))["tag_name"].removeprefix("rust-v")
        got = {}
        for name, asset in zip(PAIR, (TU.HOST_ASSET, TU.LINUX_ASSET)):
            got[name] = TU.unpack(get(TU.DOWNLOADS.format(v=version) + asset.format(arch=TU.LINUX_ARCH[machine])), True, name)
            if not got[name]: raise Failed(f"the downloaded release holds no {name}")
        return version, got
    except (OSError, ValueError, KeyError) as e: raise Failed(f"the Codex download failed ({type(e).__name__}: {e})")

class Setup:
    def __init__(self, check, run, root, get):
        self.check, self.run, self.root, self.get, self.changed = check, run, Path(root), get, 0
        self.exe = ""      # the Codex program the settings name (program() sets it)
        self.tester = False      # #6174: git, Node, the browser and the preview site work as the Codex user (browser() sets it)

    def path(self, p): return self.root / str(p).lstrip("/")

    def ok(self, argv, show=False):
        rc, out = self.run(argv, show)
        if rc != 0: raise Failed(" ".join(map(str, argv)) + "".join(f"\n  {l}" for l in out.strip().splitlines()[-5:]))
        return out

    def say(self, what):
        self.changed += 1; print(("WOULD " if self.check else "CHANGED ") + what, flush=True)

    def state(self):
        try: return json.loads(self.path(STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}

    def note(self, key, value=True):
        self.path(STATE).parent.mkdir(parents=True, exist_ok=True)
        self.path(STATE).write_text(json.dumps({**self.state(), key: value}, indent=1), encoding="utf-8")
        os.chmod(self.path(STATE), 0o644)      # the factory user reads "done" (owner_todo check)

    def user(self, name):
        """-> (uid, home) or None."""
        rc, out = self.run(["getent", "passwd", name], False)
        if rc != 0: return None
        f = out.strip().split(":")
        return f[2], f[5]

    def as_factory(self, argv, env=(), show=False):
        """Run as the factory's user; runuser reads its groups fresh, so the new shared group counts at once."""
        return self.run(["runuser", "-u", FACTORY, "--", "env", f"HOME={self.user(FACTORY)[1]}", *env, *argv], show)

    def users(self):
        import server_users
        if server_users.main(["--check"] if self.check else [], run=lambda argv: self.run(argv, False), root=self.root, euid=0) != 0:
            raise Failed("the step that makes the users (tools/setup/server_users.py) failed: see its lines above")

    def bubblewrap(self):
        need = [p for p in ("bubblewrap", "apparmor-profiles") if "install ok installed" not in self.run(["dpkg-query", "-W", "-f=${Status}", p], False)[1]]
        if need:
            self.say("install " + " ".join(need))
            if not self.check: self.ok(["apt-get", "update"]); self.ok(["apt-get", "install", "-y", *need])
        dst = self.path(PROFILE)
        if dst.exists() or not dst.parent.is_dir(): return
        self.say("the AppArmor profile that lets bubblewrap make its sandbox")
        if self.check: return
        src = self.path(EXTRA)
        dst.write_text(src.read_text(encoding="utf-8") if src.is_file() else OWN_PROFILE, encoding="utf-8")
        try: self.ok(["apparmor_parser", "-r", str(dst)])
        except Failed: dst.unlink(); raise
        self.note("profile")

    def work(self):
        for p, owner, mode in ((WORK, SHARED, "2770"), (WORK + "/ws", SHARED, "2770"), (BIN, FACTORY, "755")):
            if self.path(p).is_dir(): continue
            self.say(f"the folder {p}")
            if not self.check:
                self.ok(["install", "-d", "-o", FACTORY, "-g", owner, "-m", mode, str(self.path(p))]); self.note("work")

    def version(self):
        """The version the factory's own npm Codex has (the two stay the same), else None = the latest."""
        home = (self.user(FACTORY) or (None, "/home/factory"))[1]
        try: return json.loads((self.path(home) / ".local/lib/node_modules/@openai/codex/package.json").read_text(encoding="utf-8"))["version"].split("-")[0]
        except (OSError, ValueError, KeyError): return None

    def settings_file(self):
        return self.path((self.user(FACTORY) or (None, "/home/factory"))[1]) / private() / "codex.json"

    def have(self):
        """The settings in place ({} = none yet)."""
        f = self.settings_file()
        if not f.is_file(): return {}
        try: return dict(json.loads(f.read_text(encoding="utf-8-sig")))
        except (ValueError, TypeError): raise Failed(f"{f} is not readable as settings: not touched")

    def whole(self, exe): return all(self.path(exe).with_name(n).is_file() for n in PAIR)

    def program(self):
        """#5997 Codex and its host, in the folder of their version. A program without its host (an older install) gets the pair of its own version."""
        cur = str(self.have().get("codex") or "")
        done = [cur] if cur else [f"{BIN}/{d.name}/codex" for d in sorted(self.path(BIN).glob("*.*.*"), key=lambda d: d.stat().st_mtime, reverse=True)]
        self.exe = next((e for e in done if self.whole(e)), "")
        if self.exe: return
        named = re.search(r"\d+\.\d+\.\d+", cur)
        v = named.group() if named else self.version()
        self.say(f"the Codex program and its code-mode host {v or '(latest)'} in {BIN}/{v or '<version>'}")
        self.exe = f"{BIN}/{v or '<version>'}/codex"
        if self.check: return
        v, got = self.get(v, os.uname().machine.lower())
        self.exe = f"{BIN}/{v}/codex"
        folder = self.path(self.exe).parent
        self.ok(["install", "-d", "-o", FACTORY, "-g", FACTORY, "-m", "755", str(folder)])
        for name in PAIR:
            part = folder / f"{name}.part"; part.write_bytes(got[name]); os.chmod(part, 0o755); os.replace(part, folder / name)
            self.ok(["chown", f"{FACTORY}:{FACTORY}", str(folder / name)])

    def foreign_rule(self):
        f = self.path(SUDOERS)
        if f.exists() and not (f.is_file() and f.read_text(encoding="utf-8") == RULE): raise Failed(f"/{SUDOERS} is there with other content: not touched")

    def sudo_rule(self):
        f = self.path(SUDOERS)
        if f.is_file() and f.read_text(encoding="utf-8") == RULE: return
        self.say(f"the sudo rule: {FACTORY} may start programs as {CODEX}")
        if self.check: return
        tmp = self.path("etc/factory-codex.sudoers.part"); tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(RULE, encoding="utf-8"); os.chmod(tmp, 0o440)
        try: self.ok(["visudo", "-cf", str(tmp)])
        except Failed: tmp.unlink(); raise
        f.parent.mkdir(parents=True, exist_ok=True); os.replace(tmp, f); self.note("sudoers")

    def settings(self):
        home = (self.user(FACTORY) or (None, "/home/factory"))[1]
        real, old = self.settings_file(), self.have()
        if old and old.get("codex") == self.exe: return
        deny = [home, f"{home}/{private()}", f"{home}/.claude", str(ROOT), "/root"]
        if self.path("/home/keeper").is_dir(): deny.append("/home/keeper")
        cfg = {"user": CODEX, "work": WORK, "deny": [d for d in deny if d == "/root" or self.path(d).is_dir()], **old, "codex": self.exe}
        self.say("log in to Codex, run the launcher's check, and only on PASS write codex.json in the private data folder")
        if self.check: return
        new = real.with_name("codex.json.new")
        if not real.parent.is_dir(): self.ok(["install", "-d", "-o", FACTORY, "-g", FACTORY, "-m", "700", str(real.parent)])
        new.write_text(json.dumps(cfg, indent=1), encoding="utf-8"); os.chmod(new, 0o600)
        self.ok(["chown", f"{FACTORY}:{FACTORY}", str(new)])
        launcher = [sys.executable, "-B", str(ROOT / "tools" / "runner" / "codex_launch.py")]
        env = (f"CODEX_SETTINGS={new}",)
        rc, _ = self.as_factory(["sudo", "-n", "-H", "-u", CODEX, self.exe, "login", "status", "-c", "cli_auth_credentials_store=file"])
        if rc != 0:
            print("\nSign in to Codex now: open the address below in your browser and type the code.\n", flush=True)
            if self.as_factory([*launcher, "login"], env, show=True)[0] != 0: raise Failed("the Codex login did not finish: run the same command again")
        if self.as_factory([*launcher, "check"], env, show=True)[0] != 0:
            import codex_launch
            try: why = (real.parent / codex_launch.CHECK_LOG).read_text(encoding="utf-8", errors="replace").strip().splitlines()[-10:]
            except OSError: why = []
            raise Failed("the launcher's check says FAIL: " + ("the settings stay as they were" if old else "Codex stays off. Nothing uses it") + "; send these lines to the inspector" + "".join(f"\n  {l}" for l in why))
        if old: real.with_name("codex.json.bak").write_text(real.read_text(encoding="utf-8-sig"), encoding="utf-8"); self.ok(["chown", f"{FACTORY}:{FACTORY}", f"{real}.bak"])
        os.replace(new, real); self.note("settings", str(real))

    def browser(self):
        """#6174 Playwright and its Chromium for the Codex user's tester runs: root's files, readable by all. Proved by the launcher's `tools`, as the Codex user in its sandbox."""
        import codex_launch as L
        home = self.path(L.BROWSER_DIR)
        try: have = json.loads((home / "node_modules/playwright/package.json").read_text(encoding="utf-8"))["version"]
        except (OSError, ValueError, KeyError): have = ""
        if have != PLAYWRIGHT or not list((home / "browsers").glob("chromium*")):
            self.say(f"Playwright {PLAYWRIGHT} and its Chromium in {L.BROWSER_DIR}, for Codex's tester runs")
            if self.check: self.tester = True; return
            self.ok(["install", "-d", "-m", "755", str(home)])
            self.ok(["npm", "install", "--prefix", str(home), "--ignore-scripts", "--no-audit", "--no-fund", f"playwright@{PLAYWRIGHT}"])
            self.ok(["env", f"PLAYWRIGHT_BROWSERS_PATH={home / 'browsers'}", "node", str(home / "node_modules/playwright/cli.js"), "install", "--with-deps", "chromium"])
            self.ok(["chmod", "-R", "a+rX", str(home)])
        elif self.state().get("browser"): self.tester = True; return
        if self.check: self.say("prove that the browser works for Codex"); self.tester = True; return
        rc, out = self.as_factory([sys.executable, "-B", str(ROOT / "tools" / "runner" / "codex_launch.py"), "tools"])
        print(out.strip(), flush=True)
        self.tester = rc == 0
        if self.tester: self.note("browser")

    def routing(self):
        roles = ["worker", "reviewer", *(["tester"] if self.tester else [])]
        script, what = [sys.executable, "-B", str(HERE / "5061_role_routing.py"), "--on", *roles], f"these steps go to the provider router (Claude + Codex): {', '.join(roles)}"
        if self.user(FACTORY) is None:
            self.say(what); return
        rc, out = self.as_factory([*script, "--check"])
        if rc != 0: raise Failed("the router switch (5061) refused: " + (out.strip().splitlines() or ["no output"])[-1])
        if "Already done" in out:
            if "owner's own file" in out: self.say(out.strip().splitlines()[-1] + " The steps: 6177_role_switch.py.")
            return
        self.say(what)
        if self.check: return
        rc, out = self.as_factory(script)
        if rc != 0: raise Failed("the router switch (5061) failed: " + (out.strip().splitlines() or ["no output"])[-1])
        self.note("routing")

    def restart(self):
        """The factory's running programs keep their old groups: restart its user manager once, only when it lacks the new one. LAST."""
        got, group = self.user(FACTORY), self.run(["getent", "group", SHARED], False)
        if self.check and got and group[0] != 0: self.say("restart the factory once, so it gets the new group")
        if not got or group[0] != 0: return
        gid = group[1].split(":")[2]
        rc, pid = self.run(["systemctl", "show", "-p", "MainPID", "--value", f"user@{got[0]}.service"], False)
        try: line = next(l for l in (self.path("/proc") / pid.strip() / "status").read_text(encoding="utf-8").splitlines() if l.startswith("Groups:"))
        except (OSError, StopIteration): return          # not running: it starts with the new group by itself
        if rc != 0 or gid in line.split()[1:]: return
        self.say("restart the factory once, so it gets the new group (it comes back by itself in about a minute)")
        if not self.check: self.ok(["systemctl", "restart", f"user@{got[0]}.service"])

    def apply(self):
        self.foreign_rule()
        self.users()
        self.bubblewrap()
        self.work()
        self.program()
        self.sudo_rule()
        self.settings()
        self.browser()
        self.routing()
        self.restart()
        if not self.check: self.note("done")
        if not self.tester: raise Failed("Codex works and reviews, but its browser does not work yet (the FAIL lines above): tester runs stay with Claude. Send those lines to the inspector")

    def undo(self):
        st = self.state()
        if not st: print("This script made nothing here. Nothing changed."); return
        if st.get("routing"):
            rc, out = self.as_factory([sys.executable, "-B", str(HERE / "5061_role_routing.py"), "--off"])
            if rc != 0: raise Failed("the router switch did not go back: " + out.strip())
            print("Every step is on Claude only again.")
        if st.get("settings"):
            f = Path(st["settings"])
            if f.is_file(): os.replace(f, f.with_name("codex.json.off")); print(f"Settings put aside: {f}.off (Codex is off)")
        if st.get("sudoers") and self.path(SUDOERS).is_file(): self.path(SUDOERS).unlink(); print("The sudo rule is removed.")
        if st.get("profile") and self.path(PROFILE).is_file():
            self.run(["apparmor_parser", "-R", str(self.path(PROFILE))], False); self.path(PROFILE).unlink(); print("The AppArmor profile is removed.")
        if self.path(WORK).is_dir():
            aside = f"{self.path(WORK)}.old-{time.strftime('%Y%m%d-%H%M%S')}"; os.rename(self.path(WORK), aside); os.chmod(aside, 0o700); print(f"Work folder renamed to {aside}")
        self.path(STATE).unlink()
        print("Undone. The users, the group and the installed programs stay.")

def main(argv, run=_run, root="/", euid=None, get=fetch):
    ap = argparse.ArgumentParser(prog=Path(__file__).name, allow_abbrev=False, description="set up the Codex user on the server")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="take back the sudo rule, the settings and the router switch")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if (getattr(os, "geteuid", lambda: -1)() if euid is None else euid) != 0:
        print(f"This needs root on the server. On the PC, in PowerShell: {ONE}")
        print("Nothing changed."); return 0 if a.check else 1
    s = Setup(a.check, run, root, get)
    try: s.undo() if a.undo else s.apply()
    except (Failed, OSError) as e: print(f"FAILED {e}\nIt stopped here. Run the same command again after the fix, or add --undo."); return 1
    if a.undo: return 0
    if not s.changed: print("Already done: Codex is set up on this server.")
    elif a.check: print("CHECK only: nothing changed.")
    else: print("ALL PASSED. Undo: add --undo to the same command.")
    return 0

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100, #4113
    except ModuleNotFoundError: pass
    sys.exit(main(sys.argv[1:]))

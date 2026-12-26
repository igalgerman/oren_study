#!/usr/bin/env python3
"""#5605 (server move, #5303): the first step on a new server (Debian 13 / Ubuntu 24.04 or newer: python 3.12): the server users and the base programs.

As root. It needs no checkout (and only the standard library), so copy it over from the PC first:
    scp tools/setup/server_users.py root@SERVER:server_users.py
    ssh root@SERVER python3 server_users.py --check      dry run: changes nothing, prints what a run would do
    ssh root@SERVER python3 server_users.py              does it; a second run prints `nothing to change`
Users: `factory` (runs the factory; gets root's SSH keys when it has none; its timers run with nobody logged in) and `codex` (docs/agents/codex.md, "On Linux"),
both in the shared group `factory-codex` and in no admin group. Programs: git, gh, node 22, python3 with psutil and pip, openssl, cron, curl.
node and gh come from their makers' apt repositories. Not here: Claude Code and the clone (tools/setup/setup.sh, next), herdr core (by hand),
the play-data user (#5516), the Codex work folder, sudo rule and settings (codex.md), and no key or login.
Test with fakes: tools/test_server_users.py"""
import argparse, os, re, subprocess, sys
from pathlib import Path

FACTORY, CODEX, SHARED = "factory", "codex", "factory-codex"
ADMIN = {"root", "sudo", "wheel", "admin", "docker", "adm", "lxd", "disk"}
PACKAGES = ("git", "curl", "ca-certificates", "openssl", "cron", "python3", "python3-psutil", "python3-pip")
# name of the program -> (apt package, key url, key file, sources file, the repository line)
REPOS = {
    "gh": ("gh", "https://cli.github.com/packages/githubcli-archive-keyring.gpg", "etc/apt/keyrings/githubcli-archive-keyring.gpg",
           "etc/apt/sources.list.d/github-cli.list", "deb [signed-by=/{key}] https://cli.github.com/packages stable main\n"),
    "node": ("nodejs", "https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key", "etc/apt/keyrings/nodesource.asc",
             "etc/apt/sources.list.d/nodesource.list", "deb [signed-by=/{key}] https://deb.nodesource.com/node_22.x nodistro main\n"),
}

def _run(argv):
    """-> (rc, output)."""
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900,
                            env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout.decode("utf-8", "replace")

class Failed(Exception): pass

class Setup:
    def __init__(self, check, run, root):
        self.check, self._run, self.root, self.changed, self.missing = check, run, Path(root), 0, []

    def ok(self, argv):
        rc, out = self._run(argv)
        if rc != 0: raise Failed(" ".join(argv) + "".join(f"\n  {l}" for l in out.strip().splitlines()[-3:]))
        return out

    def do(self, what, *cmds):
        if not self.check:
            for c in cmds: self.ok(list(c))
        self.changed += 1; print(("WOULD " if self.check else "CHANGED ") + what)

    def installed(self, pkg):
        rc, out = self._run(["dpkg-query", "-W", "-f=${Status}", pkg])
        return rc == 0 and "install ok installed" in out

    def home(self, user):
        rc, out = self._run(["getent", "passwd", user])
        return self.root / out.strip().split(":")[5].lstrip("/") if rc == 0 else None

    def groups(self, user): return set(self.ok(["id", "-nG", user]).split())

    def look(self):
        """Read only, before any change."""
        m = re.search(r"Python 3\.(\d+)", self._run(["python3", "--version"])[1])
        if m and int(m[1]) < 12:      # #5260: setup.sh, the next step, needs 3.12
            raise Failed(f"{m[0]} is too old: the factory needs python 3.12. Take a server with Debian 13 or Ubuntu 24.04 (or newer). Nothing changed.")
        for u in (FACTORY, CODEX):
            if self.home(u) and self.groups(u) & ADMIN:
                raise Failed(f"the user {u} is in an admin group ({', '.join(sorted(self.groups(u) & ADMIN))}): take it out first. Nothing changed.")

    def programs(self):
        need = [p for p in PACKAGES if not self.installed(p)]
        if need: self.do("install " + " ".join(need), ["apt-get", "update"], ["apt-get", "install", "-y", *need])
        new = []
        rc, out = self._run(["node", "--version"])
        major = out.strip().lstrip("v").split(".")[0] if rc == 0 else ""
        if not (major.isdigit() and int(major) >= 22): new.append("node")
        if not self.installed("gh"): new.append("gh")
        if not new: return
        for name in new:
            _, url, key, listing, line = REPOS[name]
            if not self.check:
                for rel in (key, listing): (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                self.ok(["curl", "-fsSL", url, "-o", str(self.root / key)])
                (self.root / key).chmod(0o644)
                (self.root / listing).write_text(line.format(key=key), encoding="utf-8")
        pkgs = [REPOS[n][0] for n in new]
        self.do(f"add the apt repositories and install {' '.join(pkgs)}", ["apt-get", "update"], ["apt-get", "install", "-y", *pkgs])

    def users(self):
        if self._run(["getent", "group", SHARED])[0] != 0: self.do(f"group {SHARED}", ["groupadd", SHARED])
        for u in (FACTORY, CODEX):
            new = self.home(u) is None
            if new: self.do(f"user {u}", ["useradd", "-m", "-s", "/bin/bash", u])
            if (new and self.check) or SHARED not in self.groups(u): self.do(f"{u} joins {SHARED}", ["usermod", "-aG", SHARED, u])
            home = self.home(u) or self.root / "home" / u
            if new: self.do(f"{home.name}'s home is closed to other users", ["chmod", "750", str(home)])

    def key(self):
        home = self.home(FACTORY) or self.root / "home" / FACTORY
        mine, roots = home / ".ssh" / "authorized_keys", self.root / "root" / ".ssh" / "authorized_keys"
        if mine.is_file() and mine.read_text(encoding="utf-8", errors="replace").strip(): return
        if not (roots.is_file() and roots.read_text(encoding="utf-8", errors="replace").strip()):
            self.missing.append(f"{FACTORY} has no SSH key and root has none to copy: put your public key in /root/.ssh/authorized_keys and run again"); return
        own = ["-o", FACTORY, "-g", FACTORY]
        self.do(f"{FACTORY} gets root's SSH keys", ["install", "-d", "-m", "700", *own, str(mine.parent)],
                ["install", "-m", "600", *own, str(roots), str(mine)])

    def linger(self):
        if not (self.root / "var/lib/systemd/linger" / FACTORY).exists():
            self.do(f"{FACTORY}'s timers run with nobody logged in", ["loginctl", "enable-linger", FACTORY])

    def apply(self):
        self.look()
        self.programs()
        self.users()
        self.key()
        self.linger()

def main(argv, run=_run, root="/", euid=None):
    ap = argparse.ArgumentParser(prog="server_users.py", allow_abbrev=False, description="make the server users and install the base programs")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if (os.geteuid() if euid is None else euid) != 0: print("run it as root on the new server (also --check)"); return 1
    s = Setup(a.check, run, root)
    try: s.apply()
    except (Failed, OSError) as e: print(f"FAILED {e}"); return 1
    if not s.changed: print("nothing to change")
    for m in s.missing: print(f"MISSING {m}")
    return 1 if s.missing else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

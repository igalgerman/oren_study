#!/usr/bin/env python3
"""#5335 (server move, #5303): harden a new factory server (Debian / Ubuntu) and tell the PC about a login it does not expect.

On the server, from the checkout, as the factory user:
    sudo python3 tools/move/harden.py --check      dry run: changes nothing, prints what a run would do
    sudo python3 tools/move/harden.py              does it, prints what it changed; a second run prints `nothing to change`
It turns off password and root logins over SSH, closes every incoming port but SSH, turns on automatic security updates
and starts the login watch (cron, every minute: `harden.py --watch`).
Expected logins = this user with the SSH keys it has at the FIRST run, kept in /etc/factory-harden/expected_logins (root's file,
so the factory user cannot add to it). After you add a key on purpose: delete that file and run again.
The alarm travels as a role message (msg.py, link.py #5322): [machines.pc] `sessions` must name `orchestrator`, and the PC's
[machines.server] needs `open`; the run says MISSING when the first is not so.
Test with fakes: tools/move/test_harden.py"""
import argparse, base64, binascii, hashlib, json, os, re, shlex, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "runner"))
import atomic_io, link, msg

RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE.parent / "runner" / ".runs")
STATE = "harden_watch.json"
EXPECTED = "etc/factory-harden/expected_logins"
SSHD_CONF = "etc/ssh/sshd_config.d/00-factory-hardening.conf"      # 00: sshd keeps the FIRST value it reads
SSHD = ("PasswordAuthentication no", "KbdInteractiveAuthentication no", "PubkeyAuthentication yes",
        "PermitRootLogin no", "X11Forwarding no", "MaxAuthTries 3")
UPDATES = 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'
PACKAGES = ("ufw", "unattended-upgrades", "cron")
AGAIN_S = 24 * 3600      # the same stranger is told once a day, not at every knock
CMD_S = 600
LOGIN = re.compile(r"Accepted (\S+) for (\S+) from (\S+) port \d+(?: ssh2)?(?:: \S+ (SHA256:\S+))?")

def _run(argv):
    """-> (rc, output)."""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=CMD_S,
                           env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout.decode("utf-8", "replace")

def fingerprints(text):
    """authorized_keys -> the SHA256 fingerprints as sshd writes them in its log."""
    out = []
    for line in text.splitlines():
        m = None if line.lstrip().startswith("#") else re.search(r"(?:^|\s)(?:sk-)?(?:ssh|ecdsa)-\S+\s+([A-Za-z0-9+/]+=*)", line)
        if not m: continue
        try: blob = base64.b64decode(m[1], validate=True)
        except (binascii.Error, ValueError): continue
        out.append("SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("="))
    return out

# ---------- hardening ----------
class Failed(Exception): pass

class Hardening:
    def __init__(self, user, check, run, root):
        self.user, self.check, self._run, self.root, self.changed = user, check, run, Path(root), 0

    def ok(self, argv):
        rc, out = self._run(argv)
        if rc != 0: raise Failed(" ".join(argv))
        return out

    def say(self, what):
        self.changed += 1; print(("WOULD " if self.check else "CHANGED ") + what)

    def do(self, what, *cmds):
        if not self.check:
            for c in cmds: self.ok(list(c))
        self.say(what)

    def read(self, rel):
        try: return (self.root / rel).read_text(encoding="utf-8")
        except FileNotFoundError: return None

    def write(self, rel, text):
        p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(p, text); p.chmod(0o644)

    def keys(self):
        f = self.ok(["getent", "passwd", self.user]).strip().split(":")
        return fingerprints(self.read(f"{f[5].lstrip('/')}/.ssh/authorized_keys") or "")

    def sshd(self):
        text = "# written by tools/move/harden.py\n" + "".join(l + "\n" for l in SSHD)
        if self.read(SSHD_CONF) == text: return
        if not self.check:
            self.write(SSHD_CONF, text)
            try:
                self.ok(["sshd", "-t"])
                now = set(self.ok(["sshd", "-T"]).lower().splitlines())
                if not all(l.lower() in now for l in SSHD): raise Failed("sshd does not take the settings (another file sets them first?)")
                self.ok(["systemctl", "try-reload-or-restart", "ssh"])
            except Failed:
                (self.root / SSHD_CONF).unlink()      # the next run tries again; sshd keeps its old settings
                raise
        self.say(f"ssh: no password or root logins ({SSHD_CONF})")

    def firewall(self):
        ports = [l.split()[1] for l in self.ok(["sshd", "-T"]).splitlines() if l.startswith("port ")] or ["22"]
        added = self._run(["ufw", "show", "added"])[1].splitlines()
        for port in ports:
            if f"ufw allow {port}/tcp" not in added: self.do(f"ufw: allow SSH port {port}", ["ufw", "allow", f"{port}/tcp"])
        status = self._run(["ufw", "status", "verbose"])[1]
        if "Status: active" in status and "deny (incoming)" in status: return
        self.do("ufw: on, incoming closed except SSH", ["ufw", "default", "deny", "incoming"],
                ["ufw", "default", "allow", "outgoing"], ["ufw", "--force", "enable"])

    def file(self, rel, text, what):
        if self.read(rel) == text: return
        if not self.check: self.write(rel, text)
        self.say(f"{what} ({rel})")

    def apply(self):
        keys = self.keys()
        if not keys: raise Failed(f"{self.user} has no SSH key in authorized_keys: passwords off would lock you out. Nothing changed.")
        for pkg in PACKAGES:
            rc, out = self._run(["dpkg-query", "-W", "-f=${Status}", pkg])
            if rc != 0 or "install ok installed" not in out: self.do(f"install {pkg}", ["apt-get", "install", "-y", pkg])
        self.sshd()
        self.firewall()
        self.file("etc/apt/apt.conf.d/20auto-upgrades", UPDATES, "unattended-upgrades: security updates install by themselves")
        if self.read(EXPECTED) is None:      # written once: a key added later is a stranger until the owner says otherwise
            self.file(EXPECTED, "".join(f"{self.user} {k}\n" for k in keys), f"expected logins: {self.user} {' '.join(keys)}")
        if "systemd-journal" not in self.ok(["id", "-nG", self.user]).split():
            self.do(f"{self.user} may read the login log", ["usermod", "-aG", "systemd-journal", self.user])
        watch = f"{shlex.quote(sys.executable or '/usr/bin/python3')} {shlex.quote(str(HERE / 'harden.py'))} --watch 2>&1 | logger -t factory-login-watch"
        self.file("etc/cron.d/factory-login-watch", f"# written by tools/move/harden.py\n* * * * * {self.user} {watch}\n", "login watch: every minute")

# ---------- the login watch ----------
def reach(cfg=None):
    """-> the machine the alarm line goes to, "" = it would stay on this one."""
    return link.where("orchestrator", "watchdog", None, {}, cfg)

def send(text, cfg=None, runs=None, hc=None):
    """One alarm line for the PC -> True when it is stored for it (link.py hands it over)."""
    if not reach(cfg): return False
    r = msg.send("watchdog", "orchestrator", "ALARM", text, runs=runs, hc=hc, cfg=cfg)
    return r["rc"] == 0 and bool(r.get("waiting"))

def watch(run=_run, send=send, expected=Path("/") / EXPECTED, state=None, now=None):
    """Read the sshd log since the last look; one line per unexpected login. -> 0 all read and told, 1 try again."""
    now = time.time() if now is None else now; state = Path(state or RUNS / STATE)
    try: known = set(expected.read_text(encoding="utf-8").splitlines()); start = expected.stat().st_mtime
    except OSError: print(f"no {expected}: run harden.py first"); return 1
    try: st = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    since = st.get("since", start)
    told = {k: t for k, t in st.get("told", {}).items() if now - t < AGAIN_S}
    rc, out = run(["journalctl", "-q", "--no-pager", "-o", "short-unix", "-t", "sshd", "-t", "sshd-session", f"--since=@{int(since)}"])
    if rc != 0: print("the login log cannot be read"); return 1
    code = 0
    for line in out.splitlines():
        m = LOGIN.search(line)
        try: at = float(line.split()[0])
        except (IndexError, ValueError): continue
        if at <= since: continue
        if m:
            method, user, ip, key = m.groups()
            who = f"{user}|{ip}|{method}|{key}"
            if not (method == "publickey" and f"{user} {key}" in known) and who not in told:
                how = f"{method}, key {key}" if key else method
                if not send(f"NEEDS YOU (#5335): a login the server does not expect: user {user} from {ip} ({how}). (login #{int(at)})"):
                    print("the alarm could not be sent to the PC"); code = 1; break      # `since` stays before this line
                told[who] = now
        since = at
    state.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(state, json.dumps({"since": since, "told": told}))
    return code

def main(argv, run=_run, root="/", euid=None, reach=reach):
    ap = argparse.ArgumentParser(prog="harden.py", allow_abbrev=False, description="harden a factory server")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--watch", action="store_true", help="tell the PC about logins that are not expected (cron)")
    ap.add_argument("--user", default=os.environ.get("SUDO_USER"), help="the factory user (default: who ran sudo)")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if a.watch: return watch(run=run, expected=Path(root) / EXPECTED)
    if (os.geteuid() if euid is None else euid) != 0: print("run it with sudo (also --check: it reads root's settings)"); return 1
    if not a.user or a.user == "root" or not re.fullmatch(r"[a-z_][a-z0-9_-]*", a.user):
        print("which user is the factory? run with sudo from that user, or add --user NAME (not root)"); return 1
    h = Hardening(a.user, a.check, run, root)
    try: h.apply()
    except Failed as e: print(f"FAILED {e}"); return 1
    if not h.changed: print("nothing to change")
    if not reach():
        print("MISSING the login alarm cannot reach the PC: add \"orchestrator\" to [machines.pc] sessions (config.local.toml)"); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

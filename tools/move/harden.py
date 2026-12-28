#!/usr/bin/env python3
"""#5335 (server move, #5303): harden a new factory server (Debian / Ubuntu) and tell the owner about a login it does not expect.

On the server, as root (the factory user is in no admin group), with the factory's checkout:
    python3 -B ~factory/factory/a/tools/move/harden.py --user factory --check      dry run: changes nothing, prints what a run would do
    python3 -B ~factory/factory/a/tools/move/harden.py --user factory              does it, prints what it changed; a second run prints `nothing to change`
It turns off password logins over SSH (root gets in by key only), closes incoming ports but SSH (older ufw allow rules stay and are listed),
turns on automatic security updates (prints how to undo) and starts the login watch (cron, every minute: `harden.py --watch`).
Expected logins = this user, root and the admin users (#5652: the members of the groups sudo / admin), each with the SSH keys it has at the FIRST run,
kept in /etc/factory-harden/expected_logins (root's file, so the factory user cannot add to it). A later run adds an admin user only with a key
that is already on the list, never a new key. After you add a key on purpose: delete that file and run again.
Root with no key in authorized_keys: the run says MISSING (nobody gets in as root over SSH); add the key, delete that file, run again.
#5605 The alarm reaches the owner with the PC off: the server itself pushes it (owner_push.py: the phone push through a local session, and the console
card). The run says MISSING when the factory user's Claude settings lack the phone push or remote control. When the push cannot go from here (the factory
is still on the PC), the line also waits for the PC (link.py #5322; the PC's [machines.server] needs `open`: 5605_machines.py writes it).
With the factory on this server, a line that only waits for the PC is not told yet (the PC may be off): the push is tried again every minute.
Do NOT list `orchestrator` under a machine's `sessions` for this: the roles live where the factory is.
#5520: a run also sets root's weekly re-check (a root-owned copy of this file, `--drift`); the server's self-check (selfcheck.py)
alarms what it reports. After harden.py changes, run it again so the copy is new.
Test with fakes: tools/move/test_harden.py"""
import argparse, base64, binascii, contextlib, hashlib, io, json, os, re, shlex, socket, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "runner"))
# atomic_io, freeze and link are imported where used: the weekly re-check runs a lone root-owned copy of this file (#5520)

RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE.parent / "runner" / ".runs")
STATE = "harden_watch.json"
EXPECTED = "etc/factory-harden/expected_logins"
SSHD_CONF = "etc/ssh/sshd_config.d/00-factory-hardening.conf"      # 00: sshd keeps the FIRST value it reads
SSHD = ("PasswordAuthentication no", "KbdInteractiveAuthentication no", "PubkeyAuthentication yes",
        "PermitRootLogin prohibit-password", "X11Forwarding no")      # root: by key only (#5612)
UPDATES = 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'
PACKAGES = ("ufw", "unattended-upgrades", "cron")
AUTO = "etc/apt/apt.conf.d/20auto-upgrades"
PORTS = "etc/factory-harden/open_ports"      # #5520: what selfcheck.py accepts as open
LIB = "usr/local/lib/factory-harden/harden.py"
DRIFT = "etc/factory-harden/drift"
BACKUP = "etc/factory-harden/20auto-upgrades.before"
GUARDED = {"passwordauthentication": ("no",), "kbdinteractiveauthentication": ("no",), "challengeresponseauthentication": ("no",),
           # what a Match block may set: nothing here lets a password in
           "permitrootlogin": ("no", "prohibit-password", "without-password", "forced-commands-only")}
FAILS = 5                # the watch runs every minute: this many failures in a row are told to the owner
AGAIN_S = 24 * 3600      # the same stranger is told once a day, not at every knock
CMD_S = 600
# only at the start of sshd's own message (short-unix: time host ident[pid]:): a user name a stranger types is logged inside it
LOGIN = re.compile(r"\S+ \S+ sshd(?:-session)?\[\d+\]: Accepted (\S+) for (\S+) from (\S+) port \d+(?: ssh2)?(?:: \S+ (SHA256:\S+))?")

def _run(argv):
    """-> (rc, output)."""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=CMD_S,
                           env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, (p.stdout + (p.stderr if p.returncode else b"")).decode("utf-8", "replace")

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
    def __init__(self, user, check, run, root, tools=HERE):
        self.user, self.check, self._run, self.root, self.changed, self.undo = user, check, run, Path(root), 0, []
        self.tools = Path(tools)

    def ok(self, argv):
        rc, out = self._run(argv)
        if rc != 0: raise Failed(" ".join(argv) + "".join(f"\n  {l}" for l in out.strip().splitlines()[-3:]))
        return out

    def say(self, what):
        self.changed += 1; print(("WOULD " if self.check else "CHANGED ") + what)

    def do(self, what, *cmds):
        if not self.check:
            for c in cmds: self.ok(list(c))
        self.say(what)

    def read(self, rel):
        try: return (self.root / rel).read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError): return None      # a home of /dev/null holds no files (#5260)

    def write(self, rel, text):
        import atomic_io
        p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(p, text); p.chmod(0o644)

    def home(self, user): return self.ok(["getent", "passwd", user]).strip().split(":")[5].lstrip("/")

    def keys(self, user): return fingerprints(self.read(f"{self.home(user)}/.ssh/authorized_keys") or "")

    def admins(self):
        """#5652: the members of the admin (sudo) groups that have an account, without the factory user and root."""
        found = []
        for group in ("sudo", "admin"):
            rc, out = self._run(["getent", "group", group])
            if rc == 0: found += out.strip().split(":")[3].split(",")
        return [u for u in dict.fromkeys(found) if u and u not in (self.user, "root") and self._run(["getent", "passwd", u])[0] == 0]

    def push_missing(self):
        """#5605: what the server's own phone push needs from the factory user's Claude Code -> the missing steps."""
        def has(rel, key):
            try: return json.loads(self.read(f"{self.home(self.user)}/{rel}") or "{}").get(key) is True
            except (ValueError, AttributeError, OSError): return False
        out = []
        if not has(".claude/settings.json", "agentPushNotifEnabled"):
            out.append("on the PC run `python tools/owner_scripts/5514_claude_user.py` (it turns the phone push on here)")
        if not has(".claude.json", "remoteDialogSeen"):
            out.append(f"as {self.user} on the server run `claude`, type /remote-control and answer yes")
        return out

    def match_blocks(self):
        """`sshd -T` does not show Match blocks: read them in the files."""
        files = [self.root / "etc/ssh/sshd_config", *sorted((self.root / "etc/ssh/sshd_config.d").glob("*.conf"))]
        for f in files:
            inside = False
            for line in (self.read(f.relative_to(self.root)) or "").splitlines():
                w = line.replace("=", " ").replace('"', "").lower().split()
                if not w or w[0].startswith("#"): continue
                if w[0] == "match": inside = w[1:] != ["all"]
                elif inside and w[0] in GUARDED and "".join(w[1:2]) not in GUARDED[w[0]]:
                    raise Failed(f"a Match block in /{f.relative_to(self.root).as_posix()} sets `{line.strip()}`: remove it and run again")

    def effective(self):
        now = set(self.ok(["sshd", "-T"]).lower().splitlines())
        now = {l.replace("permitrootlogin without-password", "permitrootlogin prohibit-password") for l in now}      # sshd -T's old name
        if not all(l.lower() in now for l in SSHD): raise Failed("sshd does not take the settings (another file sets them first?)")

    def sshd(self):
        self.match_blocks()
        text = "# written by tools/move/harden.py\n" + "".join(l + "\n" for l in SSHD)
        if self.read(SSHD_CONF) == text: return self.effective()      # the file being there is not enough
        if not self.check:
            self.write(SSHD_CONF, text)
            try:
                self.ok(["sshd", "-t"])
                self.effective()
                self.ok(["systemctl", "try-reload-or-restart", "ssh"])
            except Failed:
                (self.root / SSHD_CONF).unlink()      # the next run tries again; sshd keeps its old settings
                raise
        self.undo.append(f"sudo rm /{SSHD_CONF} && sudo systemctl reload ssh")
        self.say(f"ssh: no password logins, root by key only ({SSHD_CONF})")

    def ports(self):
        """The ports sshd listens on: `ListenAddress host:port` does not show in the `port` lines."""
        lines = [l.split() for l in self.ok(["sshd", "-T"]).splitlines()]
        listen = [w[1].rsplit(":", 1)[1] for w in lines if len(w) > 1 and w[0] == "listenaddress" and ":" in w[1]]
        return list(dict.fromkeys(listen or [w[1] for w in lines if len(w) > 1 and w[0] == "port"])) or ["22"]

    def rule_ports(self, rule):
        """One `ufw show added` allow / limit rule -> the destination ports and ranges it opens ("80", "6000:6007")."""
        spec = re.sub(r"\s+comment\s.*$", "", rule).split(None, 2)[2]
        spec = re.sub(r"^(?:in|out)\s+(?:on\s+\S+\s+)?", "", spec)
        to = re.search(r"\bto\s+\S+.*?\bport\s+(\S+)", spec)
        app = re.search(r"""\bapp\s+('[^']+'|"[^"]+"|\S+)""", spec)
        name = (to[1] if to else app[1] if app else spec).strip("'\"")
        found = [name]
        if not re.fullmatch(r"[\d,:]+(?:/(?:tcp|udp))?", name):
            if re.match(r"(?:from|to|proto)\s", name): return []      # no destination port named
            rc, out = self._run(["ufw", "app", "info", name])
            found = re.findall(r"^\s+([\d,:]+(?:/(?:tcp|udp))?)\s*$", out, re.M) if rc == 0 else []
            if not found:
                try: found = [str(socket.getservbyname(name.split("/")[0]))]
                except OSError: return []
        return [p for f in found for p in f.split("/")[0].split(",") if re.fullmatch(r"\d+(?::\d+)?", p)]

    def firewall(self):
        ssh = [f"ufw allow {p}/tcp" for p in self.ports()]
        added = self._run(["ufw", "show", "added"])[1].splitlines()
        for rule in ssh:
            if rule not in added:
                port = rule.split()[-1]
                self.do(f"ufw: allow SSH port {port.split('/')[0]}", ["ufw", "allow", port])
        for rule in added:
            if rule.startswith(("ufw allow", "ufw limit")) and rule not in ssh:
                print(f"NOTE also open, an older rule that is kept: {rule}")
        kept = [r for r in added if r.startswith(("ufw allow", "ufw limit"))]
        opened = dict.fromkeys([*self.ports(), *(p for r in kept for p in self.rule_ports(r))])
        # the older rules as comments too: a new rule with no port in it still shows as drift
        ports = "".join(f"{p}\n" for p in opened) + "".join(f"# {r}\n" for r in kept if r not in ssh)
        self.file(PORTS, ports, "expected open ports")
        status = self._run(["ufw", "status", "verbose"])[1]
        if "Status: active" in status and "deny (incoming)" in status: return
        self.do("ufw: on, incoming closed except what ufw allows (SSH and any rule listed above)",
                ["ufw", "default", "deny", "incoming"], ["ufw", "default", "allow", "outgoing"], ["ufw", "--force", "enable"])
        self.undo.append("sudo ufw disable")

    def file(self, rel, text, what, undo=None):
        if self.read(rel) == text: return
        if not self.check: self.write(rel, text)
        self.undo.append(undo or f"sudo rm /{rel}")
        self.say(f"{what} ({rel})")

    def auto_upgrades(self):
        old = self.read(AUTO)
        if old == UPDATES: return
        undo = None
        if old is not None:
            if not self.check and self.read(BACKUP) is None: self.write(BACKUP, old)
            undo = f"sudo cp /{BACKUP} /{AUTO}"
        self.file(AUTO, UPDATES, "unattended-upgrades: security updates install by themselves", undo)

    def expected_logins(self, keys):
        """Written at the first run: a key added later is a stranger until the owner says otherwise. A later run only adds an admin
        user's login with a key that is already on the list (#5652: a server hardened before admin users were listed)."""
        text = self.read(EXPECTED)
        known = (text or "").splitlines()
        admins = self.admins()
        have = list(dict.fromkeys([f"{self.user} {k}" for k in keys] + [f"root {k}" for k in self.root_keys]
                                  + [f"{u} {k}" for u in admins for k in self.keys(u)]))
        if text is None: new, undo = have, None
        else:
            trusted = {l.split()[-1] for l in known if l.split()}
            new = [l for l in have if l not in known and l.split()[0] in admins and l.split()[1] in trusted]
            undo = f"sudo sed -i '{len(known) + 1},$d' /{EXPECTED}"      # the added lines are the last ones
            for l in have:
                if l not in known and l not in new:
                    print("NOTE unexpected SSH key in authorized_keys of {}: {}. ".format(*l.split())
                          + f"Next: check the key; if it is right, delete /{EXPECTED} and run this again (else its login raises the alarm)")
        if text is None or new:
            self.file(EXPECTED, "".join(f"{l}\n" for l in known + new), "expected logins: " + ", ".join(new), undo)

    def apply(self):
        keys = self.keys(self.user)
        if not keys: raise Failed(f"{self.user} has no SSH key in authorized_keys: passwords off would lock you out. Nothing changed.")
        missing = []
        for pkg in PACKAGES:
            rc, out = self._run(["dpkg-query", "-W", "-f=${Status}", pkg])
            if rc != 0 or "install ok installed" not in out: missing.append(pkg)
        if missing and not self.check: self.ok(["apt-get", "update"])      # a fresh image has empty package lists
        for pkg in missing: self.do(f"install {pkg}", ["apt-get", "install", "-y", pkg])
        self.sshd()
        self.firewall()
        self.auto_upgrades()
        self.root_keys = self.keys("root")
        self.expected_logins(keys)
        if "systemd-journal" not in self.ok(["id", "-nG", self.user]).split():
            self.do(f"{self.user} may read the login log", ["usermod", "-aG", "systemd-journal", self.user])
            self.undo.append(f"sudo gpasswd -d {self.user} systemd-journal")
        watch = f"{shlex.quote(sys.executable or '/usr/bin/python3')} {shlex.quote(str(self.tools / 'harden.py'))} --watch 2>&1 | logger -t factory-login-watch"
        self.file("etc/cron.d/factory-login-watch", f"# written by tools/move/harden.py\n* * * * * {self.user} {watch}\n", "login watch: every minute")
        # root's weekly re-check runs a root-owned copy: root never runs a file the factory user can change
        self.file(LIB, Path(__file__).read_text(encoding="utf-8"), "weekly security re-check: root's copy")
        weekly = (f"# written by tools/move/harden.py\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n"
                  f"17 4 * * 0 root /usr/bin/python3 -I /{LIB} --drift --user {self.user} --tools {shlex.quote(str(self.tools))}\n")
        self.file("etc/cron.d/factory-drift-check", weekly, "weekly security re-check: Sundays")

# ---------- the login watch ----------
def _phone(text):
    import owner_push
    return owner_push.phone_push(text)

def _card(text):
    import owner_push
    return owner_push.console_notice(text)

def send(text, cfg=None, runs=None, phone=_phone, card=_card):
    """One alarm line for the owner -> True when his phone or console got it from here, or, with the factory not on this machine, it is stored
    for the PC. False = try again."""
    import freeze, link
    got = {}
    for name, way in (("phone", phone), ("card", card)):
        try: got[name] = bool(way(text))
        except Exception as e: got[name] = False; print(f"the {name} alarm failed: {type(e).__name__}")
    if got["phone"]: return True
    runs = Path(runs or RUNS)
    # the factory is here: its watchdog has beaten and it was not moved away (switch.py removes the beat and marks the side it leaves)
    here = (runs / "watchdog.beat").exists() and not freeze.moved(runs)
    stored = False      # no push from here: the PC gets it too, when it next collects
    me, all_ = link.machines(link.load_cfg() if cfg is None else cfg)
    other = "pc" if "pc" in all_ and me != "pc" else next((n for n in all_ if n != me), "")
    if other:
        mark = runs / "link" / "alarmed" / ("m" + hashlib.sha256(text.encode()).hexdigest()[:16])      # one copy for the PC, not one per retry
        mid = f"m{os.urandom(8).hex()}"      # a new id each time: the PC drops an id it saw in the last 30 days (#5260)
        try:
            if not (mark.exists() and time.time() - mark.stat().st_mtime < AGAIN_S):
                link.put({"id": mid, "origin": me, "dest": other, "at": time.time(), "from": "watchdog", "to": "orchestrator",
                          "kind": "ALARM", "text": text, "re": None}, runs, own=True)
                mark.parent.mkdir(parents=True, exist_ok=True); mark.touch()
            stored = True
        except OSError as e: print(f"the alarm cannot be stored for {other}: {e.strerror}")
    return got["card"] or (stored and not here)

def watch(run=_run, send=send, expected=Path("/") / EXPECTED, state=None, now=None):
    """Read the sshd log since the last look; one line per unexpected login. -> 0 all read and told, 1 try again."""
    import atomic_io
    now = time.time() if now is None else now; state = Path(state or RUNS / STATE)
    try: st = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    told = {k: t for k, t in st.get("told", {}).items() if now - t < AGAIN_S}

    def save(**more):
        state.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(state, json.dumps({**st, **more, "told": told}))

    def broken(why):
        print(why)
        fails = st.get("fails", 0) + 1
        if fails >= FAILS and "watch" not in told and send(
                f"NEEDS YOU (#5335): the server's login watch fails, logins are not checked: {why}. "
                "Next: on the server run tools/move/harden.py as root again (docs/setup.md)."):
            told["watch"] = now
        save(fails=fails)
        return 1

    try: known = set(expected.read_text(encoding="utf-8").splitlines()); start = expected.stat().st_mtime
    except OSError: return broken(f"no {expected}: run harden.py first")
    since = min(st.get("since", start), now)      # a clock that jumped ahead must not hide what comes after
    rc, out = run(["journalctl", "-q", "--no-pager", "-o", "short-unix", "-t", "sshd", "-t", "sshd-session", f"--since=@{int(since)}"])
    if rc != 0: return broken("the login log cannot be read")
    code, read = 0, since
    for line in out.splitlines():
        m = LOGIN.match(line)
        try: at = float(line.split()[0])
        except (IndexError, ValueError): continue
        if at <= since: continue
        if m:
            method, user, ip, key = m.groups()
            who = f"{user}|{ip}|{method}|{key or ''}"      # a password login has no key
            if not (method == "publickey" and key and f"{user} {key}" in known) and who not in told:
                how = f"{method}, key {key}" if key else method
                if not send(f"NEEDS YOU (#5335): a login the server does not expect: user {user} from {ip} ({how}). "
                            f"Next: if this was not you, cut the server off and remove that key or account. (login #{int(at)})"):
                    print("the alarm could not be sent"); code, read = 1, since; break      # all is read again; `told` skips the sent ones
                told[who] = now
        read = max(read, min(at, now))
    save(since=read, fails=0)
    return code

def drift(user, run, root, tools):
    """#5520: the --check run, written to a report that selfcheck.py reads (it cannot read root's settings itself)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        h = Hardening(user, True, run, root, tools)
        try:
            h.apply()
            if not h.changed: print("nothing to change")
        except Exception as e: print(f"FAILED {e}")
    path = Path(root) / DRIFT; path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out.getvalue(), encoding="utf-8"); path.chmod(0o644)
    return 0

def main(argv, run=_run, root="/", euid=None):
    ap = argparse.ArgumentParser(prog="harden.py", allow_abbrev=False, description="harden a factory server")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    mode.add_argument("--watch", action="store_true", help="tell the owner about logins that are not expected (cron)")
    mode.add_argument("--drift", action="store_true", help="the --check run, written to /etc/factory-harden/drift (root's weekly cron)")
    ap.add_argument("--tools", default=str(HERE), help="the checkout's tools/move folder (for --drift)")
    ap.add_argument("--user", default=os.environ.get("SUDO_USER"), help="the factory user (default: who ran sudo)")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if a.watch: return watch(run=run, expected=Path(root) / EXPECTED)
    if (os.geteuid() if euid is None else euid) != 0: print("run it with sudo (also --check: it reads root's settings)"); return 1
    if not a.user or a.user == "root" or not re.fullmatch(r"[a-z_][a-z0-9_-]*", a.user):
        print("which user is the factory? run with sudo from that user, or add --user NAME (not root)"); return 1
    if a.drift: return drift(a.user, run, root, a.tools)
    h = Hardening(a.user, a.check, run, root)
    try: h.apply()
    except Failed as e: print(f"FAILED {e}"); return 1
    finally:
        if not a.check:
            for u in h.undo: print(f"UNDO: {u}")
    if not h.changed: print("nothing to change")
    code = 0
    if not h.root_keys:
        print("MISSING root has no SSH key in authorized_keys: root access over SSH would not exist (root gets in by key only). "
              f"Next: add root's key, delete /{EXPECTED} and run this again (else root's login raises the alarm)"); code = 1
    for m in h.push_missing(): print(f"MISSING the login alarm cannot reach the owner's phone while the PC is off: {m}"); code = 1
    return code

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

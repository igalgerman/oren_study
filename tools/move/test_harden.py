#!/usr/bin/env python3
"""#5335: harden.py on a fake server (a temp root folder and fake commands): a dry run changes nothing, a run prints what it
changed, a second run changes nothing; an unexpected login sends ONE alarm line that the PC collects.
Run: python3 tools/move/test_harden.py"""
import base64, contextlib, hashlib, io, os, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "runner"))
import harden as H, freeze, link

BLOB = b"the owner's public key"
KEY = f"ssh-ed25519 {base64.b64encode(BLOB).decode()} owner@pc"
FP = "SHA256:" + base64.b64encode(hashlib.sha256(BLOB).digest()).decode().rstrip("=")
ROOT_BLOB = b"the key root has"
ROOT_KEY = f"ssh-ed25519 {base64.b64encode(ROOT_BLOB).decode()} owner@pc"
ROOT_FP = "SHA256:" + base64.b64encode(hashlib.sha256(ROOT_BLOB).digest()).decode().rstrip("=")

class Server:
    """A fresh Debian-like server: password logins on, no firewall, one key for the user `factory` and one for root."""
    def __init__(self, keys=KEY, root_keys=ROOT_KEY, push=True, remote=True, admins=None):
        self.admins = []
        self.root = Path(tempfile.mkdtemp(prefix="server-"))
        self.pkgs, self.groups, self.rules, self.active, self.default, self.changes = set(), {"factory"}, [], False, "allow", []
        self.broken = set()      # commands that fail
        self.included = True     # sshd_config reads sshd_config.d
        self.updated, self.listen = False, ""
        self.put("home/factory/.ssh/authorized_keys", keys + "\n")
        if root_keys is not None: self.put("root/.ssh/authorized_keys", root_keys + "\n")
        self.put("home/factory/.claude/settings.json", '{"agentPushNotifEnabled": true}' if push else "{}")
        self.put("home/factory/.claude.json", '{"remoteDialogSeen": true}' if remote else "{}")
        for name, k in (admins or {}).items(): self.admin(name, k)
    def admin(self, name, keys): self.admins.append(name); self.put(f"home/{name}/.ssh/authorized_keys", keys + "\n")
    def put(self, rel, text):
        p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); return p
    def files(self): return {str(p.relative_to(self.root)): p.read_text(encoding="utf-8") for p in self.root.rglob("*") if p.is_file()}
    def run(self, argv):
        line = " ".join(argv)
        if any(line.startswith(b) for b in self.broken): return 1, "failed"
        if argv[:2] == ["getent", "passwd"]: return 0, f"{argv[2]}:x:1000:1000::{'/root' if argv[2] == 'root' else '/home/' + argv[2]}:/bin/bash\n"
        if argv[:2] == ["getent", "group"]:
            return (0, f"sudo:x:27:{','.join(self.admins)}\n") if argv[2] == "sudo" else (2, "")
        if argv[0] == "dpkg-query": return (0, "install ok installed") if argv[-1] in self.pkgs else (1, "no packages found")
        if line == "apt-get update": self.updated = True; return 0, ""
        if argv[:3] == ["apt-get", "install", "-y"]: self.pkgs.add(argv[3]); self.changes.append(line); return 0, ""
        if line == "sshd -t": return 0, ""
        if line == "sshd -T":
            conf = self.root / "etc/ssh/sshd_config.d/00-factory-hardening.conf"
            text = conf.read_text(encoding="utf-8").lower().replace("permitrootlogin prohibit-password", "permitrootlogin without-password") if self.included and conf.exists() else "passwordauthentication yes"
            return 0, "port 2222\n" + self.listen + text
        if line == "systemctl try-reload-or-restart ssh": self.changes.append(line); return 0, ""
        if line == "ufw status verbose":
            if not self.active: return 0, "Status: inactive\n"
            return 0, f"Status: active\nDefault: {self.default} (incoming), allow (outgoing), disabled (routed)\n"
        if line == "ufw show added": return 0, "\n".join("ufw allow " + r for r in self.rules)
        if argv[0] == "ufw":
            self.changes.append(line)
            if argv[1] == "allow": self.rules.append(argv[2])
            elif argv[1:] == ["default", "deny", "incoming"]: self.default = "deny"
            elif argv[1:] == ["--force", "enable"]: self.active = True
            return 0, ""
        if argv[:2] == ["id", "-nG"]: return 0, " ".join(sorted(self.groups))
        if argv[:2] == ["usermod", "-aG"]: self.groups.add(argv[2]); self.changes.append(line); return 0, ""
        raise AssertionError(f"unknown command: {line}")
    def harden(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = H.main(["--user", "factory", *args], run=self.run, root=self.root, euid=0)
        assert got == code, (got, out.getvalue())
        return out.getvalue()

# dry run: says what it would do, changes nothing
s = Server(); before = s.files()
out = s.harden("--check")
assert "WOULD" in out and "CHANGED" not in out, out
assert s.files() == before and s.changes == [], s.changes

# a run applies every step and prints each change; a second run changes nothing
out = s.harden()
conf = s.files()["etc/ssh/sshd_config.d/00-factory-hardening.conf"]
for want in ("PasswordAuthentication no", "KbdInteractiveAuthentication no", "PermitRootLogin prohibit-password"): assert want in conf, conf
assert {"ufw", "unattended-upgrades", "cron"} <= s.pkgs
assert s.active and s.default == "deny" and s.rules == ["2222/tcp"], (s.rules, "the port sshd listens on stays open")
assert 'APT::Periodic::Unattended-Upgrade "1";' in s.files()["etc/apt/apt.conf.d/20auto-upgrades"]
assert "systemd-journal" in s.groups
cron = s.files()["etc/cron.d/factory-login-watch"]
assert " factory " in cron and "harden.py --watch" in cron, cron
assert s.files()["etc/factory-harden/expected_logins"] == f"factory {FP}\nroot {ROOT_FP}\n"
for word in ("ssh", "ufw", "unattended-upgrades", "login watch", FP): assert word in out, (word, out)
after, done = s.files(), list(s.changes)
out = s.harden()
assert out.strip() == "nothing to change", out
assert s.files() == after and s.changes == done, s.changes[len(done):]
assert s.harden("--check").strip() == "nothing to change"

# a key added later is not made expected by running again
s.put("home/factory/.ssh/authorized_keys", KEY + "\nssh-ed25519 " + base64.b64encode(b"other").decode() + "\n")
s.put("root/.ssh/authorized_keys", ROOT_KEY + "\nssh-ed25519 " + base64.b64encode(b"new root key").decode() + "\n")
s.harden(); assert s.files()["etc/factory-harden/expected_logins"] == f"factory {FP}\nroot {ROOT_FP}\n"

# no key for the user: passwords off would lock everybody out, so nothing changes
s = Server(keys="# none"); before = s.files()
assert "Nothing changed" in s.harden(code=1) and s.files() == before and s.changes == []

# root has no key: said, not a success, and passwords and root's settings stay as strict
for none in (None, "# none"):
    s = Server(root_keys=none)
    out = s.harden(code=1)
    assert "MISSING root has no SSH key" in out and "root access" in out, out
    assert "delete /etc/factory-harden/expected_logins and run this again" in out, "#5260: the way out is in the line itself"
    conf = s.files()["etc/ssh/sshd_config.d/00-factory-hardening.conf"]
    assert "PasswordAuthentication no" in conf and "PermitRootLogin prohibit-password" in conf, conf
    assert "MISSING root has no SSH key" in s.harden("--check", code=1)
assert "root has no SSH key" not in Server().harden()

# sshd does not take the settings, or cannot reload: the file is taken back, so the next run tries again
for spoil in ("included", "reload"):
    s = Server()
    if spoil == "included": s.included = False
    else: s.broken = {"systemctl"}
    assert "FAILED" in s.harden(code=1)
    assert "etc/ssh/sshd_config.d/00-factory-hardening.conf" not in s.files()

# a failed install is reported, not claimed
s = Server(); s.broken = {"apt-get"}
out = s.harden(code=1); assert "FAILED" in out and "CHANGED install" not in out, out

# the package lists are refreshed first, and a failure says why
s = Server(); out = s.harden(); assert s.updated and "UNDO: sudo ufw disable" in out, out
rc, why = H._run([sys.executable, "-c", "import sys; sys.exit('no such package')"])
assert rc == 1 and "no such package" in why, why

# ListenAddress with its own port: that port stays open, not the unused `port` line
s = Server(); s.listen = "listenaddress 0.0.0.0:2200\nlistenaddress [::]:2200\n"
s.harden(); assert s.rules == ["2200/tcp"], s.rules

# an older allow rule stays, and is listed
s = Server(); s.rules = ["80/tcp"]
assert "kept: ufw allow 80/tcp" in s.harden()

# a Match block that turns passwords back on is not accepted
s = Server(); s.put("etc/ssh/sshd_config", "Match User bob\n    PasswordAuthentication yes\n")
assert "Match block" in s.harden(code=1)

# no Match block can turn root or password logins to yes; one that is as strict or stricter is fine
for bad in ("PermitRootLogin yes", "PasswordAuthentication yes", "KbdInteractiveAuthentication yes"):
    s = Server(); s.put("etc/ssh/sshd_config", f"Match Address 10.0.0.0/8\n    {bad}\n")
    assert "Match block" in s.harden(code=1) and s.changes == ["apt-get install -y " + p for p in H.PACKAGES], (bad, s.changes)
for fine in ("no", "prohibit-password", "without-password", "forced-commands-only"):
    s = Server(); s.put("etc/ssh/sshd_config", f"Match User bob\n    PermitRootLogin {fine}\n"); s.harden()

# a second run sees that another file overrides the settings
s = Server(); s.harden(); s.included = False
assert "FAILED" in s.harden(code=1)

# an existing 20auto-upgrades is kept, and the run says how to put it back
s = Server(); s.put(H.AUTO, "old\n")
out = s.harden(); assert s.files()[H.BACKUP] == "old\n" and f"UNDO: sudo cp /{H.BACKUP} /{H.AUTO}" in out, out

# #5605: the alarm must reach the owner's phone from the server itself (PC off): a missing step is named, and it is not a success
out = Server(push=False).harden(code=1); assert "MISSING" in out and "`python tools/owner_scripts/5514_claude_user.py`" in out, out      # `python`: the PC's python3 may be the Store alias (#5260)
out = Server(remote=False).harden("--check", code=1); assert "MISSING" in out and "/remote-control" in out, out
assert "MISSING" not in Server().harden()

# not root, unknown flag
s = Server()
with contextlib.redirect_stdout(io.StringIO()): assert H.main([], run=s.run, root=s.root, euid=1000) == 1
with contextlib.redirect_stderr(io.StringIO()): assert H.main(["--chek"], run=s.run, root=s.root, euid=0) == 2
with contextlib.redirect_stderr(io.StringIO()): assert H.main(["--check", "--watch"], run=s.run, root=s.root, euid=0) == 2
assert s.changes == []

# ---------- #5520: the weekly re-check ----------
s = Server(); s.harden()
assert s.files()["etc/factory-harden/open_ports"] == "2222\n"
lib = "usr/local/lib/factory-harden/harden.py"
assert s.files()[lib] == (HERE / "harden.py").read_text(encoding="utf-8"), "root runs its own copy, never the checkout"
weekly = s.files()["etc/cron.d/factory-drift-check"]
assert f" root /usr/bin/python3 -I /{lib} --drift --user factory --tools " in weekly and "PATH=" in weekly, weekly
def drift(s):
    out = s.harden("--drift", "--tools", str(HERE)); assert out == "", out
    return s.files()["etc/factory-harden/drift"]
before = s.files(); done = list(s.changes)
assert drift(s) == "nothing to change\n" and s.changes == done
assert {k: v for k, v in s.files().items() if not k.endswith("/drift")} == before, "the re-check changes nothing but its report"
s.active = False; s.rules.append("8080/tcp")
s.put("home/factory/.ssh/authorized_keys", KEY + "\nssh-ed25519 " + base64.b64encode(b"other").decode() + "\n")
report = drift(s)
assert "WOULD ufw: on" in report and "WOULD expected open ports" in report and "NOTE unexpected SSH key" in report, report
assert s.changes == done
# root's keys are watched too (#5612: root gets in by key)
s = Server(); s.harden()
s.put("root/.ssh/authorized_keys", ROOT_KEY + "\nssh-ed25519 " + base64.b64encode(b"new root key").decode() + "\n")
assert "NOTE unexpected SSH key in authorized_keys of root" in drift(s)
s = Server(); s.harden(); s.included = False
assert "FAILED" in drift(s)
# the copy runs by itself: no other file of the checkout is needed to import it
import subprocess, shutil
alone = Path(tempfile.mkdtemp()) / "harden.py"; shutil.copy(HERE / "harden.py", alone)
p = subprocess.run([sys.executable, "-I", str(alone), "--help"], capture_output=True, text=True); assert p.returncode == 0, p.stderr

# every form of an older allow rule gives its ports
s = Server(); s.rules = ["'Nginx Full'", "6000:6007/tcp", "from 10.0.0.0/8 to any port 5432 proto tcp", "80/tcp comment 'web'", "from 10.0.0.9"]
base = s.run
s.run = lambda a: (0, "Profile: Nginx Full\n\nPorts:\n  80,443/tcp\n") if a[:3] == ["ufw", "app", "info"] else base(a)
s.harden()
got = s.files()["etc/factory-harden/open_ports"].splitlines()
assert [l for l in got if not l.startswith("#")] == ["2222", "80", "443", "6000:6007", "5432"], got
assert "# ufw allow from 10.0.0.9" in got, got

# ---------- the login watch ----------
def accepted(t, user="factory", ip="10.0.0.1", method="publickey", fp=FP):
    key = f": ED25519 {fp}" if fp else ""
    return f"{t:.6f} box sshd-session[7]: Accepted {method} for {user} from {ip} port 50000 ssh2{key}\n"

s = Server(); s.harden()
expected = s.root / "etc/factory-harden/expected_logins"
T = expected.stat().st_mtime
log, got, ok = [], [], [True]
def journal(argv):
    assert argv[0] == "journalctl", argv
    return 0, "".join(log)
def send(text):
    if ok[0]: got.append(text)
    return ok[0]
state = Path(tempfile.mkdtemp()) / "harden_watch.json"
def watch(): return H.watch(run=journal, send=send, expected=expected, state=state, now=T + 100)

log += [accepted(T - 50, method="password", fp=None), accepted(T + 1), "junk\n"]
assert watch() == 0 and got == [], (got, "an expected key, and what happened before the hardening")

log.append(accepted(T + 2, ip="203.0.113.9", fp="SHA256:stranger"))
assert watch() == 0 and len(got) == 1, got
assert "ask the owner" not in got[0] and "not you" in got[0], "#5260: the line goes to the owner's own phone"
assert "\n" not in got[0] and all(w in got[0] for w in ("factory", "203.0.113.9", "SHA256:stranger")), got
assert watch() == 0 and len(got) == 1, "the same login is not told twice"
log.append(accepted(T + 3, ip="203.0.113.9", fp="SHA256:stranger"))
assert watch() == 0 and len(got) == 1, "the same stranger again the same day: still one line"

# another user, and a password login, are unexpected too; a send that fails is tried again
log += [accepted(T + 4, user="root"), accepted(T + 5, method="password", fp=None)]
ok[0] = False; assert watch() == 1 and len(got) == 1
ok[0] = True; assert watch() == 0 and len(got) == 3, got
assert watch() == 0 and len(got) == 3

# root with the key it had at the first run is expected; with any other key, or a password, it is not
log.append(accepted(T + 5.5, user="root", ip="198.51.100.1", fp=ROOT_FP))
assert watch() == 0 and len(got) == 3, got[3:]
log += [accepted(T + 5.6, user="root", ip="198.51.100.2", fp=FP), accepted(T + 5.7, user="root", ip="198.51.100.3", method="password", fp=None)]
assert watch() == 0 and len(got) == 5 and all("user root" in g for g in got[3:]), got[3:]

# a user name that looks like a success line forges nothing
for n in range(1, 4):
    log.append(f"{T + 6 + n:.6f} box sshd[5]: Invalid user Accepted password for root from 6.6.6.{n} port 1 from 9.9.9.9 port 5\n")
    log.append(f"{T + 6 + n:.6f} box sshd-session[5]: Failed password for invalid user sshd[1]: Accepted password for root "
               f"from 6.6.6.{n} port 1 from 9.9.9.9 port 5 ssh2\n")
assert watch() == 0 and len(got) == 5, got

# a line from a clock that jumped ahead does not hide the logins after it
log.append(accepted(T + 10**6))
assert watch() == 0 and len(got) == 5
log.append(accepted(T + 101, user="late"))
assert H.watch(run=journal, send=send, expected=expected, state=state, now=T + 200) == 0 and "late" in got[-1], got

# the journal cannot be read: not silently fine, and told once when it keeps failing
n = len(got)
for _ in range(H.FAILS + 2):
    assert H.watch(run=lambda a: (1, ""), send=send, expected=expected, state=state, now=T + 300) == 1
assert len(got) == n + 1 and "login watch fails" in got[-1], got[n:]

# #5605 the real send: with the factory on the server the server itself pushes to the phone; the PC is not needed
CFG = {"machines": {"pc": {"sessions": []}, "server": {"sessions": []}}}
server_cfg = {**CFG, "this_machine": "server"}
def yes(text): pushed.append(text); return True
def no(text): return False
def waiting(runs): return [(m["to"], m["kind"], m["text"]) for m in link.serve({"from": "pc", "to": "server"}, runs=runs, cfg=server_cfg)["give"]]
pushed = []; runs = tempfile.mkdtemp(prefix="link-")
assert H.send("a strange login", cfg=server_cfg, runs=runs, phone=yes, card=no) is True
assert pushed == ["a strange login"] and waiting(runs) == []
# no session here to push (the factory is still on the PC): the line waits for the PC, and the PC collects it
assert H.send("x", cfg=server_cfg, runs=runs, phone=no, card=no) is True
assert waiting(runs) == [("orchestrator", "ALARM", "x")]
# only the console card took it: it is told, and the PC gets the line too
pushed = []; runs = tempfile.mkdtemp(prefix="link-")
assert H.send("y", cfg=server_cfg, runs=runs, phone=no, card=yes) is True and waiting(runs) == [("orchestrator", "ALARM", "y")]
# one machine and no way out: not sent, so the watch tries again
assert H.send("z", cfg={}, runs=tempfile.mkdtemp(), phone=no, card=no) is False
def boom(text): raise OSError("no herdr")
assert H.send("z", cfg={}, runs=tempfile.mkdtemp(), phone=boom, card=boom) is False

# #5260: the same text again a day later is a new alarm for the PC, which remembers each id for 30 days
runs, pc = Path(tempfile.mkdtemp(prefix="link-")), Path(tempfile.mkdtemp(prefix="pc-")); pc_cfg = {**CFG, "this_machine": "pc"}
def collected():
    """What the PC takes from the server now, as its link does."""
    give = link.serve({"from": "pc", "to": "server"}, runs=runs, cfg=server_cfg)["give"]
    link.serve({"from": "pc", "to": "server", "got": link.store(give, "server", pc, pc_cfg)}, runs=runs, cfg=server_cfg)
    typed = []; link._deliver(pc, time.time(), deliver=lambda env: typed.append(env["text"]) or True); return typed
def fails(): return H.send("the login watch fails", cfg=server_cfg, runs=runs, phone=no, card=no)
assert fails() and collected() == ["the login watch fails"]
assert fails() and collected() == [], "the same day: one copy"
for mark in (runs / "link" / "alarmed").iterdir(): os.utime(mark, (mark.stat().st_mtime - H.AGAIN_S - 1,) * 2)
assert fails() and collected() == ["the login watch fails"], "the next day"

# the factory is on this server and the PC is off: a line that only waits for the PC is not told; the push is tried until it works
runs = Path(tempfile.mkdtemp(prefix="link-")); (runs / "watchdog.beat").write_text("1")
pushed, tries = [], []
def flaky(text):
    tries.append(text)
    return len(tries) > 1 and yes(text)
log[:] = [accepted(T + 1, ip="203.0.113.50", fp="SHA256:stranger")]
def real(now):
    return H.watch(run=journal, send=lambda x: H.send(x, cfg=server_cfg, runs=runs, phone=flaky, card=no), expected=expected,
                   state=runs / "harden_watch.json", now=now)
assert real(T + 100) == 1 and len(tries) == 1 and pushed == []
assert [m[1] for m in waiting(runs)] == ["ALARM"]
assert real(T + 160) == 0 and len(tries) == 2 and pushed == [tries[0]], (tries, pushed)
assert real(T + 220) == 0 and real(T + 4000) == 0 and len(tries) == 2, "told: not pushed again"
# the line is stored once, not at every retry (also after the PC collected it)
def pc_copies(): return list((runs / "link" / "out").glob("*.json"))
assert len(pc_copies()) == 1
pc_copies()[0].unlink()
assert H.send(tries[0], cfg=server_cfg, runs=runs, phone=no, card=no) is False and pc_copies() == []
# moved back to the PC: the stored line counts again
freeze.set_moved(runs, "pc")
assert H.send("w", cfg=server_cfg, runs=runs, phone=no, card=no) is True

# ---------- #5652: the admin (sudo) user's login is expected ----------
def key(blob): return (f"ssh-ed25519 {base64.b64encode(blob).decode()} x", "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("="))
ADMIN_KEY, ADMIN_FP = key(b"the key the admin has")
NEW_KEY, NEW_FP = key(b"a key nobody knows")
def alarms(s, *logins):
    """The watch over these (user, fingerprint) logins -> the users it alarmed."""
    expected = s.root / "etc/factory-harden/expected_logins"; t = expected.stat().st_mtime
    lines = "".join(accepted(t + 1 + n, user=u, ip=f"203.0.113.{n}", fp=fp) for n, (u, fp) in enumerate(logins))
    told = []
    assert H.watch(run=lambda a: (0, lines), send=lambda x: told.append(x) or True, expected=expected,
                   state=Path(tempfile.mkdtemp()) / "w.json", now=t + 100) == 0
    return [x.split("expect: user ")[1].split()[0] for x in told]

# first run: the admin user's key is expected; another key of theirs, or an unknown user, is not
s = Server(admins={"adam": ADMIN_KEY}); s.harden()
assert alarms(s, ("adam", ADMIN_FP)) == []
assert alarms(s, ("adam", NEW_FP), ("eve", ADMIN_FP)) == ["adam", "eve"]
assert s.harden().strip() == "nothing to change"

# a server hardened before #5652: running again adds the admin user with a key already on the list, never an unknown one
s = Server(); s.harden()
s.admin("adam", ROOT_KEY + "\n" + NEW_KEY)
before = s.files()["etc/factory-harden/expected_logins"]
out = s.harden("--check"); assert "WOULD expected logins" in out and "NOTE unexpected SSH key in authorized_keys of adam" in out, out
assert s.files()["etc/factory-harden/expected_logins"] == before
out = s.harden()
assert s.files()["etc/factory-harden/expected_logins"] == before + f"adam {ROOT_FP}\n", out
assert f"NOTE unexpected SSH key in authorized_keys of adam: {NEW_FP}" in out and "UNDO: sudo sed -i '3,$d'" in out, out
assert alarms(s, ("adam", ROOT_FP)) == [] and alarms(s, ("adam", NEW_FP)) == ["adam"]
out = s.harden(); assert "nothing to change" in out
assert "check the key; if it is right, delete /etc/factory-harden/expected_logins and run this again" in out, "#5260: the NOTE names the way out"
(s.root / "etc/factory-harden/expected_logins").unlink()
assert "NOTE unexpected" not in s.harden() and alarms(s, ("adam", NEW_FP)) == [], "the way out works"

# a group member with no account does not stop the run
s = Server(); s.admins = ["gone"]; base = s.run
s.run = lambda a: (2, "") if a == ["getent", "passwd", "gone"] else base(a)
s.harden()

# #5260: an admin whose home is /dev/null has no keys; the run goes on and installs the login watch
s = Server(); s.admins = ["svc"]; s.put("dev/null", ""); base2 = s.run
s.run = lambda a: (0, "svc:x:1001:1001::/dev/null:/bin/sh\n") if a == ["getent", "passwd", "svc"] else base2(a)
s.harden()
assert "etc/cron.d/factory-login-watch" in s.files() and "svc" not in s.files()["etc/factory-harden/expected_logins"]
print("ok")

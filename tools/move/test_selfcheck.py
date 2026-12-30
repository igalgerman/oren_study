#!/usr/bin/env python3
"""#5520: the server checks itself (selfcheck.py) on a fake server: one alarm per problem, the safe fixes, the weekly drift report.
Run: python3 tools/move/test_selfcheck.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "runner"))
import selfcheck as S

T0 = 1_800_000_000

class Box:
    """A healthy hardened server; spoil one thing per case."""
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="box-")); self.runs = Path(tempfile.mkdtemp(prefix="runs-"))
        self.t, self.got, self.delivered, self.calls = T0, [], True, []
        self.udp = ["127.0.0.53%lo:53", "0.0.0.0%eth0:68"]
        self.disk, self.mem = 50.0, 50                   # free GB, available memory %
        self.failed, self.user_failed, self.heals = [], [], True
        self.tailnet = ["100.101.102.103/32", "fd7a:115c:a1e0::1/128"]   # the addresses of tailscale0
        self.pending, self.listen = [], ["0.0.0.0:22", "127.0.0.1:5432", "[::]:22", "127.0.0.53%lo:53", "[::1]:631"]
        self.put("etc/factory-harden/expected_logins", "factory x\n", T0)
        self.put("etc/factory-harden/open_ports", "22\n", T0)
        self.drift("nothing to change\n")
        self.watched, self.state = T0, {}; self.backup = {"checked_at": T0}
        self.release = (1, "Checking for a new Ubuntu release\nNo new release found.\n")   # as `do-release-upgrade -c` answers
        self.weekly = ""                                 # a drift report that is written again in long jumps
        self.auto, self.drive = ("1", "1"), 0           # apt's two periodic settings; the exit code of the backup
    def put(self, rel, text, at):
        p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); os.utime(p, (at, at))
    def drift(self, text, at=None): self.put("etc/factory-harden/drift", text, self.t if at is None else at)
    def run(self, argv):
        line = " ".join(argv); self.calls.append(line)
        if "list-unit-files" in line: return 0, "play-data-pull.timer enabled enabled\nssh.service enabled enabled\n"
        if line.startswith("systemctl --user restart"):
            if self.heals: self.user_failed.remove(argv[-1])
            return 0, ""
        if line.startswith("systemctl --user"): return 0, "".join(f"{u} loaded failed failed x\n" for u in self.user_failed)
        if line == "env LC_ALL=C do-release-upgrade -c": return self.release
        if line == "apt-config dump": return 0, f'APT::Periodic::Update-Package-Lists "{self.auto[0]}";\nAPT::Periodic::Unattended-Upgrade "{self.auto[1]}";\n'
        if line.startswith("systemctl is-enabled"): return 0, "enabled\n"
        if line.startswith("python3 --version"): return 0, "Python 3.12.3\n"
        if line.endswith(" --version"): return 127, ""
        if "drive.py upload" in line: return self.drive, "on Drive and checked: 3.0 MB\n" if not self.drive else ""
        if line.startswith("systemctl"): return 0, "".join(f"{u} loaded failed failed x\n" for u in self.failed)
        if line.startswith("apt-get -s"): return 0, "".join(f"Inst {p} [1] (2 Debian-Security:13/stable-security [amd64])\n" for p in self.pending) + "Inst vim [1] (2 Debian:13/stable [amd64])\n"
        if argv[0] == "ip":
            if not self.tailnet: return 1, ""             # no tailscale0 on this server
            return 0, "".join(f"3: tailscale0    {'inet6' if ':' in a else 'inet'} {a} scope global tailscale0\\       valid_lft forever\n" for a in self.tailnet)
        if argv[0] == "ss": assert "--cgroup" in argv and "-p" in argv, "ss names the owner of a socket only when asked"
        if argv[0] == "ss":
            sockets = self.listen if argv[-1] == "-ltn" else self.udp
            return 0, "".join(f"LISTEN 0 128 {addr} 0.0.0.0:* {metadata}\n"
                              for addr, _, metadata in (a.partition(" ") for a in sockets))
        if "diskwatch.py" in line: self.calls.append("SWEEP"); return 0, ""
        raise AssertionError(f"unknown command: {line}")
    def alarm(self, rule, subject, text):
        if not self.delivered: return "deferred"
        assert rule == "SERVER-CHECK" and "\n" not in text, (rule, text)
        self.got.append((subject, text)); return "told"
    def tick(self, minutes=15, watch=True):
        self.t += minutes * 60
        if minutes >= 24 * 60 and self.weekly: self.drift(self.weekly)     # the weekly re-check keeps reporting
        if watch: self.watched = self.t
        if self.watched:
            p = self.runs / "harden_watch.json"; p.write_text(json.dumps(self.state)); os.utime(p, (self.watched, self.watched))
        if self.backup.get("checked_at") == self.t - minutes * 60: self.backup["checked_at"] = self.t
        (self.runs / "backup_drive.json").write_text(json.dumps(self.backup))
        (self.root / "proc").mkdir(exist_ok=True); (self.root / "proc/meminfo").write_text(f"MemTotal: 1000 kB\nMemAvailable: {self.mem * 10} kB\n")
        S.tick(self.alarm, run=self.run, root=self.root, runs=self.runs, now=self.t, cfg={}, free_gb=lambda: self.disk)
        return [s for s, _ in self.got]

# a healthy server is silent, and nothing is checked more often than the timer
b = Box(); assert b.tick() == [] and b.tick() == [], b.got
n = len(b.calls); b.tick(1); assert len(b.calls) == n, "not before 15 min"

# not a hardened server (the PC): nothing runs at all
b = Box(); S.tick(b.alarm, run=lambda a: 1 / 0, root=tempfile.mkdtemp(), runs=b.runs, now=T0, cfg={}); assert b.got == []

# disk: first the sweep, then ONE alarm; again only after it was fine; below the diskwatch limit diskwatch already alarms
b = Box(); b.disk = 8.0
assert b.tick() == ["disk"] and "SWEEP" in b.calls, b.got
assert b.tick() == ["disk"] and b.calls.count("SWEEP") == 1, "one alarm, one sweep per episode"
b.disk = 40; b.tick(); b.disk = 8; assert b.tick() == ["disk", "disk"], b.got
b = Box(); b.disk = 3.0; assert b.tick() == [], b.got
b = Box(); b.disk = 8; b.tick(); b.disk = 3; b.tick(); b.disk = 8; assert b.tick() == ["disk"], "8, 3, 8 GB is one episode"

# memory: two checks in a row
b = Box(); b.mem = 5; assert b.tick() == []; assert b.tick() == ["memory"] and b.tick() == ["memory"], b.got

# failed services: a system one is told; a user one is restarted first and told only if that did not help
b = Box(); b.failed = ["nginx.service"]; assert b.tick() == ["service-nginx.service"] and b.tick() == ["service-nginx.service"], b.got
b = Box(); b.user_failed = ["herdr.service"]; b.tick(); assert b.tick() == [] and "systemctl --user restart herdr.service" in b.calls, b.got
b = Box(); b.user_failed = ["herdr.service"]; b.heals = False
assert b.tick() == [] and b.tick() == ["service-herdr.service"], b.got
assert b.tick() == ["service-herdr.service"] and sum("restart" in c for c in b.calls) == 1

# security updates: they install by themselves, so only ones still pending after two days are told
b = Box(); b.pending = ["openssl"]; assert b.tick() == []; assert b.tick(47 * 60) == [], b.got
assert b.tick(2 * 60) == ["updates"] and "openssl" in b.got[0][1], b.got

# unexpected logins: the login watch alarms them itself; here: it must be running
b = Box(); b.tick(); assert b.tick(30, watch=False) == ["login-watch"], b.got

# open ports: a listener to the outside that hardening did not record
b = Box(); b.listen.append("0.0.0.0:8080"); assert b.tick() == ["port-8080"] and b.tick() == ["port-8080"], b.got

b = Box(); b.put("etc/factory-harden/open_ports", "22\n6000:6007\n# ufw allow 9999\n", T0)
b.listen += ["0.0.0.0:6003", "0.0.0.0:9999"]; assert b.tick() == ["port-9999"], b.got
# UDP too, but only a socket that is still there at the next check
b = Box(); b.udp.append("0.0.0.0:5353"); assert b.tick() == [] and b.tick() == ["port-udp-5353"] and b.tick() == ["port-udp-5353"], b.got

# #6441: a socket bound to the loopback interface, and Tailscale's own socket on the tailnet interface, are not open to the public
TS = " cgroup:/system.slice/tailscaled.service"
b = Box(); b.listen += ["0.0.0.0%lo:8053", "[::]%lo:8054", "100.101.102.103:41001" + TS, "[fd7a:115c:a1e0::1]:41002" + TS, "100.101.102.103%tailscale0:41003" + TS]
b.udp += ["0.0.0.0%lo:8055", "100.101.102.103:41004" + TS]
assert b.tick() == [] and b.tick() == [], b.got
# ... a public listener still alarms: another program on the tailnet address, Tailscale's own on a public address, the same without the tailnet interface
for line in ("100.101.102.103:9001", "100.101.102.103:9001 cgroup:/system.slice/nginx.service", "0.0.0.0:9001" + TS, "0.0.0.0%eth0:9001", "203.0.113.5:9001" + TS):
    b = Box(); b.listen.append(line); assert b.tick() == ["port-9001"], (line, b.got)
b = Box(); b.tailnet = []; b.listen.append("100.101.102.103:9001" + TS); assert b.tick() == ["port-9001"], b.got

# #6441: the outgoing tunnel's and Tailscale's UDP sockets (new port numbers on every restart) and Tailscale's standard port 41641 are not told
def proc(name): return f' users:(("{name}",pid=812,fd=9))'
b = Box(); b.udp += ["0.0.0.0:34801" + proc("cloudflared"), "[::]:35079" + proc("tailscaled"), "*:47308" + proc("cloudflared"), "0.0.0.0:49516" + proc("tailscaled"), "0.0.0.0:41641", "[::]:41641"]
assert b.tick() == [] and b.tick() == [], b.got
# ... an unknown public listener still is: another or no program over UDP, and over TCP also these programs and this port
for line in ("0.0.0.0:9002", "0.0.0.0:9002" + proc("nginx"), "0.0.0.0:9002" + proc("cloudflared-x")):
    b = Box(); b.udp.append(line); assert b.tick() == [] and b.tick() == ["port-udp-9002"], (line, b.got)
for line, key in (("0.0.0.0:9003" + proc("cloudflared"), "port-9003"), ("0.0.0.0:41641", "port-41641")):
    b = Box(); b.listen.append(line); assert b.tick() == [key], (line, b.got)

# #6670: ss omits the process name for another user's tunnel.
b = Box()
tunnel_group = "/user.slice/user-1001.slice/user@1001.service/app.slice/manager-t3.service"
b.put("proc/sys/net/ipv4/ip_local_port_range", "32768\t60999\n", T0)
b.put("sys/fs/cgroup" + tunnel_group + "/cgroup.procs", "991\n", T0)
b.put("proc/991/comm", "cloudflared\n", T0)
b.udp.append("0.0.0.0:34801 cgroup:" + tunnel_group)
assert b.tick() == [] and b.tick() == [], b.got
b.listen.append("0.0.0.0:34802 cgroup:" + tunnel_group)
b.udp.append("0.0.0.0:9004 cgroup:" + tunnel_group)
b.udp.append("0.0.0.0:34803 cgroup:" + tunnel_group + proc("nginx"))
other_group = tunnel_group.replace("user-1001.slice", "user-1002.slice")
b.put("sys/fs/cgroup" + other_group + "/cgroup.procs", "992\n", T0)
b.put("proc/992/comm", "cloudflared-x\n", T0)
b.udp.append("0.0.0.0:34804 cgroup:" + other_group)
assert b.tick() == ["port-34802"], b.got
assert b.tick() == ["port-34802", "port-udp-9004", "port-udp-34803", "port-udp-34804"], b.got

# backup age: none set up, or old and the backup step has not told it itself
b = Box(); b.backup = {}; assert b.tick() == ["backup"], b.got
b = Box(); b.backup = {"checked_at": T0 - 3 * 86400}; assert b.tick() == ["backup"], b.got
b = Box(); b.backup = {"checked_at": T0 - 3 * 86400, "alarmed": True}; assert b.tick() == [], "already told by the backup step"

# the weekly security re-check: each drift line is told once; a report that stopped coming too
b = Box(); b.drift("WOULD ufw: on, incoming closed\n"); assert len(b.tick()) == 1 and b.got[0][0].startswith("drift-") and "ufw: on" in b.got[0][1], b.got
assert len(b.tick()) == 1
b.drift("WOULD ufw: on, incoming closed\nNOTE unexpected SSH key in authorized_keys: SHA256:abc\n")
assert len(b.tick()) == 2 and "SSH key" in b.got[1][1], "a later finding is told while the first still stands"
b = Box(); b.drift("NOTE also open, an older rule that is kept: ufw allow 80/tcp\nnothing to change\n"); assert b.tick() == [], b.got
b = Box(); b.drift("nothing to change\n", at=T0 - 9 * 86400); assert b.tick() == ["drift-late"] and "did not run" in b.got[0][1], b.got
b = Box(); (b.root / "etc/factory-harden/drift").unlink(); assert b.tick() == [], "the first week has no report yet"
assert b.tick(9 * 24 * 60) == ["drift-late"], b.got

# an alarm that was not sent is tried again; a check that cannot run keeps what was told and claims nothing
b = Box(); b.listen.append("0.0.0.0:8080"); b.delivered = False; b.tick(); b.delivered = True; assert b.tick() == ["port-8080"]
ok = b.run; b.run = lambda a: (127, ""); b.tick(); b.run = ok; assert b.tick() == ["port-8080"], b.got

# #6504 a restart that waits: told after 48 hours, once; a reboot (the file is gone) ends it. Ubuntu rewrites the file at every new update
b = Box(); b.put("var/run/reboot-required", "*** System restart required ***\n", T0 + 900)
assert b.tick() == [] and b.tick(47 * 60) == [], b.got
b.put("var/run/reboot-required", "*** System restart required ***\n", b.t)          # touched again: the wait did not start over
assert b.tick(2 * 60) == ["restart"] and b.tick() == ["restart"] and "restart" in b.got[0][1], b.got
(b.root / "var/run/reboot-required").unlink(); b.tick(); b.put("var/run/reboot-required", "x\n", b.t)
assert b.tick() == ["restart"] and b.tick(49 * 60) == ["restart", "restart"], "a new wait is a new alarm, after its own 48 hours"
b = Box(); b.put("var/run/reboot-required", "x\n", T0 - 3 * 86400); assert b.tick() == ["restart"], "it waited before the first look"

# #6504 a new system version: asked once a week, told once per version
def asked(b): return b.calls.count("env LC_ALL=C do-release-upgrade -c")
def offer(v): return 0, f"Checking for a new Ubuntu release\nNew release '{v}' available.\nRun 'do-release-upgrade' to upgrade to it.\n"
WEEK = 7 * 24 * 60
b = Box(); b.weekly = "nothing to change\n"; assert b.tick() == [] and b.tick() == [] and asked(b) == 1
b.release = offer("26.04.1 LTS"); assert b.tick() == [] and asked(b) == 1, "not before a week"
assert b.tick(WEEK) == ["release-26.04.1"] and "26.04.1" in b.got[0][1], b.got
assert b.tick(WEEK) == ["release-26.04.1"] and b.tick(WEEK) == ["release-26.04.1"] and asked(b) == 4, "told once"
b.release = (1, "Checking for a new Ubuntu release\nFailed to connect to https://changelogs.ubuntu.com/meta-release-lts\n")
n = asked(b); b.tick(WEEK); b.tick(); assert asked(b) == n + 1 and b.got == b.got[:1], "no clear answer: asked again the next day"
b.release = offer("26.04.1 LTS"); b.tick(24 * 60); assert len(b.got) == 1, "the same version after a failed look is not told again"
b.release = offer("28.04 LTS"); assert b.tick(WEEK)[-1] == "release-28.04", b.got
# an alarm that was not sent is tried again at the next check, not a week later
b = Box(); b.release = offer("26.04.1 LTS"); b.delivered = False; b.tick(); b.delivered = True; assert b.tick() == ["release-26.04.1"] and asked(b) == 1
# no such command (Debian): silent
b = Box(); b.release = (127, ""); assert b.tick() == [] and b.tick(WEEK) == [], b.got

# #6504 the three readings in one command, read only
import contextlib, io
def said(fn):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): code = fn()
    return code, out.getvalue()
def harmless(calls):
    """Nothing that was run can change the system: the version command only with -c, apt only simulated, no restart."""
    for c in calls:
        assert "do-release-upgrade" not in c or c.endswith("do-release-upgrade -c"), c
        assert not c.startswith(("apt ", "apt-get ", "dist-upgrade", "reboot", "shutdown", "do-")) or c.startswith("apt-get -s "), c
        assert not any(w in c.split() for w in ("dist-upgrade", "reboot", "restart", "enable", "disable", "start", "stop")), c
b = Box(); b.pending, b.release = ["openssl"], offer("26.04.1 LTS"); b.put("var/run/reboot-required", "x\n", T0 - 3 * 3600)
before = sorted(str(p) for p in b.root.rglob("*"))
code, out = said(lambda: S.main(["--read"], run=b.run, root=b.root, now=T0))
assert code == 0 and "install by themselves: yes" in out and "1 pending" in out and "waiting for 3 h" in out and "26.04.1 LTS" in out, out
assert sorted(str(p) for p in b.root.rglob("*")) == before; harmless(b.calls)
b = Box(); b.auto = ("1", "0"); code, out = said(lambda: S.main(["--read"], run=b.run, root=b.root, now=T0))
assert "install by themselves: NO" in out and "restart waiting: no" in out and "offered: none" in out, out
b.run = lambda a: (127, ""); code, out = said(lambda: S.main(["--read"], run=b.run, root=b.root, now=T0))
assert out.count("not known") == 2, out

# #6504 preparing a new version: the dry run changes nothing; the real run takes the backup and writes the plan; neither starts the upgrade
import upgrade_prep as U
b = Box(); b.release = offer("26.04.1 LTS"); b.put("etc/apt/sources.list.d/tailscale.list", "deb x\n", T0)
def prep(*argv): return said(lambda: U.main(list(argv), run=b.run, root=b.root, runs=b.runs, now=T0))
code, out = prep("--check")
assert code == 0 and not any("drive.py" in c for c in b.calls) and not (b.runs / U.PLAN).exists(), (code, out)
for must in ("26.04.1 LTS", "snapshot", "way back", "no downgrade", "may break", "Python 3.12.3", "tailscale.list", "play-data-pull.timer",
             "factory stands", "2 h", "not measured", "never starts the upgrade", "DRY RUN"):
    assert must in out, (must, out)
harmless(b.calls)
code, out = prep()
assert code == 0 and any("drive.py upload" in c for c in b.calls) and "backup: done" in (b.runs / U.PLAN).read_text(encoding="utf-8"), (code, out)
harmless(b.calls)
b.drive = 1; code, out = prep()
assert code == 1 and "NOT READY" in out and "NOT READY" in (b.runs / U.PLAN).read_text(encoding="utf-8"), (code, out)
drive_run = b.run
b.run = lambda argv: (0, "on Drive and checked: 1.0 MB\nmuch smaller, nothing was pruned. This run: 2 files\n") if argv[-1] == "upload" else drive_run(argv)
code, out = prep()
saved = (b.runs / U.PLAN).read_text(encoding="utf-8")
assert code == 1 and all("NOT READY" in plan and "much smaller" in plan and "backup: done" not in plan
                         for plan in (saved, out)), (code, out)
assert "full backup" not in saved and "Restore logins, tokens and play data by hand on the new server." in saved, saved
assert said(lambda: U.main(["--upgrade"], run=b.run, root=b.root, runs=b.runs))[0] == 2

# wired into the watchdog, on its own thread
sys.argv.append("--dry-run")
import watchdog as W, alerts, alarm_names
assert "server_tick" in W.BG_STEPS and W.STEP_LIMITS.get("server_tick") == 240
assert 'bg_step("server_tick", server_tick)' in (HERE.parent / "runner" / "watchdog.py").read_text(encoding="utf-8")
assert "SERVER-CHECK" in alerts.INSTANT_RULES and "SERVER-CHECK" in (HERE.parent / "runner" / "alarm_names.py").read_text(encoding="utf-8")
print("test_selfcheck: OK")

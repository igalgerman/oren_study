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
    def put(self, rel, text, at):
        p = self.root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); os.utime(p, (at, at))
    def drift(self, text, at=None): self.put("etc/factory-harden/drift", text, self.t if at is None else at)
    def run(self, argv):
        line = " ".join(argv); self.calls.append(line)
        if line.startswith("systemctl --user restart"):
            if self.heals: self.user_failed.remove(argv[-1])
            return 0, ""
        if line.startswith("systemctl --user"): return 0, "".join(f"{u} loaded failed failed x\n" for u in self.user_failed)
        if line.startswith("systemctl"): return 0, "".join(f"{u} loaded failed failed x\n" for u in self.failed)
        if line.startswith("apt-get -s"): return 0, "".join(f"Inst {p} [1] (2 Debian-Security:13/stable-security [amd64])\n" for p in self.pending) + "Inst vim [1] (2 Debian:13/stable [amd64])\n"
        if argv[0] == "ip":
            if not self.tailnet: return 1, ""             # no tailscale0 on this server
            return 0, "".join(f"3: tailscale0    {'inet6' if ':' in a else 'inet'} {a} scope global tailscale0\\       valid_lft forever\n" for a in self.tailnet)
        if argv[0] == "ss": assert "--cgroup" in argv and "-p" in argv, "ss names the owner of a socket only when asked"
        if argv[0] == "ss": return 0, "".join(f"LISTEN 0 128 {a} 0.0.0.0:*\n" for a in (self.listen if argv[-1] == "-ltn" else self.udp))
        if "diskwatch.py" in line: self.calls.append("SWEEP"); return 0, ""
        raise AssertionError(f"unknown command: {line}")
    def alarm(self, rule, subject, text):
        if not self.delivered: return "deferred"
        assert rule == "SERVER-CHECK" and "\n" not in text, (rule, text)
        self.got.append((subject, text)); return "told"
    def tick(self, minutes=15, watch=True):
        self.t += minutes * 60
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

# wired into the watchdog, on its own thread
sys.argv.append("--dry-run")
import watchdog as W, alerts, alarm_names
assert "server_tick" in W.BG_STEPS and W.STEP_LIMITS.get("server_tick") == 240
assert 'bg_step("server_tick", server_tick)' in (HERE.parent / "runner" / "watchdog.py").read_text(encoding="utf-8")
assert "SERVER-CHECK" in alerts.INSTANT_RULES and "SERVER-CHECK" in (HERE.parent / "runner" / "alarm_names.py").read_text(encoding="utf-8")
print("test_selfcheck: OK")

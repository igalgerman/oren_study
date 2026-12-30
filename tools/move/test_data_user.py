#!/usr/bin/env python3
"""#5516: the play log on a server. data_user.py makes a separate user with a closed folder, its own read key and its own timers; data_jobs.py runs one job and
lets nothing from play reach its own output (the journal, which the factory user may read). A fake server: a temp root and fake commands.
Run: python3 tools/move/test_data_user.py"""
import contextlib, io, os, stat, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="data-home-"); os.environ.pop("LOG_READ_KEY", None)
os.environ["OREN_ENV"] = os.path.join(os.environ["OREN_HOME"], "no.env")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import data_jobs as J, data_user as D

U = D.USER
JOBS = ("archive", "digest", "health", "review", "weekly")

class Server:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="server-")); self.users = {"factory": {"factory"}}; self.sudo = ""; self.user_sudo = {}; self.claude = True
        self.changes, self.owner, self.enabled = [], {}, set(); self.main, self.head = "a" * 40, ""      # the newest main, the version of its copy
    def p(self, path): return self.root / str(path).lstrip("/")
    def put(self, path, text, mode=0o644):
        p = self.p(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); p.chmod(mode); return p
    def mode(self, path): return stat.S_IMODE(self.p(path).stat().st_mode)
    def files(self): return {str(p.relative_to(self.root)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in self.root.rglob("*") if p.is_file()}
    def run(self, argv):
        line = " ".join(argv)
        if argv[:2] == ["id", "-nG"]: return (0, " ".join(sorted(self.users[argv[2]]))) if argv[2] in self.users else (1, "no such user")
        if argv[:4] == ["sudo", "-n", "-l", "-U"]: return 0, self.sudo if argv[4] == "factory" else self.user_sudo.get(argv[4], "")
        if argv[0] == "useradd": self.users[argv[-1]] = {argv[-1]}; self.changes.append(line); return 0, ""
        if argv[0] == "install":      # install -d -o U -g U -m MODE path
            p = self.p(argv[-1]); p.mkdir(parents=True, exist_ok=True); p.chmod(int(argv[-2], 8)); self.owner[argv[-1]] = argv[3]; self.changes.append(line); return 0, ""
        if argv[0] == "chown": self.owner[argv[-1]] = argv[1].split(":")[0]; return 0, ""
        if argv[:3] == ["runuser", "-u", U]:
            rest = argv[4:]
            if rest[:2] == ["git", "clone"]: self.put(rest[-1] + "/.git/HEAD", "ref"); self.head = self.main; self.changes.append(line); return 0, ""
            if rest[:3] == ["git", "-C", D.CODE]:
                if rest[3] == "ls-remote": return 0, f"{self.main}\trefs/heads/main\n" if self.main else ""
                if rest[3] == "rev-parse": return 0, self.head + "\n"
                if rest[3] == "fetch": self.changes.append(line); return 0, ""
                if rest[3] == "checkout": self.head = rest[-1]; self.changes.append(line); return 0, ""
            if rest[0] == "sh": return (0, "/usr/local/bin/claude") if self.claude else (1, "")
        if argv[:2] == ["systemctl", "daemon-reload"]: return 0, ""
        if argv[:2] == ["systemctl", "is-enabled"]: return (0, "enabled") if argv[2] in self.enabled else (1, "disabled")
        if argv[:3] == ["systemctl", "enable", "--now"]: self.enabled.add(argv[3]); self.changes.append(line); return 0, ""
        if argv == ["systemctl", "reset-failed", "play-data-saves-copy.service"]:
            self.changes.append(line)
            return 0, ""
        if argv == ["systemctl", "start", "play-data-saves-copy.service"]:
            if self.changes[-1] != "systemctl reset-failed play-data-saves-copy.service":
                return 1, "start limit hit"
            self.changes.append(line)
            return 0, ""
        raise AssertionError(f"unknown command: {line}")
    def setup(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = D.main(["--factory", "factory", *args], run=self.run, root=self.root, euid=0, url="https://example.invalid/o/r.git")
        assert got == code, (got, out.getvalue())
        return out.getvalue()

# 1. a dry run changes nothing and says what would be done
s = Server(); out = s.setup("--check", code=1)
assert s.files() == {} and s.changes == [] and "WOULD " in out, out
# 2. a run: the user, a closed folder, its own copy of the code, a timer for each job; what only the owner can put in is named
out = s.setup(code=1)
assert U in s.users and U not in s.users["factory"]
assert s.mode(D.HOME) == 0o700 and s.mode(D.PRIVATE) == 0o700 and s.owner[D.HOME] == U and s.owner[D.PRIVATE] == U
assert s.p(D.CODE + "/.git/HEAD").exists()
for job in JOBS:
    unit = s.p(f"/etc/systemd/system/play-data-{job}.service").read_text()
    for must in (f"User={U}", "UMask=0077", "NoNewPrivileges=true", "PrivateTmp=true", f"EnvironmentFile=-{D.KEY}", f"data_jobs.py {job}", "TZ=Asia/Jerusalem", f"OREN_HOME={D.PRIVATE}"):
        assert must in unit, (job, must, unit)
    assert "OnCalendar=" in s.p(f"/etc/systemd/system/play-data-{job}.timer").read_text() and f"play-data-{job}.timer" in s.enabled
PARENT = D.PARENT
assert "login" in out and PARENT in out, out
# 3. with the login ready, only the parent key is required.
s.put(D.HOME + "/.claude/.credentials.json", "{}", 0o600)
setup = D.Setup("factory", False, s.run, s.root, "https://example.invalid/o/r.git")
missing = setup.missing()
assert len(missing) == 1 and missing[0].startswith("MISSING the parent key") and D.KEY not in missing[0], missing
out = s.setup(code=1)
assert [line for line in out.splitlines() if line.startswith("MISSING")] == missing, out
s.put(PARENT, "parent-xyz", 0o600)
assert setup.missing() == []
assert s.setup("--check") == "nothing to change\n"
assert s.setup() == "nothing to change\n"
# Both files still get closed to all but the data user when present.
s.put(D.KEY, "LOG_READ_KEY=abc\n", 0o644); s.put(PARENT, "parent-xyz", 0o644)
out = s.setup()
assert s.mode(D.KEY) == 0o600 and s.owner[D.KEY] == U and "abc" not in out, out
assert s.mode(PARENT) == 0o600 and s.owner[PARENT] == U and "parent-xyz" not in out, out
before = (s.files(), list(s.changes))
assert "nothing to change" in s.setup() and (s.files(), s.changes) == before
# 3b. #5980: no job fetches code; a newer main changes nothing until --update, and with --check that only says what it would do
for job in (*JOBS, "saves-copy"):
    unit = s.p(f"/etc/systemd/system/play-data-{job}.service").read_text(); assert "git" not in unit and "ExecStartPre" not in unit, unit
s.main = "b" * 40
assert "nothing to change" in s.setup() and s.head == "a" * 40
done = list(s.changes); out = s.setup("--check", "--update", code=1)
assert "WOULD code aaaaaaaaaa -> bbbbbbbbbb" in out and s.head == "a" * 40 and s.changes == done, out
out = s.setup("--update"); assert "CHANGED code aaaaaaaaaa -> bbbbbbbbbb" in out and s.head == "b" * 40, out
assert "nothing to change" in s.setup("--update")
s.main = ""; out = s.setup("--update", code=1); assert "FAILED" in out and s.head == "b" * 40, out
# a unit from before, which still fetches code, is replaced by a plain run
s.main = "c" * 40
for job in ("archive", "saves-copy"):
    u = f"/etc/systemd/system/play-data-{job}.service"; s.put(u, s.p(u).read_text().replace("ExecStart=", "ExecStartPre=-/usr/bin/git pull\nExecStart="))
out = s.setup()
for job in ("archive", "saves-copy"):
    assert f"CHANGED unit play-data-{job}.service" in out and "ExecStartPre" not in s.p(f"/etc/systemd/system/play-data-{job}.service").read_text(), out
assert s.head == "b" * 40
# 4. every way the factory user could read it: refused, nothing changed
for spoil, word in ((lambda s: s.users.__setitem__("factory", {"factory", U}), "group"),
                    (lambda s: setattr(s, "sudo", "(ALL) NOPASSWD: ALL"), "sudo"),
                    (lambda s: s.users.__setitem__("factory", {"factory", "root"}), "group"),
                    (lambda s: s.users.__setitem__("factory", {"factory", "docker"}), "docker"),      # #5260: both give root
                    (lambda s: s.users.__setitem__("factory", {"factory", "lxd"}), "lxd")):
    s = Server(); spoil(s); out = s.setup(code=1)
    assert "FAILED" in out and word in out and s.changes == [] and s.files() == {}, out
# #5260: the Codex rule (codex.md: start programs as the Codex user only) is fine; anything wider, or a Codex user that could read the data itself, is not
TOP = "Matching Defaults entries for factory on box:\n    env_reset\n\nUser factory may run the following commands on box:\n"
RULE = "    (codex) NOPASSWD: ALL\n"
def codex(sudo, groups=("codex",), codex_sudo=""):
    s = Server(); s.users["codex"] = set(groups); s.sudo, s.user_sudo["codex"] = TOP + sudo, codex_sudo; return s

def agy(sudo, groups=("agy",), agy_sudo=""):
    s = codex(sudo)
    s.users["agy"] = set(groups)
    s.user_sudo["agy"] = agy_sudo
    return s

AGY_RULE = "    (agy) NOPASSWD: ALL\n"
for rules in (RULE + AGY_RULE, AGY_RULE, RULE, ""):
    s = agy(rules)
    out = s.setup(code=1)
    assert U in s.users and "FAILED" not in out, out  # exit 1 = the owner's key is still missing
for bad in (codex(RULE + "    (root) NOPASSWD: ALL\n"), codex("    (codex) NOPASSWD: ALL, (root) ALL\n"), codex("    (codex) NOPASSWD: ALL,\n        (root) ALL\n"), codex("    (codex, root) NOPASSWD: ALL\n"),
            codex("    (codex : root) NOPASSWD: ALL\n"), codex("    (ALL) NOPASSWD: ALL\n"), codex(RULE, ("codex", "docker")), codex(RULE, ("codex", U)), codex(RULE, codex_sudo="    (ALL) NOPASSWD: ALL\n"),
            codex(RULE, codex_sudo=RULE)):
    out = bad.setup(code=1); assert "FAILED" in out and bad.changes == [] and bad.files() == {}, (bad.sudo, bad.user_sudo, out)

for rule in ("(root) NOPASSWD: ALL", "(ALL) NOPASSWD: ALL", "(agy, root) NOPASSWD: ALL",
             "(agy : root) NOPASSWD: ALL", "(agy) NOPASSWD: ALL, (root) ALL"):
    s = agy(RULE + f"    {rule}\n")
    out = s.setup(code=1)
    assert "FAILED factory" in out and rule in out and s.changes == [] and s.files() == {}, out
for group in (U, "root", "disk", "docker", "lxd"):
    s = agy(RULE + AGY_RULE, groups=("agy", group))
    out = s.setup(code=1)
    assert f"FAILED agy is in the group {group}" in out and s.changes == [] and s.files() == {}, out
for rule in ("(root) NOPASSWD: ALL", "(codex) NOPASSWD: ALL", "(agy) NOPASSWD: ALL"):
    s = agy(RULE + AGY_RULE, agy_sudo=f"    {rule}\n")
    out = s.setup(code=1)
    assert "FAILED agy" in out and rule in out and s.changes == [] and s.files() == {}, out
s = Server(); out = io.StringIO()
with contextlib.redirect_stdout(out): assert D.main(["--factory", U], run=s.run, root=s.root, euid=0, url="x") == 1
assert s.changes == []
# 5. the factory user holding the read key is named
s = Server(); held = f"/home/factory/{D.playlog.HOME.name}/diag.key"; s.put(held, "k")
out = s.setup(code=1); assert held in out and "factory must not hold" in out, out
print("ok setup and permissions")

# ---------- the jobs ----------
HOME = Path(os.environ["OREN_HOME"]); SECRET = "Zorblat said a private thing 42 minutes"
calls = []
def fake(argv, stdin=None, timeout=0):
    calls.append((argv, stdin)); return fake.rc, SECRET
def job(name, rc=0):
    fake.rc = rc; out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): got = J.main([name], run=fake, now=1_800_000_000.0)
    return got, out.getvalue()
# 6. no key: the job fails in one line and runs nothing
got, out = job("archive"); assert got == 1 and "failed (no key," in out and calls == [], (got, out)
os.environ["LOG_READ_KEY"] = "read-only-key"
# 7a. #5698: the hourly health job runs, but counts as failed while the parent key or the Claude login is missing, so the owner's card stays open
os.environ["HOME"] = str(HOME)
for path, what in ((HOME / "diag.key", "no parent key"), (HOME / ".claude" / ".credentials.json", "no Claude login")):
    del calls[:]; got, out = job("health")
    assert got == 1 and what in out and len(out.splitlines()) == 1 and len(calls) == 1 and "Zorblat" not in out, (got, out)
    assert job("archive")[0] == 0, "the other jobs do not depend on it"
    path.parent.mkdir(exist_ok=True); path.write_text("secret-value", encoding="utf-8")
# 7. every job accepts the parent key alone; output stays private except for the job status
del os.environ["LOG_READ_KEY"]
for name in JOBS:
    del calls[:]; got, out = job(name)
    assert got == 0 and out.strip() == f"play-data job {name}: ok", (name, out)
    log = HOME / "logs" / f"{name}.log"
    assert SECRET in log.read_text() and stat.S_IMODE(log.stat().st_mode) == 0o600 and stat.S_IMODE(log.parent.stat().st_mode) == 0o700
    argv = calls[0][0]; assert "gh" not in argv[0] and not any("secret-value" in a for a in argv), argv
    got, out = job(name, rc=7); assert got == 1 and out.strip() == f"play-data job {name}: failed (error type unknown, exit 7)", out
assert list((HOME / "reports").glob("game-retro-*.md")) and list((HOME / "reports").glob("game-health-*.md"))
# 8. a crash says its type only
def boom(*a, **k): raise OSError(SECRET)
out = io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): assert J.main(["archive"], run=boom, now=1_800_000_000.0) == 1
assert "failed (error type OSError)" in out.getvalue() and "Zorblat" not in out.getvalue(), out.getvalue()
# 8b. #6441: the reason is one of a closed list, taken only from the known lines of the output; nothing else of it reaches the journal
def line(out_of_job, rc=1):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): assert J.main(["digest"], run=lambda *a: (rc, out_of_job), now=1_800_000_000.0) == 1
    return buf.getvalue().strip().removeprefix("play-data job digest: ")
for reason in ("no key", "read failed", "delivery failed", "error type NoReport"):
    assert line(f"{SECRET}\nplay-data-reason: {reason}\n") == f"failed ({reason})", reason
for bad in (f"play-data-reason: {SECRET}", "play-data-reason: error type Zorblat", f"he said play-data-reason: read failed, {SECRET}", SECRET, f"ValueError: {SECRET}"):
    assert line(bad, rc=3) == "failed (error type unknown, exit 3)", bad
trace = 'Traceback (most recent call last):\n  File "x.py", line 1, in <module>\n'
assert line(trace + f"KeyError: '{SECRET}'\n") == "failed (error type KeyError)"
assert line(trace + f"json.decoder.JSONDecodeError: {SECRET}\n") == "failed (error type JSONDecodeError)"
assert line(trace + f"Zorblat: {SECRET}\n") == "failed (error type unknown, exit 1)"
assert line("", rc=124) == "failed (error type TimeoutExpired)"
# 8c. the real child processes say their reason (a test never reaches the play log: the read fails)
for name in ("digest", "archive"):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): assert J.main([name], now=1_800_000_000.0) == 1
    assert buf.getvalue().strip() == f"play-data job {name}: failed (read failed)", (buf.getvalue(), (HOME / "logs" / f"{name}.log").read_text())
# 9. the days: the archive and the digest take yesterday, the review takes the day of its 23:30 slot, also when it runs late (#5260)
del calls[:]; job("archive"); job("digest"); job("review")
import time
today, yday = (time.strftime("%Y-%m-%d", time.localtime(1_800_000_000.0 - d)) for d in (0, 86400))
assert calls[0][0][-2:] == ["day", yday] and calls[1][0][-2:] == ["day", yday] and calls[2][0][-2:] == ["report", yday], calls
import game_retro
slot = game_retro.slot_ts(1_800_000_000.0); assert J.command("review", slot + 5)[0][-1] == yday and J.command("review", slot + 9 * 3600)[0][-1] == yday and J.command("review", slot + 9 * 3600)[2] == game_retro.drop_name(yday), "on time and nine hours late: the same day"
# 10. #6180: the two reviews print their report through the one model call: the prompt of that day, exit 1 and no report when there is no whole answer
import claude_call as CC, claude_fake as CF, game_retro as G, game_health_weekly as W
for mod, args, say in ((G, ["report", today], today), (W, ["report", "2027-W03", today], "Week 2027-W03")):
    for fake, rc in ((CF.Fake("the report"), 0), (CF.Fake("half a rep", stop_reason="max_tokens"), 1)):
        CC.RUN = fake; out = io.StringIO()
        with contextlib.redirect_stdout(out): got = mod.main(args)
        assert got == rc and (out.getvalue() == "the report\n") == (rc == 0) and "half" not in out.getvalue() and say in fake.calls[0][1]["input"], (mod.__name__, got, out.getvalue())
    CC.RUN = CF.Fake("half a rep", stop_reason="max_tokens"); err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()): mod.main(args)
    assert "play-data-reason: error type NoReport" in err.getvalue().splitlines(), err.getvalue()
    with contextlib.redirect_stderr(io.StringIO()): assert mod.main([]) == mod.main(["report", "--x"]) == 2, "anything else is refused"
CC.RUN = None
import game_health_tick as GT
real_tick = GT.tick
for result, rc, want in (({"ok": False, "error": "URLError"}, 1, ["play-data-reason: error type URLError"]), ({"ok": True}, 0, []), ({"ok": False, "skipped": "no key"}, 0, [])):
    GT.tick = lambda **k: result; err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()): assert GT.main([]) == rc
    assert err.getvalue().splitlines() == want, (result, err.getvalue())
GT.tick = real_tick
print("ok jobs")

# #6165: the daily saves service runs the backup directly as the private user.
s = Server()
s.setup(code=1)
assert "play-data-saves-copy.timer" in s.enabled
service = s.p("/etc/systemd/system/play-data-saves-copy.service").read_text()
assert "User=play-data\n" in service and "UMask=0077\n" in service
assert "ExecStart=/usr/bin/python3 -B /home/play-data/code/tools/saves_copy.py\n" in service
assert "EnvironmentFile=" not in service
assert all(line in service.splitlines() for line in ("Restart=on-failure", "RestartSec=45s",
                                                     "StartLimitIntervalSec=15min", "StartLimitBurst=3"))
timer = s.p("/etc/systemd/system/play-data-saves-copy.timer").read_text()
assert "OnCalendar=*-*-* 06:40 Asia/Jerusalem\nPersistent=true\nOnBootSec=2min" in timer
print("ok: daily saves timer")

# The card's single command invokes the established hidden-prompt installer as
# play-data, then starts the backup. Its dry run invokes neither.
prompts = []
args = ["--factory", "factory", "--saves-copy"]
opts = dict(run=s.run, root=s.root, euid=0, url="https://example.invalid/o/r.git",
            interactive=lambda argv: prompts.append(argv) or 0)
with contextlib.redirect_stdout(io.StringIO()):
    assert D.main([*args, "--check"], **opts) == 0
    assert not prompts and "systemctl start play-data-saves-copy.service" not in s.changes
    assert D.main(args, **opts) == 0
assert len(prompts) == 1 and prompts[0][:4] == ["runuser", "-u", "play-data", "--"]
assert f"OREN_HOME={D.PRIVATE}" in prompts[0] and prompts[0][-1].endswith("2635_cf_read_token.py")
assert s.changes[-1] == "systemctl start play-data-saves-copy.service"

#!/usr/bin/env python3
"""#6183 the Antigravity CLI (`agy`) on the server: runs as its own user, version + login + kept login + AI credits off in one check, one run at a
time, the daily update with roll back. Only the start as the other user, the download and the clock are faked. Run: python3 tools/runner/test_agy_launch.py"""
import contextlib, hashlib, io, json, os, subprocess, sys, tarfile, tempfile, time
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
if os.name == "nt": print("skipped: agy runs on the Linux server"); sys.exit(0)
import agy_launch as A, tool_update as T

box = Path(tempfile.mkdtemp(prefix="agy-")); home = box / "home"; opt = box / "opt"; cfgp = box / "agy.json"
os.environ["AGY_SETTINGS"] = str(cfgp)
home.mkdir()

class Sys(A.System):
    """The real lock and the real scripts of the check (on a temp home); agy itself is a fake that refuses a start without the fixed environment."""
    signed, broken, uid = True, (), 4242
    models = b"gemini-4-neon-medium gemini-4-neon-high gemini-4-hydrogen-medium gemini-4-hydrogen-high"
    usage_rc, usage = 0, json.dumps({"account": "someone@example.com", "weekly": {"usedPct": 73, "resetsAt": "2031-01-02T03:04:05Z"}, "models": [{"name": "m-secret", "left": 0.5}, {"name": "m2", "left": None, "off": True}],
                                     "by": {"other@example.com": 9}}).encode()
    def __init__(self): self.ran = []
    def account(self, user): return (self.uid, str(home)) if user == "agy" else None
    def boot(self): return self.boot_id
    boot_id = "boot-1"
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        self.home(user); self.ran.append((user, list(line)))
        env = {k: v for k, v in (a.split("=", 1) for a in line[1:] if a.startswith("AGY_"))}
        assert line[0] == "/usr/bin/env" and env == {"AGY_CLI_DISABLE_AUTO_UPDATE": "true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "true"}, line
        rest = line[1 + len(env):]
        if rest[0].endswith("python3"):
            p = subprocess.run([sys.executable, *rest[1:]], capture_output=True, env={"HOME": str(home)}); return p.returncode, p.stdout, p.stderr, False
        v = Path(rest[0]).parent.name
        if rest[1:] == ["--version"]: return 0, f"agy version {v}\n".encode(), b"", False
        if rest[1:] == ["login", "--status"]:
            if v in self.broken: return 1, b"", b"", False
            return (0 if self.signed else 1), b"Signed in as someone@example.com\n", b"", False
        if rest[1:] == ["models"]: return 0, self.models, b"", False
        if rest[1:] == ["usage", "--help"]: return 0, b"Usage: agy usage [--json]\n", b"", False
        if rest[1:] == ["usage", "--json"]: return self.usage_rc, self.usage, b"boom someone@example.com\n" if self.usage_rc else b"", False
        raise AssertionError(f"unknown agy call {rest}")
    def terminal(self, argv, cwd): self.ran.append(("terminal", argv)); self.signed = True; token(); return 0

def token(data="x"): f = home / ".gemini/antigravity-cli/antigravity-oauth-token-unified"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(data)
def exe(v): p = opt / v / "agy"; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"PROG " + v.encode()); return p
def setting(p): cfgp.write_text(json.dumps({"user": "agy", "agy": str(p), "keep": 1}))
def go(s, *argv):
    said = []; rc = A.main(list(argv), system=s, say=said.append); return rc, "\n".join(said)

# not set up: no settings file = off, nothing started
s = Sys(); assert not A.set_up(); rc, out = go(s, "check"); assert rc == 1 and "settings" in out and not s.ran, out

# the program must be closed to its user: the test user owns the temp folder, so that one answer is given by the real probe and then opened
setting(exe("1.6.0")); s = Sys(); token()
real_probe = A.probe
assert real_probe(A.load_settings(), s)["open"] is (True), "a program its user can write is seen"
A.probe = lambda cfg, system: {**real_probe(cfg, system), "open": False, "groups": ["agy"]}

# AI credits: not proven off = FAIL; credits-off makes both settings false and keeps the rest; any "on" = FAIL
cli, app = home / ".gemini/antigravity-cli/settings.json", home / ".gemini/config/config.json"
rc, out = go(s, "check"); assert rc == 1 and "AI credits" in out, out
cli.write_text('{"model": "m", "useG1Credits": true}')
rc, out = go(s, "check"); assert rc == 1 and "AI credits" in out, out
rc, out = go(s, "credits-off"); assert rc == 0, out
assert json.loads(cli.read_text()) == {"model": "m", "useG1Credits": False} and json.loads(app.read_text())["userSettings"]["useAiCredits"] is False
rc, out = go(s, "check"); assert rc == 0 and out.startswith("PASS") and "1.6.0" in out and "AI credit overages off" in out, out
assert "@" not in out and all(u == "agy" for u, _ in s.ran), "no account name is printed, every start is as the agy user"
good = app.read_text()
for f, bad in ((app, '{"useAiCredits": true, "userSettings": {"useAiCredits": false}}'), (app, '{"userSettings": {"useAiCredits": true}}'), (app, "not json"),
               (cli, '{"useG1Credits": "off"}'), (cli, "{}")):
    was = f.read_text(); f.write_text(bad); rc, out = go(s, "check"); assert rc == 1 and "AI credits" in out, (bad, out)
    if bad == "not json": rc, out = go(s, "credits-off"); assert rc == 1 and f.read_text() == bad, "an unreadable settings file is not overwritten"
    f.write_text(was)

# the login: signed out = FAIL; signed in with nothing on disk (it would not survive) = FAIL
s.signed = False; rc, out = go(s, "check"); assert rc == 1 and "login" in out, out
assert go(s, "status")[0] == 1
s.signed = True; token(""); rc, out = go(s, "check"); assert rc == 1 and "not on disk" in out, out
rc, out = go(s, "status"); assert rc == 1 and "not on disk" in out, "a yes of --status without a login on disk is not signed in"
token(); assert go(s, "status") == (0, "signed in")
# ... and a restart since the login is seen by the machine's boot number
rc, _ = go(s, "login"); assert rc == 0 and s.ran[-1][0] == "terminal" and s.ran[-1][1][-2:] == ["login", "--no-browser"], s.ran[-1]
assert "AGY_CLI_DISABLE_AUTO_UPDATE=true" in s.ran[-1][1] and s.ran[-1][1][:5] == ["/usr/bin/sudo", "-n", "-u", "agy", "--"]
rc, out = go(s, "check"); assert rc == 0 and "no restart since the login" in out, out
s.boot_id = "boot-2"; rc, out = go(s, "check"); assert rc == 0 and "kept over a restart" in out, out

# #6603 exact non-model command and a missing configured model.
assert A.run(A.load_settings(), s, ["models"])[0] == 0
for args in (["models", "--help"], ["models", "-p", "hi"], ["--models"]):
    calls = len(s.ran)
    try: A.run(A.load_settings(), s, args)
    except A.Refused: assert len(s.ran) == calls
    else: raise AssertionError(args)
assert go(s, "models") == (0, "model names: ready (all configured names listed)")
s.models = s.models.replace(b"gemini-4-neon-high", b"gemini-4-neon-high-extra")
assert go(s, "models") == (1, "model names: missing (agy models did not list gemini-4-neon-high)")
del s.models

# #6603 report all prerequisites even when setup is missing, with no repair writes.
import agy_safety as S
ready_cfg = A.load_settings()
work = box / "work"
work.mkdir()
cfgp.write_text(json.dumps({**ready_cfg, "work": str(work)}))
cfg = A.load_settings()
s.usage = json.dumps({"command": {"data": {"groups": [{"buckets": [
    {"window": "weekly", "remaining_fraction": 0.9},
    {"window": "5h", "remaining_fraction": 0.8},
]}]}}}).encode()

class ReadinessSys(Sys):
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        if S.LOCKED in line:
            assert line[-1] == "read-only"
            gd = S.guard_dir(cfg)
            texts = {str(home / p): t for p, t in S.files(str(home), gd.parent).items()}
            texts.update({str(gd / p): t for p, t in S.parts().items()})
            return 0, json.dumps({p: ["locked", texts.get(p, "")] for p in json.loads(line[-2])}).encode(), b"", False
        if S.ASK in line:
            asked = json.loads(line[-1])
            return 0, json.dumps({"got": ["deny"] * (len(asked) - 1) + ["allow"]}).encode(), b"", False
        if "/usr/bin/test" in line:
            return 0, b"", b"", False
        return super().run_as(user, password, line, app, cwd, stdin, timeout, echo)

rs = ReadinessSys()
rs.usage = s.usage
proof_file = A.scrub.HOME / S.PROOF
proof_file.write_text(json.dumps({"key": S._key(cfg, rs), "at": "2026-12-29"}))
before = {p: p.read_bytes() for p in A.scrub.HOME.iterdir()}
rc, out = go(rs, "readiness")
assert rc == 0 and [line.split(":")[0] for line in out.splitlines()] == list(A.READY_ITEMS), out
assert out.count(": ready (") == 6 and "@" not in out, out
assert {p: p.read_bytes() for p in A.scrub.HOME.iterdir()} == before
assert not S.guard_dir(cfg).exists()
rs.boot_id = "another boot"
rs.signed = False
rs.usage = b"unreadable"
rc, out = go(rs, "readiness")
assert rc == 1 and all(f"{name}: missing (" in out for name in ("login", "sandbox proof", "usage reading")), out
assert "model names: ready" in out and "work folder: ready" in out
os.environ["AGY_SETTINGS"] = str(box / "absent.json")
rc, out = go(rs, "readiness")
assert rc == 1 and out.count(": missing (") == 6, out
os.environ["AGY_SETTINGS"] = str(cfgp)
cfgp.write_text(json.dumps(ready_cfg))
del s.usage

# #6186 the usage reading: exactly `usage --help` and `usage --json` run without a model gate; the output is kept private, only key paths and types are printed
for args in (["usage", "--help"], ["usage", "--json"]): assert A.run(A.load_settings(), s, args)[0] == 0 and s.ran[-1][1][-2:] == args
for args in (["usage"], ["usage", "-h"], ["usage", "--json", "--help"], ["usage", "--json", "-p", "hi"], ["--json", "usage"], ["-p", "usage"], ["usage", "--reset"]):
    s.ran.clear()
    try: A.run(A.load_settings(), s, args); raise SystemExit(f"FAIL: agy started with {args}")
    except A.Refused: assert not s.ran, (args, s.ran)
s.ran.clear(); rc, out = go(s, "usage"); assert rc == 0 and [line[-2:] for _, line in s.ran] == [["usage", "--help"], ["usage", "--json"]], (out, s.ran)
assert out.splitlines()[1:-1] == ["account: string", "weekly: object", "weekly.usedPct: number", "weekly.resetsAt: string", "models: array", "models[]: object", "models[].name: string",
                                "models[].left: number", "models[].left: null", "models[].off: boolean", "by: object", "by.<key>: number"], out
assert not any(v in out for v in ("@", "73", "2031", "m-secret", "0.5")), out
kept_help, kept_json = A.scrub.HOME / "agy_usage_help.txt", A.scrub.HOME / "agy_usage.json"
assert "agy usage [--json]" in kept_help.read_text() and kept_json.read_bytes() == s.usage and all(f.stat().st_mode & 0o777 == 0o600 for f in (kept_help, kept_json))
s.usage = b"Weekly: 73% someone@example.com"; rc, out = go(s, "usage"); assert rc == 1 and "not JSON" in out and "73" not in out and "@" not in out and kept_json.read_bytes() == s.usage, out
s.usage_rc = 2; rc, out = go(s, "usage"); assert rc == 1 and "exit code 2" in out and "@" not in out and "73" not in out, out
assert b"boom" in kept_json.read_bytes(), "the error text is kept private too"
s.usage_rc = 0

# its own user: root, the factory's own user, an admin group = refused / FAIL
for uid in (0, os.getuid()): s.uid = uid; rc, out = go(s, "check"); assert rc == 1 and "refused" in out and "Codex" not in out, out
s.uid = 4242; keep = A.probe; A.probe = lambda c, y: {**keep(c, y), "groups": ["agy", "docker"]}
rc, out = go(s, "check"); assert rc == 1 and "docker" in out, out
A.probe = lambda c, y: {**keep(c, y), "open": True}; rc, out = go(s, "check"); assert rc == 1 and "auto-update" in out, out
A.probe = keep

# ---- #6186 the plan limits, from the real field names (agy_launch.limits): a missing, old or unreadable reading is not a number
NOW = 1_900_000_000.0
def bucket(window, left, reset="2031-01-02T03:04:05Z"): return {"id": "x", "name": "x", "description": "", "window": window, "remaining_fraction": left, "reset_time": reset}
def said(*groups): return {"status": "SUCCESS", "command": {"name": "usage", "data": {"description": "", "groups": [{"name": "g", "description": "", "buckets": list(b)} for b in groups]}}}
got = A.limits(said([bucket("weekly", 0.75), bucket("5h", 1)]), NOW)
assert got["pct"] == 25 and got["five"] == 0 and got["reset"] == 1925089445, got
got = A.limits(said([bucket("weekly", 0.9), bucket("FIVE_HOUR", 0.5)], [bucket("WEEK", 0.4), bucket("five-hour", 0.8), bucket("daily", 0)]), NOW)
assert got["pct"] == 60 and got["five"] == 50, f"the fullest group counts; a window we do not know is not one of the two: {got}"
# a plan with a weekly window only (the real reply, 30 Dec): the weekly reading counts, there is no five-hour number, and the output says so
weekly = said([{**bucket("weekly", 0.75), "id": "gemini-weekly"}])
got = A.limits(weekly, NOW); assert got["pct"] == 25 and got["five"] is None and got["reset"] == 1925089445 and not got.get("why"), got
s = Sys(); setting(exe("1.6.0")); s.usage = json.dumps(weekly).encode()
rc, out = go(s, "usage"); assert rc == 0 and "the weekly limit: read" in out and "no five-hour window" in out and "25" not in out, out
for bad in (None, [], {}, said(), said([bucket("5h", 0.5)]), said([bucket("weekly", 0.5, "2001-01-01T00:00:00Z")]), said([bucket("weekly", 0.5), bucket("5h", None)]), said([bucket("weekly", 0.5), bucket("5h", 0.5, "2001-01-01T00:00:00Z")]),said([bucket("weekly", None), bucket("5h", 1)]), said([bucket("weekly", 1.5), bucket("5h", 1)]),
            said([bucket("weekly", True), bucket("5h", 1)]), said([{"window": "weekly"}, bucket("5h", 1)]), said([bucket("weekly", 0.5, "2001-01-01T00:00:00Z"), bucket("5h", 1)]),
            {"command": {"data": {"groups": [{"buckets": "x"}]}}}):
    got = A.limits(bad, NOW); assert got["pct"] is None and got["why"], (bad, got)
s = Sys(); setting(exe("1.6.0")); s.usage = json.dumps(said([bucket("weekly", 0.75), bucket("5h", 1)])).encode()
got = A.reading(A.load_settings(), s); assert got["pct"] == 25 and got["at"] and [l[-2:] for _, l in s.ran] == [["usage", "--json"]], got
rc, out = go(s, "usage"); assert rc == 0 and "weekly and five-hour limits: read" in out and "25" not in out, out
s.usage = b"nope"; assert A.reading(A.load_settings(), s)["pct"] is None
s.usage = json.dumps(said()).encode(); rc, out = go(s, "usage"); assert rc == 0 and "not read" in out, out
s.usage_rc = 2; assert A.reading(A.load_settings(), s)["pct"] is None; s.usage_rc = 0

# one run at a time: another process holds the lock -> refused, nothing started (exit 3); a start inside the held turn goes on
code = "import sys, time; sys.path.insert(0, sys.argv[1]); import agy_launch as A\nwith A.one_at_a_time(A.System()): print('held', flush=True); sys.stdin.read()"
other = subprocess.Popen([sys.executable, "-B", "-c", code, str(Path(A.__file__).parent)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
assert other.stdout.readline().strip() == b"held"
s.ran.clear()
for mode in ("check", "status", "login", "credits-off", "usage"): rc, out = go(s, mode); assert rc == 3 and "one at a time" in out and not s.ran, (mode, out)
with contextlib.suppress(A.Refused): A.run(A.load_settings(), s, ["login", "--status"]); raise SystemExit("FAIL: a run started next to another one")

# ---- the daily update
def tgz(name, data):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t: m = tarfile.TarInfo(name); m.size = len(data); t.addfile(m, io.BytesIO(data))
    return b.getvalue()
def web(v, data=None, sha=None, url=None):
    data = tgz("antigravity", b"PROG " + v.encode()) if data is None else data
    url = url or f"https://storage.googleapis.com/antigravity-public/antigravity-cli/{v}-1/linux-x64/cli_linux_x64.tar.gz"
    man = json.dumps({"version": v, "url": url, "sha512": sha or hashlib.sha512(data).hexdigest()}).encode()
    asked = []
    def get(u):
        asked.append(u)
        if u == A.MANIFEST.format(arch="amd64"): return man
        return data if u == url else None      # any other address: nothing, as the real service
    get.asked = asked; return get
A.System = lambda: s      # tool_update asks for the launcher's system
T.hc_path = lambda: None
def names(os_name="posix"): return [i["name"] for i in T.load_installs(box / "none.json", os_name)]
row = [i for i in T.load_installs(box / "none.json", "posix") if i["tool"] == "agy"]
assert row and "agy" not in names("nt"), names()
os.environ["AGY_SETTINGS"] = str(box / "nothing.json"); assert "agy" not in names(), "not set up = not looked at"
os.environ["AGY_SETTINGS"] = str(cfgp)
def update(get, st=None, dry=False):
    real, al = T.Sys("posix", "x86_64"), []; real.download = get
    st = T.tick(time.time(), real, lambda *a: al.append(a), lambda t: None, installs=row, state=st or {}, force=True, dry=dry); return st["agy"], al
now = lambda: json.loads(cfgp.read_text())

r, al = update(web("1.7.0")); assert r["result"].startswith("skipped: agy is running") and now()["agy"].endswith("1.6.0/agy") and not al, r
other.communicate(b"")
r, al = update(web("1.7.0"), dry=True); assert "check only" in r["result"] and not (opt / "1.7.0").exists(), r
r, al = update(web("1.7.0")); new = opt / "1.7.0/agy"
assert r["result"] == "updated 1.6.0 -> 1.7.0" and not al and now() == {"user": "agy", "agy": str(new), "keep": 1}, (r, al)
assert new.read_bytes() == b"PROG 1.7.0" and new.stat().st_mode & 0o777 == 0o755 and new.parent.stat().st_mode & 0o777 == 0o755
assert json.loads((box / "agy.json.bak").read_text())["agy"].endswith("1.6.0/agy")
r, al = update(get := web("1.7.0")); assert r["result"] == "up to date" and len(get.asked) == 1, r

# the health check fails on the new version: the one before is set back, one alarm
s.broken = ("1.8.0",); r, al = update(web("1.8.0"))
assert r["result"].startswith("rolled back to 1.7.0") and "login" in r["result"] and now()["agy"] == str(new) and [a[0] for a in al] == ["TOOL-UPDATE-FAILED"], (r, al)
assert A.version(A.load_settings(), s) == "1.7.0"
# it already fails before the update: nothing installed
s.broken = ("1.7.0",); r, al = update(get := web("1.9.0")); assert "before the update" in r["result"] and len(get.asked) == 1 and not (opt / "1.9.0").exists(), r
s.broken = ()
# a wrong checksum, another host, no program inside, a failed download: the old one stays, one alarm, no word of npm
for get in (web("1.9.0", sha="0" * 128), web("1.9.0", url="https://example.com/x.tar.gz"), web("1.9.0", data=tgz("readme", b"x")), web("1.9.0", data=b"")):
    r, al = update(get); assert r["result"].startswith("not updated") and "npm" not in r["result"] and now()["agy"] == str(new) and len(al) == 1 and not (opt / "1.9.0/agy").exists(), (r, al)
# only the current and the previous version stay
r, al = update(web("1.9.0")); assert r["result"].startswith("updated") and sorted(d.name for d in opt.iterdir()) == ["1.7.0", "1.9.0"], (r, sorted(opt.iterdir()))
# an unknown processor, an unreadable list: no version, nothing installed
assert A.release(web("2.0.0"), "riscv64") is None and A.release(lambda u: b"<html>", "x86_64") is None and A.release(lambda u: None, "x86_64") is None
assert A.release(lambda u: json.dumps({"version": "2.0.0"}).encode(), "x86_64") is None
# the to-do card closes only when the owner script finished every step (its state file is not on this machine)
import owner_todo as O
if not Path("/etc/factory-agy-setup.json").exists():
    seed = next(c for c in json.loads((Path(O.__file__).parent / "owner_todo_seed.json").read_text(encoding="utf-8")) if c["slug"] == "agy-server-6183")
    assert O.run_check(seed["check"], "x/y", None) is False
print("ok #6183 agy launcher and update")

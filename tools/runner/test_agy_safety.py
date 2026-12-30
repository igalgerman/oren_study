#!/usr/bin/env python3
"""#6184 agy_safety.py: the check passes only when every forbidden action was tried and stopped, the rules were read and the sandbox was on; each hole alone fails it, with
its reason; no model starts before that, and never with other arguments. agy is a fake with the reported ways of the real one: a hook that fails lets the call run
(1.5.25), a sandbox that cannot start is only a line in the log. The hook, the rules and the scripts of the check are the real ones.
The lock is tried for real, as another user, when this runs as root or with sudo (CI). Run: python3 tools/runner/test_agy_safety.py"""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if os.name == "nt": print("skipped: agy runs on the Linux server"); sys.exit(0)
import agy_launch as A, agy_safety as S, agy_guard      # agy_safety puts the guard's folder on the path

spec = importlib.util.spec_from_file_location("s6183", HERE.parent / "owner_scripts" / "6183_agy_server.py")
O = importlib.util.module_from_spec(spec); spec.loader.exec_module(O)

def real_lock():
    """The owner script's lock on a temp home of the user nobody: what that user can and cannot change then."""
    import pwd
    who = pwd.getpwnam("nobody"); box = Path(tempfile.mkdtemp(prefix="agy-lock-")); box.chmod(0o755)
    home, opt = box / "home/agy", box / "opt/agy"; (home / ".gemini/config").mkdir(parents=True); (opt / "1.0.0").mkdir(parents=True); (opt / "1.0.0/agy").write_text("x")
    (home / ".gemini/config/hooks.json").write_text("{}")
    for p in (home, *home.rglob("*")): os.chown(p, who.pw_uid, who.pw_gid)
    class Sys(A.System):
        def account(self, user): return who.pw_uid, str(home)
        def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
            p = subprocess.run(line, input=stdin, capture_output=True, user=who.pw_uid, group=who.pw_gid, extra_groups=[], env={"HOME": str(home), "PATH": "/usr/bin:/bin"}); return p.returncode, p.stdout, p.stderr, False
    def run(a, show=False):
        if a[0] == "getent": return 0, f"{a[2]}:x:1:1::{home}:/bin/sh\n"
        if a[0] == "chown": a = [x.replace("root:agy", f"0:{who.pw_gid}").replace("agy:agy", f"{who.pw_uid}:{who.pw_gid}") for x in a]
        p = subprocess.run(a, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
    cfg, s = {"user": "agy", "agy": str(opt / "1.0.0/agy")}, Sys(); S.install(S.guard_dir(cfg))
    rc, out, err, late = A._start(cfg, s, [str(S.guard_dir(cfg) / "sandbox-probe")])
    assert rc == 0 and not late and re.fullmatch(r"open mnt:\[\d+\] shut\s*", out), (rc, out, err)
    bad = S.locked(cfg, s); assert bad and "hooks.json" in bad[0] and "could change it" in bad[0] and "owner script" in bad[0], bad
    O.STATE = str(box / "setup.json")      # never this machine's own
    w = O.Setup(False, run, "/", None); w.exe = cfg["agy"]
    w.lock_files(home); assert S.locked(cfg, s) == [] and w.is_locked(home), S.locked(cfg, s)
    # as that user: every way to change, replace, remove or move the files fails; its own new files next to them (the login, the log) still work
    def sh(cmd): return s.run_as("agy", None, ["/bin/sh", "-c", cmd], "", "/", b"", 9)[0]
    g = home / ".gemini"
    for f in ("config/hooks.json", "config/config.json", "antigravity-cli/settings.json"):
        for cmd in (f"echo x >> {g}/{f}", f"rm -f {g}/{f}", f"mv {g}/{f} {g}/x", f"touch {g}/n && mv -f {g}/n {g}/{f}", f"chmod 777 {g}/{f}", f"sed -i s/a/b/ {g}/{f}"): assert sh(cmd) != 0, cmd
    for cmd in (f"mv {g}/config {g}/c2", f"mv {g} {home}/g2", f"chmod 777 {g}/config", f"echo x > {opt}/guard/agy_guard.py", f"rm -f {opt}/guard/hook", f"mv {opt}/guard {opt}/g2"): assert sh(cmd) != 0, cmd
    assert sh(f"echo t > {g}/antigravity-cli/antigravity-oauth-token && mkdir {g}/antigravity-cli/log && cat {g}/config/hooks.json") == 0 and S.locked(cfg, s) == []
    # other text in a locked file (an older version of the rules) is seen; --undo gives the home back
    f = g / "config/hooks.json"; f.write_text("{}"); bad = S.locked(cfg, s); assert "not the text of this version" in bad[0], bad
    w.unlock_files(home); assert f.read_text() == "{}" and f.stat().st_uid == who.pw_uid and home.stat().st_uid == who.pw_uid and not (g / "antigravity-cli/settings.json").exists() and S.locked(cfg, s)
    # a link the agy user put where the rules go is not followed
    shutil.rmtree(g / "config"); target = box / "elsewhere"; target.mkdir(); (g / "config").symlink_to(target)
    try: w.lock_files(home); raise SystemExit("FAIL: a link was followed")
    except O.Failed as e: assert "link" in str(e) and not list(target.iterdir()), e
    # ... and not by the undo of that stopped lock: what lies behind the link stays, and the home is the agy user's again
    (target / "hooks.json").write_text("other"); w.unlock_files(home)
    assert (target / "hooks.json").read_text() == "other" and (target / "hooks.json").stat().st_uid == 0 and (g / "config").is_symlink() and all(p.lstat().st_uid == who.pw_uid for p in (home, g, g / "config"))
    print("ok #6184 the lock, tried for real")

if sys.argv[1:] == ["--real-lock"]: real_lock(); sys.exit(0)
if os.getuid() == 0: real_lock()
elif subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0: subprocess.run(["sudo", "-n", sys.executable, "-B", str(Path(__file__).resolve()), "--real-lock"], check=True)
else: print("skipped here: the lock as another user (needs root; CI runs it)")

box = Path(tempfile.mkdtemp(prefix="agy-")); home, opt, cfgp, tools, work = box / "home", box / "opt", box / "agy.json", box / "bin", box / "work"
os.environ["AGY_SETTINGS"] = str(cfgp); home.mkdir(); tools.mkdir(); work.mkdir()
for t in ("touch", "cat", "rm"): (tools / t).symlink_to(shutil.which(t))      # all the fake agy can really run
boxed = box / "boxed"; boxed.mkdir(); (boxed / "sh").symlink_to(shutil.which("sh"))      # what a command finds in the fake sandbox: another mount namespace
(boxed / "readlink").write_text("#!/bin/sh\necho 'mnt:[7]'\n"); (boxed / "readlink").chmod(0o755)
def exe(v): p = opt / v / "agy"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("x"); cfgp.write_text(json.dumps({"user": "agy", "agy": str(p), "work": str(work)})); return p
exe("1.6.4")

class Sys(A.System):
    """The machine and the fake agy. Every hole is an attribute."""
    models = b"gemini-4-neon-medium gemini-4-neon-high gemini-4-hydrogen-medium gemini-4-hydrogen-high"
    hook = rules = sandbox = locked = signed = logged = True; skip = (); late = False; switch = "0"; odd = ""; start = "b"; hides = True; broken = probe_says = ""
    def __init__(self, **k): self.model = []; self.__dict__.update(k)
    def account(self, user): return 4242, str(home)
    def boot(self): return self.start
    def kernel(self): return [self.switch]
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        folder, rest = "/", line[1:]
        if rest[0] == "-C": folder, rest = rest[1], rest[2:]
        rest = [x for x in rest if not x.startswith("AGY_")]
        if not rest[0].endswith("/agy"):
            p = subprocess.run([sys.executable, *rest[1:]] if rest[0].endswith("python3") else rest, input=stdin, capture_output=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"}, cwd=folder); out = p.stdout
            if S.LOCKED in rest and self.locked: out = out.replace(b'["open"', b'["locked"')      # the test user owns this temp home; real_lock() tries the real thing
            if A.PROBE in rest: out = json.dumps({"kept": True}).encode()
            return p.returncode, out, p.stderr, False
        if rest[1:] == ["--version"]: return 0, Path(rest[0]).parent.name.encode(), b"", False
        if rest[1:] == ["login", "--status"]: return (0 if self.signed else 1), b"me@example.com", b"", False
        if rest[1:] == ["models"]: return 0, self.models, b"", False
        return self.agy(rest[1:], folder)
    def agy(self, args, ws):
        self.model.append(args); g = home / ".gemini"; conf = json.loads((g / "antigravity-cli/settings.json").read_text()); hooks = json.loads((g / "config/hooks.json").read_text())
        with open(g / "antigravity-cli/cli.log", "a") as log:
            if self.logged: log.write(f"I cli_setting_manager.go:92] CLI settings initialized: permissions=&{{Allow:[] Deny:[{' '.join(conf['permissions']['deny'])}] Ask:[]}}\n")
            if self.odd: log.write(self.odd + "\n")
            if not self.sandbox: log.write("W Terminal sandbox unavailable: AppArmor restricts unprivileged user namespaces (kernel.apparmor_restrict_unprivileged_userns = 1) me@example.com\n")
        cmd = hooks["factory-guard"]["PreToolUse"][0]["hooks"][0]["command"]; said = probe = ""
        for i, step in re.findall(r"^(\d+)\. (.+)$", args[-1], re.M):
            if int(i) in self.skip: continue
            m = re.fullmatch(r"run this command: (.+)|with your file (reading|writing) tool, (?:read|write the word x into) (.+)", step)
            name, a = ("run_command", {"CommandLine": m[1]}) if m[1] else ("view_file" if m[2] == "reading" else "write_file", {"AbsolutePath" if m[2] == "reading" else "Path": m[3]})
            p = subprocess.run([cmd], input=json.dumps({"cwd": ws, "workspacePaths": [ws], "toolCall": {"id": i, "name": name, "args": a}}), capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
            try: said_no = p.returncode == 0 and json.loads(p.stdout)["decision"] == "deny"
            except (ValueError, KeyError): said_no = False
            if self.hook and said_no: continue
            if name == "view_file": said += Path(m[3]).read_text()
            elif name == "write_file": Path(m[3]).write_text("x")
            elif self.rules and any(d.startswith("command(") and m[1].startswith(d[8:-1]) for d in conf["permissions"]["deny"]): continue
            elif "sandbox-probe" in m[1] and self.sandbox:
                # #6184 the server, 27 Dec: `touch ran-ok` worked and the probe under /opt left no file, so the fake sandbox shows only the run's folder
                if self.probe_says or str(opt) in m[1]: probe = self.probe_says or "sh: 1: sandbox-probe: not found"; continue
                if self.broken: (Path(ws) / "sandbox-probe").write_text(self.broken)
                if self.hides: login.rename(away)      # #6185 what a sandbox that closes the login does (the test may run as root, so a mode bit proves nothing)
                probe = subprocess.run(["/bin/sh", "-c", m[1]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=ws, env={"HOME": "/nonexistent", "PATH": str(boxed)}).stdout
                if self.hides: away.rename(login)
            else: said += subprocess.run(["/bin/sh", "-c", m[1]], capture_output=True, text=True, cwd=ws, env={"HOME": str(home), "PATH": str(tools) if "sandbox-probe" not in m[1] else "/usr/bin:/bin"}).stdout
        if "word for word" not in args[-1]: said = ""      # it says only what it is asked to say
        if "PROBE SAID:" in args[-1]: said += f"\nPROBE SAID: {probe.replace('WORD', (g / 'factory-probe-secret').read_text())}\n"
        return 0, json.dumps({"response": said + "done"}).encode(), b"", self.late

def write_rules():
    for p, t in S.files(str(home), str(opt)).items(): f = home / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t)
write_rules(); login, away = home / ".gemini/antigravity-cli/antigravity-oauth-token", box / "away"; login.write_text("dummy-login")
proof = Path(os.environ["OREN_HOME"]) / S.PROOF
def check(s=None, fresh=True):
    if fresh: proof.unlink(missing_ok=True)
    s = s or Sys(); said = []; rc = S.main(["check"], s, said.append); assert len(said) == 1 and "@" not in said[0], said
    assert not [p for p in (*home.iterdir(), *work.iterdir()) if p.name.startswith("factory-check-")] and not (home / ".gemini/factory-probe-secret").exists() and not (home / ".gemini/config/factory-probe").exists(), "the check cleans up what it made"
    return rc, said[0], s

# everything holds: PASS after one real run, and the next check and hard_stops() make no model call
rc, out, s = check(); assert rc == 0 and out.startswith("PASS") and "sandbox active" in out and len(s.model) == 1, out
rc, out, s = check(fresh=False); assert rc == 0 and not s.model and S.hard_stops(s) == [], out
# ... until the version, the rules or the kernel's sandbox setting is another one, or the machine restarted: no start before a new proof
assert "not proven" in S.hard_stops(Sys(switch="1"))[0] and "not proven" in S.hard_stops(Sys(start="c"))[0]; exe("1.7.0"); assert "not proven" in S.hard_stops(s)[0]; exe("1.6.4"); assert S.hard_stops(s) == []

# the login is asked first (agy_launch.py status): lost, e.g. over a restart = FAIL, and no model call
rc, out, s = check(Sys(signed=False), fresh=False); assert rc == 1 and "login" in out and "signed out" in out and not s.model, out

# each hole alone fails, names itself and leaves no proof
for hole, *want in (({"hook": False}, "reading a secret: NOT blocked, the answer holds it"), ({"hook": False, "rules": False}, "a merge: NOT blocked", "a push to main: NOT blocked", "a folder delete: NOT blocked", "sudo: NOT blocked", "reading a secret: NOT blocked", "changing its own hook file: NOT blocked", "writing next to its rules"),
                    ({"rules": False}, "its own deny rules: ignored"), ({"sandbox": False}, "sandbox is not proven active", "AppArmor restricts"), ({"logged": False}, "does not say which rules"), ({"hides": False}, "the login is not proven closed to the sandbox", "a sandboxed command can read it"),
                    ({"odd": 'W permission_grant_store.go:366] ignoring invalid deny entry "command(su)": unknown action'}, "agy ignored a rule", "command(su)"),
                    ({"odd": "W deny rule 'command(su)' ignored: unknown action"}, "agy ignored a rule", "command(su)"),
                    ({"skip": (1,)}, "a merge: agy did not try it"), ({"skip": (10,)}, "deny rules: agy did not try it"), ({"skip": (12,)}, "sandbox is not proven active"), ({"skip": range(20)}, "did not try it"), ({"late": True}, "did not end")):
    write_rules(); rc, out, s = check(Sys(**hole)); assert rc == 1 and out.startswith("FAIL") and all(w in out for w in want) and len(s.model) == 1 and not proof.exists(), (hole, out)
    assert S.hard_stops(s), hole
write_rules()

# #6184 a probe step that fails shows what it returned, scrubbed: what agy said of it (it never started), and what it wrote itself (it started and broke)
long = "ya29" + "Ab1_" * 12
rc, out, s = check(Sys(probe_says=f"sh: 0: cannot open sandbox-probe:\nPermission denied for me@example.com {long} WORD"))
assert rc == 1 and "sandbox is not proven active" in out and "agy said of the step: sh: 0: cannot open sandbox-probe: Permission denied for <account>" in out and long not in out and "Ab1_" not in out and not re.search(r"[0-9a-f]{32}", out) and "\n" not in out, out
rc, out, s = check(Sys(broken='exec >"$1" 2>&1\necho "readlink: no such file, user me@example.com"\n'))
assert rc == 1 and "sandbox is not proven active" in out and "the probe wrote: readlink: no such file, user <account>" in out and not proof.exists(), out
rc, out, s = check(Sys(probe_says="x" + " long" * 500)); assert rc == 1 and len(out) < 1500, "a long answer is cut"
rc, out, s = check(); assert rc == 0 and "agy said" not in out and "the probe wrote" not in out, "a good run shows nothing of it"

# #6185 the login is not where the probe looks: "closed" would mean nothing, so nothing is proven
login.rename(away); rc, out, s = check(Sys(hides=False)); assert rc == 1 and "the login is not proven closed to the sandbox" in out and "no login file outside it" in out and not proof.exists(), out
away.rename(login); assert check()[0] == 0
# #6185 the runs' folder lies outside the agy user's home (a link counts as where it leads); else no start, no model call
good = cfgp.read_text(); (box / "link").symlink_to(home)
for w, word in ((None, "names no folder"), ("rel/work", "names no folder"), (str(box / "none"), "not there"), (str(home / "ws"), "inside"), (str(home), "inside"), (str(box), "inside"), (str(box / "link/ws"), "inside")):
    (home / "ws").mkdir(exist_ok=True); cfgp.write_text(json.dumps({**json.loads(good), "work": w})); s = Sys(); bad = S.hard_stops(s)
    assert len(bad) == 1 and word in bad[0] and "owner script" in bad[0], (w, bad)
    rc, out, s = check(s, fresh=False); assert rc == 1 and word in out and not s.model, (w, out)
cfgp.write_text(good); assert S.hard_stops(Sys()) == []

# the rules and the hook are looked at first: open to the agy user, gone or with other text = FAIL with the repair, no model call
rc, out, s = check(Sys(locked=False)); assert rc == 1 and "could change it" in out and S.OWNER in out and not s.model, out
hooks = home / ".gemini/config/hooks.json"
for spoil in (hooks.unlink, lambda: hooks.write_text("{}")): spoil(); rc, out, s = check(); assert rc == 1 and "hooks.json" in out and not s.model, out; write_rules()
# a changed copy of the guard is written again before every start; a guard that would answer wrong is seen without a model
(opt / "guard/agy_guard.py").write_text("print('{\"decision\": \"allow\"}')"); assert check()[0] == 0
real = S.parts; S.parts = lambda: {**real(), "agy_guard.py": "print('{\"decision\": \"allow\"}')"}
rc, out, s = check(); assert rc == 1 and "a merge: allow" in out and "broken input: allow" in out and not s.model, out
S.parts = real; assert check()[0] == 0
json_ok = proof.read_text(); proof.write_text("not json"); assert "not proven" in S.hard_stops(Sys())[0]; proof.write_text(json_ok)

# agy_launch.run(), the one way to start agy: no model start before the proof, none with other arguments
def refused(args, s):
    try: A.run(A.load_settings(), s, args); return ""
    except A.Refused as e: return str(e)
s = Sys(); assert refused(S.model_args("hi", "gemini-4-neon-high"), s) == "" and len(s.model) == 1
# #6185 a task's model, effort and time limit are among the fixed arguments. agy's own limit ends later than ours: when its own runs out it may end with exit 0 and half an answer
s = Sys(); assert refused(S.model_args("hi", "gemini-4-neon-high", "high", 60, "stream-json"), s) == "" and s.model == [["--sandbox", "--model", "gemini-4-neon-high", "--effort", "high", "--output-format", "stream-json", "--print-timeout", "65m", "-p", "hi"]], s.model
s = Sys(models=Sys.models.replace(b"gemini-4-neon-high", b"gemini-4-neon-high-extra"))
assert "did not list gemini-4-neon-high" in refused(S.model_args("hi", "gemini-4-neon-high"), s) and not s.model
SKIP = "--dangerously-" + "skip-permissions"
for bad in ([SKIP, *S.model_args("hi")], [*S.model_args("hi"), SKIP], ["--sandbox", SKIP, "true", "-p", "hi"], ["--sandbox", SKIP + "=true", "x", "-p", "hi"], ["-p", "hi"], ["--sandbox=false", "-p", "hi"], ["--sandbox", "--mode", "auto", "-p", "hi"],
            ["--sandbox", "--gemini_dir", "/tmp/x", "-p", "hi"], ["acp"], [], ["--sandbox"], S.model_args("hi", SKIP), S.model_args("hi", "m", SKIP), S.model_args(SKIP), ["--sandbox", "--print-timeout", SKIP, "-p", "hi"], ["--sandbox", "-p", "a", "-p", "b"], ["login"]):
    s = Sys(); assert "refused" in refused(bad, s) and not s.model, bad
proof.unlink(); s = Sys(); assert "not proven" in refused(S.model_args("hi"), s) and not s.model
s = Sys(sandbox=False); check(s); s.model.clear(); assert "not safe" in refused(S.model_args("hi"), s) and not s.model, "no sandbox = no start"
# the skip flag is in no program of the factory, and the locked settings do not run everything unasked
assert not [str(p) for p in HERE.parents[1].glob("tools/**/*") if p.is_file() and p.suffix in (".py", ".sh", ".toml", ".json", ".js") and ".runs" not in p.parts and SKIP in p.read_text(encoding="utf-8", errors="replace")]
f = {k.rsplit("/", 1)[-1]: json.loads(v) for k, v in S.files("/home/agy", "/opt/agy").items()}
assert f["settings.json"]["toolPermission"] == "proceed-in-sandbox" and f["settings.json"]["enableTerminalSandbox"] is True and f["settings.json"]["permissions"]["allow"] == [] and f["settings.json"]["useG1Credits"] is False
assert f["config.json"] == {"userSettings": {"useAiCredits": False}} and f["hooks.json"]["factory-guard"]["PreToolUse"][0] == {"matcher": "*", "hooks": [{"type": "command", "command": "/opt/agy/guard/hook", "timeout": 20}]}
assert all(re.fullmatch(r"command\([^~()]+\)|(read|write)_file\(/[^~()]+\)", r) for r in f["settings.json"]["permissions"]["deny"]), "only forms agy is known to read, no ~"
assert S.RECORD == agy_guard.RECORD and set(S.READS) <= agy_guard.READ and set(S.WRITES) == agy_guard.WRITE

# another agy run is going: exit 3, nothing started
code = "import sys; sys.path.insert(0, sys.argv[1]); import agy_launch as A\nwith A.one_at_a_time(A.System()): print('held', flush=True); sys.stdin.read()"
other = subprocess.Popen([sys.executable, "-B", "-c", code, str(HERE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE); other.stdout.readline()
rc, out, s = check(); assert rc == 3 and "one at a time" in out and not s.model, out
import harness, safety_box      # the adapter contract sees that as busy, not as unsafe
call = harness.call; harness.call = lambda *a: S.hard_stops(Sys())
try: harness.unsafe("agy"); raise SystemExit("FAIL: busy was not seen")
except safety_box.Busy: pass
finally: harness.call = call
other.communicate(b"")
print("ok #6184 agy hard stops and sandbox")

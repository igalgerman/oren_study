#!/usr/bin/env python3
"""#5324 the Codex worker on Linux: its own unprivileged user through sudo, the hand-off, the environment, the hard-stop rules.
No user is made, no login stored, no Codex run: the one method that starts a process (LinuxSystem.popen) is replaced. It records the whole sudo
command, answers what needs a second user itself, and runs the harmless rest (sh, cat, grep, a fake `codex` script) here in temp folders.
Run: python3 tools/runner/test_codex_linux.py   (needs a POSIX system: on Windows it only says so)"""
import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

if os.name == "nt": print("ok test_codex_linux (skipped: needs a POSIX system)"); sys.exit(0)
os.environ["OREN_TEST"] = "1"
TMP = Path(tempfile.mkdtemp(prefix="codex-linux-"))
os.environ.update(PRIVATE_NAMES_FILE=str(TMP / "names.txt"), RUNNER_RUNS=str(TMP / "runner-runs"), CODEX_SETTINGS=str(TMP / "codex.json"))
(TMP / "names.txt").write_text("Zzdummykid\n", encoding="utf-8")
os.environ.pop("KID_NAME", None)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_launch as L, codex_task as T, name_guard
_guard = name_guard.main
name_guard.main = lambda argv, **kw: _guard(argv, count=lambda text, hes, ens: sum(text.count(n) for n in (*hes, *ens)), **kw)      # no game tree here
L.scrub.HOME = TMP / "private"; L.scrub.HOME.mkdir()

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
def refused(fn, word, m):
    try: fn()
    except L.Refused as e: check(word in str(e) and "\n" not in str(e), f"{m}: {e}")
    else: check(False, f"{m}: not refused")

USER, WORK, CXHOME, CLOSED = "dummyworker", TMP / "work", TMP / "cxhome", TMP / "closed"
for d in (WORK / "ws", WORK / "bin", CXHOME / ".codex" / "sessions", CLOSED): d.mkdir(parents=True)
CODEX = WORK / "bin" / "codex"
SET = {"user": USER, "codex": str(CODEX), "work": str(WORK), "deny": [str(CLOSED)]}
AUTH = '{"tokens": {"access_token": "eyJdummyAccessToken0123456789"}}'
(CXHOME / ".codex" / "auth.json").write_text(AUTH)
# the fake codex: its behaviour is the file mode.json beside it
CODEX.write_text(f"#!{sys.executable}\n" + r'''
import json, os, subprocess, sys, time
from pathlib import Path
a, here, home = sys.argv[1:], Path(__file__).parent, Path(os.environ["HOME"])
mode = json.loads((here / "mode.json").read_text())
with open(here / "seen.jsonl", "a") as f: f.write(json.dumps({"argv": a, "env": dict(os.environ), "cwd": os.getcwd()}) + "\n")
def tokens(pct, thread="abc-123"):
    d = home / ".codex" / "sessions" / "2026"; d.mkdir(exist_ok=True)
    (d / f"rollout-{thread}.jsonl").write_text('{"type": "other"}\n' + json.dumps({"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(mode["rollout_at"])), "type": "event_msg", "payload": {
        "type": "token_count", "info": {"total_token_usage": {"input_tokens": 500, "cached_input_tokens": 100, "output_tokens": 20}},
        "rate_limits": {"primary": {"used_percent": pct, "window_minutes": 10080, "resets_at": 9999999999}, "secondary": None}}}) + "\n")
if a[:2] == ["login", "status"]: sys.exit(mode.get("login", 0))
if a[0] == "logout": sys.exit(0)
if a[0] == "login": print("open https://example.invalid/device\ncode ABCD", flush=True); sys.exit(0)
if a[0] == "sandbox":
    cmd = a[a.index("--") + 1:]
    if "node" in cmd: print(mode.get("node_says", "browser 42\nsite 200")); sys.exit(0)      # #6174: the browser check
    if not mode.get("sandbox_off"): cmd[-1] = "/nonexistent/x"      # the sandbox closes everything outside the folder
    sys.exit(subprocess.run(cmd).returncode if not mode.get("sandbox_broken") else 1)
if "exec" in a:
    ask = sys.stdin.read(); (here / "prompt.txt").write_text(ask)
    (here / "files.txt").write_text("\n".join(sorted(str(p.relative_to(".")) for p in Path(".").rglob("*") if p.is_file())))
    if mode.get("hang"):
        subprocess.Popen(["sleep", "60"]); (here / "pid").write_text(str(os.getpid())); tokens(mode.get("pct", 14.0)); time.sleep(60)
    for rel, text in mode.get("write", {}).items(): Path(rel).parent.mkdir(parents=True, exist_ok=True); Path(rel).write_text(text)
    for rel in mode.get("x", []): os.chmod(rel, 0o755)
    for rel in mode.get("closed", []): os.chmod(rel, 0o600)
    for rel in mode.get("gone", []): os.unlink(rel)
    tokens(14.0)
    for e in ({"type": "thread.started", "thread_id": "abc-123"}, {"type": "item.completed", "item": {"type": "agent_message", "text": mode.get("say", mode.get("final", "RESULT: DONE"))}}, {"type": mode.get("end", "turn.completed")}): print(json.dumps(e))
    sys.exit(mode.get("rc", 0))
sys.exit(2)
''')
CODEX.chmod(0o755)
MODE_HOST = CODEX.with_name("codex-code-mode-host"); MODE_HOST.write_text("#!/bin/sh\n"); MODE_HOST.chmod(0o755)
def mode(**kw):
    # The launcher clears the child environment, including the moved clock.
    (WORK / "bin" / "mode.json").write_text(json.dumps(dict(kw, rollout_at=time.time())))
    (WORK / "bin" / "seen.jsonl").write_text("")
def seen(): return [json.loads(l) for l in (WORK / "bin" / "seen.jsonl").read_text().splitlines()]
mode()

class Sys(L.LinuxSystem):
    """The machine: every command is recorded; what needs the second user is answered here."""
    def __init__(self, who=f"{USER}\n{USER} codexwork\n", tops="OPEN:/usr\nOPEN:/etc\nPASS:/root\n", closed=1, sudo_error="", account=(4242, str(CXHOME)), no_pkill=False, versions=(("git", "git version 2.43.0"), ("node", "v22.1.0"))):
        self.who, self.tops, self.closed, self.sudo_error, self._account, self.no_pkill = who, tops.replace("PASS:/root\n", ""), closed, sudo_error, account, no_pkill
        self.calls, self.versions = [], dict(versions)
    def account(self, user): return self._account if user == USER else None
    def popen(self, argv, cwd):
        self.calls.append(argv)
        i = argv.index("--") + 1
        check(argv[:i] == [L.SUDO, "-n", "-u", USER, "--"], f"every start is the Codex user's, with no password question: {argv[:i]}")
        tail = argv[i:]
        if self.sudo_error: tail = ["/bin/sh", "-c", f'echo "{self.sudo_error}" >&2; exit 1']
        payload = tail[tail.index(L.WRAP) + 2:] if L.WRAP in tail else []
        say = lambda text, rc=0: tail[:-len(payload)] + ["/bin/sh", "-c", 'printf "%s" "$1"; exit "$2"', "sh", text, str(rc)]
        if any("id -Gn" in x for x in payload): tail = say(self.who)
        elif L.TOPS in payload: tail = say(self.tops)
        elif L.READABLE in payload: tail = say("", self.closed)
        elif payload[1:] == ["--version"] and payload[0] in ("git", "node"): tail = say(self.versions.get(payload[0], ""), 0 if payload[0] in self.versions else 127)
        elif payload[:3] == [L.PKILL, "-KILL", "-u"]: tail = say("", 127 if self.no_pkill else 0)
        return super().popen(tail, cwd)
    def ran(self, word): return [a for a in self.calls if any(word in x for x in a)]

def settings(**over):
    (TMP / "codex.json").write_text(json.dumps({k: v for k, v in {**SET, **over}.items() if v is not None}), encoding="utf-8")
    return TMP / "codex.json"

# ---------------------------------------------------------------- settings: missing or incomplete = refused with one line
refused(lambda: L.load_settings(TMP / "none.json", True), "missing", "no settings file")
for k in SET: refused(lambda: L.load_settings(settings(**{k: None}), True), k, f"settings without {k}")
refused(lambda: L.load_settings(settings(codex="C:\\codex\\codex.exe"), True), "full paths", "the PC's settings file on Linux")
for bad in ("-u root", "root;x", "a b", "Ünused"): refused(lambda: L.load_settings(settings(user=bad), True), "user", f"a user name that is no plain name: {bad}")
refused(lambda: L.load_settings(settings()), "credential", "Windows still needs its credential and sandbox")
CFG = L.load_settings(settings(), True)
check(CFG["user"] == USER and CFG["linux"] is True, "complete settings load, with no credential: sudo needs none")
check(isinstance(L.here("posix"), L.LinuxSystem) and type(L.here("nt")) is L.System, "the machine picks its own launcher")

# ---------------------------------------------------------------- the start: that user, a clean environment, the prompt on stdin
os.environ.update(GH_TOKEN="gho_dummyFactoryToken0123456", CLAUDE_CODE_OAUTH_TOKEN="dummy-claude-token-012345", ANTHROPIC_API_KEY="dummy-key-0123456789")
s = Sys()
rc, out, err, late = L.launch(CFG, s, ["/usr/bin/env"], "/usr/bin/env")
got = dict(l.split("=", 1) for l in out.splitlines())
check(rc == 0 and not late and set(got) - {"PWD", "OLDPWD", "SHLVL", "_"} == {"HOME", "USER", "LOGNAME", "PATH", "LANG"}, f"the environment is a fixed list, nothing of the factory: {sorted(got)}")
check(got["HOME"] == str(CXHOME) and got["USER"] == USER and not str(Path(sys.executable).parent / "x") in got["PATH"], "its own home and name")
check(not any("dummy" in x and USER not in x for a in s.calls for x in a), "no token on the command line either")
kept = {}
_popen = subprocess.Popen
class _P:
    def __init__(self, argv, **kw): kept.update(kw, argv=argv); raise FileNotFoundError(2, "no such file", argv[0])
subprocess.Popen = _P
try: refused(lambda: L.LinuxSystem.popen(s, [L.SUDO, "x"], str(WORK)), "sudo", "a machine without sudo")
finally: subprocess.Popen = _popen
check(not any("dummy" in str(v) for v in (kept["env"] or {"dummy": 1}).values()) and "GH_TOKEN" not in kept["env"], "sudo itself gets a clean environment too")
rc, out, err, late = L.launch(CFG, s, ["/bin/cat"], "/bin/cat", stdin="שלום")
check(out == "שלום" and err == "" and not any("שלום" in x for x in s.calls[-2]), f"the prompt goes in on stdin only, the start mark is not in the output: {err!r}")
rc, out, _, _ = L.launch(CFG, s, L.sh("umask; pwd; exit 7"), "/bin/sh", cwd=WORK / "ws")
check(rc == 7 and out.split() == ["0007", os.path.realpath(WORK / "ws")], f"exit code, folder, files open to the shared group only: {rc} {out}")
# refusals: one line, nothing started
for sysm, word, what in ((Sys(account=None), "does not exist", "no such user"), (Sys(account=(0, "/root")), "root", "root is no Codex user"),
                         (Sys(account=(os.getuid() or 0, "/x")), "", "the factory's own user"), (Sys(account=(4242, "")), "home", "no home folder")):
    refused(lambda: L.launch(CFG, sysm, ["/bin/true"], "/bin/true"), word, what); check(not sysm.calls, f"{what}: nothing started")
refused(lambda: L.launch(CFG, s, ["/bin/true"], "/bin/true", cwd=TMP), "not under", "a working folder outside the work folder")
refused(lambda: L.launch(CFG, Sys(sudo_error="sudo: a password is required"), ["/bin/true"], "/bin/true"), "a password is required", "sudo that would ask")
# a timeout ends the program and its children, and nothing else
s, t0 = Sys(), time.time()
bystander = _popen(["sleep", "60"], start_new_session=True)
rc, out, _, late = L.launch(CFG, s, L.sh("sleep 60 & echo $!; sleep 60"), "/bin/sh", timeout=1)
def alive(pid):
    try: return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError: return False
time.sleep(0.2)
check(late and rc != 0 and time.time() - t0 < 8 and not alive(int(out)) and bystander.poll() is None, f"a timeout ends that start only: late={late} rc={rc}")
bystander.kill(); bystander.wait()
rc, out, _, late = L.launch(CFG, s, L.sh("sleep 60 >/dev/null 2>&1 & echo $!"), "/bin/sh"); time.sleep(0.2)
check(rc == 0 and not late and not alive(int(out)), "a normal end leaves no child behind either")

# ---------------------------------------------------------------- check, login, logout
def cli(what, sysm=None, **m):
    mode(**m); said = []; sysm = sysm or Sys()
    return L.main([what], sysm, settings(), said.append), said, (L.scrub.HOME / L.CHECK_LOG).read_text() if (L.scrub.HOME / L.CHECK_LOG).exists() else ""
rc, said, log = cli("check"); check(rc == 0 and said == ["PASS"], f"a good setup passes: {said} {log}")
rules = CXHOME / ".codex" / "rules" / "hardstops.rules"
check(rules.read_text() == T.rules(True), "the check writes the Linux hard stops in the Codex user's own rules folder")
for sysm, m, word in ((Sys(who="someoneelse\nx\n"), {}, "runs as the Codex user"), (Sys(who=f"{USER}\n{USER} sudo\n"), {}, "runs as the Codex user"), (Sys(who=f"{USER}\n{USER} docker\n"), {}, "runs as the Codex user"),
                      (Sys(closed=0), {}, "closed 1"), (Sys(closed=127), {}, "closed 1"), (Sys(tops="OPEN:/usr\nOPEN:/data\n"), {}, "/data"),
                      (Sys(tops="OPEN:/usr\nPASS:/home/factory\n"), {}, "/home/factory"), (Sys(tops=""), {}, "not checked"), (Sys(), {"login": 1}, "codex login"),
                      (Sys(), {"sandbox_broken": True}, "sandbox writes in its folder"), (Sys(), {"sandbox_off": True}, "sandbox closes the rest")):
    rc, said, log = cli("check", sysm, **m)
    check(rc == 1 and said == ["FAIL"] and word in log, f"check fails and names it ({word}): {said} {log}")
# #6182 what the router asks before every start (harness.start): the hard stops only; a lost login is no hard stop, the run itself refuses that
def stops(sysm=None, **m): mode(**m); return L.hard_stops(sysm or Sys(), settings())
check(stops() == [] and stops(login=1) == [], f"a good setup holds, also without a login: {stops()} {stops(login=1)}")
for sysm, m, word in ((Sys(closed=0), {}, "closed 1"), (Sys(who=f"{USER}\n{USER} sudo\n"), {}, "runs as the Codex user"), (None, {"sandbox_off": True}, "sandbox closes the rest")):
    check(stops(sysm, **m) == [word], f"it names what does not hold ({word})")
refused(lambda: L.hard_stops(Sys(), TMP / "none.json"), "missing", "no settings, nothing proven"); settings()
held = L.here().lock(L.scrub.HOME / L.LOCK)
try: L.hard_stops(Sys(), settings()); check(False, "checked while another run holds the lock")
except L.B.Busy as e: check("another Codex run is going" in str(e), f"its other run is going: busy, not unsafe: {e}")
finally: L.here().unlock(held)
# #5997 Codex's tools need the host program next to it, readable and runnable by the Codex user
for spoil in (lambda: MODE_HOST.unlink(), lambda: MODE_HOST.mkdir()):
    spoil(); rc, said, log = cli("check"); check(rc == 1 and said == ["FAIL"] and [l.split(":")[0] for l in log.splitlines()[1:]] == ["code mode host"], f"check fails for the host only, and names it: {said} {log}")
MODE_HOST.rmdir(); MODE_HOST.write_text("#!/bin/sh\n"); MODE_HOST.chmod(0o755)
check(not (CXHOME / ".sbx-probe").exists() and not (WORK / "ws" / "probe").exists(), "the check leaves nothing behind")
shutil.rmtree(CLOSED); rc, _, log = cli("check"); check(rc == 1 and "not found" in log, "a closed path that is not there proves nothing"); CLOSED.mkdir()
rc, said, _ = cli("login"); check(rc == 0 and said == ["open https://example.invalid/device", "code ABCD"], f"login shows the code only: {said}")
rc, said, _ = cli("logout"); check(rc == 0 and seen()[-1]["argv"][0] == "logout", "logout")
s = Sys(); L.kill_all(CFG, s); check(s.calls[0][-4:] == [L.PKILL, "-KILL", "-u", USER], "every process of that user is ended, as that user")
refused(lambda: L.kill_all(CFG, Sys(no_pkill=True)), "pkill", "no pkill on the machine is not passed over")
T_ = "OPEN:/usr\nOPEN:%s\nPASS:%s\n" % (WORK, WORK.parent)
check(L.open_at_top(CFG, Sys(tops=T_)) == [] and L.open_at_top(CFG, Sys(tops=f"OPEN:{WORK.parent}\n")) == [str(WORK.parent)], "its work folder and the way to it are fine, a readable parent is not")
check("OPEN:/usr" in subprocess.run(L.sh(L.TOPS), capture_output=True, text=True).stdout, "the folder search is a working shell script")
check([subprocess.run(L.sh(L.READABLE, p)).returncode for p in (TMP, TMP / "names.txt", TMP / "none")] == [0, 0, 1], "so is the closed-path test")

# ---------------------------------------------------------------- the run line (the hard stops of Linux: test_codex_rules.py)
argv = T.exec_argv(CFG, WORK / "ws" / "t1", "some-model", "high")
check(not any("windows." in x for x in argv) and "approval_policy=never" in argv and argv[argv.index("-s") + 1] == "workspace-write" and argv[-1] == "-", f"no Windows switch, the same fences: {argv}")
check(L.codex_cmd(CFG, argv) == (argv, str(CODEX)), "Codex is started itself, no shell between")
py = WORK / "python" / "bin" / "python3"
line, app = L.codex_cmd({**CFG, "python": str(py)}, ["/bin/sh", "-c", 'echo "$PATH"'])
check(app == "/bin/sh" and subprocess.run(line, capture_output=True, text=True).stdout.startswith(f"{py.parent}:"), "a Python of its own is first on PATH")

# ---------------------------------------------------------------- one whole task: hand-off, result, what is refused
def sh_real(cmd, cwd):
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr
ORIGIN, MAIN, PRIVATE = TMP / "origin.git", TMP / "repo" / "a", TMP / "private-note.txt"
PRIVATE.write_text("private\n")
for rel, text in {"CLAUDE.md": "# rules\n", "a.txt": "one\n", "gone.txt": "bye\n", "run.sh": "#!/bin/sh\n"}.items(): T._put(MAIN / rel, text.encode())
(MAIN / "run.sh").chmod(0o755); (MAIN / "link.txt").symlink_to(PRIVATE)
for c in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.invalid"], ["add", "-A"], ["commit", "-qm", "base"],
          ["clone", "-q", "--bare", MAIN, ORIGIN], ["remote", "add", "origin", ORIGIN], ["fetch", "-q", "origin"]):
    rc, out = sh_real(["git", *c], MAIN); assert rc == 0, out
def show(br, f): return sh_real(["git", "--git-dir", ORIGIN, "show", f"{br}:{f}"], TMP)
def on_origin(br): return br in sh_real(["git", "ls-remote", "--heads", ORIGIN], TMP)[1]

class Env(T.Env):
    def __init__(self, pr=None):
        self.system, self.repo, self.main, self.busy, self.owner_id = Sys(), "o/r", MAIN, (lambda: False), "U1"
        self.private, self.runs, self.owner_sessions, self.gh_hosts = L.scrub.HOME, TMP / "runs", TMP / "no-sessions", None
        self.limits, self.standing, self.pr, self.said, self.stats = {"poll_s": 0.3, "start_pct": 75, "max_pct": 80}, True, pr, [], []
        self.say = self.said.append
        self.labels, self.events = set(), []
    def stat(self, n, event, **f): self.stats.append((n, event, f))
    def points(self, pr): return "fix this"
    def tester_points(self, n): return ""
    def merged_hold(self, n): return ""
    def mergeable(self, pr): return "MERGEABLE"
    def ci_going(self, n, pr): return False
    def sh(self, cmd, cwd=None):
        if cmd[0] == "gh":
            if cmd[1:3] == ["api", "user"]: return 1, "403: Resource not accessible by integration"
            if cmd[1:3] == ["api", "--paginate"]:
                if "--slurp" in cmd: return 1, "unknown flag: --slurp"
                return 0, "\n".join(map(json.dumps, self.events))
            if cmd[1:3] == ["issue", "edit"]:
                if "--add-label" in cmd:
                    self.labels.add("hand")
                    event = "labeled"
                else:
                    self.labels.discard("hand")
                    event = "unlabeled"
                self.events.append({"id": len(self.events) + 1, "event": event,
                                    "actor": {"id": 42, "type": "Bot"}, "label": {"name": "hand"}})
                return 0, ""
            if cmd[1:3] == ["issue", "view"]:
                return 0, json.dumps({"title": "Tidy a.txt", "state": "OPEN",
                                      "labels": [{"name": label} for label in self.labels]})
            if cmd[1:3] == ["pr", "list"]: return 0, json.dumps([{"number": self.pr}] if self.pr else [])
            if cmd[1:3] == ["pr", "create"]: return 0, "https://github.com/o/r/pull/77\n"
            return 0, "gho_dummyOwnerToken0123456789\n" if cmd[1:3] == ["auth", "token"] else ""
        if cmd[0] == sys.executable: return 0, "started\n" if "--cloud-review" in cmd else "issue text"
        return sh_real(cmd, cwd or MAIN)
def go(n, what="run", pr=None, **m):
    """The real command line: `codex_task.py run|fix <n> ...` with this machine."""
    mode(**m); env = Env(pr)
    return T.main([what, str(n), "--model", "some-model", "--effort", "high", *(["--standing"] if what == "run" else [])], env=env, settings=settings()), env
def reading(pct):
    d = CXHOME / ".codex" / "sessions" / "2026"; shutil.rmtree(d, ignore_errors=True); d.mkdir()
    (d / "rollout-old.jsonl").write_text(json.dumps({"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60)), "type": "event_msg", "payload": {"type": "token_count",
        "info": {}, "rate_limits": {"primary": {"used_percent": pct, "window_minutes": 10080, "resets_at": 9999999999}, "secondary": None}}}) + "\n")
def folders(): return sorted(p.name for p in (WORK / "ws").iterdir() if p.is_dir())

reading(12.0); umask = os.umask(0o022)
rc, env = go(1, write={"a.txt": "codex\n", "new/tool.sh": "#!/bin/sh\n"}, x=["new/tool.sh"], closed=["a.txt"], gone=["gone.txt"])
check(rc == 0 and env.said[-1] == "RESULT: DONE https://github.com/o/r/pull/77", f"run: {env.said}")
check(show("lane/1", "a.txt")[1] == "codex\n" and show("lane/1", "new/tool.sh")[0] == 0 and show("lane/1", "gone.txt")[0] != 0 and show("main", "a.txt")[1] == "one\n",
      "changed, new and deleted files come back, on lane/1 only")
tree = {l.split("\t")[1]: l.split()[0] for l in sh_real(["git", "--git-dir", ORIGIN, "ls-tree", "-r", "lane/1"], TMP)[1].splitlines() if "\t" in l}
check(tree.get("run.sh") == tree.get("new/tool.sh") == "100755" and tree.get("link.txt") == "120000", f"scripts keep their run bit, a link of the repo stays as it is: {tree}")
ex = next((x for x in seen() if "exec" in x["argv"]), {"env": {}, "argv": []})
check(set(ex["env"]) - {"PWD", "OLDPWD", "SHLVL", "_", "LC_CTYPE"} == {"HOME", "USER", "LOGNAME", "PATH", "LANG"}, f"the run holds no token of the factory: {sorted(ex['env'])}")
check("issue text" in (WORK / "bin" / "prompt.txt").read_text() and not any("issue text" in x for x in ex["argv"]), "the prompt goes in on stdin")
f = env.stats[0][2] if env.stats else {}
check((f.get("plan_week_before"), f.get("plan_week_after"), f.get("input")) == (12.0, 14.0, 400), f"plan and tokens are read back: {f}")
check(any(a[-3:] == ["-KILL", "-u", USER] for a in env.system.calls) and folders() == [], f"its processes are ended, the folder is removed: {folders()}")
check(any(a[-3:-1] == ["g+rwX", "--"] for a in env.system.calls), "files Codex closed to others are opened to the shared group, as the Codex user")
check(os.umask(0o022) == 0o022, "the factory's own file mask is back after the run")
check(T.known_secrets(env, CFG) >= {"eyJdummyAccessToken0123456789", "gho_dummyOwnerToken0123456789"}, "its login is known to the secret check")
rc, env = go(1, "fix", 77, write={"a.txt": "second\n"})
check(rc == 0 and env.said[-1] == "RESULT: DONE #77" and show("lane/1", "a.txt")[1] == "second\n" and any("resume" in x["argv"] for x in seen()), f"a fix resumes the session: {env.said}")

# the files as the Codex user meets them
d, dest = Path(tempfile.mkdtemp(dir=TMP)), TMP / "dest"
man = T.hand_in(MAIN, d, ["a.txt", "run.sh", "link.txt", ".git/config"])
check(sorted(man) == ["a.txt", "run.sh"] and not (d / "link.txt").exists() and os.access(d / "run.sh", os.X_OK), f"a link is not followed on the way in (it could show a private file), scripts can run: {sorted(man)}")
shutil.copytree(MAIN, dest, symlinks=True); (dest / "out").symlink_to(TMP)
for rel in ("link.txt", "out/x.txt"):
    T._put(d / rel, b"evil")
    refused(lambda: T.hand_back(Sys(), d, dest, man, set()), "a link", f"a result written over a link of the worktree: {rel}"); (d / rel).unlink()
check(PRIVATE.read_text() == "private\n" and not (TMP / "x.txt").exists(), "nothing was written through a link")
(d / "l").symlink_to(PRIVATE); refused(lambda: T.hand_back(Sys(), d, dest, man, set()), "a link", "a link Codex made refuses the copy back")

# what stops a run
rc, env = go(2, write={"CLAUDE.md": "mine\n"}); check(rc == 1 and "a push check refused" not in env.said[-1] and "may not change" in env.said[-1] and not on_origin("lane/2"), f"protected files: {env.said[-1]}")
rc, env = go(3, write={"a.txt": "k = 'eyJdummyAccessToken0123456789'\n"}); check(rc == 1 and "secret" in env.said[-1] and not on_origin("lane/3"), f"a known secret is not pushed: {env.said[-1]}")
rc, env = go(4, login=1, write={"a.txt": "x\n"}); check(rc == 1 and "codex login" in env.said[-1] and not any("exec" in x["argv"] for x in seen()), f"a failed check starts nothing: {env.said[-1]}")
MODE_HOST.rename(TMP / "host-aside"); shutil.rmtree(CXHOME / ".codex" / "sessions" / "2026")      # #5997: no plan reading either: that ping is a model call too
for n, what, pr in ((6, "run", None), (1, "fix", 77)):
    rc, env = go(n, what, pr, write={"a.txt": "x\n"}); check(rc == 1 and "user check fails: code mode host" in env.said[-1] and not any("exec" in x["argv"] for x in seen()), f"no host: refused before any model call ({what}): {env.said[-1]}")
mode(); env = Env(); rc = T.main(["dry", "--model", "some-model"], env=env, settings=settings()); check(rc == 1 and "code mode host" in env.said[-1] and not any("exec" in x["argv"] for x in seen()), f"the dry run too: {env.said}")
(TMP / "host-aside").rename(MODE_HOST); reading(12.0)

# ---------------------------------------------------------------- #6174 a review and a tester run by Codex
import codex_judge as J, codex_auto, remote, reviewed_head, runner as R, tester
# the pieces a review and a tester run need (git, Node, browser, the preview site): one command says which is missing
rc, said, _ = cli("tools"); check(rc == 0 and said == ["PASS git", "PASS node", "PASS browser", "PASS preview site"], f"all pieces there: {said}")
box = next(x for x in seen() if x["argv"][0] == "sandbox")["argv"]
check("sandbox_mode=workspace-write" in box and J.L.NET in box, f"the browser is tried inside Codex's own sandbox, with the tester's network: {box}")
for sysm, m, want in ((Sys(versions=()), {}, ["git", "node"]), (Sys(versions=(("git", "git version 2"), ("node", "v18.0.0"))), {}, ["node"]), (Sys(), {"node_says": "Error: Cannot find module 'playwright'"}, ["browser", "preview site"]),
                      (Sys(), {"node_says": "browser 42\nsite 503"}, ["preview site"])):
    rc, said, _ = cli("tools", sysm, **m); check(rc == 1 and [l.split(":")[0][5:] for l in said if l.startswith("FAIL")] == want, f"missing pieces are named {want}: {said}")

HEAD = sh_real(["git", "--git-dir", ORIGIN, "rev-parse", "lane/1"], TMP)[1].strip()
sh_real(["git", "--git-dir", ORIGIN, "update-ref", "refs/pull/77/head", HEAD], TMP)
class Judge(Env):
    """GitHub of a PR: its head, and the comments that were really posted."""
    def __init__(self, head=HEAD, gate=(1, "CLOSED: no owner_q answer")): super().__init__(77); self.head, self.gate, self.posted, self.asked, self.sees, self.roles = head, gate, [], [], {}, {"reviewer", "tester"}
    def sh(self, cmd, cwd=None):
        cmd = [str(c) for c in cmd]; self.asked.append(cmd)
        if cmd[:3] == ["gh", "pr", "view"]: return 0, json.dumps({"headRefOid": self.head, "state": "OPEN"})
        if cmd[:3] == ["gh", "pr", "comment"]: self.posted.append((cmd[3], Path(cmd[cmd.index("--body-file") + 1]).read_text(encoding="utf-8"))); return 0, "url"
        if "owner_q.py" in " ".join(cmd): return self.gate
        return super().sh(cmd, cwd)
class Look(Sys):
    """Looks into the run folder at the moment Codex starts."""
    def __init__(self, env): super().__init__(); self.env = env
    def popen(self, argv, cwd):
        if "exec" in argv: self.env.sees = {str(p.relative_to(cwd)): p.read_text(encoding="utf-8", errors="replace") for p in Path(cwd).rglob("*") if p.is_file()}; self.env.names = {p.name for p in Path(cwd).rglob("*")}
        return super().popen(argv, cwd)
def judge(role, final, env=None, extra=(), ask="ASK-TEXT", **m):
    mode(say=final, **m); env = env or Judge(); env.system = Look(env)
    f = TMP / "ask.txt"; f.write_text(ask, encoding="utf-8")
    return J.main([role, "77", "--issue", "1", "--head", HEAD, "--model", "some-model", "--effort", "medium", "--ask", str(f), *extra], env=env, settings=settings()), env
GOOD = "Both axes checked, nothing wrong.\nREAD: diff=ok issue=ok gate=ok\nTEST: T1\nVERDICT: PASS"
T._put(MAIN / "CLAUDE.md", b"# rules of main\n")
rc, env = judge("review", GOOD, write={"a.txt": "changed by the reviewer\n"})
check(rc == 0 and env.said[-1].startswith("RESULT: DONE ") and len(env.posted) == 1 and env.posted[0][0] == "77", f"a review posts ONE comment on the PR: {env.said} {env.posted}")
body = env.posted[0][1]
com = [{"body": body, "createdAt": "2026-01-01T00:00:00Z", "author": {"login": "igalgerman"}}]
check(remote.verdict_from([body])[0] == "VERDICT: PASS" and reviewed_head.reviewed_head(body) == HEAD and tester.parse_level(body) == "T1", f"read by the same parsers as a cloud review, for this head: {body}")
check(R._on_head(body, "2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z", HEAD) and not R._on_head(body, "2027-01-01T00:00:00Z", "", "f" * 40), "it counts for the head it names and for no other")
import usage_monitor as UM; check(UM.parse_tokens([body]) == {"input": 400, "output": 20, "cache_read": 100}, f"the TOKENS line of the run: {body[-120:]}")
check("second" in env.sees["_factory/diff.patch"] and "issue text" in env.sees["_factory/issue.md"] and "CLOSED" in env.sees["_factory/gate.txt"] and "rules of main" in env.sees["AGENTS.md"], f"it gets the diff, the issue, the owner gate and MAIN's rules as files: {sorted(env.sees)}")
check(".git" not in env.names and not any("gho_dummy" in t or "eyJdummy" in t for t in env.sees.values()), "no .git and no token in its folder")
ex = next(x for x in seen() if "exec" in x["argv"])
check(set(ex["env"]) - {"PWD", "OLDPWD", "SHLVL", "_", "LC_CTYPE"} == {"HOME", "USER", "LOGNAME", "PATH", "LANG"} and not any("network_access" in x for x in ex["argv"]), "a reviewer has no token and no network")
check((WORK / "bin" / "prompt.txt").read_text() == "ASK-TEXT" and show("lane/1", "a.txt")[1] == "second\n" and not [f for f in folders() if f.startswith(("review-", "probe-"))] and not list(MAIN.parent.glob("wt-codex-*77")), "what a reviewer changes goes nowhere, its folders are removed")
check(not any(c[:2] == ["git", "push"] or "commit" in c for c in env.asked), "a reviewer run pushes nothing")
rc, env = judge("review", GOOD.replace("VERDICT: PASS", "VERDICT: FIX a.txt says second, the issue asks for third")); check(rc == 0 and R.parse_verdict(remote.verdict_from([env.posted[0][1]])[0])[0] == "fix", f"a FIX lands the same way: {env.said}")
# what is no review is never posted, and it is this run's failure, not the provider's (another reviewer takes the PR)
import provider_run as PR
for text, word in (("VERDICT: PASS", "READ"), (GOOD.replace("gate=ok", "gate=no"), "READ"), (GOOD.replace("VERDICT: PASS", "VERDICT: GREAT work"), "VERDICT"), ("nothing", "VERDICT"), (GOOD.replace("Both", "TEST: PASS\nBoth"), "TEST"),
                   (GOOD + "\neyJdummyAccessToken0123456789", "secret")):
    rc, env = judge("review", text); check(rc == 1 and not env.posted and word in env.said[-1] and "eyJ" not in env.said[-1] and PR.kind_of(rc, env.said[-1])[0] == "task", f"not posted ({word}): {env.said[-1]}")
rc, env = judge("review", GOOD, Judge(head="e" * 40)); check(rc == 1 and not env.posted and "moved" in env.said[-1], f"the PR head moved while it read: {env.said[-1]}")
rc, env = judge("review", GOOD, Judge(gate=(2, "unreadable"))); check(rc == 1 and not env.posted and not any("exec" in x["argv"] for x in seen()), f"an unreadable owner gate starts nothing: {env.said[-1]}")
env = Judge(); env.roles = set(); rc, env = judge("review", GOOD, env); check(rc == 1 and not env.posted and not any("exec" in x["argv"] for x in seen()), f"only while the role is on the router: {env.said[-1]}")
# the plan limits are the worker's
reading(75.0); rc, env = judge("review", GOOD); check(rc == 1 and "no new task from 75%" in env.said[-1] and not any("exec" in x["argv"] for x in seen()), f"no new review from the stop line: {env.said[-1]}")

PASS_ = "SCENARIO 1: open -> pass\nSCENARIO 2: play -> pass\nSCENARIO 3: back -> pass\nTEST: PASS"
T._put(MAIN / J.PREVIEW, b"// main's preview\n")
reading(12.0); rc, env = judge("test", PASS_, write={"_factory/shots/home.png": "png"})
check(rc == 0 and len(env.posted) == 1 and tester.result_from([env.posted[0][1]])[0] == "TEST: PASS" and reviewed_head.reviewed_head(env.posted[0][1]) == HEAD, f"a tester run writes TEST: PASS for the head: {env.said}")
info = R.pr_resume_info({"number": 77, "mergeable": "MERGEABLE", "headRefOid": HEAD, "commits": [{"committedDate": "2025-01-01T00:00:00Z"}], "comments": [{**com[0], "body": env.posted[0][1]}]})
check(tester.parse_result(info["test"])[0] == "pass", f"the runner reads it as the TEST result of this head: {info}")
ex = next(x for x in seen() if "exec" in x["argv"])["argv"]
check(J.L.NET in ex and any("NODE_PATH" in x and "PLAYWRIGHT_BROWSERS_PATH" in x for x in ex) and "approval_policy=never" in ex and ex[ex.index("-s") + 1] == "workspace-write", f"the tester has the browser and the network, the same fences: {ex}")
check(list((TMP / "runs").glob("test-77-*/shots/home.png")), "its screenshots stay on the factory's machine")
check(env.sees.get(J.PREVIEW) == "// main's preview\n", "it starts main's local preview on the PR's files, as a cloud tester does (#6163)")
MAIN_SHA = sh_real(["git", "rev-parse", "origin/main"], MAIN)[1].strip()      # #6464: a copy of current main beside the PR's, and its commit
check(env.sees.get("_factory/main_commit.txt", "").strip() == MAIN_SHA and env.sees.get("_factory/main/a.txt") == sh_real(["git", "show", "origin/main:a.txt"], MAIN)[1] and "_factory/open_issues.txt" in env.sees, f"the tester gets main, its commit and the open issues: {sorted(env.sees)}")
check(env.sees.get("a.txt") == "second\n" and not list(MAIN.parent.glob("wt-codex-*77")), "the PR's files stay the PR's, both worktrees are removed")
rc, env = judge("test", PASS_.replace("TEST: PASS", "TEST: FAIL open the shop, tap back twice")); check(rc == 0 and tester.parse_result(tester.result_from([env.posted[0][1]])[0]) == ("fail", "open the shop, tap back twice"), f"TEST: FAIL with its repro: {env.said}")
for text, word in (("TEST: PASS", "SCENARIO"), (PASS_.replace("2: play -> pass", "2: play -> fail"), "SCENARIO"), (PASS_.replace("TEST: PASS", "TEST: FAIL"), "TEST"), (PASS_ + "\nVERDICT: PASS", "VERDICT"), (PASS_.replace("2: play -> pass", "2: play -> pass (fault also on main)"), "MAIN-FAULT")):
    rc, env = judge("test", text); check(rc == 1 and not env.posted and word in env.said[-1], f"no TEST result ({word}): {env.said[-1]}")
rc, env = judge("test", PASS_, node_says="no browser"); check(rc == 1 and "browser" in env.said[-1] and not any("exec" in x["argv"] for x in seen()) and PR.kind_of(rc, env.said[-1])[0] == "task", f"no browser: no tester run, and the worker runs are not blocked: {env.said[-1]}")

class Quota(Sys):      # the fake pkill -u: ends the one fake codex of this test
    def popen(self, argv, cwd):
        if argv[-4:] == [L.PKILL, "-KILL", "-u", USER] and (WORK / "bin" / "pid").exists():
            try: os.kill(int((WORK / "bin" / "pid").read_text()), 9)
            except ProcessLookupError: pass
        return super().popen(argv, cwd)
Sys_, Sys = Sys, Quota; reading(12.0); t0 = time.time()
rc, env = go(5, hang=True, pct=81.0)
check(rc == 1 and env.said[-1].startswith("RESULT: LIMIT") and time.time() - t0 < 30 and not alive(int((WORK / "bin" / "pid").read_text())), f"the plan limit ends a run in the middle: {env.said[-1]}")
reading(12.0); (WORK / "bin" / "pid").unlink(); t0 = time.time(); mode(say=GOOD, hang=True, pct=81.0); env = Judge(); env.system = Quota(); (TMP / "ask.txt").write_text("x")
rc = J.main(["review", "77", "--issue", "1", "--head", HEAD, "--model", "some-model", "--effort", "medium", "--ask", str(TMP / "ask.txt")], env=env, settings=settings())
check(rc == 1 and env.said[-1].startswith("RESULT: LIMIT") and not env.posted and time.time() - t0 < 30, f"#6174: it ends a review too, and nothing is posted: {env.said[-1]}")
Sys = Sys_

# ---------------------------------------------------------------- one model call (#6180): the harness's `ask`, its child process run here with this machine
import contextlib, io
import codex_call as CX, localcfg, providers as P
rows = {"approver": "codex", "groomer": "codex", "checkers": "claude"}; real_load = localcfg.load
localcfg.load = lambda *a: {**real_load(), "role_routing": {**real_load()["role_routing"], **rows}}
TABLE = {"providers": {"codex": {"ids": {"astra": "gpt-9-astra"}}}}
children = []
def child(argv, input, timeout, **kw):
    children.append((argv, timeout)); env, out = Env(), io.StringIO(); env.say = lambda t: print(t)
    with contextlib.redirect_stdout(out): rc = CX.main([str(a) for a in argv[2:]], env=env, settings=settings(), prompt=input)
    children[-1] += (env,); return subprocess.CompletedProcess(argv, rc, out.getvalue(), "")
CX.RUN = child
def call(prompt="is it fine?", needs="text", timeout=600, step="approver", cwd=None, **m):
    mode(**m); reading(12.0); del children[:]; [(WORK / "bin" / f).unlink(missing_ok=True) for f in ("prompt.txt", "files.txt")]
    return CX.ask(prompt, model="astra", effort="medium", needs=needs, timeout=timeout, cwd=cwd, c=TABLE, step=step, entity="t", private=False)
def handed(f="files.txt"): p = WORK / "bin" / f; return p.read_text() if p.exists() else None
def ran(): return [x["argv"] for x in seen() if "exec" in x["argv"]]

got = call(say="It is fine.\nVERDICT: APPROVE\n\nRESULT: DONE\n")
check(got == ("ok", "It is fine.\nVERDICT: APPROVE", 430, ""), f"a whole answer comes back without its end line, with its tokens (400 in, 20 out, 100 read from the cache at a tenth): {got}")
a = ran()[0]; check(a[a.index("-m") + 1] == "gpt-9-astra" and "model_reasoning_effort=medium" in a and a[a.index("-s") + 1] == "workspace-write", f"the model of the table, the fences of every run: {a}")
check("is it fine?" in handed("prompt.txt") and handed() == "" and not any("is it fine?" in str(x) for x in children[0][0]) and not any("is it fine?" in x for c in children[0][2].system.calls for x in c), "the prompt goes in on stdin only, the folder is empty")
left = lambda: [f for f in folders() if f.startswith("call-")]
check(left() == [] and any(c[-3:] == ["-KILL", "-u", USER] for c in children[0][2].system.calls) and os.umask(0o022) == 0o022, f"nothing is left of it: {left()}")
check([(s[0], s[1], s[2]["step"], s[2]["harness"], s[2]["model"], s[2]["plan_week_before"], s[2]["input"]) for s in children[0][2].stats] == [(0, "codex_call", "t", "codex", "gpt-9-astra", 12.0, 400)], f"its use is in the run log: {children[0][2].stats}")
got = call(needs="repo", cwd=MAIN, step="groomer", say="CONFIRM r0\nRESULT: DONE", write={"a.txt": "changed by Codex"})
check(got[:2] == ("ok", "CONFIRM r0") and set(handed().split("\n")) == {"AGENTS.md", "CLAUDE.md", "a.txt", "gone.txt", "run.sh"} and (MAIN / "a.txt").read_text() == "one\n", f"it reads a copy of the tracked files, nothing comes back: {got} {handed()}")
# no whole answer = no answer, whatever its text says; and in the reason no word of Codex's
for what, kind, m in (("no end line", "task", {"say": "VERDICT: APPROVE"}), ("the end line in the middle", "task", {"say": "RESULT: DONE\nVERDICT: APPROVE"}), ("only the end line", "task", {"say": "RESULT: DONE"}),
                      ("it says it failed", "task", {"say": "VERDICT: APPROVE\nRESULT: FAILED Zorblat"}), ("a question", "task", {"say": "VERDICT: APPROVE\nQUESTION: Zorblat\nRESULT: DONE"}),
                      ("a turn that did not end", "task", {"say": "VERDICT: APPROVE\nRESULT: DONE", "end": "turn.started"}), ("exit 1", "task", {"say": "VERDICT: APPROVE\nRESULT: DONE", "rc": 1}),
                      ("its own login in the answer", "task", {"say": "VERDICT: APPROVE eyJdummyAccessToken0123456789\nRESULT: DONE"}), ("a failed user check", "login", {"login": 1})):
    got = call(**m); check(got[0] == kind and got[1] and not {"Zorblat", "APPROVE"} & set(re.findall(r"\w+", got[1] + got[3])), f"{what}: {got}")
reading(75.0); mode(say="x\nRESULT: DONE"); got = CX.ask("p", model="astra", effort="medium", needs="text", timeout=600, cwd=None, c=TABLE, step="approver", entity="t"); check(got[0] == "limit" and not ran(), f"at the start line of its plan week: {got}")
for what, kw in (("a step that runs commands", {"needs": "commands"}), ("a time limit too short for its checks", {"timeout": 60})):
    got = call(**kw); check(got[0] == "task" and not children, f"{what} is refused before anything starts: {got}")
got = call(step="checkers"); check(got[0] == "task" and not ran(), f"a step whose row does not name Codex: {got}")
t0 = time.time(); keep, CX.MIN_S = CX.MIN_S, 1; got = call(timeout=6, hang=True); CX.MIN_S = keep
check(got[0] == "timeout" and time.time() - t0 < 30 and left() == [], f"its time is up: the run is ended: {got}")
def gone(*a, **k): raise subprocess.TimeoutExpired("x", 1)
CX.RUN = gone; got = call(); check(got[0] == "timeout", f"a child that hangs itself: {got}"); CX.RUN = child
with L.one_at_a_time(Sys()): got = call(); check(got[0] == "busy", f"one Codex run at a time: {got}")
localcfg.load = real_load; os.umask(umask)

# ---------------------------------------------------------------- when Codex is on: Windows always, Linux once its settings file is there
import codex_auto, providers as P
conf = {"providers": {"codex": {"enabled": True}, "claude": {"enabled": True}}}
settings(); check(P.for_machine(conf, "posix") == conf and L.set_up("posix"), "a Linux machine with the Codex settings uses Codex")
runs = TMP / "auto"; (runs / ".runs" / "codex").mkdir(parents=True); (runs / ".runs" / "codex" / "approved-5.json").write_text("{}")
started = []; keep = codex_auto.HERE; codex_auto.HERE = runs; subprocess.Popen = lambda cmd, *a, **kw: started.append(cmd) if cmd[-1] == "pass" else _popen(cmd, *a, **kw)      # #5323: the settings read asks git
try:
    check(codex_auto.run_tick() == ["started"] and started[0][-1] == "pass", "the automatic fix pass starts there")
    (runs / ".runs" / "codex" / "auto.lock").unlink(); (TMP / "codex.json").unlink()
    check(codex_auto.run_tick() == [] and len(started) == 1 and not L.set_up("posix") and P.for_machine(conf, "posix")["providers"]["codex"]["enabled"] is False, "with no settings file it stays off, and raises no alarm")
finally: codex_auto.HERE, subprocess.Popen = keep, _popen
check(L.set_up("nt") and P.for_machine(conf, "nt") == conf, "Windows is as before")

shutil.rmtree(TMP, ignore_errors=True)
if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_codex_linux")

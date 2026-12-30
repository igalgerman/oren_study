#!/usr/bin/env python3
"""#4087 (#3742, #3709) the Codex launcher and the one-task run. Every Windows call and gh are replaced; git is real, on temp repos.
No user, no credential, no Codex run. Run: python3 tools/runner/test_codex.py"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

os.environ["OREN_TEST"] = "1"
TMP = Path(tempfile.mkdtemp(prefix="codex-test-"))
os.environ["PRIVATE_NAMES_FILE"] = str(TMP / "names.txt")
(TMP / "names.txt").write_text("Zzdummykid\n", encoding="utf-8")
os.environ.pop("KID_NAME", None)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_launch as L, codex_task as T, name_guard

# the guard's counter lives in the game tree; this test runs without it too, so it counts its own dummy name
_guard = name_guard.main
def _count(text, hes, ens): return sum(text.count(n) for n in (*hes, *ens))
name_guard.main = lambda argv, **kw: _guard(argv, count=_count, **kw)

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
def refused(fn, word, m):
    try: fn()
    except L.Refused as e: check(word in str(e), f"{m}: {e}")
    else: check(False, f"{m}: not refused")

WORK = TMP / "work"; (WORK / "ws").mkdir(parents=True)
CLOSED = TMP / "closed-folder"; CLOSED.mkdir()
EXE = str(TMP / "bin" / "codex.exe")
PY = WORK / "python" / "python.exe"; PY.parent.mkdir(); PY.write_text("x")
CFG = {"user": "dummyworker", "credential": "dummy-cred", "codex": EXE, "work": str(WORK), "sandbox": "unelevated", "deny": [str(CLOSED)],
       "python": str(PY)}
PASSWORD = "dummy-Password-123456"
AUTH = '{"tokens": {"access_token": "eyJdummyAccessToken0123456789"}}'

class Sys(L.System):
    """The machine: records every start; `codex` answers each command."""
    def __init__(self, codex=None, cred=("dummyworker", PASSWORD), busy_lock=False, fail=None, python_ok=True):
        self.codex, self.cred, self.calls, self.busy_lock, self.fail, self.python_ok = codex, cred, [], busy_lock, fail, python_ok
        self.top = b"OPEN:Windows\r\nOPEN:Users\r\nOPEN:$Recycle.Bin\r\nOPEN:CodexWorker\r\n"
        self.auth = AUTH
    selected, rules_ok = "unelevated", True
    def credential(self, target): return self.cred
    def lock(self, path): return None if self.busy_lock else object()
    def unlock(self, h): pass
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        self.calls.append((line, app, cwd, stdin, timeout))
        check(password not in line and password.encode() not in stdin, "the password is in no argument or input")
        if self.fail: raise L.Refused(self.fail)
        if "sys.flags.safe_path" in line:      # #4149: the tiny test, run through the PATH the launcher sets
            ok = self.python_ok and str(PY.parent) in line and "%PATH%" in line
            return (0, b"42\r\n", b"", False) if ok else (1, b"", b"'python' is not recognized", False)
        if "whoami" in line: return 0, b"pc\\dummyworker\r\n", b"", False
        if "login status" in line: return 0, b"Logged in", b"", False
        if " logout " in line: return 0, b"", b"", False
        if "taskkill.exe" in line:
            if self.codex: self.codex.killed.set()
            return 0, b"", b"", False
        if "for /f" in line: return 0, self.top, b"", False
        if "login --device-auth" in line:
            for t in ("open https://example.invalid/device", "code ABCD"): echo(t)
            return 0, b"", b"", False
        if " sandbox " in line: (Path(cwd) / "probe.txt").write_text("ok"); return 0, b"", b"", False
        if str(CLOSED) in line: return 1, b"", b"", False
        if "auth.json" in line: return (0 if self.auth else 1), self.auth.encode(), b"", False
        if "sandbox selection" in line: return 0, f"x.log:[2026-12-21 codex.exe] Windows sandbox selection: {self.selected}\r\n".encode(), b"", False
        if "findstr" in line: return (0, self.codex.tokens(line), b"", False) if self.codex and self.codex.tokens(line) else (1, b"", b"", False)
        if "CODEX_HOME=" in line: return 1, b"", b"Not logged in", False      # #5061: the free start check
        if "hardstops.rules" in line: return (0 if self.rules_ok else 1), b"", b"", False
        if " exec " in line: return self.codex.run(Path(cwd), stdin.decode("utf-8"), line)
        return 1, b"", b"", False

# ---------------------------------------------------------------- the launcher (#3742)
s = Sys()
rc, out, _, late = L.launch(CFG, s, "x.exe a", "x.exe", stdin="שלום")
check(s.calls[-1][2] == str(WORK) and s.calls[-1][3] == "שלום".encode("utf-8"), "working folder under work, prompt on stdin only")
refused(lambda: L.launch(CFG, s, "x" * 1025, "x.exe"), "limit 1024", "a long command line is refused")
refused(lambda: L.launch(CFG, s, "x", "x.exe", cwd=TMP), "not under", "a working folder outside the work folder")
n = len(s.calls)
refused(lambda: L.launch(CFG, Sys(cred=None), "x", "x.exe"), "no stored credential", "a missing credential")
refused(lambda: L.launch(CFG, Sys(cred=("someoneelse", PASSWORD)), "x", "x.exe"), "another user", "a credential of another user")
check(len(s.calls) == n, "nothing started on a refusal")
p = TMP / "codex.json"
refused(lambda: L.load_settings(TMP / "missing.json"), "missing", "no settings file")
p.write_text(json.dumps({**CFG, "credential": ""}), encoding="utf-8"); refused(lambda: L.load_settings(p), "credential", "incomplete settings")
p.write_text(json.dumps({**CFG, "sandbox": "elevated"}), encoding="utf-8"); refused(lambda: L.load_settings(p), "sandbox", "the elevated sandbox reaches the owner's folders")
p.write_text(json.dumps({**CFG, "disable": ["x y"]}), encoding="utf-8"); refused(lambda: L.load_settings(p), "lists", "a feature switch is one word")
p.write_text(json.dumps(CFG), encoding="utf-8"); check(L.load_settings(p)["user"] == "dummyworker", "complete settings load")
for mode, sysm, want in (("check", Sys(), "PASS"), ("check", Sys(fail="the Codex user could not start the program (Windows error 1326)"), "could not start")):
    said = []; L.scrub.HOME = TMP
    rc = L.main([mode], sysm, p, said.append)
    check(rc == (0 if want == "PASS" else 1) and len(said) == 1 and want in said[0] and PASSWORD not in said[0], f"check prints one line: {said}")
# ---- #4149: the Codex user's own Python, inside its work folder
said = []
check(L.main(["check"], Sys(python_ok=False), p, said.append) == 1 and said == ["FAIL"] and "codex python" in (TMP / L.CHECK_LOG).read_text(),
      "a Python that cannot run the tiny test fails the check and names it")
PY.rename(PY.with_name("gone.exe")); said = []
check(L.main(["check"], Sys(), p, said.append) == 1 and "python.exe: not found" in (TMP / L.CHECK_LOG).read_text(), "a missing Python fails the check and names it")
PY.with_name("gone.exe").rename(PY)
nopy = {k: v for k, v in CFG.items() if k != "python"}; q = TMP / "nopy.json"; q.write_text(json.dumps(nopy), encoding="utf-8"); said = []
check(L.main(["check"], Sys(), q, said.append) == 1 and "python: not set" in (TMP / L.CHECK_LOG).read_text(), "no python setting fails the check")
for bad in ("python.exe", str(TMP / "elsewhere" / "python.exe")):
    q.write_text(json.dumps({**CFG, "python": bad}), encoding="utf-8")
    refused(lambda: L.load_settings(q), "python", f"python outside the work folder is refused: {bad}")
for ch in "%&^":
    q.write_text(json.dumps({**CFG, "work": str(WORK) + ch}), encoding="utf-8"); refused(lambda: L.load_settings(q), "cmd.exe", f"a {ch} in a path is refused")
wl = L.with_python(CFG, "codex.exe exec -")
check(wl.startswith('"') and f'set "PATH={PY.parent};%PATH%"' in wl and wl.endswith('codex.exe exec -"'), f"the PATH has the Python first: {wl}")
check(L.with_python(nopy, "codex.exe exec -") == L.cmd_line("codex.exe exec -"), "no python setting: the command is unchanged apart from cmd")
class Open(Sys):
    def run_as(self, *a, **k):
        if str(CLOSED) in a[2]: return 0, b"", b"", False
        return super().run_as(*a, **k)
said = []
check(L.main(["check"], Open(), p, said.append) == 1 and said == ["FAIL"] and "closed 1" in (TMP / L.CHECK_LOG).read_text(), "an open private folder fails the check")
newer = Sys(); newer.top += b"OPEN:made-later\r\n"
said = []
check(L.main(["check"], newer, p, said.append) == 1 and "made-later" in (TMP / L.CHECK_LOG).read_text(), "a folder made after the setup fails the check")
gone = Sys(); check(L.main(["logout"], gone, p, said.append) == 0 and "logout" in gone.calls[-1][0], "logout")
k = Sys(); L.kill_all(CFG, k)
check("USERNAME eq" in k.calls[-1][0] and "dummyworker" in k.calls[-1][0] and "IMAGENAME ne taskkill.exe" in k.calls[-1][0], "only the Codex user's processes are ended")
said = []
check(L.main(["login"], Sys(), p, said.append) == 0 and said == ["open https://example.invalid/device", "code ABCD"], f"login shows the code: {said}")
said = []
check(L.main(["login"], Sys(busy_lock=True), p, said.append) == 1 and "one at a time" in said[0], "a second run is refused")
# #3742: a run that timed out is a failure, with one line
class Late(Sys):
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        self.calls.append((line, app, cwd, stdin, timeout)); return 1, b"", b"", True
for mode in ("login", "logout"):
    said = []
    check(L.main([mode], Late(), p, said.append) == 1, f"{mode} that timed out fails")
said = []
check(L.main(["check"], Late(), p, said.append) == 1 and said == ["FAIL"], f"check that timed out prints FAIL only: {said}")
# #3742: the real CreateProcessWithLogonW call, with a fake advapi32: NULL environment block, full program path, password in its own argument only
import ctypes as _ct
box = []
class _Fn:
    def __call__(self, *a): box.append(a); return 1
class _Dll:
    def __init__(self): self.CreateProcessWithLogonW = _Fn()
_win = getattr(_ct, "WinDLL", None)
_ct.WinDLL = lambda name, **kw: _Dll()
try:
    class _SI(_ct.Structure): _fields_ = [("cb", _ct.c_int)]
    L.System().create(None, "dummyworker", PASSWORD, 'x.exe "a b"', "C:\\codex\\codex.exe", str(WORK), _SI(), _SI())
finally:
    if _win is None: del _ct.WinDLL
    else: _ct.WinDLL = _win
user_, domain_, pw_, flags_, app_, cmd_, cflags_, env_, cwd_ = box[0][:9]
check(env_ is None, "the environment block is NULL: nothing of the factory is inherited")
check(flags_ == 1, "LOGON_WITH_PROFILE")
check(pw_ == PASSWORD and PASSWORD not in str(cmd_) + str(app_) + str(cwd_), "the password is in its own argument only")
check(app_ == "C:\\codex\\codex.exe" and cmd_.value == 'x.exe "a b"', "the full program path and the command line as given")
real = L.System(); h = real.lock(TMP / "l.lock")
check(h is not None, "the lock is taken")
real.unlock(h)

# ---------------------------------------------------------------- the command, success and limit detection (#3709)
argv = T.exec_argv(CFG, WORK / "ws" / "t1", "some-model", "high")
line = subprocess.list2cmdline(argv)
for f in ("apps", "plugins", "remote_plugin", "browser_use", "computer_use", "hooks", "multi_agent"):
    check(f"--disable {f}" in line, f"{f} is off")
check("web_search=disabled" in line and "windows.sandbox=unelevated" in line and "--ignore-user-config" in line, "web search off, sandbox set, no user config")
check("approval_policy=never" in argv and "workspace-write" in argv, "#5061: asks nothing, sandbox on")
check(argv.index("windows.sandbox=unelevated") < argv.index("exec"), "#5061: the sandbox switch is before exec (after it codex 0.177 ignores it and the run is read-only)")
for k, v in (("selected", "disabled"), ("rules_ok", False)):
    s5 = Sys(); setattr(s5, k, v); bad5 = [n for n, ok, _ in L.checks(CFG, s5) if not ok]
    check(len(bad5) == 1, f"#5061: a run is refused when {k} = {v}: {bad5}")
check(not any(w in line for w in ("dangerously", "danger-full-access", "--search", "--approve-for-me", "--add-dir")), "no bypass flag")
check(argv[-1] == "-" and argv[argv.index("-m") + 1] == "some-model" and "model_reasoning_effort=high" in argv, "model and effort per run, prompt on stdin")
check(len(L.with_python(CFG, line)) < L.CMD_MAX, "the run line with the PATH fits the limit")
check(len(line) < L.CMD_MAX - 100, f"the command line fits with room for long paths: {len(line)}")

def events(text="", done=True, extra=()):
    ev = [{"type": "thread.started", "thread_id": "abc-123"}, {"type": "turn.started"}]
    if text: ev.append({"type": "item.completed", "item": {"type": "agent_message", "text": text}})
    ev += list(extra)
    if done: ev.append({"type": "turn.completed", "usage": {}})
    return "\n".join(json.dumps(e) for e in ev)
P = T.parse
for why in ("stopped: tests are red", "codex exit"):
    got = P(events(f"RESULT: FAILED {why}"), "", 0, False)
    check((got["status"], got["kind"], got["why"]) == ("failed", "reported", why), f"worker text stays a reported failure: {got}")
    check(T.public_line(got["status"], got["kind"]) == "RESULT: FAILED Codex reported FAILED", f"fixed public line for {why}")
check(P("", "", 1, False)["kind"] == "exit", "a genuine early exit")
check(T.public_line("failed", "exit") == "RESULT: FAILED Codex ended early", "a genuine early exit has a distinct public line")
check(T.public_line("failed", "kept") == "RESULT: FAILED Codex ended early", "a retained folder has the early-end public line")
check(T.public_line("failed", "stopped") == "RESULT: LIMIT plan limit", "a watch stop with no plan reading is published as the plan limit (#6272)")
check(T.public_line("limit", "stopped") == "RESULT: LIMIT plan limit", "the watch confirmed a plan limit")
check(P("", "Your workspace is out of credits", 1, False)["kind"] == "limit", "a genuine plan limit")
check(P(events("SUMMARY: x\nRESULT: DONE"), "", 0, False)["status"] == "ok", "a completed turn with RESULT: DONE")
check(P(events("I cannot write, the workspace is read-only."), "", 0, False)["status"] == "failed", "exit 0 alone is not success")
check(P(events("RESULT: DONE", done=False), "", 0, False)["status"] == "failed", "no completed turn is not success")
check(P(events("RESULT: FAILED no runtime"), "", 0, False)["why"] == "no runtime", "a reported failure")
check(P(events("QUESTION: which? (recommend: a)"), "", 0, False)["status"] == "question", "a question")
check(P(events("I fixed the rate limit and usage limit code.\nRESULT: DONE"), "warn: rate limit", 0, False)["status"] == "ok", "limit words of a good run are no limit")
check(P(events(done=False, extra=[{"type": "turn.failed", "error": {"code": "usage_limit_exceeded"}}]), "", 1, False)["status"] == "limit", "a limit error event")
check(P(events("the rate limit code", done=False), "boom", 1, False)["status"] == "failed", "the agent's text is never a limit")
check(P("", "Your workspace is out of credits", 1, False)["status"] == "limit", "out of credits on stderr")
check(P("", "", 0, True)["why"] == "timed out", "a timeout")
# #5997: the line codex 0.180.0 really writes when its host is not next to it (exit 0, the turn completes)
HOSTLESS = {"type": "item.completed", "item": {"id": "item_1", "type": "error", "severity": "warning", "message": "Code Mode is unavailable because failed to spawn code-mode host /opt/codex/codex-code-mode-host: host executable was not found. "
            "Code mode will fail closed; enable `features.code_mode_host` and install `codex-code-mode-host`."}}
for said, rc in (("RESULT: DONE", 0), ("RESULT: FAILED no tool works here", 0), ("QUESTION: which login?", 0), ("", 0), ("RESULT: FAILED rate limit", 1)):
    got = P(events(said, extra=[HOSTLESS]), "", rc, False)
    check((got["status"], got["why"]) == ("failed", T.NO_HOST), f"no code mode host = one fixed reason, whatever Codex wrote ({said!r}): {got}")
quoted = [{"type": "item.completed", "item": {"type": "command_execution", "aggregated_output": HOSTLESS["item"]["message"]}}, {"type": "item.completed", "item": {"type": "error", "message": "Under-development features enabled: code_mode."}}]
check(P(events("I read: " + HOSTLESS["item"]["message"] + "\nRESULT: DONE", extra=quoted), "", 0, False)["status"] == "ok", "the same words in a file Codex read or in its own text, and another warning, are no failure")

# ---------------------------------------------------------------- the hand-off
SRC = TMP / "src"
for rel, text in {"CLAUDE.md": "# rules\nkeep it simple\n", "sub/CLAUDE.md": "sub rules\n", "a.txt": "one\n", "gone.txt": "bye\n",
                  ".claude/skills/mp-tdd/SKILL.md": "tdd\n", ".github/workflows/w.yml": "on: push\n", ".git": "gitdir: x\n"}.items():
    T._put(SRC / rel, text.encode())
files = ["CLAUDE.md", "sub/CLAUDE.md", "a.txt", "gone.txt", ".claude/skills/mp-tdd/SKILL.md", ".github/workflows/w.yml", ".git"]
def fresh(extra=()):
    task, dest = Path(tempfile.mkdtemp(dir=TMP)), Path(tempfile.mkdtemp(dir=TMP))
    shutil.copytree(SRC, dest, dirs_exist_ok=True)
    m = T.hand_in(SRC, task, [*files, *extra])
    return task, dest, m, set(T.generated(SRC, m))
task, dest, m, made = fresh()
check(not (task / ".git").exists() and ".git" not in m, "copy in leaves out .git")
ag = (task / "AGENTS.md").read_text()
check(ag.endswith("# rules\nkeep it simple\n") and "Generated from CLAUDE.md" in ag and (task / "sub" / "AGENTS.md").exists(), "AGENTS.md is written from CLAUDE.md")
check((task / ".agents" / "skills" / "mp-tdd" / "SKILL.md").read_text() == "tdd\n", "the project skills are where Codex looks")
(task / "a.txt").write_text("two\n"); (task / "new" ).mkdir(); (task / "new" / "n.txt").write_text("n"); (task / "gone.txt").unlink()
(task / "AGENTS.md").write_text("edited"); T._put(task / "__pycache__" / "x.pyc", b"x"); T._put(task / ".agents" / "note", b"x")
got = T.hand_back(Sys(), task, dest, m, made)
check(sorted(got) == ["a.txt", "gone.txt", "new/n.txt"], f"changes, new files and deletions come back, nothing generated: {got}")
check((dest / "a.txt").read_text() == "two\n" and not (dest / "gone.txt").exists() and not (dest / "AGENTS.md").exists(), "the worktree has them")
for name, rel, word in (("a .git entry", "new/.git/config", ".git"), ("a short .git name", "GIT~1/c", ".git"), ("a workflow", ".github/workflows/w.yml", "may not change"),
                        ("a hook", ".claude/hooks/guard.py", "may not change"), ("the rules", "sub/CLAUDE.md", "may not change"), ("a new git hook", ".githooks/pre-push", "may not change")):
    task, dest, m, made = fresh()
    T._put(task / rel, b"evil"); (task / "a.txt").write_text("changed")
    refused(lambda: T.hand_back(Sys(), task, dest, m, made), word, name)
    check((dest / "a.txt").read_text() == "one\n", f"{name}: nothing is copied back")
class Linked(Sys):
    def is_link(self, p): return p.endswith("a.txt")
task, dest, m, made = fresh()
refused(lambda: T.hand_back(Linked(), task, dest, m, made), "a link", "a link refuses the whole copy back")
# #3742: a path that leaves the task folder is refused, going in and coming back
for bad_rel in ("../x.txt", "sub/../../x.txt", "/abs.txt", "C:/abs.txt"):
    task_, dest_ = Path(tempfile.mkdtemp(dir=TMP)), Path(tempfile.mkdtemp(dir=TMP))
    refused(lambda: T.hand_in(SRC, task_, [bad_rel]), "outside", f"copy in refuses {bad_rel}")
    refused(lambda: T.hand_back(Sys(), task_, dest_, {bad_rel: "0" * 64}, set()), "outside", f"copy back refuses a manifest path {bad_rel}")
os.link(task / "sub" / "CLAUDE.md", task / "second-name")
refused(lambda: T.hand_back(Sys(), task, dest, m, made), "not a plain file", "a hard link")

# #4669: an unreadable temp folder (tmp + 8 random characters) that is not in the manifest is skipped and named; anything else still refuses
_scan = T.B._scandir
def closed(*names):
    def scan(path):
        if Path(path).name in names: raise PermissionError(13, "denied", str(path))
        return _scan(path)
    return scan
try:
    for where in ("", "sub/"):
        task, dest, m, made = fresh()
        T._put(task / f"{where}tmpm8tzk6hk" / "x.txt", b"x"); (task / "a.txt").write_text("two\n")
        T.B._scandir = closed("tmpm8tzk6hk"); skipped = []
        got = T.hand_back(Sys(), task, dest, m, made, skipped)
        check("a.txt" in got and set(skipped) == {".codex-tmp", f"{where}tmpm8tzk6hk"} and (dest / "a.txt").read_text() == "two\n",
              f"an unreadable temp folder {where!r} is skipped and named: {got} {skipped}")
    task, dest, m, made = fresh()
    T._put(task / "tmpm8tzk6hk" / "x.txt", b"x"); T.B._scandir = closed("tmpm8tzk6hk")
    refused(lambda: T.hand_back(Sys(), task, dest, {**m, "tmpm8tzk6hk/x.txt": "0" * 64}, made), "cannot be read", "an unreadable folder holding a manifest file refuses")
    for name in ("secretfolder", "tmp123", "tmpm8tzk6hkk", "TMPm8tzk6hk!"):
        task, dest, m, made = fresh()
        T._put(task / name / "x.txt", b"x"); T.B._scandir = closed(name)
        refused(lambda: T.hand_back(Sys(), task, dest, m, made, []), "cannot be read", f"an unreadable folder named {name} refuses")
    task, dest, m, made = fresh()
    T.B._scandir = _scan; (task / "a.txt").chmod(0)
    class Deny(Sys): pass
    orig = Path.read_bytes
    Path.read_bytes = lambda self: (_ for _ in ()).throw(PermissionError(13, "denied")) if self.name == "a.txt" and self.parent == task else orig(self)
    try: refused(lambda: T.hand_back(Sys(), task, dest, m, made, []), "cannot be read", "an unreadable manifest file refuses")
    finally: Path.read_bytes = orig
finally: T.B._scandir = _scan

# #5472: skipped folders are opaque even when they can be opened.
task, dest, m, made = fresh()
(task / "a.txt").write_text("two\n")
for folder in (".codex-tmp", ".backup-snapshot", "sub/.tmp-cache", "tmpabcd1234"):
    T._put(task / folder / ".git" / "config", b"temporary repository")
    os.link(task / folder / ".git" / "config", task / folder / "second-name")
attempted = []
def no_temp_scan(path):
    if Path(path).name == ".codex-tmp":
        attempted.append(path)
        raise PermissionError(13, "denied", str(path))
    if Path(path).name in {".backup-snapshot", ".tmp-cache", "tmpabcd1234"}:
        raise AssertionError(f"opened a stray temporary folder: {path}")
    return _scan(path)
T.B._scandir = no_temp_scan
try:
    skipped = []
    try: got = T.hand_back(Sys(), task, dest, m, made, skipped)
    except L.Refused as e: got = str(e)
    check(got == ["a.txt"] and not attempted and (dest / "a.txt").read_text() == "two\n", f"only the real change comes back: {got}")
    check(set(skipped) >= {".backup-snapshot", "sub/.tmp-cache", "tmpabcd1234"}, f"stray folders are named: {skipped}")
finally: T.B._scandir = _scan

class LinkedTemp(Sys):
    def is_link(self, p):
        return Path(p).name == ".codex-tmp" or super().is_link(p)
refused(lambda: T.hand_back(LinkedTemp(), task, dest, m, made), "a link", "the reserved folder itself cannot be a link")

tracked_temp = ".backup-tracked/nested/file.txt"
T._put(SRC / tracked_temp, b"before")
task, dest, m, made = fresh([tracked_temp])
T._put(task / tracked_temp, b"after")
T._put(task / "sub/.codex-tmp/file.txt", b"ordinary nested file")
got = T.hand_back(Sys(), task, dest, m, made)
check(got == [tracked_temp, "sub/.codex-tmp/file.txt"] and (dest / tracked_temp).read_bytes() == b"after",
      "a temp-like folder holding tracked files and a nested .codex-tmp are handled normally")

# The factory's first delete removed the branch files, but the OS refused two temp files.
_rmtree = T.B._rmtree
def leave_temp(path, ignore_errors=False):
    remaining = Path(path)
    if remaining != task: return  # the factory still cannot delete the worker-only file after the move
    _rmtree(task)
    T._put(task / ".codex-tmp" / "read-only.txt", b"leftover")
    (task / ".codex-tmp" / "read-only.txt").chmod(0o400)
    T._put(task / "sub/.tmp-stray" / "worker-only.txt", b"leftover")
T.B._rmtree = leave_temp
said = []
try:
    try: T.clear_folder(task, Sys(), m, said.append)
    except L.Refused as e: check(False, f"temp files alone must allow a clean fix workspace: {e}")
    check(not task.exists(), "a fix can hand in fresh files at the original session path")
    check(len(said) == 1 and "temp files left" in said[0], "the factory reports where any undeletable temp files went")
finally:
    T.B._rmtree = _rmtree
    for read_only in TMP.glob(f"{task.name}-temp-*/workspace/.codex-tmp/read-only.txt"):
        read_only.chmod(0o600)

# #5472: fresh and fix runs give the worker the same temp-file instructions
for points in ("", "fix the review point"):
    pt = T.prompt(5, "issue text", points)
    check(all(word in pt for word in (".codex-tmp/", "temp and backup files", "TMP", "TEMP")),
          "the prompt reserves the same folder for all temp and backup files")
    check("never delete temp files" in pt and "delete every temp folder" not in pt and "delete it before you finish" not in pt,
          "the prompt leaves temp cleanup to the factory")
    check("Leftover temp files or a refused cleanup are never a reason for `RESULT: FAILED`." in pt,
          "leftover temp files and refused cleanup are no reason for a failed result")

# ---------------------------------------------------------------- known secrets, words that go to GitHub
vals = T.secret_values(["KEY=abcdefgh12345678XYZ\npath=C:\\Users\\x\\very-long-folder\nshort=abc\n", AUTH])
check("abcdefgh12345678XYZ" in vals and "eyJdummyAccessToken0123456789" in vals and not any(v.startswith("C:") for v in vals), f"values: {len(vals)}")
HEAD_ = "diff --git a/f.py b/f.py\n+++ b/f.py\n"
check(T.leaks(HEAD_ + "+token = 'abcdefgh12345678XYZ'\n", vals) == ["f.py"] and not T.leaks(HEAD_ + "+ok\n-abcdefgh12345678XYZ\n", vals), "only added lines")
home = TMP / "home"; T._put(home / "k.txt", b"v" * 20); T._put(home / "run.log", b"l" * 20); T._put(home / "codex.json", b"c" * 20)
check(T.private_texts(home) == ["v" * 20], "logs and the Codex settings are not secrets")
check(T.leaks("diff --git a/x b/eyJdummyAccessToken0123456789\n", vals) == ["a file name"], "a secret as a file name")
check(T.closing(["tools/runner/x.py"], 5) == "Fixes #5" and T.closing(["oren2/core.html"], 5) == "Refs #5", "a game change waits for its live proof")  # game-tree-ok: a path string only
check(T.newest_plan([{"week_pct": 5.0, "at": "2026-12-14T10:00:00Z"}, {"week_pct": 9.0, "at": "2026-12-14T11:00:00Z"}], 0)[0] == 9.0, "the newest reading")
check(T.newest_plan([{"week_pct": 90.0, "at": "2026-12-01T10:00:00Z", "week_reset": 100}], 200)[0] is None and T.newest_plan([], 0)[0] is None, "a reset or missing reading is unknown")

# ---------------------------------------------------------------- one whole task: run -> branch, PR, review; then every way it stops
def sh_real(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr
ORIGIN, MAIN = TMP / "origin.git", TMP / "repo" / "a"
subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(ORIGIN)], check=True)
MAIN.parent.mkdir()
subprocess.run(["git", "clone", "-q", str(ORIGIN), str(MAIN)], check=True, capture_output=True)
for k, v in (("user.name", "t"), ("user.email", "t@example.invalid")): sh_real(["git", "config", k, v], MAIN)
shutil.copytree(SRC, MAIN, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
for c in (["git", "checkout", "-q", "-b", "main"], ["git", "add", "-A"], ["git", "commit", "-qm", "base"], ["git", "push", "-q", "origin", "main"]):
    sh_real(c, MAIN)

NOW_ISO = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
class Codex:
    def __init__(self, write, final="SUMMARY: did it, fixes #999\nRESULT: DONE", rc=0, done=True, extra=(), hang=False):
        self.write, self.final, self.rc, self.done, self.extra, self.prompt, self.folder = write, final, rc, done, extra, "", None
        self.lines, self.folders, self.no_session, self.crash_resume = [], [], False, False
        self.hang, self.killed, self.hang_s = hang, threading.Event(), 10
        self.pings, self.ping_fail, self.ping_pct = [], False, 10.0
    def run(self, folder, prompt, line):
        if "PING-ONLY" in prompt:      # #4613: the refresh call: tiny, no repo files, then a fresh reading
            self.pings.append((folder, line, not list(folder.iterdir())))
            if self.ping_fail: return 1, b"", b"error: boom", False
            self.pct, self.at = self.ping_pct, NOW_ISO
            return 0, events("ok", True, ()).encode(), b"", False
        self.prompt, self.folder = prompt, folder
        self.lines.append(line); self.folders.append(folder)
        if " resume " in line and self.no_session: return 1, b"", b"error: no session found", False
        if " resume " in line and self.crash_resume:      # #4158: the session was found and started, then the run crashed
            return 1, json.dumps({"type": "thread.started", "thread_id": "abc-123"}).encode(), b"boom", False
        check((folder / "AGENTS.md").exists() and not (folder / ".git").exists(), "Codex sees the rules and no git")
        for rel, text in self.write.items(): T._put(folder / rel, text.encode())
        if self.hang: self.killed.wait(self.hang_s)       # a long run: it ends only when the factory ends the Codex user's processes
        return self.rc, events(self.final, self.done, self.extra).encode(), b"", False
    def tokens(self, line):
        if self.pct == "none": return b""
        if self.pct is not None: return self.line(self.pct, self.at)
        return self.line(14.0 if "abc-123" in line else 12.0, NOW_ISO)
    pct, at = None, NOW_ISO
    def line(self, pct, at):
        def one(pct, at): return "C:\\x\\rollout-abc-123.jsonl:" + json.dumps({"timestamp": at, "type": "event_msg", "payload": {"type": "token_count",
            "info": {"total_token_usage": {"input_tokens": 500, "cached_input_tokens": 100, "output_tokens": 20}},
            "rate_limits": {"primary": {"used_percent": pct, "window_minutes": 10080, "resets_at": 9999999999}, "secondary": None}}})
        return one(pct, at).encode()

class Env(T.Env):
    def __init__(self, codex, pr=None, state="OPEN", labels=(), busy=False, points="fix this"):
        self.system, self.repo, self.main, self.codex = Sys(codex), "o/r", MAIN, codex
        self.busy, self.owner_id, self.private, self.runs = (lambda: busy), "U1", home, TMP / "runs"
        shutil.rmtree(self.runs, ignore_errors=True)
        self.owner_sessions, self.gh_hosts, self.limits = TMP / "no-sessions", None, {"poll_s": 0.05, "start_pct": 75, "max_pct": 80}
        self.pr, self.state, self.labels, self._points = pr, state, set(labels), points
        self.events = []
        self.gh, self.said, self.stats, self.ran = [], [], [], []
        self.say = self.said.append
    def stat(self, n, event, **f): self.stats.append((n, event, f))
    def points(self, pr): return self._points
    tester = ""; merge_state = "MERGEABLE"; going = False; issue_body = ""
    def ci_going(self, n, pr): return self.going
    def tester_points(self, n): return self.tester
    held = ""
    def merged_hold(self, n): return self.held
    def mergeable(self, pr): return self.merge_state
    def sh(self, cmd, cwd=None):
        cwd = cwd or self.main
        self.ran.append(cmd)
        if cmd[0] == "gh":
            self.gh.append(cmd)
            if cmd[1:3] == ["api", "user"]: return 1, "403"
            if cmd[1:3] == ["api", "--paginate"]: return 0, "\n".join(map(json.dumps, self.events))
            if cmd[1:3] == ["issue", "edit"]:
                if "--add-label" in cmd:
                    self.labels.add("hand")
                    event = "labeled"
                else:
                    self.labels.discard("hand")
                    event = "unlabeled"
                self.events.append({"id": len(self.events) + 1, "event": event,
                                    "actor": {"id": 1, "type": "Bot"}, "label": {"name": "hand"}})
                return 0, ""
            if cmd[1:3] == ["issue", "view"]: return 0, json.dumps({"title": "Tidy a.txt", "state": self.state, "labels": [{"name": x} for x in self.labels], "body": self.issue_body})
            if cmd[1:3] == ["pr", "list"]: return 0, json.dumps([{"number": self.pr}] if self.pr else [])
            if cmd[1:3] == ["pr", "create"]:
                self.body = Path(cmd[cmd.index("--body-file") + 1]).read_text(encoding="utf-8")
                return 0, "https://github.com/o/r/pull/77\nCreating pull request\n"
            if cmd[1:3] == ["auth", "token"]: return 0, "gho_dummyOwnerToken0123456789\n"
            return 0, ""
        if cmd[0] == sys.executable: return (0, "started https://example.invalid/review\n") if "--cloud-review" in cmd else (0, self.issue_body or "issue text")
        return sh_real(cmd, cwd)

def go(env, n, mode="run", quote="run it with codex"):
    env.runs.mkdir(parents=True, exist_ok=True)
    try: return T.run_task(env, CFG, n, mode, "some-model", "high", quote)
    except L.Refused as e: env.said.append(f"RESULT: FAILED {e}"); return 1
def remote(br): return sh_real(["git", "--git-dir", str(ORIGIN), "show", f"{br}:a.txt"], TMP)

temp_outputs = {".codex-tmp/.git/config": "scratch repo", ".backup-snapshot/file.txt": "backup", "sub/.tmp-cache/file.txt": "cache"}
def temps_uncommitted(branch):
    rc, paths = sh_real(["git", "--git-dir", str(ORIGIN), "ls-tree", "-r", "--name-only", branch], TMP)
    return rc == 0 and not set(paths.splitlines()) & temp_outputs.keys()

env = Env(Codex({"a.txt": "codex\n", **temp_outputs}))
rc = go(env, 1)
check(rc == 0 and env.said[-1] == "RESULT: DONE https://github.com/o/r/pull/77", f"run: {env.said}")
check(remote("lane/1")[1] == "codex\n" and remote("main")[1] == "one\n", "pushed to lane/1 only")
check(temps_uncommitted("lane/1") and any(".backup-snapshot" in t and "sub/.tmp-cache" in t for t in env.said),
      "a fresh run leaves all temp output out of its commit and reports stray temp folders")
check(any("--cloud-review" in c for c in env.ran), "the same cloud review is started")
check(any("hand" in c for c in env.gh if c[1:3] == ["issue", "edit"]), "no lane takes the issue too")
check("Fixes #1" in env.body and "999" not in env.body and "did it" not in env.body, f"no word of Codex's on GitHub: {env.body}")
check(any(" exec " in c[0] and c[0].find('set "PATH=') != -1 and c[0].find('set "PATH=') < c[0].find(" exec ") and c[1].lower().endswith("cmd.exe") for c in env.system.calls),
      "the real Codex run goes through with_python: the Python is first on PATH (#4149)")
check(any("taskkill.exe" in c[0] for c in env.system.calls), "the Codex user's processes are ended before the copy back")
(num, event, f), = env.stats
check((num, event, f["harness"], f["model"], f["effort"], f["plan_week_before"], f["plan_week_after"], f["input"], f["output"], f["cache_read"])
      == (1, "worker_done", "codex", "some-model", "high", 12.0, 14.0, 400, 20, 100), f"usage, harness, model, effort and plan before/after: {f}")
check(f["worker_elapsed_s"] >= 0, "successful Codex completions carry elapsed worker time")
check(any("plan_week_before=12% plan_week_after=14%" in t for t in env.said), "the owner sees usage before and after")
comment = next(c[-1] for c in env.gh if c[1:3] == ["issue", "comment"])
check("plan" not in comment and "%" not in comment, f"no usage figure on GitHub: {comment}")
check("issue text" in env.codex.prompt and "RESULT: DONE" in env.codex.prompt and "lane/1" in env.codex.prompt, "the worker prompt")
check(not env.codex.folder.exists(), "the task folder of a finished run is removed")
pushes = [c for c in env.ran if "push" in c]
check(pushes and all("core.hooksPath=" + os.devnull in c and not any(a.startswith(("-f", "--force", "+")) for a in c) for c in pushes), "never forced, hooks off")
check(all("core.hooksPath=" + os.devnull in c for c in env.ran if c[0] == "git" and ("commit" in c or "push" in c)), "no hook runs code Codex wrote")

# #6583: a task whose PR is merged gets no new build, also not a start by hand; a fix round of an open PR is not one
env = Env(Codex({"a.txt": "codex\n"})); env.held = "waits for the after-merge step: its PR #9 is merged (#5562)"
check(go(env, 1) == 1 and "#9 is merged" in env.said[-1] and not env.system.calls and not env.gh[1:], f"a run on a merged task starts nothing: {env.said} {env.gh}")

env = Env(Codex({"b.txt": "fix\n"}), pr=77)
check(go(env, 1, "fix") == 0 and "fix this" in env.codex.prompt and env.said[-1] == "RESULT: DONE #77" and env.stats[0][1] == "fix_done", f"a fix run on the same branch: {env.said}")
check(not any(c[1:3] == ["pr", "create"] for c in env.gh), "a fix opens no second PR")
# ---------------------------------------------------------------- #4669: hand back a finished workspace without a new Codex run
env = Env(Codex({}))
env.runs.mkdir(parents=True, exist_ok=True)
ws = WORK / "ws" / "t77-0101-000000"
tracked = [f for f in sh_real(["git", "ls-files", "-z"], MAIN)[1].split("\0") if f]
T.hand_in(MAIN, ws, tracked); (ws / "a.txt").write_text("finished\n")
for path, value in temp_outputs.items(): T._put(ws / path, value.encode())
def head(): return sh_real(["git", "rev-parse", "HEAD"], MAIN)[1].strip()
def move_main(name, text):      # the temp origin's main moves on, as the real main does while a workspace is out (#4669)
    (MAIN / name).write_text(text)
    for c in (["git", "add", "-A"], ["git", "commit", "-qm", "main moved"], ["git", "push", "-q", "origin", "main"]): sh_real(c, MAIN)
T._base_file(ws).write_text(head(), encoding="utf-8")
(MAIN / "gone.txt").write_text("changed on main\n"); move_main("m.txt", "new on main\n")
def hb(w, n=40):
    try: return T.handback_only(env, CFG, n, "some-model", "high", w)
    except L.Refused as e: env.said.append(f"RESULT: FAILED {e}"); return 1
check(hb(ws) == 0 and env.said[-1] == "RESULT: DONE https://github.com/o/r/pull/77" and remote("lane/40")[1] == "finished\n", f"hand back only: {env.said}")
check(not any(" exec " in c[0] for c in env.system.calls if isinstance(c[0], str)) and not env.codex.lines, "no Codex run is started")
def show(br, f): return sh_real(["git", "--git-dir", str(ORIGIN), "show", f"{br}:{f}"], TMP)[1]
check(temps_uncommitted("lane/40"), "hand-back leaves all temp output out of the commit")
check(any(".backup-snapshot" in t and "sub/.tmp-cache" in t for t in env.said), "hand-back reports the stray temp folders")
check(show("lane/40", "m.txt") == "new on main\n" and show("lane/40", "gone.txt") == "changed on main\n" and show("lane/40", "a.txt") == "finished\n",
      "what main added or changed since the workspace was made is kept, not deleted or reverted; the workspace's own change is there")
check(not ws.exists(), "the handed-back workspace is removed")
ws2 = WORK / "ws" / "t78-0101-000000"
T.hand_in(MAIN, ws2, [f for f in sh_real(["git", "ls-files", "-z"], MAIN)[1].split("\0") if f])
check(hb(ws2, 42) == 1 and "base commit" in env.said[-1], f"a workspace with no recorded base is refused: {env.said[-1]}")
T._base_file(ws2).write_text(head(), encoding="utf-8"); (ws2 / "m.txt").write_text("workspace edit\n")
move_main("m.txt", "conflicting edit on main\n")
check(hb(ws2, 42) == 1 and "conflicts with it" in env.said[-1] and "lane/42" not in sh_real(["git", "ls-remote", "--heads", str(ORIGIN)], TMP)[1],
      f"a conflict with the moved main is refused and nothing is pushed: {env.said[-1]}")
check(hb(WORK / "elsewhere") == 1 and "inside" in env.said[-1], f"a folder outside the work area is refused: {env.said[-1]}")
check(T.main(["handback", "41", "--model", "m", "--effort", "high", "--workspace", str(WORK / "nope")], env=env, settings=None) == 1, "the handback command exists and refuses a missing folder")
# ---------------------------------------------------------------- #4151: a fix resumes the session that wrote the code
env = Env(Codex({"a.txt": "first\n"}))
check(go(env, 20) == 0, f"run for the resume test: {env.said}")
rec = json.loads((TMP / "runs" / "sessions" / "20.json").read_text(encoding="utf-8"))
check(rec["thread"] == "abc-123" and rec["task"] == str(env.codex.folder), f"the run stores its session id and folder privately: {rec}")
check(not any("abc-123" in str(c) for c in env.gh), "the session id never goes to GitHub")
check(" resume " not in env.codex.lines[0], "a first run starts a new session")
first_folder = env.codex.folder
env.codex.write, env.pr = {"a.txt": "second\n"}, 77
T._put(first_folder / ".codex-tmp" / "read-only.txt", b"leftover")
T._put(first_folder / ".tmp-worker" / "worker-only.txt", b"leftover")
def refuse_temp_delete(path, ignore_errors=False):
    if path == first_folder: return  # the previous run left only the temp folders that the factory could not delete
    for read_only in path.glob("workspace/.codex-tmp/read-only.txt"): read_only.chmod(0o600)
    return _rmtree(path, ignore_errors=ignore_errors)
(first_folder / ".codex-tmp" / "read-only.txt").chmod(0o400)
T.B._rmtree = refuse_temp_delete
try:
    check(go(env, 20, "fix") == 0 and env.said[-1] == "RESULT: DONE #77", f"fix with read-only and worker-only leftovers: {env.said}")
finally:
    T.B._rmtree = _rmtree
    read_only = first_folder / ".codex-tmp" / "read-only.txt"
    if read_only.exists(): read_only.chmod(0o600)
fl = env.codex.lines[-1]
check("exec" in fl and "resume abc-123 -" in fl, f"a fix resumes the stored session: {fl}")
check(env.codex.folders[-1] == first_folder, "the resume works in the same folder path")
check("fix this" in env.codex.prompt, "the resume gets the review points")
for f in ("apps", "plugins", "hooks", "multi_agent"): check(f"--disable {f}" in fl, f"resume keeps {f} off")
check("web_search=disabled" in fl and "windows.sandbox=unelevated" in fl and "--ignore-user-config" in fl and "workspace-write" in fl
      and "model_reasoning_effort=high" in fl and "-m some-model" in fl, "resume has the same fences, model and effort")
check(not any(w in fl for w in ("dangerously", "danger-full-access", "--search", "--add-dir")), "resume has no bypass flag")
check(fl.index("--disable") < fl.index("resume") and fl.index("--ignore-user-config") < fl.index("resume"), "every fence sits before the subcommand")
check(any("resumed session" in t for t in env.said) and env.stats[-1][2]["session"] == "resumed session", f"the log says resumed: {env.said}")
check((TMP / "runs" / "sessions" / "20.json").exists() and remote("lane/20")[1] == "second\n", "the fix is pushed")
# the session is gone: say so, start a new session with the current prompt
keep = (TMP / "runs" / "sessions" / "20.json").read_text(encoding="utf-8")
env = Env(Codex({"a.txt": "third\n"}), pr=77)      # a new Env clears the runs folder: put the session record back
(TMP / "runs" / "sessions").mkdir(parents=True, exist_ok=True); (TMP / "runs" / "sessions" / "20.json").write_text(keep, encoding="utf-8")
env.codex.no_session = True
check(go(env, 20, "fix") == 0 and env.said[-1] == "RESULT: DONE #77", f"fix with a missing session: {env.said}")
check(" resume " in env.codex.lines[0] and " resume " not in env.codex.lines[1] and len(env.codex.lines) == 2, "resume tried, then a new session")
check(any("could not be resumed" in t for t in env.said) and env.stats[-1][2]["session"] == "new session (resume failed)", f"the log says which happened: {env.said}")
check("fix this" in env.codex.prompt, "the new session gets the current prompt with the review points")
def with_session(codex):
    e = Env(codex, pr=77)
    (TMP / "runs" / "sessions").mkdir(parents=True, exist_ok=True); (TMP / "runs" / "sessions" / "20.json").write_text(keep, encoding="utf-8")
    T.record_approval(e, 20, "ok", "some-model", "high")
    return e
# #4158: a resume that started (thread.started) and then crashed is a failed run: no second full run
env = with_session(Codex({"a.txt": "crashed\n"})); env.codex.crash_resume = True
check(go(env, 20, "fix", quote="") == 1 and len(env.codex.lines) == 1 and " resume " in env.codex.lines[0], f"#4158: a crashed resume starts Codex once: {env.codex.lines}")
check(env.said[-1].startswith("RESULT: FAILED") and not any("could not be resumed" in t for t in env.said), f"#4158: it is reported FAILED, no fallback line: {env.said}")
check(remote("lane/20")[1] == "third\n", "#4158: a crashed resume pushes nothing")
# #4158: a run folder that is still there after the delete refuses the run (before the first hand-in, and before the fallback hand-in)
_rmtree = T.B._rmtree
def leaky(skip_first=0):
    calls = []
    def rm(path, ignore_errors=False):
        calls.append(path)
        if len(calls) <= skip_first: return _rmtree(path, ignore_errors=ignore_errors)
    return rm
try:
    env = with_session(Codex({"a.txt": "stale\n"}))
    old = Path(json.loads(keep)["task"]); T._put(old / "stale.txt", b"left from an earlier run")
    before = T.rounds(env, 20)
    T.B._rmtree = leaky()
    check(go(env, 20, "fix", quote="") == 1 and not env.codex.lines, f"#4158: a folder that cannot be removed: no Codex start: {env.codex.lines}")
    check("RESULT: FAILED" in env.said[-1] and str(old) in env.said[-1], f"#4158: the refusal names the folder: {env.said[-1]}")
    check(T.rounds(env, 20) == before and T.fix_mark(env, 20), f"#6272: the refusal counts no fix round, and the run is marked as pushed nothing: {T.rounds(env, 20)}")
    check(remote("lane/20")[1] == "third\n" and not (MAIN.parent / "wt-codex-20" / "stale.txt").exists(), "#4158: nothing copied or pushed")
    env = with_session(Codex({"a.txt": "stale\n"})); env.codex.no_session = True
    T.B._rmtree = leaky(skip_first=1)      # the first delete works, the one before the fallback hand-in leaves files behind
    check(go(env, 20, "fix", quote="") == 1 and len(env.codex.lines) == 1, f"#4158: no new session when the folder stays: {env.codex.lines}")
    check("RESULT: FAILED" in env.said[-1] and str(old) in env.said[-1], f"#4158: the fallback refusal names the folder: {env.said[-1]}")
    check(T.rounds(env, 20) == 0 and T.fix_mark(env, 20) and remote("lane/20")[1] == "third\n", f"#6272: no round, nothing pushed: {T.rounds(env, 20)}")
finally: T.B._rmtree = _rmtree
# no stored session at all: a new session, no pretend resume
env = Env(Codex({"b.txt": "x\n"}), pr=77)
check(go(env, 31, "fix") == 0 and " resume " not in env.codex.lines[0] and env.stats[-1][2]["session"] == "new session", f"fix with no record: {env.said}")
# a record outside the Codex user's folder or with a strange id is not used
(TMP / "runs" / "sessions" / "32.json").write_text(json.dumps({"thread": "x; calc", "task": str(WORK / "ws" / "t32")}), encoding="utf-8")
(TMP / "runs" / "sessions" / "33.json").write_text(json.dumps({"thread": "ok-1", "task": str(TMP / "elsewhere")}), encoding="utf-8")
check(T.load_session(env, CFG, 32) == (None, None) and T.load_session(env, CFG, 33) == (None, None), "a bad record is ignored")
# #5949: checks that could not be read are not "no failing check"; the tester's points still start the fix
def unread(pr): raise T.pr_rest.ChecksUnread(f"cannot read the checks of PR #{pr}: gh exit 1")
env = Env(Codex({"b.txt": "fix\n"}), pr=77); env.points = unread
check(go(env, 20, "fix") == 1 and "cannot read the checks of PR #77" in env.said[-1] and not env.codex.lines, f"a failed check read is said: {env.said}")
env = Env(Codex({"b.txt": "fix\n"}), pr=77); env.points, env.tester = unread, "the button is red"
check(go(env, 20, "fix") == 0 and "the button is red" in env.codex.prompt, f"tester points still count: {env.said}")
# a fix still needs the owner's words and the model/effort
env = Env(Codex({}), pr=77)
check(go(env, 20, "fix", quote="") == 1 and "not the owner's start" in env.said[-1] and not env.codex.lines, "a fix without owner words does not start")
try: T.main(["fix", "20", "--quote", "q"], env=env); check(False, "model and effort are required on a fix")
except SystemExit as e: check(e.code == 2, "model and effort are required on a fix")
for name, env, n, word in (
        ("an open PR", Env(Codex({}), pr=5), 2, "use `fix`"), ("a closed issue", Env(Codex({}), state="CLOSED"), 2, "not open"),
        ("a busy PC", Env(Codex({}), busy=True), 2, "busy")):
    check(go(env, n) == 1 and word in env.said[-1] and not env.codex.prompt, f"{name}: no Codex start: {env.said}")
env = Env(Codex({}))
check(go(env, 2, quote="") == 1 and "not the owner's start" in env.said[-1] and not env.codex.prompt, f"no owner words, no start: {env.said}")
env = Env(Codex({})); env.system = Sys(env.codex, cred=None)
check(go(env, 2) == 1 and "credential" in env.said[-1] and not env.codex.prompt, f"no setup, no start: {env.said}")
for n, name, codex, word in (
        (3, "nothing changed", Codex({}), "changed nothing"),
        (4, "the kid's name", Codex({"a.txt": "Zzdummykid\n"}), "name guard"),
        (5, "a known secret", Codex({"a.txt": "x eyJdummyAccessToken0123456789\n"}), "known secret"),
        (6, "a workflow change", Codex({".github/workflows/w.yml": "evil\n"}), "may not change"),
        (7, "a limit", Codex({"a.txt": "half\n", **temp_outputs}, "", rc=1, done=False, extra=[{"type": "error", "message": "usage limit reached"}]), "RESULT: LIMIT"),
        (8, "a question", Codex({"a.txt": "half\n"}, "QUESTION: which one? (recommend: a)"), "QUESTION: which one?")):
    env = Env(codex)
    check(go(env, n) == 1 and word in env.said[-1], f"{name}: {env.said[-2:]}")
    made = [c for c in env.gh if c[1:3] == ["pr", "create"]]
    if n == 7:
        check(remote("lane/7")[1] == "half\n" and len(made) == 1 and "--draft" in made[0], "a limit: the unfinished work is saved in a draft PR (#5061)")
        check(temps_uncommitted("lane/7") and any(".backup-snapshot" in t and "sub/.tmp-cache" in t for t in env.said),
              "the plan-limit save leaves temp files out of the commit and reports the stray folders")
    else: check(remote(f"lane/{n}")[0] != 0 and not made, f"{name}: nothing is pushed, no PR")
    check(env.stats and env.codex.folder.exists(), f"{name}: usage recorded, Codex's files kept")
env = Env(Codex({"a.txt": "leak gho_dummyOwnerToken0123456789\n"}))
check(go(env, 9) == 1 and "known secret" in env.said[-1] and remote("lane/9")[0] != 0, f"the owner's GitHub token is refused: {env.said}")
env = Env(Codex({"a.txt": "x\n"})); env.system.auth = ""
check(go(env, 10) == 1 and "login could not be read" in env.said[-1] and remote("lane/10")[0] != 0, f"no Codex login to check against, no push: {env.said}")
env = Env(Codex({"a.txt": "half\n"}, "QUESTION: eyJdummyAccessToken0123456789 ? (recommend: a)"))
go(env, 11)
comment = next(c[-1] for c in env.gh if c[1:3] == ["issue", "comment"])
check("eyJ" not in comment and "RESULT: FAILED question" in comment, f"Codex's question never goes to GitHub: {comment}")
env = Env(Codex({"a.txt": "again\n"}))
check(go(env, 5) == 0 and remote("lane/5")[1] == "again\n", f"a new run after a refused one starts clean: {env.said}")

# ---------------------------------------------------------------- plan limits (#4152): 74 / 75 / 80, a fix without new words, a stop in the middle, a stale reading
LIM = {"start_pct": 75, "max_pct": 80, "max_age_min": 180, "poll_s": 60}
check(T.check_plan("run", 74.0, 1000, 1000, LIM) == "" and "75%" in T.check_plan("run", 75.0, 1000, 1000, LIM), "a new task: 74 starts, 75 is refused")
check(T.check_plan("fix", 79.9, 1000, 1000, LIM) == "" and T.check_plan("fix", 80.0, 1000, 1000, LIM) != "", "a fix: 79.9 goes on, 80 is refused")
check("old" in T.check_plan("run", 10.0, 0, 3 * 3600 + 60, LIM) and "unknown" in T.check_plan("run", None, 0, 0, LIM), "a stale or missing reading refuses")
check("181 min" in T.check_plan("run", 10.0, 0, 181 * 60, LIM), "it says how old the reading is")
check(T.limits(type("E", (), {})())["start_pct"] == 75 and T.limits(type("E", (), {"limits": {"start_pct": 40}})())["max_pct"] == 80, "defaults 75 / 80 (#6599), settable")

for pct, n, want in ((74.0, 20, 0), (75.0, 21, 1), (80.0, 22, 1)):
    c = Codex({"a.txt": f"p{n}\n"}); c.pct = pct
    env = Env(c)
    check(go(env, n) == want and (want == 0 or ("plan week is at" in env.said[-1] and not c.prompt)), f"a new task at {pct}%: exit {want}: {env.said[-1]}")
    check((remote(f"lane/{n}")[0] == 0) == (want == 0), f"{pct}%: pushed only when it started")
c = Codex({}); c.pct, c.ping_pct = "none", "none"; env = Env(c)      # #4613: the ping does not help either
check(go(env, 23) == 1 and "unknown" in env.said[-1] and not c.prompt, f"no reading, no start: {env.said[-1]}")
c = Codex({}); c.pct, c.at, c.ping_fail = 10.0, "2020-01-01T00:00:00Z", True; env = Env(c)
check(go(env, 24) == 1 and "old" in env.said[-1] and not c.prompt, f"a stale reading, no start: {env.said[-1]}")

# #4613: a stale reading is refreshed by one tiny ping before the run is refused for age
c = Codex({"a.txt": "pinged\n"}); c.pct, c.at = 10.0, "2020-01-01T00:00:00Z"; env = Env(c)
check(go(env, 30) == 0 and len(c.pings) == 1, f"a stale reading: one ping, then the run starts: {env.said[-1]}")
pf, pline, empty = c.pings[0]
check(empty and "model_reasoning_effort=low" in pline, "the ping runs in an empty folder at low effort")
pcalls = [x for x in env.system.calls if "model_reasoning_effort=low" in x[0]]
check(pcalls and all(str(x[1]).lower().endswith("cmd.exe") for x in pcalls), f"#4645: the ping starts cmd.exe as the app, not codex: {[x[1] for x in pcalls]}")
# #4645: every L.launch with a cmd line (with_python / cmd_line) uses cmd.exe as the app
_src = Path(T.__file__).read_text().splitlines()
_bad = [i + 1 for i, ln in enumerate(_src) if "L.launch(" in ln and ("L.with_python" in ln or "L.cmd_line" in ln)
        and 'L.system32("cmd.exe")' not in " ".join(_src[i:i + 2])]
check(not _bad, f"#4645: L.launch with a cmd line must use cmd.exe as the app; wrong calls at lines {_bad}")
check(any("ping" in x and "before" in x and "after" in x and "10%" in x for x in env.said), f"the ping is logged with the percent before and after: {env.said}")
check(any(e == "ping" and f.get("after") == 10.0 for _, e, f in env.stats), "the ping is counted as a stat")
c = Codex({"a.txt": "fresh\n"}); env = Env(c)
check(go(env, 31) == 0 and not c.pings, "a fresh reading: no ping")
c = Codex({}); c.pct, c.at, c.ping_fail = 10.0, "2020-01-01T00:00:00Z", True; env = Env(c)
check(go(env, 32) == 1 and "ping failed" in env.said[-1] and not c.prompt, f"a failed ping refuses with a plain reason: {env.said[-1]}")
c = Codex({}); c.pct, c.at, c.ping_pct = 10.0, "2020-01-01T00:00:00Z", 76.0; env = Env(c)
check(go(env, 33) == 1 and "76%" in env.said[-1] and len(c.pings) == 1 and not c.prompt, f"after the ping the 75 limit still applies: {env.said[-1]}")
c = Codex({}); c.pct, c.ping_pct = "none", "none"; env = Env(c)
check(go(env, 34) == 1 and len(c.pings) == 1 and not c.prompt, "an unknown reading is pinged once, and still refused when it stays unknown")

# the first approval is recorded and reused: the fix needs no new words; an unapproved task still does
env = Env(Codex({"a.txt": "first\n"}))
check(go(env, 25) == 0 and T.approved(env, 25), "first run with the owner's words records the approval")
check("run it with codex" not in T.approval_file(env.runs, 25).read_text(), "the approval holds a hash, not the words")
env.codex = Codex({"b.txt": "fix\n"}); env.system = Sys(env.codex); env.pr = 77
check(go(env, 25, "fix", quote="") == 0 and "fix this" in env.codex.prompt, f"a fix of an approved task needs no new words: {env.said[-1]}")
env2 = Env(Codex({"b.txt": "fix\n"}), pr=78)
check(go(env2, 26, "fix", quote="") == 1 and "not the owner's start" in env2.said[-1] and not env2.codex.prompt, f"a fix of an unapproved task needs the owner's words: {env2.said[-1]}")
env3 = Env(Codex({"b.txt": "fix\n"}), pr=79); env3.codex.pct = 80.0
T.record_approval(env3, 27, "ok")
check(go(env3, 27, "fix", quote="") == 1 and "stops at 80%" in env3.said[-1], f"an approved fix is still refused at 80%: {env3.said[-1]}")
env3.codex.pct = 79.0
check(go(env3, 27, "fix", quote="") == 0, f"an approved fix at 79% goes on: {env3.said[-1]}")

# #4156: a tester FAIL and a conflict are fix rounds too; each fix run counts as one round; the model and effort of the approval are kept
env4 = Env(Codex({"b.txt": "t\n"}), pr=80, points=""); env4.tester = "VERDICT: FIX tester found: the screen is blank"
T.record_approval(env4, 30, "ok", "m-x", "low")
check(go(env4, 30, "fix", quote="") == 0 and "tester found" in env4.codex.prompt and T.rounds(env4, 30) == 1, f"a tester FAIL starts the fix, one round: {env4.said[-1]}")
check(T.approval(env4, 30)["model"] == "m-x" and T.approval(env4, 30)["effort"] == "low", "approval keeps model + effort for the automatic fix")
env5 = Env(Codex({"b.txt": "t\n"}), pr=81, points=""); env5.merge_state = "CONFLICTING"
T.record_approval(env5, 31, "ok", "m-x", "low")
check(go(env5, 31, "fix", quote="") == 0 and "conflicts with main" in env5.codex.prompt, f"a conflict starts the fix: {env5.said[-1]}")
check(any(c[-3:] == ["--no-ff", "origin/main"][-2:] or "--no-ff" in c for c in env5.ran), "main is merged into the worktree for the conflict fix")
env6 = Env(Codex({"b.txt": "t\n"}), pr=82, points="")
T.record_approval(env6, 32, "ok", "m-x", "low")
check(go(env6, 32, "fix", quote="") == 1 and "no review points" in env6.said[-1] and T.rounds(env6, 32) == 0, "nothing to fix: refused, no round counted")

# a run in the middle is stopped at 80%: processes ended, nothing pushed, reported
c = Codex({"a.txt": "half\n"}, hang=True); env = Env(c)
env.plan = lambda cfg: (80.0 if c.folder else 50.0, time.time())     # the reading poll sees the week cross 80% while Codex runs
rc = go(env, 28)
check(rc == 1 and any("taskkill.exe" in x[0] for x in env.system.calls), f"at 80% the Codex user's processes are ended: {env.said[-1]}")
check("RESULT: LIMIT" in env.said[-1] and "stopped" in env.said[-1] and "80%" in env.said[-1], f"the stop is reported: {env.said[-1]}")
made28 = [x for x in env.gh if x[1:3] == ["pr", "create"]]
check(remote("lane/28")[0] == 0 and len(made28) == 1 and "--draft" in made28[0] and "Refs #28" in env.body and "Fixes" not in env.body, "#5061: a run ended at the limit saves its work: a DRAFT PR that closes nothing")
check(not any("--cloud-review" in x for x in env.ran), "unfinished work gets no review")
env.standing = False
check(go(env, 281, quote=T.STANDING) == 1 and "not the owner's start" in env.said[-1], f"#5061: the router's start is refused while the owner's switch is off: {env.said[-1]}")
c281 = Codex({"a.txt": "x\n"}); env281 = Env(c281); env281.standing = True
check(go(env281, 281, quote=T.STANDING) == 0, f"#5061: with the switch on the router starts a task: {env281.said[-1]}")
check(c.folder.exists() and any("RESULT: LIMIT" in x for x in [*(c2[-1] for c2 in env.gh if c2[1:3] == ["issue", "comment"])]), "its files stay; the issue gets the fixed limit line")
c = Codex({"a.txt": "fine\n"}, hang=False); env = Env(c)
env.plan = lambda cfg: (79.9, time.time())
check(go(env, 29) == 0, f"below 80% a running task is not stopped: {env.said[-1]}")
# #4160: a reading that goes missing or stale during the run stops it as the 80% stop does (two polls in a row: one failed read is no stop)
for n, name, reading, word in ((35, "missing", lambda: (None, 0.0), "unknown"), (36, "stale", lambda: (50.0, time.time() - 200 * 60), "min old")):
    c = Codex({"a.txt": "half\n"}, hang=True); env = Env(c)
    env.plan = lambda cfg, r=reading, c=c: r() if c.folder else (50.0, time.time())
    check(go(env, n) == 1 and any("taskkill.exe" in x[0] for x in env.system.calls), f"#4160: a {name} reading mid-run ends the Codex user's processes: {env.said[-1]}")
    check(env.said[-1].startswith("RESULT: FAILED") and "stopped" in env.said[-1] and word in env.said[-1], f"#4160: the {name} stop says why: {env.said[-1]}")
    check(remote(f"lane/{n}")[0] != 0 and c.folder.exists(), f"#4160: a {name} stop pushes nothing, files kept")
c = Codex({"a.txt": "fine\n"}, hang=True); c.hang_s = 0.6; env = Env(c); seen = []
env.plan = lambda cfg: (seen.append(1), (None, 0.0) if len(seen) % 2 else (50.0, time.time()))[1]
check(go(env, 37) == 0 and len(seen) >= 2, f"#4160: one missing reading between good ones does not stop the run: {env.said[-1]} {len(seen)}")

# ---------------------------------------------------------------- one source for the rules
ROOT = HERE.parent.parent
tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
check(not [f for f in tracked if f.rsplit("/", 1)[-1] == "AGENTS.md" or f.startswith(".agents/")], "no committed AGENTS.md or second copy of the skills")

# ---------------------------------------------------------------- #4149 the owner script that installs the Python
import importlib.util, io, zipfile, contextlib
spec = importlib.util.spec_from_file_location("codexpy", ROOT / "tools" / "owner_scripts" / "4149_codex_python.py")
CP = importlib.util.module_from_spec(spec); spec.loader.exec_module(CP)
w2 = TMP / "w2"; w2.mkdir(); cj = TMP / "cp.json"; cj.write_text(json.dumps({**CFG, "work": str(w2)}), encoding="utf-8")
zb = io.BytesIO(); _z = zipfile.ZipFile(zb, "w"); _z.writestr("python.exe", "x"); _z.writestr("python312._pth", "python312.zip\n"); _z.close()
check(CP.main(check=True, cfg_path=cj, fetch=lambda u: 1 / 0) == 0 and not (w2 / "python").exists() and "python" in json.loads(cj.read_text()), "--check changes nothing")
check(CP.main(cfg_path=cj, fetch=lambda u: zb.getvalue(), verify=lambda d: False) == 1 and not (w2 / "python").exists(), "an unsigned download is not used")
def _fake(d): return False
_fake.bad = ["foo.dll: status NotSigned, signer none"]
_old = CP.verify_all; CP.verify_all = _fake
_buf = io.StringIO()
try:
    with contextlib.redirect_stdout(_buf): _rc = CP.main(cfg_path=cj, fetch=lambda u: zb.getvalue(), verify=_fake)
finally: CP.verify_all = _old
check(_rc == 1 and "FAILED foo.dll: status NotSigned, signer none" in _buf.getvalue() and not (w2 / "python").exists(), "the refusal names each failing file")
_P = "CN=Python Software Foundation, O=Python Software Foundation"
_M = "CN=Microsoft Corporation, O=Microsoft Corporation"
check(CP.judge([("python.exe", "Valid", _P), ("python312.dll", "Valid", _P), ("_ssl.pyd", "Valid", _P), ("vcruntime140.dll", "Valid", _M), ("libcrypto-3.dll", "Valid", "CN=Other Co")]) == [],
      "a legit mix (PSF python*/pyd, other valid signer for others) is accepted")
_b = CP.judge([("python.exe", "NotSigned", ""), ("sub\\x.pyd", "Valid", _M), ("vcruntime140.dll", "HashMismatch", _M), ("a.dll", "Valid", _M)])
check(len(_b) == 3 and "python.exe: status NotSigned, signer none" in _b[0] and "sub\\x.pyd" in _b[1] and "vcruntime140.dll: status HashMismatch" in _b[2],
      f"unsigned, wrongly signed python* and bad other files are refused and named: {_b}")
check(CP.main(cfg_path=cj, fetch=lambda u: zb.getvalue(), verify=lambda d: True) == 0
      and json.loads(cj.read_text())["python"] == str(w2 / "python" / "python.exe") and (w2 / "python" / "python.exe").is_file(), "a signed download is installed and set")
check((w2 / "python" / "python3.exe").is_file() and not list((w2 / "python").glob("*._pth")), "python3.exe added, the isolating ._pth removed")
check(CP.main(cfg_path=cj, fetch=lambda u: 1 / 0, verify=lambda d: True) == 0, "a re-run with every file signed touches nothing")
check(CP.main(cfg_path=cj, fetch=lambda u: zb.getvalue(), verify=lambda d: d.name != "python") == 0 and list(w2.glob("python.bak-*")), "tampered folder is re-installed, not trusted")
_ran = []; _real = subprocess.run
CP.subprocess.run = lambda *a, **k: (_ran.append(a), (_ for _ in ()).throw(AssertionError("the installed python must never run")))[1]
try: check(CP.main(cfg_path=cj, fetch=lambda u: 1 / 0, verify=lambda d: True) == 0 and not _ran, "nothing of the Codex-writable folder is run as the owner")
finally: CP.subprocess.run = _real
# a write that fails: everything put back, the ready admin command printed, no traceback
import contextlib
def denied_run(obj, name, when=lambda *a: True):
    """Run the owner script with obj.name failing (on the calls `when` picks); -> (return code, printed text)."""
    cj.write_text(json.dumps({**CFG, "work": str(w2)}), encoding="utf-8"); (w2 / "python" / "keep.txt").write_text("old")
    real, buf = getattr(obj, name), io.StringIO()
    def deny(*a, **k):
        if when(*a): raise PermissionError("denied")
        return real(*a, **k)
    setattr(obj, name, deny)
    try:
        with contextlib.redirect_stdout(buf): rc = CP.main(cfg_path=cj, fetch=lambda u: zb.getvalue(), verify=lambda d: d.name != "python")
    finally: setattr(obj, name, real)
    return rc, buf.getvalue()
rcw, out = denied_run(CP.shutil, "copytree")
check(rcw == 1 and (w2 / "python" / "keep.txt").is_file() and "admin terminal" in out and "4149_codex_python.py" in out, f"a denied write is put back and prints the admin command: {out}")
# the old folder cannot be moved aside: it is never deleted (backup is set only after the rename worked)
rcw, out = denied_run(type(w2), "rename")
check(rcw == 1 and (w2 / "python" / "keep.txt").read_text() == "old" and (w2 / "python" / "python.exe").is_file() and not list(w2.glob("python.bak-*x*"))
      and "Everything put back" in out, f"a failing folder move keeps the old folder: {out}")
check("python" in json.loads(cj.read_text()) and not list(TMP.glob("cp.json.bak-*x")), "a failing folder move leaves the settings as they were")
# the settings backup cannot be made: the undo does not copy a file that does not exist
rcw, out = denied_run(CP.shutil, "copy2", lambda src, dst: ".bak-" in str(dst))
check(rcw == 1 and (w2 / "python" / "keep.txt").read_text() == "old" and "Everything put back" in out, f"a failing settings backup is put back cleanly: {out}")
# verify_all itself, with a fake powershell (#4440): PSModulePath removed from the child env; a failing signature command is an error, not "bad files"
class _R:
    def __init__(s, rc, out, err): s.returncode, s.stdout, s.stderr = rc, out, err
def _run_verify(rc, out, err):
    seen = {}
    def fake(cmd, **k): seen.update(k); return _R(rc, out, err)
    _sr = CP.subprocess.run; _pm = os.environ.get("PSModulePath"); os.environ["PSModulePath"] = "C:\\pwsh7"; CP.subprocess.run = fake
    try: ok = CP.verify_all(Path("C:/x"))
    finally:
        CP.subprocess.run = _sr
        if _pm is None: os.environ.pop("PSModulePath", None)
        else: os.environ["PSModulePath"] = _pm
    return ok, seen
_ok, _seen = _run_verify(0, "FILE|python.exe|Valid|" + _P + "\n", "")
check(_ok and "env" in _seen and not any(k.upper() == "PSMODULEPATH" for k in _seen["env"]), "the powershell child runs without PSModulePath")
_ok, _ = _run_verify(0, "FILE|a.dll||\n", "Get-AuthenticodeSignature : not recognized")
check(not _ok and "could not run" in CP.verify_all.error and "not recognized" in CP.verify_all.error and CP.verify_all.bad == [], "empty status = the command failed, not bad files")
_ok, _ = _run_verify(1, "", "boom")
check(not _ok and "boom" in CP.verify_all.error and CP.verify_all.bad == [], "a failing powershell is an error")
def _failv(d): return False
_failv.bad = []; _failv.error = "the signature check could not run (exit 1): boom"
_old = CP.verify_all; CP.verify_all = _failv; _buf = io.StringIO()
try:
    with contextlib.redirect_stdout(_buf): _rc = CP.main(cfg_path=cj, fetch=lambda u: zb.getvalue(), verify=_failv)
finally: CP.verify_all = _old
check(_rc == 1 and "boom" in _buf.getvalue() and "FAILED" not in _buf.getvalue(), "main refuses with the error, names no file as bad")
check(subprocess.run([sys.executable, str(ROOT / "tools" / "owner_scripts" / "4149_codex_python.py"), "--bogus"], capture_output=True).returncode == 2, "an unknown flag exits 2")

# ---------------------------------------------------------------- #6272: a fix round counts only when the run pushed; the public line names the kind of failure
def fixed(env): return (T.rounds(env, 1), bool(T.fix_mark(env, 1)))
def said(env): return next(c[-1] for c in env.gh if c[1:3] == ["issue", "comment"]).split("\n")[0]
env = Env(Codex({"a.txt": "half\n"}, "RESULT: FAILED Zorblat at C:\\Users\\x"), pr=77)
check(go(env, 1, "fix", quote="run it with codex") == 1 and fixed(env) == (0, True), f"a FAILED run: no round, marked: {fixed(env)} {env.said}")
check(said(env).startswith("RESULT: FAILED Codex reported FAILED. Next: ") and "Zorblat" not in said(env), f"no word of Codex's: {said(env)}")
env = Env(Codex({"CLAUDE.md": "mine\n"}), pr=77)
check(go(env, 1, "fix") == 1 and fixed(env) == (0, True) and said(env).startswith("RESULT: FAILED push check. Next: "),f"a push-check refusal: no round, marked: {fixed(env)} {said(env)}")
env = Env(Codex({"b.txt": "pushed\n"}), pr=77)
check(go(env, 1, "fix") == 0 and fixed(env) == (1, False), f"a pushed fix adds 1 and leaves no mark: {fixed(env)} {env.said}")
env = Env(Codex({"b.txt": "x\n"}), pr=77, busy=True)
check(go(env, 1, "fix") == 1 and fixed(env) == (0, False), f"a refusal before the start: no round, no mark: {fixed(env)}")
env = Env(Codex({"b.txt": "x\n"}), pr=77); env.going = True
check(go(env, 1, "fix") == 1 and not env.codex.prompt and fixed(env) == (0, False) and "still going" in env.said[-1], f"CI of the failed check still going: no start: {env.said[-1]}")
env = Env(Codex({"b.txt": "x\n"}), pr=77); env.going, env.merge_state = True, "CONFLICTING"
check(go(env, 1, "fix") == 0 and "conflicts with main" in env.codex.prompt, f"a conflict does not wait: {env.said}")
for want, out, err, rc, late in (("timed out", "", "", 0, True), ("tool host missing", events("RESULT: DONE", extra=[HOSTLESS]), "", 0, False), ("Codex ended early", events(done=False), "boom", 1, False),
                                 ("no RESULT line", events("I did it"), "", 0, False), ("Codex reported FAILED", events("RESULT: FAILED Zorblat"), "", 0, False),
                                 ("question", events("QUESTION: Zorblat?"), "", 0, False), ("plan limit", "", "usage limit reached", 1, False)):
    got = T.parse(out, err, rc, late); line = T.public_line(got["status"], got["kind"])
    check(line == ("RESULT: LIMIT " if want == "plan limit" else "RESULT: FAILED ") + want, f"the public line of {want}: {line}")
check(T.public_line("refused", "reported") == "RESULT: FAILED push check" and T.public_line("failed", "kept") == "RESULT: FAILED Codex ended early", "a push check; a resume whose folder stays")
# the real reading of "still going": the failed check's own CI run, by gh's own words
import types, runner_checks as RC, precheck, remote
GOING = "run 7 is still in progress; logs will be available when it is complete\n"
def factory(log, review="", test=""):
    R = types.SimpleNamespace(precheck=precheck, remote=remote, head_fix_points=lambda pr: review, gh=lambda *a, **k: (1 if log == GOING else 0, log),
                              read_checks=lambda pr, log=None: [{"name": "build", "bucket": "fail", "link": "https://github.com/o/r/actions/runs/7/job/1"}, {"name": "tests-tree", "bucket": "fail", "link": ""}])
    R.ci_run_going = RC.ci_run_going
    return types.SimpleNamespace(R=R, tester_points=lambda n: test)
keep, sys.modules["runner"] = sys.modules.get("runner"), factory(GOING).R
try:
    ask = lambda *a, **k: (lambda f: (sys.modules.__setitem__("runner", f.R), T.Env.ci_going(f, 1, 77))[1])(factory(*a, **k))
    check(ask(GOING) is True, "the failed check's run is still going")
    check(ask("build  step  error: x\n") is False, "the log can be read: the fix starts")
    check(ask(GOING, review="VERDICT: FIX 1. the button is red") is False, "a review FIX does not wait")
    check(ask(GOING, review="VERDICT: FIX pre-check (no review was started): CI check failed: build") is True, "a pre-check FIX that only says CI failed does wait")
    check(ask(GOING, test="the tester failed") is False, "a tester FAIL does not wait")
finally:
    if keep: sys.modules["runner"] = keep
    else: del sys.modules["runner"]

# ---------------------------------------------------------------- #6755: every run without a result says why and what next; the limit hour; reading points
import providers as Pr
def comments(env): return [c[c.index("--body") + 1] for c in env.gh if c[1:3] == ["issue", "comment"]]
def reasoned(env, word):
    got = comments(env)
    return len(got) == 1 and "\n" not in got[0] and got[0].startswith(word) and ". Next: " in got[0] and "Zorblat" not in got[0] and "C:\\" not in got[0] and str(TMP) not in got[0]
def boom_back(*a, **k): raise OSError(f"cannot read {TMP} Zorblat")
endings = (      # every ending of a run that pushed nothing: (its name, the Codex fake, the start of its one comment line)
    ("FAILED", Codex({}, "RESULT: FAILED Zorblat at C:\\x"), "RESULT: FAILED Codex reported FAILED."),
    ("a failed test", Codex({}, "RESULT: FAILED Zorblat: 2 tests fail"), "RESULT: FAILED a test or a build failed."),
    ("a missing tool", Codex({}, "RESULT: FAILED Zorblat: node: command not found"), "RESULT: FAILED a tool program is missing."),
    ("needs outside", Codex({}, "RESULT: FAILED Zorblat: needs the server log"), "RESULT: FAILED needs live data, GitHub, server logs or a browser."),
    ("LIMIT", Codex({}, "", rc=1, done=False, extra=[{"type": "error", "message": "usage limit reached"}]), "RESULT: LIMIT plan limit."),
    ("a question", Codex({}, "QUESTION: Zorblat? (recommend: a)"), "RESULT: FAILED question."),
    ("stopped by a check", Codex({"CLAUDE.md": "Zorblat\n"}), "RESULT: FAILED push check."),
    ("done with no change", Codex({}), "RESULT: FAILED nothing left to change."),
    ("FAILED: nothing to do", Codex({}, "RESULT: FAILED Zorblat is already implemented"), "RESULT: FAILED nothing left to change."),
    ("not about this change", Codex({}, "RESULT: FAILED Zorblat has nothing to do with this change"), "RESULT: FAILED Codex reported FAILED."),
    ("done before, tests fail", Codex({}, "RESULT: FAILED Zorblat is already fixed on main but 2 tests fail"), "RESULT: FAILED a test or a build failed."),
    ("no RESULT line", Codex({}, "Zorblat"),"RESULT: FAILED no RESULT line."),
    ("an early end", Codex({}, "", rc=1, done=False), "RESULT: FAILED Codex ended early."),
)
for i, (name, codex, word) in enumerate(endings):
    env = Env(codex); n = 600 + i
    check(go(env, n) == 1 and reasoned(env, word), f"#6755 {name}: one comment line with a reason and the next step: {comments(env)}")
    nochange = "nothing left" in word
    check(any("needs-orchestrator" in c and "blocked" in c and "ready-for-agent" in c for c in env.gh if c[1:3] == ["issue", "edit"]) == nochange, f"#6755 {name}: only a run with nothing to change goes to a decision")
    if nochange: check("close it with proof" in comments(env)[0] and "what is missing" in comments(env)[0], f"#6755 {name}: the decision is named: {comments(env)}")
_back, T._copy_back = T._copy_back, boom_back      # a factory step that breaks after the start is an ending too
env = Env(Codex({"a.txt": "y\n"}))
try:
    try: T.run_task(env, CFG, 640, "run", "some-model", "high", "run it with codex")
    except OSError: pass
finally: T._copy_back = _back
check(reasoned(env, "RESULT: FAILED stopped by a factory check."), f"#6755 a broken factory step: {comments(env)}")
env = Env(Codex({}), busy=True)
check(go(env, 641) == 1 and not comments(env), "#6755: a refusal before the start is no run: no comment")
env = Env(Codex({}, "RESULT: FAILED x"), pr=77); env.standing = True
check(go(env, 642, "fix", quote=T.STANDING) == 1 and "Claude lane takes over" in comments(env)[0], f"#6755: a fix run's next step: {comments(env)}")
env = Env(Codex({}), pr=77)
check(go(env, 643, "fix") == 1 and T.handed(env, 643) and not T.fix_mark(env, 643), "#6755: a fix run with nothing to change is not passed to another run")
check(T.parked_nothing(env, 643) and not T._hand_file(env.runs, 643).exists(), "#6755: it is parked, and no claim is left for reconcile_hands to release")
T.note_handed(env, 643)
check(T.handed(env, 643) and not T.parked_nothing(env, 643), "#6755: a task handed on after a delivered fix is not parked")
# the next step per mode: only a start with no Claude lane behind it waits for the hour
later = time.time() + 3600
for mode, sampled, status, kind in (("fix", False, "limit", "limit"), ("run", True, "limit", "limit"), ("fix", False, "limit", "stopped"), ("run", True, "failed", "stopped")):
    got = T.next_step(status, kind, mode, False, later if kind == "limit" else None, sampled)
    check(got.startswith("a Claude ") and ", now" in got and ("no Codex run before" in got) == (kind == "limit"), f"#6755 {mode} {kind} sampled={sampled}: {got}")
check(T.next_step("limit", "limit", "run", False, later).startswith("the runner, after "), "#6755: the extra slot waits for the hour")
check(T.next_step("limit", "limit", "run", False).startswith("the runner, in about"), "#6755: the extra slot, no hour")
import provider_run as PR
for n, sampled in ((645, True), (646, False)):
    env = Env(Codex({}, "RESULT: FAILED x")); env.standing = True      # the router's start
    PR.begin_extra(n, TMP)
    if sampled: PR._file(TMP, n, "claude_next").write_text("1", encoding="utf-8")
    go(env, n, quote=T.STANDING)
    check(("Claude worker, now" in comments(env)[0]) == sampled, f"#6755: a {'sampled' if sampled else 'extra'} start's next step: {comments(env)}")
    PR.end_extra(n, TMP)
    check(not PR.claude_next(n, TMP), "#6755: the mark goes with the run")
os.environ["PRIVATE_PROJECT_NAMES"] = "Codex reported FAILED"; env = Env(Codex({}, "RESULT: FAILED x")); go(env, 644); del os.environ["PRIVATE_PROJECT_NAMES"]
check("Codex reported FAILED" not in comments(env)[0], f"#6755: the comment passes the scrub: {comments(env)}")

# the hour named in the limit message (#6676: sent again at 19:27 and 20:08, before the hour)
def at(h, m, day=30): return time.mktime((2026, 12, day, h, m, 0, 0, 0, -1))
said_at = at(19, 5)
for text, want in (("You've hit your usage limit. Visit the usage page or try again at 8:49 PM.", at(20, 49)),
                   ("You've hit your usage limit. Try again in 1 hour 44 minutes.", said_at + 6240),
                   ("usage limit: try again at Jan 2nd, 2027 3:49 AM.", time.mktime((2027, 1, 2, 3, 49, 0, 0, 0, -1))),
                   ("usage limit: try again in 2 days 3 hours", said_at + 2 * 86400 + 3 * 3600),
                   ("usage limit: try again at 1:10 AM.", at(1, 10, 31)),
                   ("usage limit reached", None), ("usage limit: try again later", None), ("try again in 900 days", None)):
    got = T.limit_until(text, said_at, zone=None)
    check(got == want, f"#6755: the hour of {text!r}: {got} != {want}")
providers_file = TMP / "providers.json"
env = Env(Codex({}, "", rc=1, done=False, extra=[{"type": "error", "message": "You've hit your usage limit. Try again in 3 hours."}]))
go(env, 650)
block = Pr.blocked(Pr.state(TMP), "codex", "local", "", time.time())
check(block and block.get("named") and 10500 < block["until"] - time.time() <= 10800, f"#6755: the limit holds until the named hour: {block}")
check(comments(env)[0].startswith("RESULT: LIMIT plan limit. Next: the runner, after ") and "Israel time" in comments(env)[0], f"#6755: the hour is the next step: {comments(env)}")
env = Env(Codex({}))
Pr.clear_block("codex", "local", TMP)
T.note_limit(env, {"kind": "limit", "why": "plan limit", "until": time.time() + 3 * 3600})      # a review, a test or one call
check((Pr.blocked(Pr.state(TMP), "codex", "local", "", time.time() + 2 * 3600) or {}).get("named"), "#6755: a judge's or a call's named hour holds too")
env = Env(Codex({"a.txt": "soon\n"}))
check(go(env, 651) == 1 and "plan limit holds until" in env.said[-1] and not env.codex.prompt and not env.codex.pings and not comments(env), f"#6755: no Codex run before the hour: {env.said}")
Pr.note_block("codex", "local", "limit", "x", TMP)
check(Pr.blocked(Pr.state(TMP), "codex", "local", "", time.time() + 2 * 3600), "#6755: a later block with no hour does not shorten it")
providers_file.unlink()
env = Env(Codex({}, "", rc=1, done=False, extra=[{"type": "error", "message": "usage limit reached"}]))
go(env, 652)
check(not Pr.blocked(Pr.state(TMP), "codex", "local", "", time.time()) and "in about 60 min" in comments(env)[0], f"#6755: no hour: the present block time holds (provider_run): {comments(env)}")

# a task with code and a live reading: Codex does the code, the reading stays, and the merge does not close the task
both = "## Acceptance\n- [ ] Tests: a second run makes fewer gh calls.\n- [ ] LIVE-PROOF: one full hour of the server watchdog.log after the deploy.\n"
env = Env(Codex({"a.txt": "code\n"})); env.issue_body = both
check(go(env, 660) == 0, f"#6755: a task with both starts: {env.said}")
check("NOT your job" in env.codex.prompt and "one full hour of the server watchdog.log" in env.codex.prompt.split("NOT your job", 1)[1].split("--- the issue", 1)[0], "#6755: Codex is told the reading is not its job")
check("Refs #660" in env.body and "LIVE-PROOF:" in env.body and "Fixes" not in env.body, f"#6755: the merge leaves the task open for the reading: {env.body}")
env = Env(Codex({"a.txt": "code2\n"}))
check(go(env, 661) == 0 and "NOT your job" not in env.codex.prompt and "LIVE-PROOF" not in env.body, f"#6755: a plain code task is as before: {env.body}")

shutil.rmtree(TMP, ignore_errors=True)
if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_codex")

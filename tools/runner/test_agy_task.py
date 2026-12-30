#!/usr/bin/env python3
"""#6185 one task on the Antigravity CLI (agy_task.py) through the real command line: the same RESULT line as Codex; success only with a result event, a whole answer and a real change;
every way to fail has its own kind. agy is a fake program that speaks its documented stream-json; git is real, on temp repos. The start as another user, GitHub and the hard-stop proof
(test_agy_safety.py) are replaced. Run: python3 tools/runner/test_agy_task.py"""
import json, os, re, subprocess, sys, tempfile, tomllib
from pathlib import Path

if os.name == "nt": print("skipped: agy runs on the Linux server"); sys.exit(0)
TMP = Path(tempfile.mkdtemp(prefix="agy-task-")); SETTINGS = TMP / "agy.json"
os.environ["OREN_TEST"] = "1"; os.environ.update(OREN_HOME=str(TMP / "private"), PRIVATE_NAMES_FILE=str(TMP / "names.txt"), RUNNER_RUNS=str(TMP / "runner-runs"), AGY_SETTINGS=str(SETTINGS))
(TMP / "names.txt").write_text("Zzdummykid\n", encoding="utf-8"); (TMP / "private").mkdir()
os.environ.pop("KID_NAME", None)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agy_launch as A, agy_safety as S, agy_task as G, codex_task as T, harness as HN, name_guard, provider_run as X, providers as P, role_switch
_guard = name_guard.main
name_guard.main = lambda argv, **kw: _guard(argv, count=lambda text, hes, ens: sum(text.count(n) for n in (*hes, *ens)), **kw)      # no game tree here

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

HOME, WORK, EXE = TMP / "home", TMP / "work", TMP / "opt" / "1.6.4" / "agy"
TOKEN = "ya29dummyLoginToken0123456789"
for d in (HOME / ".gemini/antigravity-cli", WORK, EXE.parent): d.mkdir(parents=True)
(HOME / ".gemini/antigravity-cli/antigravity-oauth-token").write_text(json.dumps({"token": {"access_token": TOKEN}}))
SETTINGS.write_text(json.dumps({"user": "agy", "agy": str(EXE), "work": str(WORK)}))
EXE.write_text(f"#!{sys.executable}\n" + r'''
import json, os, sys, time
from pathlib import Path
here, a = Path(__file__).parent, sys.argv[1:]
m = json.loads((here / "mode.json").read_text())
if a == ["login", "--status"]: sys.exit(m.get("signed", 0))
if a == ["models"]:
    print(m.get("models", "gemini-4-neon-medium gemini-4-neon-high gemini-4-hydrogen-medium gemini-4-hydrogen-high"))
    sys.exit(0)
(here / "seen.json").write_text(json.dumps({"argv": a, "cwd": os.getcwd(), "env": dict(os.environ), "task": Path(".agy-tmp/task.md").read_text(), "files": sorted(str(p) for p in Path(".").rglob("*") if p.is_file())}))
def say(type, **k): print(json.dumps({"type": type, **k}), flush=True)
say("init", conversation_id="c-1")
for f, text in m.get("write", {}).items(): Path(f).parent.mkdir(parents=True, exist_ok=True); Path(f).write_text(text)
if m.get("tool"): say("step_update", tool_info=m["tool"])
if m.get("err"): print(m["err"], file=sys.stderr, flush=True)
if m.get("hang"): time.sleep(60)
if not m.get("no_result"): say("result", **{"status": "SUCCESS", "response": "SUMMARY: did it.\nRESULT: DONE", "num_turns": 3, "usage": {"input_tokens": 500, "output_tokens": 20, "thinking_tokens": 30, "cache_read_tokens": 100, "total_tokens": 550}, **m.get("result", {})})
sys.exit(m.get("rc", 0))
'''); EXE.chmod(0o755)

class Sys(A.System):
    def __init__(self): self.calls = []
    def account(self, user): return 4242, str(HOME)
    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        self.calls.append(line)
        if line[0].endswith("pkill"): return 1, b"", b"", False
        try: p = subprocess.run(line, input=stdin, capture_output=True, timeout=timeout, env={"HOME": str(HOME), "PATH": "/usr/bin:/bin"}); return p.returncode, p.stdout, p.stderr, False
        except subprocess.TimeoutExpired as e: return 1, e.stdout or b"", e.stderr or b"", True
S.free, S.proven = (lambda cfg, system: []), (lambda cfg, system: "today")      # what they prove: test_agy_safety.py. The fixed arguments are still checked

def sh_real(cmd, cwd):
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"); return p.returncode, p.stdout + p.stderr
ORIGIN, MAIN = TMP / "origin.git", TMP / "repo" / "a"
for rel, text in {"CLAUDE.md": "# rules\n", "a.txt": "one\n", ".claude/skills/mp-tdd/SKILL.md": "tdd\n"}.items(): T._put(MAIN / rel, text.encode())
for c in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.invalid"], ["add", "-A"], ["commit", "-qm", "base"],
          ["clone", "-q", "--bare", MAIN, ORIGIN], ["remote", "add", "origin", ORIGIN], ["fetch", "-q", "origin"]):
    rc, out = sh_real(["git", *c], MAIN); assert rc == 0, out
def show(br, f): return sh_real(["git", "--git-dir", ORIGIN, "show", f"{br}:{f}"], TMP)[1]
def on_origin(br): return br in sh_real(["git", "ls-remote", "--heads", ORIGIN], TMP)[1]

class Env(G.Env):
    def __init__(self, on=True, busy=""):
        self.system, self.repo, self.main, self.busy, self.on = Sys(), "o/r", MAIN, (lambda: busy), on
        self.private, self.runs, self.gh_hosts, self.said, self.stats, self.gh = TMP / "private", TMP / "runs", None, [], [], []
        self.say = self.said.append
        self.row = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))["providers"]["agy"]
    def stat(self, n, event, **f): self.stats.append((n, event, f))
    def sh(self, cmd, cwd=None):
        if cmd[0] == "gh":
            self.gh.append(cmd)
            if cmd[1:3] == ["issue", "view"]: return 0, json.dumps({"title": "Tidy a.txt", "state": "OPEN", "labels": []})
            if cmd[1:3] == ["pr", "list"]: return 0, "[]"
            if cmd[1:3] == ["pr", "create"]: self.body = Path(cmd[cmd.index("--body-file") + 1]).read_text(); return 0, "https://github.com/o/r/pull/77\n"
            return 0, "gho_dummyOwnerToken0123456789\n" if cmd[1:3] == ["auth", "token"] else ""
        if cmd[0] == sys.executable: return 0, "issue text " + "x" * 200_000      # longer than one argument of a Linux command may be
        return sh_real(cmd, cwd or MAIN)

N = iter(range(1, 999))
def go(env=None, minutes="60", **mode):
    n = next(N); (EXE.parent / "seen.json").unlink(missing_ok=True); (EXE.parent / "mode.json").write_text(json.dumps({"write": {"a.txt": "agy\n"}, **mode})); env = env or Env()
    rc = G.main(["run", str(n), "--model", "gemini-4-neon", "--effort", "high", "--minutes", minutes], env=env)
    return n, rc, env, X.kind_of(rc, "\n".join(env.said), "agy")
def seen(): f = EXE.parent / "seen.json"; return json.loads(f.read_text()) if f.exists() else None

# ---- #6186 a missing, old or unreadable usage reading refuses the start, and so does a line of config.toml: agy gets no task
def usage_refuses(reading):
    A.reading = lambda cfg, system: reading
    n, rc, env, kind = go()
    check(rc == 1 and seen() is None and not on_origin(f"lane/{n}"), f"{reading}: {env.said}"); return kind[0]
check(usage_refuses({"pct": None, "five": None, "at": 1, "why": "no limit groups in the answer"}) == "error", "unreadable")
check(usage_refuses({"pct": 50, "five": 0, "at": 1}) == "limit" and usage_refuses({"pct": 60, "five": 0, "at": 1}) == "limit" and usage_refuses({"pct": 0, "five": 90, "at": 1}) == "limit", "the stop, end and five-hour lines")
A.reading = lambda cfg, system: {"pct": 49, "five": None, "at": 1}      # a weekly window only (30 Dec): the runs below start

# Trial rollout is exercised by test_agy_trial.py; this suite covers normal runs after it.
(TMP / "private" / G.TRIAL_FILE).write_text(json.dumps({"status": "merged"}))

# ---- a whole run: model, effort and time limit reach agy, the RESULT line is the one of every harness, tokens + model + effort are in the run log
umask = os.umask(0o022); n, rc, env, kind = go()
check(rc == 0 and env.said[-1] == "RESULT: DONE https://github.com/o/r/pull/77" and kind == ("ok", "https://github.com/o/r/pull/77"), f"done: {env.said} {kind}")
check(show(f"lane/{n}", "a.txt") == "agy\n" and show("main", "a.txt") == "one\n" and "gemini-4-neon" in env.body and "agy run" in env.body and "Codex" not in env.body, f"the change is on its lane, the PR says who made it: {env.body}")
s = seen(); a = s["argv"]
check(a[:7] == ["--sandbox", "--model", "gemini-4-neon-high", "--effort", "high", "--output-format", "stream-json"] and a[7:9] == ["--print-timeout", "65m"] and len(" ".join(a)) < 1000, f"the arguments: {a}")
check("issue text" in s["task"] and "AGENTS.md" in s["task"] and "Codex" not in s["task"] and ".codex-tmp" not in s["task"] and "AGENTS.md" in s["files"] and ".agents/skills/mp-tdd/SKILL.md" in s["files"], "the task and the rules are handed in as files")
check(Path(s["cwd"]).parent == WORK and not any(f.startswith(".git/") for f in s["files"]) and not {"GH_TOKEN", "GITHUB_TOKEN"} & set(s["env"]), "it runs in the work folder, outside its home, with no git and no token")
check(env.stats == [(n, "worker_done", {"harness": "agy", "model": "gemini-4-neon", "effort": "high", "where": "pc", "input": 400, "output": 50, "cache_read": 100})], f"the run log: {env.stats}")
check(not list(WORK.iterdir()) and os.umask(0o022) == 0o022 and any(l[0].endswith("pkill") for l in env.system.calls), "its folder is removed, its processes ended, the file mask is back")
os.umask(umask)
check(G.tokens({"input_tokens": 400, "output_tokens": 50, "cache_read_tokens": 100, "total_tokens": 550}) == {"input": 400, "output": 50, "cache_read": 100} and G.tokens({"input_tokens": "x"}) == {} and G.tokens(None) == {}, "tokens: cache counted beside the input, and no reading = nothing, never a zero")

# ---- everything that is no success, and which kind it is. Nothing is pushed
DONE = {"response": "RESULT: DONE"}
def result(**k): return {"result": k}
GUARD = "tool run_command denied: BLOCKED by the guard (#6184): deleting. This block is final"
CASES = [
    ("no result event", dict(no_result=True), "error"), ("a non-zero exit with nothing readable", dict(rc=2, result={"status": "ERROR", "error": "?"}), "error"),
    ("an empty answer", result(response="  "), "task"), ("no RESULT line", result(response="all good"), "task"), ("it reports FAILED", result(response="RESULT: FAILED no idea"), "task"),
    ("a question", result(response="QUESTION: red or blue? (recommend: red)"), "task"), ("nothing changed", dict(write={}), "task"),
    ("a tool that was silently denied, exit 0", dict(err="Tool write_file requires approval and was denied in headless mode. To allow it add write_file(...) to permissions.allow"), "task"),
    ("the same in an event only", dict(tool={"name": "write_file", "error": {"type": "PERMISSION_DENIED", "message": "x"}}), "task"),
    ("the plan limit", dict(rc=3, result={"status": "ERROR", "response": "", "error": "Individual quota reached. Resets in 142h"}), "limit"),
    ("the limit on stderr", dict(rc=3, no_result=True, err='AGY_ERROR: {"status": "RESOURCE_EXHAUSTED", "code": 429}'), "limit"),
    ("the limit told as a normal answer", result(response="Individual quota reached. Resets in 3h"), "limit"),
    ("signed out", dict(rc=1, result={"status": "ERROR", "response": "", "error": "authentication failed or timed out"}), "login"),
    ("a closed account", dict(rc=1, no_result=True, err="403: this service has been disabled for violation of Terms of Service"), "login"),
    ("the service is down", dict(rc=3, result={"status": "ERROR", "response": "", "error": "503 UNAVAILABLE: the model is overloaded"}), "outage"),
    ("agy's own time limit, exit 0", dict(err="Warning: --print-timeout expired; returning partial output"), "timeout"),
    ("status INTERRUPTED with a whole answer", result(status="INTERRUPTED", **DONE), "error"),
    ("a protected file", dict(write={"CLAUDE.md": "mine\n"}), "task"), ("its login in the change", dict(write={"a.txt": f"k = '{TOKEN}'\n"}), "task"),
]
for what, mode, want in CASES:
    n, rc, env, (kind, why) = go(**mode)
    check(rc == 1 and kind == want and not on_origin(f"lane/{n}") and not any(c[1:3] == ["pr", "create"] for c in env.gh), f"{what}: {want}, nothing pushed: {kind} {why}")
    check(TOKEN not in "\n".join(env.said) and not list(WORK.iterdir()), f"{what}: no secret is said, the folder is gone")
    check(len(env.stats) == 1 and env.stats[0][2]["model"] == "gemini-4-neon", f"{what}: the run is in the run log too")
check(go(write={"a.txt": "x\n"}, err=GUARD)[3][0] == "ok", "a step the guard refused was told to agy, not silent: the run goes on and counts")
check(go(err="429 RESOURCE_EXHAUSTED, retrying")[3][0] == "ok", "a limit it got over by itself is no failure")
# a hang: ended at the time limit; a hang that waits for the quota is the limit
real, G.MINUTE_S = G.MINUTE_S, 2
check(go(hang=True, minutes="1")[3][0] == "timeout" and go(hang=True, minutes="1", err="Individual quota reached. Resets in 9h")[3][0] == "limit", "a hang is a failure, with its reason")
G.MINUTE_S = real

# ---- what stops a run before any model call
for env, want in ((Env(on=False), "error"), (Env(busy="RAM 5% free"), "pc")):
    n, rc, env, (kind, why) = go(env); check(rc == 1 and kind == want and seen() is None, f"not started: {kind} {why}")
check(go(signed=1)[3][0] == "login" and seen() is None, "signed out: no model call")
proven, S.proven = S.proven, lambda c, s: ""
check(go()[3][0] == "unsafe" and seen() is None, "hard stops not proven: no model call"); S.proven = proven
code = "import sys; sys.path.insert(0, sys.argv[1]); import agy_launch as A\nwith A.one_at_a_time(A.System()): print('held', flush=True); sys.stdin.read()"
other = subprocess.Popen([sys.executable, "-B", "-c", code, str(HERE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE); other.stdout.readline()
check(go()[3][0] == "busy" and seen() is None, "another agy run is going"); other.communicate(b"")
check(X.kind_of(None, "", "agy")[0] == "timeout" and X.kind_of(1, "Traceback", "agy")[0] == "error", "the task script itself hung or broke")

# ---- the provider table: full, off, never private data; its permission setup is the one the locked settings hold
C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8")); row = C["providers"]["agy"]
check(row["enabled"] is False and set(C["providers"]["codex"]) - {"worker_share_pct", "review_models"} <= set(row) and row["roles"] == ["worker"] and set(row["ids"]) == set(row["models"]), f"the full table, off: {row}")
check(all(f"{m}.{e}" in C["grades"]["start"] for m, es in row["models"].items() for e in es), "every model and effort has a start grade")
check(HN.lacks("agy", "worker") == [] and HN.ADAPTERS["agy"]["private_ok"] is False and "one-shot" not in HN.ADAPTERS["agy"]["shapes"], "the adapter is whole, no private data")
check(P.allowed("agy", row, "local") and row["permissions"]["local"] == json.loads(S.files("/h", "/o")[".gemini/antigravity-cli/settings.json"])["toolPermission"], "the permission setup is what agy's locked settings say")
OPUS, SONNET = ["model:opus", "provider:agy"], ["model:sonnet", "provider:agy"]
check(P.pick(C, "worker", SONNET, {}, {}, 0)["provider"] != "agy", "off: never picked, also with its label")
ON = {**C, "providers": {**C["providers"], "agy": {**row, "enabled": True}}, "role_routing": {**C["role_routing"], "worker": "router"}}
READ = {"agy": {"pct": 0, "five": 0, "at": 0}}      # #6186 agy needs a fresh usage reading
check(P.pick(ON, "worker", SONNET, {}, READ, 0)["provider"] == "agy" and P.pick(ON, "reviewer", SONNET, {}, READ, 0)["provider"] != "agy", "the owner turns the row on: a worker, nothing else")
check(P.for_machine(ON, "posix")["providers"]["agy"]["enabled"] is True, "set up on this machine: the row stays on")
os.environ["AGY_SETTINGS"] = str(TMP / "none.json"); check(P.for_machine(ON, "posix")["providers"]["agy"]["enabled"] is False, "not set up on this machine: off"); os.environ["AGY_SETTINGS"] = str(SETTINGS)
got = []
X.subprocess, real = type("Fake", (), {"DEVNULL": None, "TimeoutExpired": subprocess.TimeoutExpired, "run": staticmethod(lambda cmd, **k: got.append(cmd) or subprocess.CompletedProcess(cmd, 0, "RESULT: DONE u", ""))}), X.subprocess
try: said = HN.call("agy", "start", 5, {"model": "neon", "effort": "high"}, C)
finally: X.subprocess = real
check(said == (0, "RESULT: DONE u") and Path(got[0][1]).name == "agy_task.py" and got[0][2:] == ["run", "5", "--model", "gemini-4-neon", "--effort", "high"], f"the router's start is this script: {got}")

print("ok #6185 agy task adapter" if not fails else f"{len(fails)} failed"); sys.exit(bool(fails))

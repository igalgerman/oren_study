"""#3678 a test can never write to real GitHub, and an App-only write needs the App's own token. Run: python3 tools/runner/test_gh_write_guard.py
Seen: test_owner_why.py posted 'ANSWERED owner-q:...' to the real issue 900 (82 times): owner_q.mark_answered had no fake gh, remote.sh only
checked that SOME GH_TOKEN was set (a cloud session has one). Acceptance, each with its proof below:
 1. owner_q.post_app with no fake: the write is refused (RuntimeError, not swallowed into a queued record), no process is started
 2. fakes keep working: a fake gh object, a patched subprocess.run, a fake gh on PATH in the temp dir
 3. the guard covers every python test under tools/, also a file run alone (the name test_*.py is enough: no OREN_TEST needed); the walk lists the files that run without it
 4. App-only write: a GH_TOKEN already in the environment is not the App token (queued as today); the merge workflow (OREN_NO_APP_MINT, GH_TOKEN = App token) still posts"""
import os, sys, tempfile, textwrap
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
# safety net for a red run: even a guard that is missing cannot reach the real GitHub
os.environ["OREN_TEST"] = "1"; os.environ["GH_TOKEN"] = "not-a-token"; os.environ["GH_HOST"] = "github.invalid"
import subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent; TOOLS = HERE.parent
sys.argv.append("--dry-run")
import ghauth, ghcache, remote as RM, owner_q as OQ, testguard as GW, runner as R
ghauth.token = lambda *a, **k: ""
OQ.STATE = Path(os.environ["RUNNER_RUNS"]) / "owner_q.json"; OQ.CACHE = Path(os.environ["RUNNER_RUNS"]) / "c.json"
OQ._save({"issue": 205, "posted": []})

started = []
_Popen = subprocess.Popen
def spy(*a, **k): started.append(a[0] if a else k.get("args")); return _Popen(*a, **k)
subprocess.Popen = spy
real_run = subprocess.run

# ---- 1) no fake: refused loudly, nothing started, nothing queued ----
for fn in (lambda: OQ.post_app(205, "ANSWERED owner-q:aaaaaaaaaaaa yes"), lambda: OQ.post_or_queue(205, "ANSWERED owner-q:aaaaaaaaaaaa yes"),
           lambda: OQ.mark_answered("aaaaaaaaaaaa", "yes"), lambda: RM.sh(["gh", "api", "-X", "POST", "repos/o/r/issues/1/comments", "-f", "body=x"])):
    try: fn()
    except RuntimeError as e: assert "#3678" in str(e) and "BLOCKED" in str(e), e
    else: raise AssertionError("a real gh write was not refused")
assert not started and not OQ._state().get("pending_answers"), ("no process started, no queued record", started, OQ._state())
try: R.run(["gh", "issue", "comment", "1", "--body", "x"])
except RuntimeError as e: assert "#3678" in str(e) or "#1161" in str(e), e
else: raise AssertionError("runner.run: a real gh write was not refused")
assert not started, started

# ---- 2) fakes keep working ----
fk = []
assert OQ.post_app(205, "x", lambda *a, **k: (fk.append(a), (0, ""))[1]) is True and fk[0][:2] == ("issue", "comment")
calls = []
class _P: returncode, stdout, stderr = 0, "", ""
def fake_run(cmd, **k): calls.append((list(cmd), dict(k.get("env") or {}))); return _P()
fake_run.__module__ = "test_gh_write_guard"
subprocess.run = fake_run; RM.subprocess.run = fake_run
ghauth.token = lambda *a, **k: "APPTOK"
assert OQ.post_app(205, "ANSWERED owner-q:aaaaaaaaaaaa yes") is True and calls[-1][1].get("GH_TOKEN") == "APPTOK", calls
subprocess.run = real_run; RM.subprocess.run = real_run
fakebin = Path(tempfile.mkdtemp(prefix="fakegh-")); (fakebin / "gh").write_text("#!/bin/sh\necho '{}'\n"); (fakebin / "gh").chmod(0o755)
assert GW.gh_write(["gh", "api", "-X", "POST", "x"], {"PATH": str(fakebin)}) is None, "a fake gh in the temp dir on PATH is not blocked"
assert GW.gh_write(["gh", "api", "repos/o/r/issues/1"], os.environ) is None, "a gh read is not this guard's business"
assert GW.gh_write(["git", "push"], os.environ) is None

# ---- 3) every test file is covered, also one run alone (the child below has no OREN_TEST: only its file name) ----
files = sorted(p for p in TOOLS.rglob("*.py") if "node_modules" not in p.parts and ".runs" not in p.parts and p.name.startswith("test_"))
assert len(files) > 100, len(files)
bad = [str(p.relative_to(TOOLS.parent)) for p in files if not GW.active(str(p), env={})]
assert not bad, f"#3678: these test files run without the real-gh-write guard: {bad}"
assert not GW.active("tools/runner/runner.py", env={}) and GW.active("x.py", env={"OREN_TEST": "1"}), "the guard is for tests only"
# #4308: the walk above is by name only, so add (a) a negative control and (b) a call-path walk: a module that starts a gh WRITE straight from subprocess / utf8run
# (not through runner.run / remote.sh, which guard) must call testguard.gh_write itself.
import ast
assert not GW.active("tools/runner/runner.py", env={}) and not GW.active("tools/x/notatest.py", env={}), "negative control: only test_*.py counts"
direct = []
for p in sorted(TOOLS.rglob("*.py")):
    if {"node_modules", ".runs"} & set(p.parts) or p.name.startswith("test_"): continue
    try: src = p.read_text(encoding="utf-8"); tree = ast.parse(src)
    except (OSError, SyntaxError, UnicodeDecodeError): continue
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("run", "Popen", "call", "check_output", "check_call") and isinstance(n.func.value, ast.Name) and n.func.value.id in ("subprocess", "utf8run") and n.args and isinstance(n.args[0], ast.List)): continue
        lit = [e.value if isinstance(e, ast.Constant) else "<dyn>" for e in n.args[0].elts]
        if lit[:1] == ["gh"] and ghcache.is_write([str(x) for x in lit]) and "gh_write" not in src: direct.append(f"{p.relative_to(TOOLS.parent)}:{n.lineno}")
assert not direct, f"#4308: these modules start a real gh write without testguard.gh_write (a test can reach GitHub): {direct}"

alone = Path(tempfile.mkdtemp(prefix="alone-")) / "test_alone.py"          # a real file run alone as a child: no OREN_TEST, no helper, only its name
alone.write_text(textwrap.dedent(f"""
    import sys, os; sys.path.insert(0, {str(HERE)!r}); os.environ["RUNNER_RUNS"] = {os.environ["RUNNER_RUNS"]!r}; sys.argv.append("--dry-run")
    import remote
    try: remote.sh(["gh", "api", "-X", "POST", "repos/o/r/issues/1/comments", "-f", "body=x"])
    except RuntimeError as e: print("REFUSED", e); sys.exit(0)
    print("NOT-REFUSED"); sys.exit(1)
"""))
env = {k: v for k, v in os.environ.items() if k != "OREN_TEST"}
p = subprocess.run([sys.executable, str(alone)], capture_output=True, text=True, env=env, timeout=120)
assert p.returncode == 0 and "REFUSED" in p.stdout and "#3678" in p.stdout, (p.returncode, p.stdout, p.stderr[-300:])

# ---- 4) the App-only write needs the App's own token ----
ghauth.token = lambda *a, **k: ""                          # no App key on this PC / in this cloud session
calls.clear(); subprocess.run = fake_run; RM.subprocess.run = fake_run
os.environ["GH_TOKEN"] = "SESSION-LOGIN-TOKEN"; os.environ.pop("OREN_NO_APP_MINT", None)
rc, msg = RM.sh(["gh", "api", "-X", "POST", "repos/o/r/issues/1/comments", "-f", "body=x"], env={**os.environ, RM.APP_ONLY: "1"})
assert rc == 1 and "no App token" in msg and not calls, ("a GH_TOKEN that was already set is no App token", rc, msg, calls)
assert OQ.post_or_queue(205, "ANSWERED owner-q:bbbbbbbbbbbb yes") is False and [p["n"] for p in OQ._state()["pending_answers"]] == [205], "queued as today"
os.environ["OREN_NO_APP_MINT"] = "1"                        # the merge workflow: GH_TOKEN already is the App token
os.environ["GH_TOKEN"] = "WORKFLOW-APP-TOKEN"
rc, msg = RM.sh(["gh", "api", "-X", "POST", "repos/o/r/issues/1/comments", "-f", "body=x"], env={**os.environ, RM.APP_ONLY: "1"})
assert rc == 0 and calls and calls[-1][1].get("GH_TOKEN") == "WORKFLOW-APP-TOKEN", (rc, msg, calls)
os.environ.pop("OREN_NO_APP_MINT")
ghauth.token = lambda *a, **k: "MINTED"                     # a minted App token wins over the environment
calls.clear()
rc, _ = RM.sh(["gh", "api", "-X", "POST", "repos/o/r/issues/1/comments", "-f", "body=x"], env={**os.environ, RM.APP_ONLY: "1"})
assert rc == 0 and calls[-1][1].get("GH_TOKEN") == "MINTED", calls
subprocess.run = real_run; RM.subprocess.run = real_run
print("ok test_gh_write_guard #3678")

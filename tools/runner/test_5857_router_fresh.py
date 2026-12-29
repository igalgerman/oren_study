"""#5857: a running lanes poller picks the worker's model with the router code on disk, not with the copy it loaded at its start (25 Dec: the merged Opus fix
was on disk, the poller still started a task on Sonnet). Run: python3 tools/runner/test_5857_router_fresh.py"""
import os, pathlib, shutil, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
HERE = pathlib.Path(__file__).resolve().parent
code = pathlib.Path(tempfile.mkdtemp(prefix="router-"))      # the two router files are copies here: the test changes them
for f in ("provider_run.py", "providers.py"): shutil.copy(HERE / f, code / f)
sys.argv.append("--dry-run"); sys.path[:0] = [str(code), str(HERE)]; sys.dont_write_bytecode = True
import provider_run as PR, providers as P      # first: runner puts its own folder in front
import runner as R
sys.path.insert(0, str(code))      # a reload looks the file up by name again
assert pathlib.Path(PR.__file__).parent == code and pathlib.Path(P.__file__).parent == code, "the copies are the loaded ones"
said = []; R.log_line = said.append

def merge(name, text):
    """A merge that changes a file while the poller runs."""
    f = code / name; t = f.stat().st_mtime + 5
    f.write_text(f.read_text(encoding="utf-8") + text, encoding="utf-8"); os.utime(f, (t, t))

# the merge comes before the poller's FIRST pick: the start-time stamp sees it
merge("provider_run.py", "\ndef hook(R, issue, model, effort, stepped, log, refused=''): return {'model': 'opus', 'effort': 'high'}\n")
assert R.router().hook(R, {}, "sonnet", "medium", False, None) == {"model": "opus", "effort": "high"} and len(said) == 1, said
assert R.router() is PR and len(said) == 1, "nothing changed since: no reload, no log line"
merge("providers.py", "\nMERGED = 1\n")
assert R.router().P.MERGED == 1, "a change in providers.py alone reloads both"
# a half-written file keeps the working copy
merge("provider_run.py", "\ndef broken(:\n")
assert R.router().hook(R, {}, "sonnet", "medium", False, None)["model"] == "opus" and "not reloaded" in said[-1]

# the real start path: process_locked asks router() for the model of the worker
import ast, inspect
calls = [n for n in ast.walk(ast.parse(inspect.getsource(R.process_locked))) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "hook"]
assert len(calls) == 1 and ast.unparse(calls[0].func) == "router().hook", [ast.unparse(c.func) for c in calls]
print("ok #5857 the router code on disk picks the model")

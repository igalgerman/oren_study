"""#4026 msg.py: a reply sent from a git worktree closes the ask opened from the main checkout (one shared run folder).
Real temp git repo + worktree, a fake hc, nothing is sent (#2802). Run: python3 tools/runner/test_4026_shared_runs.py"""
import os, sys, subprocess, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ.pop("RUNNER_RUNS", None)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import msg as M

def git(cwd, *a): subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, check=True, capture_output=True)
base = Path(tempfile.mkdtemp(prefix="repo-4026-")).resolve(); main = base / "main"; wt = base / "wt-1"
(main / "tools" / "runner").mkdir(parents=True); (main / "tools" / "runner" / "x.txt").write_text("x")
git(main, "init", "-q"); git(main, "add", "."); git(main, "commit", "-q", "-m", "i"); git(main, "worktree", "add", "-q", str(wt), "-b", "lane/1")
mrun, wrun = main / "tools" / "runner", wt / "tools" / "runner"
want = mrun / ".runs"
assert M.shared_runs(mrun) == want, "main checkout: its own .runs"
assert M.shared_runs(wrun) == want, f"worktree: the main checkout's .runs, got {M.shared_runs(wrun)}"
assert M.shared_runs(base / "nogit") == base / "nogit" / ".runs", "no git: next to the script"
os.environ["RUNNER_RUNS"] = str(base / "forced")
assert M._runs() == base / "forced", "RUNNER_RUNS still wins"; del os.environ["RUNNER_RUNS"]

# the ask is opened from main, the reply is sent from the worktree: closed
sent = []
def hc(*a, **k): sent.append(a); return 0, ""
M.HERE = mrun
r = M.send("orchestrator", "worker", "TASK", "do x", hc=hc, now=1000.0)
assert r["id"] in M.load()["open"], "opened in main's .runs"
M.HERE = wrun
M.send("worker", "orchestrator", "RESULT", "done", re=r["id"], hc=hc, now=1100.0)
M.HERE = mrun
assert r["id"] not in M.load()["open"], "the reply from the worktree closed the ask"
alarms = []; assert M.tick(mrun / ".runs", lambda *a: alarms.append(a), now=1000.0 + 3600) == [] and not alarms, "no alarm"
print("ok test_4026_shared_runs")

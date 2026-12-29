def scenario():
    """#6209 (26 Dec): a poller held on old code keeps taking picks. A merge changed review_claim.py, the old runner.py imported it for the first time after the pull:
    AttributeError "module 'review_claim' has no attribute 'claim'", four tasks blocked. The real `runner.py --lanes` start on a copy of the code; the pull happens while it serves."""
    global os, subprocess, sys, tempfile, Path
    import importlib, shutil
    importlib.reload(subprocess)      # this scenario starts one real process: a fresh poller on the copy
    here = Path(__file__).resolve().parent
    root = Path(tempfile.mkdtemp(prefix="old-code-")); code = root / "tools" / "runner"
    shutil.copytree(here.parent, root / "tools", ignore=shutil.ignore_patterns(".runs*", "__pycache__", "node_modules", "test_*"))
    shutil.copytree(here.parents[1] / ".claude" / "hooks", root / ".claude" / "hooks"); shutil.copy(here.parents[1] / "projects.toml", root)
    (code / "world_map.py").write_text("def broken(:\n", encoding="utf-8")      # a module that cannot load never stops the poller
    (root / "poller.py").write_text("""import sys
sys.path.insert(0, sys.argv.pop(1))
import runner as R, lanes
from pathlib import Path
def serve(runs, process, done, **k):
    f = Path(R.__file__).with_name("review_claim.py")
    f.write_text(f.read_text(encoding="utf-8").replace("def take(", "def take_new("), encoding="utf-8")      # the pull: the new file has another name for it
    R.pr_diff = lambda pr: ""
    print("CLAIM", R.review_start(6177, 6192, "a" * 40, "run-6177"))
    return 1
lanes.serve = serve
R.main()
""", encoding="utf-8")
    env = {**os.environ, "RUNNER_RUNS": str(root / "runs"), "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([sys.executable, str(root / "poller.py"), str(code), "--lanes", "--term=lanes"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    assert "CLAIM ('go', " in p.stdout, (p.stdout + p.stderr)[-1500:]
    assert "poller: 1 module(s) not loaded at the start: world_map (SyntaxError)" in p.stdout, p.stdout[-1500:]

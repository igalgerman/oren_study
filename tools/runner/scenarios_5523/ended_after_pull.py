# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6474 (28 Dec): five tasks were blocked with `runner error: Ended('CI merge')` after their PRs had merged. The poller is `runner.py --lanes` (module __main__); the CI wait
    calls into the `runner` module, and after a pull that is new code. What it raises must still be caught by the `except` of the run that started before. Fixed in #6469."""
    global os, subprocess, sys, tempfile, Path
    import importlib, shutil
    importlib.reload(subprocess)      # this scenario starts one real process: a poller on a copy of the code
    here = Path(__file__).resolve().parent
    root = Path(tempfile.mkdtemp(prefix="ended-")); code = root / "tools" / "runner"
    shutil.copytree(here.parent, root / "tools", ignore=shutil.ignore_patterns(".runs*", "__pycache__", "node_modules", "test_*"))
    shutil.copytree(here.parents[1] / ".claude" / "hooks", root / ".claude" / "hooks"); shutil.copy(here.parents[1] / "projects.toml", root)
    (root / "poller.py").write_text("""import os, runpy, sys, time
sys.path.insert(0, sys.argv[1]); script = os.path.join(sys.argv.pop(1), "runner.py")
import lanes
def serve(runs, process, done, **k):
    run = sys.modules["__main__"]                            # the module whose `except Ended` / `except Blocked` holds the run
    import merge
    merge._R().fresh_self()                                  # the CI wait's first look
    t = time.time() + 60; os.utime(script, (t, t))           # the pull: the fix's own merge changes runner.py
    merge._R().fresh_self()
    for name, caught in (("Ended", run.Ended), ("EndedMerged", run.Ended), ("MainRedWaiting", run.Blocked), ("TestsPending", run.Blocked), ("Parked", run.Parked)):
        try: raise getattr(merge._R(), name)("CI merge")
        except caught: print("CAUGHT", name)
        except Exception as e: print("runner error:", repr(e))
    return 1
lanes.serve = serve
runpy.run_path(script, run_name="__main__")
""", encoding="utf-8")
    env = {**os.environ, "RUNNER_RUNS": str(root / "runs"), "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([sys.executable, str(root / "poller.py"), str(code), "--lanes", "--term=lanes"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    assert p.stdout.count("CAUGHT ") == 5 and "runner error:" not in p.stdout, (p.stdout + p.stderr)[-1500:]

"""#4502: tests never touch the real private folder. relay.home() refuses ~/.oren/ under OREN_TEST=1 without OREN_HOME;
the Slack bridge test leaves no ask ledger in a fake HOME. Run: python3 tools/runner/test_4502_test_home.py"""
import os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["OREN_TEST"] = "1"; os.environ.pop("OREN_HOME", None)
import ask_ledger as AL

fake = Path(tempfile.mkdtemp(prefix="home4502-"))
saved = os.environ.get("HOME"); os.environ["HOME"] = str(fake)
try:
    try: AL.add("check the thing please"); raise SystemExit("add must refuse without OREN_HOME")
    except RuntimeError: pass
finally:
    if saved is not None: os.environ["HOME"] = saved
assert not (fake / Path("~/.oren/").name).exists(), "nothing written"
tmp = Path(tempfile.mkdtemp(prefix="oh4502-")); os.environ["OREN_HOME"] = str(tmp)
AL.add("check the thing please")
assert (tmp / "ask_ledger.json").exists(), "written to the temp OREN_HOME"

# the bridge test in a child with HOME pointed at an empty folder and no OREN_HOME
h = Path(tempfile.mkdtemp(prefix="home4502b-"))
env = {k: v for k, v in os.environ.items() if k not in ("OREN_HOME", "RUNNER_RUNS")}
env.update(HOME=str(h), USERPROFILE=str(h))
r = subprocess.run([sys.executable, str(HERE / "test_slack_bridge.py")], env=env, capture_output=True, text=True, timeout=600)
assert r.returncode == 0, r.stdout[-500:] + r.stderr[-500:]
assert not (h / Path("~/.oren/").name / "ask_ledger.json").exists(), "the bridge test touched the real ledger"
print("ok")

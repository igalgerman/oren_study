"""#3240 a locked result file (PermissionError for a moment) still ends with the result written; a lasting lock names the path."""
import json, os, sys, tempfile, time
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import slack_io as IO

fails = []
def check(n, c):
    print(("ok   " if c else "FAIL ") + n)
    if not c: fails.append(n)

IO.RESULTS = Path(tempfile.mkdtemp()) / "slack_results"
IO.RESULT_WAIT = 0.05
orig = Path.replace
state = {"until": 0}
def locked(self, target):
    if time.time() < state["until"]: raise PermissionError(13, "locked", str(target))
    return orig(self, target)
Path.replace = locked
try:
    state["until"] = time.time() + 0.3
    IO._write_result("rq-1", {"status": "FOUND"})
    check("#3240 lock for a moment: result written", json.loads((IO.RESULTS / "rq-1.json").read_text())["status"] == "FOUND")
    IO.RESULT_TRIES = 3; state["until"] = time.time() + 60
    try: IO._write_result("rq-2", {"status": "FOUND"}); err = ""
    except PermissionError as e: err = str(e)
    check("#3240 lasting lock: error names the path", "rq-2.json" in err)
finally:
    Path.replace = orig
sys.exit(1 if fails else 0)

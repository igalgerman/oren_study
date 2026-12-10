"""#3367 tiers.DotTasks (dot_tasks.json) and dot_reminder.py (dot_reminders.json) never share a state file.
Run: python3 tools/runner/test_dot_state_split.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tiers as T, dot_reminder as RM

def fresh(): return Path(tempfile.mkdtemp(prefix="dsplit-"))
def rj(p): return json.loads(Path(p).read_text(encoding="utf-8"))
REM = {"tasks": {"7": 1700000000}, "since": {"7": 1700000100}, "sent": {}}
TASK = {"thread": "1.5", "at": 1, "last": 1, "state": "open"}

# old shape 1: the file holds only the reminder shape -> it moves to dot_reminders.json, DotTasks sees nothing
h = fresh(); (h / "dot_tasks.json").write_text(json.dumps(REM)); d = RM.load(h)
assert d["tasks"] == {"7": 1700000000} and d["since"] == {"7": 1700000100}, "reminder data kept: " + str(d)
assert rj(h / "dot_reminders.json") == REM and rj(h / "dot_tasks.json") == {}, "moved, not copied"
assert T.DotTasks.load(h / "dot_tasks.json") == {}
# old shape 2: only DotTasks entries -> stay where they are; the reminder starts empty
h = fresh(); (h / "dot_tasks.json").write_text(json.dumps({"5": TASK})); d = RM.load(h)
assert d == {"tasks": {}, "since": {}, "sent": {}} and not (h / "dot_reminders.json").exists() and rj(h / "dot_tasks.json") == {"5": TASK}
# mixed file (what the two modules made of each other): each half goes to its own file
h = fresh(); (h / "dot_tasks.json").write_text(json.dumps({**REM, "5": TASK})); d = RM.load(h)
assert d["tasks"] == {"7": 1700000000} and rj(h / "dot_tasks.json") == {"5": TASK}
# the reminder saves into its own file and never touches the other
RM.save({**d, "sent": {"7": 5}}, h); assert rj(h / "dot_tasks.json") == {"5": TASK} and rj(h / "dot_reminders.json")["sent"] == {"7": 5}
# an existing dot_reminders.json is never overwritten by the move
h = fresh(); (h / "dot_reminders.json").write_text(json.dumps({"tasks": {"9": 1}})); (h / "dot_tasks.json").write_text(json.dumps(REM)); RM.load(h)
assert rj(h / "dot_reminders.json") == {"tasks": {"9": 1}}

# DotTasks.load ignores entries without `state`
h = fresh(); p = h / "dot_tasks.json"; p.write_text(json.dumps({"tasks": {"1": 2}, "since": {}, "5": TASK, "6": {"thread": "x"}, "7": 3}))
assert T.DotTasks.load(p) == {"5": TASK}, "only entries with a state are tasks"
p.write_text("[1]"); assert T.DotTasks.load(p) == {}; p.write_text("not json"); assert T.DotTasks.load(p) == {}

print("OK #3367 dot_state_split")

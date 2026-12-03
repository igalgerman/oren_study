"""#1751: empty orchestrator wake-ups are counted in a small local log; the daily usage line shows the last 24 h. Run: python3 tools/runner/test_wakeups.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import wakeups as W, usage_report as U

def ts(e): return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(e))
def user(e, text): return {"type": "user", "timestamp": ts(e), "message": {"content": text}}
def result(e): return {"type": "user", "timestamp": ts(e), "message": {"content": [{"type": "tool_result", "content": "x"}]}}
def say(e): return {"type": "assistant", "timestamp": ts(e), "message": {"content": [{"type": "text", "text": "nothing to do"}]}}
def tool(e): return {"type": "assistant", "timestamp": ts(e), "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}

T = 1_800_000_000
WAKE = "<hc from=watchdog> note"
objs = [user(T, WAKE), say(T + 1),                       # empty
        user(T + 100, WAKE), tool(T + 101), result(T + 102), say(T + 103),   # worked: not empty
        user(T + 200, "owner says hi"), say(T + 201),    # owner message: never a wake-up
        user(T + 300, WAKE), say(T + 301)]               # empty, last turn
assert W.empty_wakeups(objs, 0, True) == [T, T + 300]
assert W.empty_wakeups(objs, 0, False) == [T], "the last turn is still open while the session is not idle"
assert W.empty_wakeups(objs, T, True) == [T + 300], "only wake-ups after the last seen one"

# tick: writes the log once, a second tick adds nothing
p = Path(RUNS) / "t.jsonl"; p.write_text("\n".join(json.dumps(o) for o in objs), encoding="utf-8")
assert W.tick(p, True, T + 400, RUNS) == 2 and W.tick(p, True, T + 400, RUNS) == 0
assert len((Path(RUNS) / W.LOG).read_text().splitlines()) == 2
assert W.count(T + 400, 24, RUNS) == 2 and W.count(T + 400 + 25 * 3600, 24, RUNS) == 0, "the count is the last 24 h"
# a turn still open stays unseen until it ends
p.write_text("\n".join(json.dumps(o) for o in objs[:8] + [user(T + 500, WAKE), say(T + 501)]), encoding="utf-8")
assert W.tick(p, False, T + 600, RUNS) == 0
assert W.tick(p, True, T + 600, RUNS) == 1
assert W.tick(Path(RUNS) / "missing.jsonl", True, T, RUNS) == 0, "never raises"

# the report line shows the count; without it the line is as before
m = U.measures([], [], T); assert "empty orchestrator" not in U.line(m, T)
m["empty_wakeups"] = 7; assert "empty orchestrator wake-ups 7 (last 24 h)" in U.line(m, T)
U.tick(lambda t: None, now=T + 700, enabled=True)
assert "empty orchestrator wake-ups 3 (last 24 h)" in (Path(RUNS) / "usage_report.txt").read_text(encoding="utf-8")
print("test_wakeups: ok")

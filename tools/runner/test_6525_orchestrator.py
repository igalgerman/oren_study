"""Restart transcripts and real watchdog-to-terminal routing, with fake external I/O."""
import json
import os
from pathlib import Path
import tempfile
import time

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import fakegh
fakegh.install()

import control_usage as C
import handoff
import notes
import recover
import runner
import watchdog as W
import week_fill

now = time.time()
stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
def user(text):
    return {"type": "user", "timestamp": stamp, "message": {"content": text}}

prompt = recover.start_prompt("orchestrator", "handoff.py", recover.ORCH_PROMPT, ".", "start.md")
command = {"type": "assistant", "timestamp": stamp, "message": {
    "id": "a", "content": [
        {"type": "tool_use", "id": "b", "input": {"command": "python journal_events.py prs"}},
        {"type": "tool_use", "id": "r", "name": "Read", "input": {"file_path": "/checkout/ORCHESTRATOR.md"}},
    ]}}
result = user([
    {"type": "tool_result", "tool_use_id": "b", "content": "PR #7 | waits for review"},
    {"type": "tool_result", "tool_use_id": "r", "content": "Role instructions"},
])
reply = {"type": "assistant", "timestamp": stamp, "message": {"id": "c", "content": []}}
action = "[factory > orchestrator] STUCK #7: window stopped without a RESULT"
m = C.measure([[user(prompt), command, result, reply, user(action)]], now - 60, now + 60)
assert m["sources"]["STUCK"] == {"n": 1, "steps": 0}, m
assert m["restart_turn"]["median_steps"] == 2, m
assert m["restart_turn"]["commands"] == {
    "journal_events.py": {"n": 1, "chars": 24}, "Read ORCHESTRATOR.md": {"n": 1, "chars": 17},
}, m
assert C.measure([[user(prompt), command]], now - 60, now + 60)["restart_turn"]["n"] == 0
assert C.source("[factory > orchestrator] #12: inspect a failed deploy", user("")) == "numbered task"
assert C.source("[factory>orchestrator] WEEK FILL ALARM: forecast low", user("")) == "WEEK-FILL"

sent = []
def terminal(*args, **kwargs):
    sent.append(args)
    return 0, ""

runner.hc_raw = terminal
# Exercise the real transport gate with a fake terminal. Both messages are generated
# by the watchdog's run-stall producer for the same unchanged run.

W.log = lambda t: None
W._stuck = {}
W.run_mtime = lambda n: now - 100000
W.in_progress_nums = lambda: {7}
W.R.CFG["alarm_digest_h"] = 0
import alerts
alerts.state_of = lambda role: "live"
tabs = [{"name": "run-7", "state": "live"}]
W.stuck_tick(tabs, now)
W.stuck_tick(tabs, now + W.STUCK_AGAIN_MIN * 60 + 1)
assert len(sent) == 1 and "STUCK RUN" in sent[0][-1], sent
board = Path(runner.RUNS) / "orch_board.txt"
assert "counted as a stuck lane" in board.read_text(encoding="utf-8")


# A numbered decision wakes. Automatic progress for the same issue goes to the board.
sent.clear()
W.tell("NEEDS YOU: #7 still blocked after 2 auto-resumes. Decide how to unblock it.")
W.tell("FYI: #7 unparked. The runner resumes its cloud session.")
assert len(sent) == 1 and "#7 still blocked" in sent[0][-1], sent
assert "FYI: #7 unparked" in board.read_text(encoding="utf-8")

# Forecast observations are visible even when the alarm digest is disabled.
sent.clear()
forecast = {"recent": 30, "target": 90}
state = {}
def forecast_update(text):
    W.alarm("WEEK-FILL", "forecast", text, info=True)
for t in (now, now + week_fill.CHECK_S):
    week_fill.tick(t, forecast, 0, 3, state, None, forecast_update, log=W.log)
assert sent == [] and "WEEK FILL ALARM:" in board.read_text(encoding="utf-8")


# A forecast already queued by the previous version remains visible without a wake.
old_digest = Path(runner.RUNS) / "old-digest.json"
old_forecast = "WEEK FILL ALARM: forecast fixture from before restart."
assert alerts.raise_alarm("WEEK-FILL", "forecast", old_forecast, now=now, path=old_digest,
                          orch_state="live", health={}, digest_h=3) == "digested"
assert alerts.flush_digest(W._send_orch, now=now + 3 * 3600, path=old_digest, digest_h=3) == 1
assert sent == [] and old_forecast in board.read_text(encoding="utf-8")


# The generated restart pack includes the role instructions and existing PR triage.
runs = Path(runner.RUNS)
(runs / "mergegap_prs.json").write_text(json.dumps({
    "at": now, "rows": [{"pr": 41, "n": 42, "since": now, "reason": "ready", "who": "orchestrator"}]
}), encoding="utf-8")
pack = recover.write_start_pack(runner, "orchestrator", Path(__file__).resolve().parents[2],
                                show=lambda role: "handoff fixture", packet=lambda: "packet fixture",
                                live=lambda: "live fixture")
contents = Path(pack).read_text(encoding="utf-8")
assert "## Your job, always" in contents and "PR #41 | issue #42" in contents, contents
assert "Read ORCHESTRATOR.md and continue" not in recover.start_prompt(
    "orchestrator", "handoff.py", recover.ORCH_PROMPT, ".", pack)

print("test_6525_orchestrator: ok")

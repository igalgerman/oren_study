"""#1759: info-only agent messages go to a board file (one line each), action messages still use hc send. Run: python3 tools/runner/test_board.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import tempfile as T
from pathlib import Path
import notes as N

d = Path(T.mkdtemp()); b, q = d / "board.txt", d / "q.json"
sent = []
def send(t): sent.append(t); return 0
def note(t): return N.note(t, send, path=q, on=True, every_min=30, board_path_arg=b)

# info-only kinds -> board, not sent, not queued
for t in ("FYI #12 lane freed", "DONE #1759 PR 5 opened", "RESULT: DONE https://x/pull/5", "WATCHDOG: run-3 restarted; restarted it", "pass #44 started=0 stuck=0"):
    assert N.info_only(t), t
    assert note(t) == 0
assert sent == [] and not q.exists(), (sent, q.exists())
lines = b.read_text(encoding="utf-8").splitlines()
assert len(lines) == 5 and lines[0].startswith("#12 FYI") and lines[1].startswith("#1759 DONE") and lines[3].startswith("- WATCHDOG"), lines

# action messages / QUESTION / TASK / urgent keep the hc send path unchanged
for t in ("QUESTION: #9 which option?", "TASK: review #8", "DONE #7 but NEEDS you: VERDICT FIX", "STUCK #5 no progress", "WATCHDOG: run-3 stuck for 40 min", "ALARM: x"):
    assert not N.info_only(t), t
sent.clear(); n0 = len(b.read_text(encoding="utf-8").splitlines())
note("QUESTION: #9 which option?"); note("TASK: review #8"); note("STUCK #5 no progress"); note("WATCHDOG: gh is slow")
assert len(b.read_text(encoding="utf-8").splitlines()) == n0, "action messages never reach the board"
assert sent == ["STUCK #5 no progress"] and q.exists(), "urgent: sent at once; the rest: the old batch queue (unchanged)"
ns = len(sent); assert N.flush(send, now=10**12, path=q, every_min=30, on=True, board_file=b) == 3 and len(sent) == ns, "#3346: flush sends nothing (no wake)"
assert "QUESTION: #9" in b.read_text(encoding="utf-8") and "TASK: review #8" in b.read_text(encoding="utf-8"), "the non-urgent notes land on the board"
lines = b.read_text(encoding="utf-8").splitlines()

# the orchestrator reads the board once per wake-up: all lines, then it is empty
assert N.read_board(b) == lines and N.read_board(b) == []
assert len(N.BOARD_MAX_CHARS * "x") and len(open(N.board(("FYI " + "y" * 500), b) or b, encoding="utf-8").read().splitlines()[0]) <= N.BOARD_MAX_CHARS + 6
print("test_board: ok")

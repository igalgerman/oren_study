"""#4353: a real action message wakes, an unchanged state and an FYI do not; the same fact from watchdog, runner and Slack bridge arrives once;
the delta read lists only changes (one full scan a day); an empty delta means no model wake.
Run: python3 tools/runner/test_4353_delta.py (CI only)"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import notes as N

T0 = 1_800_000_000; M = 60
d = Path(tempfile.mkdtemp())
P, B, S, F = d / "n.json", d / "board.txt", d / "seen.json", d / "full.json"
sent = []
def send(t): sent.append(t); return 0
def tell(t, now): return N.note(t, send, now=now, path=P, every_min=30, on=True, board_path_arg=B, seen_path=S)

# nothing changed: no wake, the check says so
assert N.pending(B, P) == 0
r0 = N.delta(T0, B, P, F, 24); assert r0["items"] == [] and r0["full"], "empty: no wake; the first read is the full scan"
# an FYI does not wake: it goes to the board
tell("FYI: #12 merged", T0); assert sent == [] and N.pending(B, P) == 1
# a real action message wakes at once
tell("STUCK #7: needs a fix", T0 + M); assert sent == ["STUCK #7: needs a fix"], sent
# the same fact from three senders arrives once
tell("WATCHDOG: PARKED #9 has no lane at 10:01", T0 + 2 * M); tell("runner: parked #9 has no lane at 10:07", T0 + 3 * M); tell("[slack>orchestrator ALARM m1a2b3c] parked #9 has no lane", T0 + 4 * M)
assert N.pending(B, P) == 2, N.pending(B, P)       # FYI + ONE parked note
tell("STUCK #7: needs a fix", T0 + 5 * M); assert len(sent) == 1, "an unchanged urgent fact does not wake again"
tell("STUCK #7: needs a fix", T0 + 200 * M); assert len(sent) == 2, "after the window it is news again"
# delta: lists only the changes, first call is a full scan, the next within a day is not
r = N.delta(T0 + 300 * M, B, P, F, 24)
assert not r["full"] and len(r["items"]) == 2 and any("FYI" in i for i in r["items"]), r
r = N.delta(T0 + 301 * M, B, P, F, 24); assert not r["full"] and r["items"] == ["WATCHDOG: PARKED #9 has no lane at 10:01"], r
assert N.pending(B, P) == 1, "board emptied, the queued note stays until flush"
assert N.delta(T0 + 300 * M + 25 * 3600, B, P, F, 24)["full"], "one full scan a day"
assert N.flush(send, now=T0 + 400 * M, path=P, every_min=30, on=True) == 1 and N.pending(B, P) == 0
print("test_4353_delta: ok")

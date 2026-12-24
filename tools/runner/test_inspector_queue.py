#!/usr/bin/env python3
"""#5286 Only the owner types into the inspector's chat window: every role / watchdog message to the inspector goes to a queue it reads.
Run: python3 tools/runner/test_inspector_queue.py"""
import os, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")      # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import term_adapter as TA, inspector_queue as Q

class Window:
    """A fake herdr backend: records what is typed into each window."""
    def __init__(self): self.typed = []
    def call(self, args, timeout=300):
        if args[0] == "send": self.typed.append((args[1], args[2]))
        return 0, ""

runs = Path(tempfile.mkdtemp()); w = Window()
def send(to, text): return TA.gated(("send", to, text), lambda *a, **k: TA.raw(a, w, runs, **k), runs)

# a session started before this change has no reader yet: nothing may be lost, the message is still typed
send("inspector", "[orchestrator>inspector ASK m1] NEEDS OWNER: before the reader")
assert len(w.typed) == 1
Q.read(runs); w.typed.clear()      # the inspector reads its queue once: from here on nothing is typed

ROLE = ["[orchestrator>inspector ASK m2 2026-12-22 19:00 IL] NEEDS OWNER: a or b?", "[watchdog>inspector ALARM m3] step is late",
        "2026-12-22 19:00 IL ALARM (ramp): lanes idle", "HANDOFF NOW: update your state file",
        "[dot>inspector] DOT REQUEST DENIED (#2034): x", "[slack>inspector] SLACK DROP: an instant post was dropped"]
for t in ROLE: assert send("inspector", t)[0] == 0, t
assert w.typed == [], f"a role message was typed into the owner's chat window: {w.typed}"
got = Q.read(runs)
assert len(got) == len(ROLE) and all(t in m for t, m in zip(ROLE, got)), got
assert Q.read(runs) == [], "a message is handed out once"

# the owner's own words, slash commands and other windows are typed as before
send("inspector", "[owner>inspector] what is open?"); send("inspector", "/reload-plugins"); send("orchestrator", "[inspector>orchestrator TASK m4] do it")
assert [t for t, _ in w.typed] == ["inspector", "inspector", "orchestrator"] and Q.read(runs) == []

# the waiter returns as soon as something is queued, and gives up quietly when nothing comes
send("inspector", "[watchdog>inspector ALARM m5] one")
assert len(Q.wait(runs, timeout_s=5, sleep=lambda s: None)) == 1
clock = iter(range(0, 1000, 10))
assert Q.wait(runs, timeout_s=30, sleep=lambda s: None, clock=lambda: next(clock)) == []

# #3613: a read position that cannot be saved (Windows lock) never kills the waiter or loses a line; the line comes again until the save works
send("inspector", "[watchdog>inspector ALARM m8] locked pos")
real_replace, real_sleep = os.replace, __import__("time").sleep
def locked_pos(a, b):
    if str(b).endswith(Q.POS): raise PermissionError(13, "locked")
    return real_replace(a, b)
os.replace = locked_pos; __import__("time").sleep = lambda s: None
try:
    got = Q.wait(runs, timeout_s=5, sleep=lambda s: None); assert len(got) == 1 and "m8" in got[0], got
    idle = Path(tempfile.mkdtemp()); clock = iter(range(0, 1000, 10))
    assert Q.wait(idle, timeout_s=30, sleep=lambda s: None, clock=lambda: next(clock)) == [], "an empty queue with a locked pos file"
finally: os.replace = real_replace; __import__("time").sleep = real_sleep
assert len(Q.read(runs)) == 1 and Q.read(runs) == [], "once the lock goes the position is saved"

# Slack: only the owner's own Slack words are marked as the owner's; the bridge's own lines are queued
import slack_io, slack_bridge as B, runner as R
seen = []; R.hc = lambda *a, **k: (seen.append(a[2]), (0, ""))[1]
slack_io._hc_send("inspector", B.forward_text({"channel": "C1", "ts": "1.2", "text": "hello"}, "owner"))
slack_io._hc_send("inspector", B.forward_text({"channel": "C1", "ts": "1.3", "text": "hi"}, "roy"))
slack_io._hc_send("inspector", "SLACK DROP: x")
assert [Q.owners_words(t) for t in seen] == [True, False, False], seen

# unread for long: one alarm for the whole batch, not one per message
send("inspector", "[watchdog>inspector ALARM m6] one"); send("inspector", "[watchdog>inspector ALARM m7] two")
alarms = []
later = __import__("time").time() + Q.STALE_S + 1
for _ in range(3): Q.tick(runs, lambda text: alarms.append(text) or True, now=later)
assert len(alarms) == 1 and "2 " in alarms[0], alarms

# a deaf inspector (read once, no wait running, queue stale): HANDOFF NOW would only be queued, so refresh restarts it from the last saved handoff
import recover as RC
live = runs / "inspector.md"; live.write_text("handoff", encoding="utf-8")
log = []; state = {"addr": "t:1"}
def hc(*a):
    log.append(a)
    if a[0] == "send": return TA.gated(a, lambda *x, **k: TA.raw(x, w, runs, **k), runs)
    return 0, ""
def start(role): state["addr"] = "t:2"; return 0
def refresh(now):
    clk = [now]
    return RC.refresh("inspector", dict(hc=hc, find=lambda r: {"address": state["addr"], "status": "idle"}, start=start, live_file=live, queue="",
        patterns=RC.DEFAULT_BUSY_PATTERNS, wait_min=10, now=lambda: clk[0], sleep=lambda s: clk.__setitem__(0, clk[0] + s), tell=lambda *a: None,
        log=lambda m: None, state_file=runs / "handoff.json", runs=runs, owner_last=lambda: live.stat().st_mtime + 1))
rc, line = refresh(later)
assert rc == 0 and ("kill", "t:1") in log and not [a for a in log if a[0] == "send"], (rc, line, log)
assert len(Q.read(runs)) == 2, "the queued lines stay for the new session"
# a queue that is read: the usual hand-over (HANDOFF NOW asked), nothing killed without an answer
log.clear(); rc, line = refresh(later)
assert rc != 0 and not [a for a in log if a[0] == "kill"] and [a for a in log if a[0] == "send"], (rc, line, log)
print("ok")

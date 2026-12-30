#!/usr/bin/env python3
"""#5286 Only the owner types into the inspector's chat window: every role / watchdog message to the inspector goes to a queue it reads.
Run: python3 tools/runner/test_inspector_queue.py"""
import os, re, subprocess, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")      # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import term_adapter as TA, inspector_queue as Q, procs

def take(d):
    """read and acknowledge, as the inspector does once it has the lines."""
    got = Q.read(d); Q.ack(got.pos, d); return got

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
take(runs); w.typed.clear()      # the inspector reads its queue once: from here on nothing is typed

ROLE = ["[orchestrator>inspector ASK m2 2026-12-22 19:00 IL] NEEDS OWNER: a or b?", "[watchdog>inspector ALARM m3] step is late",
        "2026-12-22 19:00 IL ALARM (ramp): lanes idle", "HANDOFF NOW: update your state file",
        "[dot>inspector] DOT REQUEST DENIED (#2034): x", "[slack>inspector] SLACK DROP: an instant post was dropped"]
for t in ROLE: assert send("inspector", t)[0] == 0, t
assert w.typed == [], f"a role message was typed into the owner's chat window: {w.typed}"
# #5705: the position is committed in a second step: a reader that dies after `read` loses nothing
got = Q.read(runs)
assert len(got) == len(ROLE) and all(t in m for t, m in zip(ROLE, got)), got
assert Q.read(runs) == got, "not acknowledged: handed out again"
send("inspector", "[watchdog>inspector ALARM m9] after the batch")
Q.ack(got.pos, runs)
assert [t[-15:] for t in take(runs)] == ["after the batch"], "an acknowledgement covers only the batch it was given for"
Q.ack(got.pos, runs)
assert Q.read(runs) == [], "an acknowledged message is not handed out again, also after an old acknowledgement"

# the owner's own words, slash commands and other windows are typed as before
send("inspector", "[owner>inspector] what is open?"); send("inspector", "/reload-plugins"); send("orchestrator", "[inspector>orchestrator TASK m4] do it")
assert [t for t, _ in w.typed] == ["inspector", "inspector", "orchestrator"] and Q.read(runs) == []

# the waiter returns as soon as something is queued, and gives up quietly when nothing comes
send("inspector", "[watchdog>inspector ALARM m5] one")
got = Q.wait(runs, timeout_s=5, sleep=lambda s: None); assert len(got) == 1; Q.ack(got.pos, runs)
clock = iter(range(0, 1000, 10))
assert Q.wait(runs, timeout_s=30, sleep=lambda s: None, clock=lambda: next(clock)) == []

# #3613: a read position that cannot be saved (Windows lock) never kills the reader or loses a line; the line comes again until the save works
send("inspector", "[watchdog>inspector ALARM m8] locked pos")
real_replace, real_sleep = os.replace, time.sleep
def locked_pos(a, b):
    if str(b).endswith(Q.POS): raise PermissionError(13, "locked")
    return real_replace(a, b)
os.replace = locked_pos; time.sleep = lambda s: None
try:
    got = Q.wait(runs, timeout_s=5, sleep=lambda s: None); assert len(got) == 1 and "m8" in got[0], got
    Q.ack(got.pos, runs)
    assert Q.read(runs) == got
finally: os.replace = real_replace; time.sleep = real_sleep
assert len(take(runs)) == 1 and Q.read(runs) == [], "once the lock goes the position is saved"

# #5705: a waiter another reader took over from stops before it reads
send("inspector", "[watchdog>inspector ALARM m10] for the new reader")
def newer(s): (runs / Q.READER).write_text("another waiter", encoding="utf-8")
first = Q.wait(runs, timeout_s=60, sleep=newer)      # the line is there: handed out before anyone took over
Q.ack(first.pos, runs)
def takeover(s): newer(s); send("inspector", "[watchdog>inspector ALARM m11] for the new reader")
old = Q.wait(runs, timeout_s=60, sleep=takeover)
assert old == [] and "another reader" in old.stopped, old.stopped
assert len(take(runs)) == 1

# #6721: the session ends (or a newer waiter starts) between the waiter's check and its read: it hands out nothing
rdir = Path(tempfile.mkdtemp()); (rdir / Q.READER).touch(); real_read, real_ancestors = Q.read, Q._ancestors
for end_it, why in ((lambda gone: gone.append(1), "gone"), (lambda gone: (rdir / Q.READER).write_text("another waiter", encoding="utf-8"), "another reader")):
    gone = []
    def read_late(r=None):
        end_it(gone); assert Q.hold("inspector", "[watchdog>inspector ALARM m16] after the check", rdir)
        return real_read(r)
    Q.read, Q._ancestors = read_late, lambda: lambda: bool(gone)
    try: old = Q.wait(rdir, timeout_s=60, sleep=lambda s: None)
    finally: Q.read, Q._ancestors = real_read, real_ancestors
    assert old == [] and why in old.stopped, (old, old.stopped)
    assert len(take(rdir)) == 1, "the line stays for the new reader"

# #5705: an orphaned waiter (real processes, the command the inspector runs): its parent session ends, it stops and reads nothing
odir = Path(tempfile.mkdtemp()); out = odir / "out.txt"; (odir / Q.READER).touch()
parent = subprocess.Popen([sys.executable, "-c",
    "import subprocess, sys, time\n"
    "c = subprocess.Popen([sys.executable, sys.argv[1], 'wait'], stdout=open(sys.argv[2], 'w'), stderr=subprocess.STDOUT, start_new_session=True)\n"
    "print(c.pid, flush=True); time.sleep(120)\n", str(HERE / "inspector_queue.py"), str(out)],
    stdout=subprocess.PIPE, text=True, encoding="utf-8", env=dict(os.environ, RUNNER_RUNS=str(odir)))
child = int(parent.stdout.readline())
def until(ok, limit=60):
    end = time.time() + limit
    while not ok() and time.time() < end: time.sleep(0.2)
    return ok()
try:
    assert until(lambda: (odir / Q.READER).read_text(encoding="utf-8")), "the waiter claimed the reader"
    parent.kill(); parent.wait()
    assert Q.hold("inspector", "[watchdog>inspector ALARM m12] after the session ended", odir)
    assert until(lambda: not procs.alive(child)), "the orphaned waiter is still running"
finally:
    parent.kill()
    if procs.alive(child): procs.stop(child)
text = out.read_text(encoding="utf-8")
assert "stopped" in text and "m12" not in text, text
assert len(Q.read(odir)) == 1, "the line stays for the new session"

# #5705: the command line: wait hands out, names the acknowledgement, and `wait --ack N` / `ack N` commit it
cdir = Path(tempfile.mkdtemp()); (cdir / Q.READER).touch(); assert Q.hold("inspector", "[watchdog>inspector ALARM m13] cli", cdir)
def cli(*a): return subprocess.run([sys.executable, str(HERE / "inspector_queue.py"), *a], capture_output=True, text=True, encoding="utf-8",
                                   env=dict(os.environ, RUNNER_RUNS=str(cdir)), timeout=60).stdout
o = cli("read"); n = re.search(r"inspector_queue\.py ack (\d+)", o).group(1); assert "m13" in o, o
o = cli("wait"); assert "m13" in o and f"inspector_queue.py wait --ack {n}" in o, o
cli("ack", n); assert "nothing queued" in cli("read")
assert Q.hold("inspector", "[watchdog>inspector ALARM m14] cli", cdir)
n = re.search(r"wait --ack (\d+)", cli("wait")).group(1)
assert Q.hold("inspector", "[watchdog>inspector ALARM m15] cli", cdir)
o = cli("wait", "--ack", n); assert "m15" in o and "m14" not in o, o

# #5705: once a day the watchdog's tick trims the log below the acknowledged position; nothing unread goes
tdir = Path(tempfile.mkdtemp()); (tdir / Q.READER).touch(); now = time.time(); log_file = tdir / Q.LOG
def put(t): assert Q.hold("inspector", t, tdir, now=now)
def tick(at): Q.tick(tdir, lambda text: True, now=at)
put("[watchdog>inspector ALARM a] seen one"); put("[watchdog>inspector ALARM b] seen two"); batch = take(tdir)
put("[watchdog>inspector ALARM c] unread"); held = Q.read(tdir)      # handed out, not yet acknowledged
tick(now)
kept = log_file.read_text(encoding="utf-8")
assert "seen one" not in kept and "seen two" not in kept and "unread" in kept, kept
assert Q.read(tdir) == held, "the unread line is still handed out"
Q.ack(batch.pos, tdir); assert Q.read(tdir) == held, "an acknowledgement from before the trim moves nothing"
Q.ack(held.pos, tdir); assert Q.read(tdir) == [], "one from before the trim still counts"
put("[watchdog>inspector ALARM d] later"); take(tdir)
tick(now + 3600); assert "later" in log_file.read_text(encoding="utf-8"), "not twice a day"
tick(now + 24 * 3600 + 1); assert "later" not in log_file.read_text(encoding="utf-8")
put("[watchdog>inspector ALARM e] after two trims"); assert [t[-15:] for t in take(tdir)] == ["after two trims"] and Q.read(tdir) == []

# #5705: a position past the end of the log (the log came from another machine, the position did not) loses nothing
sdir = Path(tempfile.mkdtemp()); (sdir / Q.READER).touch()
def put2(t): assert Q.hold("inspector", t, sdir, now=now)
def shorter(): (sdir / Q.LOG).write_text("", encoding="utf-8")
for i in range(3): put2(f"[watchdog>inspector ALARM s{i}] old log")
take(sdir); old = int((sdir / Q.POS).read_text(encoding="utf-8"))
shorter(); put2("[watchdog>inspector ALARM s3] unread")
Q.tick(sdir, lambda text: True, now=now)
assert "unread" in (sdir / Q.LOG).read_text(encoding="utf-8") and len(Q.read(sdir)) == 1, "the trim keeps the unread line"
assert len(take(sdir)) == 1 and Q.read(sdir) == [], "ack works"
# the same with the stale position still there at ack and trim time, and with a log that grows past it
for stale_first in (True, False):
    shorter(); (sdir / Q.POS).write_text(str(old), encoding="utf-8"); (sdir / Q.TRIMMED).unlink(missing_ok=True)
    if stale_first:
        (sdir / Q.LOG).write_text('{"ts": 1, "text": "copied"}\n', encoding="utf-8")
        Q.trim(sdir, now); assert "copied" in (sdir / Q.LOG).read_text(encoding="utf-8")
        got = take(sdir); assert got == ["copied"] and Q.read(sdir) == [], got
    else:
        for i in range(6): put2(f"[watchdog>inspector ALARM g{i}] grows")
        assert len(take(sdir)) == 6, "no line below the stale position is skipped"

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
later = time.time() + Q.STALE_S + 1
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
assert len(take(runs)) == 2, "the queued lines stay for the new session"
# a queue that is read: the usual hand-over (HANDOFF NOW asked), nothing killed without an answer
log.clear(); rc, line = refresh(later)
assert rc != 0 and not [a for a in log if a[0] == "kill"] and [a for a in log if a[0] == "send"], (rc, line, log)
print("ok")

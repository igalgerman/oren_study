"""#1216 batched notes to the orchestrator: urgent at once, the rest in one message per interval, config switch.
Run: python3 tools/runner/test_notes.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import notes as N
N.duplicate = lambda *a, **k: False      # #4353: the dedup has its own test (test_4353_delta.py); here the same texts repeat on purpose

T0 = 1_800_000_000; M = 60
def fresh(): return Path(tempfile.mkdtemp()) / "orch_notes.json"
def mk():
    sent = []
    return sent, (lambda t: (sent.append(t), 0)[1])

# urgent kinds go at once
for u in ("OWNER ANSWERED in 'Questions for the owner' (#5): yes", "STUCK #7: no QUESTION", "#9 owner question (P0): x",
          "P0 #3 waits for a lane", "ALARM (usage): 98%", "NEEDS YOU: x is open", "PHONE PUSH (watchdog alarm): x", "DUE REACHED (#241): y"):
    assert N.urgent(u), u
for n in ("NIGHTLY RETRO 2026-11-29: 3 proposal(s)", "TREND: new issue 'x'", "PARKED (watchdog, #282): a", "#4 unparked"):
    assert not N.urgent(n), n

# non-urgent notes wait; urgent goes at once; the interval flush (#3346) moves the non-urgent ones to the board file: NO send, no wake
P = fresh(); sent, send = mk(); B = fresh().with_name("board.txt")
N.note("TREND: a", send, now=T0, path=P, every_min=30, on=True)
N.note("PARKED (watchdog, #282): b", send, now=T0 + 5 * M, path=P, every_min=30, on=True)
assert sent == [], sent
N.note("STUCK #1: bad", send, now=T0 + 6 * M, path=P, every_min=30, on=True)
assert sent == ["STUCK #1: bad"], sent
assert N.flush(send, now=T0 + 20 * M, path=P, every_min=30, on=True, board_file=B) == 0 and len(sent) == 1       # too early
assert N.flush(send, now=T0 + 31 * M, path=P, every_min=30, on=True, board_file=B) == 2
assert len(sent) == 1, sent                                   # #3346: a non-urgent note causes no send
bl = B.read_text(encoding="utf-8"); assert "TREND: a" in bl and "#282 PARKED" in bl, bl
assert N.flush(send, now=T0 + 99 * M, path=P, every_min=30, on=True, board_file=B) == 0 and len(sent) == 1      # empty
# an urgent line that got into the queue anyway is still sent, the rest goes to the board
P = fresh(); sent, send = mk(); B = fresh().with_name("board.txt")
N._save(P, {"first": T0, "items": ["TREND: q", "ALARM: x"]})
assert N.flush(send, now=T0 + 31 * M, path=P, every_min=30, on=True, board_file=B) == 2
assert len(sent) == 1 and "ALARM: x" in sent[0] and "TREND: q" not in sent[0], sent
assert "TREND: q" in B.read_text(encoding="utf-8")
# a failed send of an urgent line keeps it queued; the non-urgent one is on the board already
P = fresh(); B = fresh().with_name("board.txt")
N._save(P, {"first": T0, "items": ["TREND: q", "ALARM: x"]})
assert N.flush(lambda t: 1, now=T0 + 31 * M, path=P, every_min=30, on=True, board_file=B) == 0
assert N._load(P).get("items") == ["ALARM: x"], N._load(P)

# switch off: every note goes at once
P = fresh(); sent, send = mk()
N.note("TREND: a", send, now=T0, path=P, every_min=30, on=False); assert sent == ["TREND: a"]
# #1587: a clean pass line (stuck=0) is batched through the real note(); stuck>0 and uppercase STUCK still go at once
P = fresh(); sent, send = mk()
N.note("pass: started=1 stuck=0 #3:started", send, now=T0, path=P, every_min=30, on=True); assert sent == [], sent
N.note("pass: started=0 stuck=2", send, now=T0, path=P, every_min=30, on=True); assert sent == ["pass: started=0 stuck=2"], sent
N.note("STUCK #7: no QUESTION", send, now=T0, path=P, every_min=30, on=True); assert len(sent) == 2, sent
print("test_notes: ok")

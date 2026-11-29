"""#1213: non-urgent notes to the orchestrator are batched; owner answers, STUCK and P0 go at once. Run: python3 tools/runner/test_notes.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import notes, tomllib

runs = Path(tempfile.mkdtemp(prefix="notes-test-")); sent = []
send = lambda t: (sent.append(t), 0)[1]

# urgent path: at once, queue untouched
for t in ["STUCK #5: why", "#7 unparked: the owner answered (yes)", "P0 #3 site down", "#9 owner question (x): q", "NEEDS YOU: intake-4 is open", "ALARM x", "HANDOFF ALARM: y", "REFRESH FAILED: z"]:
    sent.clear(); assert notes.send(t, send, runs, now=1000) == 0 and sent == [t], t
assert not (runs / "orch_notes.json").exists() or notes.pending(runs) == []

# batch path: collected, nothing sent until the interval passed, then ONE message with all
sent.clear()
assert notes.send("#1 parked: waiting", send, runs, now=1000, every_min=10) == 0
assert notes.send("ROUTE #2: x", send, runs, now=1100, every_min=10) == 0
assert sent == [] and len(notes.pending(runs)) == 2
assert notes.flush(send, runs, now=1000 + 599, every_min=10) is False and sent == []
assert notes.flush(send, runs, now=1000 + 600, every_min=10) is True
assert len(sent) == 1 and "#1 parked" in sent[0] and "ROUTE #2" in sent[0] and notes.pending(runs) == []
assert notes.flush(send, runs, now=5000, every_min=10) is False       # nothing queued: nothing sent
# a failed send keeps the notes
notes.send("#3 parked: w", send, runs, now=6000); assert notes.flush(lambda t: 1, runs, now=7000) is False and len(notes.pending(runs)) == 1
# the next flush interval counts from the last SENT batch, not from the last note
sent.clear(); assert notes.flush(send, runs, now=7000, every_min=10) is True and len(sent) == 1

# config: the interval is a key of config.toml, the threshold of #1213 is 150000
cfg = tomllib.loads((Path(__file__).parent / "config.toml").read_text(encoding="utf-8"))
assert cfg["handoff_context_tokens"] == 150000, cfg["handoff_context_tokens"]
assert int(cfg["orch_notes_batch_min"]) > 0
print("OK notes")

"""#3357: the count of tagged / untagged notes to the inspector and the one alarm a day. Run: python3 tools/runner/test_inspector_notes.py"""
import os, tempfile, json; os.environ["OREN_TEST"] = "1"
from pathlib import Path
import inspector_notes as N

def u(text, ts="2026-12-10T10:00:00Z"): return json.dumps({"type": "user", "timestamp": ts, "message": {"content": text}})
tr = "\n".join([
    u("[orchestrator>inspector ALARM m1a2b3c] NEEDS OWNER: pick x"),
    u("[executor>inspector RESULT m2a2b3c] NEEDS YOU: answer to your ask"),
    u("[executor>inspector RESULT m3a2b3c] done, nothing to do"),
    u("[orchestrator>inspector ALARM m4a2b3c] lane freed"),
    u("[executor>orchestrator RESULT m5a2b3c] not for the inspector"),
    u("hello from the owner"),                                         # the owner's own text is never counted
    json.dumps({"type": "user", "message": {"content": [{"type": "text", "text": "[x>inspector FYI m6a2b3c] status"}]}}),
    "not json",
])
assert N.count(tr) == (2, 3), N.count(tr)
assert N.count(tr, since=__import__("datetime").datetime(2026, 12, 11).timestamp()) == (0, 1)     # old entries are cut; one with no timestamp counts
assert N.line(2, 3) == "inspector notes: 2 tagged, 3 untagged"

# more than 5 untagged in a day: ONE alarm; 5 or fewer none; the next day again
d = Path(tempfile.mkdtemp()); sp = d / "s.json"; sent = []
send = lambda t: (sent.append(t), 0)[1]
many = "\n".join(u(f"[a>inspector FYI m{i}] status {i}") for i in range(6))
now = __import__("datetime").datetime(2026, 12, 10, 12).timestamp()
assert N.night([many], now, sp, send, "2026-12-10") == "inspector notes: 0 tagged, 6 untagged" and len(sent) == 1 and "6 untagged" in sent[0], sent
N.night([many], now, sp, send, "2026-12-10"); assert len(sent) == 1, "one alarm a day"
N.night([many], now, sp, send, "2026-12-11"); assert len(sent) == 2
five = "\n".join(u(f"[a>inspector FYI m{i}] s") for i in range(5))
N.night([five], now, Path(tempfile.mkdtemp()) / "s.json", send, "2026-12-10"); assert len(sent) == 2, "5 untagged: no alarm"
# a failed send is tried again the same day
sp2 = Path(tempfile.mkdtemp()) / "s.json"; sent2 = []
N.night([many], now, sp2, lambda t: 1, "2026-12-10"); N.night([many], now, sp2, lambda t: (sent2.append(t), 0)[1], "2026-12-10"); assert len(sent2) == 1
assert "status 0" not in N.alarm_text(6) and "[" not in N.alarm_text(6), "no note text in the alarm"
print("test_inspector_notes: ok")

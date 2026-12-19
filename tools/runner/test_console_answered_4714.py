"""#4714 the console's needs-you list is the true state at once after an answer: a card answered in chat (GitHub record still queued / answered elsewhere)
leaves the saved list and the count on the next read, not at the next mirror pass. The count = owner_q open + the do-now steps (same fixture).
Run: python3 tools/runner/test_console_answered_4714.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Qqdummyname"
import time
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import runner as R, console_mirror as CM, owner_q as OQ, modcache as MC
import board as B

NOW = 1_800_000_000
iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))
Q = lambda k, text: {"key": k, "text": text, "en": "", "window": "#1", "url": "https://x/" + k, "at": iso(3600), "gates": []}
cards = [Q("a1", "שאלה א"), Q("a2", "שאלה ב"), Q("a3", "שאלה ג")]
st = {"listed": MC.qs_of(cards), "listed_at": NOW}

# nothing answered: all three listed
OQ.answered_elsewhere = lambda k: False; OQ.queued_keys = lambda: set()
assert [q["key"] for q in CM.listed_snapshot(NOW + 5, st)] == ["a1", "a2", "a3"]
# a2 answered by chat-answer, its GitHub record still queued; a3 answered elsewhere: both gone at once
OQ.queued_keys = lambda: {"a2"}; OQ.answered_elsewhere = lambda k: k == "a3"
snap = CM.listed_snapshot(NOW + 5, st)
assert [q["key"] for q in snap] == ["a1"], snap
# the board count = open questions + do-now steps, named in plain words
d = Path(tempfile.mkdtemp()); (d / "inspector_mod.json").write_text("{}", encoding="utf-8")
steps = [{"key": "t1", "kind": "step", "title": "Put the App key on the PC", "at": NOW - 3600}]
MC.write(d / "inspector_mod.json", NOW, 1, [], [cards[0]], todos=MC.todos_of(steps), console_qs=snap)
b = B.build(d, NOW)
tile = {x["key"]: x for x in b["tiles"]}["needs_you"]
assert tile["value"] == len(snap) + len(steps) == 2 and b["owner_q"] == 2, (tile, b["owner_q"])
todo_rows = [r for r in b["owner_qs"] if r.get("todo")]
assert len(todo_rows) == 1 and "Put the App key" in todo_rows[0]["text"], "do-now items are named in words"
print("ok")

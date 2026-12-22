"""#3726 the needs-you tile counts the console's OWN list: the questions the mirror really put on the console (no notes, no held round questions, every console project)
plus the open to-do steps. One fixture with a held question and a note open: tile = the console's rows. Run: python3 tools/runner/test_console_listed.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Qqdummyname"
import contextlib, json, time
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import runner as R, console_mirror as CM, owner_q as OQ, owner_round as ORD, modcache as MC
import board as B

NOW = 1_800_000_000
CONF = {"url": "https://c.test", "push_key": "PK", "read_key": "RK"}
iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))
Q = lambda k, text, **x: {"key": k, "text": text, "en": "", "window": "#1", "url": "https://x/" + k, "at": iso(3600), "gates": [], **x}
BY_REPO = {"o/r": [Q("q1", "שאלה אחת"), Q("held1", "שאלה שמחכה לסבב"), Q("note1", "PR #9 waits for your merge", source="ai-observer-x"), Q("m1", "אישור מיזוג: PR #5")],
           "o/two": [Q("q2", "שאלה בפרויקט אחר", at=iso(7200))]}

LATER, FAIL_LATER = [], False      # #4443 what the console says the owner moved to later
pushed = {}     # what the console (D1) now lists: key -> row
def http(method, url, key, body=None):
    p = url.split("/api/console/")[1].split("?")[0]
    if method == "POST" and p == "question": pushed[body["key"]] = body
    if p == "later": return (200, {"later": LATER}) if not FAIL_LATER else (500, {})
    if p == "questions": return 200, {"questions": [dict(r, answered_at=None) for r in pushed.values()]}
    return 200, {}
CM.http = http; CM.conf = lambda: CONF
OQ.console_projects = lambda c=None: {"main": "o/r", "two": "o/two"}
cur = {"repo": None}
OQ.in_repo = lambda repo: (cur.__setitem__("repo", repo) or contextlib.nullcontext())
OQ.open_list = lambda *a, **k: list(BY_REPO[cur["repo"]])
ORD.held = lambda items, payload, now, project="", repo=None, cfg=None: {"held1"} if repo == "o/r" else set()      # one round question the console must not show yet
CM.close_stale_merge_ok = lambda qs, repo: None
CM.remember_cards = lambda st, qs, repo: None

assert CM.tick(now=NOW, answers=False) is False
assert sorted(pushed) == ["m1", "q1", "q2"], sorted(pushed)      # the held question and the note are NOT on the console; the second project's question is
snap = CM.listed_snapshot(NOW + 60)
assert sorted(q["key"] for q in snap) == ["m1", "q1", "q2"], snap
assert CM.listed_snapshot(NOW + 1201) is None, "an old list is unknown, never a short count"
assert CM.listed_snapshot(NOW, {}) is None, "no pass yet = unknown"

# the board: tile = panel = console rows (3 cards + 2 to-do steps), from the one file the watchdog writes
d = Path(tempfile.mkdtemp()); (d / "inspector_mod.json").write_text("{}", encoding="utf-8")
steps = [{"key": "t1", "kind": "step", "title_he": "x", "title": "צעד", "at": NOW - 86400}, {"key": "t2", "kind": "step", "title": "צעד ישן", "at": NOW - 9 * 86400}]
all_open = [q for r in BY_REPO.values() for q in r]           # what owner_q.open_list sees: 5 (notes and the held question included)
MC.write(d / "inspector_mod.json", NOW, len(all_open), [], all_open, todos=MC.todos_of(steps), console_qs=snap)
b = B.build(d, NOW)
tile = {x["key"]: x for x in b["tiles"]}["needs_you"]
rows = len(pushed) + len(steps)
assert (tile["value"], b["owner_q"], len(b["owner_qs"])) == (rows, rows, rows) == (5, 5, 5), (tile, b["owner_q"])
assert tile["value"] != len(all_open) + len(steps), "the old count (notes and held ones included) is gone"
# no console list = the tile is unknown, not the old owner_q number
MC.write(d / "inspector_mod.json", NOW, len(all_open), [], all_open, todos=MC.todos_of(steps), console_qs=None)
t2 = {x["key"]: x for x in B.build(d, NOW)["tiles"]}["needs_you"]
assert t2["unknown"] and t2["value"] is None, t2

# #4443 a card the owner moved to later (kept on the console) is still mirrored there, but leaves the list the needs-you count is made of; it comes back in the count when taken back
LATER.append({"repo": "o/r", "key": "q1", "until": 8.64e15})
assert CM.tick(now=NOW + 100, answers=False) is False
assert "q1" in pushed, "later is not answered or closed: the card stays on the console"
assert sorted(q["key"] for q in CM.listed_snapshot(NOW + 160)) == ["m1", "q2"], CM.listed_snapshot(NOW + 160)
FAIL_LATER = True        # the console cannot say: the last good list of later keys holds, never a jump in the count
assert CM.tick(now=NOW + 200, answers=False) is False
assert sorted(q["key"] for q in CM.listed_snapshot(NOW + 210)) == ["m1", "q2"]
FAIL_LATER = False; LATER.clear()
assert CM.tick(now=NOW + 300, answers=False) is False
assert sorted(q["key"] for q in CM.listed_snapshot(NOW + 310)) == ["m1", "q1", "q2"], "taken back (or due): counted again"
# the to-do steps: an open step moved to later is not in the saved open list
import owner_todo as T
items = [{"key": "t1", "kind": "step", "title_he": "א", "created_at": 1000, "status": "open"}, {"key": "t2", "kind": "step", "title_he": "ב", "created_at": 2000, "status": "open", "later_until": (NOW + 3600) * 1000},
         {"key": "t3", "kind": "step", "title_he": "ג", "created_at": 3000, "status": "open", "later_until": (NOW - 5) * 1000}]
assert [i["key"] for i in T._open_of(items, NOW)] == ["t1", "t3"], "t2 is later; t3's due time passed so it counts again"
print("ok: console_listed")

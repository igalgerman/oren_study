"""#3726 the needs-you tile counts the console's OWN list: the questions the mirror really put on the console (no notes, no held round questions, every console project)
plus the open to-do steps. One fixture with a held question and a note open: tile = the console's rows. Run: python3 tools/runner/test_console_listed.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Qqdummyname"
import contextlib, json
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import runner as R, console_mirror as CM, owner_q as OQ, owner_round as ORD, modcache as MC
import board as B

NOW = 1_800_000_000
CONF = {"url": "https://c.test", "push_key": "PK", "read_key": "RK"}
iso = lambda s: __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime(NOW - s))
Q = lambda k, text, **x: {"key": k, "text": text, "en": "", "window": "#1", "url": "https://x/" + k, "at": iso(3600), "gates": [], **x}
BY_REPO = {"o/r": [Q("q1", "שאלה אחת"), Q("held1", "שאלה שמחכה לסבב"), Q("note1", "PR #9 waits for your merge", source="ai-observer-x"), Q("m1", "אישור מיזוג: PR #5")],
           "o/two": [Q("q2", "שאלה בפרויקט אחר", at=iso(7200))]}

pushed = {}     # what the console (D1) now lists: key -> row
def http(method, url, key, body=None):
    p = url.split("/api/console/")[1].split("?")[0]
    if method == "POST" and p == "question": pushed[body["key"]] = body
    if p == "questions": return 200, {"questions": [dict(r, answered_at=None) for r in pushed.values()]}
    return 200, {}
CM.http = http; CM.conf = lambda: CONF
OQ.console_projects = lambda c=None: {"main": "o/r", "two": "o/two"}
OQ.in_repo = lambda repo: contextlib.nullcontext()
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
print("ok: console_listed")

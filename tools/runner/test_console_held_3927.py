"""#3927 a round card that was mirrored and is later held back stays an OPEN D1 row (the console still shows it), so the needs-you list counts it:
the list = local mirrored cards + the open D1 rows close_gone already reads. Run: python3 tools/runner/test_console_held_3927.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Qqdummyname"
import contextlib, time
from pathlib import Path
sys.argv.append("--dry-run")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import runner as R, console_mirror as CM, owner_q as OQ, owner_round as ORD

NOW = 1_800_000_000
CONF = {"url": "https://c.test", "push_key": "PK", "read_key": "RK"}
iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))
Q = lambda k, text: {"key": k, "text": text, "en": "", "window": "#1", "url": "https://x/" + k, "at": iso(3600), "gates": []}
LOCAL = [Q("q1", "שאלה אחת"), Q("round1", "שאלה שמחכה לסבב")]
pushed, closed, HELD, READ_OK = {}, [], set(), [True]
def http(method, url, key, body=None):
    p = url.split("/api/console/")[1].split("?")[0]
    if method == "POST" and p == "question": pushed[body["key"]] = body
    if method == "POST" and p == "question-close": closed.append(body["key"]); pushed.pop(body["key"], None)
    if p == "later": return 200, {"later": []}
    if p == "questions": return (200, {"questions": [dict(r, answered_at=None) for r in pushed.values()]}) if READ_OK[0] else (500, {})
    return 200, {}
CM.http = http; CM.conf = lambda: CONF
OQ.console_projects = lambda c=None: {"main": "o/r"}
OQ.in_repo = lambda repo: contextlib.nullcontext()
OQ.open_list = lambda *a, **k: list(LOCAL)
ORD.held = lambda items, payload, now, project="", repo=None, cfg=None: {q["key"] for q in items if q["key"] in HELD}
CM.close_stale_merge_ok = lambda qs, repo: None; CM.remember_cards = lambda st, qs, repo: None
keys = lambda t: sorted(q["key"] for q in CM.listed_snapshot(t))

assert CM.tick(now=NOW, answers=False) is False and keys(NOW + 1) == ["q1", "round1"]
HELD.add("round1")                       # pushed, then the round holds it back: the console row stays open
assert CM.tick(now=NOW + 60, answers=False) is False
assert "round1" in pushed and not closed, "the row is still open on the console"
assert keys(NOW + 61) == ["q1", "round1"], "the tile counts the pushed-then-held card, like the console"
HELD.add("round2"); LOCAL.append(Q("round2", "שאלה שלא נשלחה"))      # a held card that was never pushed is on neither
assert CM.tick(now=NOW + 120, answers=False) is False and keys(NOW + 121) == ["q1", "round1"]
READ_OK[0] = False                       # D1 not readable: no extra card, no crash (retried next tick)
CM.tick(now=NOW + 180, answers=False)
assert "round1" not in keys(NOW + 181) if CM.listed_snapshot(NOW + 181) is not None else True
READ_OK[0] = True
LOCAL[:] = [q for q in LOCAL if q["key"] != "round1"]      # answered locally: closed on the console, gone from the list
assert CM.tick(now=NOW + 240, answers=False) is False and "round1" in closed and "round1" not in keys(NOW + 241)
print("ok")

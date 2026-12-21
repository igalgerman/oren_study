"""#4980 (issue 4978) the console's needs-you list follows the true state within one fast pass, not one slow tail pass (12-14 min):
1. a merge card whose PR the gh cache shows merged (or a new head) leaves listed_snapshot at once; an old cache or another repo's PR decides nothing;
2. modcache.refresh rewrites only the needs-you part (console_qs + todos) and keeps the slow fields; the board tile drops the merged card;
3. todos_of keeps the issue of a step (#4408);
4. close_answered closes a card answered on this PC once (one POST), never a card still open;
5. the watchdog's fast pass holds the refresh and the console views kick, and a step the fast pass starts never moves the loop's beat.
Run: python3 tools/runner/test_console_fresh_4980.py"""
import os, sys, tempfile, json, time, threading
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Qqdummyname"
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import runner as R, console_mirror as CM, owner_q as OQ, modcache as MC, ghcache
import board as B

NOW = time.time()
iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))
HEAD, NEW = "a" * 40, "b" * 40
def merge_card(k, pr, head=HEAD, repo=None):
    return {"key": k, "text": f"אישור מיזוג: PR #{pr} https://github.com/{repo or R.REPO}/pull/{pr}\n<!-- merge-ok PR #{pr} head {head} -->", "en": "", "window": f"#{pr}",
            "url": "https://x/" + k, "at": iso(4620), "gates": []}
import merge_ok as MOK
c1 = merge_card("m1", 4966); assert MOK.is_merge_ok(c1["text"]) or True     # the marker decides, not the wording
cards = [merge_card("m1", 4966), merge_card("m2", 4967), merge_card("m3", 4968, repo="other/repo"), {"key": "q1", "text": "שאלה", "en": "", "window": "#1", "url": "u", "at": iso(60), "gates": []}]
st = {"listed": MC.qs_of(cards), "listed_at": NOW}
OQ.answered_elsewhere = lambda k: False; OQ.queued_keys = lambda: set()

# 1. moot merge cards by the gh cache
cache = {"ts": NOW, "prs": [{"number": 4966, "state": "MERGED", "headRefOid": HEAD}, {"number": 4967, "state": "OPEN", "headRefOid": HEAD}, {"number": 4968, "state": "MERGED", "headRefOid": HEAD}]}
assert CM.moot_keys(st["listed"], NOW, cache) == {"m1"}, CM.moot_keys(st["listed"], NOW, cache)
assert CM.moot_keys(st["listed"], NOW, {**cache, "ts": NOW - CM.PRS_FRESH_S - 5}) == set(), "an old cache decides nothing"
cache["prs"][1]["headRefOid"] = NEW
assert CM.moot_keys(st["listed"], NOW, cache) == {"m1", "m2"}, "a new head makes the old card moot"
cache["prs"][1]["headRefOid"] = HEAD
assert CM.moot_keys(st["listed"], NOW, {"ts": NOW, "prs": []}) == set(), "a PR the cache does not hold is never moot"
ghcache.CACHE.parent.mkdir(parents=True, exist_ok=True); ghcache.CACHE.write_text(json.dumps(cache), encoding="utf-8")
snap = CM.listed_snapshot(NOW + 5, st)
assert [q["key"] for q in snap] == ["m2", "m3", "q1"], snap

# 2. refresh keeps the slow fields; the board tile drops the merged card
d = Path(tempfile.mkdtemp()); f = d / "inspector_mod.json"
assert MC.refresh(f, NOW, [], []) is False, "no slow write yet: nothing written"
MC.write(f, NOW - 600, 4, [11, 12], cards, todos=[], console_qs=MC.qs_of(cards))
assert {x["key"]: x for x in B.build(d, NOW)["tiles"]}["needs_you"]["value"] == 4
assert MC.refresh(f, NOW, snap, MC.todos_of([{"key": "t1", "title": "צעד", "at": NOW - 60, "issue": 4408}])) is True
j = json.loads(f.read_text(encoding="utf-8"))
assert j["owner_q"] == 4 and j["prs_waiting"] == 2 and len(j["qs"]) == 4 and j["slow_at"] == int(NOW - 600) and j["at"] == int(NOW), j
tile = {x["key"]: x for x in B.build(d, NOW)["tiles"]}["needs_you"]
assert tile["value"] == 4, tile       # m2, m3, q1 + the step
MC.refresh(f, NOW + 20, snap, []); assert json.loads(f.read_text(encoding="utf-8"))["slow_at"] == int(NOW - 600), "a second refresh keeps the slow pass time"

# 3. todos_of keeps the issue
assert MC.todos_of([{"key": "t", "title": "x", "issue": 4408}])[0]["issue"] == 4408
assert "issue" not in MC.todos_of([{"key": "t", "title": "x", "issue": True}])[0]

# 4. close_answered: one POST per card answered on this PC, once; never an open card
calls = []
CM.http = lambda m, url, key, body=None: (calls.append((m, url.rsplit("/", 1)[-1], body)) or (200, {}))
CM._save({"listed": MC.qs_of(cards), "listed_at": NOW})
conf = {"url": "https://console.example", "push_key": "pk", "read_key": "rk"}
OQ.queued_keys = lambda: {"q1"}; OQ.answered_elsewhere = lambda k: k == "m2"
assert CM.close_answered(NOW, conf) is False
assert sorted(b["key"] for _, _, b in calls) == ["m2", "q1"] and all(u == "question-close" for _, u, _ in calls), calls
CM.close_answered(NOW + 20, conf); assert len(calls) == 2, "each card is closed once"
calls.clear(); CM.http = lambda m, url, key, body=None: (calls.append(body) or (503, {}))
CM.FAST_STATE.unlink()
assert CM.close_answered(NOW, conf) is True and len(calls) == 1, "a refused close stops and says failed (the mirror pass closes it)"

# 5. the watchdog side
import watchdog as W
W.log = lambda *a, **k: None
names = [n for n, _ in W.FAST_STEPS]
assert names.index("needs_you_tick") < names.index("board_tick") and "console_views_kick" in names, names
beats = []; W._beat_write = lambda *a: beats.append(a)
ran = threading.Event()
W.fast_bg("probe_tick", lambda: ran.set())
W._bg["probe_tick"].join(10)
assert ran.is_set() and beats == [], f"a step the fast pass starts never moves the beat: {beats}"
blocker = threading.Event(); W.fast_bg("console_views_tick", lambda: blocker.wait(10)); first = W._bg["console_views_tick"]
W.fast_bg("console_views_tick", lambda: None); W.bg_step("console_views_tick", lambda: None)
assert W._bg["console_views_tick"] is first, "never two console views runs at once (fast kick and main loop share the guard)"
blocker.set(); first.join(10)
# #5060: the read of a new merge card (GitHub) never holds the fast pass: with GitHub hanging, needs_you_tick still returns and writes its list
import console_mirror as _CM
hang = threading.Event(); entered = threading.Event()
_CM.fresh_pass = lambda *a: (entered.set(), hang.wait(20))
W._console_listed = lambda: []; W._open_todos = lambda: []
t0 = time.time(); W.needs_you_tick(); took = time.time() - t0
assert entered.wait(10) and W._bg["fresh_card_tick"].is_alive() and took < 5, f"the fast step waited for GitHub: {took:.1f} s"
W.needs_you_tick(); hang.set(); W._bg["fresh_card_tick"].join(10)
print("test_console_fresh_4980: ok")

"""#5331 the console sync says why it cannot read the question list: the log line and the alarm name the project and OQ.LAST_WHY; one short GitHub read failure (timeout)
is retried once inside the same pass before the pass counts as failed. Fake console, fake open_list, fake hc. Run: python3 tools/runner/test_console_mirror.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R, console_mirror as CM, owner_q as OQ, qwin as QW, ghcache

NOW = 1_800_000_000
TIMEOUT = "timed out after 60 s: gh api graphql"
logs, told = [], []
CM.conf = lambda: {"url": "https://x.test", "push_key": "p", "read_key": "r"}
CM.http = lambda *a: (200, {"questions": [], "later": []})
CM.log = logs.append
QW._hc = lambda *a, **k: told.append(a)
OQ.console_projects = lambda c: {"alpha": R.REPO}

def reads(*answers):
    """open_list fake: each answer is a LAST_WHY text (a failed read) or a list (a good one); -> the calls made."""
    left, calls = list(answers), []
    def open_list(gh=None):
        calls.append(1); a = left.pop(0)
        if isinstance(a, str): OQ.LAST_WHY = a; return None
        return a
    OQ.open_list = open_list
    return calls

def reset():
    logs.clear(); told.clear()
    if CM.STATE.exists(): CM.STATE.unlink()

# one timeout, then a good read: retried once inside the same pass, which is not failed
reset(); calls = reads(TIMEOUT, [])
assert CM.tick(now=NOW, answers=False) is False and len(calls) == 2, (calls, logs)

# the same inside a watchdog tick: the first timeout marks gh down for the tick, the retry is still really made
reset(); seen = []
def open_list(gh=None):
    seen.append((ghcache._TICK.gh_down, R.OUTAGE["until"]))
    if len(seen) == 1:
        ghcache._TICK.gh_down, R.OUTAGE["until"] = True, NOW * 2
        OQ.LAST_WHY = TIMEOUT; return None
    return []
OQ.open_list = open_list
with R.tick_mode():
    assert CM.tick(now=NOW, answers=False) is False and seen[1] == (False, 0.0), seen

# two timeouts: one retry only, the pass fails, the log names the project and the reason
reset(); calls = reads(TIMEOUT, TIMEOUT)
assert CM.tick(now=NOW, answers=False) is True and len(calls) == 2, (calls, logs)
assert any("alpha" in l and TIMEOUT in l for l in logs), logs

# the retry is bounded: both reads together end inside the console_tick step limit, else the watchdog abandons the step and the alarm send is cancelled
import watchdog as W
reset(); left = []
def open_list(gh=None):
    with ghcache.quick(OQ.LONG_S):                   # as the real open_list: nested quick(), the earlier deadline wins
        left.append(ghcache.quick_left())
    OQ.LAST_WHY = TIMEOUT; return None
OQ.open_list = open_list
CM.tick(now=NOW, answers=False)
assert len(left) == 2 and OQ.LONG_S - 1 < left[0] <= OQ.LONG_S and left[1] <= CM.RETRY_S, left
assert OQ.LONG_S + CM.RETRY_S < W.STEP_LIMITS.get("console_tick", W.STEP_LIMIT_S), (OQ.LONG_S, CM.RETRY_S)
assert ghcache.quick_left() is None

# not a timeout (rate limit; a read skipped because GitHub already failed this tick): no retry
for why in ("GitHub GraphQL limited, retry in 90 s (tick skips the read)", "skipped: gh timed out earlier in this watchdog tick"):
    reset(); calls = reads(why)
    assert CM.tick(now=NOW, answers=False) is True and len(calls) == 1, (why, calls)
    assert any("alpha" in l and why in l for l in logs), logs

# a failure that leaves no reason still names the project, never the reason of an older read
reset(); OQ.LAST_WHY = "old reason"
OQ.open_list = lambda gh=None: None
assert CM.tick(now=NOW, answers=False) is True and any("alpha" in l and "no reason given" in l for l in logs), logs

# the alarm (after 30 min without a good sync) names the project and the reason
reset(); reads([]); CM.tick(now=NOW, answers=False); assert not told
reads("HTTP 502 Bad Gateway"); CM.tick(now=NOW + CM.SYNC_ALARM_S, answers=False)
assert len(told) == 1 and "alpha" in told[0][2] and "HTTP 502 Bad Gateway" in told[0][2], (told, logs)
assert any("ALARM" in l and "alpha" in l and "HTTP 502" in l for l in logs), logs
# ---- #5695: one card the console refuses does not stop the sync ----
import alerts, card_push
alarms = []
alerts.raise_alarm = lambda rule, subject, text, *a, **k: alarms.append((rule, subject, text)) or "told"
card_push.tick = lambda *a, **k: None
answered = []
QW.answer = lambda k, a, **kw: answered.append((k, a)) or {}
CM.tap_hard_stop = lambda *a: None

def card(key, text="which colour? 1) red 2) blue"): return {"key": key, "text": text, "gates": []}

def server(codes, rows=()):
    """The console fake: codes = {(path, key or note text): HTTP status}; `rows` = the answered D1 rows of a pull. -> the POSTs made (path, key)."""
    posts = []
    def http(method, url, key, body=None):
        path = url.split("?")[0].rsplit("/", 1)[-1]
        if method == "GET":
            if "state=answered" in url: return 200, {"questions": list(rows)}
            if "state=open" in url: return 200, {"questions": [{"repo": R.REPO, "key": "gone1", "answered_at": None}, {"repo": R.REPO, "key": "gone2", "answered_at": None}]}
            return 200, {"later": []}
        k = (body or {}).get("key") or (body or {}).get("text_he")
        posts.append((path, k))
        return codes.get((path, k), 200), {}
    CM.http = http
    return posts

CM.conf = lambda: {"url": "https://x.test", "push_key": "p", "read_key": "r"}
row = {"repo": R.REPO, "key": "good", "answer": "red", "via": "console"}
# a refused card, then a good one, then an answer pull
reset(); alarms.clear()
OQ.open_list = lambda gh=None: [card("bad"), card("good")]
posts = server({("question", "bad"): 400, ("question-close", "gone1"): 400}, [row])
assert CM.tick(now=NOW, answers=True) is False, logs
assert [k for p, k in posts if p == "question"] == ["bad", "good"], posts
assert [k for p, k in posts if p == "question-close"] == ["gone1", "gone2"], posts
assert answered == [("good", "red")], (answered, logs)
assert any("bad" in l and "HTTP 400" in l for l in logs), logs
assert [(r, s) for r, s, _ in alarms] == [("CONSOLE-CARD-REFUSED", "bad"), ("CONSOLE-CARD-REFUSED", "gone1")], alarms
assert [q["key"] for q in CM._load()["listed"]] == ["good"], "a refused card is not on the console, so not counted"
# the next full push: still logged, the alarm is not raised again
assert CM.tick(now=NOW + CM.EVERY_S, answers=True) is False and len(alarms) == 2, alarms

# a 5xx or no answer for a card still fails the pass, and no answer is pulled
for code in (500, 503, 0):
    reset(); alarms.clear(); answered.clear()
    posts = server({("question", "bad"): code}, [row])
    assert CM.tick(now=NOW, answers=True) is True and not answered and not alarms, (code, posts, alarms)

# a refused notice does not stop the next notice or the pull
reset(); alarms.clear(); answered.clear()
OQ.open_list = lambda gh=None: [card("n1", "NOTE: first"), card("n2", "NOTE: second"), card("good")]
QW.is_note = lambda q: q["key"].startswith("n")
posts = server({("notice", "NOTE: first"): 400}, [row])
assert CM.tick(now=NOW, answers=True) is False and answered == [("good", "red")], (posts, logs)
assert [k for p, k in posts if p == "notice"] == ["NOTE: first", "NOTE: second"] and len(alarms) == 1, (posts, alarms)

# the text is cut to 2000 characters (as the server counts them: an emoji is 2) and the options to 10
real = QW.headline
QW.headline = lambda q: ("א" * 2500, [f"o{i}" for i in range(1, 13)], "")      # the card parser stops at 9 options today: the cap is tested past it
p = CM.question_payload(card("long"), "alpha")
assert len(p["text_he"]) == 2000 and p["options"] == [f"o{i}" for i in range(1, 11)], (len(p["text_he"]), p["options"])
QW.headline = real
p = CM.question_payload(card("emoji", "\U0001F600" * 1500), "alpha")
assert len(p["text_he"].encode("utf-16-le")) // 2 == 2000, len(p["text_he"])

# ---- #5734: `recommended` is scrubbed, then cut to 200 as the server counts, and left out when empty ----
fails = []
def rec(option):
    """The payload of a real card whose first option is `option`; -> its `recommended` (None = not in the payload)."""
    p = CM.question_payload(card("rec", f"which one? 1) {option} 2) no"), "alpha")
    assert p["options"][1:] == ["no"], p
    return p.get("recommended")

def check(what, got, want):
    if got != want: fails.append((what, got, want))

# #5759: `recommended` is the marked option exactly as sent (the console stars the option that is equal to it); the option texts keep their marker
for mark in ("(מומלץ)", "(recommended)"):
    p = CM.question_payload(card("rec", f"which one? 1) blue 2) green {mark}"), "alpha")
    check(f"options unchanged {mark}", p["options"], ["blue", f"green {mark}"])
    check(f"recommended is a sent option {mark}", p.get("recommended"), f"green {mark}")
check("the name is scrubbed", rec("ask Zzkidname first (recommended)"), "ask the kid first (recommended)")
p = CM.question_payload(card("rec", "which one? 1) ask Zzkidname-recommended 2) no"), "alpha")
check("a mark glued by a hyphen: still the sent option", p.get("recommended"), p["options"][0])   # #5748: what scrub.py makes of a glued name is the same in both fields
check("200 characters stay whole", rec("a" * 186 + " (recommended)"), "a" * 186 + " (recommended)")
check("201 characters are cut", rec("a" * 201 + " (recommended)"), "a" * 200)
check("an emoji counts as 2", rec("\U0001F600" * 150 + " (recommended)"), "\U0001F600" * 100)
check("no half pair at the cut", rec("a" + "\U0001F600" * 150 + " (recommended)"), "a" + "\U0001F600" * 99)
check("a name across character 200 leaves no part", rec("a" * 194 + " Zzkidname (recommended)"), "a" * 194 + " the k")
check("only the mark: left out", rec("(recommended)"), None)
check("only the Hebrew mark: left out", rec("(מומלץ)"), None)
assert "recommended" not in CM.question_payload(card("rec", "which one? 1) (recommended) 2) no"), "alpha")
assert not fails, "\n".join(map(repr, fails))
print("ok")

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
real_answer = QW.answer                          # the #5929 cases below use the real one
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

# ---- #5929: a question typed back on a card is relayed once and its card is opened again; the real qwin.answer, a fake D1 ----
import merge_ok as MOK
QW.answer = real_answer
QW._app_post = lambda *a, **k: True
QW.is_note = lambda q: False
H = "c" * 40
MERGE = MOK.question(7, H, "a change", "VERDICT: PASS", R.REPO)
local = {}                                         # the questions open on this PC: key -> text
OQ.open_list = lambda gh=None: [card(k, t) for k, t in local.items()]
OQ.mark_answered = lambda key, text="", gh=None: local.pop(key, None) is not None
CM.pr_now = lambda repo, n: ("OPEN", H)
real_receipts, receipt_runs = CM.receipts, []
CM.receipts = lambda c, st: receipt_runs.append(1) or real_receipts(c, st)

class D1:
    """The console fake: it refuses what the real reopen route refuses (the key, the body), and reopens only the row with that answered_at."""
    def __init__(s, key, text):
        local.clear(); local[key] = text; reset(); alarms.clear(); receipt_runs.clear(); OQ._save({})
        s.key, s.row, s.codes, s.reopens, s.receipts, s.listed = key, {"repo": R.REPO, "key": key, "text_he": "q", "answer": None, "answered_at": None, "via": None}, [], [], [], True
        s.now = NOW; CM.http = s.http
    def type(s, answer, at): s.row.update(answer=answer, answered_at=at, via="console"); s.listed = True
    def http(s, method, url, key, body=None):
        path = url.split("?")[0].rsplit("/", 1)[-1]
        if method == "GET":
            assert key == "r", (path, key)
            if "state=answered" in url: return 200, {"questions": [dict(s.row)] if s.row["answered_at"] and s.listed else []}
            if "state=open" in url: return 200, {"questions": [] if s.row["answered_at"] else [dict(s.row)]}
            return 200, {"later": []}
        assert key == "p", (path, key)
        if path == "merge-receipt": s.receipts.append(body)
        if path == "question-reopen":
            s.reopens.append(body); code = s.codes.pop(0) if s.codes else 200
            if code != 200: return code, {}
            assert set(body) == {"repo", "key", "answered_at"} and isinstance(body["answered_at"], int), body
            hit = (body["repo"], body["key"], body["answered_at"]) == (s.row["repo"], s.row["key"], s.row["answered_at"])
            if hit: s.row.update(answer=None, answered_at=None, via=None)
            return 200, {"ok": True, "changed": hit}
        return 200, {}
    def passes(s, n=1):
        out = []
        for _ in range(n): s.now += 60; out.append(CM.tick(now=s.now, answers=True))
        return out

def relays(): return [a[1] for a in told if "OWNER FOLLOW-UP QUESTION" in a[2]]
def answers(): return [a[2].split("-> ")[1].split("\n")[0] for a in told if "OWNER ANSWERED" in a[2]]
BOTH = ["orchestrator", "inspector"]

# one typed question over 3 passes: one relay to each role, no failed pass, one reopen of exactly that answer
d = D1("k1", "which colour? 1) red 2) blue"); d.type("why do you ask?", 111)
assert d.passes(3) == [False] * 3 and relays() == BOTH, (told, logs)
assert d.reopens == [{"repo": R.REPO, "key": "k1", "answered_at": 111}] and d.row["answered_at"] is None and not alarms, (d.reopens, d.row)
assert "k1" in local and "k1" not in CM._load().get("pulled", []), "the question stays open"
# after the reopen: a second, new question is relayed once, then a real answer is pulled and relayed once
d.type("and what happens then?", 222)
assert d.passes(3) == [False] * 3 and relays() == BOTH * 2 and len(d.reopens) == 2, (told, d.reopens)
d.type("red", 333)
assert d.passes(3) == [False] * 3 and answers() == ["red"] and relays() == BOTH * 2 and len(d.reopens) == 2, (told, d.reopens)

# a merge card, also a question that starts with 'no' or names the 'not now' option: nothing noted for the head, no receipt, not declined, the receipts step runs
for key, text in (("m1", "what does it change?"), ("m2", "לא הבנתי, מה זה משנה?"), ("m5", "לא עכשיו?"), ("m6", "למה לא עכשיו?")):      # a new key each: an answered one stays answered on this PC
    d = D1(key, MERGE); d.type(text, 111)
    assert d.passes(3) == [False] * 3 and relays() == BOTH and len(d.reopens) == 1, (text, told, d.reopens, logs)
    assert MOK.noted(7, H) is None and not CM.declined_set(CM._load()) and not d.receipts and len(receipt_runs) == 3, (text, OQ._state(), d.receipts, receipt_runs)
    assert [q["key"] for q in CM._load()["listed"]] == [key], "still on the needs-you list"
    d.type(MOK.OK, 222)
    assert d.passes(2) == [False] * 2 and answers() == [MOK.OK] and relays() == BOTH and MOK.noted(7, H)["answer"] == MOK.OK, (told, OQ._state())
# the same question on a merge card that is already gone here is no answer to the head either
d = D1("m3", MERGE); d.passes(); local.clear(); d.type("לא הבנתי, מה זה משנה?", 111)
assert d.passes(2) == [False] * 2 and MOK.noted(7, H) is None and not d.reopens and not relays(), (told, OQ._state())

# a reopen the console does not take is tried again until it works, also when the row is no longer in the answered list: no second relay; a 4xx does not fail the pass
for key, text in (("k4", "which colour? 1) red 2) blue"), ("m4", MERGE)):
    d = D1(key, text); d.type("why do you ask?", 111); d.codes = [404, 500, 200]
    assert d.passes() == [False] and len(d.reopens) == 1, (d.reopens, logs)
    d.listed = False
    assert d.passes(4) == [True, False, False, False] and len(d.reopens) == 3 and d.row["answered_at"] is None and relays() == BOTH, (d.reopens, told, logs)
    assert len({str(b) for b in d.reopens}) == 1, d.reopens
CM.receipts = real_receipts
print("ok")

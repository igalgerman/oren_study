"""#3737 owner question cards in good Hebrew with every field. Run: python3 tools/runner/test_owner_card.py
Acceptance, each with its proof below:
 1. a card has title (<= 60), what is asked, recommendation, why, yes, no, why it needs him; `owner_q.py ask` refuses a missing field or a mostly-Latin text, the alarm goes to the orchestrator
 2. the card shows them in that order (owner_card.lines_he here; the page and the chat card draw the same order: tools/console/tests, the 'card order' checks)
 3. one tap with a Google session answers, the card says 'נשלח' with the time, no key prompt (tools/console/tests/console.test.js + this file's source scan)
 4. a merge card says in plain Hebrew what the change does, not the PR title (fixture below)"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import contextlib, io, json, re, sys
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
import runner as R, owner_q as OQ, owner_why as OW, owner_card as OC, console_mirror as CM, merge_ok as M

class FakeGH:
    def __init__(self): self.issues, self.calls = {}, []
    def __call__(self, *a, **kw):
        self.calls.append(a)
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": n, "title": i["title"]} for n, i in self.issues.items()])
        if a[:2] == ("issue", "create"):
            n = 900 + len(self.issues); self.issues[n] = {"title": a[a.index("--title") + 1], "comments": []}; return 0, f"https://github.com/x/y/issues/{n}\n"
        if a[:2] == ("issue", "pin"): return 0, ""
        if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": self.issues[int(a[2])]["comments"]})
        if a[:2] == ("api", "graphql"):
            n = int(next(x for x in a if x.startswith("n=")).split("=")[1]); cs = self.issues[n]["comments"]
            return 0, json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": False, "endCursor": "0"}, "nodes": cs}}}}})
        if a[:2] == ("issue", "comment"):
            cs = self.issues[int(a[2])]["comments"]; cs.append({"body": a[a.index("--body") + 1], "url": f"https://github.com/x/y/issues/{a[2]}#c{len(cs)}", "reactionGroups": []})
            return 0, cs[-1]["url"] + "\n"
        return 0, ""
tmp = Path(TMP)
OQ.STATE = tmp / "owner_q.json"; OQ.CACHE = tmp / "owner_q_comments.json"; OQ.CACHE_TTL = 0; OQ.READ_SLEEP = lambda s: None
g = FakeGH(); OQ.GH = g
OQ._issue_title = lambda n: ""
alarms, nd = [], []
_real_alarm = OQ.card_alarm
OQ.card_alarm = lambda msg, window="": alarms.append(msg)      # the alarm goes to the orchestrator (alerts rule), never to the owner: proven below
class _Buf(io.StringIO):
    def reconfigure(self, **k): pass
def run(argv):
    out, err = _Buf(), _Buf()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = OQ.main(argv)
    return rc, out.getvalue() + err.getvalue()

Q = "לשלם 20 דולר על שירות הקול החדש?"
GOOD = ["--title", "תשלום על שירות הקול", "--reco", "כן, לשלם", "--why", "בלי זה הילד לא ישמע את המשימות החדשות", "--yes", "השירות נפתח והמשימות נשמעות עוד היום",
        "--no", "הקול נשאר כמו היום והמשימות החדשות שקטות", "--keep", "money"]
def without(flag):
    a = list(GOOD); i = a.index(flag); del a[i:i + 2]; return a

# ---- 1) the pure rules ----
f = {"title": "תשלום על שירות הקול", "asked": Q, "reco": "כן, לשלם", "why": "בלי זה אין קול", "yes": "השירות נפתח", "no": "הקול נשאר", "why_you": "כסף"}
assert OC.problems(f) == [], OC.problems(f)
for k in f:
    assert OC.problems({**f, k: ""}) == [f"missing {k}"], (k, OC.problems({**f, k: ""}))
assert OC.problems({**f, "title": "א" * 61}) == ["title too long (61 > 60)"] and OC.problems({**f, "title": "א" * 60}) == []
assert OC.problems({**f, "yes": "א" * 161}) == ["yes too long (161 > 160)"]
assert OC.problems({**f, "reco": "Yes, pay for the voice service"}) == ["reco is not Hebrew"], "an English text is refused"
assert OC.problems({**f, "asked": "Pay for it? כן"}) == ["asked is not Hebrew"], "mostly Latin letters is refused even with one Hebrew word"
assert OC.problems({**f, "asked": "לאשר את PR #5 של הקונסולה?"}) == [], "a Hebrew text with a PR number is fine"
assert OC.problems({**f, "no": "123 456"}) == ["no is not Hebrew"], "no Hebrew letters at all"
assert OC.split_flags(["ask", "#5", "q", "--title", "t", "--yes", "y", "--no", "n", "--reco", "r", "--why-you", "w", "--keep", "money"]) == (["ask", "#5", "q", "--keep", "money"], {"title": "t", "yes": "y", "no": "n", "reco": "r", "why_you": "w"})

# ---- 1) the CLI: a card that misses a field or is not Hebrew is refused, nothing is posted, the alarm names the orchestrator's rule ----
for flag in ("--title", "--reco", "--why", "--yes", "--no"):
    alarms.clear(); rc, out = run(["ask", "#5", Q] + without(flag))
    assert rc == 2 and "missing " + OC.FLAGS.get(flag, "why") in out and not g.issues and len(alarms) == 1, (flag, rc, out, alarms)
alarms.clear(); rc, out = run(["ask", "#5", "Pay 20 dollars for the new voice service?"] + GOOD)
assert rc == 2 and "asked is not Hebrew" in out and not g.issues and len(alarms) == 1, (rc, out, alarms)
alarms.clear(); rc, out = run(["ask", "#5", Q] + GOOD + ["--title", "x" * 61, "--yes", "yes yes yes"])
assert rc == 2 and "yes is not Hebrew" in out and not g.issues, (rc, out)
assert "--title" in OC.usage() and "--yes" in OC.usage(), "the refusal tells how to fix it"
alarms.clear(); rc, out = run(["ask", "#5", Q] + GOOD)
assert rc == 0 and g.issues and not alarms, (rc, out, alarms)
key = OQ.key_of("#5", "QUESTION: " + Q)
m = OQ.meta_of(key)
assert m["card"] == {"title": "תשלום על שירות הקול", "asked": Q, "reco": "כן, לשלם", "yes": "השירות נפתח והמשימות נשמעות עוד היום", "no": "הקול נשאר כמו היום והמשימות החדשות שקטות"}, m
assert m["why"] == "בלי זה הילד לא ישמע את המשימות החדשות" and m["why_you"] == OW.KEEP["money"], ("why-you defaults to the KEEP kind", m)
assert "תשלום על שירות הקול" not in json.dumps([c["body"] for i in g.issues.values() for c in i["comments"]], ensure_ascii=False), "the fields stay private (not in the public issue)"
# the alarm goes to the ORCHESTRATOR: the real card_alarm raises the alerts rule 'owner-q-card-incomplete', which is not inspector-only and never an owner question
import alerts
assert "owner-q-card-incomplete" not in alerts.INSPECTOR_ONLY
seen = []; _ra = alerts.raise_alarm; alerts.raise_alarm = lambda rule, subject, text, **k: seen.append((rule, subject, text))
try:
    _real_alarm("card refused: missing title", "#5")
finally: alerts.raise_alarm = _ra
assert seen and seen[0][0] == "owner-q-card-incomplete" and "orchestrator" in seen[0][2].lower(), seen
OQ.card_alarm = lambda msg, window="": alarms.append(msg)

# ---- 2) the order of the card ----
lines = OC.lines_he(m["card"], m["why"], m["why_you"])
heads = [l.split(":")[0] for l in lines]
assert heads[0] == "תשלום על שירות הקול" and heads[1:] == ["מה שואלים", "ההמלצה", "אם כן", "אם לא", "למה זה אצלך"], heads
assert "כן, לשלם" in lines[2] and "בלי זה הילד לא ישמע" in lines[2], "the recommendation and its why are one box"

# ---- the console payload: scrubbed, carries the card ----
oq = next(q for q in OQ.open_list() if q["key"] == key)
assert oq["card"]["title"] == "תשלום על שירות הקול", oq
pl = CM.question_payload({"key": key, "text": Q, **{k: oq[k] for k in ("why", "keep", "why_you", "blocks", "card") if k in oq}}, "infra", "o/r")
assert pl["why"]["card"]["yes"] == m["card"]["yes"] and pl["why"]["why"] == m["why"], pl
leak = CM.question_payload({"key": "k9", "text": Q, "why": "x", "keep": "privacy", "card": {"title": "Zzkidname שאל", "yes": "כן"}}, "infra", "o/r")
assert "Zzkidname" not in json.dumps(leak, ensure_ascii=False), "scrubbed before it leaves the machine"
assert "card" not in CM.question_payload({"key": "k8", "text": "ישן? 1) כן 2) לא"}, "infra", "o/r").get("why", {}), "an old card sends no card fields (nothing invented)"

# ---- 3) one tap, no key prompt anywhere (the page itself is exercised in tools/console/tests/console.test.js) ----
for fn in ("console_page.html", "console_part.js"):
    src = (ROOT / "tools/console" / fn).read_text(encoding="utf-8")
    page = src if fn.endswith(".html") else src[src.index("function conCardFacts"):src.index("async function conTapTodo")]
    assert not re.search(r"prompt\(|type=.password|ans_key|answerKey|ANSWER_KEY|הדביקו מפתח|הקלד מפתח", page), (fn, "a key prompt on the card or the page")

# ---- 4) a merge card says what the change does, not the PR title (fixture) ----
H = "a" * 40
files = [{"path": "tools/console/console_part.js"}, {"path": "tools/runner/owner_q.py"}, {"path": "oren2/talents.js"}]
plain = M.plain_change(files)
assert plain and OC.problems({**f, "asked": plain}) == [], plain      # Hebrew, short
assert "הקונסולה" in plain and "המשחק" in plain and "הוראות הפעלה" not in plain, plain
assert M.plain_change([{"path": "docs/x.md"}]) == "משנה רק מסמכים, בלי שינוי במשחק או בכלים"
assert M.plain_change([{"path": "oren2/talents.js"}, {"path": "tools/console/x.js"}, {"path": "tools/runner/x.py"}]).count("את ") == 3 and " ואת " in M.plain_change([{"path": "oren2/talents.js"}, {"path": "tools/console/x.js"}, {"path": "tools/runner/x.py"}]), "#4129: את X, את Y ואת Z"
assert M.card_plain(1, "someone/else-repo") == "", "#4129: another repo never reads this repo's PR files"
assert M.plain_change([]) == "", "unreadable file list: no invented sentence"
assert M.plain_change([{"path": "CLAUDE.md"}]) == "משנה את הכללים של הסוכנים" and M.plain_change([{"path": "FLOW.md"}, {"path": "docs/x.md"}]) == "משנה את הכללים של הסוכנים", "a rule file is never 'only documents' (a Tier R PR)"
assert M.plain_change([{"path": "projects.toml"}]) == "" and M.plain_change([{"path": "tools/runner/x.py"}, {"path": "projects.toml"}]) == "", "an unknown path: no sentence, the card keeps the PR title"
assert M.question(5, H, "Rule PR", "PASS", "o/r", plain=M.plain_change([{"path": "projects.toml"}])).count("Rule PR") == 1, "'' plain: the title stays"
TITLE = "Fix the thing in owner_q (#3737) refactor"
card = M.question(41, H, TITLE, "VERDICT: PASS", "o/r", "קובץ של מנגנון המיזוג", plain=plain)
assert TITLE not in card and plain in card and "PR #41" in card and f"merge-ok PR #41 head {H}" in card and M.is_merge_ok(card), card
old = M.question(41, H, TITLE, "VERDICT: PASS", "o/r", "קובץ של מנגנון המיזוג")
assert TITLE in old, "no plain sentence given: the old wording stays (no invented text)"
mw, my = OW.merge_fields(card)
assert mw and my == "קובץ של מנגנון המיזוג", "the review/test and why-you fields still read from the new wording"
# ---- the post() producers pass a whole Hebrew card (reviewer question / cloud worker question) ----
g2 = FakeGH(); OQ.GH = g2; OQ.STATE = tmp / "owner_q_prod.json"
wc = OQ.worker_card("#77")
assert OC.problems({**wc, "asked": "האם לאשר את הצבע?", "why": "כי צריך", "why_you": "שיפוט שלך"}) == [], wc
OQ.post("review-77", "QUESTION: האם לאשר את הצבע? 1) כן (מומלץ) 2) לא", why="הבדיקה מצאה החלטה", keep="judgment", card=wc)
pm = OQ.meta_of(OQ.key_of("review-77", "QUESTION: האם לאשר את הצבע? 1) כן (מומלץ) 2) לא"))
assert pm["card"]["title"] == "שאלה מהמשימה #77" and pm["card"]["yes"] and pm["card"]["no"] and pm["why"], pm
import inspect, remote as RM, runner as RR
for mod in (RM, RR):
    src = inspect.getsource(mod)
    assert all("card=owner_q.worker_card" in l for l in src.splitlines() if "owner_q.post(f\"" in l and "keep=" in l), mod.__name__
print("ok owner_card #3737")

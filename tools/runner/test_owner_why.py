"""#3399 every owner question says why, and why it needs the owner. Run: python3 tools/runner/test_owner_why.py
Acceptance, each with its proof below:
 1. `ask` (CLI) takes --why and --keep; no --keep kind -> exit 2 and the line 'not an owner question: the orchestrator decides'; every old caller passes the fields
 2. a merge card gets both by itself: why = review result + test state, why-you = the rule that sent it (Hebrew)
 3. each card has 'what it blocks': the count and titles of the tasks behind its gate
 4. the fields stay in the private state (never in the public pinned issue), reach the console payload and board.json, scrubbed
 5. to-do items take the same fields; an old card without them shows 'אין סיבה רשומה' (nothing invented)
 6. every recorded answer writes one owner_answer journal event with the key and the channel only
 7. docs/agents/flow-owner-questions.md describes the two fields"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import contextlib, io, json, re, subprocess, sys
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
import runner as R, owner_q as OQ, owner_why as OW, console_mirror as CM, merge_ok as M, qwin as QW, modcache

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
OQ.CARD_CHECK = False      # #3737: these tests are about older behaviour; the card fields are tested in test_owner_card.py
OQ.STATE = tmp / "owner_q.json"; OQ.CACHE = tmp / "owner_q_comments.json"; OQ.CACHE_TTL = 0; OQ.READ_SLEEP = lambda s: None
g = FakeGH(); OQ.GH = g
OQ._issue_title = lambda n: {64: "Fix the build", 65: "Add the board row"}.get(n, "")      # no GitHub in the test
def public(): return json.dumps([c["body"] for i in g.issues.values() for c in i["comments"]], ensure_ascii=False)
class _Buf(io.StringIO):
    def reconfigure(self, **k): pass
def run(argv):
    out, err = _Buf(), _Buf()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = OQ.main(argv)
    return rc, out.getvalue() + err.getvalue()

# ---- 1) the flags and the refusal (the Owner load rule in code) ----
assert OW.check("money") == "" and all(OW.check(k) == "" for k in ("money", "secret", "privacy", "delete", "account-click", "merge-system", "judgment"))
assert OW.check("") == OW.REFUSAL == "not an owner question: the orchestrator decides" and OW.check("fun") == OW.REFUSAL
assert OW.split_flags(["ask", "#5", "q", "--why", "w", "--keep", "money", "--gates", "1"]) == (["ask", "#5", "q", "--gates", "1"], "w", "money")
Q = "האם לשלם על המפתח החדש? 1) כן (מומלץ) 2) לא"
n0 = len(public())
rc, out = run(["ask", "#5", Q])
assert rc == 2 and "not an owner question: the orchestrator decides" in out and not g.issues, ("no --keep: refused, nothing posted", rc, out)
rc, out = run(["ask", "#5", Q, "--why", "המפתח עולה כסף", "--keep", "fun"])
assert rc == 2 and OW.REFUSAL in out and not g.issues, "an unknown kind is refused too"
rc, out = run(["ask", "#5", Q, "--why", "המפתח עולה כסף", "--keep", "money", "--gates", "64,65"])
assert rc == 0 and g.issues, (rc, out)
key = OQ.key_of("#5", "QUESTION: " + Q)
m = OQ.meta_of(key)
assert m["why"] == "המפתח עולה כסף" and m["keep"] == "money" and m["why_you"] == OW.KEEP["money"], m
assert m["blocks"] == {"n": 2, "titles": ["#64 Fix the build", "#65 Add the board row"]}, ("3) what it blocks: count + titles", m)
assert "המפתח עולה כסף" not in public() and "Fix the build" not in public(), "4) never in the public pinned issue"
oq = next(q for q in OQ.open_list() if q["key"] == key)
assert oq["why"] == "המפתח עולה כסף" and oq["keep"] == "money" and oq["blocks"]["n"] == 2, oq

# ---- 2) a merge card gets both by itself ----
H = "c" * 40
mc = M.question(11, H, "Gate rule", "VERDICT: PASS", "o/r", "קובץ סודות של המערכת")
why, you = OW.merge_fields(mc)
assert "עברה" in why and "PASS" not in why and "עברו" in why and you == "קובץ סודות של המערכת", (why, you)        # read from the card, not the default
assert OW.merge_fields("שאלה רגילה? 1) כן 2) לא") == ("", ""), "a plain question gets nothing by itself"
assert OW.merge_fields(M.question(12, H, "t", "VERDICT: PASS", "o/r"))[1] == OW.MERGE_YOU_DEFAULT, "an unreadable rule gets the plain default, never an empty line"
OQ.post("review-11", mc, gates=[64])
mk = OQ.meta_of(OQ.key_of("review-11", mc))
assert "עברה" in mk["why"] and mk["why_you"] == "קובץ סודות של המערכת" and mk["keep"] == "merge-system" and mk["blocks"]["n"] == 1, mk

# ---- 4) the console payload and board.json: scrubbed, private ----
pl = CM.question_payload({"key": key, "text": Q, "gates": [64, 65], **{k: oq[k] for k in ("why", "keep", "why_you", "blocks")}}, "infra", "o/r")
assert pl["why"]["why"] == "המפתח עולה כסף" and pl["why"]["keep"] == "money" and pl["why"]["blocks"]["n"] == 2 and pl["why"]["why_you"], pl
leak = CM.question_payload({"key": "k9", "text": Q, "why": "Zzkidname אמר", "keep": "privacy"}, "infra", "o/r")
assert "Zzkidname" not in json.dumps(leak, ensure_ascii=False), "scrubbed before it leaves the machine"
assert "why" not in CM.question_payload({"key": "k8", "text": "ישן? 1) כן 2) לא"}, "infra", "o/r"), "an old card without fields sends nothing (nothing invented)"
assert CM.question_payload({"key": H[:12], "text": mc, "gates": []}, "infra", "o/r")["why"]["why_you"], "a merge card of an old state still gets its fields from its own text"
b = modcache.qs_of([{"text": Q, "en": "", "window": "#5", "url": "u", **{k: oq[k] for k in ("why", "keep", "why_you", "blocks")}}])
assert b[0]["why"]["why"] == "המפתח עולה כסף" and b[0]["why"]["blocks"]["n"] == 2, "board.json source carries the fields"
assert "why" not in modcache.qs_of([{"text": "ישן", "window": "#6"}])[0], "old card: no invented reason"

# ---- 5) to-do items ----
import owner_todo as T
def _B(*a, **k): k.setdefault("no_check_why", "test item"); return T.build(*a, **k)   # #4083
it = _B("infra", "o/r", 7, "לאשר את המפתח", ["שלב"], why="כי צריך מפתח", why_you="סוד שרק אצלו", keep="secret")
assert it["why"] == {"why": "כי צריך מפתח", "keep": "secret", "why_you": "סוד שרק אצלו"}, it
assert _B("infra", "o/r", 7, "קצר", ["שלב"], keep="secret")["why"] == {"keep": "secret", "why_you": OW.KEEP["secret"]}, "#5668: the kind alone says why it is his"
assert OW.lines_he({}) == [OW.NO_REASON] == ["אין סיבה רשומה"] and OW.lines_he(None) == ["אין סיבה רשומה"]
ls = OW.lines_he(oq); assert ls[0].startswith("למה: ") and ls[1].startswith("למה אצלך: ") and ls[2].startswith("חוסם: 2 משימות") and OW.lines_he({"blocks": {"n": 1}})[0] == "חוסם: משימה אחת" and "#64 Fix the build" in ls[2], ls

# ---- 6) every recorded answer: one owner_answer journal event, key and channel only ----
import factory_journal as J
before = len(J.read(event="owner_answer", runs=R.RUNS))
QW.OQ.open_list = lambda *a, **k: [oq]; QW._app_post = lambda *a, **k: True; QW._hc = lambda *a, **k: None
_ma = OQ.mark_answered; OQ.mark_answered = lambda k, answer="", gh=None: _ma(k, answer, g if gh is None else gh)   # #3678: the ANSWERED line goes into the fake issue, never to the real gh
QW.answer(key, "כן", via="console")
ev = [e for e in J.read(event="owner_answer", runs=R.RUNS)][before:]
assert len(ev) == 1 and ev[0]["detail"] == {"key": key, "via": "console"}, ev
QW.answer(key, "כן", via="chat-card")
ev = [e for e in J.read(event="owner_answer", runs=R.RUNS)][before:]
assert len(ev) == 2 and ev[1]["detail"] == {"key": key, "via": "chat-card"} and "כן" not in json.dumps(ev, ensure_ascii=False), "no answer text in the journal"
assert sum(c["body"].startswith(f"ANSWERED owner-q:{key}") for i in g.issues.values() for c in i["comments"]) == 2, "#3678: both ANSWERED lines are in the fake issue (none went to the real gh)"

# ---- 6b) the inspector chat answer writes its event too ----
QW.is_inspector = lambda *a, **k: True; QW._chain = lambda: []; QW.live_terminals = lambda: []; QW._inspector_dir = lambda: ""
QW.finalize = lambda *a, **k: None; QW.save_chat = lambda *a, **k: None; QW.load_chat = lambda: {}; QW.load = lambda: {}
n_before = len(J.read(event="owner_answer", runs=R.RUNS))
rc, msg = QW.chat_answer(key, "כן", "כן, אשר")
ev = J.read(event="owner_answer", runs=R.RUNS)[n_before:]
assert rc == 0 and len(ev) == 1 and ev[0]["detail"] == {"key": key, "via": "inspector-chat"}, (rc, msg, ev)

# ---- 1b) every caller under tools/ (found by scanning, not a fixed list) and every command line in the docs passes the fields ----
CALL_RE = re.compile(r"\b(owner_q|OQ|oq)\.post\)?\(|owner_q\.py\W.{0,30}\bask\b")
callers, missed, nocard = [], [], []
for f in sorted((ROOT / "tools").rglob("*")):
    if f.suffix not in (".py", ".sh") or f.name.startswith("test_") or f.name in ("owner_q.py", "owner_why.py") or any(x in f.parts for x in (".runs", "node_modules", "__pycache__", "scenarios_5523")): continue      # scenario files are test code (#3557)
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    for n, line in enumerate(lines, 1):
        if CALL_RE.search(line) and not line.lstrip().startswith(("#", '"""')) and "(owner_q.py ask --round" not in line:
            callers.append(f"{f.relative_to(ROOT)}:{n}")
            merge_card = f.name == "merge_ok.py" and ("question(pr," in line or "(post or OQ.post)(" in line)      # a merge card's fields come from its own text (merge_fields, proven in 2) above)
            if not re.search(r"\bkeep=|--keep", line) and not merge_card: missed.append(f"{f.relative_to(ROOT)}:{n}")
            win = " ".join(lines[n - 1:n + 3])      # #3737: the call may continue on the next lines
            if re.search(r"owner_q\.py\W.{0,30}\bask\b", line) and not all(x in win for x in ("--title", "--reco", "--yes", "--no")): nocard.append(f"{f.relative_to(ROOT)}:{n} (ask: needs --title --reco --yes --no)")
            if re.search(r"\b(owner_q|OQ|oq)\.post\)?\(", line) and not merge_card and "card=" not in win: nocard.append(f"{f.relative_to(ROOT)}:{n} (post: needs card=)")
assert len(callers) >= 9, ("the scan finds the known callers", callers)
assert any(c.startswith("tools/runner/dot_request.py:") for c in callers), ("the scan finds the dot's (post or owner_q.post)( call", callers)
import dot_request as DRQ
got = []
for k, want in (("", "judgment"), ("keep_question", "judgment"), ("money", "money"), ("key", "secret"), ("settings", "account-click")):
    assert DRQ._request("q-why01", "A", "Which one? Recommended: a.", "r-" + (k or "x"), post=lambda w, t, **kw: got.append(kw), queue=lambda i: None, seen={}, names=[], kind=k) == "ok", k
    assert {k2: v for k2, v in got[-1].items() if k2 != "card"} == {"why": DRQ.DOT_WHY, "keep": want} and got[-1].get("card") and want in OW.KEEP and OW.plain(DRQ.DOT_WHY), (k, got[-1])
assert not nocard, "a caller of owner_q ask/post sends no whole Hebrew card (#3737): " + ", ".join(nocard)
assert not missed, "a caller of owner_q ask/post passes no keep (it would be refused): " + ", ".join(missed)
docs = [ROOT / "ORCHESTRATOR.md", ROOT / "CLAUDE.md", ROOT / "FLOW.md", *sorted((ROOT / "docs/agents").glob("*.md")), *sorted((ROOT / ".claude/skills").rglob("*.md"))]
bad_docs = [f"{d.relative_to(ROOT)}:{n}" for d in docs if d.is_file() for n, l in enumerate(d.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"owner_q\.py ask\b", l) and "--keep" not in l and "--why" not in l]
assert not bad_docs, "a doc tells the reader to ask without --keep: " + ", ".join(bad_docs)
# the dot: ask_owner needs why + keep in the allow-list, owner_todo_add may carry its why fields
tj = json.loads((HERE / "tiers.json").read_text(encoding="utf-8"))["dot_ops"]
assert {"why", "keep"} <= set(tj["ask_owner"]["args"]) and {"why", "why_you"} <= set(tj["owner_todo_add"]["optional"]) and "keep" in tj["owner_todo_add"]["args"], tj["ask_owner"]
import tiers as TI
ok_args = {"window": "orchestrator", "question": "q?", "why": "x", "keep": "account-click", "title": "t", "reco": "r", "yes": "y", "no": "n"}
assert all(TI._typed(tj["ask_owner"]["args"][k], v) for k, v in ok_args.items()), "the dot's ask_owner arguments pass the allow-list types"
assert not TI._typed(tj["ask_owner"]["args"]["keep"], "Not A Word"), "the allow-list still checks the kind"

# ---- 7) the docs ----
doc = (ROOT / "docs/agents/flow-owner-questions.md").read_text(encoding="utf-8")
assert "--why" in doc and "--keep" in doc and "owner_answer" in doc, "flow-owner-questions.md describes the two fields"

# ---- file.py question: the same refusal ----
r = subprocess.run([sys.executable, str(ROOT / "tools/file.py"), "question", "--title", "t", "--body", "b", "--dry-run"], capture_output=True, text=True)
assert r.returncode == 2 and OW.REFUSAL in r.stderr, ("file.py question without --keep", r.returncode, r.stderr)
r = subprocess.run([sys.executable, str(ROOT / "tools/file.py"), "question", "--title", "t", "--body", "b", "--why", "כי כן", "--keep", "money", "--dry-run"], capture_output=True, text=True)
assert r.returncode == 0 and "כי כן" in json.loads(r.stdout)["payload"]["body"] if r.returncode == 0 else False, ("file.py question with the fields", r.returncode, r.stderr, r.stdout)
print("ok owner_why #3399")

# ---- #4034: the merge card fields show the whole sentences of a long card (verdict and why both at their longest) ----
import merge_ok as _M4034
_v = "VERDICT: PASS-NOTES First note is whole. " + "Second note is a long sentence that will not fit in the limit " * 4
_y = "First reason is whole. " + "Second reason is a long sentence that will not fit in the limit " * 6
_c = _M4034.question(12, "c" * 40, "t", _v, "o/r", why=_y)
_w, _u = OW.merge_fields(_c)
assert "First note is whole." in _w and _M4034.REST_IN_PR in _w and "Second note" not in _w, ("#4034 5: why field", _w)
assert "First reason is whole." in _u and _u.rstrip(".").endswith(_M4034.REST_IN_PR) and "Second reason" not in _u, ("#4034 5: why-you field", _u)
print("ok owner_why #4034")

# #3857 #3933: the slim card keeps its own project and the issues it gates (the board counts it under its project, a merge card covers all its issues)
import modcache as _MC
_r = _MC.qs_of([{"text": "t", "key": "k", "repo": "o/g", "project": "game", "gates": [3, 6]}, {"text": "u"}])
assert _r[0]["gates"] == [3, 6] and _r[0]["project"] == "game" and _r[0]["repo"] == "o/g" and "gates" not in _r[1] and "project" not in _r[1], _r
print("ok #3857 qs_of keeps project and gates")

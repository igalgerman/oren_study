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
mc = M.question(11, H, "Gate rule", "VERDICT: PASS", "o/r", "קובץ של מנגנון המיזוג או תהליכי העבודה")
why, you = OW.merge_fields(mc)
assert "PASS" in why and "עברו" in why and you == "קובץ של מנגנון המיזוג או תהליכי העבודה", (why, you)
assert OW.merge_fields("שאלה רגילה? 1) כן 2) לא") == ("", ""), "a plain question gets nothing by itself"
assert OW.merge_fields(M.question(12, H, "t", "VERDICT: PASS", "o/r"))[1] == OW.MERGE_YOU_DEFAULT, "an unreadable rule gets the plain default, never an empty line"
OQ.post("review-11", mc, gates=[64])
mk = OQ.meta_of(OQ.key_of("review-11", mc))
assert "PASS" in mk["why"] and mk["why_you"] == "קובץ של מנגנון המיזוג או תהליכי העבודה" and mk["keep"] == "merge-system" and mk["blocks"]["n"] == 1, mk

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
it = T.build("infra", "o/r", 7, "לאשר את המפתח", ["שלב"], why="כי צריך מפתח", why_you="סוד שרק אצלו")
assert it["why"] == {"why": "כי צריך מפתח", "why_you": "סוד שרק אצלו"}, it
assert "why" not in T.build("infra", "o/r", 7, "ישן", ["שלב"]), "an old to-do has no fields"
assert OW.lines_he({}) == [OW.NO_REASON] == ["אין סיבה רשומה"] and OW.lines_he(None) == ["אין סיבה רשומה"]
ls = OW.lines_he(oq); assert ls[0].startswith("למה: ") and ls[1].startswith("למה אצלך: ") and ls[2].startswith("חוסם: 2 משימות") and "#64 Fix the build" in ls[2], ls

# ---- 6) every recorded answer: one owner_answer journal event, key and channel only ----
import factory_journal as J
before = len(J.read(event="owner_answer", runs=R.RUNS))
QW.OQ.open_list = lambda *a, **k: [oq]; QW._app_post = lambda *a, **k: True; QW._hc = lambda *a, **k: None
QW.answer(key, "כן", via="console")
ev = [e for e in J.read(event="owner_answer", runs=R.RUNS)][before:]
assert len(ev) == 1 and ev[0]["detail"] == {"key": key, "via": "console"}, ev
QW.answer(key, "כן", via="chat-card")
ev = [e for e in J.read(event="owner_answer", runs=R.RUNS)][before:]
assert len(ev) == 2 and ev[1]["detail"] == {"key": key, "via": "chat-card"} and "כן" not in json.dumps(ev, ensure_ascii=False), "no answer text in the journal"

# ---- 1b) every existing caller under tools/ passes the fields (no real owner question starts to be refused) ----
for f, needle in (("tools/move_to_data.py", "--keep"), ("tools/privacy_cleanup.py", "--keep"), ("tools/runner/dot_ops.py", "--keep")):
    assert needle in (ROOT / f).read_text(encoding="utf-8"), f"{f}: its owner_q ask passes --why/--keep"
for f in ("runner.py", "remote.py", "due.py", "logkey_check.py"):
    assert re.search(r"keep=", (HERE / f).read_text(encoding="utf-8")), f"{f}: its owner_q.post passes keep="

# ---- 7) the docs ----
doc = (ROOT / "docs/agents/flow-owner-questions.md").read_text(encoding="utf-8")
assert "--why" in doc and "--keep" in doc and "owner_answer" in doc, "flow-owner-questions.md describes the two fields"

# ---- file.py question: the same refusal ----
r = subprocess.run([sys.executable, str(ROOT / "tools/file.py"), "question", "--title", "t", "--body", "b", "--dry-run"], capture_output=True, text=True)
assert r.returncode == 2 and OW.REFUSAL in r.stderr, ("file.py question without --keep", r.returncode, r.stderr)
r = subprocess.run([sys.executable, str(ROOT / "tools/file.py"), "question", "--title", "t", "--body", "b", "--why", "כי כן", "--keep", "money", "--dry-run"], capture_output=True, text=True)
assert r.returncode == 0 and "כי כן" in json.loads(r.stdout)["payload"]["body"] if r.returncode == 0 else False, ("file.py question with the fields", r.returncode, r.stderr, r.stdout)
print("ok owner_why #3399")

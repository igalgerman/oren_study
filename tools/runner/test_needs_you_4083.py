"""#4083 the Needs-you list shows only what the owner can act on now: no done, duplicate, declined ('not now') or unchecked item, from ANY source of the list.
Sources walked here: (1) the to-do steps (every place that adds one: the seed file, owner_action cards, the script gate, credit review, login watch, owner_apply, the dot, the
mission step, the deploy flip), (2) the open questions, (3) the merge cards. `audit` returns every item that breaks the rule; the walk fails with that list.
Run: python3 tools/runner/test_needs_you_4083.py"""
import os, re, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import contextlib, json
from pathlib import Path
sys.argv.append("--dry-run")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import runner as R, console_mirror as CM, owner_q as OQ, qwin as QW, merge_ok as M, owner_todo as T, owner_action as OA
_build = T.build
def B(*a, **k): return _build(*a, **{"keep": "account-click", **k})      # #5668: every card names its KEEP kind; the parts below test other rules

NOW = 1_800_000_000
H1, H2 = "a" * 40, "b" * 40
REPO = "o/r"

# ---------------- console fake (D1 behind the API), as test_owner_todo ----------------
class Fake:
    def __init__(s): s.rows = {}; s.n = 0
    def http(s, method, url, key, body=None):
        p = url.split("/api/console")[1].split("?")[0]
        if p == "/todo":
            r = s.rows.get(body["key"])
            if r: r.update({k: body[k] for k in ("title_he", "steps_he", "check", "missing") if k in body}) if r["status"] == "open" else None; return 200, {"ok": True}
            s.n += 1; s.rows[body["key"]] = dict(body, status=body.get("status", "open"), created_at=body.get("created_at", NOW * 1000 + s.n)); return 200, {"ok": True}
        if p == "/todo-done":
            r = s.rows[body["key"]]; r.update(status=body["status"], done_by=body["done_by"]); return 200, {"ok": True}
        if p == "/todos": return 200, {"todos": [r for r in s.rows.values() if "full" in url or r["status"] == "open"]}
        if p == "/notices": return 200, {"notices": []}
        return 404, {}
fk = Fake(); CM.http = fk.http
C = {"url": "https://x.test", "push_key": "p", "read_key": "r"}
def ctx(gh=None): return T.Ctx(gh=lambda p: (gh or {}).get(p, (1, None)), cf=lambda p: (1, None), now=NOW, cfg={})
opens = lambda: [r for r in fk.rows.values() if r["status"] == "open"]

# ---------------- 1. no item without a done check or a written reason ----------------
for bad in ("", "  ", "none:", "none:   "):
    try: B("infra", "o/i", 1, "t", "a", bad); raise SystemExit(f"an item with check {bad!r} was accepted")
    except ValueError: pass
it = B("infra", "o/i", 1, "t", "a", no_check_why="a setting on the owner's own account that nothing here can read")
assert it["check"] == "none" and "own account" in it["no_check_why"], it
# the real console pattern (console_part.js todo): every check built here must match it, or the console answers 400 (#4083 fix)
_m = re.search(r"const conCheck=x=>[^\n]*?/(\^\[.*?\$)/\.test\(x\)", (HERE.parent / "console" / "console_part.js").read_text(encoding="utf-8")); assert _m, "console check pattern not found"
CONSOLE_CHECK = re.compile(_m.group(1))
assert CONSOLE_CHECK.match(it["check"]) and CONSOLE_CHECK.match(T.OLD_NO_CHECK) and CONSOLE_CHECK.match(B("infra", "o/i", 1, "t", "a", no_check_why="x " * 100)["check"])
assert B("infra", "o/i", 1, "t", "a", "secret:X")["check"] == "secret:X"
# the CLI refuses an item with neither (exit 2) and takes the reason
CM.conf = lambda: C
with contextlib.redirect_stderr(__import__("io").StringIO()):
    assert T.main(["add", "--project", "infra", "--repo", "o/i", "--title", "no check at all", "--steps", "a"]) == 2
assert T.main(["add", "--project", "infra", "--repo", "o/i", "--title", "has a reason", "--steps", "a", "--keep", "account-click", "--no-check-why", "a paste only the owner sees"]) == 0
assert [r["check"] for r in opens()] == ["none"] and opens()[0]["no_check_why"] == "a paste only the owner sees"

# #4095: the item's reason reaches the console as one Hebrew line that also says the 'done' tap closes it; an item with a check is unchanged
fk.rows.clear(); T._save({})
T.push(C, B("infra", "o/i", 8, "t8", "a", no_check_why="a paste only the owner sees", slug="k8")); T.push(C, B("infra", "o/i", 9, "t9", "a", "secret:X", slug="k9"))
_w = {r["issue"]: r.get("why") for r in fk.rows.values()}
assert "a paste only the owner sees" in _w[8]["why_you"] and "סוגרת את המשימה" in _w[8]["why_you"] and re.search(r"[\u0590-\u05ff]", _w[8]["why_you"]), _w
assert _w[9]["why_you"] == "לחיצה שרק החשבון שלך יכול לעשות", "an item with an automatic check gets no line about the tap"
T.push(C, B("infra", "o/i", 10, "t10", "a", why_you="סיבה שלו", no_check_why="r", slug="k10")); assert list(fk.rows.values())[-1]["why"]["why_you"].startswith("סיבה שלו "), "the item's own why_you stays"

# a `none:` item: the tick does not look at it; the owner's 'done' tap closes it (by 'owner'), with the usual one line
fk.rows.clear(); T._save({}); sent = []
T.SEED = Path(TMP) / "empty.json"; T.SEED.write_text("[]")
T.push(C, B("infra", "o/i", 5, "הדבקה בצ'אט", "x", no_check_why="a paste only the owner sees"))
T.tick(now=NOW, send=sent.append, ctx=ctx(), c=C); assert len(opens()) == 1, "no tap: stays open"
list(fk.rows.values())[0]["tap_at"] = NOW * 1000
T.tick(now=NOW + 120, send=sent.append, ctx=ctx(), c=C)
r = list(fk.rows.values())[0]; assert r["status"] == "done" and r["done_by"] == "owner" and "✓ הדבקה בצ'אט" in sent, (r, sent)

# an OLD item that has no check at all gets the written reason on the next tick (nothing is left without one)
fk.rows.clear(); T._save({})
T.push(C, dict(B("infra", "o/i", 6, "ישן", "x", no_check_why="t"), check=""))
assert T.audit(opens())[0].endswith("no-check")
T.tick(now=NOW + 300, send=sent.append, ctx=ctx(), c=C)
assert opens()[0]["check"] == T.OLD_NO_CHECK and T.audit(opens()) == [], opens()

# ---------------- 2. the same step asked twice is ONE item ----------------
fk.rows.clear(); T._save({})
import sys as _sys; _sys.path.insert(0, str(HERE.parent / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = _load_registry(HERE.parent / "owner_scripts" / "registry")
assert next(e for e in reg if e["file"] == "3321_dot_powers.py")["done_check"] == "dot-powers-on", "the Dot switch script closes by its own state check"
a = OA.card("infra", "o/i", 3945, "להפעיל את מתג הדוט", "tools/owner_scripts/3321_dot_powers.py")
b = OA.card("infra", "o/i", 3716, "מתג הפקודות של הדוט", "3321_dot_powers.py")        # another issue, another words, the same owner script
assert a["check"] == b["check"] == "dot-powers-on" and a["key"] == b["key"], (a, b)
assert T.add(C, a, ctx()) == "added" and T.add(C, b, ctx()) == "exists" and len(opens()) == 1, "two adds for one script = one item"
assert opens()[0]["title_he"] == "מתג הפקודות של הדוט", "the second add updated the open item"
# a script with no state check of its own: its done record is the check, and the key is the script's too
c1 = OA.card("infra", "o/i", 11, "להריץ", "tools/owner_scripts/1858_allow_rules.py"); c2 = OA.card("infra", "o/i", 12, "עוד הרצה", "1858_allow_rules.py")
assert c1["check"] == "script-done:1858_allow_rules.py" and c1["key"] == c2["key"], (c1, c2)
# two items with different keys that ask the same script (an older record): same step; the same words with another issue: same step; other words, no script: not
x1 = B("infra", "o/i", 1, "להריץ", "a", "script-done:s.py", slug="k1"); x2 = B("infra", "o/i", 2, "משהו אחר", "a", "script-done:s.py", slug="k2")
x3 = B("infra", "o/i", 3, "לכבות את X [needs you]", "a", no_check_why="r", slug="k3"); x4 = B("infra", "o/i", 4, "לכבות את X [auto-run if approved]", "b", no_check_why="r", slug="k4")
assert T.same_step(x1, x2) and T.same_step(x3, x4) and not T.same_step(x1, x3), "same script / same words"
assert not T.same_step(x3, dict(x4, project="game")), "another project is another step"
# plain add of the same words under another key
fk.rows.clear(); assert T.add(C, x3, ctx()) == "added" and T.add(C, x4, ctx()) == "exists" and len(opens()) == 1 and opens()[0]["steps_he"] == ["b"]
# duplicates that were made before this rule (two keys, one step): the tick closes all but the oldest, silently
fk.rows.clear(); T._save({})
T.push(C, x1); T.push(C, x2); sent.clear()
assert len(T.audit(opens())) == 1 and T.audit(opens())[0].endswith("duplicate"), T.audit(opens())
T.tick(now=NOW + 400, send=sent.append, ctx=ctx(), c=C)
st = {r["key"]: r["status"] for r in fk.rows.values()}
assert st[x1["key"]] == "open" and st[x2["key"]] == "done" and fk.rows[x2["key"]]["done_by"] == "agent" and not [m for m in sent if m.startswith("✓")], (st, sent)

# #4091: of two open items for one step the one WITH a real check stays (not the oldest unchecked one)
fk.rows.clear(); T._save({})
o1 = dict(B("infra", "o/i", 21, "להפעיל את X", "a", no_check_why="r", slug="old-none"), created_at=1000)
o2 = dict(B("infra", "o/i", 22, "להפעיל את X", "a", "dot-do-on", slug="new-real"), created_at=2000)
assert T.same_step(o1, o2) and T.extra_duplicates([o1, o2]) == [o1["key"]], T.extra_duplicates([o1, o2])
assert T.extra_duplicates([dict(o1, created_at=3000), o2]) == [o1["key"]] and T.extra_duplicates([o1, dict(o2, check="none")]) == [o2["key"]], "no real check on either: the oldest stays"
# #4091: equal title words with two DIFFERENT real checks are two different steps (credit-stop causes share a first sentence)
k1 = B("infra", "o/i", 31, "הקרדיט נגמר", "a", "check-one", slug="c1"); k2 = B("infra", "o/i", 32, "הקרדיט נגמר", "b", "check-two", slug="c2")
assert not T.same_step(k1, k2) and T.extra_duplicates([k1, k2]) == [], "different real checks are different steps"
assert T.same_step(k1, dict(k2, check="check-one")) and T.same_step(k1, dict(k2, check="")), "same check, or a side with no real check: still the same step"
# #4091: script_gate's card uses the owner script's own done check (as owner_action does), so one script is never two cards
import script_gate as SG0
seen_args = []
class _P: returncode = 0
SG0.subprocess.run = lambda args, **kw: (seen_args.append(args), _P())[1]
SG0._add_card("T", "needs you", HERE.parent / "owner_scripts" / "3321_dot_powers.py")
assert seen_args[-1][seen_args[-1].index("--check") + 1] == OA.script_check("3321_dot_powers.py") == "dot-powers-on", seen_args[-1]
SG0._add_card("T", "needs you", HERE.parent / "owner_scripts" / "1858_allow_rules.py")
assert seen_args[-1][seen_args[-1].index("--check") + 1] == "script-done:1858_allow_rules.py", seen_args[-1]

# ---------------- 3. an owner script's step closes by the script's own record ----------------
os.environ["OREN_HOME"] = TMP
import owner_run as OR
chk = ctx()
assert T.run_check("script-done:2596_fast_local.py", "o/i", chk) is False, "pending in the registry, no done mark"
OR.mark_done(OR.home_dir(), "2596")
assert T.run_check("script-done:2596_fast_local.py", "o/i", chk) is True and T.run_check("script-done:2596", "o/i", chk) is True, "the runner's done mark closes it"
assert T.run_check("script-done:no_such_script.py", "o/i", chk) is None, "an unknown script stays open"
fk.rows.clear(); T._save({}); T.push(C, c1); sent.clear()
assert T.audit(opens(), ctx()) == [f"step {c1['key']}: done"], "the audit sees a done step"
T.tick(now=NOW + 500, send=sent.append, ctx=ctx(), c=C)
assert opens() == [] and fk.rows[c1["key"]]["done_by"] == "check", fk.rows

# ---------------- 4. a merge card answered 'not now' is not shown or counted until its head changes ----------------
qa = {"key": "card1", "text": M.question(7, H1, "Tier R rule", "VERDICT: PASS", REPO), "gates": [5], "window": "#5", "at": "2030-01-01T00:00:00Z"}
qb = {"key": "card2", "text": M.question(7, H2, "Tier R rule", "VERDICT: PASS", REPO), "gates": [5], "window": "#5", "at": "2030-01-02T00:00:00Z"}
qplain = {"key": "plain1", "text": "שאלה רגילה? 1) כן 2) לא", "gates": [], "window": "#9", "at": "2030-01-01T00:00:00Z"}
OQ.answered_elsewhere = lambda key: False
net_rows, receipts = [], {}
def http2(method, url, key, body=None):
    p = url.split("/api/console/")[1].split("?")[0]
    if p == "questions" and method == "GET": return 200, {"questions": net_rows}
    if p == "merge-receipt": receipts[body["key"]] = (body["state"], body["detail"]); return 200, {}
    return 200, {}
CM.http = http2
CM.pr_now = lambda repo, n: ("OPEN", H1)
answers, closed = [], []
QW.answer = lambda key, text, via="", repo="", **k: answers.append((key, text, via)) or {}
OQ.mark_answered = lambda key, text="", gh=None: closed.append((key, text)) or True
OQ.in_repo = lambda repo: contextlib.nullcontext()
st = {}; CM.remember_cards(st, [qa], REPO)
assert [q["key"] for q in CM.listed_of([qa, qplain], st, CM.declined_set(st))] == ["card1", "plain1"], "before the answer it is listed"
net_rows[:] = [{"repo": REPO, "key": "card1", "answer": M.LATER, "via": "console", "answered_at": 1}]
assert CM.pull({REPO: {"card1"}}, {"url": "https://c.test", "push_key": "p", "read_key": "r"}, st) is False
assert answers == [("card1", M.LATER, "console")], answers
dec = CM.declined_set(st); assert dec == {f"7:{H1}"}, dec
# the answer is on record, yet the card is still in the open list (the record not on GitHub yet, a twin, a late sync): the list must not show or count it
assert [q["key"] for q in CM.listed_of([qa, qplain], st, dec)] == ["plain1"], "declined: not shown"
assert CM.unlisted([qa, qplain], dec) == {"card1": "declined"}
assert [q["key"] for q in CM.listed_of([qa, qb, qplain], st, dec)] == ["card2", "plain1"], "a new head of the same PR is a new card: shown"
assert T.merge_ok_cards([qa, qb], dec) == [{"pr": 7, "title": "Tier R rule"}], "the batched reminder skips the declined head too"
assert T.merge_ok_cards([qa], ()) != [], "and still lists it when nobody declined it"
# a 'not now' for a head the PR already left is refused as before: nothing declined (the card is asked again for the new head)
_s = OQ._state(); _s.pop("merge_answers", None); OQ._save(_s)      # #3935: the answers noted above belong to the first scenario
st2 = {}; CM.remember_cards(st2, [qb], REPO); CM.pr_now = lambda repo, n: ("OPEN", H1)
net_rows[:] = [{"repo": REPO, "key": "card2", "answer": M.LATER, "via": "console", "answered_at": 1}]
CM.pull({REPO: {"card2"}}, {"url": "https://c.test", "push_key": "p", "read_key": "r"}, st2)
assert not CM.declined_set(st2), "the head moved before the tap: refused, nothing declined"
# the tick: a declined card is not pushed to the console and its console row is closed
pushed, closed_rows = {}, []
def http3(method, url, key, body=None):
    p = url.split("/api/console/")[1].split("?")[0]
    if method == "POST" and p == "question": pushed[body["key"]] = body
    if method == "POST" and p == "question-close": closed_rows.append(body["key"])
    if p == "questions" and method == "GET": return 200, {"questions": [dict(r, answered_at=None) for r in pushed.values()] if "open" in url else []}
    return 200, {}
CM.http = http3; CM.conf = lambda: {"url": "https://c.test", "push_key": "PK", "read_key": "RK"}
OQ.console_projects = lambda c=None: {"main": REPO}
OQ.open_list = lambda *a, **k: [dict(qa), dict(qb), dict(qplain)]
CM.close_stale_merge_ok = lambda qs, repo: None; CM.remember_cards = lambda st, qs, repo: None
import owner_round as ORD; ORD.held = lambda items, payload, now, project="", repo=None, cfg=None: set()
CM._save({"declined": {f"7:{H1}": NOW}})
assert CM.tick(now=NOW, answers=False) is False
assert sorted(pushed) == ["card2", "plain1"], "the declined head is not on the console list"
assert sorted(q["key"] for q in CM.listed_snapshot(NOW + 60)) == ["card2", "plain1"], "nor in the count"
# a twin (the same merge head asked twice) and an answered-elsewhere card are not listed twice / at all
qdup = dict(qb, key="card2b", at="2030-01-03T00:00:00Z")
assert CM.unlisted([qb, qdup]) == {"card2b": "duplicate"}
OQ.answered_elsewhere = lambda key: key == "plain1"
assert CM.unlisted([qb, qplain]) == {"plain1": "answered"}

# ---------------- 5. the walk: every source that can put an item on the list ----------------
OQ.answered_elsewhere = lambda key: False
bad = []
# (a) the seed file: every entry has a check or a reason, and no two ask the same step
seed = json.loads((HERE / "owner_todo_seed.json").read_text(encoding="utf-8"))
built = []
for s in seed:
    try: built.append(T.build(s["project"], "o/" + s["project"], s.get("issue"), s["title_he"], s.get("steps_he", []), s.get("check", ""), s.get("kind", "step"), s["slug"], keep=s.get("keep", "")))
    except T.NotOwners as e: bad.append(f"seed {s['slug']}: {e}: take it out of owner_todo_seed.json and add its slug to owner_todo.RETIRED_SLUGS")
    except ValueError: bad.append(f"seed {s['slug']}: no check")
bad += [x for x in T.audit(built) if "no-check" not in x]
# (b) every code path that adds an item builds one with a check or a reason (the real builders, run with a fake console)
fk.rows.clear(); T._save({}); CM.http = fk.http; CM.conf = lambda: C
import credit_review as CR, login_watch as LW
CR._card("limit", "הקרדיט נגמר. עוד טקסט")
OA.OT.add(C, OA.card("infra", "o/i", 99, "צעד ידני", keep="account-click"), ctx())
LW.default_card({"title_he": "ההתחברות בוטלה", "steps_he": ["a"], "check": "cloud-login"})
import split.deploy_flip as DF
DF.default_todo("o/i")
import script_gate as SG
for r in opens():
    if not (r.get("check") or "").strip(): bad.append(f"todo {r['key']}: no-check")
# the script gate and the dot / owner_apply add through the CLI: their argument lists carry a check or a reason
for src, want in (("script_gate.py", '"--check", _script_check('), ("dot_ops.py", '"--no-check-why"'), ("owner_apply.py", '"--no-check-why"')):
    if want not in (HERE / src).read_text(encoding="utf-8"): bad.append(f"{src}: its owner_todo add has no check or reason")
if "OT.build" in (HERE / "watchdog.py").read_text(encoding="utf-8").split("def mission_tick")[1].split("def eta_text")[0]: bad.append("watchdog mission step: a stalled step is the orchestrator's, not an owner card (#5668)")
# (c) the console list itself: the open questions and merge cards; the declined head is the one expected finding, anything else would break the rule
qs_now = [qa, qb, qplain]
bad += [x for x in T.audit([], None, qs_now, {f"7:{H1}"}) if x != "question card1: declined"]
assert not bad, "the Needs-you list would hold items that break the rule:\n" + "\n".join(bad)
# and the audit really fails on each rule, per source
assert T.audit([], None, [qa, qb, qdup], {f"7:{H1}"}) == ["question card1: declined", "question card2b: duplicate"]
assert sorted(T.audit([{"key": "t1", "check": "", "status": "open", "why": {"keep": "secret"}}], None, [qa], {f"7:{H1}"})) == ["question card1: declined", "step t1: no-check"]
print("ok #4083 needs-you list")

# ---------------- 6. #5668: a card appears only when it is a KEEP item that no agent can do ----------------
import owner_why as OW
_live = OR.load_registry; _E = lambda i, kind, status, reason, **k: dict({"id": i, "file": i + "_x.py", "kind": kind, "status": status, "reason": reason}, **k)
_ag, _re, _ow, _op = _E("t1", "pc-setting", "pending", "x"), _E("t2", "owner-only", "retired", "settings"), _E("t3", "owner-only", "pending", "delete"), _E("t4", "owner-only", "pending", "settings", optional=True)
OR.load_registry = lambda path=None: _live(path) + [_ag, _re, _ow, _op]      # our own entries: a live script that changes its status never breaks this part
def refused(**k):
    a = dict(project="infra", repo="o/i", issue=1, title="צעד", steps="a", check="", no_check_why="r"); a.update(k)
    try: T.build(**a)
    except T.NotOwners as e: return str(e)
    return ""
# no kind, an unknown kind, and the kinds the agents decide: refused with the same line as a question
for k in ("", "because", *OW.DECIDED): assert OW.REFUSAL in refused(keep=k), k
for k in OW.KEEP:
    if k not in OW.DECIDED: assert refused(keep=k) == "", k
i5 = T.build("infra", "o/i", 1, "t", "a", "secret:X", keep="secret"); assert i5["why"] == {"keep": "secret", "why_you": OW.KEEP["secret"]}, i5
# the CLI: --keep, else exit 2 and nothing on the list
fk.rows.clear(); T._save({}); _err = __import__("io").StringIO(); _add = ["add", "--project", "infra", "--repo", "o/i", "--title", "x", "--steps", "a", "--check", "secret:X"]
with contextlib.redirect_stderr(_err): assert T.main(_add) == 2 and OW.REFUSAL in _err.getvalue() and not opens()
assert T.main(_add + ["--keep", "secret"]) == 0 and len(opens()) == 1
# optional steps (the two reported cards: the USB backup key, script 5273) and scripts the agents run are never his, whatever kind they name
assert "optional" in refused(keep="secret", title="לשמור מפתח גיבוי על דיסק-און-קי (לא חובה)") and "optional" in refused(keep="secret", steps="Optional: copy the key")
assert "optional" in refused(keep="settings", check="script-done:" + _op["file"]) and refused(keep="settings", check="script-done:5273_blocked_by_wording.py"), "script 5273 makes no card"
assert "agents" in refused(keep="settings", check="script-done:" + _ag["file"]), _ag
assert T.build("infra", "o/i", 1, "t", "a", "script-done:" + _ag["file"], keep="settings", gate_refused=True), "the script gate refused it: then it is his"
assert "obsolete" in refused(keep="settings", check="script-done:" + _re["file"]), _re
# an owner-only script brings its own kind from the registry
assert T.build("infra", "o/i", 1, "t", "a", "script-done:" + _ow["file"])["why"]["keep"] == "delete"

# old cards on the console: the tick retires what is not his, silently for him and with ONE line to the orchestrator; what is his stays
fk.rows.clear(); T._save({}); sent.clear(); told = []; T.TELL = lambda key, text: told.append((key, text))
T.SEED = Path(TMP) / "empty.json"; T.SEED.write_text("[]")
def old(slug, title, check, issue=None, **k): fk.rows["infra:o.i:" + slug] = dict({"key": "infra:o.i:" + slug, "project": "infra", "repo": "o/i", "issue": issue, "kind": "step", "title_he": title, "steps_he": ["a"], "check": check, "status": "open", "created_at": NOW * 1000}, **k)
old("usb", "מפתח גיבוי על דיסק-און-קי", "none"); old("s5273", "ניסוח", "script-done:5273_blocked_by_wording.py"); old("agent", "הרצה", "script-done:" + _ag["file"]); old("gone", "ישן", "script-done:" + _re["file"])
old("dropped-work", "סוד ישן", "secret:OLD", 70, why={"keep": "secret"}); old("done-work", "סוד", "secret:NEW", 71, why={"keep": "secret"}); old("dup-work", "סוד כפול", "secret:DUP", 72, why={"keep": "secret"})      # 72: the step lives on in the other issue
old("legacy-secret", "סוד בלי סוג", "secret:LEG"); old("tapped", "נגמר", "none", tap_at=NOW * 1000)
old("settings-text", "הגדרה", "none", why={"why_you": OW.KEEP["settings"]})        # a console that does not know the kind `settings` yet gives back only the text
_iss = {"repos/o/i/issues/70": (0, {"state": "closed", "state_reason": "not_planned"}), "repos/o/i/issues/71": (0, {"state": "closed", "state_reason": "completed"}), "repos/o/i/issues/72": (0, {"state": "closed", "state_reason": "duplicate"})}
T.tick(now=NOW + 9000, send=sent.append, ctx=ctx(_iss), c=C)
st6 = {k.split(":")[-1]: (r["status"], r.get("done_by")) for k, r in fk.rows.items()}
assert {k for k, v in st6.items() if v == ("dropped", "retired")} == {"usb", "s5273", "agent", "gone", "dropped-work"}, st6
assert {k for k, v in st6.items() if v[0] == "open"} == {"done-work", "dup-work", "legacy-secret", "settings-text"} and st6["tapped"] == ("done", "owner"), st6
assert len(told) == 5 and [m for m in sent if m.startswith("✓")] == ["✓ נגמר"], (told, sent)
assert T.audit(opens(), ctx()) == [], T.audit(opens(), ctx())
T.tick(now=NOW + 9100, send=sent.append, ctx=ctx(_iss), c=C); assert len(told) == 5, "told once"
# a console that did not take the close: open, tried again, a failure of the tick
old("usb2", "עוד מפתח", "none"); _h = CM.http; CM.http = lambda m, u, k, b=None: (503, {}) if "todo-done" in u else fk.http(m, u, k, b)
assert T.tick(now=NOW + 9200, send=sent.append, ctx=ctx(_iss), c=C) is True and len(told) == 5; CM.http = _h
T.tick(now=NOW + 9300, send=sent.append, ctx=ctx(_iss), c=C); assert len(told) == 6
# the audit names each kind of card that breaks the rule
fk.rows.clear(); old("nokeep", "x", "none"); old("opt", "x (optional)", "secret:X"); old("ag", "x", "script-done:" + _ag["file"])
_a = T.audit(opens()); assert len(_a) == 3 and any("not an owner" in x for x in _a) and any("optional" in x for x in _a) and any("agents" in x for x in _a), _a
# every seed entry follows the rule, and no two of one repo ask the same check (the duplicate repo-settings card)
_bad = [x for x in T.audit([T.seed_item(s, "o/" + s["project"]) for s in seed])]
assert not _bad, "seed cards that are not the owner's:\n" + "\n".join(_bad)
assert T.same_step(T.build("infra", "o/i", 1, "הגדרות", "a", "branch-rule:n", keep="settings", slug="b1"), T.build("infra", "o/i", 2, "כלל ענף", "a", "branch-rule:n", keep="settings", slug="b2")), "one real check = one step, whatever the words"
# a seed twin of a step that was dropped is not added again
fk.rows.clear(); T._save({}); old("first", "הגדרות", "branch-rule:n", why={"keep": "settings"}); fk.rows["infra:o.i:first"]["status"] = "dropped"
T.SEED.write_text(json.dumps([{"project": "infra", "slug": "second", "title_he": "כלל ענף", "steps_he": ["a"], "check": "branch-rule:n", "keep": "settings"}]))
T.seed(C, ctx(), {"projects": {"infra": {"repos": ["o/i"]}}}); assert not opens(), opens()
# OWNER-ACTION needs a kind (OWNER-KEEP, or its registered owner script's): none = no card, ONE line to the orchestrator
told.clear(); fk.rows.clear(); T._save({}); T.SEED.write_text("[]")
def scan6(body):
    pr6 = {"number": 5, "title": "t", "body": body, "labels": [], "user": {"login": "igalgerman"}, "updated_at": "u"}
    return OA.scan(C, "o/i", "infra", lambda p: (0, {"items": [pr6]}) if p.startswith("search/") else (0, []), now=NOW)
assert scan6("OWNER-ACTION: צעד כלשהו") == {"added": 0, "exists": 0, "none": 0, "refused": 1} and not opens() and len(told) == 1, told
assert scan6("OWNER-ACTION: צעד כלשהו\nOWNER-KEEP: secret")["added"] == 1 and opens()[0]["why"]["keep"] == "secret"
# self-managed: the '✓' lines wait for the one daily round
import owner_auto
fk.rows.clear(); T._save({"seen": []}); sent.clear(); _sm = owner_auto.self_managed; owner_auto.self_managed = lambda home=None: True
import israel_time as IL6
_n = NOW + 20000
while IL6.now_il(_n).hour != 12: _n += 3600
T._save({"seen": [], "daily_day": IL6.now_il(_n).strftime("%Y-%m-%d"), "weekly": IL6.now_il(_n).strftime("%G-%V")})
old("closing", "סוד שנוסף", "secret:NEW", why={"keep": "secret"}); _sec = {"repos/o/i/actions/secrets?per_page=100": (0, {"secrets": [{"name": "NEW"}]})}
T.tick(now=_n, send=sent.append, ctx=ctx(_sec), c=C); assert not opens() and sent == [], sent
T.tick(now=_n + 86400 - 3 * 3600, send=sent.append, ctx=ctx(), c=C); assert len(sent) == 1 and "✓ סוד שנוסף" in sent[0], sent
T.tick(now=_n + 86400, send=sent.append, ctx=ctx(), c=C); assert len(sent) == 1, "told once"
owner_auto.self_managed = _sm
# the console keeps every kind (`settings` was dropped by its own list)
_rx = re.search(r"keep:/\^\((.*?)\)\$/", (HERE.parent / "console" / "console_part.js").read_text(encoding="utf-8")).group(1).split("|")
assert set(_rx) == set(OW.KEEP), (set(OW.KEEP) - set(_rx))
print("ok #5668 only what is the owner's")

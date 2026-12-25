"""#4713 one owner-answer function for the inspector chat, the Dot, the Claude app and the console. Fakes only (no gh, no Slack, no D1).
Run: python3 tools/runner/test_owner_approve_4713.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
import fakegh; fakegh.install()
import json, sys
sys.argv.append("--dry-run")
import qwin as QW, merge_ok as MOK, dot_exec as X, console_now as CN

HEAD = "a" * 40
def card(key, pr, extra=""): return {"key": key, "window": f"#{pr}", "gates": [pr], "text": f"{MOK.PREFIX} merge-ok PR #{pr} head {HEAD} {extra}"}
CARDS = [card("kA", 101), card("kB", 102), card("kP", 103, "הרשאה חדשה לכלל הרשאות"), {"key": "kQ", "window": "#9", "gates": [9], "text": "שאלה רגילה?"}]
QW.OQ.open_list = lambda gh=None: [dict(c) for c in CARDS]
QW.log = lambda m: None
recorded = []
QW._record = lambda key, text, quote, via: (recorded.append((key, text, quote, via)) or (0, "recorded: in force at once"))
QW.is_inspector = lambda *a: True; QW._chain = lambda: []; QW.live_terminals = lambda: []; QW._inspector_dir = lambda: ""

def fresh(): recorded.clear()

# the inspector chat path ends in the SAME core (_record) as the others
fresh(); rc, _ = QW.owner_answer("inspector", "101", "approve", "אשר את 101"); assert rc == 0 and recorded == [("kA", MOK.OK, "אשר את 101", "inspector")], recorded
# a PR number with # and a PR url both resolve
fresh(); assert QW.owner_answer("app", "#102", "approve", "approve 102", verified=True)[0] == 0 and recorded[0][0] == "kB" and recorded[0][3] == "app"
fresh(); assert QW.owner_answer("console", "https://github.com/o/r/pull/101", "approve", "ok", verified=True)[0] == 0 and recorded[0][0] == "kA"
# 'all' = every merge-OK card; never a permission card, never a plain question
fresh(); QW.owner_answer("console", "all", "approve", "approve all", verified=True); assert [r[0] for r in recorded] == ["kA", "kB"], recorded
# #4820 (owner 19 Dec, #4788): the app channel has the inspector chat's power: "all" = every merge-OK card, never a permission card
for r in ("all", "#all", "##all", " # ALL ", "All"):
    fresh(); rc, _ = QW.owner_answer("app", r, "approve", "approve all", verified=True); assert rc == 0 and [x[0] for x in recorded] == ["kA", "kB"] and all(x[3] == "app" for x in recorded), (r, recorded)
fresh(); QW.owner_answer("console", "##all", "approve", "approve all", verified=True); assert [r[0] for r in recorded] == ["kA", "kB"], recorded      # other channels: same normal form, still works
fresh(); assert QW.owner_answer("app", "kA", "approve", "approve", verified=True)[0] == 0 and recorded[0][0] == "kA"      # app: a merge-OK card key
for w in ("Permissions", "allowed tools list", "deny rule", "settings change", "הרשאות", "היתר חדש", "הגדרות"):
    CARDS.append(card("kW", 104, w)); fresh(); rc, _ = QW.owner_answer("app", "104", "approve", "approve", verified=True); CARDS.pop(); assert rc == 1 and not recorded, w
# 'approve' maps to the merge-OK option; anything else passes through unchanged (the core refuses a non-option)
fresh(); QW.owner_answer("app", "101", "banana", "x", verified=True); assert recorded[0][1] == "banana"
# an unverified caller (Dot / app / console) records nothing
for ch in ("dot", "app", "console"):
    fresh(); rc, msg = QW.owner_answer(ch, "101", "approve", "approve", verified=False); assert rc == 1 and not recorded and "verify" in msg
# the owner's quote is required
for q in ("", "  ", "x" * 501):
    fresh(); assert QW.owner_answer("app", "101", "approve", q, verified=True)[0] == 2 and not recorded
# unknown channel / no such card
assert QW.owner_answer("fax", "101", "approve", "q", verified=True)[0] == 2
fresh(); assert QW.owner_answer("app", "999", "approve", "q", verified=True)[0] == 1 and not recorded
# permission-rule card: never from the Dot; from the inspector / app / console only when the quote names it
fresh(); rc, msg = QW.owner_answer("dot", "103", "approve", "approve הרשאה", verified=True); assert rc == 1 and not recorded and "never through the Dot" in msg
fresh(); rc, _ = QW.owner_answer("app", "103", "approve", "approve", verified=True); assert rc == 1 and not recorded
fresh(); rc, _ = QW.owner_answer("app", "103", "approve", "אני מאשר את הרשאה 103", verified=True); assert rc == 0 and recorded[0][0] == "kP"      # #4820 app: named = recorded, like the inspector
fresh(); rc, _ = QW.owner_answer("app", "all", "approve", "approve all הרשאה", verified=True); assert [x[0] for x in recorded] == ["kA", "kB"], recorded      # 'all' never takes a permission card, even named
fresh(); rc, _ = QW.owner_answer("console", "103", "approve", "אני מאשר את הרשאה 103", verified=True); assert rc == 0 and recorded[0][0] == "kP"

# #4820: the app channel and the inspector chat give the SAME result for the same inputs (each card kind); the Dot stays stricter
CASES = [("101", "אשר את 101"), ("https://github.com/o/r/pull/102", "ok"), ("kA", "approve"), ("all", "approve all"), ("#all", "אשר הכל"),
         ("103", "approve the permission 103"), ("103", "אני מאשר את הרשאה 103"), ("103", "approve 103"), ("kQ", "approve"), ("999", "approve"), ("nokey", "approve"), ("101", "")]
for ref, quote in CASES:
    res = {}
    for ch in ("inspector", "app"):
        fresh(); rc, msg = QW.owner_answer(ch, ref, "approve", quote, verified=True); res[ch] = (rc, msg, [x[:3] for x in recorded])
    assert res["inspector"] == res["app"], (ref, quote, res)
fresh(); assert QW.owner_answer("dot", "103", "approve", "approve the permission 103", verified=True)[0] == 1 and not recorded      # Dot unchanged: never a permission card

# Dot path: needs the owner's own typed message (owner_said), then the same function
fresh(); r = X.execute('APPROVE 101 "approve 101"', owner_said=lambda q: True, alarm=lambda m: None); assert r[0] == "ok" and recorded[0][3] == "dot", r
fresh(); r = X.execute('APPROVE 101 "approve 101"', owner_said=lambda q: False, alarm=lambda m: None); assert r[0] == "no" and not recorded
fresh(); r = X.execute('APPROVE 101 "approve 101"', owner_said=None, alarm=lambda m: None); assert r[0] == "no" and not recorded
fresh(); r = X.execute('APPROVE 103 "approve הרשאה"', owner_said=lambda q: True, alarm=lambda m: None); assert r[0] == "no" and not recorded

# #5925 the Dot's approval is bound to what the owner typed: it names the thing approved, says yes, and counts once
def dot(ref, quote): fresh(); return X.execute(f'APPROVE {ref} "{quote}"', owner_said=lambda q: True, alarm=lambda m: None)[0]
for ref, quote in (("101", "yes please do it"), ("101", "approve 1015"), ("all", "approve 101"), ("102", "look at 102"), ("102", "do not approve 102"), ("102", "לא לאשר 102"), ("kB", "approve it now")):
    assert dot(ref, quote) == "no" and not recorded, (ref, quote)
for ref, quote in (("102", "don’t approve 102"), ("102", "don't approve 102"), ("102", "can't approve 102 yet"), ("102", "can’t approve 102"), ("102", "is 102 ok?"), ("102", "approve 102?"), ("102", "approve 102 later"),
                   ("102", "ok but not 102"), ("102", "approve 101 102"), ("102", "אל תאשר את 102"), ("102", "כן? 102"), ("all", "all tests are ok"), ("all", "approve all?"), ("all", "approve all but 102")):
    assert dot(ref, quote) == "no" and not recorded, (ref, quote)
for ref, quote in (("102", "approve 102"), ("#102", "OK, approve PR #102."), ("102", "Yes 102!"), ("102", "תאשר את 102"), ("102", "מאושר 102"), ("102", "כן, מאשר את ה-PR 102"), ("kB", "approve kB"),
                   ("https://github.com/o/r/pull/102", "approve https://github.com/o/r/pull/102"), ("all", "תאשר הכל"), ("all", "אשר את כולם")):
    assert X.bound(QW.norm_ref(ref), quote) == "", (ref, quote)
assert dot("102", "אשר את 102") == "ok" and recorded[0][0] == "kB"
assert dot("102", "אשר את 102") == "no" and not recorded, "the same words approve once"
assert dot("all", "approve all") == "ok" and [r[0] for r in recorded] == ["kA", "kB"]

# app + console path: the queued `approve` command of the answer-key door runs the same function
fresh(); arg = json.dumps({"ref": "102", "quote": "approve 102", "channel": "app"})
ok, msg = CN.run_cmd({"cmd": "approve", "arg": arg, "id": 1}, None, 0); assert ok and recorded[0][0] == "kB" and recorded[0][3] == "app", (ok, msg)
fresh(); ok, _ = CN.run_cmd({"cmd": "approve", "arg": "not json", "id": 2}, None, 0); assert not ok and not recorded
fresh(); ok, _ = CN.run_cmd({"cmd": "approve", "arg": json.dumps({"ref": "102", "quote": "q", "channel": "inspector"}), "id": 3}, None, 0); assert ok and recorded[0][3] == "console"   # a queued command can never claim the inspector channel
print("test_owner_approve_4713: OK")

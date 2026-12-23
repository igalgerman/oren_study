"""#193 owner questions: one post per window+question, from fake watchdog screens. Run: python3 tools/runner/test_owner_q.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import json, re, sys, tempfile, time
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R
import owner_q as OQ
import watchdog as W
import alerts; alerts.state_of = lambda n: "live"   # #844: alarms go through alerts.py; the orchestrator counts as live, the tests fake W.tell

tmp = Path(tempfile.mkdtemp())
OQ.CARD_CHECK = False      # #3737: these tests are about older behaviour; the card fields are tested in test_owner_card.py
OQ.STATE = tmp / "owner_q.json"
OQ.READ_SLEEP = lambda s: None   # #2127: the read-retry waits are real seconds otherwise (~70 s of this file)
OQ.CACHE = tmp / "owner_q_comments.json"; OQ.CACHE_TTL = 0   # #912: old sections read fresh every time; the #912 section turns the 60 s cache on
_lt = time.localtime                   # #207: Windows rejects negative times; fail the same way on Linux
def _win_localtime(t=None):
    if t is not None and t < 0: raise OSError(22, "Invalid argument")
    return _lt() if t is None else _lt(t)
time.localtime = _win_localtime

from fake_gh import FakeGH   # shared fake gh

def posts(g): return [c for i in g.issues.values() for c in i["comments"] if OQ.KEY_RE.search(c["body"])]

# ---- the watchdog part: fake herdr screens -> one post per question ----
g = FakeGH()
OQ.GH = g                              # the watchdog posts through the fake gh
screens = {"issue-5": "● working\n● QUESTION: PR #5: להוסיף מפתח סודי? המלצה: כן (כן / לא)\n", "review-7": "● review\n● QUESTION: Is the nikud on שָׁלוֹם right? (yes / no)\n",
           "intake-9": "grill\n● QUESTION: לכמה גילאים?\n", "issue-6": "Allow this command?\n❯ 1. Yes\n  2. No, tell Claude\n"}
status = {"issue-5": "idle", "review-7": "done", "intake-9": "idle", "issue-6": "blocked"}
told = []
W.screen_text = lambda n: screens[n]
W.tell = W._send_orch = told.append
W.pin = lambda t, on: None
W.R.should_park = lambda *a: False
ts = lambda: [{"name": n, "status": status[n], "state": "live"} for n in screens] + [{"name": "orchestrator", "state": "live"}]
clock = [time.time()]              # #207: a real time, so later time.localtime(now - days) stays positive
start = clock[0]
W.time.time = lambda: clock[0]
for k in range(4):                     # four watchdog ticks, 60 s apart: the same screens
    W.check_windows(ts()); clock[0] += 60
issue = next(iter(g.issues))
assert g.issues[issue]["title"] == OQ.TITLE and g.issues[issue].get("pinned"), g.issues
args = g.issues[issue]["args"]; assert args[args.index("--assignee") + 1] == "igalgerman", args
p = posts(g)
assert len(p) == 4, [c["body"] for c in p]                     # one post per window+question, no duplicates over 4 ticks
by = {re.search(r"\*\*(#\d+)\*\*", c["body"])[1]: c["body"] for c in p}
assert "לשנות את הצבע" not in by["#5"] and "QUESTION:" not in by["#5"]       # #877: no question text on GitHub
assert "תגובת אמוג׳י" in by["#5"] and "דף השאלה" in by["#5"] and "אורקסטרטור" in by["#5"]       # #3054: a reaction or the question page counts directly; a written reply goes through the orchestrator
assert "שָׁלוֹם" not in by["#7"] and "`review-7`" in by["#7"] and "#9" in by
assert "Yes" not in by["#6"] and "tell Claude" not in by["#6"]
_tx = {q["window"]: q["text"] for q in OQ.open_list(g)}                      # the text comes from the private local store
assert "PR #5: להוסיף מפתח סודי? המלצה: כן (כן / לא)" in _tx["#5"] and OQ.FALLBACK_HE in _tx["#7"], _tx
assert clock[0] - start <= 240 and all(any(f"#{n}" in t or f"-{n}" in t for t in told) for n in (5, 7, 9, 6)), told
assert all("NEW OWNER QUESTION" in t and "console card" in t and "PushNotification" not in t for t in told), told
assert sum("issue-5" in t for t in told) == 1                  # the orchestrator is told once per question
# blocked menu seen for under 90 s: nothing posted yet (the runner answers short menus at once)
g2 = FakeGH(); OQ.STATE = tmp / "b.json"
OQ.GH = g2
W.waiting_since.clear(); W.told.clear()
screens2 = {"issue-8": "Allow?\n❯ 1. Yes\n"}; W.screen_text = lambda n: screens2[n]
W.check_windows([{"name": "issue-8", "status": "blocked", "state": "live"}]); assert posts(g2) == []
clock[0] += 60; W.check_windows([{"name": "issue-8", "status": "blocked", "state": "live"}]); assert posts(g2) == []
clock[0] += 60; W.check_windows([{"name": "issue-8", "status": "blocked", "state": "live"}]); assert len(posts(g2)) == 1   # within 2 minutes
# a new question in the same window is posted again; gh down -> retried on the next tick
_k8 = OQ.open_list(g2)[0]["key"]; assert OQ.mark_answered(_k8, "כן", gh=g2)   # #902: the first question is answered; only then a new one on the same issue is a new decision
screens2["issue-8"] = "● QUESTION: PR #8: למחוק את הסוד? המלצה: כן\n"; g2.fail = True
W.check_windows([{"name": "issue-8", "status": "idle", "state": "live"}]); g2.fail = False; assert len(posts(g2)) == 1
W.check_windows([{"name": "issue-8", "status": "idle", "state": "live"}]); assert len(posts(g2)) == 2
W.check_windows([{"name": "issue-8", "status": "idle", "state": "live"}]); assert len(posts(g2)) == 2
# lost state file: the key in the issue comments still prevents a duplicate
OQ.STATE.unlink(); OQ._save({"issue": next(iter(g2.issues)), "posted": []})
W.check_windows([{"name": "issue-8", "status": "idle", "state": "live"}]); assert len(posts(g2)) == 2
print("ok owner_q watchdog")

# ---- open / answered (dashboard + orchestrator) ----
cs = g.issues[issue]["comments"]
qs = OQ.open_questions(cs)
assert [q["window"] for q in qs] == ["#5", "#7", "#9", "#6"] and qs[0]["url"], qs
k5, k7 = qs[0]["key"], qs[1]["key"]
assert OQ.mark_answered(k5, "כחול", gh=g)
cs[1]["reactionGroups"] = [{"content": "THUMBS_UP", "users": {"totalCount": 1, "nodes": [{"login": "igalgerman"}]}}]       # the owner reacted: answered too
assert [q["window"] for q in OQ.open_questions(cs)] == ["#9", "#6"]
# the owner replies in the issue -> the orchestrator is told once, with the open questions
OQ.STATE = tmp / "owner_q.json"; told.clear()
OQ.answers_tick(told.append, gh=g); assert told == []                                   # nothing new since last time
cs.append({"body": "ירוק, ו-9 עד 11", "url": "u", "reactionGroups": []})
OQ.answers_tick(told.append, gh=g); OQ.answers_tick(told.append, gh=g)
assert len(told) == 1 and "ירוק, ו-9 עד 11" in told[0] and "#9" in told[0] and "#5" not in told[0].split("Open questions:")[1], told
# dashboard: 'Needs you' lists the open questions with text and link
import dashboard as D
now = time.time()
m = D.model([{"number": 1, "title": "t", "state": "OPEN", "labels": [], "createdAt": "2026-11-25T08:00:00Z", "closedAt": None, "body": ""}], [], [], now)
m["questions"] = OQ.open_list(g); m["ov"] = D.oversight("", now, now, "", now, now);
assert "Needs you (question): #9 לכמה גילאים?" in D.text(m) and cs[2]["url"] in D.text(m), D.text(m)
pg = D.page(m); assert "Needs you: open questions" in pg and "לכמה גילאים?" in pg and f'href="{cs[2]["url"]}"' in pg
print("ok owner_q open/answered/dashboard")
# #211: the tool posts under the owner's own account -> its posts carry a hidden marker and are never counted as his answer
told.clear()
assert OQ.post("orchestrator", "QUESTION: NEEDS YOU: add the Cloudflare token as a GitHub secret", gh=g)
assert OQ.mark_answered(qs[2]["key"], "done", gh=g)
assert all(OQ.MARK in c["body"] for c in cs[-2:]), cs[-2:]
OQ.answers_tick(told.append, gh=g); assert told == [], told
cs.append({"body": OQ.MARK + "\nNEEDS YOU (blocks deploys): a tool note without a key", "url": "u", "reactionGroups": []})
OQ.answers_tick(told.append, gh=g); assert told == [], told
cs.append({"body": "כן, הוספתי", "url": "u", "reactionGroups": []})                      # a real owner reply (no marker)
OQ.answers_tick(told.append, gh=g); assert len(told) == 1 and "כן, הוספתי" in told[0] and "Cloudflare" not in told[0].split("Open questions:")[0], told
print("ok owner_q #211 own posts are not answers")
# #469: GitHub limited for BOTH identities -> a question post returns within 10 s (no 60 s sleeps) and is never lost:
# it is queued and the watchdog's answers_tick posts it once GitHub answers again
import ghcache as GC, ghauth
class _P:
    def __init__(self, rc, out): self.returncode, self.stdout, self.stderr = rc, out, ""
clk, slept = [0.0], []
real = (R.subprocess.run, ghauth.token, GC._clock, GC.time.sleep, OQ.GH)
R.subprocess.run = lambda cmd, **k: _P(1, "GraphQL: API rate limit already exceeded for installation ID 186191764")
ghauth.token = lambda *a, **k: "ghs_app"
GC._clock = lambda: clk[0]
GC.time.sleep = lambda s: (slept.append(s), clk.__setitem__(0, clk[0] + s))
OQ.GH = R.gh
try:
    assert OQ.post("issue-77", "QUESTION: PR #77: למחוק את הסוד, כן או לא? המלצה: כן") is None
    assert sum(slept) <= 10, slept
    slept.clear()
    assert OQ.main(["ask", "#78", "צבע?", "--why", "בדיקה", "--keep", "judgment"]) == 0, "ask: queued, not an error"
finally:
    R.subprocess.run, ghauth.token, GC._clock, GC.time.sleep, OQ.GH = real
    GC.LIMITED.unlink(missing_ok=True)
assert sum(slept) <= 10, slept
assert [p["window"] for p in OQ._state().get("pending", [])] == ["issue-77", "#78"], OQ._state()
OQ.answers_tick(told.append, gh=g)
assert not OQ._state().get("pending") and any("למחוק את הסוד" in t["text"] for t in OQ._state()["texts"].values()) and any("צבע?" in t["text"] for t in OQ._state()["texts"].values()), "posted later"
print("ok owner_q #469 a limited GitHub never blocks a question > 10 s, and it is posted later")

# #608: an owner gate (design approved, merge OK, release OK) counts only through the owner channel = an owner_q answer record
# (question page via qwin.answer, or a reaction on the question in #205), never a free comment text
QK = OQ.key_of("remote-64", "QUESTION: design ok?")
qcs = [{"body": OQ.body(QK, "remote-64", "QUESTION: design ok?"), "reactionGroups": []},
       {"body": OQ.body("1" * 12, "remote-65", "QUESTION: other?"), "reactionGroups": []}]
bot = [{"body": "design approved (owner, 27 Nov, via cloud session)\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"},
       {"body": "design approved"}, {"body": "HOLD (owner-merge) on PR #557"},
       {"body": f"OWNER ANSWER (question window, owner-q:{QK}): approved"}]                # typed text without the record mark
assert OQ.gate(64, bot, qcs) == [], "a bot comment 'design approved' -> gate still closed"
assert OQ.gate(64, bot + [{"body": OQ.answer_body(QK, "מאושר")}], qcs) == ["מאושר"], "an owner_q answer -> gate open"
assert OQ.gate(64, [{"body": OQ.answer_body("1" * 12, "x")}], qcs) == [], "a record of another issue's question does not count"
assert OQ.gate(64, [{"body": OQ.answer_body("2" * 12, "x")}], qcs) == [], "a record with no such question does not count"
qcs[0]["reactionGroups"] = [{"content": "THUMBS_UP", "users": {"totalCount": 1, "nodes": [{"login": "igalgerman"}]}}]        # the owner reacted in #205
assert OQ.gate(64, bot, qcs) == ["reaction THUMBS_UP"]
# the CLI reviewers and the runner use: `owner_q.py gate <n>` reads both issues, exit 0 = open
g3 = FakeGH(); OQ.STATE = tmp / "owner_q_gate.json"; OQ.GH = g3
g3.issues[205] = {"title": OQ.TITLE, "comments": [dict(c, reactionGroups=[]) for c in qcs]}; g3.issues[64] = {"title": "x", "comments": list(bot)}
import io, contextlib
class _Out(io.StringIO):
    def reconfigure(self, **k): pass
out = _Out()
with contextlib.redirect_stdout(out): rc = OQ.main(["gate", "#64"])
assert rc == 1 and "CLOSED" in out.getvalue(), out.getvalue()
g3.issues[64]["comments"].append({"body": OQ.answer_body(QK, "כן")})
out = _Out()
with contextlib.redirect_stdout(out): rc = OQ.main(["gate", "64"])
assert rc == 0 and "OPEN" in out.getvalue() and "כן" in out.getvalue(), out.getvalue()
print("ok owner_q #608 owner gate only through an owner_q answer record")

# #636: the merge gate. An issue is owner-gated when an owner question about it exists (any window but its own reviewer's
# PURPLE: hold parks the issue, merge-safe merges by design). Gated + gate CLOSED -> never merge; gated + OPEN or not gated -> fine.
qcs2 = [{"body": OQ.body(QK, "remote-64", "QUESTION: design ok?", gates=[64]), "reactionGroups": []},
        {"body": OQ.body("4" * 12, "remote-65", "QUESTION: how do I get the play-log key?"), "reactionGroups": []},
        {"body": OQ.body("3" * 12, "review-66", "QUESTION: blue or green?"), "reactionGroups": []}]
assert OQ.merge_state(64, bot, qcs2) == "closed", "#557: the owner's #64 question unanswered + a bot 'design approved' -> closed"
assert OQ.merge_state(64, bot + [{"body": OQ.answer_body(QK, "כן")}], qcs2) == "open"
assert OQ.merge_state(65, [], qcs2) == "none", "no owner question about #65 -> not owner-gated"
assert OQ.merge_state(65, [], qcs2) == "none", "#739: an open plain access question (no gates marker) never closes the merge gate"
assert OQ.merge_state(66, [], qcs2) == "none", "a reviewer PURPLE question (merge-safe or hold) is not a merge gate"
assert OQ.merge_state(64, None, qcs2) == "error" and OQ.merge_state(64, [], None) == "error"
g4 = FakeGH(); OQ.STATE = tmp / "owner_q_merge.json"; OQ.GH = g4
g4.issues[205] = {"title": OQ.TITLE, "comments": [dict(c) for c in qcs2]}; g4.issues[64] = {"title": "x", "comments": list(bot)}; g4.issues[65] = {"title": "y", "comments": []}
assert OQ.merge_gate(64) == "closed" and OQ.merge_gate(65) == "none"
g4.fail = True; OQ.STATE = tmp / "owner_q_merge2.json"
assert OQ.merge_gate(64, sleep=lambda s: None) == "error", "GitHub unreadable -> error (the runner refuses)"
# #908: first read times out, second succeeds -> the gate is read (merge proceeds); timeouts grow, backoff between
g4.fail = True; slept, secs = [], []
_gr = OQ._gate_read
def _flaky(n, s_):
    secs.append(s_)
    if len(secs) == 2: g4.fail = False
    return _gr(n, s_)
OQ._gate_read = _flaky
assert OQ.merge_gate(64, sleep=slept.append) == "closed", "#908: a failed first read is retried"
assert secs == [OQ.GATE_TRIES[0], OQ.GATE_TRIES[1]] and min(secs) >= 60 and slept == [OQ.GATE_BACKOFF[0]], (secs, slept)   # #912: 60 s, not quick()
OQ._gate_read = _gr; g4.fail = False
print("ok owner_q #908 gate read retried with a longer timeout")
# #911: a rate-limited gate read waits for the reset and retries (never 'error' while a reset is near)
g4.fail = True; waits = []; _rw = OQ.ghcache.reset_wait; state_ = {"n": 0}
def _fake_reset(now=None):
    state_["n"] += 1
    if state_["n"] == 2: g4.fail = False
    return 90
OQ.ghcache.reset_wait = _fake_reset
assert OQ.merge_gate(64, sleep=waits.append) == "closed", "waited for the reset, then read"
assert 90 in waits, waits
OQ.ghcache.reset_wait = lambda now=None: 0; g4.fail = True
assert OQ.merge_gate(64, sleep=lambda s: None) == "error", "no reset pending: still error (the runner treats it as transient)"
OQ.ghcache.reset_wait = _rw; g4.fail = False
print("ok owner_q #911 gate read waits for the rate-limit reset")
print("ok owner_q #636 merge gate: gated + CLOSED never merges")

# #630: a question names the issue(s) it gates (owner_q.py ask --gates 64): gate #64 opens on its answer, whatever its window
GK = OQ.key_of("orchestrator", "QUESTION: building world design ok?")
gb = OQ.body(GK, "orchestrator", "QUESTION: building world design ok?", gates=[64])
assert "<!-- gates: #64 -->" in gb and OQ.gates_of(gb) == [64], gb
assert OQ.open_questions([{"body": gb, "url": "u"}])[0]["gates"] == [64]
gq = [{"body": gb, "reactionGroups": []}]
assert OQ.gate(64, [], gq) == [], "unanswered -> closed"
assert OQ.gate(64, [{"body": OQ.answer_body(GK, "approve")}], gq) == ["approve"], "answered from window 'orchestrator' gating #64 -> OPEN"
assert OQ.gate(65, [{"body": OQ.answer_body(GK, "approve")}], gq) == [], "it gates #64 only"
assert OQ.gate(64, [{"body": OQ.answer_body(GK, "approve")}], [{"body": OQ.body(GK, "orchestrator", "QUESTION: building world design ok?")}]) == [], "no gates marker -> not #64's"
gq[0]["reactionGroups"] = [{"content": "THUMBS_UP", "users": {"totalCount": 1, "nodes": [{"login": "igalgerman"}]}}]
assert OQ.gate(64, [], gq) == ["reaction THUMBS_UP"]
# #3105: `--gates` with no value (or no number) is a usage error (exit 2), never silently ignored; nothing is posted
for bad in (["ask", "orchestrator", "q?", "--gates"], ["ask", "orchestrator", "--gates", "q?"], ["ask", "orchestrator", "--gates", "x", "q?"]):
    bad = bad + ["--why", "בדיקה", "--keep", "judgment"]          # #3399: with the fields, so it is the usage error being tested, not the refusal
    gz = FakeGH(); OQ.STATE = tmp / "owner_q_gates0.json"; OQ.GH = gz; out = _Out()
    with contextlib.redirect_stdout(out): rc = OQ.main(bad)
    assert rc == 2 and "usage" in out.getvalue().lower() and not any(i["title"] == OQ.TITLE for i in gz.issues.values()), (bad, rc, out.getvalue())
# the CLI: ask --gates 64 posts the marker; gate #64 is OPEN after the answer record on #64
g4 = FakeGH(); OQ.STATE = tmp / "owner_q_gates.json"; OQ.GH = g4
out = _Out()
with contextlib.redirect_stdout(out): rc = OQ.main(["ask", "orchestrator", "building world design ok?", "--gates", "64", "--why", "בדיקה", "--keep", "judgment"])
qn = next(n for n, i in g4.issues.items() if i["title"] == OQ.TITLE)
assert rc == 0 and OQ.gates_of(g4.issues[qn]["comments"][-1]["body"]) == [64], g4.issues
g4.issues[64] = {"title": "x", "comments": [{"body": OQ.answer_body(GK, "approve")}]}
out = _Out()
with contextlib.redirect_stdout(out): rc = OQ.main(["gate", "#64"])
assert rc == 0 and "OPEN" in out.getvalue(), out.getvalue()
assert OQ.merge_state(64, [], [{"body": gb, "reactionGroups": []}]) == "closed", "#630+#636: an unanswered --gates 64 question gates the merge"
assert OQ.merge_state(64, [{"body": OQ.answer_body(GK, "approve")}], [{"body": gb, "reactionGroups": []}]) == "open"
# #3520: an unanswered merge-OK card of an OLD head must not close the gate once the approver approved the current head
_MK = "5" * 12; _H = "a" * 40
_mok = {"body": OQ.body(_MK, "remote-64", "merge-ok card", gates=[64]) + f"\nmerge-ok PR #9 head {_H}", "reactionGroups": []}
assert OQ.merge_state(64, [], [_mok]) == "closed", "default: an unanswered merge-ok card still closes the gate"
_OLD = "b" * 40; _mold = {"body": OQ.body(_MK, "remote-64", "merge-ok card", gates=[64]) + f"\nmerge-ok PR #9 head {_OLD}", "reactionGroups": []}
_mk2 = "6" * 12; _mother = {"body": OQ.body(_mk2, "remote-64", "merge-ok card", gates=[64]) + f"\nmerge-ok PR #8 head {_OLD}", "reactionGroups": []}
_MO = __import__("merge_ok"); _carry = _MO.carry_map; _MO.carry_map = lambda: {}
assert OQ.merge_state(64, [], [_mold], approver_ok=True, pr=9, head=_H) == "none", "#3520: older head of the same PR, unanswered: no gate"
assert OQ.merge_state(64, [], [_mok], approver_ok=True, pr=9, head=_H) == "closed", "#3520: an unanswered card of the CURRENT head still blocks"
assert OQ.merge_state(64, [], [_mold], approver_ok=True) == "closed", "#3520: no pr/head given: nothing is ignored"
assert OQ.merge_state(64, [], [_mother], approver_ok=True, pr=9, head=_H) == "none", "#4901: a merge-OK card of ANOTHER PR is no gate for this approved PR"
assert OQ.merge_state(64, [], [_mother], approver_ok=False, pr=9, head=_H) == "closed", "#4901: no approver approval: the sibling card still closes the gate"
assert OQ.merge_state(64, [], [_mother, {"body": gb, "reactionGroups": []}], approver_ok=True, pr=9, head=_H) == "closed", "#4901: an open non-merge question still closes it"
assert OQ.merge_state(64, [], [_mother, _mok], approver_ok=True, pr=9, head=_H) == "closed", "#4901: the same PR and head card still closes it"
assert OQ.merge_state(64, [{"body": OQ.answer_body(_MK, "לא")}], [_mold], approver_ok=True, pr=9, head=_H) == "closed", "#3520: an owner no on the old card still refuses"
assert OQ.merge_state(64, [], [_mold, {"body": gb, "reactionGroups": []}], approver_ok=True, pr=9, head=_H) == "closed", "#3520: an open non-merge owner question still refuses"
_MO.carry_map = lambda: {f"9:{_H}": _OLD}
assert OQ.merge_state(64, [], [_mold], approver_ok=True, pr=9, head=_H) == "closed", "#3520: a card of a head carried forward to this head is no old head: it blocks"
_MO.carry_map = _carry
assert OQ.merge_state(64, [], [_mold, _mok], approver_ok=True, pr=9, head=_H) == "closed", "#3520: new head: old card ignored but the new head's card gates"
assert OQ.merge_state(64, [], [_mok], pr=9, head=_H) == "closed", "default (no approver): unchanged"
assert "merge_ok" in open(OQ.__file__, encoding="utf-8").read() and "MERGE_MARK_RE" not in open(OQ.__file__, encoding="utf-8").read(), "#3520: one marker regex (merge_ok.MARK_RE)"
print("ok owner_q #630 gate opens on an answered question that gates #n, whatever its window")

# #696 every owner question is Hebrew and whole: an English text gets a short Hebrew version (the English original stays
# in the comment for the agents); a Hebrew text is left alone; a failed translation keeps the original; a multi-line
# question is read back in full (it was cut at the first line).
g5 = FakeGH(); OQ.STATE = tmp / "owner_q_he.json"; OQ.GH = g5
told = []
OQ.TRANSLATE = lambda t: (told.append(t), "הסוכן הקבוע לא רץ. התחבר מחדש.")[1]
OQ.post("#696a", "QUESTION: the hourly task does not run - re-login")
c = posts(g5)[-1]["body"]
assert told == ["the hourly task does not run - re-login"], told
qa = OQ.open_list(g5)[-1]
assert qa["text"] == "הסוכן הקבוע לא רץ. התחבר מחדש.", qa
assert qa["en"] == "the hourly task does not run - re-login", qa                       # #1233: the English original for the factory board
assert "the hourly task does not run" not in c, c                                       # #877: the original is not on GitHub either
OQ.post("#696b", "QUESTION: איזה צבע? 1) ירוק 2) כחול"); assert len(told) == 1, told        # Hebrew: no translation
assert OQ.open_list(g5)[-1]["en"] == ""         # #1233: no English original -> en ''
OQ.TRANSLATE = lambda t: None                                                           # translator down: original kept, still posted
OQ.post("#696c", "QUESTION: still english")
t = OQ.open_list(g5)[-1]["text"]
assert t.startswith(OQ.FALLBACK_HE) and "/issues/" in t and "still english" not in t, t     # #699: fixed Hebrew line, never English
assert "still english" not in posts(g5)[-1]["body"] and OQ.open_list(g5)[-1]["en"] == "still english"   # #877: the original is kept locally only
long_q = "שורה ראשונה.\nשורה שנייה ארוכה.\nשורה שלישית?"
OQ.post("#696d", "QUESTION: " + long_q)
assert OQ.open_list(g5)[-1]["text"] == long_q, "whole text, not cut"
# #2927: a question already in the issue comments (local state lost) is not translated again
OQ.TRANSLATE = lambda t: (told.append(t), "תרגום")[1]
OQ.post("#2927a", "QUESTION: translate me once"); n0 = len(told); assert n0 >= 1
s_ = OQ._state(); s_["posted"] = []; OQ._save(s_)
OQ.post("#2927a", "QUESTION: translate me once"); assert len(told) == n0, "translated again: %r" % told
OQ.TRANSLATE = None
print("ok owner_q #696 Hebrew question, whole text")

# #699 a slow or crashing translator never holds the tick longer than TR_TIMEOUT_S; the fallback Hebrew line is posted
import time
OQ.TR_TIMEOUT_S = 0.3
OQ.TRANSLATE = lambda t: (time.sleep(5), "late")[1]
g6 = FakeGH(); OQ.STATE = tmp / "owner_q_slow.json"; OQ.GH = g6
t0 = time.time(); OQ.post("#699a", "QUESTION: slow translator"); dt = time.time() - t0
assert dt < 2, dt
t = OQ.open_list(g6)[-1]["text"]
assert t.startswith(OQ.FALLBACK_HE) and "slow translator" not in t and "late" not in t, t
def boom(t): raise RuntimeError("x")
OQ.TRANSLATE = boom; OQ.post("#699b", "QUESTION: crashing translator")
assert OQ.open_list(g6)[-1]["text"].startswith(OQ.FALLBACK_HE)
OQ.TRANSLATE = lambda t: "תרגום טוב."; OQ.post("#699c", "QUESTION: fine")
assert OQ.open_list(g6)[-1]["text"] == "תרגום טוב."
OQ.TRANSLATE = None; OQ.TR_TIMEOUT_S = 15
print("ok owner_q #699 translation bounded, Hebrew fallback")

# #3222 (PR #697 note): the "PR waits for your merge" text is a note, never translated or sent as English: Hebrew or the fixed fallback
OQ.TRANSLATE = lambda t: "יש PR שמחכה למיזוג שלך."
assert OQ.hebrew_of("PR #7 waits for your merge") == "יש PR שמחכה למיזוג שלך."
OQ.TRANSLATE = lambda t: None
assert OQ.hebrew_of("PR #7 waits for your merge") == OQ.FALLBACK_HE
assert OQ.hebrew_of("PR #7 waits for your merge") != "PR #7 waits for your merge"
OQ.TRANSLATE = None
print("ok owner_q #3222 'PR waits for your merge' is Hebrew or the fallback")

# #803 inspector-chat answers: CLOSED without the bot's final marker, OPEN with it, CLOSED when not the App bot
CK = QK
qcs = [{"body": OQ.body(QK, "remote-64", "QUESTION: design ok?"), "reactionGroups": []}, {"body": OQ.body("1" * 12, "remote-65", "QUESTION: other?"), "reactionGroups": []}]
qcs2 = [qcs[0]]
qcs2[0] = {**qcs[0], "body": OQ.body(QK, "remote-64", "QUESTION: design ok?", gates=[64])}
rec = {"body": OQ.chat_answer_body(CK, "כן", "הוא אמר כן"), "author": {"login": "oren-study-bot"}}
fin = {"body": f"<!-- owner-answer-final:{CK} -->", "author": {"login": "oren-study-bot"}}
und = {"body": f"<!-- owner-answer-undo:{CK} -->", "author": {"login": "oren-study-bot"}}
as_owner = lambda c: {**c, "author": {"login": "igalgerman"}}
assert OQ.gate(64, [rec], qcs) == [], "chat record without the final marker = CLOSED"
assert OQ.gate(64, [rec, fin], qcs) == ["כן (inspector chat)"], "with the final marker = OPEN"
assert OQ.gate(64, [und, rec, fin], qcs) == ["כן (inspector chat)"], "an old undo record means nothing any more (#1360)"
assert OQ.gate(64, [as_owner(rec), fin], qcs) == [] and OQ.gate(64, [rec, as_owner(fin)], qcs) == [], "not written by the App bot = CLOSED (#800)"
assert OQ.gate(64, [{**rec, "author": {"login": "someone"}}, fin], qcs) == []
assert OQ.gate(64, [fin], qcs) == [], "a final marker alone is nothing"
assert OQ.gate(65, [rec, fin], qcs) == [], "a record for another issue's question does not count"
assert OQ.merge_state(64, [rec], qcs2) == "closed" and OQ.merge_state(64, [rec, fin], qcs2) == "open" and OQ.merge_state(64, [rec, fin, und], qcs2) == "open"
assert OQ.record_answer(rec["body"]) is None, "the old record pattern never matches a chat record"
assert OQ.chat_states([rec, und])[CK]["undo"] and not OQ.chat_states([rec, und, rec])[CK]["undo"] and not OQ.chat_states([und, rec])[CK]["undo"], "#1360: a legacy undo counts only after the last record"
assert not OQ.chat_states([rec, as_owner(und)])[CK]["undo"], "an undo marker not written by the App bot is nothing"
print("ok owner_q #803 inspector chat gate")

# #872: a record with `via` is still the same owner-answer record: the gate does not change
_b = OQ.answer_body("0123456789ab", "כן", "console")
assert "via console" in _b and OQ.record_answer(_b) == ("0123456789ab", "כן")
assert OQ.record_answer(OQ.answer_body("0123456789ab", "כן")) == ("0123456789ab", "כן")
print("ok owner_q answer record via")

# ---- #897: an owner answer is written only as the App, also while the App is rate limited ----
import remote as RM, ghauth, ghcache, subprocess as _sp
K1, K2 = OQ.key_of("#677", "QUESTION: gate?"), OQ.key_of("#9", "QUESTION: max_core?")
ghauth.token = lambda *a, **k: "APPTOK"
used = []
class _P:
    def __init__(self, rc, out): self.returncode, self.stdout, self.stderr = rc, out, ""
def _fake_run(cmd, env=None, **kw):
    used.append((env or {}).get("GH_TOKEN", "OWNER-LOGIN"))
    return _P(1, "API rate limit exceeded for installation. Retry-After: 1") if used[-1] == "APPTOK" else _P(0, "")
_real_run, _real_sleep = _sp.run, time.sleep
RM.subprocess.run = _fake_run; ghcache.time.sleep = lambda s: None
os.environ["GH_TOKEN"] = "OWNERTOK"; os.environ.pop(RM.APP_ONLY, None)
OQ._save({"issue": 205, "posted": []})
try:
    with ghcache.quick(5):
        assert OQ.post_app(677, f"OWNER ANSWER (question window, owner-q:{K1}): yes\n<!-- owner-answer:{K1} -->") is False
        assert OQ.post_app(677, "x", R.gh) is False and OQ.mark_answered(K2, "ok", R.gh) is False   # a caller's real gh is no fake: also App-only
finally: RM.subprocess.run = _real_run; ghcache.time.sleep = _real_sleep
assert used and set(used) == {"APPTOK"}, f"a write went out under another login: {used}"          # App rate limited: no owner-login write
os.environ.pop("GH_TOKEN", None)
# #2249: the App post goes by REST (not the GraphQL `gh issue comment`) and a failure leaves a log line with rc and reason
seen = []
def _fake_run2(cmd, env=None, **kw):
    seen.append(list(cmd)); return _P(1, "HTTP 502: boom bad gateway")
os.environ["GH_TOKEN"] = "OWNERTOK"; RM.subprocess.run = _fake_run2
try:
    with ghcache.quick(5): assert OQ.post_app(677, "x") is False
finally: RM.subprocess.run = _real_run; os.environ.pop("GH_TOKEN", None)
assert seen and seen[-1][1:3] == ["api", "-X"] and "/issues/677/comments" in " ".join(seen[-1]), f"REST post expected: {seen}"
assert "post_app" in OQ.LOG.read_text(encoding="utf-8") and "rc=1" in OQ.LOG.read_text(encoding="utf-8") and "boom" in OQ.LOG.read_text(encoding="utf-8")
# queued: nothing posted, the question is not open, not asked again, shown as answered-queued
OQ._save({"issue": 205, "posted": []}); OQ.queue_answer(677, f"OWNER ANSWER (question window, owner-q:{K1}): yes\n<!-- owner-answer:{K1} -->", now=1000.0)
OQ.queue_answer(205, f"ANSWERED owner-q:{K2} ok\n{OQ.MARK}", now=1000.0)
assert OQ.queued_keys() == {K1, K2}
g = FakeGH(); g.issues[205] = {"title": OQ.TITLE, "comments": [
    {"body": OQ.body(K1, "#677", "QUESTION: gate?"), "author": {"login": "igalgerman"}}, {"body": OQ.body(K2, "#9", "QUESTION: max_core?"), "author": {"login": "igalgerman"}}]}
assert OQ.open_list(g) == [], "answered, record queued: not open"
n_before = len(g.issues[205]["comments"]); OQ._save({**OQ._state(), "posted": []})
assert OQ._post("#677", "QUESTION: gate?", gh=g) == "" and len(g.issues[205]["comments"]) == n_before, "not asked again"
import io, contextlib
OQ.GH = g; buf = type('B', (io.StringIO,), {'reconfigure': lambda self, **k: None})()
with contextlib.redirect_stdout(buf): OQ.main(["open"])
assert "answered, record queued" in buf.getvalue() and K1 in buf.getvalue(), buf.getvalue()
# alarm: nothing before 15 min, then ONE alarm to the orchestrator and the inspector
told2, sent2 = [], []
_hc_real = R.hc; R.hc = lambda *a, **kw: (sent2.append(a), (0, ""))[1]
_t = time.time; time.time = lambda: 1000.0 + OQ.ALARM_S - 1
OQ.answers_tick(told2.append, lambda *a, **k: (1, "limited")); assert told2 == [] and sent2 == []
time.time = lambda: 1000.0 + OQ.ALARM_S + 1
OQ.answers_tick(told2.append, lambda *a, **k: (1, "limited")); OQ.answers_tick(told2.append, lambda *a, **k: (1, "limited"))
time.time = _t; R.hc = _hc_real
assert len(told2) == 1 and told2[0].startswith("ALARM") and sent2 == [], (told2, sent2)      # #3356: the orchestrator only (told2); no direct inspector send
# #3356: through alerts.py: the orchestrator unreachable (its send fails) -> the inspector gets the late-answer alarm
import alerts as AL, tempfile
_st = OQ._state()
for _p in _st.get("pending_answers", []): _p.pop("alarmed", None)
OQ._save(_st); got3 = []
time.time = lambda: 1000.0 + OQ.ALARM_S + 1
OQ.answers_tick(told2.append, lambda *a, **k: (1, "limited"), alarm=lambda t: AL.raise_alarm("OWNER-ANSWER", "late", t, tell=lambda x: 1, inspector=got3.append, push=lambda *a, **k: None, orch_state="live", health={}, inspector_state="live", digest_h=0, path=Path(tempfile.mkdtemp()) / "al.json"))
time.time = _t
assert len(got3) == 1 and got3[0].removeprefix(AL.COPY_NOTE).startswith("ALARM") and len(told2) == 1, (got3, told2)
# the next flush (App can write) posts the records, the queue empties
OQ.flush_pending(lambda *a, **k: (0, "")); assert OQ._state()["pending_answers"] == [] and OQ.queued_keys() == set()
# one-time repair: the owner-login record is posted again by the App, only for the given key; never twice
OQ._save({"issue": 205, "posted": []}); rec677 = f"OWNER ANSWER (question window, owner-q:{K1}): yes\n<!-- owner-answer:{K1} -->"
g = FakeGH(); g.issues[205] = {"title": OQ.TITLE, "comments": [{"body": OQ.body(K1, "#677", "QUESTION: gate?"), "author": {"login": "igalgerman"}}]}
g.issues[677] = {"title": "x", "comments": [{"body": rec677, "author": {"login": "igalgerman"}, "createdAt": "2026-11-28T12:47:00Z"}]}
assert OQ.repair([K1], g) == {K1: 1} and g.issues[677]["comments"][-1]["body"] == rec677 and len(g.issues[677]["comments"]) == 2
g.issues[677]["comments"][-1]["author"] = {"login": "oren-study-bot"}
assert OQ.repair([K1], g) == {} and len(g.issues[677]["comments"]) == 2, "already posted by the App: nothing to repair"
# the ANSWERED line on the questions issue, written under the owner login (the max_core answer), is posted again too
OQ._save({"issue": 205, "posted": []}); ans = f"ANSWERED owner-q:{K2} ok\n{OQ.MARK}"
g = FakeGH(); g.issues[9] = {"title": "x", "comments": []}; g.issues[205] = {"title": OQ.TITLE, "comments": [{"body": OQ.body(K2, "#9", "QUESTION: max_core?"), "author": {"login": "igalgerman"}},
                                                           {"body": ans, "author": {"login": "igalgerman"}, "createdAt": "2026-11-28T12:41:00Z"}]}
assert OQ.answered_keys(g.issues[205]["comments"]) == set() and OQ.repair([K2], g) == {K2: 1} and g.issues[205]["comments"][-1]["body"] == ans
g.issues[205]["comments"][-1]["author"] = {"login": "oren-study-bot"}
assert OQ.answered_keys(g.issues[205]["comments"]) == {K2} and OQ.repair([K2], g) == {} and len(g.issues[205]["comments"]) == 3
print("ok owner_q #897 owner answers are App-only, queued answers")

# ---- #912: 60 s comments cache, App-token identity, archive, slow gate read, alarm config ----
import ghcache, ghauth
OQ.CACHE_TTL = 60; OQ.CACHE = tmp / "oq912.json"; OQ.STATE = tmp / "owner_q912.json"; OQ._save({"issue": 205, "posted": []})
class Counting(FakeGH):
    def __init__(self): super().__init__(); self.reads = 0
    def __call__(self, *a, **kw):
        if a[:2] == ("api", "graphql"): self.reads += 1
        return super().__call__(*a, **kw)
g = Counting(); g.issues[205] = {"title": OQ.TITLE, "comments": [{"body": OQ.body(K1, "#677", "QUESTION: gate?"), "author": {"login": "igalgerman"}}]}
g.issues[677] = {"title": "x", "comments": []}
_t = time.time; T = [_t() + 1000.0]; time.time = lambda: T[0]
try:
    assert len(OQ.comments(205, g)) == 1 and g.reads == 1
    T[0] += 30; OQ.comments(205, g); assert g.reads == 1, "cache hit inside 60 s"
    T[0] += 31; OQ.comments(205, g); assert g.reads == 2, "TTL expired -> a fresh read"
    # dirty after our own write (post_app, mark_answered, _post comment): the next read is fresh
    OQ.comments(205, g); assert g.reads == 2
    assert OQ.post_app(205, f"ANSWERED owner-q:{K1} yes\n{OQ.MARK}", g) is True
    assert len(OQ.comments(205, g)) == 2 and g.reads == 3, "our write -> the next read is fresh"
    OQ.comments(677, g); n0 = g.reads; OQ.comments(677, g); assert g.reads == n0, "cached again"
    assert OQ.mark_answered(OQ.key_of("#3", "QUESTION: z"), "ok", g) and OQ.comments(205, g) is not None and g.reads == n0 + 1
    OQ.comments(205, g); n1 = g.reads
    ghcache.mark_dirty("205"); OQ.comments(205, g); assert g.reads == n1 + 1, "a write from another process (dirty log) also makes it fresh"
    T[0] += 1; OQ.comments(205, g); n2 = g.reads; OQ.comments(205, g); assert g.reads == n2
    _x = OQ.gate(677, OQ.comments(677, g), OQ.question_comments(g)); _y = OQ.open_list(g)
    assert _x == [] and _y is not None and g.reads == n2, "gate / open read the cache"
    g.fail = True; T[0] += 100; assert OQ.comments(205, g) is None, "a failed read is not cached"
finally: time.time = _t
print("ok owner_q #912 comments cache: hit, TTL expiry, dirty after our write")

# which identity ran the query: App token first (the same path as every bot call)
seen_env = []
_apply, _rr = ghauth.apply, R.subprocess.run
def fake_apply(cmd, env, tok=None, cfg=None): seen_env.append((list(cmd), ghauth.OWNER in env)); return env   # OWNER marker = "run as the owner"
class _PP:
    returncode, stderr = 0, ""
    stdout = json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}}})
ghauth.apply = fake_apply; R.subprocess.run = lambda cmd, **kw: _PP()
OQ.CACHE = tmp / "oq912b.json"; OQ.GH = R.gh   # the real bot path
try: assert OQ.comments(205) == [] and len(seen_env) == 1 and seen_env[0][0][:3] == ["gh", "api", "graphql"] and seen_env[0][1] is False, seen_env   # went through ghauth.apply, not marked owner
finally: ghauth.apply, R.subprocess.run = _apply, _rr
print("ok owner_q #912 the comments query runs as the App (ghauth.apply), owner only as the #469 fallback")

# a slow fake gh (answers after 15 s of the quick clock) is read by the gate: no 'could not read GitHub'
OQ.CACHE_TTL = 0; OQ._save({"issue": 205, "posted": []})
class Slow(FakeGH):
    def __call__(self, *a, **kw):
        if a[:2] == ("api", "graphql"):
            left = ghcache.quick_left()
            if left is not None and left < 15: return 124, "timed out"
            ghcache._clock_t[0] += 15
        return super().__call__(*a, **kw)
ghcache._clock_t = [0.0]; _c = ghcache._clock; ghcache._clock = lambda: ghcache._clock_t[0]
gs = Slow(); gs.issues[205] = {"title": OQ.TITLE, "comments": [{"body": OQ.body(K1, "#64", "QUESTION: ok?", gates=(64,)), "author": {"login": "igalgerman"}}]}; gs.issues[64] = {"title": "x", "comments": []}
OQ.GH = gs
try:
    assert OQ.merge_gate(64, sleep=lambda s: None) == "closed", "slow gh (15 s) is read, not 'error'"
    buf = type('B', (io.StringIO,), {'reconfigure': lambda self, **k: None})()
    with contextlib.redirect_stdout(buf): rc = OQ.main(["gate", "64"])
    assert "could not read GitHub" not in buf.getvalue() and rc == 1, buf.getvalue()
    with contextlib.redirect_stdout(buf): assert OQ.main(["open"]) == 0
finally: ghcache._clock = _c
print("ok owner_q #912 slow gh read by gate / open with no 'could not read GitHub'")

# archive: answered + older than a month moves, open stays, state follows, a gate still finds its answer
def mk_q(key, win, text, day, gates=(), react=False):
    c = {"body": OQ.body(key, win, text, gates=gates), "author": {"login": "igalgerman"}, "createdAt": f"2026-{day}T10:00:00Z", "url": f"https://github.com/x/y/issues/205#issuecomment-1{day.replace('-', '')}", "reactionGroups": []}
    return c
KA, KB, KC = OQ.key_of("#70", "QUESTION: old answered?"), OQ.key_of("#71", "QUESTION: old reacted?"), OQ.key_of("#72", "QUESTION: open?")
qa, qb, qc = mk_q(KA, "#70", "QUESTION: old answered?", "09-01", (70,)), mk_q(KB, "#71", "QUESTION: old reacted?", "09-02", (71,)), mk_q(KC, "#72", "QUESTION: open?", "09-03", (72,))
qb["reactionGroups"] = [{"content": "THUMBS_UP", "users": {"nodes": [{"login": "igalgerman"}]}}]
qb["reactions"] = {"nodes": [{"content": "THUMBS_UP", "createdAt": "2026-09-02T10:00:00Z", "user": {"login": "igalgerman"}}]}   # #2965: the time of the reaction
ans = {"body": f"ANSWERED owner-q:{KA} yes\n{OQ.MARK}", "author": {"login": "oren-study-bot"}, "createdAt": "2026-09-01T11:00:00Z", "url": "https://github.com/x/y/issues/205#issuecomment-9001", "reactionGroups": []}
free = {"body": "thanks", "author": {"login": "igalgerman"}, "createdAt": "2026-09-05T11:00:00Z", "url": "https://github.com/x/y/issues/205#issuecomment-9002", "reactionGroups": []}
class Arch(FakeGH):
    def __call__(self, *a, **kw):
        if a[:3] == ("api", "-X", "DELETE"):
            cid = a[3].rsplit("/", 1)[1]; cs = self.issues[205]["comments"]; before = len(cs)
            cs[:] = [c for c in cs if not c.get("url", "").endswith("issuecomment-" + cid)]; self.deleted = getattr(self, "deleted", []) + [cid]
            return (0, "") if len(cs) < before else (1, "404")
        return super().__call__(*a, **kw)
now = OQ._iso("2026-11-28T12:00:00Z")
ga = Arch(); ga.issues[205] = {"title": OQ.TITLE, "comments": [dict(c) for c in (qa, ans, qb, qc, free)]}; ga.issues[64] = {"title": "x", "comments": []}
OQ.STATE = tmp / "owner_q912c.json"; OQ._save({"issue": 205, "posted": [KA, KB, KC], "seen": 5}); OQ.GH = ga
plan = OQ.archive_plan(ga.issues[205]["comments"], now)
assert [p["key"] for p in plan] == [KA, KB] and [len(p["comments"]) for p in plan] == [2, 1], "answered (ANSWERED line or owner reaction) + old moves; open + the owner's free comment stay"
r = OQ.archive(False, ga, now); assert r["moved"] == 0 and len(ga.issues[205]["comments"]) == 5 and not [i for i in ga.issues if i >= 900 and OQ.ARCH_TITLE in ga.issues[i]["title"]], "dry-run writes nothing"
r = OQ.archive(True, ga, now)
arch = [n for n, i in ga.issues.items() if i["title"].startswith(OQ.ARCH_TITLE)]
assert r["moved"] == 3 and len(arch) == 1 and ga.issues[arch[0]]["title"] == OQ.ARCH_TITLE + "2026-09)" and "standing,creator:owner" in ga.issues[arch[0]]["args"] and not ga.issues[arch[0]].get("pinned")
assert len(ga.issues[arch[0]]["comments"]) == 3 and [c["body"] for c in ga.issues[205]["comments"]] == [qc["body"], "thanks"], "the pinned issue keeps the open ones"
st = OQ._state(); assert st["archives"] == arch and st["seen"] == 2 and st["posted"] == [KA, KB, KC] and st["issue"] == 205, st
# a gate that points at the archived question still finds its answer reaction / ANSWERED line
OQ.CACHE_TTL = 0
assert OQ.question_comments(ga) is not None and any(KA in (c.get("body") or "") for c in OQ.question_comments(ga))
OQ.archive(True, ga, now); assert len(ga.issues[arch[0]]["comments"]) == 3, "second run moves nothing again"
# the reacted one moves later with its reaction kept as a marker the gate counts (only from the bot)
moved_b = [c for c in ga.issues[arch[0]]["comments"] if KB in c["body"]]
assert len(moved_b) == 1 and "archived-reaction:THUMBS_UP" in moved_b[0]["body"]
assert "archived-reaction:THUMBS_UP at=2026-09-02T10:00:00Z -->" in moved_b[0]["body"], "#2965: the archived marker keeps the reaction time"
moved_b[0]["author"] = {"login": "oren-study-bot"}
assert OQ.gate(71, [], [moved_b[0]]) == ["reaction THUMBS_UP"], "the owner's reaction survives the move"
# a copy that failed to post is never followed by a delete of the original
gf = Arch(); gf.issues[205] = {"title": OQ.TITLE, "comments": [dict(qa), dict(ans)]}; OQ.STATE = tmp / "owner_q912d.json"; OQ._save({"issue": 205, "posted": []})
_call = gf.__call__; gf.__class__ = type("F", (Arch,), {"__call__": lambda self, *a, **kw: (1, "fail") if a[:2] == ("issue", "comment") and a[2] != "205" else Arch.__call__(self, *a, **kw)})
r = OQ.archive(True, gf, now); assert r["moved"] == 0 and len(gf.issues[205]["comments"]) == 2, "copy failed: originals stay"
# watchdog tick: nothing moves until the owner's OK for the first move (archive --apply sets archive_ok)
gt = Arch(); gt.issues[205] = {"title": OQ.TITLE, "comments": [dict(qa), dict(ans)]}; OQ.STATE = tmp / "owner_q912e.json"; OQ._save({"issue": 205, "posted": []})
assert OQ.archive_tick(gt, now) is None and len(gt.issues[205]["comments"]) == 2
s_ = OQ._state(); s_["archive_ok"] = True; OQ._save(s_); assert OQ.archive_tick(gt, now)["moved"] == 2
print("ok owner_q #912 archive: dry-run, move keeps state + gate, reaction kept, never deletes without a copy")

# the 'record queued' alarm waits for the configured minutes (default 10)
assert OQ.ALARM_S == int(R.CFG.get("owner_q_alarm_min", 10)) * 60 == 600
print("ok owner_q #912 alarm after owner_q_alarm_min")

# ---- #911 third round: reaction users only where a reaction is read (the pinned questions issue), 1 point instead of ~9 per page ----
OQ.CACHE_TTL = 0; OQ._save({"issue": 205, "posted": []})
class Qs(FakeGH):
    def __init__(self): super().__init__(); self.queries = {}
    def __call__(self, *a, **kw):
        if a[:2] == ("api", "graphql"):
            n = int(next(x for x in a if x.startswith("n=")).split("=")[1]); self.queries[n] = next(x for x in a if x.startswith("query="))
        return super().__call__(*a, **kw)
gq = Qs(); gq.issues[205] = {"title": OQ.TITLE, "comments": []}; gq.issues[677] = {"title": "x", "comments": []}
OQ.comments(677, gq); OQ.comments(205, gq)
assert "reactionGroups" not in gq.queries[677], "an issue read for its answer records needs no reaction users"
assert "reactionGroups" in gq.queries[205], "the pinned questions issue keeps them (the owner's thumbs-up)"
assert "rateLimit{cost}" in gq.queries[677].replace(" ", "") and "rateLimit{cost}" in gq.queries[205].replace(" ", ""), "every read measures its cost"
print("ok owner_q #911 reaction users only on the pinned questions issue; read cost measured")

# a pass (no_wait) never sleeps for a reset inside the gate read
slept = []
class Lim(FakeGH):
    def __call__(self, *a, **kw): return 1, "API rate limit exceeded retry-after: 120"
_rw, _gh = ghcache.reset_wait, OQ.GH
ghcache.reset_wait = lambda now=None: 100; OQ.GH = Lim()
try:
    with ghcache.no_wait(): ics, qcs = OQ.gate_read(5, backoff=(), sleep=slept.append)
    assert slept == [] and ics is None, "gate_read waits for a reset only outside a pass"
    OQ.gate_read(5, backoff=(), sleep=slept.append); assert slept, "outside a pass it still waits for the reset (#911)"
finally: ghcache.reset_wait, OQ.GH = _rw, _gh
print("ok owner_q #911 gate_read does not wait inside a pass")

# #1117: a pending question whose issue is closed is dropped on the next flush; an unreadable issue keeps it; `drop KEY reason`
OQ.LOG = tmp / "owner_q.log"
class St(FakeGH):
    """issue view --json state: per-issue answer; `down` = gh failure."""
    def __init__(self, states): super().__init__(); self.states, self.down = states, False
    def __call__(self, *a, **kw):
        if a[:2] == ("issue", "view") and "state" in a:
            if self.down: return 1, "API rate limit exceeded"
            n = int(a[2]); return (0, json.dumps({"state": self.states[n]})) if n in self.states else (1, "not found")
        return 1, "network"          # every post fails: the entries stay pending
def _pend(*ws):
    s = OQ._state(); s["pending"] = [{"window": w, "question": "QUESTION: " + w, "tail": "", "gates": []} for w in ws]; OQ._save(s)
    return [OQ.key_of(w, "QUESTION: " + w) for w in ws]
def _left(): return [p["window"] for p in OQ._state().get("pending", [])]
OQ.LOG.unlink(missing_ok=True)
k744, k745, kx = _pend("issue-744", "#745", "orchestrator")
OQ.flush_pending(St({744: "CLOSED", 745: "OPEN"}))
assert _left() == ["#745", "orchestrator"], _left()       # closed issue dropped; open one and one with no issue ref kept
assert k744 in OQ.LOG.read_text(encoding="utf-8") and "#744" in OQ.LOG.read_text(encoding="utf-8"), "the drop is logged with key and issue"
down = St({744: "CLOSED", 745: "CLOSED"}); down.down = True
OQ.flush_pending(down)
assert _left() == ["#745", "orchestrator"], "gh failure / rate limit: nothing dropped"
OQ.flush_pending(St({}))
assert _left() == ["#745", "orchestrator"], "issue not found: nothing dropped"
OQ.flush_pending(St({745: "CLOSED"}))
assert _left() == ["orchestrator"], _left()
# #2633: flush_pending shares ONE quick(QUICK_S) budget across all queued questions (not 10 s each)
import ghcache as _GC2
_clk = [1000.0]; _c0, _post0 = _GC2._clock, OQ.post; _lefts = []
_GC2._clock = lambda: _clk[0]
def _fake_post(w, q, tail="", gh=None, gates=()):
    _lefts.append(round(_GC2.quick_left(), 1)); _clk[0] += 3; return None
OQ.post = _fake_post
try:
    _pend("issue-901", "issue-902", "issue-903", "issue-904", "issue-905"); OQ.flush_pending(St({}))
finally: _GC2._clock, OQ.post = _c0, _post0
assert _lefts and _lefts[0] <= OQ.QUICK_S and all(b <= a for a, b in zip(_lefts, _lefts[1:])) and _lefts[:4] == [10.0, 7.0, 4.0, 1.0], _lefts
_pend("orchestrator")
print("ok owner_q #2633 flush_pending shares one budget")
# drop KEY reason
s = OQ._state(); s["pending_answers"] = [{"n": 5, "text": "x <!-- owner-answer:abcdef012345 -->", "at": 1}]; s["posted"] = ["abcdef012345"]; OQ._save(s)
before = {k: v for k, v in OQ._state().items() if k != "pending"}
assert OQ.main(["drop", "ffffffffffff", "no such key"]) != 0, "unknown key exits non-zero"
assert _left() == ["orchestrator"]
assert OQ.main(["drop", kx, "moot"]) == 0 and _left() == [] and kx in OQ.LOG.read_text(encoding="utf-8") and "moot" in OQ.LOG.read_text(encoding="utf-8")
assert {k: v for k, v in OQ._state().items() if k != "pending"} == before, "drop never touches answers, records or posted keys"
assert OQ.main(["drop", "abcdef012345", "answer key"]) != 0 and OQ._state()["pending_answers"], "an answer key is not a pending question"
_pend("orchestrator")
assert OQ.main(["drop", kx]) != 0 and _left() == ["orchestrator"], "a reason is required"
# the board / console list (`open`) does not show a dropped entry
_pend("issue-744"); OQ.flush_pending(St({744: "CLOSED"}))
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.suppress(Exception): OQ.main(["open"])
assert k744 not in buf.getvalue(), "a dropped entry is not counted"
print("ok owner_q #1117 pending questions of closed issues are dropped; drop KEY reason; unreadable keeps")

# #1329: the translation never uses the quick GitHub budget, is done once and kept with the queued entry; a question stuck after N ticks
# raises ONE alarm; the real gh path reads comments with plain `gh api` (no --repo), also from a reloaded runner module.
OQ.STATE = tmp / "owner_q1329.json"
calls, inside = [], []
OQ.TRANSLATE = lambda t: (calls.append(t), inside.append(ghcache.quick_left()), "שאלה בעברית.")[2]
class Down(FakeGH):
    up = False
    def __call__(self, *a, **kw): return super().__call__(*a, **kw) if self.up else (1, "network")
gd = Down()
assert OQ.post("#1329a", "QUESTION: slow one", gh=gd) is None
assert inside == [None], inside                                   # translated outside ghcache.quick
OQ.flush_pending(gd); OQ.flush_pending(gd)
assert len(calls) == 1, calls                                     # once, not every tick
pe = [p for p in OQ._state()["pending"] if p["window"] == "#1329a"][0]
assert pe["he"] == "שאלה בעברית." and pe["tries"] == 3, pe
gd.up = True
OQ.flush_pending(gd)
assert len(calls) == 1 and not OQ._state()["pending"], calls
assert OQ.open_list(gd)[-1]["text"] == "שאלה בעברית." and OQ.open_list(gd)[-1]["en"].endswith("slow one"), "posted with the kept translation"
# alarm after N ticks, once
OQ.ALARM_TRIES = 3; told1329 = []; gd2 = Down(); OQ.STATE = tmp / "owner_q1329b.json"
OQ.post("#1329b", "QUESTION: stuck", gh=gd2)
for _ in range(5): OQ.flush_pending(gd2); OQ.answers_tick(told1329.append, gd2)
al = [t for t in told1329 if "not posted after" in t]
assert len(al) == 1 and "#1329b" in al[0], told1329
# the headless call loads no tools
OQ.TRANSLATE = None; seen1329 = []; _rs = OQ.subprocess.run; _ot = os.environ.pop("OREN_TEST")
OQ.subprocess.run = lambda cmd, **k: (seen1329.append(cmd), type("P", (), {"returncode": 0, "stdout": "שלום עולם", "stderr": ""})())[1]
try: OQ._claude_hebrew("hello")
finally: OQ.subprocess.run = _rs; os.environ["OREN_TEST"] = _ot
assert "--tools" in seen1329[0] and seen1329[0][seen1329[0].index("--tools") + 1] == "", seen1329
# graphql call of the real wrapper: no --repo (also a reloaded runner)
import importlib
old_gh = R.gh; importlib.reload(R)
cmds = []
R.run = lambda cmd, **k: (cmds.append(cmd), (0, json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}}})))[1]
OQ.CACHE_TTL = 0
assert OQ.comments(205, old_gh) == [] and OQ.comments(205, R.gh) == [], cmds
assert cmds and all("--repo" not in c and c[1] == "api" for c in cmds), cmds
print("ok owner_q #1329 translation outside quick, once, alarm, no tools, graphql without --repo")

# ---------- #977: several repos (console projects): ask --repo, gate <repo>#n, keys, qwin.answer on the question's own repo, mirror push/pull ----------
import hashlib, console_mirror as CM, qwin as QW
LEARN, MAIN = "igalgerman/learn-quest", R.REPO
class MultiGH:
    """#977: one FakeGH per repo. The repo is the last `--repo X` (stripped) or, for graphql, the `o=`/`r=` fields; none = the main repo."""
    def __init__(self): self.repos, self.calls = {}, []
    def of(self, r): return self.repos.setdefault(r, FakeGH())
    def __call__(self, *a, **kw):
        a = list(a); repo = MAIN
        if "--repo" in a: i = a.index("--repo"); repo = a[i + 1]; del a[i:i + 2]
        if a[:2] == ["api", "graphql"]:
            repo = next(x[2:] for x in a if x.startswith("o=")) + "/" + next(x[2:] for x in a if x.startswith("r="))
        self.calls.append((repo, tuple(a)))
        return self.of(repo)(*a, **kw)
mg = MultiGH(); OQ.GH = mg; QW._gh = mg
OQ.STATE = tmp / "owner_q977.json"; OQ.CACHE_TTL = 0
os.environ["PRIVATE_NAMES"] = "Zorvak"; os.environ["PRIVATE_NAMES_FILE"] = str(tmp / "none.txt")
CONSOLE_JSON = tmp / "console977.json"; OQ.CONSOLE_JSON = CM.CONF = CONSOLE_JSON
CONSOLE_JSON.write_text(json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk", "link": "https://c.test/console", "projects": {"vault": "igalgerman/family-vault"}}))
R.CFG["console_project"] = "oren"; R.CFG["console"] = {"projects": {"learn": LEARN}}
_sh = OQ.remote.sh                                                                     # the App-only write (ANSWERED) goes through remote.sh: route it to the fake
def _fake_sh(cmd, **k):
    if cmd[:3] == ["gh", "issue", "comment"]: return mg(*cmd[1:])
    if cmd[:4] == ["gh", "api", "-X", "POST"] and re.search(r"/issues/\d+/comments$", cmd[4]):     # #2249: the REST post
        m = re.match(r"repos/(.+)/issues/(\d+)/comments$", cmd[4]); return mg(*["issue", "comment", m[2], "--repo", m[1], "--body", cmd[6][5:]])
    return _sh(cmd, **k)
OQ.remote.sh = _fake_sh
told977 = []; QW._hc = lambda *a, **k: (told977.append(a), (0, ""))[1]; QW.log = lambda m: None
# the project list: the main repo (console_project), config.toml [console.projects], then console.json "projects"
assert OQ.console_projects() == {"oren": MAIN, "learn": LEARN, "vault": "igalgerman/family-vault"}, OQ.console_projects()
assert OQ.repo_of("learn") == LEARN and OQ.repo_of(LEARN) == LEARN and OQ.repo_of("oren") == MAIN and OQ.repo_of("") == MAIN
assert OQ.repo_of("nope") is None and OQ.repo_of("someone/else") is None            # an unconfigured repo is never written to
# keys: the main repo keeps its old keys (answered questions stay answered); any other repo mixes the repo name in, so the same window+text never collides
assert OQ.key_of("#5", "QUESTION: x") == hashlib.sha1(b"#5|QUESTION: x").hexdigest()[:12]
kl = OQ.key_of("#5", "QUESTION: x", LEARN)
assert kl == hashlib.sha1(f"{LEARN}|#5|QUESTION: x".encode()).hexdigest()[:12] and kl != OQ.key_of("#5", "QUESTION: x") and kl != OQ.key_of("#5", "QUESTION: x", "igalgerman/family-vault")
# ask --repo learn: the question lands in LEARN's own "Questions for the owner" issue, not in the main repo's
OQ.TRANSLATE = lambda t: None
assert OQ.main(["ask", "--repo", "learn", "#5", "אשר את הצבע? (כחול / ירוק)", "--why", "בדיקה", "--keep", "judgment"]) == 0
assert OQ.main(["ask", "--repo", "learn", "#5", "אשר את הצבע? (כחול / ירוק)", "--why", "בדיקה", "--keep", "judgment"]) == 0         # twice: one comment
assert OQ.main(["ask", "--repo", "nope", "#5", "x"]) == 2
assert OQ.main(["ask", "#5", "אשר את הצבע? (כחול / ירוק)", "--why", "בדיקה", "--keep", "judgment"]) == 0                        # same window + text, main repo
lq, mq = posts(mg.of(LEARN)), posts(mg.of(MAIN))
assert len(lq) == 1 and len(mq) == 1, (lq, mq)
lkey, mkey = OQ.KEY_RE.search(lq[0]["body"])[1], OQ.KEY_RE.search(mq[0]["body"])[1]
assert lkey == OQ.key_of("#5", "QUESTION: אשר את הצבע? (כחול / ירוק)", LEARN) and lkey != mkey, (lkey, mkey)
assert all(t["title"] == OQ.TITLE for t in mg.of(LEARN).issues.values()) and len(mg.of(LEARN).issues) == 1
with OQ.in_repo(LEARN): lopen = OQ.open_list()
assert [q["key"] for q in lopen] == [lkey] and [q["key"] for q in OQ.open_list()] == [mkey], (lopen, OQ.open_list())
for r_ in (LEARN, MAIN): mg.of(r_).issues.setdefault(5, {"title": "t", "comments": []})
# the gate of LEARN's issue 5 is closed until LEARN's record is there; `gate #5` (main repo) is a different gate
for who, code in (("learn#5", 1), ("#5", 1), (f"{LEARN}#5", 1), ("nope#5", 2)): assert OQ.main(["gate", who]) == code, who
# an answer pulled for LEARN: the record goes on LEARN's issue 5 (the question's own repo), ANSWERED in LEARN's questions issue, nothing in the main repo
told977.clear()
res = QW.answer(lkey, "כחול", via="console", repo=LEARN)
assert res.get("issue") is True and res.get("answered") is True, res
rec = [c["body"] for c in mg.of(LEARN).issues[5]["comments"]]
assert any(f"owner-answer:{lkey}" in b and "כחול" in b for b in rec), rec
assert not any(f"owner-answer:{lkey}" in c["body"] for i in mg.of(MAIN).issues.values() for c in i["comments"]), "the record never goes to the main repo"
assert any(f"ANSWERED owner-q:{lkey}" in c["body"] for i in mg.of(LEARN).issues.values() for c in i["comments"])
assert all(not (c[0] == MAIN and c[1][:2] == ("issue", "comment") and c[1][2] == "5" and "owner-answer" in " ".join(map(str, c[1]))) for c in mg.calls)
assert any("learn-quest" in str(t) or "learn" in str(t) for t in told977), told977          # the orchestrator is told which repo
assert OQ.main(["gate", "learn#5"]) == 0 and OQ.main(["gate", "#5"]) == 1
with OQ.in_repo(LEARN): assert OQ.open_list() == []
assert [q["key"] for q in OQ.open_list()] == [mkey]                                         # the main question is still open
# the console mirror: both repos pushed with their own repo + project; a pull takes the rows of every configured repo
mg.of(LEARN).issues[900]["comments"].append(dict(mg.of(LEARN).issues[900]["comments"][0], body=mg.of(LEARN).issues[900]["comments"][0]["body"].replace(lkey, "123456789abc").replace("אשר את הצבע", "שאלה שנייה")))
CM.STATE = tmp / "console_mirror977.json"; CM.log = lambda m: None
class Net:
    def __init__(self): self.calls, self.rows = [], []
    def __call__(self, method, url, key, body=None):
        self.calls.append((method, url.split("test")[1], key, body)); return 200, ({"questions": self.rows} if method == "GET" else {"ok": True})
# #3734 a made-up registry (never the live projects.toml): the main repo's question carries the registry's default project
_reg = tmp / "projects977.toml"; _reg.write_text('default = "dflt-proj"\n[project.dflt-proj]\nrepo = "a/b"\nkind = "infra"\npaths = ["tools/"]\n', encoding="utf-8")
os.environ["PROJECTS_TOML"] = str(_reg)
net = Net(); CM.http = net
assert CM.tick(now=1000, answers=False) is False
pq = [c[3] for c in net.calls if c[1] == "/api/console/question"]
assert sorted((p["repo"], p["project"], p["key"]) for p in pq) == sorted([(MAIN, "dflt-proj", mkey), (LEARN, "learn", "123456789abc")]), pq   # #3734: a question of the main repo carries the registry project of its issue (the default project here), not the console name
# an answer row of LEARN for an open LEARN question -> qwin.answer(..., repo=LEARN) once; a row of an unconfigured repo or a closed question -> nothing
got = []; CM.QW.answer = lambda k, t, **kw: got.append((k, t, kw)) or {}
net.rows = [{"repo": LEARN, "key": "123456789abc", "answer": "ירוק", "via": "chat-card"}, {"repo": "x/other", "key": mkey, "answer": "כן", "via": "console"},
            {"repo": LEARN, "key": lkey, "answer": "שוב", "via": "console"}, {"repo": MAIN, "key": mkey, "answer": "כן", "via": "console"}]
CM.tick(now=1100, answers=True); CM.tick(now=1200, answers=True)
assert got == [("123456789abc", "ירוק", {"via": "chat-card", "repo": LEARN}), (mkey, "כן", {"via": "console"})], got
CM.QW.answer = QW.answer; OQ.remote.sh = _sh
print("ok owner_q #977 several repos: ask --repo, gate repo#n, keys, answer on its own repo, mirror")

# ---------- #1619: the console never lists a question that is closed locally (D1 count == owner_q open list) ----------
class D1Open:
    """A fake D1: rows keyed (repo, key); GET ?state=open lists the unanswered ones, question-close closes one (never an owner answer)."""
    def __init__(self, rows): self.rows, self.calls, self.get_code = {k: {"repo": k[0], "key": k[1], "answered_at": None} for k in rows}, [], 200
    def __call__(self, method, url, key, body=None):
        p = url.split("/api/console/")[1]; self.calls.append((p, key, body))
        if p.startswith("questions?state=open"):
            return (self.get_code, {"questions": [dict(r) for r in self.rows.values() if r["answered_at"] is None]} if self.get_code == 200 else {})
        if p == "question-close":
            r = self.rows.get((body["repo"], body["key"])); ch = bool(r and r["answered_at"] is None)
            if ch: r.update(answered_at=1, via="closed-local", answer="")
            return 200, {"ok": True, "changed": ch}
        return 200, {"ok": True}
    def open_keys(self): return sorted(k for k, r in self.rows.items() if r["answered_at"] is None)
with OQ.in_repo(LEARN): local = {(LEARN, q["key"]) for q in OQ.open_list()}
local |= {(MAIN, q["key"]) for q in OQ.open_list()}
stale = {(MAIN, "stale00000aa"), (MAIN, "stale00000bb"), (LEARN, "stale00000cc")}
other = ("x/other", "keep00000000")                                                    # a repo that is not configured is never touched
d1 = D1Open(local | stale | {other}); CM.http = d1
d1.get_code = 500; assert CM.tick(now=2000, answers=False) is True and not [c for c in d1.calls if c[0] == "question-close"]   # unreadable list: nothing closed, retried
d1.get_code = 200; assert CM.tick(now=2100, answers=False) is False
assert d1.open_keys() == sorted(local | {other}), d1.open_keys()                       # the stale rows are gone from the waiting list, the real ones stay
assert all(d1.rows[k]["via"] == "closed-local" and d1.rows[k]["answer"] == "" for k in stale), "closed is not an owner answer"
closes = [c for c in d1.calls if c[0] == "question-close"]
assert len(closes) == 3 and all(c[1] == "pk" for c in closes), closes                    # the push key, once per stale row
d1.calls.clear(); assert CM.tick(now=2200, answers=False) is False and not [c for c in d1.calls if c[0] == "question-close"]   # nothing left: nothing sent
print("ok owner_q #1619 console count equals the owner_q open list; locally closed questions are closed in D1")

# ---------- #1619 acceptance 2: a merge-OK card goes away when its PR merges or closes, or its head changes ----------
import merge_ok as MOK
H1, H2 = "a" * 40, "b" * 40
def mo(pr, head, key): return {"key": key, "window": "#1", "text": MOK.question(pr, head, "t", "PASS", MAIN), "en": "", "gates": [1], "issue": 205, "source": "", "url": "", "at": ""}
assert MOK.stale_why(mo(7, H1, "k")["text"], "OPEN", H1) == "" and MOK.stale_why("not a merge-ok", "MERGED", H1) == ""
assert "merged" in MOK.stale_why(mo(7, H1, "k")["text"], "MERGED", H1) and "closed" in MOK.stale_why(mo(7, H1, "k")["text"], "CLOSED", H1)
assert "new head" in MOK.stale_why(mo(7, H1, "k")["text"], "OPEN", H2)
local1619 = [mo(10, H1, "oldhead00001"), mo(10, H2, "curhead00002"), mo(11, H1, "merged000003"), mo(12, H1, "closed000004"), mo(13, H1, "gherr0000005")]
prs1619 = {(MAIN, 10): ("OPEN", H2), (MAIN, 11): ("MERGED", H1), (MAIN, 12): ("CLOSED", H1), (MAIN, 13): None}   # 13: gh failed
marked = []
def _mark(key, answer="", gh=None): marked.append((key, answer)); local1619[:] = [q for q in local1619 if q["key"] != key]; return True
_ol, _ma, _pn, _http = OQ.open_list, OQ.mark_answered, CM.pr_now, CM.http
OQ.open_list = lambda gh=None: [dict(q) for q in local1619]; OQ.mark_answered = _mark; CM.pr_now = lambda repo, n: prs1619[(repo, n)]
d1 = D1Open({(MAIN, q["key"]) for q in local1619}); CM.http = d1
assert CM.tick(now=3000, answers=False) is False
assert sorted(k for k, _ in marked) == ["closed000004", "merged000003", "oldhead00001"], marked        # old head, merged PR, closed PR
assert all("closed by the runner" in a and a != "" for _, a in marked), marked                          # an App close note, never an owner answer
assert d1.open_keys() == [(MAIN, "curhead00002"), (MAIN, "gherr0000005")], d1.open_keys()               # current head stays; gh error closes nothing
marked.clear(); assert CM.tick(now=3100, answers=False) is False and not marked                          # idempotent: nothing more to close
OQ.open_list, OQ.mark_answered, CM.pr_now, CM.http = _ol, _ma, _pn, _http
print("ok owner_q #1619 merge-OK questions of an old head, a merged PR or a closed PR are closed locally and in D1")

# ---- #902 one decision = one question; #905 test questions never reach the owner; #877 #205 keeps no question text ----
_ol_real = OQ.open_list    # (the #1619 section above swapped and restored these; use the real ones here)
g9 = FakeGH(); OQ.STATE = tmp / "owner_q_902.json"; OQ.GH = g9; OQ.TRANSLATE = lambda t: "האם X נכון?"
alarms = []; OQ.alarm = alarms.append
qen, qhe = "QUESTION: Is X right? (yes / no)", "QUESTION: האם X נכון? (כן / לא)"
assert OQ.key_of("review-31", qen) == OQ.key_of("#31", qen) == OQ.key_of("issue-31", qen) != OQ.key_of("#32", qen), "the key comes from the issue number, not the window"
u1 = OQ.post("review-31", qen)                                    # PURPLE question, English, from the reviewer window
u2 = OQ.post("#31", qhe)                                          # the same decision in Hebrew from the issue window
u3 = OQ.post("issue-31", "QUESTION: PR #31: another wording of the same gate, delete the secret? I recommend yes")   # a second window asks the same gate
assert u1 and u2 == u1 and u3 == u1, (u1, u2, u3)                 # the second and third ask print the existing url
assert len(posts(g9)) == 1, [c["body"] for c in posts(g9)]       # one key, one comment, no twin
assert len({OQ.KEY_RE.search(c["body"])[1] for c in posts(g9)}) == 1
assert OQ.open_list(g9)[0]["en"] == "Is X right? (yes / no)" and OQ.open_list(g9)[0]["text"] == "האם X נכון?", OQ.open_list(g9)   # Hebrew text, the English original folded
# once it is answered, a new question on the same issue is a new decision
assert OQ.mark_answered(OQ.open_list(g9)[0]["key"], "כן", gh=g9)
assert OQ.post("#31", "QUESTION: שאלה חדשה?") and len(posts(g9)) == 2
# a DIFFERENT second question on the same issue: suppressed while the first is open (existing url), asked once the first is answered
g9b = FakeGH(); OQ.STATE = tmp / "owner_q_902c.json"; OQ.GH = g9b
a1 = OQ.post("#40", "QUESTION: צבע כחול או ירוק?"); a2 = OQ.post("#40", "QUESTION: כמה שלבים, 3 או 5?")
assert a1 and a2 == a1 and len(posts(g9b)) == 1
assert OQ.mark_answered(OQ.open_list(g9b)[0]["key"], "כחול", gh=g9b)
a3 = OQ.post("#40", "QUESTION: כמה שלבים, 3 או 5?")
assert a3 and a3 != "" and len(posts(g9b)) == 2 and len(OQ.open_list(g9b)) == 1, "the second question is asked after the first is answered"
OQ.STATE = tmp / "owner_q_902.json"; OQ.GH = g9
# a merge-OK question is per PR head: never merged into another open question of the issue
OQ.post("#33", "QUESTION: first?"); n_before = len(posts(g9))
OQ.post("#33", "QUESTION: אישור מיזוג: PR #7 - t. 1) מאשר מיזוג 2) לא עכשיו\nmerge-ok PR #7 head " + "a" * 40, gates=(33,)); assert len(posts(g9)) == n_before + 1
# an answer exists in another channel, but its record is missing -> alarm (once), no new question
g10 = FakeGH(); OQ.STATE = tmp / "owner_q_902b.json"; OQ.GH = g10; alarms.clear()
k = OQ.key_of("#41", "QUESTION: ok?"); (R.RUNS / "qwin.json").write_text(json.dumps({k: {"answered": True, "text": "ok?"}}), encoding="utf-8")
assert OQ.post("#41", "QUESTION: ok?") == "" and posts(g10) == [], "answered elsewhere, record missing: not asked again"
assert len(alarms) == 1 and k in alarms[0], alarms
assert OQ.post("#41", "QUESTION: ok?") == "" and posts(g10) == [] and len(alarms) == 1, "one alarm only"
(R.RUNS / "qwin.json").unlink()
print("ok owner_q #902 one decision = one question, no re-ask")

# #905: a test-prefixed question is not posted to #205, is never open, and goes nowhere near the owner (Telegram is gone, #896: the local state is the test target)
g11 = FakeGH(); OQ.STATE = tmp / "owner_q_905.json"; OQ.GH = g11
tk = OQ.key_of("test-canary", "QUESTION: did the page open?"); assert tk.startswith(OQ.TEST_PREFIX) and OQ.is_test_key(tk)
r = OQ.post("test-canary", "QUESTION: did the page open?")
assert "not posted" in r and posts(g11) == [] and g11.issues == {} and tk in OQ._state()["test_posted"], (r, g11.issues)
tbody = OQ.body(tk, "#9", "QUESTION: x?")                         # a test key that does reach #205 (leftover): never counted as open
assert OQ.open_questions([{"body": tbody, "url": "u"}]) == [] and not OQ.is_test_key(OQ.key_of("#9", "QUESTION: x?"))
g11.issues[205] = {"title": OQ.TITLE, "comments": [{"body": tbody, "url": "u", "reactionGroups": []}]}; OQ._save({"issue": 205, "posted": []})
assert OQ.open_list(g11) == [], "not listed by `open`"
print("ok owner_q #905 test questions never reach the owner")

# #877: the #205 comment holds the key, issue, gates and the merge marker and a console pointer - never the question text
g12 = FakeGH(); OQ.STATE = tmp / "owner_q_877.json"; OQ.GH = g12; OQ.TRANSLATE = None
secret = "אישור מיזוג: סוד גדול על המשחק של הילד, האם להמשיך עם זה עכשיו או לחכות עוד קצת ולבדוק שוב מחר בבוקר?"; mark = "merge-ok PR #7 head " + "b" * 40
OQ.post("#51", "QUESTION: " + secret + "\n" + mark, gates=(51, 52)); c = posts(g12)[-1]["body"]
assert secret not in c and OQ.MARK in c and "<!-- gates: #51 #52 -->" in c and mark in c and "**#51**" in c, c
k51 = OQ.KEY_RE.search(c)[1]
assert OQ.open_list(g12)[0]["text"].startswith("אישור מיזוג: סוד גדול"), OQ.open_list(g12); assert OQ.gates_of(c) == [51, 52], c              # the text is in the private store (-> D1)
ics = [{"body": OQ.answer_body(k51, "כן"), "author": {"login": "oren-study-bot"}}]
assert OQ.gate(51, ics, g12.issues[next(iter(g12.issues))]["comments"]) == ["כן"], "gate and answer records keep working"
assert OQ.mark_answered(k51, "כן", gh=g12) and OQ.open_list(g12) == []
print("ok owner_q #877 no question text on GitHub")

# ---------- #1679: yes_gate reads the child as UTF-8 (cp1255 PC), and an unreadable gate is not "CLOSED" ----------
import subprocess as _sp, types as _types
_rg = _sp.run
_cmd = OQ.gate_child_cmd
try:
    child = tmp / "hebrew_child.py"
    child.write_text('import sys; sys.stdout.buffer.write("OPEN: 1. \\u05db\\u05df\\n".encode("utf-8"))', encoding="utf-8")   # a Hebrew yes as raw UTF-8 bytes
    OQ.gate_child_cmd = lambda n: [sys.executable, str(child)]
    real_run = _sp.run
    def cp1255_run(cmd, **k):       # the PC code page: a caller that does not say encoding= decodes with cp1255 (the Hebrew bytes of UTF-8 are not valid there)
        k.setdefault("encoding", "cp1255"); k.setdefault("errors", "strict")
        return real_run(cmd, **k)
    _sp.run = cp1255_run
    assert OQ.yes_gate(1679) is True, "Hebrew yes under cp1255 must open the gate"
    child.write_text('import sys; sys.stdout.buffer.write("OPEN: 2. \\u05dc\\u05d0\\n".encode("utf-8"))', encoding="utf-8")
    assert OQ.yes_gate(1679) is False                                   # a Hebrew no stays closed
    child.write_text('import sys; sys.stderr.write("boom"); sys.exit(2)', encoding="utf-8")
    try: OQ.yes_gate(1679); raise AssertionError("a crashed child must raise GateUnreadable")
    except OQ.GateUnreadable as e: assert "could not be read" in str(e) and "boom" in str(e), str(e)
    child.write_text('import sys; sys.stdout.buffer.write(b"\\xff\\xfe junk")', encoding="utf-8")
    try: OQ.yes_gate(1679); raise AssertionError("undecodable output must raise GateUnreadable")
    except OQ.GateUnreadable: pass
    child.write_text('import sys; sys.stdout.write("CLOSED: no owner_q answer\\n"); sys.exit(1)', encoding="utf-8")
    assert OQ.yes_gate(1679) is False                                   # a real closed gate is still plain False
finally:
    _sp.run = _rg; OQ.gate_child_cmd = _cmd
print("ok owner_q #1679 yes_gate reads UTF-8 under cp1255, unreadable raises")

# ---------- #2093: comments() retries a failed read; unreadable is never "no open question" ----------
import io as _io, contextlib as _cl
OQ.CACHE_TTL = 0; OQ.CACHE = tmp / "oq2093.json"; OQ._save({"issue": 205, "posted": []})
_ok = json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": False}, "nodes": [{"body": "x"}]}}}}})
class Flaky:
    def __init__(self, fails): self.fails, self.calls = fails, 0
    def __call__(self, *a, **kw):
        self.calls += 1
        if self.calls <= self.fails: return 1, "HTTP 502: bad gateway\nmore"
        return 0, _ok
_sl = OQ.time.sleep; OQ.time.sleep = lambda s: None
_old_gh, _old_gr = OQ.GH, OQ.gate_read
try:
    g = Flaky(2); r = OQ.comments(7, g)
    assert r == [{"body": "x"}] and g.calls == 3, (r, g.calls)           # fails twice, then succeeds
    OQ.CACHE.unlink(missing_ok=True); OQ._save({"issue": 205, "posted": []})
    g = Flaky(9); assert OQ.comments(8, g) is None and g.calls == 3, g.calls   # 3 tries, then None
    # gate: unreadable -> "unreadable, retry", exit 2, never "no open question"
    OQ.GH = Flaky(99); OQ.gate_read = lambda n, **k: (None, None)
    buf = type('B', (_io.StringIO,), {'reconfigure': lambda self, **k: None})()
    with _cl.redirect_stdout(buf): rc = OQ.main(["gate", "64"])
    assert rc == 2 and "unreadable, retry" in buf.getvalue() and "no open question" not in buf.getvalue(), buf.getvalue()
finally: OQ.time.sleep = _sl; OQ.GH, OQ.gate_read = _old_gh, _old_gr
# note of PR #2099: inside a runner pass (no_wait) a failed read is tried once, no retry sleep
_slp = []; OQ.READ_SLEEP = _slp.append; g = Flaky(9)
with ghcache.no_wait(): OQ._read_retry(g, ["x"])
assert g.calls == 1 and not _slp, (g.calls, _slp)
print("ok owner_q #2093 comments retries 3x, gate says unreadable, retry")

# #2095: a guard refusal is told to the caller (reason + retry hint), the pinned questions issue is exempt from slow mode,
# and a stale low GraphQL-answer reading no longer holds the guard in slow mode
import budget as BG
OQ.CACHE_TTL = 0; OQ.CACHE = tmp / "oq2095.json"; OQ._save({"issue": 205, "posted": []})
now = time.time()
BG.observe_gql("app", 1950, 5000, now + 3000, now)                        # 39 percent left, fresh
BG.observe("app", 4963, 5000, now)                                       # the raw REST reading: 99 percent
BG.observe("app", 4963, 5000, now); RD = ghcache.caller_of(["gh", "api"]).split(":")[0]; BG._save({**BG._load(), "_last": {RD: now}})
def guarded(*a, **kw):                                                   # what the real path does: ask the guard first
    ok, why = ghcache.read_allowed(["gh", "api", "graphql"], "app")
    if not ok: return 1, why
    return 0, json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}}})
BG.SHARES[RD] = 1
assert OQ.comments(64, guarded) is None and "retry in" in OQ.LAST_WHY and "budget guard" in OQ.LAST_WHY, OQ.LAST_WHY   # other issue: refused WITH the hint
assert OQ.comments(205, guarded) == [] and not OQ.LAST_WHY, OQ.LAST_WHY    # the pinned questions issue is exempt from slow mode
BG.observe_gql("app", 1950, 5000, now + 3000, now - BG.GQL_MAX_AGE - 5)    # an old low answer reading is stale
assert BG.pct("app", now) == 99, BG.pct("app", now)
OQ._save({"issue": 205, "posted": []}); OQ.CACHE_TTL = 0
BG.observe_gql("app", 1950, 5000, now + 3000, now)
buf = type('B', (io.StringIO,), {'reconfigure': lambda self, **k: None})()
OQ.GH = lambda *a, **kw: (1, "GitHub budget guard: under 40% left (app:graphql-answer), owner_q reads at most every 30 s, retry in 12 s")
with contextlib.redirect_stdout(buf): assert OQ.main(["open"]) == 1
assert "retry in 12 s" in buf.getvalue(), buf.getvalue()
print("ok owner_q #2095 guard reason + retry hint, pinned issue exempt, stale gql reading dropped")

# #2096: the gate counts an answer to ANY question of the same gate (the reviewer's own too); a duplicate closed with an ANSWERED marker only never keeps it closed
RK, DK = "a1" * 6, "b2" * 6
rq = {"body": OQ.body(RK, "review-70", "QUESTION: merge ok?", gates=[70]), "reactionGroups": []}      # reviewer card (answered, final)
dq = {"body": OQ.body(DK, "orchestrator", "QUESTION: merge ok?", gates=[70]), "reactionGroups": []}    # duplicate, closed with no record
mk = {"body": f"ANSWERED owner-q:{DK}\n" + OQ.MARK}
_bot = {"login": "oren-study-bot"}
chat = {"body": OQ.chat_answer_body(RK, "כן", "כן"), "author": _bot}; fin = {"body": f"<!-- owner-answer-final:{RK} -->", "author": _bot}
assert OQ.merge_state(70, [], [rq, dq]) == "closed", "unanswered gate stays closed"
assert OQ.merge_state(70, [{"body": OQ.answer_body(RK, "כן")}], [rq, dq]) == "open", "#2096: the answer to the reviewer's question opens the gate"
assert OQ.merge_state(70, [chat, fin], [rq, dq]) == "open", "#2096: a chat answer to it too"
assert OQ.merge_state(70, [mk], [dq]) == "closed", "a lone marker with no record never opens it"
assert OQ.merge_state(70, [{"body": OQ.answer_body(RK, "כן")}, mk], [rq, dq]) == "open", "#2096: answered + duplicate closed without record = open"
assert OQ.merge_state(71, [], [rq]) == "none", "the reviewer question alone is still no merge gate"
print("ok owner_q #2096 gate counts any question of the gate")

# #2114: the real 2092 shape: the answered reviewer question has only the '**#n**' header (no gates marker), the duplicate has the marker and no answer
RK2, DK2 = "c3" * 6, "d4" * 6
rq2 = {"body": OQ.body(RK2, "review-72", "QUESTION: merge ok?"), "reactionGroups": []}
dq2 = {"body": OQ.body(DK2, "orchestrator", "QUESTION: merge ok?", gates=[72]), "reactionGroups": []}
chat2 = {"body": OQ.chat_answer_body(RK2, "כן", "כן"), "author": _bot}; fin2 = {"body": f"<!-- owner-answer-final:{RK2} -->", "author": _bot}
assert "gates:" not in rq2["body"] and "**#72**" in rq2["body"], rq2["body"]
assert OQ.gate(72, [chat2, fin2], [rq2, dq2]), "gate() sees the answer"
assert OQ.merge_state(72, [chat2, fin2], [rq2, dq2]) == "open", "#2114: answer on a header-only reviewer question + unanswered duplicate gate = open"
assert OQ.merge_state(72, [], [rq2, dq2]) == "closed", "#2114: unanswered stays closed"
assert OQ.merge_state(72, [], [rq2]) == "none", "#2114: a header-only reviewer question alone is no merge gate"
print("ok owner_q #2114 merge_state matches questions like gate()")

# #2270: the read commands run in ghcache.cli_mode (no rate-limit sleeps, a short deadline); writes do not
assert OQ.cli_reads(["open"]) and OQ.cli_reads(["gate", "#5"]) and OQ.cli_reads(["gate", "game#5"]) and OQ.cli_reads(["--repo", "game", "open"])
assert not OQ.cli_reads(["ask", "k", "t"]) and not OQ.cli_reads([]) and not OQ.cli_reads(["answered", "k"])
print("ok owner_q #2270 cli read mode")

# #2379: a question that is no owner decision makes no owner card (it goes to the orchestrator)
_al = []; _oa = OQ.nd_alarm; OQ.nd_alarm = lambda m, w="": _al.append(m)
for _q in ("QUESTION: which fixes does the reviewer want? The reviewer text was not delivered to me",
           "QUESTION: the review text is missing, what should I fix?",
           "QUESTION: message from the system, details on GitHub",
           "QUESTION: <placeholder>"):
    assert OQ.non_decision(_q), _q
    r = OQ.post("#2354", _q); assert r == "" and isinstance(r, OQ.Refused), ("no card, a separate value", _q)
assert len(_al) == 4, "the orchestrator is alarmed each time"
# a real KEEP question that merely ends in the placeholder words still makes a card
assert not OQ.non_decision("QUESTION: Allow 20 USD more API credit this month? details on GitHub")
assert not OQ.non_decision("QUESTION: add the Cloudflare token as a GitHub secret") and not OQ.non_decision("QUESTION: כחול או ירוק?")
# a cloud-worker window (issue-N): only a KEEP kind with a PR link and a recommendation becomes a card
assert OQ.non_decision("QUESTION: which colour?", "issue-2397") == "worker question, not a KEEP kind"
assert OQ.non_decision("QUESTION: add the API key secret? I recommend yes", "issue-2397") == "card names no PR"
assert OQ.non_decision("QUESTION: PR #5: add the API key secret?", "issue-2397") == "card has no recommendation"
assert not OQ.non_decision("QUESTION: PR #5: add the API key secret? I recommend yes", "issue-2397")
assert not OQ.non_decision("QUESTION: which colour?", "#2397"), "other windows (orchestrator, merge-ok) are unchanged"
_n = len(_al); assert isinstance(OQ.post("issue-2397", "QUESTION: which colour?"), OQ.Refused) and len(_al) == _n + 1
OQ.nd_alarm = _oa
# the CLI says refused, not 'already posted'
import io as _io2, contextlib as _cl2
class _SIO(_io2.StringIO):
    def reconfigure(self, **kw): pass
_b = _SIO(); OQ.nd_alarm = lambda m, w="": None
with _cl2.redirect_stdout(_b): assert OQ.main(["ask", "#2354", "the reviewer text is missing", "--why", "בדיקה", "--keep", "judgment"]) == 0
assert "refused: not an owner decision" in _b.getvalue() and "already posted" not in _b.getvalue(), _b.getvalue()
OQ.nd_alarm = _oa
# owner_q open lists only real decisions: sweep finds and closes the old non-decision cards
gs = FakeGH(); OQ.GH = gs; _st0 = OQ.STATE; OQ.STATE = tmp / "owner_q_2379.json"; OQ.TRANSLATE = lambda t: "תרגום."
OQ.post("#3002", "QUESTION: add the Cloudflare token as a GitHub secret")
_old = OQ.body(OQ.key_of("#3003", "QUESTION: message from the system, details on GitHub"), "#3003", "QUESTION: message from the system, details on GitHub")   # an old card, written before the rule
gs.issues[next(iter(gs.issues))]["comments"].append({"body": _old, "url": "https://github.com/x/y/issues/1#old", "reactionGroups": []})
_ok = OQ.key_of("#3002", "QUESTION: add the Cloudflare token as a GitHub secret")
_bad = OQ.key_of("#3003", "QUESTION: message from the system, details on GitHub")
OQ._state().setdefault("texts", {})
_s = OQ._state(); _s.setdefault("texts", {})[_bad] = {"text": "QUESTION: message from the system, details on GitHub", "en": ""}; OQ._save(_s)
assert OQ.sweep(False, gs) == [_bad], "dry run lists only the non-decision card"
assert OQ.sweep(True, gs) == [_bad] and OQ.sweep(False, gs) == [], "applied: the card is closed, open_list holds only real decisions"
assert [q["key"] for q in OQ.open_list(gs)] == [_ok]
# review round 2: the real old cards are TRANSLATED: `text` holds the Hebrew (or the FALLBACK_HE line + link), `en` the English non-decision
_cards = {"#3004": ("QUESTION: the reviewer text was not delivered, which fixes does the reviewer want?", "הטקסט של הסוקר לא הגיע. אילו תיקונים?"),
          "#3005": ("QUESTION: message from the system, details on GitHub", OQ.FALLBACK_HE + " https://github.com/x/y/issues/3005"),
          "#3006": ("", OQ.FALLBACK_HE + " https://github.com/x/y/issues/3006")}      # the fallback line alone, no English original left
_tr = {}
for _w, (_en, _he) in _cards.items():
    _k = OQ.key_of(_w, _en or _w); _tr[_k] = (_en, _he)
    gs.issues[next(iter(gs.issues))]["comments"].append({"body": OQ.body(_k, _w, _en or "QUESTION: x"), "url": f"https://github.com/x/y/issues/1#{_k}", "reactionGroups": []})
_s = OQ._state()
for _k, (_en, _he) in _tr.items(): _s["texts"][_k] = {"text": _he, "en": _en}
OQ._save(_s)
assert OQ.non_decision(_tr[next(iter(_tr))][1]) == "", "the Hebrew text alone would be missed (English-only patterns)"
assert sorted(OQ.sweep(False, gs)) == sorted(_tr), "translated and fallback cards are found by their English original"
assert sorted(OQ.sweep(True, gs)) == sorted(_tr) and OQ.sweep(False, gs) == []
assert [q["key"] for q in OQ.open_list(gs)] == [_ok], "open_list holds only the real decision"
# a real translated decision (Hebrew text, English KEEP original) and the fallback of a real question are never swept
assert not OQ.card_non_decision({"text": "להוסיף מפתח?", "en": "QUESTION: add the Cloudflare token as a GitHub secret"})
assert not OQ.card_non_decision({"text": OQ.FALLBACK_HE + " https://github.com/x/y/issues/9", "en": "QUESTION: Allow 20 USD more API credit? details on GitHub"})
OQ.GH = R.gh; OQ.STATE = _st0
print("ok owner_q #2379 no card for non-decisions; sweep keeps open list real")

# #2589: replace an open card (retire the old key, post a new one for the same window); a text-less card is refused
gs = FakeGH(); OQ.GH = gs; _st0 = OQ.STATE; OQ.STATE = tmp / "owner_q_2589.json"; OQ.TRANSLATE = lambda t: "תרגום."
_u = OQ.post("#2589", "QUESTION: Allow 20 USD more API credit this month? details on GitHub")
_old = [q["key"] for q in OQ.open_list(gs)]
assert len(_old) == 1, _old
_r, _e = OQ.replace(_old[0], "QUESTION: Allow 20 USD more API credit this month, for the voice run?", gh=gs)
_new = [q["key"] for q in OQ.open_list(gs)]
assert _r and not _e and len(_new) == 1 and _new[0] != _old[0], (_r, _e, _new)
assert OQ.replace("0" * 12, "QUESTION: x", gh=gs)[0] is None, "unknown key"
_r2, _e2 = OQ.replace(_new[0], "QUESTION:   ", gh=gs)
assert isinstance(_r2, OQ.Refused) and _e2 and [q["key"] for q in OQ.open_list(gs)] == _new, "empty replacement keeps the old card"
_r3, _ = OQ.replace(_new[0], "QUESTION: Allow 20 USD more API credit this month, for the voice run?", gh=gs)   # same text: still a NEW key
assert _r3 and [q["key"] for q in OQ.open_list(gs)] not in (_old, _new)
_n = len(posts(gs))
assert isinstance(OQ.post("#2590", "QUESTION: "), OQ.Refused) and isinstance(OQ.post("#2590", ""), OQ.Refused) and len(posts(gs)) == _n, "empty text: no card"
_g1 = OQ.post("#2591", "QUESTION: Allow 5 USD more API credit for the gated PR?", gates=(77,))
_gk = next(q["key"] for q in OQ.open_list(gs) if q["window"] == "#2591")
assert OQ.replace(_gk, "QUESTION: Allow 5 USD more API credit for the gated PR, voice run?", gh=gs)[0]
assert [q["gates"] for q in OQ.open_list(gs) if q["window"] == "#2591"] == [[77]], "replacement keeps the gates"
OQ.GH = R.gh; OQ.STATE = _st0
print("ok owner_q #2589 replace + empty text refused")

# #2633: "GitHub is busy" names the real cause (auth / 404), not a rate limit by default
_why = OQ._busy_text("HTTP 404: Not Found\nmore")
assert "404" in _why and "queued" in _why and "busy" not in _why and "refused" in _why, _why
assert "busy" in OQ._busy_text("API rate limit exceeded for installation") and "rate limit" in OQ._busy_text("API rate limit exceeded for installation")
assert "queued" in OQ._busy_text("")
print("ok owner_q #2633 busy message names the cause")

# #2634: a chat answer opens the merge gate at once from the LOCAL chat record (no GitHub post, no App token); GitHub-only paths unchanged
CK = QK; qcs = [{"body": OQ.body(QK, "remote-64", "QUESTION: design ok?"), "reactionGroups": []}, {"body": OQ.body("1" * 12, "remote-65", "QUESTION: other?"), "reactionGroups": []}]
qcs2 = [{**qcs[0], "body": OQ.body(QK, "remote-64", "QUESTION: design ok?", gates=[64])}]
rec = {"body": OQ.chat_answer_body(CK, "כן", "הוא אמר כן"), "author": {"login": "oren-study-bot"}}; fin = {"body": f"<!-- owner-answer-final:{CK} -->", "author": {"login": "oren-study-bot"}}
LOC = {CK: {"answer": "כן", "final": True, "undo": False}}
assert OQ.gate(64, [], qcs, LOC) == ["כן (inspector chat, local)"], "local final chat record = OPEN without any GitHub record"
assert OQ.merge_state(64, [], qcs2, LOC) == "open" and OQ.merge_state(64, [], qcs2) == "closed", "no local record = still closed"
assert OQ.gate(64, [rec, fin], qcs, LOC) == ["כן (inspector chat)"], "GitHub record and local record = one answer, not two"
assert OQ.gate(65, [], qcs, LOC) == [], "a local record for another issue's question does not count"
assert OQ.gate(64, [], qcs, {CK: {**LOC[CK], "final": False}}) == [] and OQ.gate(64, [], qcs, {CK: {**LOC[CK], "undo": True}}) == [], "not final / undone = closed"
assert OQ.gate(64, [], qcs, {CK: "junk"}) == [] and OQ.gate(64, [], qcs, {"2" * 12: LOC[CK]}) == [], "junk or an unknown key = closed"
_cs, OQ.CHAT_STATE = OQ.CHAT_STATE, Path(tempfile.mkdtemp(prefix="lc-")) / "qwin_chat.json"
assert OQ.local_chat() == {}; OQ.CHAT_STATE.write_text(json.dumps(LOC), encoding="utf-8"); assert OQ.local_chat() == LOC
OQ.CHAT_STATE.write_text("[1]", encoding="utf-8"); assert OQ.local_chat() == {}; OQ.CHAT_STATE = _cs
# the alarm / card says why and what the owner adds
_l, OQ.LOG = OQ.LOG, Path(tempfile.mkdtemp(prefix="al-")) / "owner_q.log"
OQ.LOG.write_text("2026-12-06 20:53:00 post_app #2620 failed rc=1: 'no App token: not posting under another login (#800)'\n", encoding="utf-8")
w = OQ.app_why(); assert "no App token" in w and "owner_run.py (" in w and ".pem" in w and "2634_app_token" not in w, w
OQ.LOG.write_text("2026-12-06 20:53:00 post_app #2620 failed rc=1: 'HTTP 403 rate limit'\n", encoding="utf-8")
assert "token present" in OQ.app_why() and "rate limit" in OQ.app_why()
OQ.LOG.write_text("2026-12-06 20:53:00 post_app #2620 ok\n", encoding="utf-8"); assert "did not fail" in OQ.app_why(); OQ.LOG = _l
print("ok owner_q #2634 local chat gate + alarm reason")

# #2838: only an approving answer opens a gate: 'no' / 'not now' (or a thumbs-down) keeps the held work held; one approving answer opens it
_gq = [{"body": OQ.body(QK, "remote-64", "QUESTION: go on?", gates=[64]), "reactionGroups": []}]
for _a in ("לא", "לא עכשיו", "לא, לא עכשיו", "no", "No, not now", "not now", "later", "אחר כך"):
    assert OQ.merge_state(64, [{"body": OQ.answer_body(QK, _a)}], _gq) == "closed", f"#2838: the answer {_a!r} keeps the gate closed"
for _a in ("כן", "yes", "מאשר מיזוג", "approve", "1) כן", "A: simple one", "2) blue"):
    assert OQ.merge_state(64, [{"body": OQ.answer_body(QK, _a)}], _gq) == "open", f"#2838: the answer {_a!r} opens the gate"
_t = lambda a, at: {"body": OQ.answer_body(QK, a), "createdAt": at}   # #2965: real comments carry a time; an untimed refusal always closes
assert OQ.merge_state(64, [_t("no", "2026-12-08T08:00:00Z"), _t("yes", "2026-12-08T09:00:00Z")], _gq) == "open", "#2838: a later yes opens it"
assert OQ.merge_state(64, [_t("yes", "2026-12-08T08:00:00Z"), _t("no", "2026-12-08T09:00:00Z")], _gq) == "closed", "#2838: a later no closes it again"
_gq2 = [{"body": _gq[0]["body"], "reactionGroups": [{"content": "THUMBS_DOWN", "users": {"nodes": [{"login": trust.OWNER}]}}]}]
assert OQ.merge_state(64, [], _gq2) == "closed", "#2838: a thumbs-down is a no"
assert OQ.refusal("לא") and OQ.refusal("Not now (inspector chat)") and OQ.refusal("reaction THUMBS_DOWN") and not OQ.refusal("כן") and not OQ.refusal("reaction THUMBS_UP")
_gr, _lc = OQ.gate_read, OQ.local_chat
OQ.gate_read = lambda n, **kw: ([{"body": OQ.answer_body(QK, "לא עכשיו")}], _gq); OQ.local_chat = lambda: {}
_out = _Out()
with contextlib.redirect_stdout(_out): _rc = OQ.main(["gate", "#64"])
OQ.gate_read, OQ.local_chat = _gr, _lc
assert _rc == 1 and _out.getvalue().startswith("CLOSED"), _out.getvalue()
assert "do not answer" not in OQ.body(QK, "remote-64", "QUESTION: go on?", gates=[64]).lower()
print("ok owner_q #2838 a no / not-now answer keeps the gate closed")

# #2965: the latest owner answer is chosen by its time across every source (records, chat, local chat, reactions), not by source order
def _rx(content, at=None, who=None):
    """A question comment's owner reaction as GraphQL returns it: the group (users) plus the reaction node with its time (None = no time read)."""
    who = who or trust.OWNER
    node = {"content": content, "user": {"login": who}}
    if at: node["createdAt"] = at
    return {"reactionGroups": [{"content": content, "users": {"nodes": [{"login": who}]}}], "reactions": {"nodes": [node]}}
def _q64(**kw): return {"body": OQ.body(QK, "remote-64", "QUESTION: go on?", gates=[64]), **kw}
def _rec(text, at=None): return {"body": OQ.answer_body(QK, text), "author": {"login": "oren-study-bot"}, **({"createdAt": at} if at else {})}
T1, T2 = "2026-12-08T08:00:00Z", "2026-12-08T09:00:00Z"
for _name, _first, _second, _want in (("reaction yes, then text no", "THUMBS_UP", "לא", "closed"), ("reaction no, then text yes", "THUMBS_DOWN", "כן", "open")):
    assert OQ.merge_state(64, [_rec(_second, T2)], [_q64(**_rx(_first, T1))]) == _want, f"#2965: {_name}"
for _name, _first, _second, _want in (("text yes, then reaction no", "כן", "THUMBS_DOWN", "closed"), ("text no, then reaction yes", "לא", "THUMBS_UP", "open")):
    assert OQ.merge_state(64, [_rec(_first, T1)], [_q64(**_rx(_second, T2))]) == _want, f"#2965: {_name}"
assert OQ.gate(64, [_rec("כן", T2)], [_q64(**_rx("THUMBS_DOWN", T1))]) == ["reaction THUMBS_DOWN", "כן"], "#2965: gate lists oldest first by time"
# the inspector chat record (its comment time) against a reaction, and the local chat record (its own time)
_chat = lambda a, at: {"body": OQ.chat_answer_body(QK, a, "q") + f"\n<!-- owner-answer-final:{QK} -->", "author": {"login": "oren-study-bot"}, "createdAt": at}
assert OQ.merge_state(64, [_chat("לא", T2)], [_q64(**_rx("THUMBS_UP", T1))]) == "closed", "#2965: reaction yes, then chat no"
assert OQ.merge_state(64, [_chat("כן", T2)], [_q64(**_rx("THUMBS_DOWN", T1))]) == "open", "#2965: reaction no, then chat yes"
assert OQ.merge_state(64, [_chat("כן", T1)], [_q64(**_rx("THUMBS_DOWN", T2))]) == "closed", "#2965: chat yes, then reaction no"
assert OQ.merge_state(64, [], [_q64(**_rx("THUMBS_UP", T1))], {QK: {"answer": "לא", "final": True, "undo": False, "at": T2}}) == "closed", "#2965: reaction yes, then local chat no"
assert OQ.merge_state(64, [], [_q64(**_rx("THUMBS_DOWN", T1))], {QK: {"answer": "כן", "final": True, "undo": False, "at": T2}}) == "open", "#2965: reaction no, then local chat yes"
# an archived reaction marker carries its time; one written before this fix has none
_arch = lambda c, at="": {"body": OQ.body(QK, "remote-64", "QUESTION: go on?", gates=[64]) + f"\n<!-- archived-reaction:{c}{' at=' + at if at else ''} -->", "author": {"login": "oren-study-bot"}}
assert OQ.merge_state(64, [_rec("לא", T2)], [_arch("THUMBS_UP", T1)]) == "closed" and OQ.merge_state(64, [_rec("כן", T2)], [_arch("THUMBS_DOWN", T1)]) == "open", "#2965: archived marker with a time"
# no readable time: never opens a gate over a refusal (a refusal wins), and alone it still answers
assert OQ.merge_state(64, [_rec("לא", T2)], [_q64(**_rx("THUMBS_UP"))]) == "closed", "#2965: a reaction yes with no time never opens over a text no"
assert OQ.merge_state(64, [_rec("לא", T2)], [_arch("THUMBS_UP")]) == "closed", "#2965: an archived marker with no time never opens over a text no"
assert OQ.merge_state(64, [_rec("כן", T1)], [_q64(**_rx("THUMBS_DOWN"))]) == "closed", "#2965: a reaction no with no time still closes the gate"
assert OQ.merge_state(64, [_rec("כן", T1)], [_arch("THUMBS_DOWN")]) == "closed", "#2965: an archived no with no time still closes the gate"
assert OQ.merge_state(64, [], [_q64(**_rx("THUMBS_UP"))]) == "open" and OQ.merge_state(64, [], [_arch("THUMBS_UP")]) == "open", "#2965: an untimed yes alone still opens"
assert OQ.gate(64, [], [_q64(**_rx("THUMBS_UP", T1, who="someone-else"))]) == [], "#2965: another login's reaction never counts"
# #2965 review: a queued chat yes (answered T1, posted T3) against a later thumbs-down (T2); local vs GitHub chat; untimed local refusal
T3 = "2026-12-08T10:00:00Z"
_chat_loc = lambda a, at=None: {QK: {"answer": a, "final": True, "undo": False, **({"at": at} if at else {})}}
assert OQ.merge_state(64, [_chat("כן", T3)], [_q64(**_rx("THUMBS_DOWN", T2))], _chat_loc("כן", T1)) == "closed", "#2965: chat yes answered T1 (posted T3) never opens over a thumbs-down at T2"
assert OQ.gate(64, [_chat("כן", T3)], [_q64(**_rx("THUMBS_DOWN", T2))], _chat_loc("כן", T1)) == ["כן (inspector chat)", "reaction THUMBS_DOWN"], "#2965: one chat answer, timed by the local record (T1), then the reaction"
assert OQ.merge_state(64, [_chat("כן", T1), _rec("לא", T2)], [_q64()], _chat_loc("כן", T3)) == "open", "#2965: chat yes T1, text no T2, local yes T3: the latest answer is yes"
assert OQ.gate(64, [_chat("1) go", T1)], [_q64()], _chat_loc("1", T2)) == ["1) go (inspector chat)", "1 (inspector chat, local)"], "#2965: a different answer text is not deduped across sources"
assert OQ.merge_state(64, [], [_q64(**_rx("THUMBS_UP", T1))], _chat_loc("לא")) == "closed", "#2965: an untimed local refusal (an old record) closes the gate over a timed yes"
assert OQ.merge_state(64, [], [_q64(**_rx("THUMBS_UP", T1))], _chat_loc("כן")) == "open", "#2965: an untimed local yes alone still opens"
assert OQ.merge_state(64, [_rec("לא")], [_q64(**_rx("THUMBS_UP", T1))]) == "closed", "#2965: an untimed text refusal closes the gate over a timed yes"
# the GraphQL read of the pinned questions issue asks for the time of each reaction; other issues stay cheap
assert "reactions(" in OQ._CQ and "createdAt" in OQ._CQ.split("reactions(")[1] and "reactions(" not in OQ._CQ_PLAIN
print("ok owner_q #2965 latest answer by time across all sources")

# #2980: hold words keep the gate closed; of the reactions only thumbs-up opens and thumbs-down refuses, any other reaction is no answer
for _a in ("wait", "Wait, not yet", "stop", "Stop", "nope", "Nope.", "עוד לא", "עוד לא, חכה", "hold", "2) wait"):
    assert OQ.refusal(_a) and OQ.merge_state(64, [{"body": OQ.answer_body(QK, _a)}], _gq) == "closed", f"#2980: the hold word {_a!r} keeps the gate closed"
for _a in ("כן", "yes", "go on", "1) כן", "A: simple one", "2) blue", "stopwatch is fine", "nothing to add, approve"):
    assert not OQ.refusal(_a), f"#2980: {_a!r} is no refusal"
for _c in ("EYES", "CONFUSED", "HEART", "LAUGH", "HOORAY", "ROCKET", "THUMBS_SIDEWAYS"):
    assert OQ.gate(64, [], [_q64(**_rx(_c, T1))]) == [] and OQ.merge_state(64, [], [_q64(**_rx(_c, T1))]) == "closed", f"#2980: a lone {_c} reaction leaves the gate closed"
    assert OQ.merge_state(64, [_rec("כן", T1)], [_q64(**_rx(_c, T2))]) == "open", f"#2980: {_c} after a yes does not close it"
    assert OQ.merge_state(64, [_rec("לא", T1)], [_q64(**_rx(_c, T2))]) == "closed", f"#2980: {_c} after a no does not open it"
    assert OQ.merge_state(64, [], [_arch(_c, T1)]) == "closed", f"#2980: an archived {_c} marker is no answer"
assert OQ.gate(64, [], [_q64(**_rx("THUMBS_UP", T1))]) == ["reaction THUMBS_UP"] and OQ.merge_state(64, [], [_q64(**_rx("THUMBS_UP", T1))]) == "open", "#2980: thumbs-up opens"
assert OQ.merge_state(64, [], [_q64(**_rx("THUMBS_DOWN", T1))]) == "closed", "#2980: thumbs-down stays a refusal"
# a later approving answer opens a gate a hold word closed
assert OQ.merge_state(64, [_rec("wait", T1), _rec("yes", T2)], [_q64()]) == "open", "#2980: a yes after 'wait' opens"
assert OQ.merge_state(64, [_rec("yes", T1), _rec("stop", T2)], [_q64()]) == "closed", "#2980: 'stop' after a yes closes"
assert OQ.merge_state(64, [_rec("עוד לא", T1)], [_q64(**_rx("THUMBS_UP", T2))]) == "open", "#2980: a thumbs-up after 'עוד לא' opens"
# yes_gate (irreversible tools) is no looser: a hold word or a stray reaction is never a yes
assert not OQ.yes_in("OPEN: wait") and not OQ.yes_in("OPEN: reaction EYES")
# #2980 review: the question card follows the same rule: a lone EYES / CONFUSED reaction is no answer, so the card stays open for the owner; thumbs-up/down marks it answered
_own = lambda c: {"content": c, "users": {"nodes": [{"login": trust.OWNER}]}}
_qc = lambda *rs: {"body": OQ.body(QK, "remote-64", "QUESTION: go on?", gates=[64]), "author": {"login": trust.OWNER}, "reactionGroups": [_own(r) for r in rs]}
for _c in ("EYES", "CONFUSED", "HEART", "THUMBS_SIDEWAYS"):
    assert not OQ.owner_reacted(_qc(_c)) and OQ.answered_keys([_qc(_c)]) == set() and [o["key"] for o in OQ.open_questions([_qc(_c)])] == [QK], f"#2980: a lone {_c} keeps the question open"
for _c in ("THUMBS_UP", "THUMBS_DOWN"):
    assert OQ.owner_reacted(_qc(_c)) and OQ.answered_keys([_qc(_c)]) == {QK} and OQ.open_questions([_qc(_c)]) == [], f"#2980: {_c} marks the question answered"
assert OQ.answered_keys([_qc("EYES", "THUMBS_UP")]) == {QK}, "#2980: EYES next to a thumbs-up: still answered"
assert not any(OQ.archive_plan([dict(_qc("EYES"), createdAt="2020-01-01T00:00:00Z", url="u")]))   # an unanswered (EYES-only) question never moves to the archive
print("ok owner_q #2980 hold words and non-approving reactions")

# #2895: owner questions and answers are events of the factory journal (window + key + a count, never the text)
import factory_journal as _J
_q = _J.read(event="owner_question", runs=R.RUNS); _a = _J.read(event="owner_answer", runs=R.RUNS)
assert _q and all(set(e["detail"]) <= {"window", "key"} for e in _q), _q
assert _a and all(e["detail"].get("count", 0) >= 1 or set(e["detail"]) == {"key", "via"} for e in _a) and "Cloudflare" not in json.dumps(_J.read(runs=R.RUNS)), _a
print("ok owner_q #2895 journal events")

# #3278: the state file is saved atomically and an unreadable one is never overwritten with an empty state
_sd = Path(tempfile.mkdtemp()); OQ.STATE = _sd / "owner_q_3278.json"
_good = {"issue": 77, "posted": ["k1"], "texts": {"k1": {"text": "שאלה", "en": "a question"}}}
OQ._save(_good); assert OQ._state() == _good and not [p for p in _sd.iterdir() if p.name != OQ.STATE.name], "#3278: a normal save+read works, no temp file is left"
_before = OQ.STATE.read_bytes()
_real_replace = OQ.os.replace
def _boom(*a, **k): raise KeyboardInterrupt("killed between the temp write and the replace")
OQ.os.replace = _boom
try:
    try: OQ._save({"issue": 1, "posted": []}); raise AssertionError("the interrupt must propagate")
    except KeyboardInterrupt: pass
finally: OQ.os.replace = _real_replace
assert OQ.STATE.read_bytes() == _before and OQ._state() == _good, "#3278: an interrupted save leaves the old state file complete and readable"
assert [p.name for p in _sd.iterdir()] == [OQ.STATE.name], "#3278: the temp file of an interrupted save is cleaned up"
try: OQ._save({"bad": object()}); raise AssertionError("unserializable state must raise")
except TypeError: pass
assert OQ.STATE.read_bytes() == _before, "#3278: a failed serialization never touches the old file"
# an unreadable file: bad JSON, partial file, OSError
_real_state_alarm = OQ.state_alarm; _a3278 = []; OQ.state_alarm = _a3278.append
for _label, _bytes in (("bad json", b"{not json"), ("partial", _before[: len(_before) // 2]), ("empty", b"")):
    for _p in _sd.iterdir(): _p.unlink()
    OQ.STATE.write_bytes(_bytes); _a3278.clear(); OQ._SEEN_BAD.clear()
    s1 = OQ._state(); s1["issue"] = 5; OQ._save(s1)                       # the normal load -> change -> save path
    OQ._state(); OQ._state(); OQ._save({"issue": 9, "posted": []})
    assert OQ.STATE.read_bytes() == _bytes, f"#3278 {_label}: the unreadable file is never overwritten"
    _aside = [p for p in _sd.iterdir() if p.name != OQ.STATE.name]
    assert len(_aside) == 1 and _aside[0].read_bytes() == _bytes, f"#3278 {_label}: one copy kept aside: {_aside}"
    assert len(_a3278) == 1 and OQ.STATE.name in _a3278[0], f"#3278 {_label}: exactly one alarm, not one per call: {_a3278}"
# a fresh process (no in-memory memory) does not alarm or copy again for the same bytes
OQ._SEEN_BAD.clear(); OQ._state(); assert len(_a3278) == 1 and len([p for p in _sd.iterdir()]) == 2, "#3278: same bad bytes: no second alarm or copy"
# OSError on read (a directory where the file should be)
for _p in _sd.iterdir(): _p.unlink()
OQ.STATE.mkdir(); _a3278.clear(); OQ._SEEN_BAD.clear()
OQ._state(); OQ._save({"issue": 3, "posted": []})
assert OQ.STATE.is_dir() and len(_a3278) == 1, "#3278: an OSError read is not overwritten and alarms once"
OQ.STATE.rmdir()
# a missing file is a normal first start: empty state, no alarm, and it saves
_a3278.clear(); assert OQ._state() == {"issue": 0, "posted": []} and not _a3278
OQ._save({"issue": 4, "posted": []}); assert OQ._state()["issue"] == 4 and not _a3278, "#3278: a missing file starts empty and saves without an alarm"
# the real alarm goes through alerts.py (the file's existing alert route)
_raised = []; _ra = alerts.raise_alarm; alerts.raise_alarm = lambda rule, subject, text, **kw: _raised.append((rule, subject, text))
try: OQ.state_alarm = _real_state_alarm; OQ.state_alarm("owner_q state unreadable: x.json")
finally: alerts.raise_alarm = _ra
assert len(_raised) == 1 and _raised[0][0] == "owner-q-state-unreadable", _raised
print("ok owner_q #3278 atomic save and unreadable state")
import alerts as _al
_got = []; assert _al._raise_alarm("owner-q-state-unreadable", "owner_q", "x", path=tmp / "alerts_3278.json", inspector=lambda t: _got.append(t) or 0, tell=lambda t: (_ for _ in ()).throw(AssertionError("must not wake the orchestrator"))) == "inspector" and len(_got) == 1, "#3278: the alarm reaches the inspector only"
print("ok owner_q #3278 alarm route")

# #3607: `notgate KEY "reason"` marks a card as not a gate card: a refusal on it no longer closes the gates it links to
_NK = OQ.key_of("remote-3305", "QUESTION: delete old revisions?")
_nq = {"body": OQ.body(_NK, "remote-3305", "QUESTION: delete old revisions?", gates=[3305]), "reactionGroups": []}
_nrec = {"body": OQ.answer_body(_NK, "לא, עזוב"), "author": {"login": "oren-study-bot"}}
_ng = {"body": OQ.notgate_body(_NK, "delete-old-revisions question, not a merge card"), "author": {"login": "oren-study-bot"}}
assert OQ.merge_state(3305, [_nrec], [_nq]) == "closed", "#3607: a normal refusal still closes the gate"
assert OQ.gate(3305, [_nrec], [_nq]) == ["לא, עזוב"]
assert OQ.merge_state(3305, [_nrec], [_nq, _ng]) == "none", "#3607: a refusal on a not-gate card leaves the gate as if the card did not exist"
assert OQ.gate(3305, [_nrec], [_nq, _ng]) == [], "#3607: the answer stays on the card as history but counts for no gate"
assert OQ.merge_state(3305, [], [_nq, _ng]) == "none"
_nother = OQ.key_of("remote-3305", "QUESTION: merge ok?")
_nq2 = {"body": OQ.body(_nother, "remote-3305", "QUESTION: merge ok?", gates=[3305]), "reactionGroups": []}
assert OQ.merge_state(3305, [_nrec, {"body": OQ.answer_body(_nother, "כן")}], [_nq, _nq2, _ng]) == "open", "#3607: another card of the gate still counts"
assert OQ.merge_state(3305, [_nrec], [_nq, {**_ng, "author": {"login": "someone"}}]) == "closed", "#3607: only the App bot's record counts"
assert "delete-old-revisions" in _ng["body"] and "NOTGATE" in _ng["body"]
# the command: unknown key -> exit 2; known key -> a visible record posted as the App
_gn = FakeGH(); _in = OQ.find_issue(_gn); _gn.issues.setdefault(_in, {"title": OQ.TITLE, "comments": []})
_gn.issues[_in]["comments"].append({"body": _nq["body"], "reactionGroups": []})
assert OQ.mark_notgate("0" * 12, "r", gh=_gn) is None, "#3607: an unknown key is refused"
assert OQ.mark_notgate(_NK, "r", gh=_gn) is True and "NOTGATE owner-q:" + _NK in _gn.issues[_in]["comments"][-1]["body"]
_o = _Out()
with contextlib.redirect_stdout(_o): assert OQ.main(["notgate", "0" * 12, "r"]) == 2 and OQ.main(["notgate", "bad"]) == 2 and OQ.main(["notgate", _NK, " "]) == 2
# #3607: a merge-ok card and an approver-reject card are real gates: NOTGATE is refused and, if one exists anyway, ignored
import merge_ok as _MO
for _txt in (_MO.question(3585, "a" * 40, "t", "VERDICT: PASS", "o/r"), _MO.question(3585, "a" * 40, "t", "VERDICT: PASS", "o/r", _MO.WHY_REJECTED)):
    _pk = OQ.key_of("remote-3305", _txt)
    _pq = {"body": OQ.body(_pk, "remote-3305", _txt, gates=[3305]), "reactionGroups": []}
    _png = {"body": OQ.notgate_body(_pk, "x"), "author": {"login": "oren-study-bot"}}
    _pr = {"body": OQ.answer_body(_pk, "לא"), "author": {"login": "oren-study-bot"}}
    assert _pk not in OQ.notgate_keys([_pq, _png]), "#3607: NOTGATE ignored on a protected card"
    assert OQ.merge_state(3305, [_pr], [_pq, _png]) == "closed" and OQ.gate(3305, [_pr], [_pq, _png]) == ["לא"], "#3607: the refusal still closes the gate"
    _gp = FakeGH(); _ip = OQ.find_issue(_gp); _gp.issues.setdefault(_ip, {"title": OQ.TITLE, "comments": []}); _gp.issues[_ip]["comments"].append({"body": _pq["body"], "reactionGroups": []})
    assert OQ.mark_notgate(_pk, "r", gh=_gp) is None and len(_gp.issues[_ip]["comments"]) == 1, "#3607: mark_notgate refuses a protected card and writes nothing"
print("ok owner_q #3607 notgate")
# #3671: gate() with a merge card and an answered card in the comments must not crash (is_protected_card used a removed name)
_mt = _MO.question(3585, "b" * 40, "t", "VERDICT: PASS", "o/r")
_mk = OQ.key_of("remote-3671", _mt)
_mc = {"body": OQ.body(_mk, "remote-3671", _mt, gates=[3671]), "reactionGroups": []}
_ak = OQ.key_of("remote-3671", "QUESTION: other?")
_ac = {"body": OQ.body(_ak, "remote-3671", "QUESTION: other?", gates=[3671]), "reactionGroups": []}
_ar = {"body": OQ.answer_body(_ak, "כן"), "author": {"login": "oren-study-bot"}}
assert OQ.is_protected_card(_mt) and not OQ.is_protected_card("QUESTION: other?")
assert OQ.gate(3671, [_ar], [_mc, _ac]) == ["כן"], "#3671: gate() works with a merge card and an answered card"
assert OQ.merge_state(3671, [_ar], [_mc, _ac]) in ("open", "closed", "none")
print("ok owner_q #3671 gate with merge card")

# #3768: a merge card the runner retired (ANSWERED `retired:`, never an owner answer) is no gate of an approver-approved head; it is never an approval
_RH = "c" * 40; _RO = "d" * 40
_rk = lambda c: "7" * 11 + str(c)
def _rcard(k, pr, head, n=64): return {"body": OQ.body(k, f"remote-{n}", "merge-ok card", gates=[n]) + f"\nmerge-ok PR #{pr} head {head}", "reactionGroups": []}
def _rret(k, why="retired: rerouted to the Opus approver (#3295)"): return {"body": f"ANSWERED owner-q:{k} {why}\n" + OQ.MARK, "author": {"login": "oren-study-bot"}}
_MO.carry_map = lambda: {}
_cur, _oth, _old = _rcard(_rk(1), 9, _RH), _rcard(_rk(2), 8, _RH), _rcard(_rk(3), 9, _RO)
AP = dict(approver_ok=True, pr=9, head=_RH)
assert OQ.merge_state(64, [], [_cur, _rret(_rk(1))], **AP) == "none", "#3768 case 1: card of the current head retired as rerouted + approver APPROVE: not closed"
assert OQ.merge_state(64, [], [_cur, _rret(_rk(1), _MO.CLOSED_BY_RUNNER)], **AP) == "none", "#3768: also a card closed by the runner (head moved)"
assert OQ.merge_state(64, [], [_oth, _rret(_rk(2)), _old, _rret(_rk(3))], **AP) == "none", "#3768 case 2: retired cards of another PR / an older head of the same issue hold nothing"
assert OQ.merge_state(64, [], [_cur, _rret(_rk(1))]) == "closed", "#3768: no approver approval: a retired card alone is not an approval (unchanged)"
assert OQ.merge_state(64, [], [_cur, _rret(_rk(1))], approver_ok=True) == "closed", "#3768: no pr/head: nothing is ignored"
assert OQ.merge_state(64, [{"body": OQ.answer_body(_rk(1), "לא")}], [_cur, _rret(_rk(1))], **AP) == "closed", "#3768: an owner 'no' on a retired card still closes the gate"
assert OQ.merge_state(64, [], [_cur, _rret(_rk(1)), _rcard(_rk(4), 9, _RH)], **AP) == "closed", "#3768: an OPEN card of the current head still closes it"
assert OQ.merge_state(64, [], [_cur, _rret(_rk(1)), {"body": gb, "reactionGroups": []}], **AP) == "closed", "#3768: another open owner question gating the issue still closes it"
assert OQ.merge_state(64, [{"body": OQ.answer_body(_rk(4), "מאשר מיזוג")}], [_cur, _rret(_rk(1)), _rcard(_rk(4), 9, _RH)], **AP) == "open", "#3768: an owner answer to another card still opens it"
_MO.carry_map = _carry
print("ok owner_q #3768 retired merge card is no gate of an approved head")

# ---------- #3613: a transient PermissionError (Windows lock) on load or save is retried, never skipped silently ----------
_a3613 = []; _real_alarm3613 = OQ.state_alarm; OQ.state_alarm = _a3613.append
_slept3613 = []; _real_sleep3613 = OQ._retry_sleep; OQ._retry_sleep = _slept3613.append
for _p in _sd.iterdir(): _p.unlink() if _p.is_file() else _p.rmdir()
OQ._save({"issue": 7, "posted": ["a"]}); _good3613 = OQ.STATE.read_bytes()
_real_read = Path.read_text; _real_rb = Path.read_bytes
def _lock_reads(n):
    left = [n]
    def rt(self, *a, **k):
        if self.name == OQ.STATE.name and left[0] > 0: left[0] -= 1; raise PermissionError(13, "locked")
        return _real_read(self, *a, **k)
    def rb(self, *a, **k):                         # a real lock blocks the byte read too: nothing to copy aside
        if self.name == OQ.STATE.name and left[0] > 0: raise PermissionError(13, "locked")
        return _real_rb(self, *a, **k)
    Path.read_bytes = rb
    return rt, left
try:
    # load: lock released within the retries -> the load succeeds, no alarm, no copy aside
    rt, left = _lock_reads(4); Path.read_text = rt; _slept3613.clear()
    assert OQ._state()["issue"] == 7 and not _a3613 and left[0] == 0, "#3613: load succeeds when the lock goes within the retries"
    assert len(_slept3613) == 4 and all(0.2 <= x <= 1 for x in _slept3613), f"#3613: short backoff 0.2-1 s between tries: {_slept3613}"
    # load: lock never released -> exactly one alarm, file untouched, no copy aside, 5 tries
    _a3613.clear(); OQ._SEEN_BAD.clear(); rt, left = _lock_reads(99); Path.read_text = rt; _slept3613.clear()
    st, ok = OQ._read_state()
    assert not ok and len(_a3613) == 1 and 99 - left[0] == 5, f"#3613: 5 tries then one alarm, not one per try: {_a3613} {99 - left[0]}"
    OQ._save({"issue": 99, "posted": []})
    Path.read_text = _real_read; Path.read_bytes = _real_rb
    assert OQ.STATE.read_bytes() == _good3613 and [p.name for p in _sd.iterdir()] == [OQ.STATE.name], "#3613: a file that stays unreadable is never overwritten, nothing copied aside"
finally: Path.read_text = _real_read; Path.read_bytes = _real_rb
# save: os.replace locked, released within the retries -> saved atomically, temp file gone
_real_replace = OQ.os.replace; _calls = [0]
def _flaky_replace(a, b):
    _calls[0] += 1
    if _calls[0] <= 4: raise PermissionError(13, "locked")
    return _real_replace(a, b)
OQ.os.replace = _flaky_replace; _slept3613.clear(); _a3613.clear()
try: OQ._save({"issue": 8, "posted": []})
finally: OQ.os.replace = _real_replace
assert OQ._state()["issue"] == 8 and _calls[0] == 5 and not _a3613, "#3613: save retries os.replace and succeeds"
assert [p.name for p in _sd.iterdir()] == [OQ.STATE.name], "#3613: no temp file left"
# save: never released -> 5 tries, one alarm, the old file is intact, temp file gone, the error still reaches the caller
_before3613 = OQ.STATE.read_bytes(); _calls[0] = 0
def _stuck_replace(a, b): _calls[0] += 1; raise PermissionError(13, "locked")
OQ.os.replace = _stuck_replace; _a3613.clear()
try:
    try: OQ._save({"issue": 9, "posted": []}); raise AssertionError("a save that never succeeds must not be silent")
    except PermissionError: pass
finally: OQ.os.replace = _real_replace
assert _calls[0] == 5 and len(_a3613) == 1 and OQ.STATE.read_bytes() == _before3613, f"#3613: one alarm after 5 tries, old file intact: {_calls[0]} {_a3613}"
assert [p.name for p in _sd.iterdir()] == [OQ.STATE.name], "#3613: no temp file left after a failed save"
OQ.state_alarm = _real_alarm3613; OQ._retry_sleep = _real_sleep3613
print("ok owner_q #3613 PermissionError retried on load and save, one alarm when it still fails")

# ---- #4594 (Acceptance 3): post() is never held or dropped by owner_auto, even with an approved list at 07:59 Israel ----
import owner_auto as _OA, calendar as _cal, tempfile as _tf
_H = Path(_tf.mkdtemp()); _OA.approve(home=_H, gate_open=True)
_g4594 = FakeGH(); OQ.GH = _g4594; _g4594.fail = True          # GitHub is down: the card is recorded as pending, never dropped
_s = OQ._state(); _s["pending"] = []; _s.pop("issue", None); OQ._save(_s)
_q4594 = "QUESTION: NEEDS YOU: pick the colour for the star (blue / green)? 4594 post test"
OQ.post("orchestrator", _q4594, gh=_g4594)
_k4594 = OQ.key_of("orchestrator", _q4594)
assert any(OQ.key_of(p["window"], p["question"]) == _k4594 for p in OQ._state().get("pending", [])), "post_never_dropped_by_owner_auto: the card is pending"
assert not hasattr(_OA, "forward_ok"), "no forward guard in owner_auto"
print("ok owner_q #4594 post_never_dropped_by_owner_auto")

# ---- #4598: the card path calls owner_auto.decide(); apply -> run the reco + log_applied; else ask as today ----
import owner_auto as _OA2, owner_why as _OW2
_GOOD = {"review": "PASS", "approver": "opus", "ci": "green", "head": "a" * 40, "head_now": "a" * 40}
def _auto_post(q, keep, cls="design", enabled=True, ev=_GOOD, paths=()):
    H = Path(_tf.mkdtemp())
    if enabled: _OA2.approve(home=H, gate_open=True)
    ran = []; g = FakeGH(); OQ.GH = g; g.fail = True
    s = OQ._state(); s["pending"] = []; OQ._save(s)
    auto = {"cls": cls, "evidence": ev, "paths": list(paths), "apply": lambda reco: ran.append(reco), "undo": "revert it", "home": H}
    r = OQ.post("orchestrator", q, gh=g, keep=keep, card={"title": "t", "reco": "blue"}, auto=auto)
    pend = any(OQ.key_of(p["window"], p["question"]) == OQ.key_of("orchestrator", q) for p in OQ._state().get("pending", []))
    return ran, pend, _OA2.digest(H, __import__("time").time()), r
_q = "QUESTION: NEEDS YOU: pick the colour for the star (blue / green)? 4598 %s"
_ran, _pend, _dg, _r = _auto_post(_q % "ok", "judgment")
assert _ran == ["blue"] and not _pend and "1 decided" in _dg and "undo: revert it" in _dg, (_ran, _pend, _dg)
for _k in sorted(_OW2.KEEP):                      # every KEEP kind except judgment goes through the real card path and is still asked
    if _k == "judgment": continue
    _ran, _pend, _dg, _r = _auto_post(_q % _k, _k)
    assert _ran == [] and _pend and "0 decided" in _dg, ("kind", _k, _ran, _pend)
for _n, _txt in (("settings", "change .claude/settings.json"), ("secrets", "rotate the api key"), ("money", "raise the paid limit"), ("delete", "delete the branch, irreversible"),
                 ("force", "force push main"), ("release", "stable release"), ("hardware", "plug the new device"), ("send", "send an email to the school"), ("md", "edit CLAUDE.md")):
    _ran, _pend, _dg, _r = _auto_post(_q % _n + " " + _txt, "judgment")
    assert _ran == [] and _pend, ("excluded", _n)
_ran, _pend, _dg, _r = _auto_post(_q % "off", "judgment", enabled=False); assert _ran == [] and _pend, "off until the owner approves"
_ran, _pend, _dg, _r = _auto_post(_q % "ci", "judgment", ev=dict(_GOOD, ci="red")); assert _ran == [] and _pend
print("ok owner_q #4598 auto-apply through the card path")

# ---- #4745: answers_tick with open merge-OK cards and nothing changed: GitHub reads do not grow with the number of cards ----
import merge_ok as _M
_calls = []
_pr_json = lambda n: {"number": n, "state": "OPEN", "headRefOid": "a" * 40, "body": f"Fixes #{n}", "labels": [], "mergeable": "MERGEABLE"}
def _g4745(*a, **k):
    _calls.append(a)
    if a[:2] == ("pr", "list"): return 0, json.dumps([_pr_json(n) for n in range(100, 106)])
    if a[:2] == ("pr", "view"): return 0, json.dumps(_pr_json(int(a[2])))
    return 0, "[]"
_reads_graphql = []
_orig4745 = (OQ.CACHE, R.gh, OQ._read_retry, OQ.CACHE_TTL, OQ.open_list, OQ.mark_answered, OQ.all_repos, OQ.find_issue, R.APPROVER_FIRST, R.approver_first_stuck)
R.gh = _g4745; R.APPROVER_FIRST = lambda pr, labels: False; R.approver_first_stuck = lambda pr, head, issues: ""
OQ.CACHE_TTL = 60; OQ.CACHE = tmp / 'c4745.json'    # production TTL; the cache file is fresh
OQ._read_retry = lambda call, args, tries=None: (_reads_graphql.append(args), (0, json.dumps({"data": {"repository": {"issue": {"comments": {"nodes": [], "pageInfo": {"hasNextPage": False}}}}, "rateLimit": {"cost": 1}}})))[1]
_mk = lambda pr: (lambda t: {"key": OQ.key_of(f"#{pr}", t), "text": t, "gates": [pr], "window": f"#{pr}"})(_M.question(pr, "a" * 40, "t", "PASS", R.cur_repo()))
OQ.open_list = lambda gh_=None: [_mk(n) for n in range(100, 106)]; OQ.mark_answered = lambda *a, **k: True; OQ.all_repos = lambda: [R.REPO]; OQ.find_issue = lambda gh=None: 7
OQ.retire_merge_ok(_g4745)
_views = [c for c in _calls if c[:2] == ("pr", "view")]; _lists = [c for c in _calls if c[:2] == ("pr", "list")]
assert not _views and len(_lists) == 1, ("one shared open-PR list, no `gh pr view` per open card", len(_views), len(_lists))
_ns = [a[a.index("-F") + 1] for a in _reads_graphql]; assert len(_ns) == len(set(_ns)), ("each issue's comments are read once per pass, not once per card", _ns)
# fix round: the watchdog loop is longer than the retire cache age, so pass 2 found every list too old and read each issue again. One shared
# "issues updated since" list read tells which cached lists are still exact: nothing changed = no per-issue read; a changed issue alone is read again.
_c = json.loads(OQ.CACHE.read_text(encoding="utf-8"))
for _e in _c.values(): _e["ts"] -= 600                      # pass 2 runs 10 min later (well past RETIRE_CACHE_S)
OQ.CACHE.write_text(json.dumps(_c), encoding="utf-8")
_calls.clear(); _reads_graphql.clear()
OQ.retire_merge_ok(_g4745)
_ilists = [c for c in _calls if c[:2] == ("issue", "list")]
_ns = [a[a.index("-F") + 1] for a in _reads_graphql]      # #4870: exact, nothing changed = no comment read at all (the cards here gate only PRs 100-105)
assert _ns == [] and len(_ilists) == 1, ("nothing changed: no per-issue comment read, one shared updated-issues read", _reads_graphql, _ilists)
_upd = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))
_g_old = _g4745
def _g4745(*a, **k):
    if a[:2] == ("issue", "list"): _calls.append(a); return 0, json.dumps([{"number": 101, "updatedAt": _upd}])
    return _g_old(*a, **k)
R.gh = _g4745
_c = json.loads(OQ.CACHE.read_text(encoding="utf-8"))
for _e in _c.values(): _e["ts"] -= 600
OQ.CACHE.write_text(json.dumps(_c), encoding="utf-8")
_calls.clear(); _reads_graphql.clear()
OQ.retire_merge_ok(_g4745)
_ns = [a[a.index("-F") + 1] for a in _reads_graphql]
assert sorted(set(_ns) - {"n=7"}) == ["n=101"] and len(_ns) == len(set(_ns)), ("only the issue that changed since its cached read is read again", _ns)
# #4870: the skew edge: an update shortly BEFORE the cached read (search-index lag up to a loop length, ~300 s) still counts as changed
_c = json.loads(OQ.CACHE.read_text(encoding="utf-8"))
for _e in _c.values(): _e["ts"] -= 600
OQ.CACHE.write_text(json.dumps(_c), encoding="utf-8")
_ts102 = _c[OQ._ck(102)]["ts"]
_upd = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_ts102 - 200))
def _g4745(*a, **k):
    if a[:2] == ("issue", "list"): _calls.append(a); return 0, json.dumps([{"number": 102, "updatedAt": _upd}])
    return _g_old(*a, **k)
R.gh = _g4745
_calls.clear(); _reads_graphql.clear()
OQ.retire_merge_ok(_g4745)
_ns = [a[a.index("-F") + 1] for a in _reads_graphql]
assert "n=102" in _ns, ("an update 200 s before the cached read is inside the skew: the list is read again", _ns)
# #4870: while GraphQL is limited in a watchdog tick, the shared updated-issues search is not spent either
_c = json.loads(OQ.CACHE.read_text(encoding="utf-8"))
for _e in _c.values(): _e["ts"] -= 600
OQ.CACHE.write_text(json.dumps(_c), encoding="utf-8")
_tc, _rw2 = OQ.ghcache.tick_cap, OQ.ghcache.reset_wait
OQ.ghcache.tick_cap = lambda *a, **k: True; OQ.ghcache.reset_wait = lambda now=None: 100
_calls.clear(); _reads_graphql.clear()
OQ._PASS.s, OQ._PASS.gh, OQ._PASS.upd = 120, _g4745, {}      # inside a retire pass (where the shared search runs)
try: OQ.comments(103)
finally: OQ.ghcache.tick_cap, OQ.ghcache.reset_wait = _tc, _rw2; OQ._PASS.s, OQ._PASS.gh, OQ._PASS.upd = None, None, {}
assert not [c for c in _calls if c[:2] == ("issue", "list")], ("no GraphQL search while it is limited", _calls)
OQ.CACHE, R.gh, OQ._read_retry, OQ.CACHE_TTL, OQ.open_list, OQ.mark_answered, OQ.all_repos, OQ.find_issue, R.APPROVER_FIRST, R.approver_first_stuck = _orig4745
print("ok owner_q #4745 answers_tick shared reads")

# ---- #4745 fix round 3: a WHOLE answers_tick pass (retire, repost_lost, the archive issues, the new-answer read) shares ONE pass context:
# nothing changed = the pinned questions issue is the only comment read (archives and gated issues come from the cache), one updated-issues search ----
_calls, _reads_graphql = [], []
def _g4745c(*a, **k):
    _calls.append(a)
    if a[:2] == ("pr", "list"): return 0, json.dumps([_pr_json(n) for n in range(100, 106)])
    if a[:2] == ("pr", "view"): return 0, json.dumps(_pr_json(int(a[2])))
    return 0, "[]"                                           # issue list --search updated: nothing changed
_orig4745c = (OQ.CACHE, R.gh, OQ._read_retry, OQ.CACHE_TTL, OQ.open_list, OQ.mark_answered, OQ.all_repos, OQ.find_issue, R.APPROVER_FIRST, R.approver_first_stuck, OQ._state())
R.gh = _g4745c; R.APPROVER_FIRST = lambda pr, labels: False; R.approver_first_stuck = lambda pr, head, issues: ""
OQ.CACHE_TTL = 60; OQ.CACHE = tmp / 'c4745c.json'
OQ._read_retry = lambda call, args, tries=None: (_reads_graphql.append(args), (0, json.dumps({"data": {"repository": {"issue": {"comments": {"nodes": [], "pageInfo": {"hasNextPage": False}}}}, "rateLimit": {"cost": 1}}})))[1]
OQ.open_list = lambda gh_=None: [_mk(n) for n in range(100, 106)]; OQ.mark_answered = lambda *a, **k: True; OQ.all_repos = lambda: [R.REPO]; OQ.find_issue = lambda gh=None: 7
OQ._save({"issue": 7, "archives": [8, 9], "posted": [], "seen": 0})
try:
    for _ in OQ.comments(8, _g4745c), OQ.comments(9, _g4745c): pass
    OQ.answers_tick(lambda m: None, _g4745c)                # pass 1 fills the cache
    _c = json.loads(OQ.CACHE.read_text(encoding="utf-8"))
    for _e in _c.values(): _e["ts"] -= 600                  # pass 2 runs 10 min later (the watchdog loop is longer than every short cache age)
    OQ.CACHE.write_text(json.dumps(_c), encoding="utf-8")
    _calls.clear(); _reads_graphql.clear()
    OQ.answers_tick(lambda m: None, _g4745c)
    _ns = [a[a.index("-F") + 1] for a in _reads_graphql]
    _il = [c for c in _calls if c[:2] == ("issue", "list")]
    assert _ns == ["n=7"], ("nothing changed: only the pinned questions issue is read live, once (archives 8, 9 come from the cache)", _ns)
    assert len(_il) == 1, ("one shared updated-issues search per answers_tick pass", _il)
    assert len(_calls) + len(_reads_graphql) <= 10, ("at most 10 GitHub calls when no owner answer arrived", _calls, _ns)
    assert OQ._PASS.__dict__.get("upd") in (None, {}), "the pass memo is cleared after the tick (no stale updated-issues list outside a pass)"
finally:
    OQ.CACHE, R.gh, OQ._read_retry, OQ.CACHE_TTL, OQ.open_list, OQ.mark_answered, OQ.all_repos, OQ.find_issue, R.APPROVER_FIRST, R.approver_first_stuck, _st = _orig4745c
    OQ._save(_st)
print("ok owner_q #4745 whole answers_tick pass shares one context")
# #4973: flush_answers(keys=...) takes the records naming a key by its marker (owner-q:, owner-answer:, owner-answer-final:), never by a substring
_st4973, _pa4973 = OQ._state(), OQ.post_app
try:
    KA, KB = "4973aa000001", "4973bb000002"
    OQ._save({"issue": 205, "posted": [], "pending_answers": []})
    OQ.queue_answer(61, f"OWNER ANSWER (inspector chat, owner-q:{KA}): yes\n<!-- owner-answer:{KA} via=inspector-chat -->", now=1.0)
    OQ.queue_answer(61, f"<!-- owner-answer-final:{KA} -->", now=2.0)
    OQ.queue_answer(62, f"OWNER ANSWER (inspector chat, owner-q:{KB}): no\nQuote: commit 9{KA}0 fixed it\n<!-- owner-answer:{KB} via=inspector-chat -->", now=3.0)
    posted4973 = []; OQ.post_app = lambda n, text, gh=None: (posted4973.append((n, text)), True)[1]
    assert OQ.flush_answers(None, [KA]) == 2, posted4973
    assert [n for n, _ in posted4973] == [61, 61] and all(KB not in t for _, t in posted4973), posted4973
    assert [p["n"] for p in OQ._state()["pending_answers"]] == [62], "KB's record (KA only inside a longer hex) stays queued"
finally:
    OQ.post_app = _pa4973; OQ._save(_st4973)
print("ok owner_q #4973 flush_answers matches keys by marker")

# ---- #4745 fix round 4: inside a watchdog tick (answers_tick, the retire pass) a failed gate read never sleeps (backoff 5+15 s, reset waits up to 300 s) and is tried once ----
_rw4745, _gr4745 = ghcache.reset_wait, OQ._gate_read
slept4745, reads4745 = [], []
ghcache.reset_wait = lambda now=None: 100
OQ._gate_read = lambda n, secs: (reads4745.append(n), (None, None))[1]
try:
    with R.tick_mode(30): ics, qcs = OQ.gate_read(5, sleep=slept4745.append)
    assert ics is None and slept4745 == [] and reads4745 == [5], f"a tick waits for nothing and reads once (slept {slept4745}, reads {reads4745})"
    OQ.gate_read(5, backoff=(1,), sleep=slept4745.append); assert slept4745, "outside a tick it still waits (#908, #911)"
finally: ghcache.reset_wait, OQ._gate_read = _rw4745, _gr4745
print("ok owner_q #4745 gate_read does not sleep inside a watchdog tick")

# ---------- #5312: a gate read asks GitHub only for what changed (last page + the cards it needs), not all 1500+ comments ----------
class Big(FakeGH):
    """GraphQL pages of 100 with node ids, totalCount and nodes(ids:[...]); `slow` = seconds each call takes on the fake clock (a call past the quick() budget fails)."""
    def __init__(self, n_comments):
        super().__init__(); self.calls, self.slow, self.seq = [], 0, 0
        self.issues[205] = {"title": OQ.TITLE, "comments": []}
        for i in range(n_comments): self.add(f"noise {i}")
        self.issues[677] = self.issues[90] = {"title": "x", "comments": []}
    def add(self, body):
        self.seq += 1
        c = {"id": f"IC_{self.seq}", "url": f"u/{self.seq}", "body": body, "author": {"login": "oren-study-bot"}, "createdAt": "2026-12-01T00:00:00Z", "reactionGroups": []}
        self.issues[205]["comments"].append(c); return c
    def __call__(self, *a, **kw):
        if a[:2] != ("api", "graphql"): return super().__call__(*a, **kw)
        q = next(x for x in a if x.startswith("query="))
        n = int(next(x for x in a if x.startswith("n=")).split("=")[1]); cur = next((x[2:] for x in a if x.startswith("c=")), "")
        self.calls.append(n)
        if self.slow:
            left = ghcache.quick_left(); CLOCK[0] += self.slow
            if left is not None and left < self.slow: return 1, "timeout"
        cs = self.issues[n]["comments"]; i = int(cur or 0); j = i + 100
        data = {"repository": {"issue": {"comments": {"totalCount": len(cs), "pageInfo": {"hasNextPage": j < len(cs), "endCursor": str(min(j, len(cs)))}, "nodes": [dict(c) for c in cs[i:j]]}}}}
        if "nodes(ids:" in q:
            ids = json.loads(q.split("nodes(ids:")[1].split(")")[0]); assert len(ids) <= 100
            by = {c.get("id"): c for c in self.issues[205]["comments"]}
            data["cards"] = [dict(by[x]) if x in by else None for x in ids]
        return 0, json.dumps({"data": data})

def _react(c, content):
    c["reactionGroups"] = [{"content": content, "users": {"totalCount": 1, "nodes": [{"login": "igalgerman"}]}}] if content else []

K5, K6 = "5a" * 6, "6b" * 6
_t, _clk, _rs = time.time, ghcache._clock, OQ.READ_SLEEP
T = [_t() + 5000.0]; CLOCK = [100.0]
time.time = lambda: T[0]; OQ.READ_SLEEP = lambda s: None
try:
    OQ.CACHE_TTL = 60; OQ.CACHE = tmp / "oq5312.json"; OQ.STATE = tmp / "owner_q5312.json"; OQ._save({"issue": 205, "posted": []})
    g = Big(10); card = g.add(OQ.body(K5, "#677", "QUESTION: gate?", gates=[677])); other = g.add(OQ.body(K6, "#90", "QUESTION: other?", gates=[90]))
    for i in range(1525): g.add(f"later {i}")
    OQ.GH = g
    def gate_state(): return OQ.merge_gate(677, sleep=lambda s: None)
    assert gate_state() == "closed" and g.calls.count(205) == 16, g.calls
    g.calls.clear(); T[0] += 120
    assert gate_state() == "closed" and len(g.calls) <= 2, ("#5312: nothing new costs at most 2 pages", g.calls)
    # a new owner reaction on an old open question is seen by the next gate read; taking it back or turning it into a no closes the gate again
    for content, want in (("THUMBS_UP", "open"), ("THUMBS_DOWN", "closed"), ("THUMBS_UP", "open"), ("", "closed")):
        _react(card, content); g.calls.clear(); T[0] += 120
        assert gate_state() == want and len(g.calls) <= 2, (content, want, g.calls)
    # a card already answered (ANSWERED line) is still refreshed for its own issue's gate
    _react(card, "THUMBS_UP"); g.add(f"ANSWERED owner-q:{K5} yes\n{OQ.MARK}"); g.calls.clear(); T[0] += 120
    assert gate_state() == "open" and len(g.calls) <= 2, g.calls
    _react(card, "THUMBS_DOWN"); T[0] += 120
    assert gate_state() == "closed"
    # inside the 60 s cache, another issue's gate read refreshed only its own cards: this issue's answered card is read again, never served old
    assert OQ.merge_gate(90, sleep=lambda s: None) == "closed"
    _react(card, "THUMBS_UP"); T[0] += 120; OQ.merge_gate(90, sleep=lambda s: None); _react(card, "THUMBS_DOWN")
    assert gate_state() == "closed", "the gate never opens from a cached card another read did not refresh"
    # a new comment is seen
    g.add("new one"); T[0] += 120; g.calls.clear()
    assert OQ.question_comments(g)[-1]["body"] == "new one" and len(g.calls) == 1, g.calls
    # our own write keeps the cached list as the base: still no full re-read
    OQ.touch(205); g.calls.clear()
    assert gate_state() == "closed" and len(g.calls) <= 2, g.calls
    # a deleted comment (moves the pages) -> one full re-read, the list is exact
    del g.issues[205]["comments"][3]; T[0] += 120; g.calls.clear()
    assert len(OQ.question_comments(g)) == len(g.issues[205]["comments"]) and g.calls.count(205) <= 17, g.calls
    g.issues[205]["comments"].remove(card); T[0] += 120
    assert gate_state() == "none", "a deleted card is gone from the gate"
    print("ok owner_q #5312 second gate read costs 2 pages, new comments and reactions seen")
    # merge.py's gate read with slow pages: each page 8 s, one try has 60 s
    OQ.CACHE = tmp / "oq5312slow.json"; ghcache._clock = lambda: CLOCK[0]
    g = Big(10); card = g.add(OQ.body(K5, "#677", "QUESTION: gate?", gates=[677]))
    for i in range(1525): g.add(f"later {i}")
    _react(card, "THUMBS_UP"); g.slow = 8; OQ.GH = g
    assert gate_state() == "open", ("#5312: a cold read goes on where the last try stopped", g.calls)
    g.calls.clear(); T[0] += 120; start = CLOCK[0]
    assert gate_state() == "open" and CLOCK[0] - start < OQ.LONG_S and len(g.calls) <= 2, (CLOCK[0] - start, g.calls)
    print("ok owner_q #5312 merge gate read inside its budget with slow pages")
finally: time.time, ghcache._clock, OQ.READ_SLEEP, OQ.GH = _t, _clk, _rs, R.gh

"""#3015 the merge card lifecycle: a card is posted only with a PASS / PASS-NOTES for its head, an approver REJECT retires the open card of that head
(no owner answer), a card with old wording is reissued for the same head and still counts as a merge card, the merge-gap alarm does not claim a card
that is not open. ONE end-to-end test walks head moves, approver approve / reject and an armed auto-merge (covers #2972, #2991, #3015).
Fake gh / fake questions issue. Run: python3 tools/runner/test_merge_card_lifecycle.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
import json, sys
import trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if (c.get("body") or "").startswith("ANSWERED owner-q:") else "igalgerman") if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, mergegap as MG, review_log as RL
M.card_allowed = lambda *a, **k: True      # #5299: these cases are a money / key PR (the only kind that still gets a card; test_5299_no_merge_card.py)
R._approver_files_read = lambda pr, log=None: ([{"path": "tools/runner/x.py"}], {}, "ok")   # #4242: no real gh; the card reads its file list
M.FINAL = lambda pr, head: ""          # #4864: the PR is final here (its own test: test_4864_card_final.py)

H1, H2, H3 = "a" * 40, "b" * 40, "c" * 40
REPO = "o/r"
FIXPC = "VERDICT: FIX pre-check (no review was started): CI failed"

def reset():
    s = OQ._state(); s["pending"] = []; s.pop("merge_ok", None); s.pop("merge_carry", None); OQ._save(s)

class Issue:
    """A fake questions issue: post / mark_answered / open_list / question_comments over one list of comments."""
    def __init__(self): self.cs = []; self.answered = []; self.texts = {}
    def post(self, w, qn, tail="", gh=None, gates=(), **kw):
        key = OQ.key_of(w, qn); self.texts[key] = qn; self.cs.append({"body": OQ.body(key, w, qn, gates=gates), "author": {"login": "igalgerman"}}); return f"card-{len(self.cs)}"
    def mark(self, key, text="", gh=None):
        self.answered.append((key, text)); self.cs.append({"body": f"ANSWERED owner-q:{key} {text}\n{OQ.MARK}", "author": {"login": "oren-study-bot"}}); return True
    def open(self, gh=None): return [{**q, "text": self.texts.get(q["key"], q["text"])} for q in OQ.open_questions(self.cs)]   # the text is in the private store, as open_list reads it
    def comments(self, gh=None): return list(self.cs)

def install(iss):
    sv = (OQ.post, OQ.mark_answered, OQ.open_list, OQ.question_comments)
    OQ.post, OQ.mark_answered, OQ.open_list, OQ.question_comments = iss.post, iss.mark, iss.open, iss.comments
    return sv
def restore(sv): OQ.post, OQ.mark_answered, OQ.open_list, OQ.question_comments = sv

def ask(iss, head, verdict="VERDICT: PASS", live=None, **k):
    return M.ensure_item(7, [5], head, "t", verdict, REPO, post=iss.post, live=live or (lambda: ("OPEN", head)), existing=iss.comments, retire=lambda key, t: iss.mark(key, t), **k)
def open_heads(iss): return [M.mark_of(q["text"])[1] for q in iss.open() if M.is_merge_ok(q["text"])]

# ---- 1) no card unless the verdict of the head is PASS / PASS-NOTES ----
reset(); iss = Issue()
for bad in (FIXPC, "VERDICT: FIX the thing", "VERDICT: PURPLE owner question hold", "", None, "VERDICT: REJECT", "REJECT"):
    assert ask(iss, H1, bad) == "" and not iss.cs, (bad, iss.cs)                     # nothing posted, nothing recorded
    assert not M.recorded(7, H1), bad
assert ask(iss, H1, "VERDICT: PASS-NOTES minor text").startswith("card-") and open_heads(iss) == [H1]
reset(); iss = Issue(); assert ask(iss, H1, "VERDICT: PASS").startswith("card-")
reset(); iss = Issue(); assert ask(iss, H1, "VERDICT: GREEN").startswith("card-")      # the bare colour is a PASS (#2998)
print("ok #3015 1: card only with PASS / PASS-NOTES")

# ---- 1b) the real caller (merge_ok_post_if_green): the verdict is the one of THIS head, never a stale or invented one ----
def pr_json(comments, head=H1, head_time="2030-01-01T10:00:00Z"):
    return {"number": 7, "headRefOid": head, "mergeable": "MERGEABLE", "commits": [{"committedDate": head_time}], "comments": comments}
def cm(body, at): return {"body": body, "createdAt": at, "author": {"login": "igalgerman"}}
def run_post(comments, head=H1):
    iss = Issue(); sv = install(iss); gsv = (R.gh, M.pr_live)
    def fake(*a, **k):
        if a[:2] == ("pr", "checks"): return 0, json.dumps([{"name": "tests", "bucket": "pass"}])
        if a[:2] == ("pr", "view") and "title" in a: return 0, json.dumps({"title": "T"})
        if a[:2] == ("pr", "view"): return 0, json.dumps(pr_json(comments, head))
        return 1, ""
    R.gh = fake; M.pr_live = lambda pr, repo=None: ("OPEN", head)
    try: R.merge_ok_post_if_green(7, head, [5])
    finally: R.gh, M.pr_live = gsv; restore(sv)
    return iss
reset(); iss = run_post([cm("TEST: T0\nVERDICT: PASS-NOTES fine", "2030-01-01T11:00:00Z"), cm(FIXPC, "2030-01-01T12:00:00Z")])
assert not iss.cs, "the head's latest verdict is the pre-check FIX: no card (the stale-FIX card of PR 3011)"
reset(); iss = run_post([cm("VERDICT: PASS old head", "2030-01-01T09:00:00Z")])
assert not iss.cs, "a PASS from before the head's commit is not a PASS for this head"
reset(); iss = run_post([cm("hello", "2030-01-01T11:00:00Z")])
assert not iss.cs, "no verdict at all is not a PASS (it used to be invented)"
reset(); iss = run_post([cm(FIXPC, "2030-01-01T10:30:00Z"), cm("TEST: T0\nVERDICT: PASS-NOTES fine", "2030-01-01T11:00:00Z")])
assert len(iss.cs) == 1 and "PASS-NOTES" in list(iss.texts.values())[0] and "FIX pre-check" not in list(iss.texts.values())[0], "the review after the pre-check bounce is the verdict on the card"
print("ok #3015 1b: merge_ok_post_if_green uses the head's own verdict")

# ---- 1c) #2943: a head that only merged main has its PASS in the review log (carried), not in a comment: it still gets its card; never an invented one ----
OLD_PASS = cm("TEST: T0\nVERDICT: PASS fine", "2030-01-01T09:00:00Z")                      # the review of the OLD head: older than the merge commit of the new head
RL.record(7, H1, "claude-opus-4", "high", "review", "pass", runs=R.RUNS); assert RL.carry(7, H1, H2, R.RUNS)          # carry_main_moves: the PASS row is copied to the new head
reset(); iss = run_post([OLD_PASS], head=H2)
assert len(iss.cs) == 1 and "PASS" in list(iss.texts.values())[0] and M.mark_of(list(iss.texts.values())[0]) == (7, H2), "carried head: the card comes from the carried review_log PASS"
RL.record(7, H3, "claude-opus-4", "high", "review", "notes", runs=R.RUNS)
reset(); iss = run_post([OLD_PASS], head=H3); assert len(iss.cs) == 1 and "PASS-NOTES" in list(iss.texts.values())[0], "a PASS-NOTES row gives a PASS-NOTES card"
reset(); iss = run_post([OLD_PASS], head="d" * 40); assert not iss.cs, "no comment and no review_log row for the head: no card, nothing invented"
RL.record(7, "e" * 40, "claude-opus-4", "high", "review", "fix", runs=R.RUNS)
reset(); iss = run_post([OLD_PASS], head="e" * 40); assert not iss.cs, "a FIX row is no PASS"
reset(); iss = run_post([cm(FIXPC, "2030-01-01T12:00:00Z")], head=H2); assert not iss.cs, "a comment verdict of the head (FIX) wins over the carried row"
print("ok #3015 1c: a carried head (only merged main) still gets its card")

# ---- 2) an approver REJECT for the head retires its open card (ANSWERED line only, no owner answer); never posts a new one ----
reset(); iss = Issue(); ask(iss, H1)
key = iss.open()[0]["key"]
rej = lambda pr, head, issues=None: head == H1
got = M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H1), lambda k, t="": iss.mark(k, t), {}, rejected=rej)
assert got == [key] and open_heads(iss) == [] and "rejected" in iss.answered[-1][1], (got, iss.answered)
assert not any("owner-answer:" in (c.get("body") or "") for c in iss.cs), "no owner answer is recorded"
assert M.gate_open(7, H1, [5], {5: []}, [c for c in iss.cs if "merge-ok PR" in c["body"]], OQ.gate) is False
reset(); iss = Issue(); ask(iss, H1)
assert M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H1), lambda k, t="": iss.mark(k, t), {}, rejected=lambda pr, head, issues=None: False) == [], "no REJECT: the card stays"
assert M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H1), lambda k, t="": iss.mark(k, t), {}, rejected=lambda pr, head, issues=None: 1 / 0) == [], "an unreadable approver state leaves the card"
# the deliberate escalation card (#2644: 'the approver rejected, the owner decides') names the rejection: it stays
reset(); iss = Issue(); ask(iss, H1, why=R.APPROVER_WHY_HE["rejected"])
assert len(iss.cs) == 1 and R.APPROVER_WHY_HE["rejected"] in list(iss.texts.values())[0]
assert M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H1), lambda k, t="": iss.mark(k, t), {}, rejected=rej) == [], "the card that SAYS the approver rejected stays"
# no new card for a rejected head (the sweep / merge-gap path), but a head the approver did not reject still gets one
reset(); iss = Issue()
assert ask(iss, H1, rejected=lambda: True) == "" and not iss.cs
assert ask(iss, H1, rejected=lambda: False).startswith("card-")
# the REJECT must not park the PR silently (#2644): the PASS card is REPLACED by the card that says the approver rejected (old one: ANSWERED line, never an owner answer)
reset(); iss = Issue(); ask(iss, H1); sv = install(iss)
try:
    esc = lambda q, pr, head: M.escalate_rejected(q, pr, head, live=lambda: ("OPEN", H1), answered=lambda: False)
    got = M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H1), lambda k, t="": iss.mark(k, t), {}, rejected=rej, escalate=esc)
    cards = [q for q in iss.open() if M.is_merge_ok(q["text"])]
    assert got == [key] or len(got) == 1, got
    assert len(cards) == 1 and M.mark_of(cards[0]["text"]) == (7, H1) and cards[0]["key"] != key, iss.open()       # exactly ONE open card for the head ...
    assert M.WHY_REJECTED in cards[0]["text"] and cards[0]["text"].startswith(M.PREFIX), cards[0]["text"]          # ... and it names the rejection
    assert not any("owner-answer:" in (c.get("body") or "") for c in iss.cs), "no owner answer is recorded"
    assert M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H1), lambda k, t="": iss.mark(k, t), {}, rejected=rej, escalate=esc) == [], "the escalation card stays: no loop"
    # the owner's OK on the escalation card still opens the gate for the head (his decision)
    ok = {"body": OQ.answer_body(cards[0]["key"], M.OK), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
    assert M.gate_open(7, H1, [5], {5: [ok]}, [c for c in iss.cs if "merge-ok PR" in c["body"]], OQ.gate) is True
    # the merge-gap watchdog path: a rejected head with NO open card gets the deliberate card once; with an open card nothing more
    reset(); iss2 = Issue(); restore(sv); sv = install(iss2)
    assert M.escalate_head(7, [5], H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), answered=lambda: False).startswith("card-") and len(iss2.open()) == 1 and M.WHY_REJECTED in list(iss2.texts.values())[0]
    assert M.escalate_head(7, [5], H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), answered=lambda: False) == "" and len(iss2.open()) == 1, "an open card: no second one"
    assert M.escalate_head(7, [5], H1, "t", FIXPC, REPO, live=lambda: ("OPEN", H1)) == "", "no PASS: no card"
finally: restore(sv)
print("ok #3015 2: approver REJECT retires the head's card, no owner answer")

# ---- 3) reissue: a card with old wording is replaced for the same head and is still a merge card ----
reset(); iss = Issue(); ask(iss, H1)
old = iss.open()[0]
sv = install(iss)
try:
    new_text = M.question(7, H1, "new title", "VERDICT: PASS", REPO, "אזור חדש")
    r, err = OQ.replace(old["key"], new_text, gh=None)
    assert r and not err, (r, err)
    cards = [q for q in iss.open() if M.is_merge_ok(q["text"])]
    assert len(cards) == 1 and cards[0]["key"] != old["key"], iss.open()                   # old retired, one new open card, still a merge card
    assert M.mark_of(cards[0]["text"]) == (7, H1) and cards[0]["text"].startswith(M.PREFIX), cards[0]["text"]
    assert not any("owner-answer:" in (c.get("body") or "") for c in iss.cs)
    # an OK tap on the reissued card opens the gate for that head
    ok = {"body": OQ.answer_body(cards[0]["key"], M.OK), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
    qcs = [c for c in iss.cs if "merge-ok PR" in c["body"]]
    assert M.gate_open(7, H1, [5], {5: [ok]}, qcs, OQ.gate) is True
    assert M.is_merge_ok("QUESTION: " + new_text), "a leftover QUESTION: prefix does not hide a merge card"
    # M.reissue: the safe one-call path (the same checks as ensure_item, the same head, no second record)
    r2, err2 = M.reissue(cards[0]["key"], 7, H1, "newer title", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), why="")
    assert r2 and not err2 and len([q for q in iss.open() if M.is_merge_ok(q["text"])]) == 1, (r2, err2)
    assert M.reissue(cards[0]["key"], 7, H1, "t", FIXPC, REPO, live=lambda: ("OPEN", H1))[0] is None, "a reissue needs a PASS too"
    assert M.reissue("0" * 12, 7, H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H2))[0] is None, "a moved head is not reissued"
finally: restore(sv)
# a plain (non merge-ok) replace still adds its QUESTION: prefix (behaviour, not source text)
reset(); iss = Issue(); sv = install(iss)
try:
    iss.post("#9", "QUESTION: Allow 20 USD more API credit this month? details on GitHub")
    pk = iss.open()[0]["key"]
    r, err = OQ.replace(pk, "Allow 20 USD more API credit this month, for the voice run?", gh=None)
    assert r and not err and list(iss.texts.values())[-1].startswith("QUESTION: Allow 20 USD"), (r, err, iss.texts)
finally: restore(sv)
print("ok #3015 3: reissue keeps a merge card a merge card")

# ---- 4) the merge-gap alarm (#2132): skips a head with an approver REJECT, never claims a card that is not open ----
now = 2_000_000_000.0
row = {"pr": 7, "n": 5, "sha": H1, "held": "tier-r", "untested": False, "since": now - 3 * 3600, "body": "Fixes #5", "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False}
def gap(card_open, rejected, card=lambda r: "", escalate=lambda r: ""):
    alarms, st = [], {}
    MG.tier_r_step([dict(row)], st, lambda k: (0, ""), lambda *a: alarms.append(a), now, card=card, gate=lambda r: "closed", rejected=rejected, card_open=card_open, escalate=escalate)
    return alarms
a = gap(lambda r: True, lambda r: False)
assert len(a) == 1 and "on the owner's list" in a[0][2], a                           # card open: the alarm says so
a = gap(lambda r: False, lambda r: False)
assert len(a) == 1 and "on the owner's list" not in a[0][2] and "no open card" in a[0][2], a   # not open: it does not claim it
made, esc2 = [], []
a = gap(lambda r: False, lambda r: True, card=lambda r: made.append(r) or "x", escalate=lambda r: esc2.append(r) or "x")
assert a == [] and not made and len(esc2) == 1, (a, made, esc2)                      # approver REJECT, no open card: no PASS card, no alarm, but the escalation card (never parked silently)
esc2.clear(); a = gap(lambda r: True, lambda r: True, escalate=lambda r: esc2.append(r) or "x")
assert a == [] and not esc2, (a, esc2)                                               # the escalation card is open: nothing more
print("ok #3015 4: merge-gap alarm skips REJECT, claims only an open card")

# ---- 5) ONE end-to-end lifecycle: head moves, approver approve / reject, auto-merge armed ----
reset(); iss = Issue(); sv = install(iss)
disarmed = []; verdicts = {H1: "VERDICT: PASS", H2: FIXPC, H3: "VERDICT: PASS-NOTES x"}; approver = {}
try:
    heads = []
    def sweep_head(h):
        heads.append(h)
        return M.ensure_item(7, [5], h, "t", verdicts[h], REPO, post=iss.post, live=lambda: ("OPEN", h), existing=iss.comments, retire=lambda k, t: iss.mark(k, t), rejected=lambda: approver.get(h) == "REJECT")
    sweep_head(H1); assert open_heads(iss) == [H1], "reviewed head 1: one card"
    sweep_head(H2); assert open_heads(iss) == [H1], "head 2 has only a pre-check FIX: no card (the old card stays until the head moves / is retired)"
    live_now = [("OPEN", H2)]
    assert M.retire_stale(iss.open(), lambda pr, repo=None: live_now[0], lambda k, t="": iss.mark(k, t), {}) and open_heads(iss) == [], "head 1's card leaves when the head moved to head 2"
    live_now[0] = ("OPEN", H3); approver[H3] = "REJECT"
    sweep_head(H3); assert open_heads(iss) == [], "approver REJECT on head 3: no card"
    approver[H3] = "APPROVE"; sweep_head(H3); assert open_heads(iss) == [H3], "approver APPROVE (no REJECT): head 3 gets its card"
    approver[H3] = "REJECT"                                                              # the approver changes its mind later: the open card of the head goes
    got = M.retire_stale(iss.open(), lambda pr, repo=None: ("OPEN", H3), lambda k, t="": iss.mark(k, t), {}, rejected=lambda pr, h, issues=None: approver.get(h) == "REJECT",
                         escalate=lambda q, pr, head: M.escalate_rejected(q, pr, head, live=lambda: ("OPEN", H3), answered=lambda: False))
    assert got and open_heads(iss) == [H3], "REJECT after the card: the PASS card is replaced, exactly one open card for the head"
    only = [q for q in iss.open() if M.is_merge_ok(q["text"])]
    assert len(only) == 1 and M.WHY_REJECTED in only[0]["text"], "... and it names the approver's rejection (#2644: never parked silently)"
    assert not any("owner-answer:" in (c.get("body") or "") for c in iss.cs), "no owner answer in the whole lifecycle"
    # an armed auto-merge is taken off whenever the run waits for a card / the approver (#2972)
    sv2 = (R._merge_ok_wait, R.disable_auto)
    def waits(*a, **k): raise R.MergeOkWaiting("waiting", pr=7, sha=H3, issues=[5])
    R._merge_ok_wait, R.disable_auto = waits, lambda pr, log=None: disarmed.append(pr) or True
    try: R.merge_ok_wait(7, H3)
    except R.MergeOkWaiting: pass
    finally: R._merge_ok_wait, R.disable_auto = sv2
    assert disarmed == [7], disarmed
finally: restore(sv); reset()
print("ok #3015 5: merge card lifecycle end to end")

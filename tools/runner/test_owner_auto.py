"""#4594 owner questions to almost zero: the class check, the exclusion list, the daily digest, ONE round a day, no repeat in a round, the questions-per-day metric.
Run: python3 tools/runner/test_owner_auto.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, time, calendar
from pathlib import Path
import owner_auto as A

def card(text, keep="judgment", **kw): return dict({"key": "k1", "text": text, "keep": keep, "reco": "yes", "title": "t"}, **kw)
GOOD = {"review": "PASS", "approver": "opus", "ci": "green", "head": "a" * 40, "head_now": "a" * 40}

# 1. the class list: a reversible design / tuning card with a recommendation is applied when the evidence is complete
for kind, txt in (("design", "which colour for the star button"), ("tuning", "raise max_core to 3"), ("groom", "close duplicate #12 as proposed")):
    d = A.decide(card(txt, cls=kind), GOOD, enabled=True)
    assert d["apply"] and d["class"] == kind, (kind, d)

# 2. evidence: every part is needed
for bad in ({"review": "PASS-NOTES"}, {"review": "RED"}, {"approver": "sonnet"}, {"ci": "red"}, {"ci": "pending"}, {"head_now": "b" * 40}, {"head": ""}):
    d = A.decide(card("x", cls="design"), dict(GOOD, **bad), enabled=True)
    assert not d["apply"] and d["ask"] and "evidence" in d["why"], (bad, d)
# no recommendation -> a question
d = A.decide(card("x", cls="design", reco=""), GOOD, enabled=True); assert not d["apply"] and "recommendation" in d["why"], d
# an unknown class is never auto
d = A.decide(card("x", cls="other"), GOOD, enabled=True); assert not d["apply"], d

# 3. the exclusion list: always asked, even with perfect evidence and a listed class
EX = {"settings": "change .claude/settings.json allow list", "permissions": "add a permission for the runner", "claude-md": "edit CLAUDE.md rule",
      "secrets": "rotate the API key / token", "money": "raise the paid spend limit", "delete": "delete the old branch for good, irreversible",
      "force-push": "force push the branch", "release": "stable release of the game", "hardware": "plug the new device into the board", "external-send": "send an email to the school",
      "privacy": "show the kid's play log"}
for name, txt in EX.items():
    assert A.excluded(txt) == name, (name, A.excluded(txt))
    d = A.decide(card(txt, cls="design"), GOOD, enabled=True)
    assert not d["apply"] and d["ask"] and name in d["why"], (name, d)
# an excluded KEEP kind in the card meta counts too
import owner_why
assert set(owner_why.KEEP) - {"judgment"} <= A.EXCLUDED_KEEP
for k in sorted(owner_why.KEEP):
    if k == "judgment": continue
    assert not A.decide(card("harmless words", keep=k, cls="design"), GOOD, enabled=True)["apply"], k
assert A.decide(card("harmless words", keep="judgment", cls="design"), GOOD, enabled=True)["apply"]
assert A.excluded("make the phone screen button bigger for the kid") is None
# a path list that touches an instruction or settings file
assert not A.decide(card("harmless", cls="tuning", paths=["CLAUDE.md"]), GOOD, enabled=True)["apply"]
assert not A.decide(card("harmless", cls="tuning", paths=[".claude/settings.json"]), GOOD, enabled=True)["apply"]
assert A.excluded("rename the star") is None and A.excluded("") is None

# 4. nothing is auto until the owner approved THIS class list (gate open); a changed list is not approved
H = Path(tempfile.mkdtemp())
assert not A.approved(home=H) and not A.approve(home=H, gate_open=False) and not A.approved(home=H)
assert A.approve(home=H, gate_open=True) and A.approved(home=H)
assert not A.decide(card("x", cls="design"), GOOD, enabled=False)["apply"]

# 5. the log and the daily digest: applied items with what / why / undo, and the questions metric
T0 = calendar.timegm((2026, 12, 17, 6, 0, 0))     # 08:00 Israel (winter UTC+2)
A.log_applied(H, key="k1", cls="design", what="star button colour: blue", why="recommended, review PASS", undo="reopen the issue and pick the other colour", now=T0)
A.log_applied(H, key="k2", cls="tuning", what="max_core 3", why="recommended, review PASS", undo="set max_core back to 2", now=T0 + 60)
A.log_asked(H, "k9", T0 + 120)
txt = A.digest(H, T0 + 3600)
assert "star button colour" in txt and "max_core 3" in txt and "undo" in txt.lower(), txt
assert "questions asked today: 1" in txt and "target: under 3" in txt, txt
assert A.asked_count(H, T0 + 3600) == 1 and A.asked_count(H, T0 + 86400 * 2) == 0
for i in range(4): A.log_asked(H, f"q{i}", T0 + 200 + i)
assert "OVER TARGET" in A.digest(H, T0 + 3600) and "OVER TARGET" not in A.digest(H, T0 + 86400 * 2 + 3600)
# another day's items are not in today's digest
assert "star button colour" not in A.digest(H, T0 + 86400 * 2 + 3600)
# a card key asked twice counts once
A.log_asked(H, "k9", T0 + 400); assert A.asked_count(H, T0 + 3600) == 5

# 6. ONE round a day at a fixed time: before it nothing goes; once it opened, each card goes once; a forwarded card never again
H2 = Path(tempfile.mkdtemp())
cards = [{"key": "a"}, {"key": "b"}]
assert A.round_time() == 9
before = calendar.timegm((2026, 12, 17, 5, 59, 0))    # 07:59 Israel
after = calendar.timegm((2026, 12, 17, 7, 5, 0))      # 09:05 Israel
assert A.release(H2, cards, before) == [] and A.release(H2, cards, before) == []
got = A.release(H2, cards, after); assert [c["key"] for c in got] == ["a", "b"], got
assert A.release(H2, cards, after + 600) == [], "the round opens once a day"
assert A.release(H2, cards + [{"key": "c"}], after + 1200) == [], "a new card waits for the next round"
for k in "ab": A.mark_forwarded(k, after, H2)            # owner_q.post marks only after the post worked
nxt = after + 86400
got = A.release(H2, cards + [{"key": "c"}], nxt); assert [c["key"] for c in got] == ["c"], "a card already forwarded is not forwarded again; only the new one"
assert A.asked_count(H2, after) == 2, "released cards count as asked"
assert A.already_forwarded(H2, "a") and not A.already_forwarded(H2, "zzz")
# 7. the forward guard (owner_q.post) changes nothing; the round decides; the digest tick
H3 = Path(tempfile.mkdtemp()); A.approve(home=H3, gate_open=True)
assert not A.open_round([{"key": "z"}], before, H3), "a card at 07:00 is held"
assert [c["key"] for c in A.open_round([{"key": "z"}], after, H3)] == ["z"]
A.mark_forwarded("z", after, H3); assert A.already_forwarded(H3, "z"), "forwarded only after the post"
assert A.asked_count(H3, after) == 1
assert [c["key"] for c in A.open_round([{"key": "late"}], after + 86400, H3)] == ["late"], "the held card leaves in the next round"
sent = []; H4 = Path(tempfile.mkdtemp()); A.approve(home=H4, gate_open=True)
assert not A.digest_tick(lambda t: sent.append(t) or True, before, H4) and not sent
assert A.digest_tick(lambda t: sent.append(t) or True, after, H4) and not A.digest_tick(lambda t: sent.append(t) or True, after + 900, H4) and len(sent) == 1, "one digest a day"
assert A.digest_tick(lambda t: True, after + 86400, H4)
# a bad line in the state files is skipped
(A._dir(H3) / "applied.jsonl").write_text("garbage\n"); assert "decided" in A.digest(H3, after) and A.asked_count(H3, after) == 1
# 8. #4601 the caller: gathers the evidence of a card, calls decide(), applies the recommendation, logs it for the digest
import review_log
RUNS = Path(tempfile.mkdtemp()); H5 = Path(tempfile.mkdtemp()); A.approve(home=H5, gate_open=True)
HEAD = "c" * 40
def ctx(pr=7, head=HEAD, head_now=HEAD, state="OPEN", ci=({"name": "t", "bucket": "pass"},)):
    return dict(runs=RUNS, live=lambda: (state, head_now), checks=lambda: list(ci))
review_log.record(7, HEAD, "claude-opus-4", "high", "review", "pass", runs=RUNS)
def dcard(key="d1", **kw): return dict({"key": key, "title": "star colour", "text": "which colour for the star button", "keep": "judgment", "cls": "design", "reco": "blue", "pr": 7, "head": HEAD, "undo": "pick the other colour in a new issue"}, **kw)
applied_calls = []
def apply(c): applied_calls.append(c["key"]); return f"star colour: {c['reco']}"
# the evidence of a card is read from the review log, CI and the live head
ev = A.gather_evidence(dcard(), **ctx()); assert A.evidence_problem(ev) == "", ev
assert A.evidence_problem(A.gather_evidence(dcard(), **ctx(head_now="d" * 40))) != "", "head changed"
assert A.evidence_problem(A.gather_evidence(dcard(), **ctx(ci=({"name": "t", "bucket": "fail"},)))) != "", "CI red"
assert A.evidence_problem(A.gather_evidence(dcard(), **ctx(ci=()))) != "", "no checks is not green"
assert A.evidence_problem(A.gather_evidence(dcard(), **ctx(state="MERGED"))) != "", "a closed PR is no evidence"
assert A.evidence_problem(A.gather_evidence(dcard(pr=8), **ctx())) != "", "no review of this PR"
review_log.record(9, HEAD, "claude-sonnet-4", "high", "review", "pass", runs=RUNS)
assert A.evidence_problem(A.gather_evidence(dcard(pr=9), **ctx())) != "", "a Sonnet PASS is not an Opus PASS"
review_log.record(10, HEAD, "claude-opus-4", "high", "review", "notes", runs=RUNS)
assert A.evidence_problem(A.gather_evidence(dcard(pr=10), **ctx())) != "", "PASS-NOTES is not PASS"
def run(cards, gather_kw=None, **kw):
    kw.setdefault("now", T0); kw.setdefault("home", H5)
    return A.process(cards, apply=apply, gather=lambda c: A.gather_evidence(c, **(gather_kw or ctx())), **kw)
# a design card with full evidence is applied, logged and shows in the digest with its undo text
r = run([dcard()]); assert r["applied"] == ["d1"] and not r["asked"] and applied_calls == ["d1"], r
dg = A.digest(H5, T0 + 60); assert "star colour: blue" in dg and "pick the other colour in a new issue" in dg and "[design]" in dg, dg
rows = A._rows(H5, "applied.jsonl"); assert rows[-1]["undo"] == "pick the other colour in a new issue" and rows[-1]["key"] == "d1"
# the same card is never applied twice
r = run([dcard()]); assert not r["applied"] and applied_calls == ["d1"], r
# incomplete evidence: stays a question, nothing applied
r = run([dcard("d2")], ctx(head_now="e" * 40)); assert not r["applied"] and r["asked"][0][0] == "d2" and "evidence" in r["asked"][0][1] and "d2" not in applied_calls, r
# no undo text: not applied (an applied item must be undoable)
r = run([dcard("d3", undo="")]); assert not r["applied"] and "undo" in r["asked"][0][1] and "d3" not in applied_calls, r
# the class list is not approved: nothing applied
H6 = Path(tempfile.mkdtemp()); r = run([dcard("d4")], home=H6); assert not r["applied"] and "d4" not in applied_calls, r
# KEEP classes are never applied, even with full evidence
for k, txt in (("money", "raise the paid limit"), ("secret", "rotate the api key"), ("privacy", "show the kid's play log"), ("delete", "delete the old data, irreversible"), ("account-click", "click in the account page")):
    r = run([dcard("k_" + k, keep=k, text=txt)]); assert not r["applied"] and r["asked"] and "k_" + k not in applied_calls, (k, r)
# a failed apply is no applied item and is not logged
n = len(A._rows(H5, "applied.jsonl"))
r = A.process([dcard("d5")], apply=lambda c: "", gather=lambda c: A.gather_evidence(c, **ctx()), home=H5, now=T0)
assert not r["applied"] and r["asked"][0][1].startswith("apply failed") and len(A._rows(H5, "applied.jsonl")) == n, r
def boom(c): raise OSError("x")
r = A.process([dcard("d6")], apply=boom, gather=lambda c: A.gather_evidence(c, **ctx()), home=H5, now=T0); assert not r["applied"] and "apply failed" in r["asked"][0][1], r
# unreadable evidence (the reader raises) is incomplete evidence, never a crash
def bad_live(): raise OSError("net")
r = run([dcard("d7")], dict(runs=RUNS, live=bad_live, checks=lambda: [{"bucket": "pass"}])); assert not r["applied"] and r["asked"], r
print("test_owner_auto: ok")

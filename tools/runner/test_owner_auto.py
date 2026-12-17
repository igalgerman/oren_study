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
H3 = Path(tempfile.mkdtemp()); assert A.forward_ok("z", after, H3), "off until approved: always forwards"
A.approve(home=H3, gate_open=True)
assert not A.open_round([{"key": "z"}], before, H3) and not A.forward_ok("z", before, H3), "a card at 07:00 is held"
assert not A.forward_ok("z", after, H3), "no round opened yet: held"
assert [c["key"] for c in A.open_round([{"key": "z"}], after, H3)] == ["z"]
assert A.forward_ok("z", after, H3) and A.forward_ok("z", after + 600, H3), "a failed post (nothing marked) may retry in the round"
assert not A.forward_ok("late", after + 900, H3), "a new card after the round is held"
A.mark_forwarded("z", after, H3); assert not A.forward_ok("z", after + 700, H3), "forwarded only after the post: then never again"
assert A.asked_count(H3, after) == 1
assert [c["key"] for c in A.open_round([{"key": "late"}], after + 86400, H3)] == ["late"] and A.forward_ok("late", after + 86400, H3), "the held card leaves in the next round"
sent = []; H4 = Path(tempfile.mkdtemp()); A.approve(home=H4, gate_open=True)
assert not A.digest_tick(lambda t: sent.append(t) or True, before, H4) and not sent
assert A.digest_tick(lambda t: sent.append(t) or True, after, H4) and not A.digest_tick(lambda t: sent.append(t) or True, after + 900, H4) and len(sent) == 1, "one digest a day"
assert A.digest_tick(lambda t: True, after + 86400, H4)
# a bad line in the state files is skipped
(A._dir(H3) / "applied.jsonl").write_text("garbage\n"); assert "decided" in A.digest(H3, after) and A.asked_count(H3, after) == 1
print("test_owner_auto: ok")

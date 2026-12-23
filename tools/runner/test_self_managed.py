"""#5487 the owner's "self-managed" switch (turned on only by his script) and what it changes. Run: python3 tools/runner/test_self_managed.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar, contextlib, io, json, sys
from pathlib import Path
import trust
trust.login = lambda c: "igalgerman" if isinstance(c, dict) else ""
import owner_auto as OA, owner_q as OQ, owner_count as C
import alerts; alerts.state_of = lambda n: "live"
from fake_gh import FakeGH

# 1. the switch: off by default; on = the class list approved AND the self-managed mark; off again with turn_off
HOME = Path(tempfile.mkdtemp())
assert not OA.self_managed(HOME) and not OA.self_managed(), "off by default (and never the real private folder under test)"
OA.approve(home=HOME, gate_open=True); assert not OA.self_managed(HOME), "the #4594 approval alone is not the self-managed rule"
OA.turn_on(HOME); assert OA.self_managed(HOME) and OA.approved(HOME)
OA.turn_off(HOME); assert not OA.self_managed(HOME)

# 2. owner_q ask: judgment / merge-system are not owner questions while on; money and settings are; a posted card is counted
tmp = Path(tempfile.mkdtemp()); OQ.CARD_CHECK = False; OQ.STATE = tmp / "owner_q.json"; OQ.READ_SLEEP = lambda s: None
OQ.CACHE = tmp / "c.json"; OQ.CACHE_TTL = 0; OQ.hebrew_of = lambda q: "HEB:" + q[:12]
g = FakeGH(); OQ.GH = g
def cards(): return [c for i in g.issues.values() for c in i["comments"] if OQ.KEY_RE.search(c["body"])]
def ask(q, keep, *more, w="intake-5"):
    b = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    with contextlib.redirect_stdout(b): rc = OQ.main(["ask", w, q, "--why", "w", "--keep", keep, *more])
    b.flush(); return rc, b.buffer.getvalue().decode()
OQ.AUTO_HOME = HOME
rc, out = ask("Judge 1? Recommend: yes", "judgment"); assert rc == 0 and len(cards()) == 1, ("off: as before", out)
OA.turn_on(HOME)
for k in ("judgment", "merge-system"):
    rc, out = ask(f"Judge {k}? Recommend: yes", k); assert rc == 2 and "not an owner question" in out and len(cards()) == 1, (k, rc, out)
rc, out = ask("Settings? Recommend: yes", "settings"); assert rc == 0 and "held for the 09:00 round" in out and len(cards()) == 1, out
rc, out = ask("Money stops now? Recommend: yes", "money", "--urgent", w="intake-6"); assert rc == 0 and len(cards()) == 2, ("urgent does not wait", out)
assert "2 question" in C.report(limit=99), C.report(limit=99)


# 3. a file delete git can restore: the Opus approver decides it while on (never a review alone); off = the owner's as before
import approver as A, merge_rules as MR
gone = [{"path": "tools/old_helper.py", "status": "removed"}]
assert "deletes a file" in A.needs_owner(gone) and "deletes a file" in MR.owner_reason(gone)
OA.self_managed = lambda home=None: True
assert A.needs_owner(gone) == "" and MR.owner_reason(gone) == ""
assert A.approver_first(gone) == "reversible-delete" and MR.approver_first_refusal(gone), "the approver must approve the exact head"
assert "git" in A.KIND_RULES["reversible-delete"]
assert "secrets" in A.needs_owner([{"path": "tools/runner/secret_store.py", "status": "removed"}]), "a secret-named file stays the owner's"
assert A.needs_owner([{"path": ".claude/hooks/x.py", "status": "removed"}]), "hooks stay the owner's"

# 4. the to-do list: one push a day, at the round hour; a new step is counted
import owner_todo as T, console_mirror as CM, israel_time
sent = []; rows = []
T.fetch = lambda c, state="open": [dict(i) for i in rows]; T.seed = lambda c, ctx: {}; T.push = lambda c, it: True
T.merge_ok_items = lambda project=None: []; T.merge_ok_cards_now = lambda: [{"pr": 1, "title": "t"}]; T.post_notice_seed = lambda c, st, now: False
T.waits_pass = lambda c, items, now, st, ctx=None: {}
step = lambda k: {"key": k, "kind": "step", "project": "p", "repo": "o/a", "issue": 1, "title_he": "צעד " + k, "status": "open", "check": "none", "created_at": 0}
T7 = calendar.timegm((2026, 12, 23, 5, 0, 0)); day = 86400      # 07:00 Israel, a Wednesday
assert israel_time.now_il(T7).hour == 7
tick = lambda now: T.tick(now=now, send=sent.append, ctx=T.Ctx(now=now), c={"url": "x", "push_key": "k"})
rows.append(step("a")); tick(T7)
rows.append(step("b")); tick(T7 + 600)
assert sent == [], ("before the round hour nothing is pushed: no new-item ping, no merge list", sent)
tick(T7 + 2 * 3600 + 60); assert len(sent) == 1, sent      # 09:01: the ONE round
rows.append(step("c")); tick(T7 + 3 * 3600); tick(T7 + 10 * 3600); assert len(sent) == 1, ("one a day", sent)
tick(T7 + day + 2 * 3600 + 60); assert len(sent) == 2, sent
assert "step" in C.report(limit=99), C.report(limit=99)
print("test_self_managed: ok (all)")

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
rc, out = ask("Settings? Recommend: yes", "settings", w="intake-7"); assert rc == 0 and len(cards()) == 2, ("posted at once", out)      # #5721: another topic (on #5 it would join its open card)
rc, out = ask("Money stops now? Recommend: yes", "money", "--urgent", w="intake-6"); assert rc == 0 and len(cards()) == 3, out
assert "3 question" in C.report(limit=99), C.report(limit=99)
# #5654: --urgent is remembered with the card (card_push reads it); another card is not marked
urgent = [OQ.meta_of(OQ.KEY_RE.search(c["body"])[1]).get("urgent", False) for c in cards()]
assert urgent == [False, False, True], urgent


# 3. a file delete git can restore: the Opus approver decides it (never a review alone), with the switch on or off (#5299)
import approver as A, merge_rules as MR
gone = [{"path": "tools/old_helper.py", "status": "removed"}]
assert A.needs_owner(gone) == "" and MR.owner_reason(gone) == "" and A.approver_first(gone) == "reversible-delete" and MR.approver_first_refusal(gone)
OA.self_managed = lambda home=None: True
assert A.needs_owner(gone) == "" and MR.owner_reason(gone) == ""
assert A.approver_first(gone) == "reversible-delete" and MR.approver_first_refusal(gone), "the approver must approve the exact head"
assert "git" in A.KIND_RULES["reversible-delete"]
kept = [{"path": "tools/runner/secret_store.py", "status": "removed"}]
assert A.needs_owner(kept) == "" and "secrets-or-money" in A.approver_kinds(kept), "#5299: a secret-named file: the approver judges what the change does"
assert A.needs_owner([{"path": ".claude/hooks/x.py", "status": "removed"}]), "hooks stay the owner's"

# 3b. instruction-file wording (PR 5480 and the #5488 PR): the approver's own kind while on, the approver's 'working-rules' while off (#5299)
P = lambda *ls: "@@ -1 +1 @@\n" + "".join(l + "\n" for l in ls)
md = [{"path": "CLAUDE.md", "status": "modified"}, {"path": "FLOW.md", "status": "modified"}]; mdp = {f["path"]: P("-ask the owner first.", "+decide and report.") for f in md}
sc = [{"path": "tools/owner_scripts/5273_w.py", "status": "added"}, {"path": "tools/owner_scripts/registry/5273_w.json", "status": "modified"}]
scp = {sc[0]["path"]: P('+F = "CLAUDE.md"', "+os.remove(tmp)"), sc[1]["path"]: P('+ "kind": "owner-only"')}
on = OA.self_managed; OA.self_managed = lambda home=None: False
assert A.needs_owner(md, (), mdp) == "" and MR.owner_reason(md, (), mdp) == "" and A.approver_kinds(md, (), mdp) == ["working-rules"]
assert "instruction-script" not in A.approver_kinds(sc, (), scp)
off = A.prompt(5, 7, "a" * 40, "o/r", "0" * 16, "", A.approver_kinds(sc, (), scp))
assert "Never approve a change to CLAUDE.md" not in off and "instruction files, workflows and the merge machinery included" in off and "owner's fixed list" in off      # #5299
OA.self_managed = on
assert A.needs_owner(md, (), mdp) == "" and MR.owner_reason(md, (), mdp) == ""
assert A.approver_kinds(md, (), mdp) == ["instruction-wording"] and MR.approver_first_refusal(md, (), mdp)
assert A.approver_kinds(sc, (), scp) == ["instruction-script"], A.approver_kinds(sc, (), scp)
for kinds in (A.approver_kinds(md, (), mdp), A.approver_kinds(sc, (), scp)):
    text = A.prompt(5, 7, "a" * 40, "o/r", "0" * 16, "", kinds)
    assert "Never approve a change to CLAUDE.md" not in text and f"KIND {kinds[0]}" in text and "permissions" in text
    assert "KIND owner-scripts" not in text
assert "approval rules" in A.needs_owner([{"path": ".claude/hooks/x.py", "status": "modified"}], (), {".claude/hooks/x.py": P("+x")})
assert A.needs_owner([{"path": ".claude/settings.json", "status": "modified"}] + md, (), mdp), "settings stay his"
dead = [{"path": "CLAUDE.md", "status": "removed"}]
assert A.needs_owner(dead) == "" and "working-rules" in A.approver_kinds(dead), "#5299: deleting CLAUDE.md: the approver (git restores it)"
assert A.needs_owner(md, ["keep-owner"], mdp) == "" and "owner-label" in A.approver_kinds(md, ["keep-owner"], mdp), "#5299: keep-owner: the approver looks carefully"
assert A.needs_owner(md) == "" and A.approver_first(md), "#5299: no patch: the approver, never the review alone"

# 3b2. #5655: a permission or spending line is never "wording"; one instruction script does not lift the owner-scripts rule of another script
for line in ("+Agents have permission to run it.", "+Agents may spend up to 5 dollars.", "-Ask before any paid plan."):
    for path in ("CLAUDE.md", "FLOW.md"):
        f, fp = [{"path": path, "status": "modified"}], {path: P(line)}
        assert A.instruction_kinds(f, fp) == {} and A.needs_owner(f, (), fp) == "" and A.approver_kinds(f, (), fp) == ["working-rules"], (path, line)      # #5299: not "wording": the stricter working-rules rule
    OA.self_managed = lambda home=None: False
    assert A.approver_kinds(md[:1], (), {"CLAUDE.md": P(line)}) == ["working-rules"], ("off", line)
    assert A.approver_kinds(md[1:], (), {"FLOW.md": P(line)}) == ["working-rules"], ("off: FLOW.md as before", line)
    OA.self_managed = on
both = {"CLAUDE.md": mdp["CLAUDE.md"], "FLOW.md": P("+Agents may spend money.")}
assert A.needs_owner(md, (), both) == "" and "working-rules" in A.approver_kinds(md, (), both), "one owner-word file: the whole PR gets the working-rules rule too"
two = sc + [{"path": "tools/owner_scripts/5001_other.py", "status": "added"}]
twop = {**scp, two[-1]["path"]: P("+x = 1")}
for order in (two, two[::-1]):
    assert set(A.approver_kinds(order, (), twop)) == {"instruction-script", "owner-scripts"}, A.approver_kinds(order, (), twop)
assert "KIND owner-scripts" in A.prompt(5, 7, "a" * 40, "o/r", "0" * 16, "", A.approver_kinds(two, (), twop))
# 3b3. #6000: the real FLOW.md queue-order lines of PR 5754: "no brake bypass" stays as it was, so nothing the owner keeps changes
OLD = "-Queue order: `owner-order` (the owner's own orders: the fast path, no brake bypass, `docs/agents/flow-runner.md` 'Owner orders', #1860), then `express`, then P0 (any tier), then tier 1→3, then bugs, then P1→P3, then oldest; the panel's UP NEXT shows e.g. `P1 T2`."
NEW = "+Inside a rung: `owner-now`, `owner-order` (no brake bypass, `docs/agents/flow-runner.md`, #1860), `express`, bugs, `P0`→`P3`, oldest."
PRIO = ("-Priority: label `P0` (urgent) / `P1` / `P2` (normal, default) / `P3` (low). Tier (#437): `tier-1` (default, no label) / `tier-2` / `tier-3` splits work into rounds (the owner's 26 Nov game picks are `tier-2`).",
        "+Priority: `P0` (urgent)..`P3` (low), `P2` default. One ladder (#5720, `tools/runner/prio_ladder.py`): show stopper (`P0`, `showstopper`, `main-red`) > owner order (`owner-order`, `owner-now`, `express`) > project (`projects.toml`, not infra) > high (factory `P1`/`P2`) > nice to have (factory `P3`: no worker starts it unless it blocks more urgent work).")
flow = md[1:]
q = {"FLOW.md": P(PRIO[0], OLD, PRIO[1], NEW)}
assert A.needs_owner(flow, (), q) == "" and MR.owner_reason(flow, (), q) == "" and A.approver_kinds(flow, (), q) == ["instruction-wording"], A.needs_owner(flow, (), q)
for bad in ((OLD, NEW.replace("no brake bypass", "brake bypass")), (OLD, NEW.replace("no brake bypass, ", "")), (NEW,), (OLD, NEW, "+A worker may bypass the review."),      # the phrase loosened, dropped, new, or another bypass
            (OLD, NEW + " Agents have permission to run it."), (OLD, NEW + " It may spend money."), (OLD, NEW + " The kid's answers are sent."), (OLD, NEW + " Then delete the branch."),
            ("-Agents have no permission to run it.", "+Agents have permission to run it.")):
    assert A.needs_owner(flow, (), {"FLOW.md": P(*bad)}) == "" and A.approver_kinds(flow, (), {"FLOW.md": P(*bad)}) == ["working-rules"], bad      # #5299: never "wording": working-rules
OA.self_managed = lambda home=None: False
assert A.approver_kinds(two, (), twop) == ["owner-scripts"], "off: as before"
OA.self_managed = on

# 3c. the one re-run: an OWNER-ONLY REJECT from before the switch is set aside, the approver starts again, the owner card is moot
import time, runner as R, merge_ok as MO
H = "b" * 40; R._approver_files_read = lambda pr, log=None: (md, mdp, "ok"); R._approver_files = lambda pr, log=None: (md, mdp)
mark = R._approver_mark(5496, H, [5488]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text("c" * 16); os.utime(mark, (1000, 1000))
OA.self_managed = lambda home=None: False; OA.turned_on_at = lambda home=None: 0
assert not R._approver_rerun(5496, H, [5488]) and mark.exists(), "off: the old verdict stands"
OA.self_managed = on; OA.turned_on_at = lambda home=None: time.time() - 60
R.APPROVER_FIRST = lambda pr, labels, log=None: A.approver_first(md, labels, mdp)
R.gh = lambda *a, **k: (0, json.dumps({"body": "Fixes #5488", "labels": [], "comments": []}))
assert MO.approver_working(5496, H, [5488]), "the card is moot: retired as rerouted"
assert not mark.exists() and mark.with_name("before5487_" + mark.name).read_text() == "c" * 16, "set aside, not deleted"
asked = []; R.APPROVER_ASK = lambda pr, sha, issues, d, log=None: asked.append(sha) or mark.write_text("d" * 16)
R.APPROVER_STUCK = lambda pr, sha, issues: ""
assert R.approver_first_stuck(5496, H, [5488], {"labels": []}) == "" and asked == [H]
assert not R._approver_rerun(5496, H, [5488]) and mark.read_text() == "d" * 16, "once: the new run's record stays"

# 4. the to-do list: a new step rings at once; one reminder a day, at 09:00; a new step is counted
import owner_todo as T, console_mirror as CM, israel_time
sent = []; rows = []
question_items, T.question_items = T.question_items, lambda now: []
T.fetch = lambda c, state="open": [dict(i) for i in rows]; T.seed = lambda c, ctx: {}; T.push = lambda c, it: True
T.merge_ok_items = lambda project=None: []; T.merge_ok_cards_now = lambda: [{"pr": 1, "title": "t"}]; T.post_notice_seed = lambda c, st, now: False
T.waits_pass = lambda c, items, now, st, ctx=None: {}
step = lambda k: {"key": k, "kind": "step", "project": "p", "repo": "o/a", "issue": 1, "title_he": "צעד " + k, "status": "open", "check": "none", "created_at": 0, "why": {"keep": "account-click"}}
T7 = calendar.timegm((2026, 12, 23, 5, 0, 0)); day = 86400      # 07:00 Israel, a Wednesday
assert israel_time.now_il(T7).hour == 7
tick = lambda now: T.tick(now=now, send=sent.append, ctx=T.Ctx(now=now), c={"url": "x", "push_key": "k"})
rows.append(step("a")); tick(T7)
rows.append(step("b")); tick(T7 + 600)
assert len(sent) == 1 and sent.pop().startswith("➕"), ("a new step rings at once; no merge list", sent)
tick(T7 + 2 * 3600 + 60); assert len(sent) == 1, sent      # 09:01: the ONE reminder
rows.append(step("c")); tick(T7 + 3 * 3600); tick(T7 + 10 * 3600); assert len(sent) == 2 and sent.pop().startswith("➕"), ("one ring for the new step, one reminder a day", sent)
tick(T7 + day + 2 * 3600 + 60); assert len(sent) == 2, sent
assert "step" in C.report(limit=99), C.report(limit=99)

# 5. #5654 the 09:00 text counts every open item (a step of the day before at 10:00 too); one made after 09:00 rings then
il = lambda d, h, m=0: calendar.timegm((2026, 12, d, h - 2, m, 0))          # Israel winter time
assert israel_time.now_il(il(23, 9)).hour == 9
def made(k, at): return {**step(k), "created_at": at * 1000}
def fresh():
    T.STATE.unlink(missing_ok=True); sent.clear(); rows.clear()
fresh(); tick(il(23, 9, 1)); assert sent == []                               # nothing open: nothing sent
rows.append(made("late", il(23, 10))); tick(il(23, 10, 5)); assert len(sent) == 1 and sent.pop().startswith("➕"), ("made after 09:00: rings at once", sent)
tick(il(24, 9, 1)); assert len(sent) == 1 and "סה״כ 1" in sent[0], sent        # less than 24 h old, and counted
# #6312: an early login warning never rings; it is only in the daily reminder
fresh(); tick(il(23, 10)); rows.append({**made("login", il(23, 10)), "check": "login-days:x"}); tick(il(23, 10, 5)); assert sent == [], sent
tick(il(24, 9, 1)); assert len(sent) == 1 and not sent[0].startswith("➕"), sent
# 6. #5654 Sunday: the weekly text carries the open merge cards; an empty Sunday is not marked done
import datetime
assert datetime.date(2026, 12, 27).weekday() == 6
T.merge_ok_cards_now = lambda: [{"pr": 7, "title": "the title"}]
fresh(); c = {"url": "x", "push_key": "k"}
T.tick(now=il(27, 9, 1), send=sent.append, ctx=T.Ctx(now=il(27, 9, 1)), c=c, notices=[], unseen="")
assert len(sent) == 1 and "PR #7 - the title" in sent[0], sent
T.tick(now=il(27, 11), send=sent.append, ctx=T.Ctx(now=il(27, 11)), c=c, notices=[], unseen=""); assert len(sent) == 1
T.merge_ok_cards_now = lambda: []
fresh()
T.tick(now=il(27, 9, 1), send=sent.append, ctx=T.Ctx(now=il(27, 9, 1)), c=c, notices=[], unseen="")
assert sent == [] and not T._st().get("weekly") and not T._st().get("daily_day"), ("nothing sent: the day is not done", T._st())
# 7. #5654 one open non-urgent question and nothing else: exactly one text at 09:00; on Sunday too. An urgent one had its own push: not counted
T.question_items = question_items
OA.turn_on(HOME)
def one_question(*more):
    global g
    fresh(); (HOME / "owner_auto" / "round.json").unlink(missing_ok=True)
    OQ.STATE = Path(tempfile.mkdtemp()) / "owner_q.json"; g = FakeGH(); OQ.GH = g
    rc, out = ask("Money for the server? Recommend: yes", "money", *more, w="intake-7"); assert rc == 0, out
def rounds(d):
    for t in (il(d, 9, 1), il(d, 11), il(d, 20)): T.tick(now=t, send=sent.append, ctx=T.Ctx(now=t), c=c, notices=[], unseen="")
    return sent
for d, want in ((24, "סה״כ 1"), (27, "שאלות פתוחות אצלך: 1")):
    one_question(); assert len(cards()) == 1, "posted at once"
    assert len(rounds(d)) == 1 and want in sent[0], (d, "posted", sent)
    one_question("--urgent"); assert rounds(d) == [], (d, "urgent", sent)
print("test_self_managed: ok (all)")

"""#5056: the 21 Dec stall. (1) an issue that waits for the owner with no card gets its card made by the watchdog itself (a merge card for a PR that waits
for the merge-OK, a question card for a ready-for-human issue); (2) WAITS-NO-CARD fires after 15 min and repeats every 15 min while the issue still waits (no 24 h hold);
(3) when every pick of the runner pass is refused for over 30 min, an alarm names the refusing rule per pick.
Run: python3 tools/runner/test_5056_stall.py"""
import json, os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import nocard_fix as NF, alerts as A, board as B, reason, dot_snapshot as DS

T0 = 1_800_000_000; M = 60

# ---- 1. the card is made by the watchdog itself
import owner_q as OQ, owner_card, owner_auto, card_now
LAB = {3600: ["ready-for-agent", "pack"], 4726: ["question", "ready-for-human"], 4666: ["ready-for-human"], 9: ["ready-for-agent"], 10: ["ready-for-human"]}
PRS = {3600: 4700, 4666: 4701, 10: 4702}
MERGE = "PR #{} head abc1234: merge-OK card asked".format
NONE_DUE = card_now.outcome(4702, "abc1234def", False, False, False)
asked_pr, asked_q = [], []
def read(n): return {"labels": LAB[n], "title": f"title {n}"}      # an unknown issue raises, like a failed GitHub read
out = NF.make_cards([3600, 4726, 4666, 9, 10, 77], read=read, find_pr=PRS.get, ask_pr=lambda pr: asked_pr.append(pr) or (NONE_DUE if pr == 4702 else MERGE(pr)),
                    ask_q=lambda n, q: asked_q.append((n, q)) or "url")
assert asked_pr == [4700, 4701, 4702] and [n for n, _ in asked_q] == [4726, 10], "an open PR gets its merge card, never the generic card in front of it"
assert "merge-OK card asked" in out[3600] and "merge-OK card asked" in out[4666] and "question card asked" in out[4726] and "no open PR" in out[9], out
assert "nothing to ask now" in out[10] and "question card asked" in out[10], "no merge card is due, but the issue waits: it still gets a card"
assert "failed" in out[77] and "correct the label" not in out[77], "a failed read never says that the owner wait is wrong"
# #5300: card_now could not read something: it says so (never "nothing to ask now"), and no generic question card is made
import runner as RR, merge_ok as MO
_gh, _sweep_labels, _ensure, _rec = RR.gh, RR.ISSUE_LABELS, MO.ensure_item, MO.recorded
PR = {"number": 4702, "headRefOid": "abc1234def" + "0" * 30, "body": "Fixes #10", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE",
      "title": "t", "statusCheckRollup": [{"name": "t", "status": "COMPLETED", "conclusion": "SUCCESS"}], "comments": [], "commits": [], "files": [], "baseRefName": "main"}
RR.gh = lambda *a, **k: (0, json.dumps(PR)); RR.ISSUE_LABELS = lambda n: None      # the issue labels cannot be read
line = card_now.ask(4702)[1]
assert "could not be read" in line and NF.NOTHING not in line, line
_info, _first = RR.pr_resume_info, RR.APPROVER_FIRST
RR.ISSUE_LABELS = lambda n: []; RR.APPROVER_FIRST = lambda *a: False; MO.recorded = lambda *a, **k: False
RR.pr_resume_info = lambda p: {"sha": p["headRefOid"], "verdict": "VERDICT: PASS", "review": "", "test": "TEST: PASS"}
_resume_of = RR.resume_of; RR.resume_of = lambda info: ("merge", "")
MO.ensure_item = lambda *a, **k: None      # ensure_item: None = something could not be read
line2 = card_now.ask(4702)[1]
assert "could not be read" in line2 and NF.NOTHING not in line2, line2
MO.ensure_item = lambda *a, **k: ""
assert NF.NOTHING in card_now.ask(4702)[1]
generic = []
got = NF.make_cards([10], read=read, find_pr=PRS.get, ask_pr=lambda pr: line, ask_q=lambda n, q: generic.append(n) or "url")
assert generic == [] and "could not be read" in got[10], (generic, got)
RR.gh, RR.ISSUE_LABELS, MO.ensure_item, MO.recorded = _gh, _sweep_labels, _ensure, _rec
RR.pr_resume_info, RR.APPROVER_FIRST, RR.resume_of = _info, _first, _resume_of

# the generic card: Hebrew, one recommendation, two choices that match its yes / no lines, and no approval
q = asked_q[0][1]; c = NF.card(4726)
assert q.startswith("QUESTION:") and "#4726" in q and "title 4726" in q and q.count("המלצה") == 1 and "לא מאשר" in q, q
assert owner_card.problems({**c, "asked": NF.question(4726, "כותרת"), "why": NF.WHY, "why_you": NF.WHY}) == []
assert not OQ.non_decision(q, "#4726")
# the real question channel (fake GitHub): held for the daily round, never a gate, one record
import calendar, trust
from fake_gh import FakeGH
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if (c.get("body") or "").startswith("NOTGATE") else "igalgerman") if isinstance(c, dict) else "")
tmp = Path(tempfile.mkdtemp()); OQ.STATE = tmp / "owner_q.json"; OQ.CACHE = tmp / "c.json"; OQ.CACHE_TTL = 0; OQ.READ_SLEEP = lambda s: None; OQ.hebrew_of = lambda q: None
OQ.AUTO_HOME = Path(tempfile.mkdtemp()); owner_auto.approve(home=OQ.AUTO_HOME, gate_open=True); g = FakeGH(); OQ.GH = g
T7 = calendar.timegm((2026, 12, 17, 5, 0, 0)); KEY = OQ.key_of("#4726", q)
def bodies(): return [c["body"] for i in g.issues.values() for c in i["comments"]]
def ask(t): return OQ.post_not_gate("#4726", q, "approves nothing", gh=g, card=c, why=NF.WHY, keep="judgment", now=t)
assert "held for the daily round" in NF.asked(ask(T7)) and "held for the daily round" in NF.asked(ask(T7 + 900))
assert len(bodies()) == 1 and OQ.NOTGATE_RE.findall(bodies()[0]) == [KEY], "the not-a-gate record is out before the card, once"
assert B._held_cards(tmp) == {4726}, "the board knows the card waits for the round"
OQ.flush_pending(gh=g, now=T7 + 2 * 3600 + 300); cs = [c_ for i in g.issues.values() for c_ in i["comments"]]
assert len(cs) == 2 and any(KEY in b and OQ.KEY_RE.search(b) for b in bodies()), bodies()
yes = {KEY: {"answer": "1) כן", "final": True, "at": "2026-12-17T08:00:00Z"}}
assert OQ.gate(4726, [], cs, yes) == [], "a yes to this card opens no gate"
assert OQ.gate(4726, [], [x for x in cs if not x["body"].startswith("NOTGATE")], yes), "(without the record the same yes would open it)"
assert "already asked" in NF.asked(ask(T7 + 3 * 3600)) and len(bodies()) == 2
g.fail = True; assert OQ.post_not_gate("#4727", q, "x", gh=g, now=T7) is None and not any(p["window"] == "#4727" for p in OQ._state()["pending"]), "no record: no card"
# the watchdog's handler: parses the issues of the board text, makes the cards, and the alarm text says what was done per issue
TEXT = "WAITS-NO-CARD (board): 2 issue(s) wait for the owner but have no open question or merge card for 16 min: #3600, #4726. Action: create the card or correct the label/reason."
done = []
t = NF.handle(TEXT, make=lambda iss: done.append(iss) or {n: f"r{n}" for n in iss})
assert done == [[3600, 4726]] and "#3600: r3600" in t and "#4726: r4726" in t and t.startswith("WAITS-NO-CARD"), t
assert NF.handle("NAMES MISSING (board): x", make=lambda iss: 1 / 0) == "NAMES MISSING (board): x"     # other board texts pass unchanged
assert NF.handle(TEXT, make=lambda iss: 1 / 0).startswith("WAITS-NO-CARD"), "a failing card step never loses the alarm"

# ---- 2. the alarm fires after 15 min, and repeats are never held back while the issue waits
b = {"at": T0 + 16 * M, "no_card": {"issues": [3600], "since": T0}}
assert "#3600" in B.nocard_alarm(b), "15 min is enough"
assert B.nocard_alarm({"at": T0 + 14 * M, "no_card": {"issues": [3600], "since": T0}}) == ""
class Fake:
    def __init__(s): s.told = []
    def tell(s, t): s.told.append(t); return 0
    def inspector(s, t): return 0
    def push(s, t, silent=False): return 1
P = Path(tempfile.mkdtemp()) / "alerts.json"; f = Fake()
def go(now): return A.raise_alarm("WAITS-NO-CARD", "board", TEXT, False, now=now, path=P, orch_state="live", health={}, tell=f.tell, inspector=f.inspector, push=f.push, inspector_state="live", digest_h=0)
RF = Path(tempfile.mkdtemp())
def due(now): return A.due("WAITS-NO-CARD", "board", now=now, path=P, refresh_runs=RF)
assert due(T0) and go(T0) == "told" and not due(T0 + 2 * M)
assert go(T0 + 2 * M) == "suppressed" and go(T0 + 10 * M) == "suppressed", "a repeat inside 15 min is throttled"
assert due(T0 + 16 * M) and go(T0 + 16 * M) == "told" and go(T0 + 32 * M) == "told", "a repeat every 15 min while the issues still wait (never the 24 h hold)"
assert len(f.told) == 3 and all("#3600" in x for x in f.told), f.told
assert A.load(P)["items"]["WAITS-NO-CARD|board"]["born"] == T0, "the alarm keeps its real age"
A.mark_refreshing("orchestrator", RF, T0 + 60 * M); assert not due(T0 + 60 * M + 1), "no card work while the orchestrator is refreshed"
many = B.nocard_alarm({"at": T0 + 16 * M, "no_card": {"issues": list(range(1, 13)), "since": T0}}); assert "#12." in many, "every waiting issue is named, also the 11th"
# the watchdog: the card step runs only when the alarm is due, off the fast thread
import watchdog as W, threading
steps, sent = [], []; NFh, Wa, Ad = NF.handle, W.alarm, A.due
NF.handle = lambda t: steps.append(threading.current_thread().name) or t + " Cards: x"; W.alarm = lambda r, s, t, *a, **k: sent.append((r, t))
A.due = lambda *a, **k: False; W.names_alarm_send(TEXT); W.join_bg(); assert not steps and not sent, "inside the 15 min: no GitHub read"
A.due = lambda *a, **k: True; W.names_alarm_send(TEXT); W.join_bg()
assert len(steps) == 1 and "nocard_fix" in steps[0] and sent == [("WAITS-NO-CARD", TEXT + " Cards: x")], (steps, sent)
NF.handle, W.alarm, A.due = NFh, Wa, Ad
# #5300: the card step runs past its step limit: the alarm is still sent, from a step that may still send (a cancelled step refuses every command)
import time as _time
W.STEP_LIMITS["nocard_fix"] = 0.2; late = []
NF.handle = lambda t: _time.sleep(0.6) or t + " Cards: late"; W.alarm = lambda r, s, t, *a, **k: late.append((r, W.R.step_cancelled())); A.due = lambda *a, **k: True
W.names_alarm_send(TEXT); W.join_bg(); _time.sleep(0.8)
assert late == [("WAITS-NO-CARD", False)], late
W.STEP_LIMITS.pop("nocard_fix"); NF.handle, W.alarm, A.due = NFh, Wa, Ad

# ---- 3. all picks refused for over 30 min: the alarm names the rule per pick
import runner as R, remote
R.log_line = lambda *a: None
LOOKUPS = []      # #5436: every real PR lookup is recorded and fails the test at the end (run_cap._has_pr swallows exceptions)
remote.pr_where = lambda n, *a, **k: LOOKUPS.append(n) or (None, None, None)
it = lambda n: {"number": n, "labels": ["ready-for-agent", "game", "pack", "P2"], "title": f"t{n}", "createdAt": f"2026-12-11T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
R.REFUSED.clear(); R.REFUSED[7] = "pr-wait"
R.pass_choice([it(6), it(7)], 0, 2, {"lanes": 2, "stop": False}, 0, lambda n: n == 6, off=lambda n: False, refuse=lambda n: n == 7)
step = R.PICK_WHY[0]
assert "#6 lock" in step and "#7 start check (pr-wait)" in step and "locked, PR waits, run cap or follow-up rule" not in step, step
assert R.PICK_REFUSED == {6: "lock (another run holds the issue)", 7: "start check (pr-wait)"}, R.PICK_REFUSED
RUNS = tempfile.mkdtemp()
DS.write_pass(RUNS, 2, 0, "x", now=T0, code="NO-START", refused=R.PICK_REFUSED)
DS.write_pass(RUNS, 2, 0, "x", now=T0 + 20 * M, code="NO-START", refused=R.PICK_REFUSED)
assert json.loads((Path(RUNS) / "pass.json").read_text())["refused_since"] == T0, "the first all-refused pass starts the clock"
assert reason.refused_alarm(RUNS, T0 + 20 * M) == "", "under 30 min: no alarm"
DS.write_pass(RUNS, 2, 0, "x", now=T0 + 31 * M, code="NO-START", refused=R.PICK_REFUSED)
a = reason.refused_alarm(RUNS, T0 + 31 * M)
assert a.startswith("ALL-PICKS-REFUSED") and "31 min" in a and "#6: lock (another run holds the issue)" in a and "#7: start check (pr-wait)" in a, a
DS.write_pass(RUNS, 2, 1, "x", now=T0 + 32 * M)      # a start ends the episode
assert reason.refused_alarm(RUNS, T0 + 32 * M) == "" and json.loads((Path(RUNS) / "pass.json").read_text()).get("refused_since") is None
DS.write_pass(RUNS, 2, 0, "x", now=T0 + 33 * M, code="NO-START", refused={})      # nothing refused: no episode
assert json.loads((Path(RUNS) / "pass.json").read_text()).get("refused_since") is None

# ---- 4. the watchdog's own check refuses every pick: no pass starts, so check_lanes itself records the refusals and the alarm fires
import starts, severity, provider_run, run_cap
run_cap.HAS_PR = lambda n: False      # #5436: no open PR for the "run cap" case (runner.py set the real GitHub lookup)
WR = Path(tempfile.mkdtemp(prefix="runs-5056-")); R.RUNS = WR; PJ = WR / "pass.json"
clock, spawned, alarms, pool, locks, waits = [T0], [], [], [], set(), set()
class FakeTime:      # the watchdog's clock only
    def __getattr__(s, k): return getattr(__import__("time"), k)
    def time(s): return clock[0]
W.time = FakeTime()
GV = {"lanes": 2, "stop": False}
R.stats.read_events = lambda *a, **k: []
R.pass_now = lambda issues, gv=None, refuse=None: R.pass_choice(issues, 0, 2, GV, 0, lambda n: n in locks, off=lambda n: False, refuse=refuse)
R.pr_waits = lambda n, *a, **k: n in waits
R.run = lambda cmd, **k: (spawned.append(cmd), (0, ""))[1]
R.hc_json = lambda *a, **k: {"address": "orch1"}
provider_run.extra_ready = lambda R_, issues, refuse: (R_.PICK_REFUSED.clear(), [])[1]      # the extra slot's check runs pass_choice again
W._gh_read = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in pool]))
W.refresh_governor = lambda issues: None; W.log = lambda *a, **k: None; W.tell = lambda *a, **k: None
W.alarm = lambda rule, subject, text, *a, **k: alarms.append((rule, text))
W.gh_stale_tick = lambda *a: True      # idle_tick: only its all-refused step
def tick(t): clock[0] = t; W.check_lanes([])
def rung(t): alarms.clear(); W.idle_tick(t); return [x for r, x in alarms if r == "ALL-PICKS-REFUSED"]
def data(): return json.loads(PJ.read_text(encoding="utf-8"))
starts._write(5, {"count": starts.limit() + 1, "stage": "replanned"})
follow = {**it(8), "labels": it(8)["labels"] + [severity.FOLLOWUP_LABEL]}
CASES = [("lock", [it(6)], {6}, set(), None, "#6: lock (another run holds the issue)"),
         ("PR wait", [it(7)], set(), {7}, None, "#7: start check (pr-wait)"),
         ("run cap", [it(5)], set(), set(), None, "#5: run cap (at the cap"),
         ("follow-up rule", [follow], set(), set(), {"budget_zero": {"until": 0}}, "#8: follow-up rule")]
for with_pass in (False, True):      # no pass.json yet / an old one of the last real pass
    for name, pool[:], lk, wt, fu, want in CASES:
        locks, waits = lk, wt; GV.pop("budget_zero", None); GV.update(fu or {}); PJ.unlink(missing_ok=True); R.REFUSED.clear()
        if with_pass: DS.write_pass(WR, 1, 1, "", now=T0 - 60 * M, picked=[1])
        for m in range(0, 30, 5): tick(T0 + m * M); assert rung(T0 + m * M) == [], (name, m)
        tick(T0 + 31 * M); got = rung(T0 + 31 * M)
        assert len(got) == 1 and want in got[0] and "31 min" in got[0], (name, got, data())
        assert [c for c in spawned if c[:2] != ["gh", "api"]] == [], "no pass was started"      # #5279: the run cap check reads open PRs through R.run
        if with_pass: assert data()["at"] == T0 - 60 * M and data()["picked"] == [1], "the last real pass keeps its own time and picks"
        assert rung(T0 + 50 * M) == [], "a record nobody refreshes for 15 min is no alarm"
GV.pop("budget_zero", None)
# a stop / 0-lane hold, or nothing refused any more, ends the episode
pool[:] = [it(6)]; locks, waits = {6}, set()
(WR / "governor.json").write_text(json.dumps({"at": T0, "lanes": 0, "stop": True})); tick(T0 + 32 * M)
assert data()["refused_since"] is None and rung(T0 + 32 * M) == [], "a governor stop is no refusal"
(WR / "governor.json").unlink(); tick(T0 + 33 * M); assert data()["refused_since"] == T0 + 33 * M, "a new episode starts its own clock"
pool[:] = []; tick(T0 + 34 * M); assert data()["refused_since"] is None and data()["refused"] == {}
# a real pass goes on with the clock the watchdog's check started
pool[:] = [it(6)]; tick(T0 + 40 * M); DS.write_pass(WR, 1, 0, "x", now=T0 + 71 * M, code="NO-START", refused={6: "lock"})
assert data()["refused_since"] == T0 + 40 * M and len(rung(T0 + 71 * M)) == 1
# #5300: another pass_now caller (the stall alarm, its own thread) clears the pick lists between the check and note_all_refused: the clock goes on
pool[:] = [it(6)]; locks, waits = {6}, set(); tick(T0 + 80 * M); since = data()["refused_since"]; assert since, data()
import threading as _th
_gv = W._gov_file
def other_pass():
    t = _th.Thread(target=lambda: R.pass_now([])); t.start(); t.join()
    return _gv()
W._gov_file = other_pass; tick(T0 + 82 * M); W._gov_file = _gv
assert data()["refused_since"] == since and data()["refused"], data()
# it reaches the orchestrator at once, never only the 3 h digest
f3 = Fake(); assert A.raise_alarm("ALL-PICKS-REFUSED", "runner", a, now=T0, path=Path(tempfile.mkdtemp()) / "alerts.json", orch_state="live", health={}, tell=f3.tell, inspector=f3.inspector, push=f3.push, inspector_state="live", digest_h=3) == "told" and f3.told
import alarm_names; assert "ALL-PICKS-REFUSED" in alarm_names.RULE_HE
assert LOOKUPS == [], f"a PR lookup reached remote.pr_where (real GitHub): {LOOKUPS}"
print("ok #5056 owner-wait cards, WAITS-NO-CARD every 15 min, all-picks-refused alarm")

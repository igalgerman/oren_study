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

# ---- 1. the card is made by the watchdog itself; #5721: a wait with no recorded question goes back to the agents, with no card
import owner_q as OQ, owner_card, owner_auto, card_now
LAB = {3600: ["ready-for-agent", "pack"], 4726: ["question", "ready-for-human"], 4666: ["ready-for-human"], 9: ["ready-for-agent"], 10: ["ready-for-human"]}
PRS = {3600: 4700, 4666: 4701, 10: 4702}
MERGE = "PR #{} head abc1234: merge-OK card asked".format
NONE_DUE = card_now.outcome(4702, "abc1234def", False, False, False)
asked_pr, returned = [], []
def issue(labels, body="", comments=()): return {"labels": labels, "title": "t", "body": body, "author": {"login": "igalgerman"}, "comments": [{"body": c, "author": {"login": "igalgerman"}} for c in comments]}
def read(n): return issue(LAB[n])      # an unknown issue raises, like a failed GitHub read
def back(n, i): returned.append(n); return NF.RETURNED
def make(nums, **kw): return NF.make_cards(nums, **{"read": read, "find_pr": PRS.get, "ask_pr": lambda pr: MERGE(pr), "give_back": back, "asked_about": lambda n: False, "answered": lambda: set(), **kw})
out = make([3600, 4726, 4666, 9, 10, 77], ask_pr=lambda pr: asked_pr.append(pr) or (NONE_DUE if pr == 4702 else MERGE(pr)))
assert asked_pr == [4700, 4701, 4702] and returned == [4726, 10], (asked_pr, returned)
assert "merge-OK card asked" in out[3600] and "merge-OK card asked" in out[4666] and out[4726] == NF.RETURNED and "no open PR" in out[9], out
assert "nothing to ask now" in out[10] and NF.RETURNED in out[10], "no merge card is due, but the issue waits: it goes back to the agents"
assert "failed" in out[77] and "correct the label" not in out[77], "a failed read never says that the owner wait is wrong"
# #5721: what is owner-only, or has a recorded question, stays where it is
returned.clear()
KEEPS = {1: issue(["ready-for-human", "manual"]), 2: issue(["ready-for-human", "owner-action"]), 3: issue(["ready-for-human"], body="OWNER-ACTION: add the key"),
         4: issue(["ready-for-human"], comments=["OWNER-ACTION: tap the button"]), 5: issue(["ready-for-human", "blocked"], comments=["QUESTION: a or b?"]),
         6: issue(["ready-for-human"], comments=["Reviewer PURPLE question for the owner (hold, PR #3): x?"]), 7: issue(["ready-for-human"], comments=["Parked (cloud): the cloud session waits for the owner"]),
         8: issue(["ready-for-human", "owner-merge"])}
out = make(list(KEEPS), read=KEEPS.get, find_pr=lambda n: None)
assert returned == [] and all(v.startswith("stays with the owner") for v in out.values()) and len(out) == 8, out
assert make([4726], asked_about=lambda n: True)[4726].startswith("stays with the owner") and returned == [], "a question recorded in the question channel counts"
untrusted = issue(["ready-for-human"]); untrusted["comments"] = [{"body": "QUESTION: from a stranger?", "author": {"login": "stranger"}}]
make([1], read=lambda n: untrusted, find_pr=lambda n: None); assert returned == [1], "a stranger's text records nothing"
assert "failed" in make([4726], asked_about=lambda n: (_ for _ in ()).throw(OSError("unreadable")))[4726], "an unreadable question channel changes nothing"
# #6060: an old question he already answered keeps nothing with him; a question still open does
QL, PARK = "QUESTION: a or b?", "Parked (cloud): the cloud session waits for the owner (its question is above). The lane is free."
PURPLE = "Reviewer PURPLE question for the owner (hold, PR #3): x?"
ANS = OQ.answer_body("a1" * 6, "a"); CHAT = OQ.chat_answer_body("a1" * 6, "a", "a")
def thread(*bodies): return {**issue(["ready-for-human"]), "comments": [{"body": b, "author": {"login": "oren-study-bot" if b.startswith("OWNER ANSWER") else "igalgerman"}} for b in bodies]}
def back_of(i, **kw):
    returned.clear(); out = make([4726], read=lambda n: i, find_pr=lambda n: None, **kw)[4726]
    assert (returned == [4726]) != out.startswith("stays with the owner"), out
    return returned == [4726]
for bodies in ((QL, ANS), (QL, PARK, ANS), (QL, PARK, CHAT), (PURPLE, ANS), (QL, ANS, "Runner: started (pack lane)"), (QL, ANS, "QUESTION: c?", PARK, ANS)):
    assert back_of(thread(*bodies)), ("answered: goes back to the agents", bodies)
for bodies in ((QL,), (QL, PARK), (PURPLE,), (QL, ANS, "QUESTION: c?"), (QL, ANS, PARK), (QL, ANS, PURPLE), (QL, "yes, a")):
    assert not back_of(thread(*bodies)), ("still waits for him", bodies)
forged = thread(QL, ANS); forged["comments"][1]["author"]["login"] = "igalgerman"
assert not back_of(forged), "only the App bot's record is his answer (#800)"
# answered on the question card itself (a thumbs-up leaves no record on the task): known by the question's key
KQ = OQ.key_of("#4726", QL)
assert back_of(thread(QL, PARK), answered=lambda: {KQ}) and not back_of(thread(QL, PARK), answered=lambda: {"f" * 12}) and not back_of(thread(QL, PARK, "QUESTION: c?"), answered=lambda: {KQ})
assert "failed" in make([4726], read=lambda n: thread(QL), find_pr=lambda n: None, answered=lambda: (_ for _ in ()).throw(OSError("unreadable")))[4726], "an unreadable channel changes nothing"
# the reviewer's PURPLE question too: its card was posted from window review-<n> with the text after the header (runner.ask_owner)
KP = OQ.key_of("review-4726", "QUESTION: x?")
assert back_of(thread(PURPLE), answered=lambda: {KP}) and back_of(thread(PURPLE, PARK), answered=lambda: {KP}) and not back_of(thread(PURPLE, "QUESTION: c?"), answered=lambda: {KP})
returned.clear()
# the real give-back: the orchestrator's labels, one comment, never a card; a refused label write says so
import runner as RR
_gh, _set, writes = RR.gh, RR.set_labels, []
RR.gh = lambda *a, **k: (writes.append(a) or (0, "")); RR.set_labels = lambda n, add=(), remove=(): writes.append((n, list(add), list(remove))) or True
assert NF.give_back(4726, issue(["question", "ready-for-human"])) == NF.RETURNED
assert writes[0] == (4726, ["blocked", "needs-orchestrator"], ["question", "ready-for-human"]) and writes[1][:3] == ("issue", "comment", "4726") and len(writes) == 2, writes
assert not NF.owner_record(4726, issue(["ready-for-human"], comments=[writes[1][-1]]), set), "its own comment records no question"
# #6060: his question is answered: the note says to go on with the answer, never to ask again
for bodies in ((QL, ANS), (QL, PARK), (PURPLE,), (ANS,)):
    writes.clear(); assert NF.give_back(4726, thread(*bodies)) == NF.RETURNED_ANSWERED
    note = writes[1][-1]; assert "already answered" in note and "do not ask again" in note and "gate '#4726'" in note and "ask one precise question" not in note, note
    assert not NF.owner_record(4726, issue(["ready-for-human"], comments=[note]), set), "its own comment records no question"
writes.clear(); assert NF.give_back(4726, thread("Runner: started (pack lane)")) == NF.RETURNED
writes.clear(); RR.set_labels = lambda *a, **k: False
assert "write failed" in NF.give_back(4726, issue(["ready-for-human"])) and writes == []
RR.gh, RR.set_labels = _gh, _set
# #5300: card_now could not read something: it says so (never "nothing to ask now"), and no generic question card is made
import merge_ok as MO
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
returned.clear()
got = make([10], ask_pr=lambda pr: line)
assert returned == [] and "could not be read" in got[10], (returned, got)
RR.gh, RR.ISSUE_LABELS, MO.ensure_item, MO.recorded = _gh, _sweep_labels, _ensure, _rec
RR.pr_resume_info, RR.APPROVER_FIRST, RR.resume_of = _info, _first, _resume_of

# #5721: the real "is there a recorded question" read (fake GitHub): an open question of #n, or one that gates #n
import trust
from fake_gh import FakeGH
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
tmp = Path(tempfile.mkdtemp()); OQ.STATE = tmp / "owner_q.json"; OQ.CACHE = tmp / "c.json"; OQ.CACHE_TTL = 0; OQ.READ_SLEEP = lambda s: None; OQ.hebrew_of = lambda q: None
OQ.AUTO_HOME = Path(tempfile.mkdtemp()); g = FakeGH(); OQ.GH = g
assert OQ.post("#4726", "QUESTION: צבע כחול או ירוק?", gates=(4727,))
assert OQ.has_question(4726) and OQ.has_question(4727) and not OQ.has_question(4728)
# #6060: once he answered it (his thumbs-up on the card; an ANSWERED line; a record still queued) the channel holds no question of the task any more
k47 = OQ.open_list(g)[0]["key"]; card47 = next(iter(g.issues.values()))["comments"][0]; cards = lambda: next(iter(g.issues.values()))["comments"]
OQ.post("remote-4726", "QUESTION: גודל?", gates=(4727, 4726)); OQ.post("#4726", "QUESTION: צבע?", gates=(4727,))      # the second one is added to the first card
assert OQ.owner_done() == set() and {k: e[0] for k, e in OQ._state()["added"].items()} == {OQ.key_of("#4726", "QUESTION: צבע?"): k47}
card47["reactionGroups"] = [{"content": "THUMBS_UP", "users": {"nodes": [{"login": "igalgerman"}]}}]
import time; card47["reactions"] = {"nodes": [{"content": "THUMBS_UP", "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "user": {"login": "igalgerman"}}]}
assert OQ.owner_done() == {k47, OQ.key_of("#4726", "QUESTION: צבע?")}, "the added question is answered with its card"
assert OQ.has_question(4726), "his other question is still open"
cards().append({"body": f"ANSWERED owner-q:{OQ.key_of('remote-4726', 'QUESTION: גודל?')} 5\n{OQ.MARK}", "author": {"login": "oren-study-bot"}, "reactionGroups": []})
assert not OQ.has_question(4726) and not OQ.has_question(4727)
OQ.post("#4728", "QUESTION: ערב או בוקר?"); assert OQ.has_question(4728)
OQ.queue_answer(OQ.find_issue(g), f"ANSWERED owner-q:{OQ.key_of('#4728', 'QUESTION: ערב או בוקר?')} ערב"); assert not OQ.has_question(4728)
g.fail = True
for read_ in (OQ.owner_done, lambda: OQ.has_question(4726)):
    try: read_(); raise SystemExit("an unreadable channel must raise")
    except OSError: pass
g.fail = False
assert NF._real()["answered"] is OQ.owner_done and NF._real()["asked_about"] is OQ.has_question
# the watchdog's handler: parses the issues of the board text, makes the cards, and the alarm text says what was done per issue
TEXT = "WAITS-NO-CARD (board): 2 issue(s) wait for the owner but have no open question or merge card for 16 min: #3600, #4726. Action: create the card or correct the label/reason."
done = []
t = NF.handle(TEXT, make=lambda iss: done.append(iss) or {n: f"r{n}" for n in iss})
assert done == [[3600, 4726]] and "#3600: r3600" in t and "#4726: r4726" in t and t.startswith("WAITS-NO-CARD"), t
assert NF.handle("NAMES MISSING (board): x", make=lambda iss: 1 / 0) == "NAMES MISSING (board): x"     # other board texts pass unchanged
assert NF.handle(TEXT, make=lambda iss: 1 / 0).startswith("WAITS-NO-CARD"), "a failing card step never loses the alarm"

# #5953: a card the older code held for the daily round (04:07 Israel): it exists, so that issue leaves the alarm; past its round hour it counts as missing again
import calendar
N407, N905 = calendar.timegm((2026, 12, 25, 2, 7, 0)), calendar.timegm((2026, 12, 25, 7, 5, 0))
OQ.AUTO_HOME = Path(tempfile.mkdtemp()); owner_auto.approve(home=OQ.AUTO_HOME, gate_open=True)
T3 = "WAITS-NO-CARD (board): 3 issue(s) wait for the owner but have no open question or merge card for 16 min: #5668, #5770, #5818. Action: create the card or correct the label/reason."
def queue(n, gates, at): OQ._save({**OQ._state(), "pending": OQ._state().get("pending", []) + [{"window": f"#{n}", "question": f"QUESTION: merge OK for PR {n}?", "gates": list(gates), "held_until_round": True, "held_at": at}]})      # as the code before 27 Dec left it
def hold(*nums):
    def step(iss):
        for n in nums: queue(n, (n,), N407)
        return {n: "merge-OK card asked" for n in iss}
    return step
t = NF.handle(T3, make=hold(5668, 5770), now=N407)
assert t.startswith("WAITS-NO-CARD (board): 1 issue(s)") and "#5818" in t and "#5668" not in t and "#5770" not in t and "Action: " in t, t
assert NF.handle(T3, make=hold(5818), now=N407) == "", "every card is held for the round: no alarm"
assert NF.handle(T3, make=hold(), now=N905).startswith(T3), "after the round hour a card that is still not posted is missing, as before"
assert OQ.held_issues(N407) == {5668, 5770, 5818} and OQ.held_issues(N905) == set()
queue(5819, (5819, 5820), N905)
assert OQ.held_issues(N905 + 3600) == {5819, 5820} and OQ.held_issues(N905 + 86400) == set(), "held after today's round: it waits for tomorrow's"
old = {"window": "#1", "held_until_round": True}      # queued before held_at existed
assert owner_auto.round_held(old, N407) and not owner_auto.round_held(old, N905) and not owner_auto.round_held({"window": "#1", "held_at": N407}, N407)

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
NF.handle = lambda t: ""; sent.clear(); W.names_alarm_send(TEXT); W.join_bg(); assert sent == [], "#5953: every card is held for the round: nothing is sent"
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

"""#4486 Build 3b: board upkeep rules 9, 20, 27, 28, 32, 33, 34, 35 (owner decisions of 16 Dec). Run: python3 tools/runner/test_board_rules.py
One block per Acceptance line. A fake GitHub, a fake proposer and a fake reviewer (groom_fake); never the real gh, model or owner channel (OREN_TEST)."""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_apply as GA, hygiene_log as HL, groom_fake as K
G.CHECKED_MIN = 0                                   # #4715: gate open here; tested in test_groom.py
import board_rules as B, date_check as DC, status_comment as SC
from groom_fake import NOW, issue, FakeGH, line, iso

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

DAY = 86400
def pts(*xs): return "## Acceptance\n" + "".join(f"- [ ] {x}\n" for x in xs)
def small(n, f="oren2/arcade.js", extra="", labels=("creator:followup", "pack", "P2"), title=None, age=3 * DAY):
    return issue(n, title=title or f"Fix thing {n}", body=f"Files: {f}\n{extra}" + pts(f"point of {n} (test_x.py)"), labels=labels, age=age)

def ctx_of(issues, **kw):
    gh = FakeGH(issues); K.setup(G, gh, **kw)
    c = G.world(NOW); c["fp_of"] = lambda n: c["fp"](c["issues"][n]); c["removed_alarms"] = set(); c["date_checks"] = {}
    return gh, c

def run_with(issues, review=None, stage="nightly", mode="on", board="on", decisions="", runs=None, extra_flags=None):
    gh = FakeGH(issues); K.flags(groom=mode, board_rules=board)
    seen = []
    def propose(t): seen.append(t); return True, decisions, 1000
    r = K.setup(G, gh, propose=propose, review=review, root=Path(tempfile.mkdtemp()), runs=runs)
    rec = G.run(stage, NOW, r)
    return gh, rec, r, seen

# ================= rules 28 / 9 / 20: merge by root cause =================
# rule 28: one task per shared root cause, at most 5 problems in one task
iss = [small(n, f=f"oren2/file{n}.js", extra="Root cause: the sync queue drops events\n") for n in range(10, 17)] + [small(30, extra="Root cause: wrong font size\n")]
gh, c = ctx_of(iss)
ps = B.merge_proposals(c)
by_target = {}
for p in ps: by_target.setdefault(p["target"], []).append(p["issue"])
check("28: same root cause, different files: merged into the oldest", 10 in by_target and set(by_target[10]) == {11, 12, 13, 14}, by_target)
check("28: at most 5 problems in one task (survivor + 4)", all(len(v) + 1 <= 5 for v in by_target.values()), by_target)
check("28: the sixth and seventh become a second group", by_target.get(15) == [16], by_target)
check("28: a different root cause is never merged in", 30 not in {p["issue"] for p in ps} and 30 not in by_target)
check("28: proposals are rule 28, script source, MERGE-INTO", all(p["rule"] == 28 and p["action"] == "MERGE-INTO" and p["source"] == "script" for p in ps))
check("28: every Acceptance point of the member is in the new text (nothing lost)", all(not G.lost_points(G.points(c["issues"][p["issue"]]["body"]) + G.points(c["issues"][p["target"]]["body"]), p["new_text"]) for p in ps))
# rule 28 is newer and wins: two tasks with different explicit root causes are not merged by rule 9 even on the same file
gh, c = ctx_of([small(1, extra="Root cause: A\n"), small(2, extra="Root cause: B\n")])
check("28 wins over 9: different root causes on the same screen are not merged", not B.merge_proposals(c))
# rule 9: small tasks on the same screen or tool, up to 5 in one
gh, c = ctx_of([small(n) for n in range(1, 8)])
ps = B.merge_proposals(c); tg = {}
for p in ps: tg.setdefault(p["target"], []).append(p["issue"])
check("9: small tasks on the same file merge, 5 in one", tg.get(1) == [2, 3, 4, 5] and tg.get(6) == [7], tg)
check("9: rule number is 9", all(p["rule"] == 9 for p in ps))
gh, c = ctx_of([small(1), small(2, f="oren2/other.js")])
check("9: different screens do not merge", not B.merge_proposals(c))
big = issue(3, title="Big", body="Files: oren2/arcade.js\n" + pts("a (t.py)", "b (t.py)", "c (t.py)"))
gh, c = ctx_of([small(1), big])
check("9: a task that is not small is not merged", not B.merge_proposals(c))
# a stuck item is taken out so the rest can go
gh, c = ctx_of([small(1), small(2, labels=("creator:followup", "pack", "P2", "blocked")), small(3), small(4, labels=("creator:followup", "pack", "P2", "in-progress")), small(5)])
ps = B.merge_proposals(c)
check("9: blocked and running items are taken out, the rest merge", sorted(p["issue"] for p in ps) == [3, 5] and {p["target"] for p in ps} == {1}, [(p["issue"], p["target"]) for p in ps])
gh, c = ctx_of([small(1), small(2, extra="Blocked by: #99\n"), issue(99, title="open blocker")])
check("9: an item that waits on an open blocker is taken out", not B.merge_proposals(c))
gh, c = ctx_of([small(1, labels=("creator:followup", "pack", "P2", "owner-order")), small(2)])
check("owner tasks are never merged by the script", not B.merge_proposals(c))
# rule 20: review follow-up notes handled together, cosmetic dropped, grouped by subject, max 5
fu = lambda n, f, cos=False: issue(n, title=f"Follow-up: note {n}", labels=("followup", "creator:followup", "P3"),
        body=f"FINDING: {5 if cos else 3} [code] @{f}:10 " + ("cosmetic naming nit, no behaviour change in the line\n" if cos else "the loop is wrong on empty lists\n") + pts(f"note {n} handled (test_y.py)"))
gh, c = ctx_of([fu(1, "tools/runner/a.py"), fu(2, "tools/runner/a.py"), fu(3, "tools/runner/a.py", cos=True), fu(4, "tools/runner/b.py"), fu(5, "tools/runner/b.py")] + [fu(n, "tools/runner/c.py") for n in range(6, 13)])
mp = B.merge_proposals(c); cp = B.cosmetic_proposals(c)
grp = {}
for p in mp: grp.setdefault(p["target"], []).append(p["issue"])
check("20: real notes are merged by subject (file)", grp.get(1) == [2] and grp.get(4) == [5], grp)
check("20: a subject group has at most 5 notes", all(len(v) + 1 <= 5 for v in grp.values()) and grp.get(6) == [7, 8, 9, 10] and grp.get(11) == [12], grp)
check("20: rule 20 is named on the merge", all(p["rule"] == 20 for p in mp))
check("20: the cosmetic note is dropped, not merged", [p["issue"] for p in cp] == [3] and 3 not in {p["issue"] for p in mp} and 3 not in grp)
check("20: the drop is a close for cosmetic only, with a quote of the words", cp[0]["action"] == "CLOSE" and cp[0]["rule"] == 4 and cp[0]["need"] == "N3" and cp[0]["harm"] == "H0" and cp[0]["evidence"][0]["type"] == "quote", cp)
check("20: the cosmetic drop verifies by script", G.verify({**cp[0], "confidence": "high"}, c)[0], G.verify({**cp[0], "confidence": "high"}, c))
check("20: a note that is not cosmetic is never dropped", all(p["issue"] != 1 for p in cp))

# ---- through the pair: every merge/close goes to the reviewer, with a backup log and undo ----
iss = [small(n, extra="Root cause: queue\n") for n in (1, 2, 3)]
gh, rec, r, _ = run_with(iss, review=K.reject_all)
check("pair: a rejecting reviewer stops every merge", rec["applied"] == 0 and all(gh.issues[n]["state"] == "OPEN" for n in (1, 2, 3)), rec)
prompts0 = len(K.PROMPTS)
gh, rec, r, _ = run_with(iss)
check("pair: confirmed merges are applied (2 closed, survivor edited)", rec["applied"] == 2 and gh.issues[2]["state"] == "CLOSED" and gh.issues[3]["state"] == "CLOSED" and gh.issues[1]["state"] == "OPEN", rec)
check("pair: the survivor holds both members' points", "point of 2" in gh.issues[1]["body"] and "point of 3" in gh.issues[1]["body"] and "point of 1" in gh.issues[1]["body"], gh.issues[1]["body"])
check("pair: the reviewer was asked", len(K.PROMPTS) > prompts0)
ent = HL.read(0, Path(r) / HL.NAME)
check("pair: a backup log line per action", len([e for e in ent if e.get("source") == "groomer"]) == 2, ent)
undo = GA.main(["undo", "--run", rec["run"]]) if hasattr(GA, "main") else 1
check("pair: undo reopens the members and restores the survivor", gh.issues[2]["state"] == "OPEN" and gh.issues[3]["state"] == "OPEN" and "point of 2" not in gh.issues[1]["body"], (undo, gh.issues[1]["body"]))
gh, rec, r, _ = run_with(iss, board="off")
check("switch off: board rules propose nothing", rec["applied"] == 0 and all(gh.issues[n]["state"] == "OPEN" for n in (1, 2, 3)), rec)
gh, rec, r, _ = run_with(iss, mode="shadow")
check("groom shadow: nothing is applied", rec["applied"] == 0 and all(gh.issues[n]["state"] == "OPEN" for n in (1, 2, 3)), rec)

# ---- limits: rules 5-11 never drop or refuse money/privacy/secrets/kid-safety tasks; owner tasks are asked first ----
iss = [small(1, extra="Root cause: queue\n"), small(2, extra="Root cause: queue\n", title="Secrets in the log: token leak")]
gh, c = ctx_of(iss)
ps = B.merge_proposals(c)
gh2, rec, r, _ = run_with(iss)
check("limits: a secrets task is never merged away", gh2.issues[2]["state"] == "OPEN" and rec["applied"] == 0, rec)

# ================= rule 27: noisy alarms =================
A = lambda rule, born_days, acted_days=None, raises=40: {"rule": rule, "born": NOW - born_days * DAY, "acted_at": None if acted_days is None else NOW - acted_days * DAY, "raises": raises}
cands = B.noisy_alarms([A("NOISY", 45), A("YOUNG", 10), A("ACTED", 45, 5), A("OLDACT", 60, 40), A("FEW", 45, raises=2), A("USAGE-IDLE", 90), A("IDLE-FREE", 90), A("USAGE-OVERUSE", 90),
                        A("SECRET-LEAK", 90), A("PRIVACY-NAME", 90), A("KID-SAFETY", 90), A("SOS", 90), A("MAIN-RED", 90), A("BUDGET-LOW", 90)], NOW)
check("27: a noisy alarm nobody acted on in 30 days qualifies", {c["rule"] for c in cands} >= {"NOISY", "OLDACT"}, cands)
check("27: counted from the real age: a young alarm does not qualify", "YOUNG" not in {c["rule"] for c in cands})
check("27: an alarm acted on in the last 30 days stays", "ACTED" not in {c["rule"] for c in cands})
check("27: a quiet alarm (few raises) is not noisy", "FEW" not in {c["rule"] for c in cands})
check("27: idle, money, privacy, secrets, kid-safety, SOS and main-red alarms are exempt", {c["rule"] for c in cands} == {"NOISY", "OLDACT"}, [c["rule"] for c in cands])
check("27: an alarm with no known age does not qualify", not B.noisy_alarms([{"rule": "X", "born": None, "acted_at": None, "raises": 99}], NOW))
st = {}
l1, r1 = B.alarm_step(cands, st, NOW)
check("27: listed first, nothing removed in the same run", {c["rule"] for c in l1} == {"NOISY", "OLDACT"} and not r1, (l1, r1))
l2, r2 = B.alarm_step(cands, st, NOW + 2 * 3600)
check("27: not removed before the day after the listing", not r2, r2)
l3, r3 = B.alarm_step(cands, st, NOW + DAY + 3600)
check("27: removed the day after, from the list", {c["rule"] for c in r3} == {"NOISY", "OLDACT"} and not l3, (l3, r3))
l4, r4 = B.alarm_step([c for c in cands if c["rule"] == "NOISY"], st, NOW + 2 * DAY)
check("27: an alarm that stopped qualifying drops off the list", "OLDACT" not in st.get("listed", {}), st)
# the alarms module: born stamp, runtime removal, no state kept for a removed rule
import alerts as AL
p = Path(tempfile.mkdtemp()) / "alerts.json"
AL.raise_alarm("NOISY", "s", "text one", now=NOW, path=p, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a: 0, orch_state="live", health={}, digest_h=0, refresh_runs=tempfile.mkdtemp())
AL.raise_alarm("NOISY", "s", "text two changed", now=NOW + 5 * DAY, path=p, tell=lambda t: 0, inspector=lambda t: 0, push=lambda *a: 0, orch_state="live", health={}, digest_h=0, refresh_runs=tempfile.mkdtemp())
it = AL.load(p)["items"]["NOISY|s"]
check("27: the alarm keeps its first-seen time across repeats", it.get("born") == NOW, it)
recs = B.alarms_from_alerts(AL.load(p), NOW + 6 * DAY)
check("27: alarms_from_alerts gives rule, born, raises", recs and recs[0]["rule"] == "NOISY" and recs[0]["born"] == NOW and recs[0]["raises"] == 2, recs)
AL.remove_rule("NOISY", "27: noisy, nobody acted in 30 days", now=NOW + 40 * DAY, path=p)
out = AL.raise_alarm("NOISY", "s", "again", now=NOW + 41 * DAY, path=p, tell=lambda t: 0, orch_state="live", health={})
check("27: a removed alarm is dropped and sends nothing", out == "dropped", out)
check("27: SOS can never be removed at runtime", AL.remove_rule("SOS", "x", now=NOW, path=p) is False and AL.remove_rule("MAIN-RED", "x", now=NOW, path=p) is False)
# its tasks are closed (through the pair), only after the alarm is removed
al_t = issue(50, title="Alarm NOISY keeps firing", labels=("alarm", "creator:alarm", "P3"), body="NOISY alarm text\n" + pts("silence it (t.py)"))
al_other = issue(51, title="Alarm OTHER keeps firing", labels=("alarm", "creator:alarm", "P3"), body="OTHER\n" + pts("x (t.py)"))
gh, c = ctx_of([al_t, al_other]); c["removed_alarms"] = {"NOISY"}
cl = B.alarm_task_closes(c)
check("27: the tasks of a removed alarm are proposed for close, others not", [p["issue"] for p in cl] == [50] and cl[0]["rule"] == 27 and cl[0]["evidence"][0]["type"] == "alarm", cl)
check("27: that close verifies by script", G.verify({**cl[0], "confidence": "high"}, c)[0], G.verify({**cl[0], "confidence": "high"}, c))
c["removed_alarms"] = set()
check("27: no close while the alarm is still there", not B.alarm_task_closes(c) and not G.verify({**cl[0], "confidence": "high"}, c)[0])
secret_t = issue(52, title="Alarm SECRET-LEAK", labels=("alarm", "P3"), body="x\n" + pts("y (t.py)")); gh, c = ctx_of([secret_t]); c["removed_alarms"] = {"SECRET-LEAK"}
check("27: a secrets alarm task is never closed even if its rule were listed", not B.alarm_task_closes(c))

# ================= rule 32: a due date moved 3 or more times =================
due = lambda n, d, labels=("creator:followup", "pack", "P2"), extra="": issue(n, body=f"Due: {d}\n{extra}" + pts(f"point {n} (t.py)"), labels=labels)
st = {}
gh, c = ctx_of([due(1, "2027-01-20 10:00")]); B.track_due(c, st, NOW)
check("32: first sight sets the baseline, 0 moves", st["due"]["1"]["moves"] == 0 and st["due"]["1"]["cur"] == "2027-01-20 10:00", st)
for i, d in enumerate(["2027-01-25 10:00", "2027-02-01 10:00", "2027-02-10 10:00"], 1):
    gh, c = ctx_of([due(1, d)]); B.track_due(c, st, NOW + i * 3600)
check("32: every change of the date is a move", st["due"]["1"]["moves"] == 3 and B.moved_often(st, c) == [1], st)
B.track_due(c, st, NOW + 5 * 3600)
check("32: the same date again is not a move", st["due"]["1"]["moves"] == 3)
gh, c = ctx_of([due(1, "2027-02-10 10:00"), due(2, "2027-02-10 10:00", labels=("creator:followup", "pack", "P1"))]); st = {"due": {"1": {"cur": "2027-02-10 10:00", "moves": 2}}}
gh, c = ctx_of([due(1, "2027-02-11 10:00")]); B.track_due(c, st, NOW)
check("32: two moves are not enough", B.moved_often({"due": {"1": {"cur": "x", "moves": 2}}}, c) == [])
# owner task: raise one step, never ask
for cur, want in (("P3", "P2"), ("P2", "P1"), ("P1", "P0"), ("P0", None)):
    gh, c = ctx_of([due(7, "2027-02-10 10:00", labels=("owner-order", cur))])
    ps = B.due_proposals(c, {"due": {"7": {"cur": "2027-02-10 10:00", "moves": 3}}})
    check(f"32: an owner task goes {cur} -> {want}", (not ps and want is None) or (len(ps) == 1 and ps[0]["action"] == "PRIORITY" and ps[0]["priority"] == want and ps[0]["rule"] == 32), ps)
gh, c = ctx_of([due(7, "2027-02-10 10:00", labels=("owner-order", "P3"))])
ps = B.due_proposals(c, {"due": {"7": {"cur": "2027-02-10 10:00", "moves": 3}}})
check("32: the reason lists the Acceptance points still open", "still open (1)" in ps[0]["reason"] or "no open Acceptance point" in ps[0]["reason"], ps[0]["reason"])
check("32: the owner-task raise passes the group rules (apply, not a question)", G.permit({**ps[0], "group": "owner"}, "owner", c)[0] == "apply", G.permit(ps[0], "owner", c))
check("32: the owner-task raise verifies", G.verify({**ps[0], "confidence": "high"}, c)[0], G.verify({**ps[0], "confidence": "high"}, c))
bad = {**ps[0], "priority": "P1", "confidence": "high"}
check("32: raising two steps is refused", not G.verify(bad, c)[0])
check("32: an owner task is never shelved or closed by this rule", G.permit({**G.proposal(7, "SHELF", 32, [], "x"), "group": "owner"}, "owner", c)[0] == "drop" and G.permit({**G.proposal(7, "CLOSE", 32, [], "x"), "group": "owner"}, "owner", c)[0] == "drop")
# other tasks: the proposer is asked what is left; its answer is checked
gh, c = ctx_of([due(8, "2027-02-10 10:00")]); st = {"due": {"8": {"cur": "2027-02-10 10:00", "moves": 3}}}
req = B.due_request(c, st)
check("32: other tasks go to the proposer with a 'what is left' request", "#8" in req and "moved 3" in req and "SHELF" in req, req)
check("32: shelf only with no harm shown (H0)", not G.verify({**G.proposal(8, "SHELF", 32, [], "nothing breaks", harm="H2"), "confidence": "high"}, c)[0] and G.verify({**G.proposal(8, "SHELF", 32, [], "nothing breaks", harm="H0"), "confidence": "high"}, c)[0])
check("32: keep and raise: exactly one step", G.verify({**G.proposal(8, "PRIORITY", 32, [], "breaks without it", priority="P1"), "confidence": "high"}, c)[0] and not G.verify({**G.proposal(8, "PRIORITY", 32, [], "x", priority="P3"), "confidence": "high"}, c)[0])
check("32: done = close needs proof (the proof rules still apply)", not G.verify({**G.proposal(8, "CLOSE", 1, [], "done"), "confidence": "high"}, c)[0])
# end to end: an owner task moved 3 times is raised after the pair agrees, with no question to the owner
gh, c = ctx_of([due(7, "2027-02-10 10:00", labels=("owner-order", "P3"))])
iss7 = [due(7, "2027-02-10 10:00", labels=("owner-order", "P3"))]
st0 = {"due": {"7": {"cur": "2027-02-10 10:00", "moves": 3}}}
rd = tempfile.mkdtemp(); (Path(rd) / G.STATE).write_text(json.dumps({"board": st0}), encoding="utf-8")
gh, rec, r, _ = run_with(iss7, runs=rd)
check("32: end to end: raised P3 -> P2, no owner question", "P2" in gh.issues[7]["labels"] and "P3" not in gh.issues[7]["labels"] and rec["questions"] == 0, (gh.issues[7]["labels"], rec))

# ================= rule 33: a check-after-a-date task becomes a script =================
body = "Check the retry count after the release.\nCheck after: 2027-01-20\nPass when: python3 tools/runner/test_x.py --flag\n" + pts("it works (t.py)")
spec = DC.parse(body)
check("33: a task with a date and a pass command is parsed", spec == {"date": "2027-01-20", "cmd": ["python3", "tools/runner/test_x.py", "--flag"], "judge": False}, spec)
check("33: no pass command = pass/fail unclear = stays a task", DC.parse("Check after: 2027-01-20\nlook at it\n") is None)
check("33: an unsafe command is never taken", DC.parse("Check after: 2027-01-20\nPass when: rm -rf /\n") is None and DC.parse("Check after: 2027-01-20\nPass when: python3 tools/test_x.py; rm y\n") is None and DC.parse("Check after: 2027-01-20\nPass when: python3 ../x.py\n") is None)
check("33: a bad date is not taken", DC.parse("Check after: 2027-13-45\nPass when: python3 tools/test_x.py\n") is None)
check("33: judge flag", DC.parse("Check after: 2027-01-20\nPass when: python3 tools/test_x.py\nJudge: yes\n")["judge"] is True)
rd = Path(tempfile.mkdtemp()); calls = []; asked = []
iss = [issue(60, title="check after", body=body, labels=("later", "P3")), issue(61, title="not yet", body=body.replace("2027-01-20", "2027-03-01"), labels=("later", "P3")),
       issue(62, title="no script", body="Check after: 2027-01-20\n" + pts("a (t.py)"))]
gh, c = ctx_of(iss)
n = DC.register(c, rd)
check("33: register takes the clear ones only", n == 2 and set(DC.load(rd)) == {"60", "61"}, DC.load(rd))
def runner_rc(rc, out="out"): return lambda cmd, timeout: (calls.append(cmd) or (rc, out))
now_ok = NOW  # 2027-01-15 in the fixed clock
check("33: not run before its date", DC.run_due(NOW, rd, runner_rc(0)) == [] and not calls)
later = NOW + 6 * DAY                                      # 2027-01-21 Israel
res = DC.run_due(later, rd, runner_rc(0, "ok"))
check("33: runs on that date, pass recorded", [(r["issue"], r["result"]) for r in res] == [(60, "pass")] and calls == [["python3", "tools/runner/test_x.py", "--flag"]], res)
check("33: the date-2027-03-01 task has not run", DC.load(rd)["61"].get("result") is None)
check("33: it runs once", DC.run_due(later + 3600, rd, runner_rc(0)) == [] and len(calls) == 1)
check("33: pass = a close proposal with check evidence", [p["rule"] for p in B.check_closes({**c, "date_checks": DC.load(rd)})] == [33])
c["date_checks"] = DC.load(rd); cp = B.check_closes(c)[0]
check("33: that close verifies by script", G.verify({**cp, "confidence": "high"}, c)[0], G.verify({**cp, "confidence": "high"}, c))
c["date_checks"] = {}
check("33: no pass recorded = no close", not G.verify({**cp, "confidence": "high"}, c)[0])
# fail: the task opens with what is wrong
rd2 = Path(tempfile.mkdtemp()); gh, c = ctx_of([issue(60, body=body, labels=("later", "P3"))]); DC.register(c, rd2)
res = DC.run_due(later, rd2, runner_rc(1, "FAIL: retries are 0"))
check("33: fail recorded", res and res[0]["result"] == "fail", res)
DC.apply_fail(res[0], gh)
check("33: fail opens the task with what is wrong", "ready-for-agent" in gh.issues[60]["labels"] and "later" not in gh.issues[60]["labels"] and any("retries are 0" in c_["body"] for c_ in gh.issues[60]["comments"]), (gh.issues[60]["labels"], gh.issues[60]["comments"]))
gh, c = ctx_of([issue(60, body=body, state="CLOSED", labels=("P3",))]); DC.apply_fail(res[0], gh)
check("33: a closed task is reopened on a fail", gh.issues[60]["state"] == "OPEN")
# finding 1: untrusted author and non-read-only commands never run
check("33: owner_scripts are never taken", DC.parse("Check after: 2027-01-20\nPass when: python3 tools/owner_scripts/1881_restart_all.py\n") is None)
check("33: a non-test tool is never taken", DC.parse("Check after: 2027-01-20\nPass when: python3 tools/runner/groom.py\n") is None)
rdx = Path(tempfile.mkdtemp()); foreign = issue(70, body=body, labels=("later", "P3")); foreign["author"] = {"login": "someone-else"}
gh, c = ctx_of([foreign, issue(71, body=body, labels=("later", "P3"))])
check("33: only trusted authors are registered", DC.register(c, rdx) == 1 and set(DC.load(rdx)) == {"71"}, DC.load(rdx))
# finding 2: a fail keeps opened=false until apply_fail went through; log mode runs nothing
rdr = Path(tempfile.mkdtemp()); gh, c = ctx_of([issue(60, body=body, labels=("later", "P3"))]); DC.register(c, rdr)
res = DC.run_due(later, rdr, runner_rc(1, "FAIL: x"))
check("33: a fail is saved as not opened", [r["issue"] for r in DC.unopened(rdr)] == [60] and DC.load(rdr)["60"]["opened"] is False)
gh.fail = {"comment"}; check("33: a failed write is not marked opened", not DC.apply_fail(DC.unopened(rdr)[0], gh) and DC.unopened(rdr))
gh.fail = set(); check("33: the retry opens it", DC.apply_fail(DC.unopened(rdr)[0], gh) and (DC.mark_opened(rdr, 60) or True) and not DC.unopened(rdr))
rdl = tempfile.mkdtemp(); K.flags(groom="log", board_rules="on"); calls.clear()
G._board_tick(NOW + 7 * DAY, Path(rdl), {"open": [issue(60, body=body, labels=("later", "P3"))]})
check("33: log mode runs nothing and saves no result", not calls and not DC.load(rdl))
# rule 27 caller
import alerts as AL
ap = Path(tempfile.mkdtemp()) / "alerts.json"; ap.write_text(json.dumps({"items": {"x-rule|a": {"born": 1}}}), encoding="utf-8")
check("27: mark_acted is reachable by the CLI", AL.mark_acted("x-rule", path=ap) and json.loads(ap.read_text())["items"]["x-rule|a"].get("acted_at"))
# judgement only when needed
rd3 = Path(tempfile.mkdtemp()); jb = body + "Judge: yes\n"; gh, c = ctx_of([issue(60, body=jb, labels=("later", "P3"))]); DC.register(c, rd3)
res = DC.run_due(later, rd3, runner_rc(3, "needs a look"), ask=lambda t: (asked.append(t) or "pass"))
check("33: exit 3 with Judge: the AI is asked and its pass counts", res[0]["result"] == "pass" and len(asked) == 1, res)
rd4 = Path(tempfile.mkdtemp()); gh, c = ctx_of([issue(60, body=body, labels=("later", "P3"))]); DC.register(c, rd4); asked.clear()
res = DC.run_due(later, rd4, runner_rc(0), ask=lambda t: asked.append(t) or "fail")
check("33: a clear pass never calls the AI", res[0]["result"] == "pass" and not asked)
res = DC.run_due(later + DAY, rd4, runner_rc(1), ask=lambda t: asked.append(t) or "pass")
check("33: a clear fail never calls the AI", not asked)
rd5 = Path(tempfile.mkdtemp()); gh, c = ctx_of([issue(60, body=body, labels=("later", "P3"))]); DC.register(c, rd5)
res = DC.run_due(later, rd5, runner_rc(3, "unclear"))
check("33: exit 3 without Judge is not a pass: nothing closes", res[0]["result"] == "unclear")
rd6 = Path(tempfile.mkdtemp()); gh, c = ctx_of([issue(60, body=body, labels=("later", "P3"))]); DC.register(c, rd6)
res = DC.run_due(later, rd6, lambda cmd, timeout: (_ for _ in ()).throw(OSError("no python")))
check("33: a command that cannot run is a fail with the reason, never a crash", res[0]["result"] == "fail" and "no python" in res[0]["detail"], res)

# ================= rule 34: a short current-state note on top at 10+ comments =================
cm = lambda i, t="comment", ago=None: {"body": f"{t} {i}", "createdAt": iso(NOW - (ago if ago is not None else (60 - i) * 3600)), "author": {"login": "someone"}}
cs9 = [cm(i) for i in range(9)]; cs10 = [cm(i) for i in range(9)] + [{"body": "RESULT: DONE https://github.com/x/y/pull/9", "createdAt": iso(NOW - 10 * 3600), "author": {"login": "w"}}]
gh, c = ctx_of([issue(70, comments=cs9), issue(71, comments=cs10, labels=("pack", "P1", "blocked"))])
ps = B.note_proposals(c)
check("34: 9 comments get no note", 70 not in {p["issue"] for p in ps})
p71 = [p for p in ps if p["issue"] == 71]
check("34: 10 comments get a NOTE proposal", len(p71) == 1 and p71[0]["action"] == "NOTE" and p71[0]["source"] == "script", ps)
nt = p71[0]["new_text"]
check("34: the note is on top, short, and says the current state", nt.startswith("<!-- state-note") and "P1" in nt.split("<!-- /state-note -->")[0] and "RESULT: DONE" in nt.split("<!-- /state-note -->")[0] and len(nt.split("<!-- /state-note -->")[0]) < 900, nt[:600])
check("34: the rest of the body is untouched", nt.split("<!-- /state-note -->\n", 1)[1] == c["issues"][71]["body"], nt)
check("34: the note verifies by script", G.verify({**p71[0], "confidence": "high"}, c)[0], G.verify({**p71[0], "confidence": "high"}, c))
bad = {**p71[0], "new_text": nt + "\nand a new line", "confidence": "high"}
check("34: a note that changes anything else is refused", not G.verify(bad, c)[0])
# updated with each new comment
gh, c = ctx_of([issue(71, body=nt, comments=cs10)])
check("34: an up to date note proposes nothing", not B.note_proposals(c))
gh, c = ctx_of([issue(71, body=nt, comments=cs10 + [cm(50, "STATUS:")])])
p2 = B.note_proposals(c)
check("34: a new comment updates the note (one note, not two)", len(p2) == 1 and p2[0]["new_text"].count("<!-- state-note") == 1 and "STATUS: 50" in p2[0]["new_text"].split("<!-- /state-note -->")[0], p2)
check("34: the updated body still ends with the original text", p2[0]["new_text"].endswith(c["issues"][71]["body"].split("<!-- /state-note -->\n", 1)[1]))
cs_obj = {"totalCount": 14, "nodes": cs10}
gh, c = ctx_of([issue(72, comments=[])]); c["issues"][72]["comments"] = cs_obj
check("34: the comment count of a cached issue (totalCount) is read", B.comment_count(c["issues"][72]) == 14 and B.note_proposals(c))
# end to end through the pair: running tasks are untouched (D6), owner tasks keep their words
gh, rec, r, _ = run_with([issue(71, comments=cs10)])
check("34: end to end: the note is applied after the reviewer", gh.issues[71]["body"].startswith("<!-- state-note") and rec["applied"] == 1, (rec, gh.issues[71]["body"][:80]))
gh, rec, r, _ = run_with([issue(71, comments=cs10, labels=("pack", "in-progress"))])
check("34: a running task is never touched", not gh.issues[71]["body"].startswith("<!-- state-note") and rec["applied"] == 0)
gh, rec, r, _ = run_with([issue(71, comments=cs10, labels=("owner-order", "P1"))])
check("34: an owner task gets the note and keeps every word", gh.issues[71]["body"].startswith("<!-- state-note") and gh.issues[71]["body"].endswith(issue(71)["body"]), gh.issues[71]["body"][-120:])
# the note is not a new action every week: the 7-day rule does not block the update
gh, rec, r, _ = run_with([issue(71, comments=cs10)], runs=r)
st71 = gh.issues[71]["comments"]
gh.issues[71]["comments"] = list(cs10) + [cm(60, "STATUS:", ago=3 * 3600)]
rec2 = G.run("nightly", NOW + 3600, r)
check("34: a new comment an hour later updates the note again (not blocked by one action per 7 days)", rec2["applied"] == 1 and "STATUS: 60" in gh.issues[71]["body"].split("<!-- /state-note -->")[0], (rec2, gh.issues[71]["body"][:300]))

# ================= rule 35: a status script edits its one comment =================
class FakeApi:
    def __init__(self): self.comments = []; self.calls = []; self.next = 100
    def __call__(self, argv, input=None):
        self.calls.append(argv)
        if argv[:1] == ["issue"] and argv[1] == "comment": self.comments.append({"id": self.next, "issue": int(argv[2]), "body": argv[argv.index("--body") + 1]}); self.next += 1; return 0, f"https://github.com/o/r/issues/5#issuecomment-{self.next - 1}"
        if argv[:2] == ["api", "-X"] and argv[2] == "PATCH":
            cid = int(argv[3].rsplit("/", 1)[1]); body = argv[argv.index("-f") + 1].split("=", 1)[1]
            for c_ in self.comments:
                if c_["id"] == cid: c_["body"] = body; return 0, ""
            return 1, ""
        if argv[:1] == ["api"] and "comments" in argv[1]:
            n = int(argv[1].split("/issues/")[1].split("/")[0]); return 0, json.dumps([{"id": c_["id"], "body": c_["body"]} for c_ in self.comments if c_.get("issue", n) == n])
        return 1, ""
api = FakeApi(); lg = Path(tempfile.mkdtemp()) / "status_log.jsonl"
SC.post(api, 5, "runner-status", "first state", log=lg, now=NOW)
SC.post(api, 5, "runner-status", "second state", log=lg, now=NOW + 60)
SC.post(api, 5, "runner-status", "third state", log=lg, now=NOW + 120)
check("35: one comment, edited each time (never a second)", len(api.comments) == 1 and "third state" in api.comments[0]["body"] and api.comments[0]["body"].startswith("<!-- status:runner-status -->"), api.comments)
rows = [json.loads(l) for l in lg.read_text(encoding="utf-8").splitlines()]
check("35: the history goes to a log", [r_["text"] for r_ in rows] == ["first state", "second state", "third state"] and rows[0]["issue"] == 5, rows)
SC.post(api, 5, "runner-status", "third state", log=lg, now=NOW + 180)
check("35: the same text again changes nothing and logs nothing", len(lg.read_text(encoding="utf-8").splitlines()) == 3 and len([a for a in api.calls if a[:3] == ["api", "-X", "PATCH"]]) == 2)
SC.post(api, 5, "other-script", "x", log=lg, now=NOW + 200)
check("35: another script has its own comment", len(api.comments) == 2)
SC.post(api, 6, "runner-status", "x", log=lg, now=NOW + 200)
check("35: another issue has its own comment", len(api.comments) == 3)
api2 = FakeApi(); api2.comments = [{"id": 7, "issue": 5, "body": "<!-- status:runner-status -->\nold\n"}, {"id": 8, "issue": 5, "body": "human"}]; api2.next = 200
SC.post(api2, 5, "runner-status", "new", log=lg, now=NOW)
check("35: an existing status comment is found and edited", len(api2.comments) == 2 and "new" in api2.comments[0]["body"] and api2.comments[1]["body"] == "human")
class FailEdit(FakeApi):
    def __call__(self, argv, input=None):
        if argv[:3] == ["api", "-X", "PATCH"]: return 1, "boom"
        return super().__call__(argv, input)
f = FailEdit(); SC.post(f, 5, "s", "a", log=lg, now=NOW); ok = SC.post(f, 5, "s", "b", log=lg, now=NOW + 1)
check("35: a failed edit does not add a second comment", len(f.comments) == 1 and ok is False, f.comments)
# lint: the status scripts of the repo that loop-post are named here
check("35: the helper is the one way (docs name it)", "status_comment" in Path(HERE.parent.parent / ".claude/skills/groom/SKILL.md").read_text(encoding="utf-8"))

# ================= the owner's limits and the switch =================
import hygiene_flags as HF
check("switch: board-rules lands off", HF.FLAGS.get("board-rules") == "off", HF.FLAGS.get("board-rules"))
gh, c = ctx_of([small(1, extra="Root cause: queue\n", labels=("creator:followup", "pack", "P2", "money")), small(2, extra="Root cause: queue\n")])
ps = B.merge_proposals(c)
check("limits: money task is never merged away", all(p["issue"] != 1 and p["target"] != 1 for p in ps) and not ps, ps)
gh, c = ctx_of([small(1, extra="Root cause: queue\n", labels=("creator:followup", "pack", "P2", "game")), small(2, extra="Root cause: queue\n", labels=("creator:followup", "pack", "P2", "game"))])
check("limits: game tasks are never merged by the script (only the owner decides a drop, rule 18)", not B.merge_proposals(c))

if fails:
    print(f"{len(fails)} FAILED"); [print(" -", f) for f in fails]; sys.exit(1)
print("test_board_rules: all passed")

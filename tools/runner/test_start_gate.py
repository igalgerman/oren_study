"""#4344 part 2C + the dead-skeptic clock test + the hooks of part 2D. Run: python3 tools/runner/test_start_gate.py
Checks of design section 16, part 2C. Pure functions, fake clocks, injected gh / stat; never the real gh, model or owner channel."""
import json, os, sys, tempfile, time
RUNS = tempfile.mkdtemp(prefix="runs-test-")
os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import start_gate as SG, task_class as TC, hygiene_hooks as HH, hygiene_flags as HF, hygiene_log, skeptic as SK

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

NOW = 1_800_000_000
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def issue(n, labels=("creator:followup", "pack", "P3"), title="Follow-up: tidy the thing", body="## Acceptance\n- [ ] x\n", age=0, author="x"):
    return {"number": n, "title": title, "body": body, "labels": list(labels), "createdAt": iso(NOW - age), "author": {"login": author}}
def env(**kw):
    for k, v in kw.items(): os.environ["HYGIENE_" + k.upper().replace("-", "_")] = v
def unenv(*ks):
    for k in ks: os.environ.pop("HYGIENE_" + k.upper().replace("-", "_"), None)

# ---- 1. holds: a pure function of timestamps and facts ----
o = issue(1)
c0 = NOW - 60
h = SG.hold(o, NOW, line=None, startable=10, lanes=3, skeptic_on=True, created=c0)
check("a new issue waits for its skeptic line", h["held"] and h["until"] == c0 + 300, h)
check("5 minutes at most", not SG.hold(o, c0 + 300, line=None, startable=10, lanes=3, skeptic_on=True, created=c0)["held"])
check("a line ends the wait", not SG.hold(o, NOW, line={"ts": NOW - 5, "result": "PASS"}, startable=10, lanes=3, skeptic_on=True, created=c0)["held"])
check("skeptic off: nothing waits for a line", not SG.hold(o, NOW, line=None, startable=10, lanes=3, skeptic_on=False, created=c0)["held"])
fl = {"ts": NOW - 100, "result": "FLAG"}
hf = SG.hold(o, NOW, line=fl, startable=10, lanes=3, skeptic_on=True, groomer_live=True, created=c0)
check("a flagged ordinary task waits 30 min at most, only with the groomer live", hf["held"] and hf["until"] == fl["ts"] + 1800, hf)
check("groomer not live: no flag hold", not SG.hold(o, NOW, line=fl, startable=10, lanes=3, skeptic_on=True, groomer_live=False, created=c0)["held"])
check("30 minutes end it", not SG.hold(o, fl["ts"] + 1800, line=fl, startable=10, lanes=3, skeptic_on=True, groomer_live=True, created=c0)["held"])
for what, iss_ in (("owner", issue(2, labels=("owner-order", "pack"))), ("careful", issue(3, labels=("creator:agent", "core"))),
                   ("hands-off", issue(4, labels=("creator:agent",), body="the secret in the workflow")), ("P0", issue(5, labels=("creator:health", "P0"))),
                   ("express", issue(6, labels=("creator:agent", "express"))), ("bug", issue(7, labels=("creator:agent", "bug"))),
                   ("main-red", issue(8, labels=("creator:main-red", "P0"))), ("canary", issue(9, labels=("creator:canary", "canary")))):
    check("never held: " + what, not SG.hold(iss_, NOW, line=None, startable=10, lanes=3, skeptic_on=True, groomer_live=True, created=c0)["held"], what)
check("no hold when startable work is under 2 per lane", not SG.hold(o, NOW, line=None, startable=5, lanes=3, skeptic_on=True, created=c0)["held"])
check("a hold at 6 startable on 3 lanes", SG.hold(o, NOW, line=None, startable=6, lanes=3, skeptic_on=True, created=c0)["held"])
check("an odd issue never raises", SG.hold(None, NOW)["held"] is False)

# ---- 2. the six questions ----
Q = SG.questions
check("q1 closed", Q({"state": "closed"})["q"] == 1)
check("q1 a merged PR fixes it", Q({"merged_fix": [77]}) ["q"] == 1 and "77" in Q({"merged_fix": [77]})["evidence"])
check("q2 an open PR is a resume: RUN", Q({"open_pr": True, "merged_fix": []})["result"] == "RUN")
check("q3 still-true says gone", Q({"still_true": False})["q"] == 3 and Q({"still_true": None})["result"] == "RUN")
check("q4 every cited file is gone", Q({"cited": {"tools/a.py": False, "tools/b.py": False}})["q"] == 4)
check("q4 one cited file is still there: RUN", Q({"cited": {"tools/a.py": False, "tools/b.py": True}})["result"] == "RUN")
check("q5 no batch member open", Q({"batch": [(1, "closed"), (2, "closed")]})["q"] == 5)
check("q5 one member open: RUN", Q({"batch": [(1, "closed"), (2, "open")]})["result"] == "RUN")
check("q6 changed fingerprint: RUN with a recheck", Q({"fp_changed": True})["recheck"] and Q({"fp_changed": True})["result"] == "RUN")
check("nothing known: RUN", Q({})["result"] == "RUN" and Q(None)["result"] == "RUN")
check("cited path:line", SG.cited_lines("see tools/runner/x.py:42 and tools/y.py:7, not tools/new.py") == [("tools/runner/x.py", 42), ("tools/y.py", 7)])

# ---- 3. what a pick may do ----
nn = {"result": "NOT-NEEDED", "q": 1, "evidence": "PR #5 merged"}
check("ordinary + q1 on: close", SG.decide_pick("ordinary", "on", nn)["action"] == "close")
for q in (1, 3, 4, 5): check(f"ordinary q{q} closes", SG.decide_pick("ordinary", "on", {**nn, "q": q})["action"] == "close")
check("log mode: only the would-be", SG.decide_pick("ordinary", "log", nn)["action"] == "would-close")
check("off: starts", SG.decide_pick("ordinary", "off", nn)["action"] == "start")
for g in ("owner", "careful", "hands-off"): check("never closed here: " + g, SG.decide_pick(g, "on", nn)["action"] == "start", g)
check("q2 and q6 never close", SG.decide_pick("ordinary", "on", {**nn, "q": 2})["action"] == "start")
check("a reopened task is not closed again", SG.decide_pick("ordinary", "on", nn, reopened=True)["action"] == "start")
check("a NEEDED line stops a close", SG.decide_pick("ordinary", "on", nn, needed_line=True)["action"] == "start")
check("an undone task is immune", SG.decide_pick("ordinary", "on", nn, immune=True)["action"] == "start")
check("a close text has the evidence and the undo", all(w in SG.close_text(1, "PR #5 merged", {}) for w in ("PR #5 merged", "reopen", "NEEDED:")))

# ---- 4. the worker's results: evidence checked by script ----
check("parse NOT-NEEDED", SG.parse_result("blah\nRESULT: NOT-NEEDED PR #5 merged") == ("not-needed", "PR #5 merged"))
check("parse NEEDS-UPDATE", SG.parse_result("RESULT: NEEDS-UPDATE point 3 file gone") == ("needs-update", "point 3 file gone"))
check("parse DONE is neither", SG.parse_result("RESULT: DONE http://x") == (None, ""))
ev = {"merged": lambda k: k == 5, "commit": lambda s: s == "abc1234", "file_line": lambda p, l: p == "tools/a.py" and l == 3}
check("verify a merged PR", SG.verify_evidence("PR #5 merged", ev)[0])
check("verify a commit", SG.verify_evidence("done in commit abc1234", ev)[0])
check("verify a file and line", SG.verify_evidence("gone: tools/a.py:3", ev)[0])
check("a false line fails", not SG.verify_evidence("PR #6 merged", ev)[0] and not SG.verify_evidence("it is done, trust me", ev)[0] and not SG.verify_evidence("", ev)[0])
check("an unreadable check (None) fails", not SG.verify_evidence("PR #5", {"merged": lambda k: None})[0])
rec = {"at": NOW, "fp": "aaa", "sent": False}
check("needs-update holds under 60 min", SG.needs_update_hold(rec, NOW + 3599, "aaa") == (True, False))
check("a text fix ends it", SG.needs_update_hold(rec, NOW + 60, "bbb") == (False, False))
check("60 min ends it, STUCK once", SG.needs_update_hold(rec, NOW + 3600, "aaa") == (False, True) and SG.needs_update_hold({**rec, "sent": True}, NOW + 9000, "aaa") == (False, False))
check("once per task", SG.needs_update_may_wait({}, 5) and not SG.needs_update_may_wait({"5": rec}, 5))

# ---- 5. picks accounting ----
st = {}
for k in range(10): SG.record_pick(st, "d", k, k < 2)
check("2 of 10 stopped is 20 percent: runs away", SG.runs_away(st, "d"))
st2 = {}
for k in range(10): SG.record_pick(st2, "d", k, k < 1)
check("1 of 10 is fine", not SG.runs_away(st2, "d"))
st3 = {}
for _ in range(20): SG.record_pick(st3, "d", 1, True)
check("one issue asked every pass is ONE pick", SG.record_pick(st3, "d", 1, True) == (1, 1))
check("forced log-only", SG.effective_mode("on", {"forced_log_until": NOW + 5}, NOW) == "log" and SG.effective_mode("on", {}, NOW) == "on" and SG.effective_mode("off", {"forced_log_until": NOW + 5}, NOW) == "off")

# ---- 6. DEAD skeptic and DEAD watchdog: every hold still ends on time, every task starts as today (one fake clock) ----
def fresh_runs():
    r = Path(tempfile.mkdtemp(prefix="gate-")); return r
def gate(runs, issues, t, cache=None, ready=None):
    HH.IO.clear(); HH.IO.update({"runs": str(runs), "gh": lambda *a, **k: (0, ""), "stat": lambda *a, **k: None, "set_labels": lambda *a, **k: True, "tell": lambda t: None, "root": lambda: Path(runs), "log": lambda t: None})
    HH.begin_pass(issues, {"lanes": 3}, t, runs=runs, cache=cache if cache is not None else {"open": issues, "closed": [], "prs": []})
env(skeptic="on", start_gate="on")
dead = fresh_runs()
(dead / "skeptic_log.jsonl").write_text("{broken json\n\x00\x00garbage")                      # an unreadable skeptic log: the skeptic is dead
pool = [issue(100 + k, age=60, title=f"Follow-up: thing number {k} of the list", labels=("creator:followup", "pack", "ready-for-agent")) for k in range(12)]
created = NOW - 60
gate(dead, pool, NOW)
check("held while inside the 5 minutes (no line, no skeptic)", HH.refuse(100) is True)
ends = None
for dt in range(0, 3600, 30):                                                                 # one fake clock, no tick of any module in between
    gate(dead, pool, NOW + dt)
    if not HH.refuse(100): ends = dt; break
check("the hold ends by the clock alone, 5 minutes after creation", ends is not None and NOW + ends - created <= 300 + 30, ends)
check("every pool task starts as today after the 5 minutes", all(not (gate(dead, pool, created + 301) or HH.refuse(i["number"])) for i in pool))
(dead / "needs_update.json").write_text(json.dumps({"100": {"at": NOW, "fp": None, "point": "p", "sent": False}}))
tells = []
HH.IO["tell"] = lambda t: tells.append(t)
gate(dead, pool, NOW + 1800); HH.IO["tell"] = lambda t: tells.append(t)
check("a needs-update wait holds at 30 min", HH.refuse(100) is True)
gate(dead, pool, NOW + 3601); HH.IO["tell"] = lambda t: tells.append(t)
check("a needs-update wait ends at 60 min whatever else is dead", HH.refuse(100) is False and len(tells) == 1 and "STUCK #100" in tells[0], tells)
check("an unreadable cache starts the task as today", (gate(dead, pool, created + 400, cache={"open": "garbage", "prs": 5}), HH.refuse(101))[1] is False)
HH.CTX.clear(); check("no pass context: no refusal", HH.refuse(100) is False)
unenv("skeptic", "start_gate")

# ---- 7. the hooks in mode log (the default): nothing is held or closed, the would-be is logged ----
env(skeptic="on"); unenv("start_gate")
check("the gate lands in log mode", HF.state("start-gate") == "log")
r7 = fresh_runs(); closes = []
merged_pr = {"number": 90, "state": "MERGED", "mergedAt": iso(NOW - 3600), "body": "Fixes #200", "closingIssuesReferences": [{"number": 200}], "files": []}
tasks = [issue(200, title="Follow-up: already fixed thing", labels=("creator:followup", "pack", "ready-for-agent")), issue(201, labels=("creator:followup", "pack", "ready-for-agent"), title="Follow-up: other") ] + pool
c7 = {"open": tasks, "closed": [], "prs": [merged_pr]}
HH.IO.clear(); HH.IO.update({"runs": str(r7), "gh": lambda *a, **k: (closes.append(a), (0, ""))[1], "stat": lambda *a, **k: None, "set_labels": lambda *a, **k: True, "tell": lambda t: None, "root": lambda: r7, "log": lambda t: None})
HH.begin_pass(tasks, {"lanes": 3}, NOW + 400, runs=r7, cache=c7)
check("log mode refuses nothing", HH.refuse(200) is False and HH.refuse(201) is False)
check("log mode closes nothing", closes == [])
glog = [json.loads(l) for l in (r7 / "start_gate_log.jsonl").read_text().splitlines()]
check("the would-be is logged", any(e["kind"] == "would-close" and e["issue"] == 200 for e in glog), glog)
unenv("skeptic")

# ---- 8. mode on: the clock hold, the script close of an ordinary task, never of the others ----
env(skeptic="on", start_gate="on")
r8 = fresh_runs(); closes, stats, labs = [], [], []
def hooks_io(runs, tellbox=None):
    HH.IO.clear(); HH.IO.update({"runs": str(runs), "gh": lambda *a, **k: (closes.append(a), (0, ""))[1], "stat": lambda *a, **k: stats.append((a, k)), "set_labels": lambda *a, **k: labs.append((a, k)) or True,
                                 "tell": (lambda t: tellbox.append(t)) if tellbox is not None else (lambda t: None), "root": lambda: runs, "log": lambda t: None, "merged": lambda k: k == 90, "commit_ok": lambda s: False})
careful = issue(210, labels=("creator:followup", "core", "pack", "ready-for-agent"), title="Follow-up: careful and fixed")
owner = issue(211, labels=("owner-order", "pack", "ready-for-agent"), title="Owner order: fixed too")
hands = issue(212, labels=("creator:followup", "pack", "ready-for-agent"), title="Follow-up: fixed", body="## Acceptance\n- [ ] x\nthe secret")
ordinary = issue(200, title="Follow-up: already fixed thing", labels=("creator:followup", "pack", "ready-for-agent"), age=900)
fixed = {"open": [ordinary, careful, owner, hands] + pool, "closed": [], "prs": [{**merged_pr, "closingIssuesReferences": [{"number": n} for n in (200, 210, 211, 212)]}]}
all_tasks = [ordinary, careful, owner, hands] + [dict(p, createdAt=iso(NOW - 900)) for p in pool]
hooks_io(r8)
HH.begin_pass(all_tasks, {"lanes": 3}, NOW, runs=r8, cache=fixed)
check("an ordinary task whose fix merged is refused and closed", HH.refuse(200) is True and any(a[:2] == ("issue", "close") and a[2] == "200" for a in closes), closes)
check("closed as not planned with the evidence and the undo in ONE comment", [a for a in closes if a[2] == "200"][0][3:6] == ("--reason", "not planned", "--comment") and "reopen" in [a for a in closes if a[2] == "200"][0][6])
acts = [a for a in hygiene_log.read(0, r8 / hygiene_log.NAME) if a["issue"] == 200]
check("ONE action-log line with the undo", len(acts) == 1 and acts[0]["kind"] == "close" and acts[0]["undo"] == {"reopen": 200} and acts[0]["source"] == "start_gate", acts)
check("stat events: not_needed (a skip is not a start)", any(a[0][2] == "not_needed" and a[0][0] == 200 for a in stats) and any(a[0][2] == "skip_start" for a in stats), stats)
check("a careful task is not closed", HH.refuse(210) is False and not any(a[2:3] == ("210",) for a in closes))
check("an owner's task is not closed or held", HH.refuse(211) is False and not any(a[2:3] == ("211",) for a in closes))
check("a hands-off task is not touched", HH.refuse(212) is False and not any(a[2:3] == ("212",) for a in closes))
n_before = len(closes)
HH.begin_pass(all_tasks, {"lanes": 3}, NOW + 60, runs=r8, cache=fixed)
check("reopened: never closed again by script", HH.refuse(200) is False and len(closes) == n_before, closes[n_before:])
# the owner's task, just created with no skeptic line: never held
newowner = issue(213, labels=("owner-order", "pack", "ready-for-agent"), age=30)
HH.begin_pass([newowner] + all_tasks, {"lanes": 3}, NOW, runs=r8, cache={"open": [newowner], "closed": [], "prs": []})
check("an owner order is never held", HH.refuse(213) is False)
neword = issue(214, labels=("creator:followup", "pack", "ready-for-agent"), age=30, title="Follow-up: brand new")
HH.begin_pass([neword] + all_tasks, {"lanes": 3}, NOW, runs=r8, cache={"open": [neword], "closed": [], "prs": []})
check("a brand-new ordinary task waits for its line", HH.refuse(214) is True)

# ---- 9. a slow check or a failing one starts the task as today ----
r9 = fresh_runs(); hooks_io(r9)
HH.begin_pass(all_tasks, {"lanes": 3}, NOW, runs=r9, cache=fixed)
real = HH._facts
HH._facts = lambda n, i: (_ for _ in ()).throw(RuntimeError("gh exploded"))
check("a failing check starts as today", HH.refuse(200) is False)
SG.PICK_BUDGET_S = 0.01
def slow(n, i): time.sleep(0.05); return {"merged_fix": [90]}
HH._facts = slow
HH.begin_pass(all_tasks, {"lanes": 3}, NOW, runs=r9, cache=fixed)
check("a check over the budget starts as today", HH.refuse(200) is False)
HH._facts = real; SG.PICK_BUDGET_S = 2.0

# ---- 10. over 15 percent of a day's picks stopped: log-only and ONE alarm ----
r10 = fresh_runs(); hooks_io(r10)
many = [issue(300 + k, age=900, title=f"Follow-up: fixed number {k} again", labels=("creator:followup", "pack", "ready-for-agent")) for k in range(12)]
fx = {"open": many, "closed": [], "prs": [{"number": 91, "state": "MERGED", "mergedAt": iso(NOW), "body": "", "closingIssuesReferences": [{"number": 300 + k} for k in range(12)], "files": []}]}
HH.begin_pass(many, {"lanes": 3}, NOW, runs=r10, cache=fx)
for t in many: HH.refuse(t["number"])
sent = []
check("one alarm to the inspector", HH.gate_tick(NOW, r10, send=sent.append) and len(sent) == 1 and "HYGIENE" in sent[0] and "Owner:" in sent[0], sent)
check("not twice", HH.gate_tick(NOW + 1, r10, send=sent.append) is None and len(sent) == 1)
HH.begin_pass(many, {"lanes": 3}, NOW + 10, runs=r10, cache=fx)
check("the check is log-only for 7 days", HH.CTX["mode"] == "log")

# ---- 11. the worker's NOT-NEEDED and NEEDS-UPDATE through the hook ----
closes.clear(); stats.clear(); labs.clear()
r11 = fresh_runs(); tell11 = []; hooks_io(r11, tell11)
check("NOT-NEEDED with a verified line closes an ordinary task", (HH.worker_result({**ordinary, "labels": ordinary["labels"]}, "RESULT: NOT-NEEDED PR #90 merged") or "").startswith("DONE not needed") and any(a[:2] == ("issue", "close") for a in closes), closes)
check("... with a stat event and an action-log line", any(a[0][2] == "not_needed" and a[1].get("by") == "worker" for a in stats) and any(a["source"] == "start_gate" for a in hygiene_log.read(0, r11 / hygiene_log.NAME)))
closes.clear()
check("a false evidence line closes nothing (today's STUCK path)", HH.worker_result(ordinary, "RESULT: NOT-NEEDED PR #6 merged") is None and not closes)
check("a missing evidence line closes nothing", HH.worker_result(ordinary, "RESULT: NOT-NEEDED") is None and not closes)
for what, t in (("careful", careful), ("owner", owner), ("hands-off", hands)):
    check("NOT-NEEDED is not closed on a " + what + " task", HH.worker_result(t, "RESULT: NOT-NEEDED PR #90 merged") is None and not closes, what)
check("a DONE result is not ours", HH.worker_result(ordinary, "RESULT: DONE http://pr") is None)
rn = HH.worker_result(ordinary, "RESULT: NEEDS-UPDATE point 3 the file is gone tools/x.py:3")
check("NEEDS-UPDATE makes the task wait", rn and rn.startswith("WAITING: needs-update") and (r11 / "needs_update.json").exists(), rn)
check("... a stat event", any(a[0][2] == "needs_update" for a in stats))
check("once per task: the second goes the STUCK path", HH.worker_result(ordinary, "RESULT: NEEDS-UPDATE point 4 again") is None)
check("an owner order never waits for a text fix", HH.worker_result(owner, "RESULT: NEEDS-UPDATE point 1 stale") is None)
check("a careful task never waits for a text fix", HH.worker_result(careful, "RESULT: NEEDS-UPDATE point 1 stale") is None)
check("a hands-off task is untouched", HH.worker_result(hands, "RESULT: NEEDS-UPDATE point 1 stale") is None)
env(start_gate="log")
check("log mode: a worker result is not acted on", HH.worker_result(issue(250, labels=("creator:followup", "pack")), "RESULT: NOT-NEEDED PR #90 merged") is None)
unenv("start_gate")

# ---- 12. both worker prompts carry the three questions and the SCOPE rule; the hint line; the done and severity lines are off ----
env(start_gate="on")
pl = HH.prompt_lines(5, ["pack"])
check("the prompt carries the three questions", all(w in pl for w in ("Is the problem still there on main", "already done, or in an open PR", "Can the Acceptance list be built as written")), pl)
check("... NOT-NEEDED, NEEDS-UPDATE and the SCOPE rule", all(w in pl for w in ("RESULT: NOT-NEEDED", "RESULT: NEEDS-UPDATE", "SCOPE: skipped")))
check("the reviewer line: a skipped point counts as met", "SCOPE: skipped" in HH.review_lines(5) and "met" in HH.review_lines(5))
unenv("start_gate")
check("gate not on: no prompt lines", HH.prompt_lines(5, ["pack"]) == "" and HH.review_lines(5) == "")
check("done lines land off", "Done line" not in HH.prompt_lines(5) + HH.review_lines(5) and "Severity" not in HH.review_lines(5))
env(done_lines="on", severity_levels="shadow")
check("done lines switch on", "Done line" in HH.prompt_lines(5) and "Done line" in HH.review_lines(5))
check("severity lines switch on, shadow says so", "S1 blocker" in HH.review_lines(5) and "SHADOW" in HH.review_lines(5))
env(done_lines="split")
check("split: odd issue numbers only", "Done line" in HH.prompt_lines(5) and "Done line" not in HH.prompt_lines(6))
unenv("done_lines", "severity_levels")
rh = fresh_runs(); HH.IO["runs"] = str(rh)
with open(rh / SK.LOG, "w") as fh: fh.write(json.dumps({"ts": NOW, "issue": 9, "group": "owner", "result": "FLAG", "code": "Q2", "text": "would undo x", "fp": "x"}) + "\n")
check("a flag reaches an owner's task as ONE hint line", HH.prompt_lines(9, ["owner-order"]).count("Skeptic hint") == 1 and HH.prompt_lines(10, []) == "")

# ---- 13. the nightly note ----
env(skeptic="on", start_gate="on")
nt = HH.note(NOW + 10, r8)
check("the note shows the gate", "start gate" in nt and "picks" in nt and "stopped" in nt, nt)
unenv("skeptic", "start_gate")

# ---- 14. no owner card, question or message; an owner order is never held, closed or dropped ----
srcs = {m: (HERE / m).read_text(encoding="utf-8") for m in ("start_gate.py", "hygiene_hooks.py")}
check("no owner channel import", not any(f"import {m}" in t for t in srcs.values() for m in ("owner_q", "owner_card", "owner_push", "owner_cards", "owner_todo", "owner_action", "dot_", "msg")))
import importlib
poisoned = []
for m in ("owner_q", "owner_card", "owner_push", "owner_cards", "owner_todo"):
    try: mod = importlib.import_module(m)
    except Exception: continue
    for name in dir(mod):
        fn = getattr(mod, name)
        if callable(fn) and not name.startswith("_") and getattr(fn, "__module__", "") == m: setattr(mod, name, lambda *a, _n=f"{m}.{name}", **k: poisoned.append(_n))
env(skeptic="on", start_gate="on")
r14 = fresh_runs(); hooks_io(r14)
HH.begin_pass(all_tasks + [newowner], {"lanes": 3}, NOW, runs=r14, cache=fixed)
res14 = [HH.refuse(i["number"]) for i in (careful, owner, hands, newowner)]
HH.worker_result(owner, "RESULT: NOT-NEEDED PR #90 merged"); HH.worker_result(owner, "RESULT: NEEDS-UPDATE x"); HH.gate_tick(NOW, r14, send=lambda t: None)
check("the owner channel is never called", not poisoned, poisoned)
check("owner / careful / hands-off tasks are never refused, closed or dropped", res14 == [False] * 4 and not any(a[:2] == ("issue", "close") and a[2] in ("210", "211", "212", "213") for a in closes), (res14, closes))
unenv("skeptic", "start_gate")

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")

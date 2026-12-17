"""#4347 Build 4, parts 4A (REPAIR), 4B (split tests and their gate) and 4C (learning): design 16. No gh, no model, no owner channel (OREN_TEST); fixture data only.
Run: python3 tools/runner/test_loops.py"""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-loops-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import loops as L, groom as G, groom_apply as GA, hygiene_hooks as HH, groom_fake as K, world_map as WM, severity_levels as SL
from groom_fake import NOW, issue, FakeGH

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))
def fresh():
    r = Path(tempfile.mkdtemp(prefix="loops-")); L.IO.clear(); L.IO["runs"] = str(r); return r
def flags(**kw): K.flags(**kw)

BODY = "## Acceptance\n- [ ] the total is shown in shekels (test_total.py)\n- [ ] the button stays pressed after a tap (test_btn.py)\n"
MISSED = "the button stays pressed after a tap: nothing proves it on a real phone"
GOOD = BODY + "- Live proof: tap the button on the preview and the screenshot shows it pressed\n"
PLACE = "- Live proof: tap the button on the preview and the screenshot shows it pressed"
def prop(n=10, new=GOOD, place=PLACE, text=MISSED):
    return {"issue": n, "action": "REPAIR", "evidence": [{"type": "review", "ref": n, "text": text}], "new_text": new, "place": place, "confidence": "high"}

# ---------- every switch off = as after Build 3
r = fresh(); flags(repair="off", learning="off", severity_levels="off", done_lines="off")
check("off: no request is recorded", L.request(10, [MISSED], runs=r, now=NOW) is False and not L.pending(r))
check("off: no cause request, no cause line, no section", L.cause_request(r, NOW) == "" and L.take_causes('{"action":"CAUSE"}', r, NOW) == 0 and L.retro_section(r, NOW) == "")
check("off: the red-after-two-rounds step is today's (none)", L.after_two_rounds(10, [MISSED], runs=r, now=NOW)["action"] == "none")
check("off: the text repair of a flagged task is allowed as in Build 3", L.text_repair_allowed(11, "ordinary", "REWRITE", True, r) == (True, ""))
check("off: the HYGIENE note adds nothing", L.note(NOW, r) == "" and SL.note(r, NOW) == "")
check("off: no done line, no severity line", "Done line" not in HH.review_lines(3) and HH.prompt_lines(3) == "" or "Done line" not in HH.prompt_lines(3))

# ---------- 4A: REPAIR
r = fresh(); flags(repair="on")
check("a request is recorded once per task", L.request(10, [MISSED], ["spec_miss"], "red-after-2", r, NOW) is True and L.request(10, [MISSED], runs=r, now=NOW) is False)
L.request(12, ["other point"], [], "fix2", r, NOW - 100); L.request(14, ["third"], ["spec_miss"], "fix2", r, NOW + 5)
check("spec-missed tasks go first, then oldest", [x["issue"] for x in L.pending(r)] == [10, 14, 12], L.pending(r))
check("the request queues the task for the groomer's next run", "10" in G._read(r / G.STATE, {}).get("queue", {}))
iss = {"body": BODY, "labels": []}
ok, why = L.verify(prop(), iss, "ordinary", r, NOW); check("a good repair passes", ok, why)
ok, why = L.verify(prop(new=BODY.replace("shown in shekels", "shown")), iss, "ordinary", r, NOW); check("a repair that drops or weakens a point is refused", not ok and "lost" in why, why)
ok, why = L.verify({**prop(), "evidence": []}, iss, "ordinary", r, NOW); check("the reviewer's missed point must be quoted", not ok and "quoted" in why, why)
ok, why = L.verify(prop(text="something the reviewer never said"), iss, "ordinary", r, NOW); check("a quote that is not from the request is refused", not ok, why)
ok, why = L.verify(prop(place=""), iss, "ordinary", r, NOW); check("a point with no place is refused (no point left without a place)", not ok and "place" in why, why)
ok, why = L.verify(prop(place="- Live proof: not in the text"), iss, "ordinary", r, NOW); check("the place line must stand in the new text", not ok, why)
nt = BODY + "- [ ] the button stays pressed after a tap, proven by a phone screenshot on the preview\n"
ok, why = L.verify(prop(new=nt, place="- [ ] the button stays pressed after a tap, proven by a phone screenshot on the preview"), iss, "ordinary", r, NOW); check("a clarified bullet is a place", ok, why)
nt2 = BODY + "- New task: prove the pressed button on a phone\n"
ok, why = L.verify(prop(new=nt2, place="- New task: prove the pressed button on a phone"), iss, "ordinary", r, NOW); check("a named new task is a place", ok, why)
ok, why = L.verify(prop(n=99), iss, "ordinary", r, NOW); check("no request, no repair", not ok and "no repair request" in why, why)
for n in range(200, 208): L.mark_repaired(n, r, NOW)
ok, why = L.verify(prop(), iss, "ordinary", r, NOW); check("at most 8 a day", not ok and "cap" in why, why)
ok, why = L.verify(prop(), iss, "ordinary", r, NOW + 86400 * 2); check("the cap is per day", ok, why)
L.mark_repaired(10, r, NOW + 86400 * 2)
ok, why = L.verify(prop(), iss, "ordinary", r, NOW + 86400 * 2); check("once per task", not ok and "once" in why, why)
check("a repair never delays a fix round: rounds 1 and 2 are fix rounds whatever is pending", L.decide(1, r) == "fix" and L.decide(2, r) == "fix")
# the runner's step after fix round 2
r = fresh(); flags(repair="on")
a = L.after_two_rounds(20, [MISSED], ["spec_miss"], r, NOW)
check("after two rounds the text is repaired, no third round", a["action"] == "repair" and L.pending(r)[0]["issue"] == 20, a)
L.mark_repaired(20, r, NOW)
check("a second failure after the repair parks the task", L.after_two_rounds(20, [MISSED], runs=r, now=NOW)["action"] == "park")
flags(repair="shadow"); r = fresh()
check("shadow: requested and logged, nothing applied", L.after_two_rounds(21, [MISSED], runs=r, now=NOW)["action"] == "none" and L.pending(r))
flags(repair="on")

# the apply: ordinary, owner (his words stay), the labels come back, once per task
gh = FakeGH([issue(10, body=BODY, labels=("blocked", "needs-orchestrator", "pack", "P2")), issue(30, body=BODY, labels=("owner-order", "pack", "P2", "blocked"))])
r = K.setup(G, gh); L.IO["runs"] = str(r); L.request(10, [MISSED], ["spec_miss"], "red-after-2", r, NOW); L.request(30, [MISSED], [], "red-after-2", r, NOW)
ctx = G.world(NOW); ctx["fp_of"] = lambda n: ctx["fp"](ctx["issues"][n])
p10 = {**prop(10), "group": "ordinary", "fp": ctx["fp_of"](10), "rule": None, "reason": "r"}
res = GA.apply(p10, ctx, "run1", NOW, r, gh=gh)
check("REPAIR is applied: body, labels back to ready, one comment", res.get("ok") and gh.issues[10]["body"] == GOOD and "ready-for-agent" in gh.issues[10]["labels"] and "blocked" not in gh.issues[10]["labels"], (res, gh.issues[10]["labels"]))
check("it is counted and logged with an undo", L.was_repaired(10, r) and L.repairs_today(r, NOW) == 1 and any(e["issue"] == 10 for e in __import__("hygiene_log").read(0, Path(r) / "groom_log.jsonl")))
p30 = {**prop(30), "group": "owner", "fp": ctx["fp_of"](30), "rule": None, "reason": "r"}
res = GA.apply(p30, ctx, "run1", NOW, r, gh=gh)
check("the owner's words stay in full under their heading", res.get("ok") and G.points and "## Owner's words" in gh.issues[30]["body"] and BODY in gh.issues[30]["body"].split("## Owner's words")[1], gh.issues[30]["body"][-200:])
check("the groomer's menu knows REPAIR and its evidence type", "REPAIR" in G.ACTIONS and "review" in G.EVIDENCE_TYPES)
parsed = G.parse_decisions(json.dumps({**prop(10), "action": "REPAIR"}), {10})
check("a REPAIR line parses with its place", parsed and parsed[0]["place"] == PLACE and parsed[0]["evidence"][0]["type"] == "review", parsed)

# ---------- 4B: split tests
check("odd issue numbers are treated, even ones are the control", L.half(11) == "treated" and L.half(12) == "control")
flags(done_lines="split")
check("done lines: odd get them, even do not", HH.done_active(11) and not HH.done_active(12) and "Done line" in HH.prompt_lines(11) and "Done line" not in HH.prompt_lines(12) and "Done line" in HH.review_lines(11) and "Done line" not in HH.review_lines(12))
flags(repair="split"); r = fresh()
check("text repair of a flagged ordinary task: odd runs, even is logged only", L.text_repair_allowed(11, "ordinary", "REWRITE", True, r)[0] and not L.text_repair_allowed(12, "ordinary", "REWRITE", True, r)[0])
check("an unflagged task, the owner's task and a careful task are not part of the test", all(L.text_repair_allowed(12, g, "REWRITE", f, r)[0] for g, f in (("ordinary", False), ("owner", True), ("careful", True))))

def evs(n, start, first_fix, extra_fix=0, t=NOW):
    out = [{"issue": n, "event": "start", "ts": t}, {"issue": n, "event": "review_fix" if first_fix else "review_pass", "ts": t + 10}]
    return out + [{"issue": n, "event": "review_fix", "ts": t + 20 + k} for k in range(extra_fix)]
def fixture(treated_fix, control_fix, per_half=120):
    ev, fl = [], set()
    for k in range(per_half):
        a, b = 1001 + 2 * k, 1000 + 2 * k          # odd = treated, even = control
        ev += evs(a, 1, k < treated_fix, 1 if k < treated_fix // 2 else 0) + evs(b, 1, k < control_fix, 1 if k < control_fix // 2 else 0); fl |= {a, b}
    return ev, fl
ev, fl = fixture(60, 60, 40)
s = L.split_stats(ev, fl, NOW - 10, NOW + 3600)
check("both halves' first-review fix rate and the 2+ fix share are counted", s["treated"]["started"] == 40 and abs(s["treated"]["first_fix"] - 1.5) < 2 and s["treated"]["two_fix"] is not None, s)
ev, fl = fixture(40, 40, 40)
s = L.split_stats(ev, fl, NOW - 10, NOW + 3600)
check("first-review fix rate of a half", s["treated"]["first_fix"] == 1.0 and s["control"]["first_fix"] == 1.0, s)
ev, fl = fixture(15, 30, 40)         # treated 37.5 percent, control 75 percent
s = L.split_stats(ev, fl, NOW - 10, NOW + 3600)
check("fixture: treated 37.5 vs control 75 percent", abs(s["treated"]["first_fix"] - 0.375) < 1e-9 and abs(s["control"]["first_fix"] - 0.75) < 1e-9, s)
D = 86400
check("the gate waits: under 14 days and under 120 flagged tasks per half", L.gate_verdict(s, NOW, NOW + 5 * D) == "running")
check("the gate: after 14 days, a gap of 25 percent or more keeps the repair for all", L.gate_verdict(s, NOW, NOW + 14 * D) == "all")
ev, fl = fixture(24, 30, 40)         # 60 vs 75 percent = exactly 20 percent lower: not enough
s2 = L.split_stats(ev, fl, NOW - 10, NOW + 3600)
check("a gap under 25 percent keeps it for owner orders and size splits only", L.gate_verdict(s2, NOW, NOW + 14 * D) == "narrow")
ev, fl = fixture(30, 40, 120)        # 120 flagged per half: decides before 14 days
s3 = L.split_stats(ev, fl, NOW - 10, NOW + 3600)
check("120 started flagged tasks per half decide before 14 days", L.gate_verdict(s3, NOW, NOW + 2 * D) == "all", s3)
ev, fl = fixture(40, 30, 40)         # treated worse
check("treated worse than control = narrow", L.gate_verdict(L.split_stats(ev, fl, NOW - 10, NOW + 3600), NOW, NOW + 15 * D) == "narrow")
check("no data = narrow, never 'all'", L.gate_verdict({"treated": {}, "control": {}}, NOW, NOW + 15 * D) == "narrow")
# tick decides once and the verdict steers the groomer's text repair
r = fresh(); flags(repair="split")
ev, fl = fixture(15, 30, 40)
check("gate_tick starts the clock and waits", L.gate_tick(NOW, r, ev, fl) == "running" and L.gate(r) == "running")
check("gate_tick decides after 14 days and stores it", L.gate_tick(NOW + 15 * D, r, ev, fl) == "all" and L.gate(r) == "all" and (r / L.GATE).exists())
check("verdict all: the text repair of flagged tasks runs for everyone", all(L.text_repair_allowed(n, "ordinary", "REWRITE", True, r)[0] for n in (11, 12)))
r = fresh(); flags(repair="split"); ev, fl = fixture(24, 30, 40); L.gate_tick(NOW, r, ev, fl); L.gate_tick(NOW + 15 * D, r, ev, fl)
check("verdict narrow: only size splits (SPLIT) of flagged ordinary tasks, the nightly line says so",
      L.gate(r) == "narrow" and not L.text_repair_allowed(11, "ordinary", "REWRITE", True, r)[0] and L.text_repair_allowed(11, "ordinary", "SPLIT", True, r)[0]
      and "owner orders and size splits only" in L.note_split(NOW + 15 * D, r, ev, fl), L.note_split(NOW + 15 * D, r, ev, fl))
line = L.note_split(NOW + 3600, r, *fixture(15, 30, 40))
check("the HYGIENE line prints both halves' first-review fix rate and 2+ fix share", "odd (treated)" in line and "even (control)" in line and "first-review fix" in line and "2+ fix verdicts" in line, line)

# ---------- 4C: learning
r = fresh(); flags(learning="on")
cases_ev = []
for n, nfix, tok in ((501, 2, 900), (502, 3, 5000), (503, 1, 100)):
    cases_ev += [{"issue": n, "event": "start", "ts": NOW, "input": tok}] + [{"issue": n, "event": "review_fix", "ts": NOW + k, "tags": ["spec_miss"] if n == 502 else []} for k in range(nfix)] + [{"issue": n, "event": "merged", "ts": NOW + 50}]
cases_ev += [{"issue": 504, "event": "start", "ts": NOW + k} for k in range(10)]
check("a loop case is 2 or more fix verdicts, or 10 or more runs; one fix verdict is none", sorted(L.loop_cases(cases_ev, NOW)) == [501, 502, 504], sorted(L.loop_cases(cases_ev, NOW)))
check("the cases are marked once, after the merge", L.mark_cases(r, cases_ev, NOW) == [501, 502, 504] and L.mark_cases(r, cases_ev, NOW) == [])
check("the costliest case is asked first", [x["issue"] for x in L.uncaused(r)][0] == 502)
req = L.cause_request(r, NOW)
check("the groomer's daily read gets the fixed cause list and the waiting cases", all(c in req for c in L.CAUSES) and "#502" in req and "#504" in req, req)
out = "\n".join(json.dumps(d) for d in (
    {"action": "CAUSE", "issue": 502, "cause": "unclear Acceptance", "why": "point 2 had no test"},
    {"action": "CAUSE", "issue": 501, "cause": "made up cause", "why": "x"},
    {"action": "CAUSE", "issue": 999, "cause": "too big", "why": "not a case"},
    {"action": "CAUSE", "issue": 504, "cause": "waits counted", "why": "ten starts were lane waits"}))
check("only valid cause lines count: the list is fixed, the case must be marked", L.take_causes(out, r, NOW) == 2 and L.cause_counts(r, NOW) == {"unclear Acceptance": 1, "waits counted": 1}, L.cause_counts(r, NOW))
check("a case gets one line only", L.take_causes(out, r, NOW) == 0)
# at most 10 a day
r2 = fresh(); big = [{"issue": 600 + i, "event": "review_fix", "ts": NOW + i} for i in range(15) for _ in range(2)]
L.mark_cases(r2, big, NOW); lines = "\n".join(json.dumps({"action": "CAUSE", "issue": 600 + i, "cause": "too big", "why": "w"}) for i in range(15))
check("at most 10 cause lines a day", L.take_causes(lines, r2, NOW) == 10 and L.cause_request(r2, NOW) == "")
# lessons: in at 3 hits in 7 days, out after 14 quiet days, at most 20 lines
r3 = fresh()
for k in range(2): L._append(r3 / L.CAUSELOG, {"ts": NOW + k, "issue": 700 + k, "cause": "too big", "why": "x"})
check("2 hits are no lesson", L.update_lessons(r3, NOW + 10) == [])
L._append(r3 / L.CAUSELOG, {"ts": NOW + 5, "issue": 702, "cause": "too big", "why": "x"})
ls = L.update_lessons(r3, NOW + 10)
check("a lesson enters at 3 hits in 7 days and is written to the lessons file the groomer reads", len(ls) == 1 and "too big" in ls[0] and "too big" in (r3 / L.LESSONS_MD).read_text(encoding="utf-8"), ls)
check("it stays 14 days with no hit", len(L.update_lessons(r3, NOW + 10 + 13 * D)) == 1)
check("it leaves after 14 days with no hit", L.update_lessons(r3, NOW + 30 * D) == [] and (r3 / L.LESSONS_MD).read_text(encoding="utf-8") == "")
r4 = fresh()
for c in L.CAUSES:
    for k in range(3): L._append(r4 / L.CAUSELOG, {"ts": NOW + k, "issue": hash(c) % 9999 + k, "cause": c, "why": "x"})
check("the lessons file holds at most 20 lines ('other' is never a lesson)", 0 < len(L.update_lessons(r4, NOW + 10)) <= L.LESSON_MAX and "other" not in (r4 / L.LESSONS_MD).read_text(encoding="utf-8").split(":")[0])
# retro section and creator columns
sec = L.retro_section(r, NOW + 100)
check("the retro section is text for the standing issue's comment, never a new issue", sec.startswith("\n\n### Fix-loop causes") and "unclear Acceptance" in sec)
import nightly
check("the nightly retro comment carries the section (one comment on the one standing issue)", "retro_section" in Path(nightly.__file__).read_text(encoding="utf-8"))
note = L.creator_note({"groomer": {"filed": 10, "score": 40, "no_change": 4}, "owner": {"filed": 3, "score": 90, "no_change": 0}}, r, NOW)
check("the creator score shows loop cases and no-change closes and scores creator:groomer", "groomer: loop cases" in note and "under 60 percent" in note and L.splits_off(r), note)
L.creator_note({"groomer": {"filed": 10, "score": 80, "no_change": 1}}, r, NOW)
check("above 60 percent its splits stay on", not L.splits_off(r))
check("the groomer drops a SPLIT while creator:groomer is low", L.groomer_low({"groomer": {"filed": 10, "score": 40}}) and not L.groomer_low({"groomer": {"filed": 3, "score": 10}}))
# no loop line in 3 days while cases exist: one alarm
r5 = fresh(); alarms = []
L.mark_cases(r5, [{"issue": 800, "event": "review_fix", "ts": NOW}, {"issue": 800, "event": "review_fix", "ts": NOW + 1}], NOW)
L.tick(NOW + 2 * D, r5, lambda s, t: alarms.append(s)); check("no alarm before 3 days", not alarms)
L.tick(NOW + 4 * D, r5, lambda s, t: alarms.append(s)); L.tick(NOW + 4 * D + 60, r5, lambda s, t: alarms.append(s))
check("one alarm when loop cases wait over 3 days with no cause line", alarms == ["loops-no-cause"], alarms)
check("the nightly line shows the causes", "loop causes" in L.note(NOW + 100, r))


# ---------- owner decisions of 16 Dec: rule 31 (Sonnet fails twice -> Opus) and rule 11 (3 failed attempts -> stop and decide)
flags(owner_rules="on", groom="on")
def fails_ev(n, k, model="sonnet"): return [{"issue": n, "event": "start", "ts": NOW + 10 * i, "model": model} for i in range(k + 1)] + [{"issue": n, "event": "blocked", "ts": NOW + 10 * i + 5} for i in range(k)]
check("failed worker attempts are counted from the factory log", L.failed_attempts(fails_ev(40, 2), 40) == 2 and L.failed_attempts(fails_ev(40, 2), 41) == 0)
check("rule 31: after 2 Sonnet failures the task moves up to Opus", L.rung_after_failures(40, ("sonnet", "medium"), fails_ev(40, 2)) == ("opus", "medium"))
check("rule 31: one Sonnet failure keeps Sonnet", L.rung_after_failures(40, ("sonnet", "high"), fails_ev(40, 1)) == ("sonnet", "high"))
check("rule 31: an Opus or Fable worker is never lowered or changed", L.rung_after_failures(40, ("opus", "high"), fails_ev(40, 4)) == ("opus", "high") and L.rung_after_failures(40, ("claude-fable-5-2", "high"), fails_ev(40, 4))[0] == "claude-fable-5-2")
check("rule 11: a third failed attempt stops the retries; the task is handed to a decision", not L.retry_stopped(40, fails_ev(40, 2)) and L.retry_stopped(40, fails_ev(40, 3)))
check("rule 11: the decision line names drop, simplify or split", all(w in L.decide_line(40, fails_ev(40, 3)) for w in ("drop", "simplify", "split")))
flags(groom="off")
check("rule 11: with groom off the pick is never refused (its decide step cannot run)", not L.retry_stopped(40, fails_ev(40, 3)))
flags(groom="shadow")
check("rule 11: groom shadow does not refuse (the groomer applies nothing, nobody could decide)", not L.retry_stopped(40, fails_ev(40, 3)))
flags(groom="on")
def blk(n, why, ts): return {"issue": n, "event": "blocked", "ts": ts, "why": why}
nonw = [blk(7, "runner error OSError", 1), blk(7, "resolve gave up", 2), blk(7, "tester (L2): x", 3)]
check("rule 11: runner error, resolve and tester blocks do not count", L.failed_attempts(nonw, 7) == 0 and not L.retry_stopped(7, nonw + nonw))
check("rule 31: runner errors do not move a Sonnet task to Opus", L.rung_after_failures(7, ("sonnet", "medium"), nonw + nonw) == ("sonnet", "medium"))
wk = [blk(7, "stuck", 1), blk(7, "red after the Opus round", 2), blk(7, "worker stalled", 3)]
check("rule 11: three worker blocks still stop the task", L.retry_stopped(7, wk))
check("a groomer REWRITE restarts the count: a new pick is allowed", not L.retry_stopped(7, wk + [{"issue": 7, "event": "groomed", "ts": 4}]) and L.failed_attempts(wk + [{"issue": 7, "event": "groomed", "ts": 4}, blk(7, "stuck", 5)], 7) == 1)
check("an unblock restarts the count", L.failed_attempts(wk + [{"issue": 7, "event": "unblocked", "ts": 4}], 7) == 0)
r7 = fresh(); L.queue_stopped(r7, wk, NOW); L.mark_decided(7, r7, NOW + 5)
check("a groomer decision clears stopped_queued, writes the reset event, and the task can be queued again", 7 not in (L._read(r7 / L.STATE, {}).get("stopped_queued") or []) and any(e.get("event") == "groomed" for e in L._jsonl(r7 / "stats.jsonl")))
ev7 = wk + [{"issue": 7, "event": "groomed", "ts": 4}] + [blk(7, "stuck", 5), blk(7, "stuck", 6), blk(7, "stuck", 7)]
check("after the reset, three new worker blocks queue it for the groomer again", L.queue_stopped(r7, ev7, NOW + 10) == [7])
flags(groom="on")
check("rule 31: keeps the higher effort", L.rung_after_failures(40, ("sonnet", "high"), fails_ev(40, 2)) == ("opus", "high"))
import runner as _R
_ev0 = L._events_cached; L._events_cached = lambda: fails_ev(40, 3)
check("rule 11 has its own refusal reason", "rule 11" in _R._refuse_why({"number": 40, "labels": []}, lambda n: False, None, {}))
L._events_cached = _ev0

# ---------- after a REPAIR: exactly ONE more fix round, then a park that counts as ONE blocked event for rules 11/31 (review of #4521)
rp = fresh(); flags(repair="on", groom="on", owner_rules="on")
check("before a REPAIR a run gets today's fix rounds", L.fix_rounds(50, _R.FIX_ROUNDS, rp) == _R.FIX_ROUNDS)
L.request(50, [MISSED], runs=rp, now=NOW); L.mark_repaired(50, rp, NOW)
check("after a REPAIR the run gets exactly one more fix round", L.fix_rounds(50, _R.FIX_ROUNDS, rp) == 1)
def sim_run(n, runs):
    """The runner's review loop (process_locked) with a reviewer that stays RED: -> (fix rounds given, final step)."""
    rounds, rnd, given = L.fix_rounds(n, _R.FIX_ROUNDS, runs), 0, 0
    while rnd < rounds + 1:
        rnd += 1
        if rnd == rounds + 1: return given, L.after_two_rounds(n, ["still red"], runs=runs, now=NOW)["action"]
        given += 1
    return given, "none"
check("a repaired task still RED after its one fix round parks (no second round)", sim_run(50, rp) == (1, "park"), sim_run(50, rp))
check("a task never repaired gets both fix rounds, then a REPAIR request", sim_run(52, rp) == (_R.FIX_ROUNDS, "repair"), sim_run(52, rp))
_src = (HERE / "runner.py").read_text(encoding="utf-8")
check("the runner's review loop uses loops.fix_rounds for its bound and its last round", '__import__("loops").fix_rounds(n, FIX_ROUNDS, RUNS)' in _src and "while rnd < _rounds + 1:" in _src and "if rnd == _rounds + 1 and not bounced:" in _src)
flags(repair="off")
check("repair off: a repaired task gets today's rounds", L.fix_rounds(50, _R.FIX_ROUNDS, rp) == _R.FIX_ROUNDS)
flags(repair="on")
_got = []; _stat0, _cap0, _da0 = _R.stat, _R.run_cap.on_cap, _R.disable_auto
_R.stat = lambda n, lane, ev, **kw: _got.append(ev); _R.run_cap.on_cap = lambda n, why, **kw: "parked"; _R.disable_auto = lambda *a, **k: None
try:
    _R.severity_park(50, 9, "the task failed again after its text was repaired")
    _why = _R.block_reason("REPAIR did not help on PR #9: the task failed again after its text was repaired", "")     # the Blocked handler's one stat
    _R.stat(50, "core", "blocked", why=_why)
finally: _R.stat, _R.run_cap.on_cap, _R.disable_auto = _stat0, _cap0, _da0
check("a REPAIR park writes exactly ONE blocked stat (severity_park writes none, the Blocked handler one)", _got.count("blocked") == 1, _got)
_pk = [{"issue": 50, "event": "groomed", "ts": 1}, blk(50, _why, 2)]
check("one REPAIR park raises the failed-attempt count of rules 11/31 by exactly 1", L.failed_attempts(_pk, 50) == 1, L.failed_attempts(_pk, 50))
flags(owner_rules="off")
check("owner-rules off: nothing changes", L.rung_after_failures(40, ("sonnet", "medium"), fails_ev(40, 5)) == ("sonnet", "medium") and not L.retry_stopped(40, fails_ev(40, 5)))
flags(owner_rules="on")
r6 = fresh(); L.queue_stopped(r6, fails_ev(41, 3) + fails_ev(42, 1), NOW)
check("rule 11: the stopped task is queued for the groomer once; it sees the decision line", list(G._read(r6 / G.STATE, {}).get("queue", {})) == ["41"] and all(w in L.stopped_packet([41], r6, fails_ev(41, 3)) for w in ("drop", "simplify", "split")))

# ---------- the cause lines come out of the groom run's own output (no extra run)
gh = FakeGH([issue(1)]); flags(groom="on", learning="on", repair="on")
seen = []
r = K.setup(G, gh, propose=lambda t: (seen.append(t) or True, json.dumps({"action": "CAUSE", "issue": 501, "cause": "too big", "why": "w"}), 100)); L.IO["runs"] = str(r)
L.mark_cases(r, cases_ev, NOW)
rec = G.run("nightly", NOW, r)
check("the groom's daily read carries the loop cases and records the cause line in the same run", seen and "LOOP CASES" in seen[0] and rec.get("causes") == 1 and L.cause_counts(r, NOW) == {"too big": 1}, (rec, seen[:1]))

if fails:
    print("FAIL:\n- " + "\n- ".join(fails)); sys.exit(1)
print("ok test_loops")

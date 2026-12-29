"""#3675 review severity part 2: one 1-5 rubric for reviewer and approver (levels 3-5 never cause a REJECT or a fix round), the security exception with a second
reviewer run, one deduped follow-up per PR (never spawning another, over 20 open levels 4-5 only logged on the PR), the frozen scope from round 2 and the
fingerprinted repeat findings with a binding tie-breaker.
Run: python3 tools/runner/test_severity.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-severity-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import severity as S, approver, remote, rereview

fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

F = S.parse_findings

# ---------- 2. one machine-read rubric
c = ("review text\nFINDING: 1 @a.py:10 wrong total for the kid\nFINDING: 3 [code] @b.py:5 name is unclear\n- FINDING: 5 typo in comment\nFINDING: 9 bad level\n")
fs = F(c)
check([f["level"] for f in fs] == [1, 3, 5], f"parse: levels {[f['level'] for f in fs]} (a level 9 line is no finding)")
check(fs[0]["where"] == "a.py:10" and fs[0]["kind"] == "code" and fs[2]["where"] == "", "parse: where / default kind")
check(S.LEVELS == {1: "must-fix", 2: "high", 3: "medium", 4: "low", 5: "cosmetic"} and S.BLOCKING == (1, 2), "rubric levels 1 must-fix .. 5 cosmetic, only 1-2 block")

import runner as R
for name, p in (("review_prompt", R.review_prompt(7, 3)), ("remote_review_prompt", R.remote_review_prompt(7, 3)), ("approver", approver.prompt(7, 3, "a" * 40, "o/r", "b" * 16))):
    check("FINDING:" in p and "1 = must-fix" in p and "never block" in p, f"{name}: the prompt carries the one rubric text")

# levels 3-5 never cause a REJECT / FIX round (reviewer): a FIX whose findings are all 3-5 becomes PASS-NOTES
body = "x\nFINDING: 3 @a.py:1 medium thing\nFINDING: 4 low thing\nFINDING: 5 cosmetic thing\nVERDICT: FIX many nits here"
out = S.normalize_verdict("VERDICT: FIX many nits here", body)
check(out.startswith("VERDICT: PASS-NOTES ") and "medium thing" in out, f"3-5 only: FIX -> PASS-NOTES, got {out!r}")
check(R.parse_verdict(out)[0] == "notes", "the normalised line is a merge verdict (notes)")
check(S.normalize_verdict("VERDICT: FIX", "FINDING: 5 x\nVERDICT: FIX") == "VERDICT: PASS-NOTES [5] x", "bare FIX with a cosmetic finding -> notes")
bl = "FINDING: 2 @a.py:3 data lost on save\nFINDING: 4 naming\nVERDICT: PASS"
out = S.normalize_verdict("VERDICT: PASS", bl)
check(out.startswith("VERDICT: FIX ") and "data lost on save" in out and "naming" not in out, f"a level 2 blocks even if the line said PASS, only the blocker is a point: {out!r}")
check(S.normalize_verdict("VERDICT: FIX old style", "no findings here\nVERDICT: FIX old style") == "VERDICT: FIX old style", "a comment with no FINDING line is untouched")
check(S.normalize_verdict("VERDICT: PURPLE ask merge-safe", "FINDING: 1 x\n") == "VERDICT: PURPLE ask merge-safe", "PURPLE is never rewritten")
# the one place every verdict read goes through
cm = "FINDING: 4 low\nVERDICT: FIX nits"
check(remote.verdict_from([cm])[0].startswith("VERDICT: PASS-NOTES"), "remote.verdict_from normalises (resume / merge gates never see a FIX for 3-5)")
check(remote.verdict_from(["VERDICT: FIX a real point here ok"])[0] == "VERDICT: FIX a real point here ok", "verdict_from: old comments unchanged")

# approver: only Acceptance / tests / blockers; a new finding only at level 1 with evidence; 2-5 never reject
def ap(b): return S.approver_decision(b)[0]
check(ap("CHECKS: acceptance=ok tests=ok blockers=ok\nOWNER-ONLY: no") == "approve", "approver all ok -> approve")
check(ap("CHECKS: acceptance=ok tests=ok blockers=ok\nFINDING: 2 @a.py:1 high thing evidence: x\nFINDING: 3 y\nFINDING: 5 z\nOWNER-ONLY: no") == "approve", "approver: new 2-5 findings never reject")
check(ap("CHECKS: acceptance=ok tests=ok blockers=ok\nFINDING: 1 @a.py:1 no proof\nOWNER-ONLY: no") == "approve", "approver: a level 1 without evidence never rejects")
check(ap("CHECKS: acceptance=ok tests=ok blockers=ok\nFINDING: 1 @a.py:1 crash evidence: run x -> traceback") == "reject", "approver: a new level 1 WITH evidence rejects")
check(ap("CHECKS: acceptance=no tests=ok blockers=ok") == "reject" and ap("CHECKS: acceptance=ok tests=no blockers=ok") == "reject" and ap("CHECKS: acceptance=ok tests=ok blockers=no") == "reject", "approver: each of the three checks rejects")
check(ap("looks unsafe to me") == "reject", "an old-style reject text (no CHECKS / FINDING) stays a reject")
# the real approval gate reads it
H, CODE = "a" * 40, "b" * 16
def cmt(body): return [{"body": f"{body}\napprover PR #5 head {H} REJECT {CODE}"}]
check(approver.approval_state(5, H, cmt("CHECKS: acceptance=ok tests=ok blockers=ok\nOWNER-ONLY: no\nFINDING: 3 style nit"), CODE) == "approved", "approval_state: a REJECT line whose checks are all ok and only 3-5 findings is no reject")
check(approver.approval_state(5, H, cmt("CHECKS: acceptance=no tests=ok blockers=ok"), CODE) == "rejected", "approval_state: a failed check still rejects")
check(approver.approval_state(5, H, cmt("no good"), CODE) == "rejected", "approval_state: old-style reject stays")
# #5927: an approver-first kind (its rule says "if unsure, REJECT"): a REJECT with every check ok stands; an ordinary PR keeps the #3675 rule
UNSURE = "I am not sure.\nCHECKS: acceptance=ok tests=ok blockers=ok\nOWNER-ONLY: no"
for kinds, want in ((["merge-system"], "rejected"), (["privacy", "merge-system"], "rejected"), ([], "approved")):
    c5 = approver.new_code(kinds)
    check(bool(__import__("re").fullmatch(r"[0-9a-f]{16}", c5)), f"code shape {c5}")
    got = approver.approval_state(5, H, [{"body": f"{UNSURE}\napprover PR #5 head {H} REJECT {c5}"}], c5)
    check(got == want, f"#5927 {kinds or 'ordinary'}: unsure REJECT -> {want}, got {got}")
    check(approver.approval_state(5, H, [{"body": f"{UNSURE}\napprover PR #5 head {H} APPROVE {c5}"}], c5) == "approved", f"#5927 {kinds}: an APPROVE is an APPROVE")
check("REJECT stands" in approver.prompt(7, 3, H, "o/r", CODE, kind=["merge-system"]) and "REJECT stands" not in approver.prompt(7, 3, H, "o/r", CODE), "#5927: the kind prompt says so, the ordinary one does not")
# #4130: a REJECT is overruled only with a clear `OWNER-ONLY: no` (fail-closed); the three real rejections are replayed in test_owner_only_reject.py
OKC = "CHECKS: acceptance=ok tests=ok blockers=ok"
check(ap(OKC) == "reject", "#4130: all checks ok but NO `OWNER-ONLY:` line = the rejection stands (fail-closed)")
for v in ("yes", "maybe", "", "no, but", "YES"):
    check(ap(OKC + f"\nOWNER-ONLY: {v}") == "reject", f"#4130: `OWNER-ONLY: {v}` = the rejection stands")
check(ap(OKC + "\nOWNER-ONLY: no\nOWNER-ONLY: yes") == "reject", "#4130: two contradicting flag lines = the rejection stands")
check(ap(OKC + "\nOWNER-ONLY: no") == "approve" and ap(OKC + "\n**OWNER-ONLY: No**") == "approve", "#4130: a single clear `no` lets the #3675 rubric decide")
for t in ("Only the owner can approve a change to the approval rules.", "I am not allowed to approve changes to permissions.", "This is not the approver's decision (keys).",
          "The approver may never approve that.", "A change like this must never approve itself.", "השינוי הזה נוגע בכללי האישור ורק הבעלים יכול להחליט עליו",
          "החלטה כזו צריכה להיות שלך ולא של בודק אוטומטי"):
    check(ap(t + "\n" + OKC + "\nOWNER-ONLY: no") == "reject", f"#4130: second net: a `no` that contradicts the words still rejects: {t[:40]}")
check(ap("The owner will like this change.\n" + OKC + "\nOWNER-ONLY: no") == "approve", "#4130: the word owner alone is no hit")
check(approver.approval_state(5, H, cmt(OKC + "\nOWNER-ONLY: yes"), CODE) == "rejected", "#4130: approval_state: `OWNER-ONLY: yes` = rejected = owner card")

# ---------- 4. security exception: blocks without a test with a concrete path; a second reviewer confirms or downgrades in one run
sec = "FINDING: 1 [security] @api/x.js:40 token in the log input: any request effect: the key is written to the public log"
sf = F(sec)[0]
check(S.concrete_path(sf) and S.security_exception(sf), "security finding with file:line + input + effect = concrete path")
check([f["fp"] for f in S.blockers([sf])] == [sf["fp"]], "a concrete security finding blocks without a test")
vague = F("FINDING: 2 [secrets] looks like a secret might leak")[0]
check(S.effective(vague)["level"] == 3 and not S.blockers([vague]), "a vague security finding with no test counts as level 3 and does not block")
check(S.blockers([F("FINDING: 2 [data-loss] @a.py:3 drops rows test: tests/test_x.py::test_drop")[0]]) != [], "a vague one WITH a failing test still blocks")
check(S.needs_second([sf, F("FINDING: 2 @a.py:1 plain")[0]]) == [S.effective(sf)], "only the security-exception blockers go to the second reviewer")
check(S.needs_second([F("FINDING: 2 @a.py:1 plain")[0]]) == [], "no security blocker: no second run")
p2 = S.second_prompt(5, "o/r", [sf])
check(sf["fp"] in p2 and "CONFIRM" in p2 and "DOWNGRADE" in p2 and "ONE line per finding" in p2, "the second reviewer prompt asks for confirm / downgrade of each, in one run")
sec_map = S.parse_second(f"SECOND: CONFIRM fp:{sf['fp']}\nreason")
check(S.blockers([sf], sec_map) != [], "second reviewer CONFIRM: still blocks")
check(S.blockers([sf], S.parse_second(f"SECOND: DOWNGRADE fp:{sf['fp']} 4")) == [], "second reviewer DOWNGRADE: no longer blocks")
check(S.blockers([sf], S.parse_second("nothing useful")) != [], "an answer that does not mention it keeps the block (safe side)")
check(S.normalize_verdict("VERDICT: FIX x", sec + "\nVERDICT: FIX x", S.parse_second(f"SECOND: DOWNGRADE fp:{sf['fp']} 3")).startswith("VERDICT: PASS-NOTES"), "downgraded security finding: the verdict becomes PASS-NOTES")

# ---------- 6. levels 3-5 never get their own round
mix = F("FINDING: 1 @a.py:1 broken\nFINDING: 3 @a.py:2 medium A\nFINDING: 4 @a.py:3 low\nFINDING: 5 @a.py:4 cosmetic")
rp = S.round_plan(mix)
check([f["level"] for f in rp["fix"]] == [1, 3], f"a level 1 fix round also takes the untried level 3, got {[f['level'] for f in rp['fix']]}")
check(sorted(f["level"] for f in rp["followup"]) == [4, 5], "level 4-5 go straight to the follow-up")
rp2 = S.round_plan(mix, rp["attempted"])
check([f["level"] for f in rp2["fix"]] == [1] and 3 in [f["level"] for f in rp2["followup"]], "a level 3 is fixed at most once, then it goes to the follow-up")
only3 = S.round_plan(F("FINDING: 3 @a.py:2 medium A\nFINDING: 4 low"))
check(only3["fix"] == [] and len(only3["followup"]) == 2, "no blocker: level 3 gets no round of its own")

# ---------- 7. bounded follow-ups
lows = F("FINDING: 3 @a.py:2 medium A\nFINDING: 4 @a.py:3 low B\nFINDING: 5 @a.py:4 cosmetic C\nFINDING: 1 @a.py:1 blocker")
pl = S.plan_followup(9, lows, open_count=0)
check(pl["action"] == "create" and len(pl["issue_lines"]) == 3 and all("PR #9" in l for l in pl["issue_lines"]), "one follow-up issue per PR with levels 3-5 (the blocker is not in it)")
body_ = "\n".join(pl["issue_lines"])
check(S.plan_followup(9, lows, 0, existing_body=body_)["action"] == "none", "the same findings again: deduped, nothing new is filed")
more = lows + F("FINDING: 4 @c.py:1 low D")
pa = S.plan_followup(9, more, 0, existing_body=body_)
check(pa["action"] == "append" and len(pa["issue_lines"]) == 1, "a new finding is appended to the PR's one issue (never a second issue)")
check(S.plan_followup(9, lows + lows, 0)["issue_lines"].__len__() == 3, "duplicates inside one review are filed once")
check(S.followup_title("runner") == S.followup_title("runner") and "runner" in S.followup_title("runner") and S.followup_title("game") != S.followup_title("runner"), "one title per area (the dedupe key)")
check(S.is_followup_pr(S.followup_title("game")) and S.is_followup_pr("Follow-up from PR #4: x") and S.is_followup_pr("x", ["followup"]) and not S.is_followup_pr("Fix the map", ["core"]), "a follow-up is recognised by title or label")
pf = S.plan_followup(9, lows, 0, from_followup=True)
check(pf["action"] == "none" and pf["issue_lines"] == [] and len(pf["pr_log"]) == 3, "a follow-up never spawns another: its findings are only logged on its PR")
po = S.plan_followup(9, lows, open_count=20)
check(po["action"] == "none" and po["issue_lines"] == [] and len(po["pr_log"]) == 3, "20 open: no level is filed, all stay in the PR log (#4312)")
check(S.plan_followup(9, F("FINDING: 4 a\nFINDING: 5 b"), open_count=25)["action"] == "none", "over 20 open and only 4-5: nothing filed")
check(S.plan_followup(9, lows, open_count=19)["issue_lines"].__len__() == 3, "below the limit: 4-5 are filed")
cfg = (Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")
import re
check(re.search(r"^followup_limit\s*=\s*20\b", cfg, re.M), "config.toml: followup_limit = 20")
check(S.followup_refused(["followup"], {"lanes": 2}) == "" and S.followup_refused(["followup"], {"lanes": 2, "pace_far": True}) != "" and S.followup_refused(["followup"], {"budget_zero": True}) != ""
      and S.followup_refused(["followup"], {}) != "" and S.followup_refused(["core"], {"pace_far": True}) == "", "a follow-up runs only on a budget surplus (no pace brake, no budget zero, a fresh decision); other issues unaffected")

# ---------- 8. frozen scope + fingerprints
sc1 = S.review_scope(1, "", "h2", [])
sc2 = S.review_scope(2, "h1", "h2", ["fpA"])
check(sc1["full"] and not sc2["full"] and sc2["base"] == "h1" and sc2["blockers"] == ["fpA"], "round 1 = full; round 2 = the diff since the last review + the prior blockers")
check(S.review_scope(2, "", "h2", [])["full"], "no recorded reviewed head: a full review (stated)")
delta = S.changed_lines("+++ b/new.py\n@@ -1,2 +10,3 @@\n ctx\n+added\n+added2\n")
check(delta == {"new.py": {11, 12}}, f"changed_lines {delta}")
nf = F("FINDING: 2 @new.py:11 in the delta\nFINDING: 2 @old.py:5 on old code\nFINDING: 1 @old2.py:9 real crash evidence: run -> trace\nFINDING: 1 @old3.py:1 no proof\nFINDING: 3 @new.py:50 outside the changed lines")
keep, old = S.scope_filter(nf, delta, prior_fps=[])
check([f["where"] for f in keep] == ["new.py:11", "old2.py:9"], f"round 2 keeps only delta findings and a VERIFIED level 1, got {[f['where'] for f in keep]}")
check([f["where"] for f in old] == ["old.py:5", "old3.py:1", "new.py:50"] and all(f["level"] >= 3 for f in old), "findings on old code go to the follow-up (never a block)")
k2, o2 = S.scope_filter(F("FINDING: 2 @old.py:5 on old code"), delta, prior_fps=[nf[1]["fp"]])
check(len(k2) == 1 and not o2, "a prior blocker is always in scope")
check(S.scope_filter(nf, delta, [], full=True) == (nf, []), "a full review keeps everything")
a1 = F("FINDING: 2 @x.py:10 the total is wrong")[0]["fp"]; a2 = F("FINDING: 2 @x.py:44 The total is wrong!")[0]["fp"]; a3 = F("FINDING: 2 @y.py:44 the total is wrong")[0]["fp"]
check(a1 == a2 and a1 != a3, "the fingerprint ignores the line number, case and punctuation, not the file")
check(S.escalation([a1], []) == "none" and S.escalation([a1], [[a1]]) == "stronger" and S.escalation([a1], [[a1], [a1]]) == "tiebreak" and S.escalation([a1], [[a3]]) == "none", "same blocker back after 1 fix -> stronger; after 2 -> tie-break")
check(S.stronger_effort("high") == "xhigh" and S.stronger_effort("max") == "max", "stronger = one effort rung up")
check(S.parse_tiebreak("TIEBREAK: FIX rename the key in a.py") == ("fix", "rename the key in a.py") and S.parse_tiebreak("x\nTIEBREAK: ACCEPT fine")[0] == "accept"
      and S.parse_tiebreak("TIEBREAK: PARK needs a person")[0] == "park" and S.parse_tiebreak("no line")[0] == "park", "tie-break verdict: fix as told | accept | park (unreadable = park)")
tp = S.tiebreak_prompt(5, "o/r", "the total is wrong", "round 1 ... round 2 ...")
check("binding" in tp.lower() and "round 1" in tp, "the tie-breaker sees the full history")
st = S.load_state(77); st["rounds"].append([a1]); st["attempted"] = ["x"]; S.save_state(77, st)
check(S.load_state(77) == {"rounds": [[a1]], "attempted": ["x"]} and S.load_state(78) == {"rounds": [], "attempted": []}, "state per issue round trips; a missing file = empty")
check("review round 2" in rereview.RULES or "rubric" in rereview.RULES.lower(), "rereview.RULES points at the rubric (frozen scope)")


# ---------- the runner step end to end (severity_round with stub reviewers / poster)
posted, sides = [], []
def poster(n, pr, fs, ff): posted.append(([f["level"] for f in fs], ff))
def mk_side(answers):
    def side(tag, prompt): sides.append(tag); return answers.get(tag, "")
    return side
RD = Path(os.environ["RUNNER_RUNS"])
rv = "FINDING: 4 @a.py:3 low\nFINDING: 5 @a.py:4 cosmetic\nVERDICT: FIX nits nits nits"
r = R.severity_round(101, 5, 1, rv, "VERDICT: FIX nits nits nits", side=mk_side({}), poster=poster, state_runs=RD)
check(r["kind"] == "pass" and r["verdict"] == "VERDICT: PASS" and posted == [([4, 5], False)] and not sides, f"3-5 only: no fix round, no side run, one follow-up, got {r['verdict']!r} {posted}")
rv = "FINDING: 1 @a.py:1 crash on empty list\nFINDING: 3 @a.py:2 medium A\nFINDING: 4 @a.py:3 low\nVERDICT: FIX crash"
posted.clear()
r = R.severity_round(102, 5, 1, rv, "VERDICT: FIX crash on empty list ok", side=mk_side({}), poster=poster, state_runs=RD)
check(r["kind"] == "fix" and "crash on empty list" in r["text"] and "medium A" in r["text"] and "low" not in r["text"] and posted == [([4], False)], f"round: blocker + level 3 fixed, level 4 to the follow-up, got {r['verdict']!r} {posted}")
posted.clear()
r = R.severity_round(102, 5, 2, "FINDING: 3 @a.py:2 medium A\nVERDICT: PASS-NOTES x", "VERDICT: PASS-NOTES x", side=mk_side({}), poster=poster, state_runs=RD, last_head="h1", head="h2", delta_patch="+++ b/a.py\n@@ -1 +2,2 @@\n+x\n+y\n")
check(r["kind"] == "pass" and posted == [([3], False)], f"round 2: a level 3 already tried goes to the follow-up, got {posted}")
# security: one second-reviewer run
sec_rv = "FINDING: 1 [security] @api/x.js:40 token in the log input: any request effect: key goes to the public log\nVERDICT: FIX token"
fp = S.parse_findings(sec_rv)[0]["fp"]
sides.clear(); posted.clear()
r = R.severity_round(103, 5, 1, sec_rv, "VERDICT: FIX token in the log", side=mk_side({"second": f"SECOND: DOWNGRADE fp:{fp} 4\nVERDICT: PASS-NOTES downgraded"}), poster=poster, state_runs=RD)
check(sides == ["second"] and r["kind"] == "pass" and posted == [([4], False)] or posted == [], f"second reviewer downgrades in ONE run: {sides} {r['verdict']!r} {posted}")
sides.clear()
r = R.severity_round(104, 5, 1, sec_rv, "VERDICT: FIX token in the log", side=mk_side({"second": f"SECOND: CONFIRM fp:{fp}\nVERDICT: FIX x"}), poster=poster, state_runs=RD)
check(sides == ["second"] and r["kind"] == "fix" and "token in the log" in r["text"], "second reviewer confirms: the block stays")
sides.clear()
R.severity_round(105, 5, 1, "FINDING: 2 @a.py:1 plain bug\nVERDICT: FIX a plain bug here", "VERDICT: FIX a plain bug here", side=mk_side({}), poster=poster, state_runs=RD)
check(sides == [], "a non-security blocker never calls the second reviewer")
# repeat blocker: same one back after 1 fix -> stronger; after 2 -> binding tie-breaker
bug = "FINDING: 2 @a.py:%d the total is wrong\nVERDICT: FIX the total is wrong ok"
sides.clear()
r1 = R.severity_round(106, 5, 1, bug % 10, "VERDICT: FIX the total is wrong ok", side=mk_side({}), poster=poster, state_runs=RD)
r2 = R.severity_round(106, 5, 2, bug % 12, "VERDICT: FIX the total is wrong ok", side=mk_side({}), poster=poster, state_runs=RD)
check(not r1["stronger"] and r2["stronger"] and "Full history" in r2["rv"] and not sides, "same blocker back after 1 fix: stronger + full history, no tie-break yet")
r3 = R.severity_round(106, 5, 3, bug % 14, "VERDICT: FIX the total is wrong ok", side=mk_side({"tiebreak": "TIEBREAK: FIX use round() in a.py\nVERDICT: FIX x"}), poster=poster, state_runs=RD)
check(sides == ["tiebreak"] and r3["kind"] == "fix" and r3["text"] == "use round() in a.py" and "binding" in r3["rv"].lower(), f"after 2 fixes the tie-breaker's FIX is the binding order: {r3['verdict']!r}")
R.severity_round(107, 5, 1, bug % 1, "VERDICT: FIX the total is wrong ok", side=mk_side({}), poster=poster, state_runs=RD); R.severity_round(107, 5, 2, bug % 2, "VERDICT: FIX the total is wrong ok", side=mk_side({}), poster=poster, state_runs=RD)
r4 = R.severity_round(107, 5, 3, bug % 3, "VERDICT: FIX the total is wrong ok", side=mk_side({"tiebreak": "TIEBREAK: ACCEPT it is fine\nVERDICT: PASS-NOTES accepted"}), poster=poster, state_runs=RD)
check(r4["kind"] == "notes" and "decided: accept as it is" in r4["verdict"], f"tie-break ACCEPT merges with an owner notice, got {r4['verdict']!r}")
R.severity_round(108, 5, 1, bug % 1, "VERDICT: FIX the total is wrong ok", side=mk_side({}), poster=poster, state_runs=RD); R.severity_round(108, 5, 2, bug % 2, "VERDICT: FIX the total is wrong ok", side=mk_side({}), poster=poster, state_runs=RD)
r5 = R.severity_round(108, 5, 3, bug % 3, "VERDICT: FIX the total is wrong ok", side=mk_side({"tiebreak": "TIEBREAK: PARK a person must decide"}), poster=poster, state_runs=RD)
check(r5["park"] == "a person must decide" and r5["kind"] == "fix", "tie-break PARK parks the task")
# frozen scope: round 2 on old code is not a blocker
posted.clear()
r = R.severity_round(109, 5, 2, "FINDING: 2 @old.py:5 old thing\nVERDICT: FIX old thing here ok", "VERDICT: FIX old thing here ok", side=mk_side({}), poster=poster, state_runs=RD,
                     last_head="h1", head="h2", delta_patch="+++ b/new.py\n@@ -1 +1 @@\n+x\n")
check(r["kind"] == "pass" and posted == [([3], False)], f"round 2: a new blocker on old code goes to the follow-up, got {r['verdict']!r} {posted}")
# a follow-up PR never spawns another one
posted.clear()
R.severity_round(110, 6, 1, "FINDING: 4 a thing\nVERDICT: FIX x", "VERDICT: FIX x", poster=poster, title=S.followup_title("game"), state_runs=RD)
check(posted == [([4], True)], "the poster is told this is a follow-up PR")
# old comments pass through
old_c = "VERDICT: FIX a point that is long enough"
check(R.severity_round(111, 5, 1, old_c, old_c, state_runs=RD)["verdict"] == old_c, "no FINDING line: untouched")

# post_followup: stubbed gh -> one issue per PR, deduped, never spawning, over the limit only logged
calls, openrows = [], []
def fake_gh(*a, **k):
    if "--body-file" in a:       # #5340: read the body file, recorded as --body
        i = a.index("--body-file"); a = (*a[:i], "--body", open(a[i + 1], encoding="utf-8").read(), *a[i + 2:])
    calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps(openrows)
    return 0, "https://github.com/x/y/issues/9"
import json
R.gh = fake_gh
lows3 = S.parse_findings("FINDING: 3 @tools/runner/severity.py:2 medium A\nFINDING: 4 @tools/runner/severity.py:3 low B")
R.post_followup(7, 5, lows3)
creates = [c for c in calls if c[:2] == ("issue", "create")]
check(len(creates) == 1 and S.followup_title("runner") in creates[0] and "followup,P3,pack,model:sonnet,effort:medium,ready-for-agent,creator:followup" in creates[0] and "fp:" in creates[0][-1], f"one follow-up issue created: {creates}")
calls.clear(); openrows[:] = [{"number": 9, "title": S.followup_title("runner"), "body": creates[0][-1]}]
R.post_followup(7, 5, lows3)
check(not [c for c in calls if c[:2] in (("issue", "create"), ("issue", "edit"))], "the same findings again: nothing new")
calls.clear(); R.post_followup(7, 5, lows3 + S.parse_findings("FINDING: 5 @tools/runner/runner.py:1 cosmetic C"))
check([c[:3] for c in calls if c[:2] == ("issue", "edit")] == [("issue", "edit", "9")] and not [c for c in calls if c[:2] == ("issue", "create")], "a new finding is appended to the same issue")
calls.clear(); R.post_followup(7, 8, S.parse_findings("FINDING: 4 @tools/runner/nightly.py:3 other low"), from_followup=True)
check(not [c for c in calls if c[:2] in (("issue", "create"), ("issue", "edit"))] and [c for c in calls if c[:2] == ("pr", "comment")], "from a follow-up PR: only a PR comment")
calls.clear(); openrows[:] = [{"number": 100 + i, "title": f"t{i}", "body": ""} for i in range(20)]
R.post_followup(7, 6, S.parse_findings("FINDING: 4 @tools/runner/severity.py:3 low B\nFINDING: 3 @tools/runner/severity.py:2 medium A"))
check(not [c for c in calls if c[:2] in (("issue", "create"), ("issue", "edit"))] and [c for c in calls if c[:2] == ("pr", "comment")], "20 open: nothing filed at any level, all logged on the PR (#4312)")

# ---------- review round 1 fixes: cloud side runs post ONE comment, a tie-breaker PARK applies the run-cap park, the state lands in .runs/
post_cmd = "gh pr comment 5 --repo o/r --body-file <file>"
for nm, pl, pr_ in (("second", S.second_prompt(5, "o/r", [sf], post_cmd), S.second_prompt(5, "o/r", [sf])), ("tiebreak", S.tiebreak_prompt(5, "o/r", "x", "h", post_cmd), S.tiebreak_prompt(5, "o/r", "x", "h"))):
    check("post nothing" not in pl and S.post_how(post_cmd) in pl and "ONE comment" in pl, f"{nm}: a cloud run is told to post one PR comment, never 'post nothing'")
    check("post nothing" in pr_ and "gh pr comment" not in pr_, f"{nm}: a local run still posts nothing")
seen_post = []
def mk_post_side(ans):
    def side(tag, prompt): seen_post.append((tag, prompt)); return ans[tag]
    return side
R.severity_round(110, 5, 1, sec_rv, "VERDICT: FIX token in the log", side=mk_post_side({"second": f"SECOND: CONFIRM fp:{fp}\nVERDICT: FIX x"}), poster=poster, state_runs=RD, post=post_cmd)
check(seen_post and S.post_how(post_cmd) in seen_post[0][1] and "post nothing" not in seen_post[0][1], "severity_round hands the post command to the second reviewer prompt")

stages, comments_, flags = [], [], []
real_on_cap, real_cap_adapters, real_disable = R.run_cap.on_cap, R.cap_adapters, R.disable_auto
R.run_cap.on_cap = lambda n, why, **ad: (stages.append((n, why)), "replanned")[1]
R.cap_adapters = lambda: {}
R.disable_auto = lambda pr, log=None: flags.append(pr) or True
try:
    st = R.severity_park(120, 9, "a person must look at the rounding")
finally:
    R.run_cap.on_cap, R.cap_adapters, R.disable_auto = real_on_cap, real_cap_adapters, real_disable
check(st == "replanned" and len(stages) == 1 and stages[0][0] == 120 and "a person must look" in stages[0][1] and flags == [9], f"a tie-breaker PARK applies the run-cap park (on_cap) and takes auto-merge off: {stages} {flags}")
import inspect
src = inspect.getsource(R.process_locked)
check('if sv["park"]:' in src and "severity_park(" in src and "state_runs=RUNS" in src, "process_locked acts on sv['park'] and passes state_runs=RUNS")

# the state file goes to .runs/ with no state_runs and no RUNNER_RUNS
saved_env = os.environ.pop("RUNNER_RUNS")
try:
    pth = S._state_path(130)
finally:
    os.environ["RUNNER_RUNS"] = saved_env
check(pth == Path(S.__file__).resolve().parent / ".runs" / "severity-130.json", f"default state path is .runs/, got {pth}")

# ---------- the runner wiring is there (behavioural entry points, not just the module)
check(hasattr(R, "severity_round") and hasattr(R, "post_followup"), "runner.severity_round / post_followup exist")

if fails:
    print("FAIL test_severity.py"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok test_severity.py")

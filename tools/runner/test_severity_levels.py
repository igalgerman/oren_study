"""#4347 Build 4, part 4D: review severity S1 to S5 (an improvement of today's review, design 8.1 and 16 part 4D). No model, no gh (OREN_TEST).
Run: python3 tools/runner/test_severity_levels.py   (test_severity.py stays green: the old rubric, rounds and follow-up behave as before with the switch off)"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-sevlevels-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import severity as S, severity_levels as SL, hygiene_hooks as HH, world_map as WM
import runner as R

fails = []
def check(ok, msg):
    if not ok: fails.append(msg)
def flags(**kw):
    for k, v in kw.items(): os.environ["HYGIENE_" + k.upper().replace("-", "_")] = v
RD = Path(os.environ["RUNNER_RUNS"])
F = S.parse_findings

# ---------- the rubric text names the five levels; the machine line is the old one
for needle in ("S1 blocker", "S2 wrong behaviour", "S3 should-fix", "S4 minor", "S5 nit", "broken build, data loss, security, kid-facing break"):
    check(needle in SL.RUBRIC_S, f"the S1-S5 rubric text names {needle!r}")
flags(severity_levels="off")
check(SL.RUBRIC_S not in S.RUBRIC_TEXT and SL.RUBRIC_S not in R.review_colours() and SL.RUBRIC_S not in S.APPROVER_RULES, "severity-levels off: no S1-S5 text in the reviewer or approver prompt (as after Build 3)")
for _m in ("shadow", "on"):
    flags(severity_levels=_m)
    check(SL.RUBRIC_S in R.review_colours(), f"severity-levels {_m}: the reviewer prompt carries the S1-S5 names")
flags(severity_levels="off")
check(SL.NAMES == {1: "S1 blocker", 2: "S2 wrong behaviour", 3: "S3 should-fix", 4: "S4 minor", 5: "S5 nit"}, "the owner's names")
old = F("FINDING: 2 [code] @a.py:3 old style line\nFINDING: 4 low thing\n")
check([f["level"] for f in old] == [2, 4] and old[0]["where"] == "a.py:3", "an old FINDING line still parses")
check(S.normalize_verdict("VERDICT: FIX x", "FINDING: 3 @a.py:1 medium\nFINDING: 4 minor\nFINDING: 5 nit\nVERDICT: FIX x").startswith("VERDICT: PASS-NOTES"), "only S1 and S2 cause a FIX: S3-S5 only = PASS-NOTES, as today")

# ---------- rounds
fs = F("FINDING: 1 [security] @a.py:1 leak input: x effect: y\nFINDING: 2 @a.py:2 wrong total\nFINDING: 3 @b.py:3 should do A\nFINDING: 4 @b.py:4 minor B\nFINDING: 5 @b.py:5 nit C\n")
fs = [S.effective(f) for f in fs]
r1 = SL.round_points(1, fs)
check([f["level"] for f in r1["fix"]] == [1, 2, 3, 4], f"round 1 gives the worker every S1-S4 point, got {[f['level'] for f in r1['fix']]}")
check(r1["dropped"] and [f["level"] for f in r1["dropped"]] == [5], "S5 is dropped, never given to the worker")
dis = {fs[2]["fp"]: "the old name is used in 3 callers"}
r1d = SL.round_points(1, fs, disagreed=dis)
check([f["level"] for f in r1d["fix"]] == [1, 2, 4] and [f["fp"] for f in r1d["batch"]] == [fs[2]["fp"]], "a point the worker does not agree with goes to the batch (one reason line), not a debate")
r2 = SL.round_points(2, fs)
check([f["level"] for f in r2["fix"]] == [1, 2], "round 2 sends S1 and S2 only (frozen scope unchanged)")
check([f["level"] for f in r2["batch"]] == [3, 4] and [f["level"] for f in r2["dropped"]] == [5], "round 2: the S3 and S4 left over go to the batch, S5 is dropped")
check(SL.round_points(1, [f for f in fs if f["level"] > 2])["fix"] == [], "a PR with nothing above S3 starts no fix round")

# no third ordinary fix round, ever
paths = {k: SL.next_step(k, True) for k in range(0, 8)}
check(paths[0] == "fix" and paths[1] == "fix" and paths[2] == "repair" and all(paths[k] == "park" for k in range(3, 8)), f"no path starts a third fix round: {paths}")
check(all(SL.next_step(k, False) == "pass" for k in range(0, 8)), "no blocker = pass at any round")
check(SL.next_step(2, True, repaired=True) == "park", "a second failure after the REPAIR parks the task")
check(SL.next_step(1, True, tiebreak="fix") == "fix" and SL.next_step(2, True, tiebreak="fix") == "repair", "the tie-breaker still decides a blocker that came back twice; it never adds a round")

# ---------- the batch: one block per PR, deduped, never S5, limit 20
fsb = [S.effective(f) for f in F("FINDING: 3 @a.py:3 should do A\nFINDING: 4 @a.py:4 minor B\nFINDING: 5 @a.py:5 nit C\n")]
b = SL.batch(77, fsb, open_count=3, lists=["- old line fp:deadbeef"], read=lambda p: "x\n" * 50, day="2027-01-15")
check(b["action"] == "create" and len(b["issue_lines"]) == 2 and all("fp:" in l for l in b["issue_lines"]), f"S3 and S4 go out as ONE batch with fp, got {b}")
check(not any("nit C" in l for l in b["issue_lines"] + b["pr_log"]) and any("nit C" in l for l in b["s5_log"]), "an S5 point is written to the PR log only: none is filed")
dup = SL.batch(77, fsb, 3, lists=["- x fp:" + fsb[0]["fp"], "- y fp:" + fsb[1]["fp"]], read=lambda p: "x\n" * 50, day="d")
check(dup["action"] == "none" and not dup["issue_lines"], "a point already on a follow-up or polish list is dropped")
gone = SL.batch(77, fsb, 3, lists=[], read=lambda p: None, day="d")
check(not gone["issue_lines"] and len(gone["dropped"]) == 2, "a point whose cited code is gone from main is dropped")
full = SL.batch(77, fsb, 20, lists=[], read=lambda p: "x\n" * 50, day="d")
check(full["action"] == "none" and not full["issue_lines"] and len(full["pr_log"]) == 2, "at 20 open follow-ups nothing is filed, as today")
roll = SL.batch(77, fsb, 3, lists=[], read=lambda p: "x\n" * 50, day="d", existing_body="- some fp:11111111")
check(roll["action"] == "append", "the batch is lines on the rolling list of the area that exists")


# ---------- owner decision of 16 Dec: a wording note from a review is fixed at once or dropped (never batched, never filed)
wf = [S.effective(f) for f in F("FINDING: 2 @a.py:1 wrong total\nFINDING: 4 @b.py:2 wording: rephrase the comment above the loop\nFINDING: 3 @b.py:3 typo in the docstring\nFINDING: 4 @c.py:4 minor B\n")]
check(SL.is_wording(wf[1]) and SL.is_wording(wf[2]) and not SL.is_wording(wf[3]) and not SL.is_wording(wf[0]), "a wording note is told by its words")
w1 = SL.round_points(1, wf)
check([f["level"] for f in w1["fix"]] == [2, 4, 3, 4] and not w1["batch"], "round 1: a wording note is fixed at once, with the rest")
w2 = SL.round_points(2, wf)
check([f["level"] for f in w2["fix"]] == [2] and [f["where"] for f in w2["batch"]] == ["c.py:4"] and sorted(f["where"] for f in w2["dropped"]) == ["b.py:2", "b.py:3"], "round 2 and later: a wording note left over is dropped, never batched")
wb = SL.batch(9, wf, 3, lists=[], read=lambda p: "x\n" * 50, day="d")
check(len(wb["issue_lines"]) == 1 and "minor B" in wb["issue_lines"][0] and len(wb["wording_log"]) == 2, "the batch never carries a wording note; it is written to the PR log only")
nw = SL.round_points(1, [f for f in wf if f["level"] > 2])
check(nw["fix"] == [] and not any(SL.is_wording(f) for f in nw["batch"]) and len(nw["dropped"]) == 2, "no round: a wording note is dropped, not filed")

# ---------- the runner step with the switch: off = today, shadow = counts, on = S levels
rv = "FINDING: 1 @a.py:1 crash on empty list\nFINDING: 3 @a.py:2 medium A\nFINDING: 4 @a.py:3 minor B\nFINDING: 5 @a.py:4 nit C\nVERDICT: FIX crash"
posted = []
def poster(n, pr, fs_, ff): posted.append([f["level"] for f in fs_])
flags(severity_levels="off")
r = R.severity_round(201, 5, 1, rv, "VERDICT: FIX crash on empty list ok", poster=poster, state_runs=RD)
check("medium A" in r["text"] and "minor B" not in r["text"] and posted == [[4, 5]], f"off = exactly today (level 3 rides along, 4-5 to the follow-up): {r['text']!r} {posted}")
posted.clear(); flags(severity_levels="shadow")
r = R.severity_round(202, 5, 1, rv, "VERDICT: FIX crash on empty list ok", poster=poster, state_runs=RD)
check("minor B" not in r["text"] and posted == [[4, 5]], "shadow changes nothing in the real round")
sh = SL.shadow_rows(RD)
check(len(sh) == 1 and sh[0]["issue"] == 202 and sh[0]["would"]["fix"] == [1, 3, 4] and sh[0]["would"]["dropped"] == [5], f"shadow logs what would be fixed, batched and dropped: {sh}")
posted.clear(); flags(severity_levels="on")
r = R.severity_round(203, 5, 1, rv, "VERDICT: FIX crash on empty list ok", poster=poster, state_runs=RD)
check("crash on empty list" in r["text"] and "medium A" in r["text"] and "minor B" in r["text"] and "nit C" not in r["text"] and posted == [], f"on, round 1: S1, S3 and S4 go to the worker, S5 is dropped: {r['text']!r} {posted}")
posted.clear()
rv2 = "FINDING: 1 @a.py:1 crash on empty list\nFINDING: 3 @a.py:2 medium A\nFINDING: 5 @a.py:4 nit C\nVERDICT: FIX crash"
r = R.severity_round(203, 5, 2, rv2, "VERDICT: FIX crash on empty list ok", poster=poster, state_runs=RD, last_head="h1", head="h2", delta_patch="+++ b/a.py\n@@ -1 +1,4 @@\n+a\n+b\n+c\n+d\n")
check("crash on empty list" in r["text"] and "medium A" not in r["text"] and posted == [[3]], f"on, round 2: S1 and S2 only, the S3 left over to the batch, S5 not filed: {r['text']!r} {posted}")
posted.clear()
r = R.severity_round(204, 5, 1, "FINDING: 3 @a.py:2 medium A\nFINDING: 5 @a.py:4 nit C\nVERDICT: PASS-NOTES x", "VERDICT: PASS-NOTES x", poster=poster, state_runs=RD)
check(r["kind"] == "pass" and posted == [[3]], f"on: a PR with nothing above S3 passes as today, its S3 to the batch, S5 dropped, got {posted}")

# ---------- go-live after 3 shadow days in which no S1 or S2 point would have been batched or dropped
d0 = 1_800_000_000
rows = [{"ts": d0 + k * 86400 + 5, "issue": 1, "would": {"fix": [1], "batch": [3], "dropped": [5]}} for k in range(3)]
check(SL.go_live_ok(rows, d0 + 3 * 86400 + 10) is True, "3 shadow days with no S1 or S2 batched or dropped = ready")
check(SL.go_live_ok(rows[:2], d0 + 2 * 86400 + 10) is False, "only 2 shadow days: not ready")
bad = rows + [{"ts": d0 + 100, "issue": 2, "would": {"fix": [], "batch": [2], "dropped": []}}]
check(SL.go_live_ok(bad, d0 + 3 * 86400 + 10) is False, "an S2 point that would have been batched blocks the go-live")

# ---------- the prompt lines and the nightly line
flags(severity_levels="on", done_lines="off")
check("S1 blocker" in HH.review_lines(5) and "no round 3" in HH.review_lines(5), "the reviewer prompt line is on with the switch")
flags(severity_levels="off")
check("S1 blocker" not in HH.review_lines(5), "off: no severity line")
nums = {"headline": {k: None for k in ("open", "first_review_pass", "tokens_after_first_fix", "started_closed", "waiting_on_blocker", "blocked_over_2h", "fix2", "machine_per_day")},
        "waste": {k: {"value": None, "target": 0, "name": k} for k in WM.TARGETS}}
check("W4" in WM.line(nums), "the nightly line shows fix runs in a third round or later (W4, target 0)")
flags(severity_levels="shadow")
check("severity S1-S5" in SL.note(RD, d0 + 10 * 86400), "the nightly line counts what shadow would have done")

if fails:
    print("FAIL:\n- " + "\n- ".join(fails)); sys.exit(1)
print("ok test_severity_levels")

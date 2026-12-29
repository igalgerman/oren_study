"""#6440: X express lanes beside the governor's lanes (config express_lanes), an express PR is reviewed when it opens (next to its checks) and merges first.
Run: python3 tools/runner/test_6440_express_lanes.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, prfake, precheck
R.FACTORY_MAX = 100

X = R.EXPRESS
assert X == 3, f"the agreed start value: {X}"

# ---------- start ----------
def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "title": f"t{n}", "createdAt": f"2026-12-10T{n:02d}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
def ex(n, *labels): return it(n, "express", *labels)
def busy(n, *labels): return it(n, "in-progress", *labels)
def gv(lanes=2, **k): return {"lanes": lanes, "stop": False, "lane_changed_at": 1, **k}
def pick(issues, g, remote=None, local=0, **k):
    return sorted(c["number"] for c, _ in R.pass_choice(issues, local, g["lanes"] if remote is None else remote, g, 0, lambda n: False, off=lambda n: False, **k))

full = [busy(1), busy(2)]                      # both normal lanes busy
assert pick(full + [ex(11), ex(12), ex(13), ex(14), it(20)], gv()) == [11, 12, 13], "X express start on the same pass, the next one waits as normal work"
assert pick(full + [busy(11, "express"), busy(12, "express"), busy(13, "express"), ex(14)], gv()) == [], "the X lanes are full: the next express waits"
# express runs do not eat the normal lanes: one normal lane free beside 3 running express still starts normal work
assert pick([busy(1), busy(11, "express"), busy(12, "express"), busy(13, "express"), it(20)], gv()) == [20]
# and X new express plus free normal lanes: all of them start on one pass
assert pick([ex(11), ex(12), ex(13), it(20), it(21)], gv()) == [11, 12, 13, 20, 21]
# the 4th express takes a free normal lane as normal work
assert pick([busy(1), ex(11), ex(12), ex(13), ex(14)], gv()) == [11, 12, 13, 14]

# the weekly stop holds every express start except what P0 may do today
assert pick(full + [ex(11), ex(12), ex(13), ex(14, "P0")], gv(stop=True, pct=50, week_pct=80)) == [14], "weekly stop: only P0"
assert pick(full + [ex(11), ex(14, "P0")], gv(stop=True, pct=50, week_pct=99)) == [], "a used-up week starts nothing"
# over the daily pace the X lanes may still start; normal work may not
assert pick([ex(11), ex(12), it(20)], gv(pace_far=True)) == [11, 12]
assert pick([ex(11), ex(12), ex(13), ex(14), it(20)], gv(0, pace_brake=True, pace_far=True), express_cloud=True) == [11, 12, 13], "pace brake: the X lanes still start"
assert pick([ex(11), it(20)], gv(0)) == [], "0 lanes for another reason (an override) still holds express"
assert pick([ex(11)], gv(0, pace_brake=True), express_cloud=False) == [], "the cloud is paused and this PC runs no lane: nothing to start on"

# a normal fix round is not held by express runs (they are outside the cap); an express fix round with a free express lane goes
import time, lane_count as L
rd = R.RUNS; T = time.time()
L.write_working(rd, T, [1, 11, 12, 13], 0, 4, express=3, express_lanes=3)
assert L.fix_room(rd, 9, T, ["pack"], {"lanes": 2})[0], "express runs must not take the normal fix round's lane"
assert not L.fix_room(rd, 9, T, ["express"], {"lanes": 1})[0], "express lanes full and normal lanes full: it waits"
L.write_working(rd, T, [1, 2, 11], 0, 3, express=1, express_lanes=3)
assert L.fix_room(rd, 9, T, ["express"], {"lanes": 2})[0], "a free express lane: the express fix round goes"

for g in ({"lanes": 0, "lane_changed_at": 1}, {"lanes": 0, "lane_changed_at": 1, "budget_zero": {"at": T}}, {"lanes": 0, "lane_changed_at": 1, "stop": True}):
    assert not L.fix_room(rd, 9, T, ["express"], g)[0], ("0 lanes (override, budget 0, stop) holds an express fix round", g)
assert L.fix_room(rd, 9, T, ["express"], {"lanes": 0, "lane_changed_at": 1, "pace_brake": True})[0], "pace brake: the X lanes go on"

# ---------- the cap ----------
import express_cap as E
def run(n, *labels): return {"number": n, "labels": list(labels), "labeled_at": n}
assert E.cap_n() == X
assert E.plan([run(i, "express") for i in range(1, X + 1)]) == [], "inside X never loses the label, however few run"
assert E.plan([run(i, "express") for i in range(1, X + 1)] + [run(i) for i in range(10, 30)]) == []
assert E.plan([run(i, "express") for i in range(1, X + 3)] + [run(9)]) == [X + 1, X + 2], "over X the newest go back to normal"

# 3 express running, one of them past review PASS (no lane), plus one new express in its place: nothing is downgraded
listed = json.dumps([{"number": i, "title": f"t{i}", "labels": [{"name": "express"}, {"name": "in-progress"}]} for i in (11, 12, 13, 14)])
sv_e = R.gh, R.off_lane, E.labeled_at
R.gh, R.off_lane, E.labeled_at = lambda *a, **k: (0, listed), lambda n: n == 11, lambda n, *a: n
assert E.plan(E._running()) == [], "an express run past PASS holds no express lane: the new one keeps its label"
R.off_lane = lambda n: False
assert E.plan(E._running()) == [14], "four in the lanes: the newest goes back"
R.gh, R.off_lane, E.labeled_at = sv_e

# a P0 without `express` holds a normal lane; a granted express fix round takes its express lane at once
p0 = [busy(1, "P0"), busy(2), busy(11, "express")]
assert L.express_held(p0, [1, 2, 11], X, 1) == 1
L.write_working(rd, T, [1, 2], 0, 2, express=L.express_held(p0, [1, 2], X, 1), express_lanes=X)
assert not L.fix_room(rd, 9, T, ["pack"], {"lanes": 2})[0], "a P0 and a normal run fill 2 of 2 lanes"
L.write_working(rd, T, [1, 12, 13], 0, 3, express=2, express_lanes=X)
L.claim(rd, 9, T, ["express"])
assert L.read_working(rd, T)["express"] == 3
assert not L.fix_room(rd, 8, T, ["express"], {"lanes": 1})[0], "the last express lane is taken: the second express fix round waits"

# ---------- review next to the checks ----------
import watchdog as W
NOW = 1_800_000_000
pend = [dict(name="tools", workflowName="tests", status="IN_PROGRESS", conclusion="")]
red = [dict(name="tools", workflowName="tests", status="COMPLETED", conclusion="FAILURE")]
def pr(num, checks=pend, labels=(), draft=False, comments=()):
    ts = W.time.strftime("%Y-%m-%dT%H:%M:%SZ", W.time.gmtime(NOW))        # opened this second
    return dict(number=num, isDraft=draft, labels=[{"name": l} for l in labels], autoMergeRequest=None, statusCheckRollup=checks, updatedAt=ts, createdAt=ts,
                headRefName=f"lane/{num}", headRefOid="a" * 40, body=f"Fixes #{num}", comments=list(comments), commits=[{"committedDate": ts}])
nums = lambda prs, early: [g[0] for g in W.unreviewed_green(prs, NOW, early=early)]
assert nums([pr(5)], {5}) == [5], "express PR: reviewed when it opens"
assert nums([pr(5, checks=[])], {5}) == [5], "also before any check is reported"
assert nums([pr(5)], frozenset()) == [], "other PRs review as today"
assert nums([pr(5, draft=True)], {5}) == []
assert nums([pr(5, checks=red)], {5}) == [], "a red check goes to the worker, no review"
assert nums([pr(5, comments=[{"createdAt": "2000-01-01T00:00:00Z", "body": "VERDICT: FIX x"}])], {5}) == [], "only the FIRST review is early"
assert [g[0] for g in W.unreviewed_green([pr(5)], NOW, owned={5}, early={5})] == [5], "the worker's run still owns it: the claim stops a second review"

# the watchdog step: an express issue's PR is launched at once and raises no alarm
launched, alarms = [], []
prs = [pr(31), pr(32)]
d = Path(tempfile.mkdtemp())
sv = W._pl_read, W.open_numbers_with_label, W.alarm, W.locked_issues, W.log, W.R.gh, W.R.review_start, W.R.pr_diff, W.R.skip_model_run, W.R.hand_review_note
W._pl_read = lambda fields: (0, json.dumps(prs))
W.open_numbers_with_label = lambda label: {31} if label == "express" else set()
W.alarm = lambda *a, **k: alarms.append(a)
W.locked_issues = lambda: set(); W.log = lambda *a: None
W.R.gh = lambda *a, **k: (1, "")
W.R.review_start = lambda *a, **k: ("go", "k"); W.R.pr_diff = lambda p: ""; W.R.skip_model_run = lambda *a, **k: ""; W.R.hand_review_note = lambda *a, **k: None
launch = lambda n, *a, **k: launched.append(n) or {"ok": True}
W.review_gap_tick(now=NOW, ts=[], launch=launch, seen_path=d / "seen.json")
assert launched == [31] and alarms == [], (launched, alarms)
prs = [dict(pr(31), headRefOid="b" * 40)]                  # a new push while the first review runs: no second early review
W.review_gap_tick(now=NOW + 60, ts=[], launch=launch, seen_path=d / "seen.json")
assert launched == [31], launched
prs = [pr(33)]                                             # a failed early start leaves no mark: tried again on the next pass
W.open_numbers_with_label = lambda label: {33} if label == "express" else set()
W.review_gap_tick(now=NOW + 120, ts=[], launch=lambda *a, **k: {"ok": False}, seen_path=d / "seen.json")
W.review_gap_tick(now=NOW + 180, ts=[], launch=launch, seen_path=d / "seen.json")
assert launched == [31, 33], launched
W._pl_read, W.open_numbers_with_label, W.alarm, W.locked_issues, W.log, W.R.gh, W.R.review_start, W.R.pr_diff, W.R.skip_model_run, W.R.hand_review_note = sv

# the run's own review: the first one of an express PR does not wait for the checks; every other one does
BASE = {"state": "OPEN", "isDraft": False, "labels": [], "body": "Summary\nFixes #7", "mergeable": "MERGEABLE", "files": [], "statusCheckRollup": pend}
state = {"pj": BASE, "labels": ["express"]}
def gh(*a, **k):
    if a[:2] == ("api", f"repos/{R.cur_repo()}/pulls/5"): return prfake.answer(a[1], state["pj"])
    return prfake.gh(state["pj"])(*a, **k)
R.gh = gh
R.ghcache.budget.level = lambda: "normal"
R.flaky_rerun = lambda *a, **k: {}
R.log_to = lambda *a: None
R.stat = lambda *a, **k: None
precheck.issue_info = lambda n, run: {"labels": state["labels"], "body": ""}
gate = lambda: R.tests_gate(7, 5, sleep=lambda s: None, max_wait_s=60)
def waits():
    try: gate(); return False
    except R.TestsPending: return True
assert gate() is None, "first express review: starts while the checks run"
state["pj"] = {**BASE, "isDraft": True}; assert waits(), "a draft waits"
state["pj"] = BASE; state["labels"] = ["pack"]; assert waits(), "not express: as today"
state["labels"] = ["express"]
import review_log
review_log.record(5, "c" * 40, "opus", "medium", "review", "fix", runs=R.RUNS)
assert waits(), "a later review of the same PR waits as today"

# ---------- merge: the checks and the review on the same head, express first ----------
import mergegap as MG, trust
trust.login = lambda c: "igalgerman"
iso = lambda ago: W.time.strftime("%Y-%m-%dT%H:%M:%SZ", W.time.gmtime(NOW - ago * 60))
def mpr(num, ago, checks="SUCCESS", labels=()):
    return {"number": num, "headRefName": f"lane/{num}", "headRefOid": "a" * 40, "isDraft": False, "mergeable": "MERGEABLE", "autoMergeRequest": None,
            "labels": [{"name": l} for l in labels], "statusCheckRollup": [{"conclusion": checks, "status": "COMPLETED" if checks else "IN_PROGRESS"}],
            "commits": [{"committedDate": iso(120)}], "comments": [{"body": "TEST: T0\nVERDICT: PASS", "createdAt": iso(ago)}], "files": [{"path": "tools/x.py"}], "body": f"Fixes #{num}", "updatedAt": iso(ago), "title": "t"}
order = lambda prs, il=None: [r["pr"] for r in MG.stalled(prs, NOW, il)]
assert order([mpr(1, 90), mpr(2, 40)], {2: {"express"}}) == [2, 1], "the express one goes first, though it waited less"
assert order([mpr(1, 90), mpr(2, 40, labels=("express",))]) == [2, 1]
assert order([mpr(1, 90), mpr(2, 40)]) == [1, 2]
assert order([mpr(2, 40, checks="", labels=("express",))]) == [], "a PASS without green checks on the head is not ready"

# ---------- the written rule ----------
doc = (Path(__file__).resolve().parents[2] / "docs" / "agents" / "flow-runner.md").read_text(encoding="utf-8")
sec = doc.split("## Express and show stopper")[1].split("\n## ")[0]
for words in ("express_lanes", "weekly stop", "daily pace", "no percent", "when it opens", "same head", "merges first"):
    assert words in sec, words
assert "30 percent" not in sec
print("ok test_6440_express_lanes")

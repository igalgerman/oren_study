"""#5279: a task with an open PR is never stopped by the starts limit, the day limit or the token ceiling at its resolve, review,
approver, test and merge steps; those steps have their own brake (same step, same head: twice); the token ceiling counts only
worker and fix tokens. Run: python3 tools/runner/test_5279_pr_steps.py"""
import os, re, sys, json, time, tempfile
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-5279-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_DIAGNOSIS"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parent))
time.sleep = lambda s_: None
import fakegh; fakegh.install()
sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import starts, run_cap, remote, runner as R
R.FACTORY_MAX = 100
fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

NOW = int(time.time())
def tok(n, t, role="worker"): return {"ts": NOW - 60, "issue": n, "event": "worker_done", "role": role, "input": t, "output": 0}
def stats(*extra):
    ev = [e for n in (1, 2, 3) for e in (tok(n, 200), {"ts": NOW - 50, "issue": n, "event": "merged"})]   # ceiling = 600
    (RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev + list(extra)), encoding="utf-8")

def fake_run(cmd, env=None): return 0, ""
remote.HC = "hc"
def launch(n, name): return remote.launch(n, "t", "/tmp", run=fake_run, name=name)
STEPS = {"resolve": "resolve-{n}", "review": "review-{n}", "approver": "approver-9{n}", "test": "test-{n}"}
HEADS = {}
starts.HEAD_OF = lambda n, what: HEADS.get(n, "")
told, labelled = [], []
starts.ON_STEP = lambda n, step, head, first: (labelled.append(n), first and told.append((n, step)))
limit_calls = []
starts.ON_LIMIT = lambda *a: limit_calls.append(a)
starts.ON_DAY = lambda *a: limit_calls.append(a)

# ---------- 1. each step starts past every limit: run cap + park, parked for good, the day limit, the token ceiling
STATES = {"cap + park": {"count": 9, "parked": 1}, "parked for good": {"count": 9, "parked": 1, "stage": "parked-final"}, "token ceiling": {"count": 1}}
stats(*[tok(n, 5000) for n in range(100, 200)])
starts.day_limit = lambda: 1
n = 100
for why, state in STATES.items():
    for step, name in STEPS.items():
        starts._write(n, dict(state), RUNS); starts._day_add(n, 5, RUNS)
        got = launch(n, name.format(n=n))
        check(got["ok"], f"{step} step refused ({why}): {got['error']}")
        n += 1
check(not limit_calls, f"a PR step never parks the task, got {limit_calls}")
got = launch(100, "remote-100")
check(not got["ok"] and got.get("limit"), "a worker start of the same task is still refused")
got = launch(108, "fix-108")
check(not got["ok"] and got.get("limit"), "a fix start over the token ceiling is still refused")

# ---------- 1b. the merge step: the dispatcher lets a capped / over-ceiling task with an open PR run; without a PR it does not
starts.day_limit = lambda: 0
run_cap.HAS_PR = lambda k: k in (200, 202)
starts._write(200, {"count": 9}, RUNS); starts._write(201, {"count": 9}, RUNS); stats(tok(202, 5000))
check(run_cap.refused(200, [], RUNS, 6) == "", "merge: a task at the cap with an open PR runs")
check(run_cap.refused(201, [], RUNS, 6) != "", "without a PR the cap holds")
check(run_cap.refused(202, [], RUNS, 6) == "", "merge: a task over the token ceiling with an open PR runs")
acts = []
run_cap.watchdog_tick([{"number": 200, "labels": [], "updatedAt": ""}], NOW, set_labels=lambda *a, **k: acts.append(a), file_issue=lambda *a: acts.append(a),
                      start_planner=lambda *a: acts.append(a), comment=lambda *a: acts.append(a), runs=RUNS, lim=6)
check(not acts, f"the watchdog does not cap-park a task with an open PR, got {acts}")

# ---------- 1c. a limit hold (cap, parked for good, day limit) is left for a PR step, never for a fix step
def resume(k, state, labels, verdict="", mergeable="MERGEABLE"):
    starts._write(k, state, RUNS)
    R._resume_file(k, "resumes").write_text("2")
    iss = [{"number": k, "labels": list(labels)}]
    info = {"pr": k + 1, "sha": "ab12cd3", "mergeable": mergeable, "verdict": verdict, "lane": k}
    out = R.auto_resume(iss, lambda _: info, lambda *a, **kw: None, lambda *a: None, lambda *a: None)
    return out, iss[0]["labels"]
for k, state, labels, step, kw in (
        (300, {"count": 9, "stage": "replanned", "parked": 1}, ["blocked", "manual"], "review", {}),
        (301, {"count": 9, "stage": "parked-final", "parked": 1}, ["blocked", "parked-final"], "resolve", {"mergeable": "CONFLICTING"}),
        (302, {"count": 2, "day_hold": True}, ["blocked", "manual"], "merge", {"verdict": "VERDICT: PASS"})):
    R._resume_file(k, "resumes").parent.mkdir(parents=True, exist_ok=True)
    out, left = resume(k, state, labels, **kw)
    check(out == [(k, step)], f"{step}: a limit hold must be left, got {out}")
    check(left == ["ready-for-agent"], f"{step}: hold labels removed, got {left}")
    check(run_cap.refused(k, left, RUNS, 6) == "", f"{step}: the dispatcher lets it run")
R._resume_file(303, "resumes").parent.mkdir(parents=True, exist_ok=True)
out, _ = resume(303, {"count": 9, "stage": "replanned", "parked": 1}, ["blocked", "manual"], verdict="VERDICT: FIX\n1. x (a.py:1)")
check(out == [], f"a fix step stays held, got {out}")

# ---------- 2. the own brake: the same step on the same head runs at most twice, then ONE line
stats()
HEADS[400] = "a" * 40
for step, name in STEPS.items():
    del told[:]
    res = [launch(400, name.format(n=400))["ok"] for _ in range(4)]
    check(res == [True, True, False, False], f"{step}: twice per head, got {res}")
    check(told == [(400, step)], f"{step}: the orchestrator gets one line, got {told}")
HEADS[400] = "b" * 40
check(launch(400, "review-400")["ok"], "a new head may be reviewed again")
remote.launch(401, "t", "/tmp", run=lambda c, env=None: (1, "boom"), name="review-401")
HEADS[401] = "c" * 40
for _ in range(3): remote.launch(401, "t", "/tmp", run=lambda c, env=None: (1, "boom") if "run" in c else (0, ""), name="review-401")
check(launch(401, "review-401")["ok"], "a start that failed ran nothing and does not use up the brake")

# hc run answers 0 but the start window shows an error: no session was created, the brake is not used up
HEADS[402] = "d" * 40
def no_session(cmd, env=None): return (0, "Error: request timed out" if "read" in cmd else "")
del told[:]
res = [remote.start(402, "t", "/tmp", run=no_session, name="review-402", sleep=lambda s_: None) for _ in range(3)]
check(all(not r["ok"] and not r.get("limit") for r in res), f"a start with no session is never refused by the brake, got {res}")
check(not told and launch(402, "review-402")["ok"], f"a start with no session does not use up the brake, told {told}")

# ---------- 2a. #5857: a task with several PRs: each review counts on the head of the PR it reads, never on the task's first PR
check([starts.step_pr(w) for w in ("approver-99", "review-12-pr99", "review-12-sec-pr99", "review-12", "review-12-2", "resolve-12-1")] == [99, 99, 99, None, None, None], "the PR a step name carries")
check([starts.step_name(w) for w in ("review-12-pr99", "review-12-sec-pr99", "review-12-2")] == ["review", "review-sec", "review"], "the PR number is no part of the step")
real, mine = R.starts.HEAD_OF, {501: "e" * 40, 502: "f" * 40}
keep = R.head_oid, R.find_pr, os.environ.pop("OREN_TEST")
R.head_oid, R.find_pr = lambda pr: mine.get(pr, ""), lambda n: 501
starts.HEAD_OF = R.step_head
views = lambda pr: {"number": pr, "headRefName": "lane/404-b", "body": "Fixes #404", "headRefOid": mine[pr], "labels": []}
def begin(n, t, cwd, model=None, effort=None, take_as=None): return remote.launch(n, t, "/tmp", run=fake_run, name=f"review-{n}", take_as=take_as)
def hand(pr):      # the reviews here run one after another: each ends (its #5578 claim is freed) before the next start
    try: return R.cloud_job(404, "review", pr=pr, start=begin, pr_view=views)
    finally: __import__("review_claim").release_mine(RUNS, "hand")
try:
    del told[:]
    got = [hand(501), hand(502), hand(502)]
    check(all(g.startswith("started") for g in got) and not told, f"one review of the first PR and two of the second: no brake, got {got}, told {told}")
    check(starts._read(404, RUNS)["steps"] == {"review@" + "e" * 12: 1, "review@" + "f" * 12: 2}, f"each PR has its own count, got {starts._read(404, RUNS)['steps']}")
    held = lambda info: __import__("runner_resume").step_held(404, info)
    check(not held({"pr": 501, "sha": mine[501]}), "no brake: not held")
    check("LIMIT" in hand(502) and told == [(404, "review")] and hand(501).startswith("started"), f"the brake holds the PR that used it up and only that one, told {told}")
    # the brake is on PR 502; auto_resume looks the task up through its first PR 501: held until 502 moves or is no longer open
    ghs, state = R.gh, [0, "OPEN"]
    R.gh = lambda *a, **k: (state[0], json.dumps({"headRefOid": mine[502], "state": state[1]}) if not state[0] else "GitHub budget guard")
    try:
        first = {"pr": 501, "sha": mine[501]}
        check(held(first), "the second PR still has the braked head: held")
        state[0] = 1; check(held(first), "a refused read is held, looked at again next pass")
        state[:] = [0, "MERGED"]; check(not held(first), "the braked PR is merged: the task goes on")
        state[:] = [0, "OPEN"]; mine[502] = "9" * 40; check(not held(first), "the braked PR has a new head: the task goes on")
        check(held({"pr": 502, "sha": "f" * 40}) and not held({"pr": 502, "sha": mine[502]}), "looked up by the braked PR itself: its own head counts")
    finally: R.gh = ghs
    check("could not be read" in R.cloud_job(404, "review", pr=502, start=begin, pr_view=lambda pr: None), "a refused read is said as such, not as 'does not belong'")
finally:
    R.head_oid, R.find_pr, os.environ["OREN_TEST"] = keep; starts.HEAD_OF = real
# every cloud review start inside a run (lane, second security review, re-review) names its PR, so step_pr finds the right head
starts_ = re.findall(r'with_effort\(remote\.start, plan\["effort"\], plan\["model"\](.*?)\)', open(R.__file__, encoding="utf-8").read())
check(len(starts_) == 3 and all(re.fullmatch(r', take_as=f"review-\{n\}(-sec)?-pr\{pr\}"', s_) for s_ in starts_), f"a review start without its PR: {starts_}")

# ---------- 2b. #5342: a limit refusal on a RETRY of the review start stops at once, as on the first try (no "start failed" block)
answers = [{"ok": False, "error": "timeout"}, {"ok": False, "limit": True, "error": "LIMIT: #403"}, {"ok": False, "error": "asked again"}]
asked = []
try:
    got = R.remote_review(403, 404, "", lambda *a: (asked.append(1), answers[len(asked) - 1])[1], lambda: {}, lambda s_: None, lambda: 0, task="t")
    check(False, f"a limit refusal on a retry raises LimitHit, got {got}")
except starts.LimitHit:
    check(len(asked) == 2, f"no start after the limit refusal, got {len(asked)}")

# ---------- 3. the token ceiling counts only worker and fix tokens
stats(tok(500, 100), *[tok(500, 5000, r) for r in ("reviewer", "resolver", "tester", "approver")] * 5)
check(run_cap.token_block(500, {}, RUNS) == "", "many reviews alone do not park a task")
stats(tok(500, 400), tok(500, 400, "fix"))
check(run_cap.token_block(500, {}, RUNS) != "", "worker + fix tokens still count")

# ---------- 4. #5885: an issue with two open PRs: a step is counted on the head of the PR the run is for (the REAL step_head, GitHub read stubbed)
import watchdog as W
os.environ["OREN_TEST"] = "0"                                  # step_head reads no head in a test run; the reads below are all stubs
starts.HEAD_OF, starts.ON_STEP = R.step_head, None
OIDS = {}                                                      # pr -> head sha ('' = unreadable); PR 5865 is the issue's default PR
def stub_gh(*args, **kw):
    if args[:2] == ("pr", "view") and "headRefOid" in args: return 0, json.dumps({"headRefOid": OIDS.get(int(args[2]), "")})
    return 1, ""
R.gh = stub_gh
R.find_pr = lambda n: 5865
R.remote_review_prompt = lambda *a, **k: "t"
view = lambda pr: {"number": pr, "headRefName": "lane/%d-b" % (pr // 10000), "headRefOid": OIDS.get(pr, ""), "labels": [], "body": ""}
def hand(n, pr=None):
    """--cloud-review [--pr=<pr>] through cloud_job; the start is the real remote.launch with a fake terminal."""
    start = lambda k, task, cwd, take_as=None, **kw: remote.launch(k, task, cwd, run=fake_run, name=take_as)
    try: return R.cloud_job(n, "review", start=start, pr=pr, pr_view=view, pr_for=lambda k: (5865, "lane/%d" % k), prs_of=lambda k: [])
    finally: __import__("review_claim").release_mine(RUNS, "hand")      # #5578: each review ends before the next start
def heads(k): return [e["head"] for e in starts._read(k, RUNS).get("log", [])]
def steps(k): return starts._read(k, RUNS).get("steps", {})

def two_prs(k):
    """Issue k: the default PR 5865 already had 2 review starts on its head; the second PR has its own head."""
    OIDS[5865], OIDS[k * 10000] = "8" * 40, "9" * 40
    starts._write(k, {"steps": {"review@" + "8" * 12: 2}}, RUNS)
    return k * 10000

pr2 = two_prs(600)
got = hand(600, pr2)
check(got.startswith("started"), f"#5885: a capped head on one PR does not refuse a review of the other, got {got}")
check(heads(600) == ["9" * 12], f"#5885: the named PR's head is logged, got {heads(600)}")
hand(600, pr2)
try: got = hand(600, pr2)                                      # the third start on the same head of the same PR
except starts.LimitHit as e: got = e
check("LIMIT" in str(got) and not str(got).startswith("started"), f"#5885: a third review of the named PR is refused, got {got}")
check(steps(600) == {"review@" + "8" * 12: 2, "review@" + "9" * 12: 2} and len(heads(600)) == 2, f"#5885: nothing more was started, got {steps(600)} {heads(600)}")

pr2 = two_prs(601); OIDS[pr2] = ""
got = hand(601, pr2)
check(got.startswith("started") and heads(601) == [""], f"#5885: an unreadable named head is not counted on another PR, got {got} {heads(601)}")
check(steps(601) == {"review@" + "8" * 12: 2}, f"#5885: no count moved, got {steps(601)}")

pr2 = two_prs(602); got = hand(602)                            # no --pr=: the default PR, as before
check("LIMIT" in got, f"#5885: without --pr= the default PR's head is counted, got {got}")

# the other starts that are for one PR: the lane's review and test, the watchdog's resolve
class Stop(Exception): pass
def counted(k, what):
    def start(*a, **kw):
        starts.take(k, what); raise Stop
    return start
def run_step(k, step, what, call):
    pr = two_prs(k)
    try: call(pr, counted(k, what))
    except (Stop, starts.LimitHit) as e: check(isinstance(e, Stop), f"#5885: {step} of the second PR refused: {e}")
    check(heads(k) == ["9" * 12], f"#5885: {step} is counted on its own PR's head, got {heads(k)}")
run_step(603, "lane review", "review-603", lambda pr, start: R.remote_review(603, pr, "", start, None, None, None, task="t"))
run_step(604, "test", "test-604", lambda pr, start: R.remote_tester(604, pr, "T2", start, None, lambda s_: None, lambda: 0))
R.remote_resolve_prompt = lambda *a, **k: "t"
run_step(605, "resolve", "resolve-605", lambda pr, start: W.resolve_start({"n": 605, "pr": pr, "round": 1, "branch": "lane/605-b", "repo": ""}, launch=start))
run_step(606, "approver", "approver-6060000", lambda pr, start: counted(606, "approver-%d" % pr)())
os.environ["OREN_TEST"] = "1"

if fails:
    print("FAIL:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok: test_5279_pr_steps")

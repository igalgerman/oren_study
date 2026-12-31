"""#5578: every review start path (runner pass, resume, re-review, watchdog gap review, by hand) takes ONE claim keyed by PR and diff before it starts.
A second start is refused while a claim exists, or a PASS for the same diff exists (also on another head: the PASS row is then carried to the new head).
Run: python3 tools/runner/test_5578_review_claim.py"""
import os, tempfile, json, sys, time
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-5578-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import review_claim as C, review_log as RL, restfake, runner as R, watchdog as W

def diff(line, at="@@ -1,2 +1,3 @@", blob="index 111..222 100644"):
    return f"diff --git a/f.py b/f.py\n{blob}\n--- a/f.py\n+++ b/f.py\n{at}\n ctx\n+{line}\n"
D1, D1_MOVED, D2 = diff("x = 1"), diff("x = 1", "@@ -40,2 +40,3 @@", "index 333..444 100644"), diff("x = 2")
H1, H2, H3, H4 = "a" * 40, "b" * 40, "c" * 40, "d" * 40
def fresh():
    d = Path(tempfile.mkdtemp(prefix="runs-5578-")); R.RUNS = W.R.RUNS = d; return d

# --- 1. the key is the PR's diff: line numbers and blob ids do not matter; a changed line, another context line or another binary blob do
assert C.diff_key(D1, H1) == C.diff_key(D1_MOVED, H2) != C.diff_key(D2, H1)
assert C.diff_key(D1, H1) != C.diff_key(D1.replace(" ctx", " other"), H1), "the same line at another place is another diff"
binary = lambda b: f"diff --git a/i.png b/i.png\nindex 111..{b} 100644\nBinary files a/i.png and b/i.png differ\n"
assert C.diff_key(binary("222"), H1) != C.diff_key(binary("333"), H1)
built = "diff --git a/oren2/index.html b/oren2/index.html\n@@ -1 +1 @@\n+built\n"
assert C.diff_key(D1 + built, H1) == C.diff_key(D1, H1), "a rebuilt file is derived, not a new diff"
assert C.diff_key("", H1) == C.diff_key("[]", H1) != C.diff_key("", H2), "unreadable diff: keyed by the head, as before"

# --- 2. one claim per PR and diff
d = fresh()
s, key = C.take(d, 7, H1, D1, "run-5", now=1000.0); assert s == "go"
for who in ("gap", "hand", "run-5"): assert C.take(d, 7, H2, D1_MOVED, who, now=1001.0)[0] == "held", who
assert C.take(d, 7, H2, D2, "gap", now=1002.0)[0] == "go", "a new diff is reviewed"
assert C.take(d, 8, H1, D1, "gap", now=1002.0)[0] == "go", "another PR is independent"
assert C.release(d, 7, key, "gap") is False and C.release(d, 7, key, "run-5") is True
assert C.take(d, 7, H1, D1, "hand", now=1003.0)[0] == "go", "released with no verdict: may start again"
assert C.take(d, 7, H1, D1, "gap", now=1003.0 + C.TTL_S + 1)[0] == "go", "a dead claim is taken"
# the run-end release frees every claim of that run, and only those
d = fresh(); C.take(d, 7, H1, D1, "run-5"); C.take(d, 8, H1, D1, "gap")
assert C.release_mine(d, "run-5") == 1 and C.take(d, 7, H1, D1, "x")[0] == "go" and C.take(d, 8, H1, D1, "x")[0] == "held"
# a local (in-process) reviewer died with its run: the same run may start again, others still wait
d = fresh(); C.take(d, 7, H1, D1, "run-5", local=True)
assert C.take(d, 7, H1, D1, "gap")[0] == "held" and C.take(d, 7, H1, D1, "run-5", local=True)[0] == "go"

# --- 3. a PASS for the same diff refuses every later start, also on another head; the row is carried so the merge gate reads it
d = fresh(); C.take(d, 7, H1, D1, "gap", now=1000.0)
RL.record(7, H1, "opus", "high", "review", "pass", d, now=2000)
for who in ("gap", "hand", "run-5"): assert C.take(d, 7, H2, D1_MOVED, who)[0] == "pass", who
assert RL.opus_pass(7, H2, d), "carried to the new head"
assert C.take(d, 7, H3, D2, "gap")[0] == "go", "a PASS of another diff is no cover"
d = fresh(); RL.record(7, H1, "sonnet", "medium", "review", "notes", d)
assert C.take(d, 7, H1, D1, "hand")[0] == "pass" and not RL.opus_pass(7, H1, d), "any PASS of this head refuses; no model is upgraded"
assert C.take(d, 7, H2, D1, "hand")[0] == "pass" and RL.pass_on_head(7, H2, d) == "notes" and not RL.opus_pass(7, H2, d)
# a FIX frees the claim (no release call needed) and is no PASS: a fix of the PR text alone is reviewed again
d = fresh(); C.take(d, 7, H1, D1, "gap", now=1000.0); RL.record(7, H1, "opus", "high", "review", "fix", d, now=2000)
assert C.take(d, 7, H1, D1, "run-5", now=2001.0)[0] == "go"
RL.record(7, H1, "", "", "review", "none", d, now=2002)
assert C.take(d, 7, H1, D1, "gap", now=2003.0)[0] == "held", "a 'no verdict' row ends no claim"
assert C.take("/proc/nope/x", 1, H1, D1, "x")[0] == "go" and C.take(d, 1, "", "", "x")[0] == "go", "never raises: any doubt = review"

# --- 4. by hand (runner.py <n> --cloud-review)
sv = R.pr_diff, R.head_oid_live, R.hand_review_note
R.pr_diff = lambda pr: D1; R.head_oid_live = lambda pr: H1; R.hand_review_note = lambda *a, **k: True
started = []
view = lambda p: {"number": p, "headRefName": "lane/9", "body": "Fixes #9", "headRefOid": H1, "labels": []} if R.cur_repo() == R.REPO else None      # #6801: asked in every repo; this PR is the factory's
hand = lambda ok=True: R.cloud_job(9, "review", pr=70, pr_view=view, start=lambda *a, **k: started.append(a) or {"ok": ok, "url": "u", "error": "e"})
d = fresh()
assert hand(ok=False).startswith("cloud start failed") and hand().startswith("started"), "a failed start leaves no claim"
assert hand().startswith("refused") and len(started) == 2, "second hand start of the same diff"
d = fresh(); C.take(d, 70, H1, D1, "run-9")
assert hand().startswith("refused") and len(started) == 2, "a running lane review holds it"
d = fresh(); RL.record(70, H1, "opus", "high", "review", "pass", d)
assert "PASS" in hand() and len(started) == 2
def boom(*a, **k): raise RuntimeError("x")
d = fresh()
try: R.cloud_job(9, "review", pr=70, pr_view=view, start=boom)
except RuntimeError: pass
assert hand().startswith("started"), "a start that raised leaves no claim"
R.pr_diff, R.head_oid_live, R.hand_review_note = sv

# --- 4b. #6546: a hand / gap review that ends blocked (RESULT: STUCK on the issue) or whose start is cancelled frees its claim at once
import hand_review as HR, remote
def who_says(body): return {"author": {"login": "igalgerman"}, "createdAt": "2099-01-01T00:00:00Z", "body": body}
for how in ("hand", "gap"):
    d = fresh(); C.take(d, 70, H1, D1, how); HR.note(70, H1, 9, "opus", "high", how, runs=d)
    for quiet_note in ("STATUS: review running", "RESULT: STUCK the build is red", "RESULT: STUCK review of PR #71: refused"):
        HR.settle_pending(lambda p: ([], H1), runs=d, issue_read=lambda n: [who_says(quiet_note)])
        assert C.take(d, 70, H1, D1, "x")[0] == "held", (how, quiet_note)
    HR.settle_pending(lambda p: ([], H1), runs=d, issue_read=lambda n: [who_says("RESULT: STUCK review of PR #70: the post was refused")] if n == 9 else [])
    assert C.take(d, 70, H1, D1, "x")[0] == "go" and (70, H1) in HR.dead(d) and not HR.pending(d), how
sv_d = R.pr_diff, R.head_oid_live, R.skip_model_run, W.alarm, W.locked_issues, W._pl_read, W.log, R.gh
R.gh = lambda *a, **k: (0, "[]"); R.pr_diff = lambda p: D1; R.skip_model_run = lambda *a, **k: ""; R.head_oid_live = lambda p: H1
W.alarm = lambda *a, **k: None; W.locked_issues = lambda: set(); W.log = lambda *a, **k: None
gp = dict(number=900, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=[dict(name="build", conclusion="SUCCESS", status="COMPLETED")], updatedAt="2026-12-01T00:00:00Z",
          createdAt="2026-12-01T00:00:00Z", headRefName="lane/90", headRefOid=H1, body="Fixes #90", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
W._pl_read = lambda fields: (0, json.dumps([gp]))
def cancelled(*a, **k): raise remote.StepCancelled("abandoned")
d = fresh()
try: W.review_gap_tick(now=1e10, ts=[], launch=cancelled, seen_path=Path(tempfile.mkdtemp()) / "seen.json")
except remote.StepCancelled: pass
assert C.take(d, 900, H1, D1, "hand")[0] == "go", "a cancelled gap start leaves no claim"
R.pr_diff, R.head_oid_live, R.skip_model_run, W.alarm, W.locked_issues, W._pl_read, W.log, R.gh = sv_d

# --- 4c. #6546: a live fix round started by hand (its fix lock) is a fix run: the red PR is not "no fix run" (PR 6414)
import fixlock, stuck_wire as SW
red = dict(number=64, state="OPEN", isDraft=False, labels=[], headRefName="lane/6", headRefOid=H1, body="Fixes #6", mergeable="MERGEABLE", createdAt="2026-12-01T00:00:00Z",
           commits=[{"committedDate": "2026-12-01T00:00:00Z"}], statusCheckRollup=[], comments=[who_says("VERDICT: FIX\n- a.py:1 wrong")])
def busy(): return [r["fix_busy"] for r in SW.pr_rows(W, {"prs": [red]}, 1e10, {}, []) if r["kind"] == "red"]
d = fresh(); assert busy() == [False], busy()
assert fixlock.take(6, H1, "cloud-fix by hand")[0]
assert busy() == [True], "the hand fix round counts"
assert fixlock.running(6, H2) is False and fixlock.running(6, H1, now=time.time() + fixlock.LIMIT_S + 1) is False, "another head or a dead round does not"

# --- 5. watchdog gap review
ok = [dict(name="build", conclusion="SUCCESS", status="COMPLETED")]
pr = dict(number=900, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=ok, updatedAt="2026-12-01T00:00:00Z", createdAt="2026-12-01T00:00:00Z",
          headRefName="lane/90", headRefOid=H2, body="Fixes #90", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
launched = []
sv = R.gh, R.pr_diff, R.head_oid_live, R.skip_model_run, R.hand_review_note, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log
R.gh = lambda *a, **k: (0, "[]"); R.pr_diff = lambda p: D1; R.head_oid_live = lambda p: pr["headRefOid"]; R.skip_model_run = lambda *a, **k: ""; R.hand_review_note = lambda *a, **k: True
W.alarm = lambda *a, **k: None; W.windows = lambda: []; W.locked_issues = lambda: set(); W.log = lambda *a, **k: None
W._pl_read = lambda fields: (0, json.dumps([pr]))
seen = Path(tempfile.mkdtemp()) / "seen.json"
tick = lambda: W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: launched.append(a) or {"ok": True}, seen_path=seen)
d = fresh(); C.take(d, 900, H1, D1, "run-90")
tick(); assert launched == [], "held by the lane review of the same diff (another head)"
RL.record(900, H1, "opus", "high", "review", "pass", d)
tick(); assert launched == [] and RL.opus_pass(900, H2, d), "a held head is asked again, and then gets the carried PASS"
d = fresh(); seen.unlink(missing_ok=True); tick(); tick()
assert len(launched) == 1 and C.take(d, 900, H2, D1, "hand")[0] == "held", "the gap review holds the claim"
R.gh, R.pr_diff, R.head_oid_live, R.skip_model_run, R.hand_review_note, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log = sv

# --- 6. the runner's own pass and its resume (process_locked)
N, PR = 61, 610
quiet = lambda *a, **k: None
R.gh = lambda *a, **k: (0, '{"comments": []}'); R.run = restfake.wrap(lambda cmd, *a, **k: (0, '{"comments": []}'))
for name in ("set_where", "set_labels", "remove_worktree", "close_windows", "stat", "mech_update", "no_review_mark", "mark_pass", "clear_pass"): setattr(R, name, quiet)
R.fresh_remote = lambda force=False: R.remote
R.remote.pr_where = lambda n, run=None: (PR, f"lane/{n}", R.repos.INFRA)
R.find_pr = lambda n: PR; R.ensure_pr_ready = lambda n, r: PR; R.head_oid = lambda p: H1; R.head_oid_live = lambda p: H1; R.pr_diff = lambda p: D1
R.follow_open_pr = lambda n, p, log: p
R.skip_model_run = lambda *a, **k: ""; R.tests_gate = lambda *a, **k: None
reviews, tested, blocked = [], [], []
R.block = lambda *a, **k: blocked.append(a)
def fake_review(n, pr_, rred, start, *a, **k):
    reviews.append(start(n, "task", "."))
    raise R.Blocked("stop after the review start")
R.remote_review = fake_review
R.remote.start = lambda *a, **k: {"ok": True, "url": "real"}
class Tester:
    def gate(self, *a, **k): tested.append(1); raise R.Blocked("stop at the tester")
R.fresh_tester = lambda: Tester()
for resume in ("review", "merge"):          # a resume at merge on a moved head falls back to the review start
    def run(s=resume):
        R.set_resume(N, s, "VERDICT: PASS", H4)      # #6612: only a stored resume file is taken
        return R.process_locked({"number": N, "labels": ["pack"]}, "remote")
    d = fresh(); reviews.clear(); tested.clear()
    run(); assert [r["url"] for r in reviews] == ["real"], (resume, reviews, blocked)
    d = fresh(); reviews.clear(); C.take(d, PR, H2, D1, "gap")
    run(); assert len(reviews) == 1 and "url" not in reviews[0], (resume, "held: waits for that verdict, starts nothing", reviews)
    d = fresh(); reviews.clear(); tested.clear(); C.take(d, PR, H2, D1, "gap"); RL.record(PR, H2, "opus", "high", "review", "pass", d)
    run(); assert reviews == [] and tested == [1] and RL.opus_pass(PR, H1, d), (resume, "PASS of the same diff: no review", reviews, blocked)

# --- 7. the re-review of a moved head at merge takes the same claim; a run's claims end with the run
src = (Path(__file__).parent / "runner.py").read_text(encoding="utf-8")
blk = src.split("if outcome[0] == \"failed\" and outcome[1] in (8, 9):", 1)[1].split("kind_, text_, extra_ = parse_verdict(verdict)", 1)[0]
assert blk.index("review_start(") < blk.index("cloud_review("), "re-review: claim before the start"
assert "release_mine" in src.split("def process_one(", 1)[1].split("\ndef ", 1)[0]
print("OK test_5578_review_claim")

"""#4611: a PR that already has an Opus PASS and then only gets clean merges of main must cost ZERO model runs on every path (process() review, watchdog gap
review, Opus approver), and a head held for the approver is not released (no retry run) while that approver works.
Replay: PASS head, then 3 main-merge heads -> no review start, no approver start, no gap review; a head with a change of its own still runs.
Run: python3 tools/runner/test_4611_main_only_no_model.py"""
import os, tempfile, subprocess, sys, json
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import review_cut as RC, review_log as RL, runner as R, watchdog as W

# --- a real git repo: main moves, the PR branch merges main three times, then gets a change of its own
repo = Path(tempfile.mkdtemp(prefix="m4611-"))
def g(*a):
    p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); assert p.returncode == 0, (a, p.stderr); return p.stdout.strip()
def git(a): p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
def w(n, s): (repo / n).parent.mkdir(parents=True, exist_ok=True); (repo / n).write_text(s)
def c(m): g("add", "-A"); g("commit", "-qm", m); return g("rev-parse", "HEAD")
g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
w("pr.txt", "one\ntwo\nthree\n"); w("other.txt", "0\n"); c("base")
g("checkout", "-q", "-b", "lane"); w("pr.txt", "one\ntwo\nthree\nPR-LINE\n"); H1 = c("pr change")
heads = []
for i in (1, 2, 3):
    g("checkout", "-q", "main"); w("other.txt", f"{i}\n"); c(f"main moves {i}")
    g("checkout", "-q", "lane"); g("merge", "-q", "--no-edit", "main"); heads.append(g("rev-parse", "HEAD"))
H2, H3, H4 = heads
w("pr.txt", "one\ntwo\nthree\nPR-LINE\nMORE\n"); H5 = c("own change")

PR, N = 4579, 3710
RL.record(PR, H1, "opus", "high", "review", "pass", RUNS)
ON = {}

# 1. the one rule: every main-merge head (the PASS carries along the chain) is skipped; a head with a change of its own is not
for h in (H2, H3, H4):
    assert RC.skip_head(PR, h, RUNS, ON, lambda: git, "main") == "main-merge", h
    assert RL.opus_pass(PR, h, RUNS), "the merge gate reads the carried row"
assert RC.skip_head(PR, H4, RUNS, ON, lambda: git, "main") == "same-head", "the carried row is a verdict on that head"
assert RC.skip_head(PR, H5, RUNS, ON, lambda: git, "main") == "", "a head with a change of its own is reviewed"
assert RC.skip_head(PR, H3, RUNS, {"review_cut": False}, lambda: git, "main") == "", "flag off = today"
def boom(): raise AssertionError("no old PASS: no git question")
assert RC.skip_head(99, H2, RUNS, ON, boom, "main") == "", "no PASS at all: nothing to compare, no git"
RL.record(98, H1, "sonnet", "medium", "review", "pass", RUNS)
assert RC.skip_head(98, H2, RUNS, ON, lambda: git, "main") == "", "a Sonnet PASS never carries"
assert RC.skip_head(98, H1, RUNS, ON, boom, "main", opus_only=True) == "", "opus_only: a same-head Sonnet PASS is no cover (the approver looks first)"

# fresh log for the path replays (the chain above carried rows)
RUNS2 = tempfile.mkdtemp(prefix="runs-test2-"); R.RUNS = Path(RUNS2); W.R.RUNS = Path(RUNS2)
RL.record(PR, H1, "opus", "high", "review", "pass", RUNS2)

# 2. runner.skip_model_run (the hook of the process() review, the approver and the gap review): why text for a skip, '' for own changes
g("update-ref", "refs/remotes/origin/main", "main")
def fake_run(cmd, cwd=None, log=None, **k):
    if cmd[:2] == ["git", "fetch"]: return 0, ""
    p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
R.run = fake_run; R.gh = lambda *a, **k: (0, json.dumps({"headRefName": "lane", "files": [{"path": "pr.txt"}], "labels": [], "body": "Fixes #%d" % N}))
R.MAIN_CHECKOUT = repo; R.REMOTE = "origin"; R.BRANCH = "main"
R.pr_field = lambda out, f: json.loads(out)[f]
for h in (H2, H3, H4):
    assert R.skip_model_run(PR, h) == "main-merge", h
assert R.skip_model_run(PR, H5) == "", "a head with a change of its own"

# 3. approver start: zero starts for a main-merge head, one for a head with a change of its own
starts = []
R.remote.start = lambda *a, **k: starts.append(k.get("name")) or {"ok": True}
R._approver_files = lambda pr, log=None: (["pr.txt"], "")
for h in (H2, H3, H4):
    assert R._approver_ask(PR, h, [N], {"labels": []}, None) is False
assert starts == [], starts
assert R._approver_ask(PR, H5, [N], {"labels": []}, None) is True and starts == [f"approver-{PR}"], starts

# 4. watchdog gap review: a green PR whose head is only main merges on a PASS gets no cloud review, and the log says so
ok = [dict(name="build", conclusion="SUCCESS", status="COMPLETED")]
pr = dict(number=PR, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=ok, updatedAt="2026-12-01T00:00:00Z", createdAt="2026-12-01T00:00:00Z",
          headRefName="lane/%d" % N, headRefOid=H2, body="", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
launched, logged = [], []
sv = W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run
W.R.gh = lambda *a, **k: (0, "[]"); W.alarm = lambda *a, **k: None; W.windows = lambda: []; W.locked_issues = lambda: set()
W._pl_read = lambda fields: (0, json.dumps([pr])); W.log = lambda t, *a, **k: logged.append(t)
W.R.skip_model_run = lambda pr_, sha, log=None, git_factory=None, opus_only=False: "main-merge" if sha in (H2, H3, H4) else ""
d = Path(tempfile.mkdtemp())
try:
    for h in (H2, H3, H4):
        pr["headRefOid"] = h
        W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: launched.append(a) or {"ok": True}, seen_path=d / "seen.json")
    assert launched == [], launched
    assert sum("main-merge" in t and "no review" in t for t in logged) == 3, logged
    pr["headRefOid"] = H5
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: launched.append(a) or {"ok": True}, seen_path=d / "seen.json")
    assert len(launched) == 1, "a head with a change of its own still gets its review"
finally: W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run = sv

# 5. a head held for the approver is NOT released while that approver works (no retry run); released when no approver runs for it
import importlib
n = 61; HX = "f" * 40
R.BEHIND_BY = lambda pr_, sha: 3
R.APPROVER_STUCK = lambda *a: ""
R.merge_ok_hold(n, R.MergeOkWaiting("x", pr=PR, sha=HX, issues=[n], model=True))
R._approver_code = lambda pr_, head, issues: "0123456789abcdef"
assert R.held_merge_ok(n, {"sha": HX}) is True, "the approver runs for this head: held, no retry run"
assert R._resume_file(n, "merge_ok_hold").exists()
R._approver_code = lambda pr_, head, issues: ""
assert R.held_merge_ok(n, {"sha": HX}) is False, "no approver asked yet: main is merged first (#3830)"
print("OK")

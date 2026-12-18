"""#4633: a PR head that is only clean main merges on an Opus-PASSed head gets its carry row in the watchdog pass with NO lane, start or model,
also when its issue is parked (blocked+manual) and the governor has 0 lanes (week brake). Replay: PASS head, one main-merge head, issue labelled blocked+manual.
Run: python3 tools/runner/test_4633_main_only_carry_tick.py"""
import os, tempfile, subprocess, sys, json
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import review_log as RL, runner as R, watchdog as W

repo = Path(tempfile.mkdtemp(prefix="m4633-"))
def g(*a):
    p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); assert p.returncode == 0, (a, p.stderr); return p.stdout.strip()
def w(n, s): (repo / n).write_text(s)
def c(m): g("add", "-A"); g("commit", "-qm", m); return g("rev-parse", "HEAD")
g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
w("pr.txt", "one\n"); w("other.txt", "0\n"); c("base")
g("checkout", "-q", "-b", "lane"); w("pr.txt", "one\nPR\n"); H1 = c("pr change")
g("checkout", "-q", "main"); w("other.txt", "1\n"); c("main moves")
g("checkout", "-q", "lane"); g("merge", "-q", "--no-edit", "main"); H2 = g("rev-parse", "HEAD")
w("pr.txt", "one\nPR\nMORE\n"); H3 = c("own change")
g("update-ref", "refs/remotes/origin/main", "main")

PR, N = 4604, 4486
RL.record(PR, H1, "opus", "high", "review", "pass", RUNS)
def fake_run(cmd, cwd=None, log=None, **k):
    if cmd[:2] == ["git", "fetch"]: return 0, ""
    p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
R.run = fake_run; R.MAIN_CHECKOUT = repo; R.REMOTE = "origin"; R.BRANCH = "main"
R.pr_field = lambda out, f: json.loads(out)[f]
starts = []
R.remote.start = lambda *a, **k: starts.append(a) or {"ok": True}
R.remote.launch = lambda *a, **k: starts.append(a) or {"ok": True}
pr = dict(number=PR, isDraft=False, headRefName="lane/%d" % N, headRefOid=H2, body="Fixes #%d" % N, labels=[{"name": "blocked"}, {"name": "manual"}])
R.gh = lambda *a, **k: (0, json.dumps({"headRefName": "lane"}))
W.R.gh = R.gh
W._pl_read = lambda fields: (0, json.dumps([pr]))
logged = []; W.log = lambda t, *a, **k: logged.append(t)
d = Path(tempfile.mkdtemp())

assert not RL.opus_pass(PR, H2, RUNS)
W.main_only_carry_tick(seen_path=d / "seen.json")
assert RL.opus_pass(PR, H2, RUNS), "carry row written for the main-merge head of a parked issue"
assert starts == [], "no model start"
assert any("#4633" in t and H2[:7] in t for t in logged), logged

pr["headRefOid"] = H3
W.main_only_carry_tick(seen_path=d / "seen.json")
assert not RL.opus_pass(PR, H3, RUNS), "a head with a change of its own is not carried"
assert starts == []
pr["isDraft"] = True; pr["headRefOid"] = H2
print("OK")

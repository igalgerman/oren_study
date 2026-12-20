"""#4611 part 2: a PR held for the owner's merge-OK that is not dirty gets no retry run. Replay: held head H1 (gate closed), then 3 heads that only
merged main -> the hold moves along with the head, open_pr_resumes starts nothing (zero runs, no resolver). Released as before: a head with a change of
its own, a CONFLICTING (dirty) PR, an own red check (#3492). Red checks that are all red on main stay held (a resolver cannot fix main, #4842).
Run: python3 tools/runner/test_4611_held_no_retry.py"""
import os, tempfile, subprocess, sys, json
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, mechsync

# --- a real git repo: the PR branch merges main three times, then gets a change of its own
repo = Path(tempfile.mkdtemp(prefix="h4611-"))
def g(*a):
    p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); assert p.returncode == 0, (a, p.stderr); return p.stdout.strip()
def git(a): p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
def w(n, s): (repo / n).write_text(s)
def c(m): g("add", "-A"); g("commit", "-qm", m); return g("rev-parse", "HEAD")
g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
w("pr.txt", "one\n"); w("other.txt", "0\n"); c("base")
g("checkout", "-q", "-b", "lane"); w("pr.txt", "one\nPR-LINE\n"); H1 = c("pr change")
heads = []
for i in (1, 2, 3):
    g("checkout", "-q", "main"); w("other.txt", f"{i}\n"); c(f"main moves {i}")
    g("checkout", "-q", "lane"); g("merge", "-q", "--no-edit", "main"); heads.append(g("rev-parse", "HEAD"))
H2, H3, H4 = heads
w("pr.txt", "one\nPR-LINE\nMORE\n"); H5 = c("own change")

asked = []
R.HELD_MAIN_ONLY = lambda pr, old, new: asked.append((old, new)) or mechsync.only_main_moved(git, old, new, "main")
R.CFG["merge_ok_hold"] = True
gate = []
R.MERGE_OK = lambda pr, sha, issues: gate.append(sha) or "closed"
R.MERGE_OK_POST = lambda *a, **k: None
R.MAIN_RED = lambda: ["flaky-on-main"]

class E: unreadable = False; pr = 4602; sha = H1; issues = [4425]; model = False; kind = ""
N = 4425
def info(sha, **k): return {"pr": 4602, "sha": sha, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "review": "", "test": "", "ci_red": [], **k}
def hold(): return json.loads(R._resume_file(N, "merge_ok_hold").read_text(encoding="utf-8"))

# 1. the replay: held on H1, then 3 main-merge heads -> no start at all, the hold follows the head, the gate is read for the new head
assert R.merge_ok_hold(N, E) is True
for h in (H2, H3, H4):
    assert R.open_pr_resumes([{"number": N}], lambda n, h=h: info(h)) == [], f"a held PR whose head {h[:7]} only merged main must not start"
    assert hold()["sha"] == h, "the hold moves to the new head"
    assert gate[-1] == h, "the owner gate is read for the new head (merge_ok.carry keeps an owner yes)"
    assert R.pr_waits(N, lambda n, h=h: info(h)) is True, "takes no lane slot"
assert not R._resume_file(N, "resume").exists(), "no resume step stored: no run"

# 2. a head with a change of its own: released (the review / merge step must look at it)
assert R.held_merge_ok(N, info(H5)) is False and not R._resume_file(N, "merge_ok_hold").exists()

# 3. a dirty (CONFLICTING) PR: released, the resolver has real work
E.sha = H1; R.merge_ok_hold(N, E); n0 = len(asked)
assert R.held_merge_ok(N, info(H2, mergeable="CONFLICTING")) is False and not R._resume_file(N, "merge_ok_hold").exists()
assert len(asked) == n0, "a dirty PR needs no git question"

# 4. red checks: all red on main -> still held (no resolver for main's red); an own red check -> released (#3492)
R.merge_ok_hold(N, E)
assert R.held_merge_ok(N, info(H1, ci_red=["flaky-on-main"])) is True, "red only from main: stays held"
assert R.held_merge_ok(N, info(H1, ci_red=["flaky-on-main", "tools"])) is False, "an own red check: the fix run"

# 5. unreadable git (any doubt): released as before
R.merge_ok_hold(N, E)
def boom(*a): raise RuntimeError("no git")
R.HELD_MAIN_ONLY = boom
assert R.held_merge_ok(N, info(H2)) is False, "doubt = released (old behaviour)"

# 6. an approver (model) hold is not changed by this rule (#3830 / #4806 own it): a moved head still releases it
class EM(E): model = True
R.HELD_MAIN_ONLY = lambda pr, old, new: True
R.merge_ok_hold(N, EM)
assert R.held_merge_ok(N, info(H2)) is False
print("ok #4611 held PR: main-only heads start nothing")

"""#4356 token cut 4: reviewer packet = diff + Acceptance; same head skipped; clean main merge skipped; a changed head reviewed; flag restores today.
Run: python3 tools/runner/test_review_cut.py"""
import os, tempfile, subprocess, sys
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import review_cut as RC, review_log as RL, view, runner as R

ON, OFF = {}, {"review_cut": False}
# 1. packet: Acceptance only (no comments), whole thread with the flag off
issue = {"number": 9, "title": "T", "body": "intro\n\n## Acceptance\n- a\n- b\n\nOut of scope: x\n\n## Notes\nsecret-notes\n", "author": {"login": "igalgerman"}}
a = view.acceptance(issue)
assert "- a" in a and "- b" in a and "Out of scope" in a and "secret-notes" not in a and "intro" not in a, a
assert "intro" in view.acceptance({**issue, "body": "intro only"}), "no Acceptance section: the whole body"
for fn in (R.remote_review_prompt,):   # the local-window prompt reads `gh issue view` (local lanes are 0)
    on = fn(9, 3); assert "view.py acceptance 9" in on, fn
R.credit_review.helper_py = lambda: "python3"
assert "view.py acceptance 9" in R.api_review_prompt(9, 3)
saved = dict(R.CFG); R.CFG["review_cut"] = False
try: assert "view.py acceptance" not in R.remote_review_prompt(9, 3) and "view.py issue 9" in R.remote_review_prompt(9, 3), "flag off = today's prompt"
finally: R.CFG.clear(); R.CFG.update(saved)

# 2. same head skipped, changed head reviewed, FIX head not skipped, flag off reviews again
H1, H2, H3 = "a" * 40, "b" * 40, "c" * 40
RL.record(5, H1, "opus", "medium", "review", "pass", RUNS)
RL.record(5, H3, "opus", "medium", "review", "fix", RUNS)
assert RC.skip_same_head(5, H1, RUNS, ON) == "pass"
assert RC.skip_same_head(5, H2, RUNS, ON) == "", "changed head is reviewed"
assert RC.skip_same_head(5, H3, RUNS, ON) == "", "a FIX head is never skipped"
assert RC.skip_same_head(5, H1, RUNS, OFF) == "", "flag off: reviewed again"
assert RL.opus_pass(5, H1, RUNS), "merge gate still reads the Opus medium+ PASS row"
assert RC.skip_same_head(5, "", RUNS, ON) == ""

# 3. clean main merge skipped (carried row, merge gate satisfied); own change not; non-Opus PASS not; flag off not
repo = Path(tempfile.mkdtemp(prefix="rc-"))
def g(*a):
    p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); assert p.returncode == 0, (a, p.stderr); return p.stdout.strip()
def git(a): p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
def w(n, s): (repo / n).parent.mkdir(parents=True, exist_ok=True); (repo / n).write_text(s)
def c(m): g("add", "-A"); g("commit", "-qm", m); return g("rev-parse", "HEAD")
g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
w("pr.txt", "one\ntwo\nthree\n"); w("other.txt", "x\n"); base = c("base")
g("checkout", "-q", "-b", "lane"); w("pr.txt", "one\ntwo\nthree\nPR-LINE\n"); old = c("pr change")
g("checkout", "-q", "main"); w("other.txt", "y\n"); c("main moves")
g("checkout", "-q", "lane"); g("merge", "-q", "--no-edit", "main"); merged = g("rev-parse", "HEAD")
w("pr.txt", "one\ntwo\nthree\nPR-LINE\nMORE\n"); changed = c("own change")
RL.record(6, old, "opus", "medium", "review", "pass", RUNS)
assert RC.skip_main_merge(6, old, merged, RUNS, ON, git, "main") is True
assert RL.opus_pass(6, merged, RUNS), "carried row: the merge gate's Opus PASS covers the merged head"
assert RC.skip_main_merge(6, old, changed, RUNS, ON, git, "main") is False, "a head with a change of its own is reviewed"
RL.record(7, old, "sonnet", "medium", "review", "pass", RUNS)
assert RC.skip_main_merge(7, old, merged, RUNS, ON, git, "main") is False, "no Opus PASS on the old head: no skip"
RL.record(8, old, "opus", "medium", "review", "pass", RUNS)
assert RC.skip_main_merge(8, old, merged, RUNS, OFF, git, "main") is False, "flag off"
print("OK")

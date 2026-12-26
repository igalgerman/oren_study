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

# #4858: A/B switch review_one_context (default OFF): one context, Acceptance list + diff pasted in, built files dropped, over the cap not pasted
assert RC.one_context({}) is False and RC.one_context({"review_one_context": True}) is True
D = ("diff --git a/tools/x.py b/tools/x.py\n+NEWLINE-X\n"
     "diff --git a/oren2/index.html b/oren2/index.html\n+BUILT-LINE\n"
     "diff --git a/oren2/cf/public/index.html b/oren2/cf/public/index.html\n+BUILT-2\n")
t1 = RC.one_context_text("ACC-LIST", D)
assert "ONE CONTEXT" in t1 and "sub-agent" in t1 and "Standards" in t1 and "Spec" in t1 and "ACC-LIST" in t1 and "NEWLINE-X" in t1, t1
assert "BUILT-LINE" not in t1 and "BUILT-2" not in t1, "built files dropped"
t2 = RC.one_context_text("ACC-LIST", "diff --git a/a b/a\n+" + "x" * 100, cap=50)
assert "ACC-LIST" in t2 and "xxxx" not in t2 and "gh pr diff" in t2, "over the cap: not pasted, the reviewer reads it itself"
t3 = RC.one_context_text("ACC-LIST", None)
assert "ACC-LIST" in t3 and "DIFF ===" not in t3, "a delta re-review (diff None): no full diff"
# the prompt: off = byte-for-byte today; on = the block is added; a light review is unchanged
R.pr_diff = lambda pr: D
R.gh = lambda *a, **k: (0, '{"number": 9, "title": "T", "body": "## Acceptance\\n- ACC-ONE\\n", "author": {"login": "igalgerman"}}') if a[:2] == ("issue", "view") else (0, "")
_cfg = dict(R.CFG)
R.CFG.pop("review_one_context", None); off = R.remote_review_prompt(9, 3, "", {})
R.CFG["review_one_context"] = True; on = R.remote_review_prompt(9, 3, "", {})
assert "ONE CONTEXT" not in off and on.startswith(off) and "ONE CONTEXT" in on and "ACC-ONE" in on and "NEWLINE-X" in on, on[-800:]
sent = []
def start(n, task, cwd):
    sent.append(task)
    return {"ok": True}
def verdict():
    return {"state": "done", "line": "VERDICT: PASS", "body": "VERDICT: PASS\nTOKENS: input=7 output=2 cache_read=30"}
R.remote_review(9, 3, "", start, verdict, lambda _: None, lambda: 0, task=on)
assert sent == [on] and on.count(R.TOKEN_NOTE) == 1, "launch preserves the context suffix and sends the token instruction once"
assert "ONE CONTEXT" not in R.remote_review_prompt(9, 3, "", {"light": True})
dl = R.remote_review_prompt(9, 3, "pts", {"delta": "\nDELTA-TEXT"})
assert "ONE CONTEXT" in dl and "NEWLINE-X" not in dl and "DELTA-TEXT" in dl, "delta re-review: no full diff"
R.CFG.clear(); R.CFG.update(_cfg)
print("OK #4858 one-context A/B switch")

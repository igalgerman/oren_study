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

# #6574: an unfinished review on the intermediate head cannot hide its earlier FIX.
import script_heads as SH
RL.record(28, H1, "opus", "medium", "review", "pass", RUNS)
RL.record(28, H2, "opus", "medium", "review", "fix", RUNS)
RL.record(28, H2, "opus", "medium", "rereview", "", RUNS)
SH.note(H1, H2, "main", runs=RUNS)
SH.note(H2, H3, "fix", all_points=False, runs=RUNS)
assert RC.skip_head(28, H3, RUNS, ON, lambda: lambda args: (1, ""), "main") == ""
assert not RL.opus_pass(28, H3, RUNS)
# 'none' is what the runner logs when no verdict came: it must not hide the FIX either.
RL.record(29, H1, "opus", "medium", "review", "pass", RUNS)
RL.record(29, H2, "opus", "medium", "review", "fix", RUNS)
RL.record(29, H2, "opus", "medium", "rereview", "none", RUNS)
assert RC.skip_head(29, H3, RUNS, ON, lambda: lambda args: (1, ""), "main") == ""
assert not RL.opus_pass(29, H3, RUNS)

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

# 4. #5719: a head the runner's own scripts made (recorded in script_heads) keeps the PASS; the same commit with no record is a model change
def on(parent, text, msg="fix"): g("checkout", "-q", "--detach", parent); w("pr.txt", text); return c(msg)
def skip(pr, new): return RC.skip_head(pr, new, RUNS, ON, lambda: git, "main")
def passed(pr): RL.record(pr, old, "opus", "medium", "review", "pass", RUNS)
fixed = on(merged, "one\ntwo\nthree\nPR-WORD\n", "Fix round by script, no model (#4338)")
passed(20); assert skip(20, fixed) == "", "no record: a commit message proves nothing"
SH.note(merged, fixed, "fix", True, RUNS)
passed(21); assert skip(21, fixed) == "main-merge" and RL.opus_pass(21, fixed, RUNS), "a clean main merge, then a script fix"
passed(22); assert skip(22, on(fixed, "one\ntwo\nthree\nMODEL\n")) == "", "a model change on top of a script head is reviewed"
below = on(changed, "one\ntwo\nthree\nPR-LINE\nMORE\nX\n"); SH.note(changed, below, "fix", True, RUNS)
passed(23); assert skip(23, below) == "", "a model change below a script head is reviewed"
# a FIX on the way: only the script fix that did ALL its points answers it
passed(24); RL.record(24, merged, "opus", "medium", "review", "fix", RUNS); assert skip(24, fixed) == "main-merge"
part = on(merged, "one\ntwo\nthree\nPART\n"); SH.note(merged, part, "fix", False, RUNS)
passed(25); RL.record(25, merged, "opus", "medium", "review", "fix", RUNS); assert skip(25, part) == "", "points are left"
# a review that ended with no verdict after the FIX hides nothing: the FIX still counts, and a script that did all of it still answers it
for pr, none in ((28, "none"), (29, "")):
    passed(pr); RL.record(pr, merged, "opus", "medium", "review", "fix", RUNS); RL.record(pr, merged, "opus", "medium", "review", none, RUNS)
    assert skip(pr, part) == "" and skip(pr, fixed) == "main-merge", (none, "a row with no verdict must not hide the FIX")
passed(26); RL.record(26, merged, "opus", "medium", "review", "purple", RUNS); assert skip(26, fixed) == "", "an owner question is not answered by a script"
RL.record(27, old, "sonnet", "medium", "review", "pass", RUNS); assert skip(27, fixed) == "", "a Sonnet PASS never carries"
import mechsync as MS
assert not MS.only_main_moved(git, old, fixed, "main"), "the test the approver and the owner's yes carry by is unchanged"
# the count: a model review of a script-made head with a PASS below it; carried rows are no review
SH.note(old, merged, "main", runs=RUNS); n0 = SH.count(RUNS, 0); RL.record(21, fixed, "opus", "medium", "review", "pass", RUNS); assert SH.count(RUNS, 0) == n0 + 1, (n0, SH.count(RUNS, 0))
# a run that waited for another start's review logs its verdict for the new head: one review, not a repeat; the line names what it counted
RL.record(40, old, "opus", "medium", "review", "pass", RUNS); n1 = SH.count(RUNS, 0)
R.RUNS, _runs = Path(RUNS), R.RUNS; R.record_review(40, merged, {"model": "opus", "effort": "medium", "joined": True}, "review", "pass", 40); R.RUNS = _runs
assert RL.rows(RUNS)[-1].get("joined") is True and SH.count(RUNS, 0) == n1, "a joined review is no second review"
assert f"PR 21 {fixed[:7]}" in SH.line(RUNS, 0, 48) and "PR 40" not in SH.line(RUNS, 0, 48), SH.line(RUNS, 0, 48)
assert SH.main(["count", "--hours", "48"]) == 0 and SH.main(["--bogus"]) == 2
print("ok #5719 a script-made head keeps the PASS, a model change does not")

# #4858 / #5615: the A/B switch review_one_context: on = odd PR numbers get ONE context (the Acceptance list pasted in, never the diff), even ones today's review
import json, review_trial as RT
TRIAL = {"review_one_context": True}
assert not RC.one_context({}, 3, RUNS) and not RC.one_context({"review_one_context": False}, 3, RUNS), "off = today's review for every PR"
assert RC.one_context(TRIAL, 3, RUNS) and not RC.one_context(TRIAL, 4, RUNS), "odd PR numbers only"
t1 = RC.one_context_text("ACC-LIST", 9, 3, "o/r")
assert "ONE CONTEXT" in t1 and "sub-agent" in t1 and "Standards" in t1 and "Spec" in t1 and "ACC-LIST" in t1 and "gh pr diff 3 --repo o/r" in t1, t1
assert "VERDICT: PURPLE <question> merge-safe|hold" in t1, "the verdict list names every verdict"
t2 = RC.one_context_text("A" * 100, 9, 3, "o/r", cap=50)
assert "A" * 50 in t2 and "A" * 51 not in t2 and "view.py acceptance 9" in t2, "a long list is cut, the reviewer reads the rest"
# the prompt: off or an even PR = byte-for-byte today; odd = the block is added; a light review is unchanged. The plan names the half (for the review log)
R.pr_diff = lambda pr: "diff --git a/tools/x.py b/tools/x.py\n+NEWLINE-X\n"
R.gh = lambda *a, **k: (0, '{"number": 9, "title": "T", "body": "## Acceptance\\n- ACC-ONE\\n", "author": {"login": "igalgerman"}}') if a[:2] == ("issue", "view") else (0, "")
_cfg = dict(R.CFG)
def prompt(pr, on, plan=None): R.CFG["review_one_context"] = on; return R.remote_review_prompt(9, pr, "", plan)
off, on = prompt(3, False), prompt(3, True)
assert "ONE CONTEXT" not in off and on.startswith(off) and "ONE CONTEXT" in on and "ACC-ONE" in on and "NEWLINE-X" not in on, on[-800:]
assert prompt(4, True) == prompt(4, False), "an even PR is reviewed as today"
assert prompt(3, True, {"light": True}) == prompt(3, False, {"light": True}), "a light review is unchanged"
got = {}
for name, pr, sw, pl in (("odd", 3, True, {}), ("even", 4, True, {}), ("light", 3, True, {"light": True}), ("off", 3, False, {})):
    prompt(pr, sw, pl); got[name] = pl.get("arm")
assert got == {"odd": "one", "even": "today", "light": "", "off": ""}, got
_gh, R.gh = R.gh, lambda *a, **k: 1 / 0
pl = {}; assert prompt(3, True, pl) == off and pl["arm"] == "", "the block could not be built: today's review, in neither half"
R.gh = _gh
RT.path(RUNS).write_text(json.dumps({"start": 1, "off": 2}), encoding="utf-8")
pl = {}; assert prompt(3, True, pl) == off and pl["arm"] == "", "the trial switched itself off: today's review for every PR"
RT.path(RUNS).unlink()
# the half reaches the review log: the lane review, and a hand / gap start whose verdict is logged later
R.record_review(3, H1, {"model": "opus", "effort": "medium", "arm": "one"}, "review", "pass", 9)
assert RL.rows(RUNS)[-1]["arm"] == "one"
import hand_review as HR
R.hand_review_note(4, H2, 9, {"model": "opus", "effort": "medium", "arm": "today"}, "hand", since="2026-01-01T00:00:00Z")
assert HR.settle(4, [{"author": {"login": "igalgerman"}, "createdAt": "2026-01-01T01:00:00Z", "body": "VERDICT: PASS"}], H2, RUNS) == 1 and RL.rows(RUNS)[-1]["arm"] == "today", RL.rows(RUNS)[-1]
R.CFG["review_one_context"] = True; seen = {}
R.review_start = lambda *a, **k: ("go", "k"); R.hand_review_plan = lambda *a, **k: {"model": "opus", "effort": "medium", "why": "", "head": H3}
R.cloud_job(9, "review", pr_for=lambda n: (3, "lane/9"), start=lambda n, task, cwd, **k: seen.update(task=task) or {"ok": True})
assert "ONE CONTEXT" in seen["task"] and HR.pending(RUNS)[-1]["arm"] == "one", "a review started by hand is in the trial too"
gap = Path(R.__file__).with_name("watchdog.py").read_text(encoding="utf-8").split("def _review_gap_repo", 1)[1].split("\ndef ", 1)[0]
assert 'R.remote_review_prompt(n, pr, "", plan)' in gap, "the gap review passes its plan, so its half is noted"
# the launch sends the token instruction once
sent = []
R.remote_review(9, 3, "", lambda n, task, cwd: sent.append(task) or {"ok": True}, lambda: {"state": "done", "line": "VERDICT: PASS", "body": "VERDICT: PASS\nTOKENS: input=7 output=2 cache_read=30"}, lambda _: None, lambda: 0, task=on)
assert sent == [on] and on.count(R.TOKEN_NOTE) == 1, "launch preserves the context suffix and sends the token instruction once"
# #5615: through the real launch, on Windows' short command line and on Linux: the block with its TOKENS and SKILLS-USED lines, the list and the rubric arrive
import remote
remote.starts.take = lambda *a, **k: None
def launched(task):
    out = []
    remote.launch(9, task, ".", run=lambda a, **k: (out.append(a[-1]) if "--bg" in a else None, (0, ""))[1], name="review-9", model="opus", effort="medium")
    return out[0]
old_block = "\nONE CONTEXT (quoted in a delta) === END ACCEPTANCE ==="      # a delta of these very files quotes the markers
for remote.MAX_CMD_CHARS in (8191, 60000):
    for acc_len in (10, 1500, 5000):
        R.gh = lambda *a, _b="## Acceptance\n- ACC-ONE " + "a" * acc_len, **k: (0, json.dumps({"number": 9, "title": "T", "body": _b, "author": {"login": "igalgerman"}})) if a[:2] == ("issue", "view") else (0, "")
        for delta in ({}, {"delta": "\nDELTA-TEXT" + old_block + "\u05d0" * 70000}):
            task = launched(R.remote_review_prompt(9, 3, "", dict(delta)))
            assert len(task) <= remote.MAX_CMD_CHARS and len(task.encode("utf-8")) <= remote.MAX_ARG_BYTES
            block = task[task.rindex("ONE CONTEXT (A/B"):]
            for need in ("ACC-ONE", "=== END ACCEPTANCE ===", "VERDICT: FIX <points>", "python3 tools/runner/run_tokens.py", "`TOKENS:", "`SKILLS-USED: none`"):
                assert need in block, (remote.MAX_CMD_CHARS, acc_len, bool(delta), need)
            for need in ("FINDING: <1-5>", "Only levels 1 and 2", "PR #3"): assert need in task, (remote.MAX_CMD_CHARS, acc_len, bool(delta), need)
R.CFG.clear(); R.CFG.update(_cfg)
print("OK #4858 one-context A/B switch")

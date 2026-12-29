"""#6463: every cloud review prompt says how to post in the one shape the command guard (#800) lets through; a refused post is reported the same way.
Run: python3 tools/runner/test_6463_review_post.py"""
import json, os, re, subprocess, sys, tempfile
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import remote, review_cut, runner as R, severity

ROOT = Path(__file__).resolve().parents[2]
N, PR = 9, 3
R.gh = lambda *a, **k: (0, json.dumps({"number": N, "title": "T", "body": "## Acceptance\n- " + "a" * 5000, "author": {"login": "igalgerman"}})) if a[:2] == ("issue", "view") else (0, "")
post = f"gh api repos/{R.cur_repo()}/issues/{PR}/comments -F body=@<file>"   # round 2: REST (GraphQL is off in a cloud session); what runner.py hands the second reviewer and the tie-breaker
SENTENCE = severity.post_how(post)
finding = {"fp": "a1", "level": 1, "kind": "security", "where": "a.py:1", "text": "x"}
R.CFG["review_one_context"] = False
main = R.remote_review_prompt(N, PR)
prompts = {"main review": main,
           "one-context block": review_cut.one_context_text("- a", N, PR, R.cur_repo()),
           "second reviewer": severity.second_prompt(PR, R.cur_repo(), [finding], post),
           "tie-breaker": severity.tiebreak_prompt(PR, R.cur_repo(), "x", "h", post)}

# 1. the shared sentence is in every cloud review prompt
missing = [name for name, p in prompts.items() if SENTENCE not in p]
assert not missing, f"prompts without the post sentence: {missing}"

# 3. a refused or failed post: the STUCK line goes on the issue the same file way, the refused shape in words, no other shape tried
stuck = main[main.index("If that comment cannot be posted"):main.index("Also run `python3 tools/runner/run_tokens.py`")]
assert f"`gh api repos/{R.REPO}/issues/{N}/comments -F body=@/FULL/PATH/stuck.md`" in stuck, stuck
assert not re.search(r"--body(?!-file)", stuck), ("an inline --body is asked for", stuck)
for need in (f"RESULT: STUCK review of PR #{PR}:", "Write tool", ".md", "alone", "in words which shape was refused", "never quote the command", "no other shape", "stop"):
    assert need in stuck, (need, stuck)

# round 2: no cloud prompt names a post command that needs GraphQL; the local reviewer keeps its own
graphql = [name for name, p in prompts.items() if re.search(r"gh (?:pr|issue) comment", p)]
assert not graphql, f"cloud prompts that name a GraphQL post command: {graphql}"
assert f"gh pr comment {PR} --repo {R.cur_repo()}" in R.review_prompt(N, PR), "the local prompt stays"
assert severity.rest_post(R.cur_repo(), PR) == post
assert 'post=(severity.rest_post(cur_repo(), pr) if where == "remote"' in (ROOT / "tools" / "runner" / "runner.py").read_text(encoding="utf-8"), "the second reviewer of a cloud run"

# 2. through the real launch, on Windows' short command line: the sentence (one-context too) and the STUCK way arrive whole
remote.starts.take = lambda *a, **k: None
def launched(task):
    out = []
    remote.launch(N, task, ".", run=lambda a, **k: (out.append(a[-1]) if "--bg" in a else None, (0, ""))[1], name="review-9", model="opus", effort="medium")
    return out[0]
remote.MAX_CMD_CHARS = remote.default_cmd_chars("nt")
for one in (False, True):
    R.CFG["review_one_context"] = one
    task = launched(R.remote_review_prompt(N, PR))
    assert len(task) <= remote.MAX_CMD_CHARS
    part = task[task.rindex(review_cut.ONE_CONTEXT_MARK):task.rindex(review_cut.ONE_CONTEXT_END)] if one else task
    assert remote.one_line(SENTENCE) in part, ("the post sentence is cut", one)
    assert "/FULL/PATH/stuck.md" in task and "never quote the command" in task, ("the STUCK way is cut", one)

# 4. the named shape passes the guard (its hook input), also when the comment text names a merge step and the merge module
body = Path(tempfile.mkdtemp(prefix="post-6463-")) / "review.md"
body.write_text("FINDING: the merge step `gh pr merge` is called in tools/runner/merge_gate.py\nVERDICT: PASS\n", encoding="utf-8")
def guard(command):
    hook = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(ROOT)}
    return subprocess.run([sys.executable, str(ROOT / ".claude" / "hooks" / "guard.py")], input=json.dumps(hook), capture_output=True, encoding="utf-8",
                          errors="replace", cwd=ROOT, creationflags=R.no_window())
for text in (SENTENCE, stuck):
    named = re.findall(r"`(gh api [^`]*)`", text)
    assert len(named) == 1, named
    cmd = re.sub(r"/FULL/PATH/\w+\.md", body.as_posix(), named[0])
    got = guard(cmd)
    assert got.returncode == 0, ("guard fault: the guard refuses the named shape; do not edit the guard here", cmd, got.stderr)
assert guard("gh pr merge 3").returncode == 2, "the hook input reaches the guard"
print("OK #6463 review post shape")

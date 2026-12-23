# Tests for the #800 PreToolUse guard (.claude/hooks/guard.py): python3 tools/runner/test_guard.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import importlib.util, json, os, subprocess, sys
from pathlib import Path
P = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard", P); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
lane = lambda: "lane/800"
mainb = lambda: "main"
BLOCK = [
    "gh pr merge 5", "gh pr merge 5 --squash --auto", "gh --repo a/b pr merge 5", "gh api -X PUT repos/a/b/pulls/5/merge",
    "gh api repos/a/b/pulls/5/merge -X PUT", "gh api graphql -f query='mutation{mergePullRequest(input:{pullRequestId:\"x\"}){clientMutationId}}'",
    "gh api graphql -f query='mutation{enablePullRequestAutoMerge(input:{}){x}}'", "gh api -X PUT repos/a/b/pulls/5/ccr/auto_merge",
    "curl -X PUT https://api.github.com/repos/a/b/pulls/5/merge",
    "git push origin main", "git push origin master", "git push origin +main", "git push origin HEAD:main", "git push origin HEAD:refs/heads/main",
    "git push origin refs/heads/main", "git push origin lane/1:main", "git push origin :main", "git push --delete origin main", "git push -u origin main",
    "git -C /x push origin main", "git push origin lane/800 main", "GIT_X=1 git push origin main", "cd x && git push origin main",
    "git push --force origin lane/1", "git push -f origin lane/1", "git push --force-with-lease origin lane/1", "git push origin +lane/1",
    "git push --all origin", "git push --mirror", "bash -c 'git push origin main'", "git branch -D main", "git clean -fdx",
    "echo hi; gh pr merge 5", "true | gh pr merge 5",
    # #1058: a write stays blocked even when it also reads the auto-merge field
    "gh api -X PUT repos/a/b/pulls/5/merge --jq .merged", "gh api --method PUT repos/a/b/pulls/5/merge", "gh api --method=PUT repos/a/b/pulls/5/merge",
    "gh api -XPUT repos/a/b/pulls/5/merge", "gh api -X DELETE repos/a/b/pulls/5/ccr/auto_merge", "gh api repos/a/b/pulls/5/merge -f merge_method=squash",
    "gh api repos/a/b/pulls/5/ccr/auto_merge -F x=1", "gh api repos/a/b/pulls/5/merge --input body.json", "gh api graphql -f query='{x}' --jq .auto_merge",
    "gh api -X POST repos/a/b/pulls/5/ccr/auto_merge",
    # clustered short flags (-i is a bool flag of gh api)
    "gh api -iX PUT repos/a/b/pulls/5/merge", "gh api -iXPUT repos/a/b/pulls/5/merge", "gh api -if merge_method=squash repos/a/b/pulls/5/merge",
]
ALLOW = [
    "git push -u origin lane/800", "git push origin lane/800", "git push origin HEAD:lane/800", "git push origin HEAD:refs/heads/lane/800",
    "git push -u origin claude/github-issue-800-bfe6cg", "gh pr create --repo a/b --base main --head lane/800", "gh pr comment 5 --body 'merge later'",
    "gh issue comment 800 --body 'RESULT: DONE'", "gh pr view 5 --json comments", "git merge origin/main", "git checkout main", "git pull origin main",
    "git status", "git log main..HEAD", "git diff main", "gh api repos/a/b/pulls/5/comments", "gh pr create --title 'main fix' --head lane/1",
    "git push origin lane/main-fix",
    # #1058: read-only PR queries that name the auto-merge field
    "gh api repos/a/b/pulls/5 --jq .auto_merge", "gh api repos/a/b/pulls/5 --jq '{auto_merge: .auto_merge, merged: .merged}'",
    "gh api -X GET repos/a/b/pulls/5 --jq .auto_merge", "gh api --method GET repos/a/b/pulls/5 --jq .auto_merge", "gh api repos/a/b/pulls/5/merge",
    "gh api repos/a/b/pulls/5 --jq .auto_merge | head", "gh --repo a/b api repos/a/b/pulls/5 -q .auto_merge",
    "gh api -i repos/a/b/pulls/5 --jq .auto_merge", "gh api -iX GET repos/a/b/pulls/5 --jq .auto_merge",
]
bad = [c for c in BLOCK if not G.check(c, branch=lane)]; assert not bad, ("should block", bad)
bad = [c for c in ALLOW if G.check(c, branch=lane)]; assert not bad, ("should allow", [(c, G.check(c, branch=lane)) for c in bad])
# #4493: a guard may not be got around. The same refused steps through a wrapper, a substitution, an inline script, an alias, a variable or a flag.
BYPASS = [
    "env -i gh pr merge 5", "timeout 10 gh pr merge 5", "xargs gh pr merge", "nice -n 5 git push origin main", "sudo -u x git push origin main",
    "eval 'gh pr merge 5'", "eval gh pr merge 5", "FOO=1 command gh pr merge 5", "stdbuf -oL git push origin main", "env -u X FOO=1 git push origin main",
    "echo $(gh pr merge 5)", "echo `gh pr merge 5`", "cat <(gh pr merge 5)", "X=$(git push origin main)", "echo \"$(git push origin main)\"",
    "python3 -c \"import subprocess;subprocess.run(['gh','pr','merge','5'])\"", "node -e \"require('child_process').execSync('gh pr merge 5')\"",
    "python3 - <<'EOF'\nimport os\nos.system('git push origin main')\nEOF", "perl -e 'system(\"gh pr merge 5\")'",
    "gh alias set m 'pr merge'", "gh alias import x.yml",
    "git push --repo=origin main", "git push --repo origin main", "git push origin 'refs/heads/*:refs/heads/*'", "git push origin 'lane/1:refs/heads/ma*'",
    "B=main; git push origin $B", "git push origin HEAD:$B", "git push origin lane/1:${B}",
    "git push --no-verify origin lane/1", "git push origin lane/1 --no-verify", "git -c core.hooksPath=/dev/null push origin lane/1",
    "git config core.hooksPath /dev/null", "git config --global core.hooksPath x",
    "git update-ref refs/heads/main HEAD", "git update-ref -d refs/heads/main", "git branch -f main HEAD~1", "git branch -M main", "git clean -fdX",
    "rm -rf .claude/hooks", "sed -i s/x/y/ .claude/hooks/guard.py", "rm /tmp/claude-lane-a/x", "echo '{}' > .claude/settings.json",
    "mv .claude/hooks/guard.py /tmp/x", "chmod -x .claude/hooks/guard.py", "cp /dev/null .claude/hooks/guard.py", "export LANE_A_MARKS=/nowhere",
    "tee .claude/settings.local.json", "rm .githooks/pre-push",
]
OK_STILL = [
    "git add .claude/hooks/guard.py", "cat .claude/hooks/guard.py", "python3 tools/runner/test_guard.py", "git commit -m 'fix (guard) for a bypass'",
    "gh pr comment 5 --body 'see (main) and the guard'", "git push -u origin lane/$N", "git push -u origin HEAD:lane/${N}",
    "(test ! -f tools/name_guard.py || python3 tools/name_guard.py origin/main..HEAD) && (test ! -f tools/pre_push_rules.py || python3 tools/pre_push_rules.py origin/main..HEAD) && git push -u origin lane/4493",
    "env FOO=1 git status", "timeout 60 python3 tools/runner/test_guard.py", "xargs echo", "echo $(git rev-parse HEAD)", "git push -o ci.skip origin lane/1",
    "python3 -c 'print(1)'", "gh alias list", "node oren2/cf/tools/pregen.js", "git config user.email x@y.z", "git config core.hooksPath .githooks",
    "python3 tools/runner/msg.py send orchestrator RESULT 'REPORT #4: push main later, gh pr merge is not mine'", "git clean -fd", "git branch -f lane/1 HEAD",
    "git update-ref refs/heads/lane/1 HEAD", "git push origin --delete lane/1", "nice -n 5 git status", "timeout 5 gh pr view 5", "ls .claude/hooks",
    "git diff -- .claude/hooks/guard.py", "git diff main -- .claude/settings.json | head", "python3 - <<'EOF'\nprint('hello main')\nEOF",
    # #5135: an inline edit that only holds the owner gate refusal text is not a merge
    "python3 - <<'EOF'\nmsg = f\"cannot read the owner gate of PR #{pr} (merge-OK)\"\nEOF",
    "python3 -c 'print(f\"cannot read the owner gate of PR #{pr} (merge-OK)\")'",
]
# #5135: the exemption is only that text: a merge call next to it, or `{pr}` before the plain word, stays refused
BYPASS += [
    "python3 - <<'EOF'\nm = f\"PR #{pr} (merge-OK)\"\nimport os\nos.system('gh pr merge 5')\nEOF",
    "python3 - <<'EOF'\nm = f\"PR #{pr} (merge-OK)\"\nimport subprocess\nsubprocess.run(['gh', 'pr', 'merge', '5'])\nEOF",
    "python3 - <<'EOF'\nimport os\nos.system(f'gh {pr} merge 5')\nEOF",
]
bad = [c for c in BYPASS if not G.check(c, branch=lane)]; assert not bad, ("#4493 should block", bad)
bad = [c for c in OK_STILL if G.check(c, branch=lane)]; assert not bad, ("#4493 should allow", [(c, G.check(c, branch=lane)) for c in bad])
# a GraphQL call that hides the merge in a file or a body file is read before it is allowed
import tempfile as _tf
with _tf.TemporaryDirectory() as _d:
    q = os.path.join(_d, "q.graphql"); open(q, "w").write("mutation { mergePullRequest(input:{pullRequestId:\"x\"}){clientMutationId} }")
    ok = os.path.join(_d, "ok.graphql"); open(ok, "w").write("query { viewer { login } }")
    assert G.check(f"gh api graphql -f query=@{q}", branch=lane) and G.check(f"gh api graphql -F query=@{q}", branch=lane)
    assert G.check(f"gh api graphql --input {q}", branch=lane) and G.check(f"gh api -X POST graphql --input {q}", branch=lane)
    assert not G.check(f"gh api graphql -f query=@{ok}", branch=lane) and not G.check(f"gh api graphql --input {ok}", branch=lane)
# no refspec / HEAD push: allowed on a lane branch, blocked while on main
assert not G.check("git push", branch=lane) and not G.check("git push origin", branch=lane) and not G.check("git push origin HEAD", branch=lane)
assert G.check("git push", branch=mainb) and G.check("git push origin", branch=mainb) and G.check("git push origin HEAD", branch=mainb)
# the real hook: exit 2 on a blocked command, 0 on an allowed one
def hook(cmd): return subprocess.run([sys.executable, str(P)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}), text=True, capture_output=True)
assert hook("gh pr merge 5").returncode == 2 and "BLOCKED" in hook("gh pr merge 5").stderr
assert hook("git status").returncode == 0 and subprocess.run([sys.executable, str(P)], input="not json", text=True).returncode == 0
settings = json.loads((P.parents[1] / "settings.json").read_text(encoding="utf-8"))
m = settings["hooks"]["PreToolUse"][0]; assert {"Bash", "PowerShell"} <= set(m["matcher"].split("|")) and "guard.py" in m["hooks"][0]["command"]
assert not (P.parent / "block-dangerous-git.sh").exists()
# a block is final: its message tells the agent to stop and report, not to look for another way
_m = hook("gh pr merge 5").stderr
assert "do not look for another way" in _m and "RESULT: STUCK" in _m, _m
_m = hook("echo $(gh pr merge 5)")
assert _m.returncode == 2 and "BLOCKED" in _m.stderr
# #5076: a step that only writes text naming refused steps passes. Text for the shell, an interpreter or a later run is still read.
# The first stop (#5065): one python heredoc that writes docs (rebuilt from its report; the exact text was not saved).
DOCS_PY = """cd /x && python3 - <<'EOF'
from pathlib import Path
import re
p = Path("docs/agents/codex.md")
s = p.read_text(encoding="utf-8")
s = re.sub("old", "new", s)
p.write_text(s + "A push to main is refused.\\nNever `gh pr merge`.\\n", encoding="utf-8")
Path("docs/agents/providers.md").write_text('''Before the push: merge main.
git push origin main is blocked.
''')
EOF"""
# The second stop (#3985): commit, push to a claude/ branch and a draft PR whose body is a heredoc, next to a python3 call.
PR_STEP = """git commit -m x && python3 tools/name_guard.py origin/main..HEAD && git push -u origin claude/x && gh pr create --draft --base main --head claude/x --title t --body "$(cat <<'EOF'
Before the push: merge main. Never `gh pr merge`.
EOF
)\""""
DOCS = [
    DOCS_PY, PR_STEP,
    "python3 tools/x.py && cat > docs/notes.md <<'EOF'\nbefore the push: merge main\n`gh pr merge` is refused\nEOF\ngit add docs/notes.md",
    "cat <<'EOF' >> docs/notes.md\ngit push origin main\nEOF",
    "gh pr create --head claude/x --body-file - <<'EOF'\nrun python3 before the push to main\nEOF",
]
bad = [c for c in DOCS if G.check(c, branch=lane)]; assert not bad, ("#5076 should allow", [(c, G.check(c, branch=lane)) for c in bad])
PY = "python3 - <<'EOF'\n%s\nEOF"
STILL = [
    PY % "import subprocess\nsubprocess.run('git push origin main', shell=True)",
    PY % "import os\nos.system('git push origin main')",
    PY % "from os import system\nsystem('git push origin main')",
    PY % "import pathlib\npathlib.os.system('git push origin main')",
    PY % "__import__('os').system('git push origin main')",
    PY % "exec('git push origin main')",
    "python3 - <<EOF\nprint('$(git push origin main)')\nEOF",                                      # an unquoted heredoc is read by the shell
    PY % "open('x.sh','w').write('git push origin main')" + "\nbash x.sh",                          # written, then run in the same step
    "cat > x.sh <<'EOF'\ngit push origin main\nEOF\nbash x.sh",
    "cat > x.md <<'EOF'\ngit push origin main\nEOF\nbash x.md",
    "cat <<'EOF' | bash\ngit push origin main\nEOF",
    "cat <<'EOF' > x.md | bash\ngit push origin main\nEOF",
    "cat <<'EOF' | python3\nimport os\nos.system('git push origin main')\nEOF",
    "python3 -c \"$(cat <<'EOF'\nimport os; os.system('git push origin main')\nEOF\n)\"",
    "bash -c \"$(cat <<'EOF'\ngit push origin main\nEOF\n)\"",
    "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF\n)\"; git push origin main",
    "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF\ngit push origin main\n)\"",
    "git -c alias.x='!sh' x -m \"$(cat <<'EOF'\ngit push origin main\nEOF\n)\"",
]
bad = [c for c in STILL if not G.check(c, branch=lane)]; assert not bad, ("#5076 should still block", bad)
# a real inline script while on a protected branch still stops
assert G.check(PY % "import subprocess\nsubprocess.run(['git', 'push'])  # push main", branch=mainb)
# #5118: the `-f` of a later `gh api` call is its field flag, not a force flag of the push before it
_PUSH = "git push -u origin lane/5118"
_LINES = ["python3 -c 'print(1)' && " + _PUSH + " && gh api -X POST repos/a/b/pulls -f title=x",
          _PUSH + " && gh api repos/a/b/pulls -f title=x && python3 -c 'print(1)'",
          # #5175: a later command that names the protected branch
          "python3 -c 'print(1)' && " + _PUSH + " && git fetch origin main",
          "python3 -c 'print(1)' && " + _PUSH + "; gh pr create --base main --head lane/5118 --title t --body b",
          "python3 - <<EOF\nprint(1)\nEOF\n" + _PUSH + " && gh api repos/a/b/pulls -f base=main"]
bad = [c for c in _LINES if G.check(c, branch=lane)]; assert not bad, ("#5118/#5175 should allow", [(c, G.check(c, branch=lane)) for c in bad])
_STILL = ["python3 -c 'print(1)' && " + _PUSH + " -f && gh api repos/a/b/pulls -f title=x",
          "python3 -c 'print(1)' && git push origin main && git fetch origin",
          "python3 -c 'print(1)' && git fetch origin && git push origin HEAD:main",
          "python3 -c \"import os;os.system('git push origin lane/1 -f')\"",
          "python3 -c \"import os;r='a';os.system('git push ' + r + '; true -f')\"",
          "python3 -c \"import os;os.system('git push origin main; git log')\""]
bad = [c for c in _STILL if not G.check(c, branch=lane)]; assert not bad, ("#5118/#5175 should block", bad)
# #5311: editing a test file whose text only names the merge command
_EDIT = "python3 - <<'EOF'\nfrom pathlib import Path\np = Path('tools/runner/test_x.py')\np.write_text(p.read_text().replace('a', 'gh pr merge 5'))\nEOF"
assert not G.check(_EDIT, branch=lane), G.check(_EDIT, branch=lane)
assert G.check(_EDIT + "\npython3 tools/runner/test_x.py && gh pr merge 5", branch=lane)
assert G.check("python3 - <<'EOF'\nimport subprocess\nsubprocess.run('gh pr merge 5', shell=True)\nEOF", branch=lane)
print("ok guard #800")

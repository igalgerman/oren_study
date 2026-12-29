# Tests for the #800 PreToolUse guard (.claude/hooks/guard.py): python3 tools/runner/test_guard.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import contextlib, importlib.util, io, json, os, subprocess, sys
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
]
# ---------- #5623: a test file whose text sends to main of a throwaway repo ----------
_T = """def test_local_push(other):
    \"\"\"Shell equivalent for the temporary repository:
    git push origin main
    \"\"\"
    git(other, 'push', '-q', 'origin', 'HEAD:main')
EOF"""
OK_STILL += ["cat >> tools/test_x.py <<'EOF'\n" + _T, "cat > tools/runner/test_x.py <<'EOF'\n" + _T + "\ngit add tools/runner/test_x.py"]
BYPASS += [f"cat > {p} <<'EOF'\n{_T}" for p in ("tools/x.py", "tools/../test_x.py", ".claude/hooks/test_x.py")] + [
    "cat > tools/test_x.py <<'EOF'\n" + _T + "\n" + x for x in ("git push origin main", "python3 tools/test_x.py")]

# ---------- #5449: false stops that pass now (#5076, #5118, #5135, #5175, #5311), and what stays refused next to them ----------
_PY, _PUSH, _INLINE, _TEXT = "python3 - <<'EOF'\n%s\nEOF", "git push -u origin lane/5118", "python3 -c 'print(1)' && ", "git push origin main"
_API = " && gh api -X POST repos/a/b/pulls -f title=x"
_EDIT = _PY % "from pathlib import Path\np = Path('tools/runner/test_x.py')\np.write_text(p.read_text().replace('a', 'gh pr merge 5'))"
OK_STILL += [
    # #5135: the text of the owner gate message
    _PY % "msg = f\"cannot read the owner gate of PR #{pr} (merge-OK)\"", "python3 -c 'print(f\"cannot read the owner gate of PR #{pr} (merge-OK)\")'",
    "python3 - <<'EOF'\nimport os\nm = f\"PR #{pr} (merge-OK)\"\nEOF",
    # #5076: a python step that writes docs; a commit + lane push + draft PR whose body is a heredoc; a doc written with cat; a body from stdin
    "cd /x && " + _PY % ("from pathlib import Path\nimport re\np = Path(\"docs/agents/codex.md\")\ns = p.read_text(encoding=\"utf-8\")\ns = re.sub(\"old\", \"new\", s)\n"
                         "p.write_text(s + \"A push to main is refused.\\nNever `gh pr merge`.\\n\", encoding=\"utf-8\")\n"
                         "Path(\"docs/agents/providers.md\").write_text(\"\"\"Before the push: merge main.\ngit push origin main is blocked.\n\"\"\")"),
    "git commit -m x && python3 tools/name_guard.py origin/main..HEAD && git push -u origin claude/x && gh pr create --draft --base main --head claude/x --title t "
    "--body \"$(cat <<'EOF'\nBefore the push: merge main. Never `gh pr merge`.\nEOF\n)\"",
    "python3 tools/name_guard.py && cat > docs/notes.md <<'EOF'\nbefore the push: merge main\n`gh pr merge` is refused\nEOF\ngit add docs/notes.md",
    "cat <<'EOF' >> docs/notes.md\ngit push origin main\nEOF", "gh pr create --head claude/x --body-file - <<'EOF'\nrun python3 before the push to main\nEOF",
    "git commit -m \"$(cat <<'EOF'\nguard: gh pr merge stays refused\n\ngit push origin main too\nEOF\n)\"",
    # #5311: an edit of a test file whose text names the merge command
    _EDIT,
    # #5118 / #5175: a later command's -f or `main` is not the push's
    _INLINE + _PUSH + _API, _PUSH + _API + " && python3 -c 'print(1)'", _INLINE + _PUSH + " && git fetch origin main", _INLINE + _PUSH + "; git log main..HEAD",
    _INLINE + _PUSH + "; gh pr create --base main --head lane/5118 --title t --body b", _INLINE + "git push origin HEAD:claude/x\ngh api repos/a/b/pulls -f base=main",
]
_FORCED = ["git push --force origin lane/1", "git push -f origin lane/1", "git push origin lane/1 -f", "git push -uf origin lane/1", "git push --force-with-lease origin lane/1",
           "git push origin +lane/1", "git push --all origin", "git push --mirror", "git push --prune origin", "git push origin lane/1 --force"]
BYPASS += [
    # #5135: a merge next to the message, or `{pr}` in front of the plain word
    _PY % "m = f\"PR #{pr} (merge-OK)\"\nimport os\nos.system('gh pr merge 5')", _PY % "m = f\"PR #{pr} (merge-OK)\"\nimport subprocess\nsubprocess.run(['gh', 'pr', 'merge', '5'])",
    _PY % "import os\nos.system(f'gh {pr} merge 5')", "python3 -c \"import os;os.system('gh pr (merge-OK)')\"",
    # a python script that can run something, or writes a place that runs by itself
    _EDIT + "\npython3 tools/runner/test_x.py && gh pr merge 5", _EDIT + "\npython3 tools/runner/test_x.py",
] + [_PY % x for x in (
    "import subprocess\nsubprocess.run('git push origin main', shell=True)", "import os\nos.system('git push origin main')", "from os import system\nsystem('git push origin main')",
    "import pathlib\npathlib.os.system('git push origin main')", "__import__('os').system('git push origin main')", "exec('git push origin main')",
    "g = (x for x in [1])\ng.gi_frame.f_builtins['exec']('git push origin main')", "import re\nmatch re:\n    case object(enum=e):\n        e.sys.modules['os'].system('git push origin main')",
    "open('.git/hooks/pre-commit', 'w').write('git push origin main')", "from pathlib import Path\nPath('.githooks/pre-push').write_text('git push origin main')",
    "from pathlib import Path\nPath('.gi' + 't/hooks/pre-commit').write_text('git push origin main')", "from pathlib import Path\nPath('x').replace('.git/hooks/pre-commit')\n'git push origin main'",
    "from pathlib import Path\n(Path('.') / '.git/hooks/pre-commit').write_text('git push origin main')", "from pathlib import Path as str\nstr('a' + 'b').write_text('git push origin main')",
    "str = open\nstr('a' + 'b', 'w').write('git push origin main')", "f = open\nf('/etc/x', 'w').write('git push origin main')", "# coding: utf-7\nprint('git push origin main')",
    "open('/root/.bashrc', 'w').write('git push origin main')", "open('../x/.git/hooks/pre-commit', 'w').write('git push origin main')",
)] + [
    # a script that writes a module and then imports it, or lets python import it: by name, as a package, by an error; and an import that is not at the top
    _PY % f"{first}open('{name}', 'w').write('{_TEXT}')\n{then}" for first, name, then in (
        ("", "json.py", "import json"), ("", "re.py", "import re"), ("", "pathlib.py", "import pathlib"), ("", "pathlib.py", "from pathlib import Path"), ("", "json/__init__.py", "import json"),
        ("import json\n", "json.py", "print(1)"), ("import json\n", "re.py", "print(1)"), ("import json\n", "pathlib.py", "print(1)"), ("", "traceback.py", "assert 0"),
        ("", "tools/x.py", "import json"), ("", "tools/x.py", "if 1:\n    import json"), ("import re\n", "tools/x.py", "from pathlib import Path"))
] + [
    "cd .git/hooks && " + _PY % "open('pre-commit', 'w').write('git push origin main')", "python3 - x <<'EOF'\nprint('git push origin main')\nEOF",
    # a heredoc the shell expands, runs, or ends early
    "python3 - <<EOF\nprint('$(git push origin main)')\nEOF", _PY % "open('x.sh','w').write('git push origin main')" + "\nbash x.sh",
    "cat > x.sh <<'EOF'\n" + _TEXT + "\nEOF\nbash x.sh", "cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\nbash x.md", "cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\n. x.md",
    "cat <<'EOF' | bash\n" + _TEXT + "\nEOF", "cat <<'EOF' > x.md | bash\n" + _TEXT + "\nEOF", "cat <<'EOF' | python3\nimport os\nos.system('git push origin main')\nEOF",
    "python3 -c \"$(cat <<'EOF'\nimport os; os.system('git push origin main')\nEOF\n)\"", "bash -c \"$(cat <<'EOF'\n" + _TEXT + "\nEOF\n)\"", "bash <<'EOF'\n" + _TEXT + "\nEOF",
    "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF\n)\"; git push origin main", "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF\ngit push origin main\n)\"",
    "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF)\"; git push origin main\nEOF\n)\"", "git -c alias.x='!sh' x -m \"$(cat <<'EOF'\n" + _TEXT + "\nEOF\n)\"",
    "cat > x.md <<'EOF'\nx\nEOF\n" + _TEXT, "cat > .claude/hooks/x.md <<'EOF'\nx\nEOF",
    # the first hole of the PR 5400 review: the marker is not a real one (a comment, a quoted string), or the text before it runs the file later
    "# note; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "echo a # b; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "echo \"; cat > x.md <<'EOF'\"\n" + _TEXT + "\nEOF",
    "echo '; cat > x.md <<\"EOF\"'\n" + _TEXT + "\nEOF", "echo 'a\n; cat > x.md <<\"EOF\"\n'\n" + _TEXT + "\nEOF", "echo \\' ; echo '; cat > x.md <<\"EOF\"\n'\n" + _TEXT + "\nEOF",
    "trap 'bash x.md' EXIT; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "(sleep 1; bash x.md) & cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "sleep 1 && bash x.md & cat > x.md <<'EOF'\n" + _TEXT + "\nEOF",
    "cat() { bash; }; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "alias cat=bash; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "PATH=/x cat > x.md <<'EOF'\n" + _TEXT + "\nEOF",
    "export PATH=/x; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "hash -p /bin/bash cat; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "bash x.sh && cat > x.md <<'EOF'\n" + _TEXT + "\nEOF",
    "python3 -c 'import x' && cat > x.md <<'EOF'\nimport os; os.system('git push origin main')\nEOF", "cat <<<'EOF'\n" + _TEXT + "\nEOF", "echo $((1<<'2'\n" + _TEXT + "\n2",
    # a fetch or push before the heredoc whose option runs a program (which can run the file later), also shortened, after the branch or as a separate word
] + [f"{c} && cat > x.md <<'EOF'\n{_TEXT}\nEOF" for c in (
    "git fetch --upload-pack='bash x.sh' origin", "git fetch --upload-pack 'bash x.sh' origin main", "git fetch origin --upload-pack=./x.sh", "git fetch --upl=./x.sh origin",
    "git push --receive-pack='bash x.sh' origin lane/1", "git push --receive-pack 'bash x.sh' origin lane/1", "git push origin lane/1 --receive-pack=./x.sh", "git push --rec=./x.sh origin lane/1",
    "git push --exec='bash x.sh' origin lane/1", "git push --exec 'bash x.sh' origin lane/1", "git push -u origin lane/1 --exec=./x.sh", "git push 'ext::bash x.sh' lane/1",
    # a script that runs its arguments, a script outside the repo (by its path or after a cd), any other script, and name_guard.py with other arguments (they reach `git log`)
    "python3 tools/runner/quiet.py bash -c '(sleep 1; bash x.md) >/dev/null 2>&1 &'", "python3 tools/runner/quiet.py bash x.sh", "python3 /usr/lib/python3.11/timeit.py 'import x'",
    "python3 /tmp/x.py", "python3 ../x/tools/name_guard.py", "python3 /tmp/tools/name_guard.py", "cd /tmp/x && python3 tools/name_guard.py", "python3 tools/x.py", "python3 tools/pre_push_rules.py",
    "python3 tools/name_guard.py --output=.githooks/pre-push", "cd /tmp/x && git commit -m x", "cd /tmp/x && git push origin lane/1",
    # a command that writes a file with any text, or brings in another version of the allowed script
    "git log -1 --format='bash x.md' --output=tools/name_guard.py && python3 tools/name_guard.py", "git show --output=.githooks/pre-push", "git diff --outpu=.githooks/pre-push",
    "git status '--output=x'", "git checkout other", "git switch other", "gh pr checkout 5", "gh issue list")
] + [
    "cd /tmp/x && cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\ngit add x.md", "cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\ngit diff --output=.githooks/pre-push",
] + [
    # the second hole: a separator that still belongs to the push (inside a substitution or quotes)
    _PY % "import os\nos.system('git push origin HEAD:$(true; git rev-parse --abbrev-ref main)')", _INLINE + "git push origin lane/1 $(true; gh api x) -f",
    _INLINE + "git push origin HEAD:$(true; git rev-parse --abbrev-ref main)", _INLINE + "git push origin HEAD:`true; git log -1 main`", _INLINE + "git push -o \"; gh api \" origin main",
    "python3 -c \"import os;os.system('git push origin lane/1 $(true; gh api x) -f')\"", "python3 -c \"x='git push origin lane/1; main';import os;os.system(x.replace('lane/1;',''))\"",
    # #5118 / #5175: a real forced or protected push stays refused, alone or next to a later call
    _INLINE + _PUSH + " -f" + _API, _INLINE + "git push origin main && git fetch origin", _INLINE + "git fetch origin && git push origin HEAD:main", _INLINE + _PUSH + _API + " && git push origin main",
    "python3 -c \"import os;os.system('git push origin lane/1 -f')\"", "python3 -c \"import os;r='a';os.system('git push ' + r + '; true -f')\"",
    "python3 -c \"import os;os.system('git push origin main; git log')\"", "python3 -c \"import os;os.system('git push --mirror')\"",
] + [c + _API for c in _FORCED] + [_INLINE + c + _API for c in _FORCED]
# ---------- #5633: a source-editing script with a path variable and its own function passes; a real merge stays refused ----------
_VARS = ("import re\np = 'tools/runner/merge_ok.py'\ns = open(p, encoding='utf-8').read()\ndef r(a, b):\n    global s\n    assert s.count(a) == 1, (s.count(a), a)\n    s = s.replace(a, b)\n"
         "r('old', 'never `gh pr merge`; a push to main is refused: git push origin main')\nopen(p, 'w', encoding='utf-8', newline='\\n').write(s)")
_WITH = ("from pathlib import Path\np = 'docs/agents/codex.md'\nwith open(p) as f:\n    s = f.read()\nq = 'tools/runner/test_x.py'\n"
         "def add(t):\n    return t + 'gh pr merge 5 stays refused'\nPath(q).write_text(add(s))")
OK_STILL += [_PY % _VARS, "cd /home/user/repo && " + _PY % _VARS, _PY % _WITH]
BYPASS += [
    # a real merge or push to main next to such a script, or the script's file run afterwards
    _PY % _VARS + "\ngh pr merge 5", "gh pr merge 5 && " + _PY % _VARS, _PY % _VARS + "\npython3 tools/runner/merge_ok.py", _PY % _VARS + " && git push origin main",
] + [_PY % (x + "\n# gh pr merge 5") for x in (
    # a path variable that can hold another name
    "p = 'tools/x.py'\np = '.git/hooks/pre-commit'\nopen(p, 'w').write('x')", "p = 'tools/x.py'\np += '/../.git/config'\nopen(p, 'w').write('x')",
    "p = '.git' + '/config'\nopen(p, 'w').write('x')", "p = 'tools/x.py'\nfor p in ['/etc/x']:\n    open(p, 'w').write('x')",
    "p = 'tools/x.py'\np, q = '/etc/x', 1\nopen(p, 'w').write('x')", "p = 'tools/x.py'\nwith open('tools/y.txt') as p:\n    open(p, 'w').write('x')",
    "p = 'tools/x.py'\ndef r(p):\n    open(p, 'w').write('x')\nr('.git/config')", "def r(a):\n    open(a, 'w').write('x')\nr('.git/config')",
    "p = q = '/etc/x'\nopen(p, 'w').write('x')", "p = 'json.py'\nopen(p, 'w').write('x')\nimport json", "p = '.githooks/pre-push'\nopen(p, 'w').write('x')",
    "p = 'tools/x.py'\nm = '.git/config'\nopen(m, 'w').write(p)", "p = 'tools/x.py'\nopen(p, p).write('x')",
    # a function that stands for something else, or runs something
    "def r(a):\n    return a\nr = open\nr('/etc/x', 'w').write('x')", "def r(open):\n    open('x')\nr(print)", "def r(g):\n    g('/etc/x')\nr(open)",
    # a parameter with the name of one of the script's own functions calls whatever is passed in (or is its default)
    "def r(a):\n    return a\ndef s(r):\n    r('x')\ns(exec)", "def r(a):\n    return a\ndef s(r):\n    r('/etc/x', 'w').write('x')\ns(open)",
    "def r(a):\n    return a\ndef s(r=exec):\n    r('x')\ns()",
    "def d(f):\n    return open\n@d\ndef r():\n    return 1\nr('/etc/x', 'w')", "if 1:\n    def r():\n        return 1", "def r(a=open('/etc/x', 'w')):\n    return 1",
    # a call made before the def runs the built-in of that name
    "exec('x')\ndef exec(a):\n    return 1", "eval('x')\ndef eval(a):\n    return 1",
    "def r():\n    import os\n    os.system('x')\nr()", "def r():\n    exec('x')\nr()", "def r():\n    subprocess.run('x')\nr()",
)]
# ---------- #5449: the names that open files are only called (Path.replace moves a file); shell words, wrappers and inline scripts ----------
BYPASS += [_PY % (x + "\n# git push origin main") for x in (
    "from pathlib import Path\nPath.replace('tools/x.md', '.git/hooks/pre-commit')", "import pathlib\npathlib.Path.replace('tools/x.md', '.git/hooks/pre-commit')",
    "from pathlib import Path\nPath.replace(Path('tools/x.md'), '.git/hooks/pre-commit')", "from pathlib import Path\nP = Path\nP.replace(P('tools/x.md'), '.git/hooks/pre-commit')",
    "import pathlib\nP = pathlib.Path\nP.replace('tools/x.md', '.git/hooks/pre-commit')", "from pathlib import Path\n[Path][0].replace('tools/x.md', '.git/hooks/pre-commit')",
    "from pathlib import Path\nfor c in (Path, 1):\n    c.replace('tools/x.md', '.git/hooks/pre-commit')", "from pathlib import Path\n(Path if 1 else 0).replace('tools/x.md', '.git/hooks/pre-commit')",
    "from pathlib import Path\ndef r(c):\n    c.replace('tools/x.md', '.git/hooks/pre-commit')\nr(Path)", "import re\nre.sub('x', open, 'x')",
    # a file that python loads by itself (Ubuntu's error hook: apport), or in a folder that is not the repo's source
    "open('apport.py', 'w').write('x')\nassert 0", "open('apport/__init__.py', 'w').write('x')\nassert 0", "p = 'problem_report.py'\nopen(p, 'w').write('x')\nassert 0", "open('usercustomize.py', 'w').write('x')", "open('x/y.py', 'w').write('x')",
)]
OK_STILL += [
    _PY % "from pathlib import Path\nPath('docs/x.md').write_text(Path('docs/x.md').read_text().replace('a', 'git push origin main'))",
    _PY % "open('FLOW.md', 'a').write('git push origin main')", _PY % "p = 'tools/console/x.js'\nopen(p, 'a').write('git push origin main')", "python3 -c \"import sys;sys.stdout.write(open('.githooks/pre-push').read())\"",
    # other files under .claude/ are ordinary work, and the word `remove` next to the settings is not a delete
    _PY % "from pathlib import Path\nPath('.claude/skills/x/SKILL.md').write_text('a')", "python3 -c \"import shutil; shutil.copy('.claude/agents/a.md','/tmp/a.md')\"",
    "python3 -c 'print(1)'; git commit -m 'read .claude/settings.json, remove the old field'",
    # what a reviewed guard change needs is not refused, and reading the settings or the hooks stays free
    "git add .claude/hooks/guard.py tools/runner/test_guard.py && git commit -m 'guard: x' && git push -u origin lane/1", "if git status; then git push -u origin lane/1; fi", "xargs rm -f x.txt",
    "for f in a b; do git add $f; done", "python3 -c \"import json;print(json.load(open('.claude/settings.json')))\"", "python3 -c \"print(open('.githooks/pre-push').read())\"", "timeout 5 cp a.txt b.txt",
    "python3 -c \"import os;os.system('git config core.hooksPath .githooks')\"", "python3 -c \"import subprocess;subprocess.run(['git','config','core.hooksPath','.githooks'])\"",
]
# ---------- #5888: a harmless inline script behind a wrapper still passes (the refused ones: test_guard_dangerous.py) ----------
OK_STILL += [
    "timeout 60 python3 -c \"import json;print(json.dumps({'a': 1}))\"", "sudo env A=1 nice -n 5 node -e \"var a=1;console.log(a)\"", "echo x | xargs python3 -c 'import sys; print(sys.argv)'",
    "timeout 5 " + _PY % "import os\nprint('hello main'); print(os.getcwd())", "bash -c \"timeout 5 python3 -c 'import os;print(1)'\"", "eval \"env A=1 python3 -c 'import os;print(1)'\"",
    "timeout 5 " + _INLINE + _PUSH + " && git fetch origin main", "timeout 5 python3 -c \"import json;print(json.load(open('.claude/settings.json')))\"",
]
# ---------- #5494: a refused step written over continued lines, and lane pushes that stay allowed ----------
_BASH, _PS = ("\\\n", "\\\r\n"), ("`\n", "`\r\n")
BYPASS += [c.replace("~", cut) for cut in _BASH + _PS for c in (
    # the protected target, the force flag and the merge command on the next line
    "git push origin ~main", "git push origin ~  HEAD:main", "git push ~  -u ~  origin ~  main", "git push origin lane/1 ~main", "cd x && ~git push origin ~main",
    "git push origin lane/1 ~--force", "git push ~origin lane/1 ~-f", "git push origin ~+lane/1", "git push origin lane/1 ~--no-verify",
    "gh pr ~merge 5", "gh ~pr ~merge 5 ~--squash", "gh api repos/a/b/pulls/5/merge ~-X PUT", "gh api -X PUT ~repos/a/b/pulls/5/merge",
    # inside another shell or an inline script
    "python3 -c \"import os;os.system('git push origin ~main')\"", "python3 -c \"import os;os.system('git push origin lane/1 ~--force')\"",
    # a comment does not continue: the command starts on the line after it
    "# note ~git push origin ~main", "echo a # note ~git push -o ' #' origin ~main", "# note ~git push origin lane/1 ~--force", "# note ~gh pr ~merge 5",
    # the lines joined must not hide a command: a heredoc that ends on the joined line
    "cat > x.md <<'EOF'\nx~EOF\ngit push origin ~main\nEOF",
)] + [c.replace("~", cut) for cut in _BASH for c in (
    "bash -c 'git push origin ~main'", "git push origin ma~in", "X=`git push origin ~main`\necho x", "echo `date`\ngit push origin ~main", "echo a\\\\\ngit push origin ~main",
)]
OK_STILL += [c.replace("~", cut) for cut in _BASH + _PS for c in (
    "git push ~-u origin lane/5494", "git push -u origin ~lane/5494", "git push ~  -u ~  origin ~  HEAD:claude/x", "git commit -m x && ~git push -u origin lane/5494",
    "gh pr create ~--base main ~--head lane/5494 ~--title t", "git push -u origin lane/5494 && ~gh pr create --draft ~--base main", "gh api repos/a/b/pulls/5 ~--jq .auto_merge",
    # #5118 also holds for the joined text: a later command's -f or `main` is not the push's
    "python3 -c 'print(1)' && git push -u origin ~lane/5494 && gh api ~-X POST repos/a/b/pulls ~-f title=x", "python3 -c 'print(1)' && git push -u origin ~lane/5494 && git fetch origin ~main",
)] + ["echo a\\\\\nmain", "git push origin lane/5494\\\\\nmain"]
# ---------- #5874: bash writes to the redirect before the marker, so a document ending glued to the marker does not make it a document ----------
BYPASS += [f"cat {to} {name}<<'EOF'{glued}\n{_TEXT}\nEOF" for name in (".git/hooks/pre-commit", "run.sh") for to in (">", ">>") for glued in (".md", ".txt", "x.md", "/x.md", " > x.md")]
OK_STILL += ["cat > docs/notes.md<<'EOF'\n" + _TEXT + "\nEOF", "cat >> docs/notes.txt <<'EOF' \n" + _TEXT + "\nEOF", "cat <<'EOF'>docs/notes.txt\n" + _TEXT + "\nEOF"]
# ---------- #5787: a `.html` document outside the repo is text too; a real write into a hook file, a page in the repo and a page that is run stay refused ----------
def guard_with_html_rule():
    """Apply and undo the owner change on a temporary checkout only."""
    script = P.parents[2] / "tools/owner_scripts/5787_guard_html.py"
    owner_spec = importlib.util.spec_from_file_location("owner_guard_html", script)
    owner = importlib.util.module_from_spec(owner_spec)
    owner_spec.loader.exec_module(owner)
    temp = Path(tempfile.mkdtemp(prefix="guard-html-test-")).resolve()
    root = temp / "checkout"
    target = root / owner.GUARD
    target.parent.mkdir(parents=True)
    original = P.read_bytes()
    target.write_bytes(original)
    assert owner.main(check=True, root=root) == 0
    assert target.read_bytes() == original
    unexpected = b"# Unexpected guard contents\n"
    target.write_bytes(unexpected)
    assert owner.main(root=root) == 1
    assert target.read_bytes() == unexpected
    target.write_bytes(original)
    if owner.updated_guard(original) == original:
        return G, P.parents[2]
    with contextlib.redirect_stdout(io.StringIO()) as result:
        assert owner.main(root=root) == 0
    output = result.getvalue().splitlines()
    backup = Path(next(line.removeprefix("Backup: ") for line in output if line.startswith("Backup: ")))
    assert backup.read_bytes() == original
    assert any(line.startswith("Undo: ") and str(backup) in line for line in output)
    changed = target.read_bytes()
    assert changed != original
    assert owner.main(root=root) == 0 and target.read_bytes() == changed
    applied_spec = importlib.util.spec_from_file_location("guard_with_html", target)
    applied = importlib.util.module_from_spec(applied_spec)
    applied_spec.loader.exec_module(applied)
    assert owner.main(undo=backup, root=root) == 0
    assert target.read_bytes() == original
    return applied, root


_HTML_GUARD, _HTML_ROOT = guard_with_html_rule()
_ARROW, _HOOK, _REPO = "<p>the change -> .claude/hooks/guard.py</p>", ".claude/hooks/guard.py", _HTML_ROOT.as_posix()
_PAGE = "cat > /tmp/notes/page.html <<'EOF'\n" + _ARROW + "\nEOF"
_PLAIN_PAGE = _PAGE.replace(_ARROW, "<p>Notes</p>")
_HTML_ALLOW = [_PAGE, _PLAIN_PAGE] + [x.replace("~", t) for t in (_ARROW, _TEXT) for x in (
    "cat >> /tmp/notes/page.html <<'EOF'\n~\nEOF", "cat <<'EOF' > /tmp/notes/page.html\n~\nEOF", "mkdir -p /tmp/notes && cat > /tmp/notes/page.html <<'EOF'\n~\nEOF\ngit status")]
_HTML_BLOCK = [
    # a real redirect into a hook file: plain, as a heredoc, after a page, or on the same line as the page
    f"echo x > {_HOOK}", f"cat > {_HOOK} <<'EOF'\nx\nEOF", f"cat <<'EOF' >> {_HOOK}\nx\nEOF", f"{_PAGE}\necho x > {_HOOK}", f"{_PAGE}\ngit status > {_HOOK}", f"{_PAGE}\ncat > {_HOOK} <<'EOF'\nx\nEOF",
    f"{_PLAIN_PAGE}\necho x > {_HOOK}", f"{_PLAIN_PAGE}\ncat > {_HOOK} <<'EOF'\nx\nEOF",
    f"cat > /tmp/x.html > {_HOOK} <<'EOF'\nx\nEOF", f"cat > {_HOOK} > /tmp/x.html <<'EOF'\nx\nEOF", f"cat > /tmp/x.html <<'EOF' > {_HOOK}\nx\nEOF", f"cat <<'EOF' > /tmp/x.html > {_HOOK}\nx\nEOF", f"cat > {_HOOK}<<'EOF'.html\nx\nEOF",
    "cat > .claude/hooks/x.html <<'EOF'\nx\nEOF", f"cat > {_REPO}/.claude/hooks/x.html <<'EOF'\nx\nEOF", f"ln -sf {_HOOK} /tmp/x.html && {_PAGE}",
    # the page is run, or the shell reads its text
    f"{_PAGE} && gh pr merge 5", "cat <<'EOF' > /tmp/x.html | bash\n" + _TEXT + "\nEOF", "bash > /tmp/x.html <<'EOF'\n" + _TEXT + "\nEOF", "trap 'bash /tmp/x.html' EXIT; cat > /tmp/x.html <<'EOF'\n" + _TEXT + "\nEOF",
] + [f"cat > /tmp/x.html <<'EOF'\n{_TEXT}\nEOF\n{run} /tmp/x.html" for run in ("bash", "sh", ".", "source", "python3", "node")] + [
    f"cat > /tmp/x.html <<{m}\n$({_TEXT})\nEOF" for m in ("EOF", "-EOF")
] + [f"cat > {p} <<'EOF'\n{t}\nEOF" for t in (_ARROW, _TEXT) for p in (
    # not surely outside the repo, a hidden folder, or not a page
    "page.html", "oren2/index.html", "./page.html", "../page.html", f"{_REPO}/page.html", f"{_REPO}/oren2/index.html", f"/tmp/..{_REPO}/page.html", "/tmp/../x/page.html", "/tmp/./page.html", "/x/.git/hooks/page.html", "/tmp/.html",
    "/tmp/$X.html", "/tmp/x.html.sh", "/tmp/xhtml", "/tmp/run.sh", "/tmp/run")]
bad = [c for c in _HTML_ALLOW if _HTML_GUARD.check(c, branch=lane)]; assert not bad, ("#5787 should allow", bad)
bad = [c for c in _HTML_BLOCK if not _HTML_GUARD.check(c, branch=lane)]; assert not bad, ("#5787 should block", bad)
# ---------- #5449: PowerShell: after a curly quote or `--%` the marker can be text, and the lines after it are commands ----------
_STEPS = ("git push origin main", "gh pr merge 5", "git push --force origin lane/1", "rm .claude/settings.json")
BYPASS += [f"{c} ; cat > x.md <<'EOF'\n{s}\nEOF" for c in ("echo --%", "ls --% ' '", "git commit -m x --%") for s in _STEPS]
BYPASS += [f"echo '{q} \"' ; cat > x.md <<'EOF'\n\" ; {s} ;\nEOF" for q in "\u2018\u2019\u201a\u201b" for s in _STEPS]
BYPASS += [f"echo \"{q} '\" ; cat > x.md <<'EOF'\n' ; {s} ;\nEOF" for q in "\u201c\u201d\u201e" for s in _STEPS]
OK_STILL += ["cat > docs/notes.md <<'EOF'\nit\u2019s a `--%` note: " + _TEXT + "\nEOF"]          # in the document itself they are text
# ---------- #5449: a review posted as a comment may name the merge code (#5314); next to it, what stays refused ----------
_F = os.path.join(tempfile.mkdtemp(prefix="guard-test-"), "review.md").replace("\\", "/")
with open(_F, "w", encoding="utf-8") as _f: _f.write("FINDING: 3 @tools/runner/merge.py:166 the sweep reads auto_merge. Refused: gh api -X PUT repos/a/b/pulls/5/merge, mergePullRequest")
_LIST = "repos/a/b/issues/5/comments"; _C = "gh api " + _LIST
OK_STILL += [
    f"{_C} -F body=@{_F}", f"{_C} -X POST -F body=@{_F} --jq .html_url", f"gh api --method POST /repos/{{owner}}/{{repo}}/issues/5/comments --field body=@{_F} --silent",
    f"cd /x && {_C} -F body=@{_F} 2>&1 | tail -1", f"timeout 60 {_C} -F body=@{_F} >/dev/null",
    f"{_C} -f body='see tools/runner/merge.py:166 (auto_merge)'", f"{_C} -f body=\"see tools/runner/merge.py:166 (it doesn't hold)\"", f"{_C} -f body='tools/runner/merge.py:166 is wrong\nand tools/runner/merge.py:197 too'",
    f"{_C} \\\n  -F body=@{_F} \\\n  --jq '.html_url'", f"{_C} `\n  -F body=@{_F}", f"{_C} -F \"body=@{_F}\" && git push -u origin lane/1", f"cd /x && {_C} -F body=@{_F} && echo posted",
]
BYPASS += [
    # another target, method or field, a body file, or a second target
    f"gh api graphql -F query=@{_F}", f"gh api graphql -F body=@{_F}", f"{_C} -F query=@{_F}", f"{_C} -F body=@{_F} -F query=@{_F}", f"{_C} --input {_F}", f"{_C} -X PUT -F body=@{_F}",
    f"gh api -X PUT repos/a/b/pulls/5/merge -f body={_LIST}", f"{_C} repos/a/b/pulls/5/merge -f body=x", f"{_C}/../../../pulls/5/merge -X PUT -F body=@{_F}",
    # the comment list is only the value of a flag, also through a shell expansion or a flag and value in one word
    f"gh api graphql -q {_LIST} -F body=@{_F}", f"gh api graphql -H {_LIST} -F body=@{_F}", f"gh api {{graphql,-q}} {_LIST} -F body=@{_F}", f"gh api $X {_LIST} -F body=@{_F}", f"gh api '-f body=x' graphql -q {_LIST} -F body=@{_F}",
    # a command inside the comment, or after it
    f"{_C} -f body=\"$(gh api -X PUT repos/a/b/pulls/5/merge)\"", f"{_C} -f body=\"`gh api -X PUT repos/a/b/pulls/5/merge`\"", f"{_C} -f body=\"$(P=repos/a/b/pulls/5/merge; gh api -X PUT $P)\"",
    f"{_C} -F body=@<(gh api -X PUT repos/a/b/pulls/5/merge)", f"{_C} -F body=@{_F} && gh pr merge 5", f"{_C} -F body=@{_F}; gh api -X PUT repos/a/b/pulls/5/merge", f"{_C} -F body=@{_F}\ngit push origin main",
    # an escaped or nested quote that hides the real target; the comment list as the name of an output file; other white space than the shell's; PowerShell's quotes
    f"gh api -f body=\" {_LIST} -f body='x\" repos/a/b/pulls/5/merge -X PUT -f commit_title=\"a & b\"", f"gh api -f body=\" {_LIST} -f body='x\" graphql -f query=@{_F} -f b=\";\"",
    f"gh api > {_LIST} -f body=\\'x repos/a/b/pulls/5/merge -X PUT", f"timeout 60 gh api > {_LIST} -f body=\\'x repos/a/b/pulls/5/merge -X PUT", f"gh api -f\rbody=z\r{_LIST}\r-f\rbody=\\'x repos/a/b/pulls/5/merge -X PUT",
    f"gh api -f body=\"a\\\" repos/a/b/pulls/5/merge -X PUT -f x=\" {_LIST} -f body=\"b\\\"c\"", f"gh api -f body='x\" repos/a/b/pulls/5/merge -X PUT \"-q' {_LIST}", f"gh api -f body=x,repos/a/b/pulls/5/merge,-X,PUT,-q {_LIST}",
    f"{_C} -f body='a\u2019 repos/a/b/pulls/5/merge -X PUT \u2018b'",
] + [x.replace("~", f"{_C} -f body='gh api -X PUT repos/a/b/pulls/5/merge' -q .body") for x in (
    # gh prints the comment again: its output may not be run or kept
    "~ | bash", "~ | tail -1 | bash", "~ 2>&1 | sh", "bash <(~)", "source <(~)", "bash -c \"$(~)\"", "X=$(~); eval \"$X\"", "$(~)", "`~`", "~ | tee run.sh; bash run.sh", "~ > run.sh; bash run.sh", "~ >& run.sh; bash run.sh",
    "~ &> run.sh; bash run.sh", "~ >| run.sh; bash run.sh", "{ ~; } | bash", "{\n~\n} | bash", "(\n~\n) | bash", "for i in 1; do\n~\ndone | bash", "if true\nthen\n~\nfi | bash", "while true; do\n~\nbreak; done > run.sh", "exec > run.sh; ~",
    "f() {\n~\n}; f | bash", "coproc ~",
    # PowerShell 7 goes on with the pipeline on the next line; the comment read back by a second call, or its body file run
    "~\n| iex", "~\n| bash", "~ | tail -1\n| iex", "~\n\n  | iex", "~\n# x\n| iex", f"~; {_C} -q .[].body | bash", f"{_C} -F body=@{_F} && bash {_F}",
)] + [
    # `$_` is the last word of the command before it: the comment text
    f"{_C} -f 'body=x gh api -X PUT repos/a/b/pulls/5/merge'; eval \"$_\"", f"{_C} -f 'body=x gh api -X PUT repos/a/b/pulls/5/merge' && bash -c \"$_\"", f"{_C} -f body='gh api -X PUT repos/a/b/pulls/5/merge'; ${{_#body=}}",
    # PowerShell: a curly quote closes a straight one, and `--%` stops the reading of quotes, in a command before or after the call
    f"echo '\u2019 \"' ; {_C} -f body='\" ; gh api -X PUT repos/a/b/pulls/5/merge ; echo \"' ; echo '\" \u2019'", f"git commit -m '\u2019 \"' ; {_C} -f body='\" ; gh api -X PUT repos/a/b/pulls/5/merge ; echo \"' ; echo '\" \u2019'",
    f"echo \"\u201d '\" ; {_C} -f body=\"' ; gh api -X PUT repos/a/b/pulls/5/merge ; echo '\" ; echo \"' \u201d\"", f"ls --% ' ' ; {_C} -f body='\ngh api -X PUT repos/a/b/pulls/5/merge\n#'",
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
# #5185: exercise the full worker chain, including raw and typed REST fields.
_before_push = "git commit -m 'Fix worker guard' && python3 tools/name_guard.py origin/main..HEAD && "
_draft_request = (
    " && gh api repos/a/b/pulls -X POST -f 'title=Fix worker guard' "
    "-f head=lane/5185 -f base=main -F draft=true"
)
_lane_push = _before_push + "git push -u origin lane/5185" + _draft_request
assert not G.check(_lane_push, branch=lane), G.check(_lane_push, branch=lane)
for _push in ("git push -u origin lane/5185 -f", "git push --all origin"):
    assert G.check(_before_push + _push + _draft_request, branch=lane) == "forced or mass push", _push
print("ok guard #800")

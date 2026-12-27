# #845: the `changes` job classifier (oren2/ci/changes.py) and the `if:` rules of tests.yml.
# Run: python3 oren2/ci/test_changes.py   (stdlib only, no network, no git history needed)
import shutil
import os, pathlib, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import changes as c

# 1. the file classifier: game = shards must run; everything else may skip them
GAME = ["tools/console/console_part.js", "oren2/talents.js", "oren2/core.html", "oren2/tests/run.sh", "oren2/cf/public/index.html", "oren2/kidname.json",
        ".gitattributes", ".github/workflows/tests.yml", ".github/workflows/deploy.yml", ".github/workflows/game-only.yml",
        ".github/workflows/preview.yml", ".github/actions/playwright/action.yml", ".github/workflows/some-new-one.yml"]
OTHER = ["tools/runner/runner.py", "FLOW.md", "CLAUDE.md", "docs/agents/flow-ci.md", "reports/10-owner-load.md",
         "projects.toml", "HOWTO.md", "oren2x/readme.md", "tools/oren2/x.py"]
for f in GAME: assert c.is_game(f), f"{f} must count as a game file"
for f in OTHER: assert not c.is_game(f), f"{f} must not count as a game file"
print("ok file classifier: game paths and the files the shards read")

# 2. sample lists (what changed -> do the shards run)
assert c.classify(["tools/runner/x.py", "FLOW.md"]) is False
assert c.classify(["tools/runner/x.py", "oren2/talents.js"]) is True        # one game file is enough
assert c.classify([".github/workflows/tests.yml"]) is True                  # a change to this very rule runs the shards
assert c.classify([]) is True                                               # nothing known = run (fail safe)
assert c.classify(["", "  "]) is True
print("ok sample lists, empty list runs everything")

# 3. the CLI: push to main always runs everything; a PR uses git diff base...head; a git failure runs everything
def git(d, *a): return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout
t = pathlib.Path(tempfile.mkdtemp())
git(t, "init", "-q", "-b", "main"); (t / "oren2").mkdir(); (t / "tools").mkdir()
(t / "oren2" / "a.js").write_text("a"); (t / "tools" / "b.py").write_text("b")
git(t, "add", "-A"); git(t, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
git(t, "update-ref", "refs/remotes/origin/main", "main")   # what actions/checkout fetches
git(t, "checkout", "-q", "-b", "pr")
(t / "tools" / "b.py").write_text("b2"); git(t, "add", "-A"); git(t, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "tools only")
def out(event, base="main"):
    f = t / "out.txt"; f.write_text("")
    r = subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name("changes.py"))], cwd=t, capture_output=True, text=True,
                       env={**os.environ, "EVENT": event, "BASE_REF": base, "GITHUB_OUTPUT": str(f)})
    assert r.returncode == 0, r.stderr
    return f.read_text().strip()
assert out("pull_request") == "game=false", "a tools-only PR skips the shards"
assert out("push") == "game=true", "main always runs everything"
assert out("pull_request", base="nope") == "game=true", "a failed git diff runs everything"
(t / "oren2" / "a.js").write_text("a2"); git(t, "add", "-A"); git(t, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "game")
assert out("pull_request") == "game=true", "a game change runs the shards"
print("ok CLI: tools-only PR skips, game PR runs, push to main runs, git failure runs")

# 4. tests.yml: the `if:` rules (parse) and the `tests` gate (the real script run with every combination)
wf = (pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "tests.yml").read_text()
def job(name):
    m = re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", wf, re.M); assert m, f"job {name} missing"; return m.group(1)
assert "changes" in re.findall(r"^  (\w+):\n", wf, re.M)
sh = job("shard")
assert re.search(r"^    needs: \[?(?:\w+, *)*changes(?:, *\w+)*\]?\s*$", sh, re.M), "shard needs changes"
assert re.search(r"^    if: .*needs\.changes\.outputs\.game == 'true'", sh, re.M), "shard runs only when changes says game"
for other in ("tools", "console"):
    assert not re.search(r"^    if: .*changes", job(other), re.M), f"{other} must run on every PR"
g = job("tests")
assert re.search(r"^    needs: \[[^\]]*\bchanges\b[^\]]*\bshard\b|^    needs: \[[^\]]*\bshard\b[^\]]*\bchanges\b", g, re.M), "tests needs changes and shard"
assert re.search(r"^    if: always\(\)", g, re.M), "tests must run even when a needed job fails or is skipped"
script = re.search(r"run: \|\n((?:          .*\n)+)", g).group(1)
def gate(event="pull_request", draft="false", **res):
    s = script.replace("${{ github.event_name }}", event).replace("${{ github.event.pull_request.draft }}", draft)
    for k, v in res.items(): s = s.replace("${{ needs.%s.result }}" % k.replace("__", "."), v).replace("${{ needs.%s }}" % k, v)
    s = s.replace("${{ needs.changes.outputs.game }}", res.get("game", "true")).replace("${{ needs.reuse.outputs.reused }}", res.get("reused", "false"))
    assert "${{" not in s, s
    return subprocess.run([shutil.which("bash") or "bash", "-e", "-c", s], capture_output=True, text=True).returncode
ok = dict(reuse="success", changes="success", shard="success", tools="success", console="success", game="true")
assert gate(**ok) == 0, "all green passes"
assert gate(**{**ok, "game": "false", "shard": "skipped"}) == 0, "skipped shard + no game files = success"
assert gate(**{**ok, "game": "true", "shard": "skipped"}) != 0, "skipped shard while changes said game must fail"
assert gate(**{**ok, "shard": "failure"}) != 0 and gate(**{**ok, "shard": "cancelled"}) != 0, "failed or cancelled shard fails"
assert gate(**{**ok, "game": "false", "shard": "failure"}) != 0 and gate(**{**ok, "game": "false", "shard": "cancelled"}) != 0
assert gate(**{**ok, "changes": "failure", "shard": "skipped", "game": ""}) != 0, "a failed changes job fails tests"
assert gate(**{**ok, "changes": "cancelled", "shard": "skipped", "game": ""}) != 0
for k in ("tools", "console"):
    assert gate(**{**ok, k: "failure"}) != 0 and gate(**{**ok, k: "skipped"}) != 0, f"{k} must still gate"
# #2468: a draft PR defers its shards (the job is then named `tests-draft`, never the required `tests`); every other part still counts
wait = {**ok, "shard": "skipped"}
assert gate(draft="true", **wait) == 0, "a draft game PR waits for its shards"
assert gate(draft="", **wait) != 0 and gate("push", draft="", **wait) != 0, "only a draft may skip them"
for k in ("tools", "console", "changes"): assert gate(draft="true", **{**wait, k: "failure"}) != 0, f"{k} still counts on a draft"
for v in ("failure", "cancelled"): assert gate(draft="true", **{**ok, "shard": v}) != 0
assert gate(**{**ok, "reuse": "failure"}) != 0, "a failed reuse job fails tests"
assert gate(**{**ok, "reuse": "skipped"}) == 0, "#5547: on a PR the reuse job is skipped"
assert gate("push", **{**ok, "reuse": "skipped"}) != 0, "on a push the reuse job must have run"
assert gate(**{**ok, "reused": "true", "shard": "skipped", "tools": "skipped", "console": "skipped"}) == 0, "reused tree: green without running the jobs"
assert gate(**{**ok, "reused": "true", "reuse": "failure"}) != 0, "reused needs the reuse job to succeed"
print("ok tests.yml: shard if:, tests gate for every shard/changes combination")

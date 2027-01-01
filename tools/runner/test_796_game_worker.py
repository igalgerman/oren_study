# #796 part D: a worker routed to the game repo gets a prompt that works in the game checkout: python tools/runner/test_796_game_worker.py
# Every file, script and skill the prompt orders exists in the REAL exported tree (tools/split/common.build_tree), the issue reader runs there over REST, and the PR goes to the game repo.
import os, sys, tempfile; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import importlib.util, json, re, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "oren2" / "ci" / "kidname_check.py").exists(): print("skip: no game tree here (#1378)"); sys.exit(0)   # game-tree-ok: the existence check itself
sys.path.insert(0, str(ROOT / "tools" / "split"))
import common as C
import hygiene_hooks, repos, runner as R, skill_usage
G, I = repos.GAME, repos.INFRA
assert G and I and G != I
repos.ROUTE_GAME = True

tree = Path(tempfile.mkdtemp(prefix="game-tree-")); paths = set(C.build_tree(ROOT, tree))

def ordered(text):
    """The repo paths a prompt names (a glob or a `<placeholder>` is a pattern, not a file) plus the skill file of every `mp-...` skill."""
    found = {m.rstrip(".") for m in re.findall(r"(?<![\w/.-])((?:tools|docs|oren2|\.claude|\.github)/[\w./*<>-]+|[A-Z][A-Z]+\.md)", text)}
    return {p for p in found if not re.search(r"[*<>]", p)} | {f".claude/skills/{s}/SKILL.md" for s in re.findall(r"\bmp-[a-z]+(?:-[a-z]+)*\b", text)}
def missing(text): return sorted(p for p in ordered(text) if p not in paths and not any(x.startswith(p.rstrip("/") + "/") for x in paths))

# the checker sees what the factory prompt orders and the game checkout lacks (the review finding)
factory = R.remote_worker_prompt(7, "pack")
assert {"docs/agents/worker-sheet.md", "tools/file.py"} <= set(missing(factory)), missing(factory)

mode0 = hygiene_hooks.mode
prompts = {}
for step0 in ("off", "on"):
    hygiene_hooks.mode = lambda m=step0: m
    for labels in (["pack", "area:game"], ["game"], ["core"]):
        for bug in (False, True):
            for retry in (False, True): prompts[step0, labels[0], bug, retry] = R.remote_worker_prompt(7, "pack", bug=bug, retry=retry, labels=labels)
hygiene_hooks.mode = mode0
for k, p in prompts.items():
    assert not missing(p), (k, "the prompt orders files that are not in the game checkout", missing(p))
    for want in (f"Fixes {I}#7", f"repos/{G}/pulls", f"repos/{G}/pulls/<PR>/ccr/ready_for_review", f"repos/{I}/issues/7/comments", "lane/7", "tools/runner/view.py issue 7", "mp-tdd", "mp-pr",
                 "tools/runner/run_tokens.py", "build_talents.py", "RESULT: DONE", "RESULT: STUCK wrong repo", "QUESTION:", "Never merge"):
        assert want in p, (k, want)
    assert f"repos/{I}/pulls" not in p and "file.py" not in p, k
    assert skill_usage.role_of(p) == ("worker-bug" if k[2] else "worker"), k
assert "mp-diagnosing-bugs" in prompts["off", "pack", True, False] and "already" in prompts["off", "pack", False, True]
assert R.remote_worker_prompt(7, "pack", labels=["pack", "area:factory"]) == factory, "a factory task keeps its prompt"
repos.ROUTE_GAME = False
assert R.remote_worker_prompt(7, "pack", labels=["game"]) == factory, "switch off: as before"
repos.ROUTE_GAME = True
print("ok #796 the game worker's prompt names only files of the game checkout")

# the PR command is the exact draft request the exported guard accepts
spec = importlib.util.spec_from_file_location("game_guard", tree / ".claude/hooks/guard.py"); guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
import shlex
cmd = next(c for c in re.findall(r"`([^`]+)`", prompts["off", "pack", False, False]) if c.startswith("gh api") and c.count("-f ") == 3)
assert guard.draft_body_file(shlex.split(cmd.replace("<title>", "A title").replace("<file>", "/tmp/body"))), cmd
print("ok #796 the PR command passes the guard of the game checkout")

# the prefix a routed start puts before the prompt names no folder of the factory machine
line = R.remote.sibling_line(G, "C:/work/factory", "C:/work/game")
assert "C:/work" not in line and G in line and I in line and not missing(line), line
print("ok #796 no factory-machine path in the prompt")

# the exported scripts really run in the game checkout: the reader over REST only (GraphQL is refused in a cloud session), with every page of comments
fake = Path(tempfile.mkdtemp(prefix="fakebin-"))
owner = "igalgerman"
page1 = [{"user": {"login": owner}, "body": f"c{i}", "created_at": "2027-01-01T00:00:00Z"} for i in range(99)] + [{"user": {"login": "stranger"}, "body": "bad", "created_at": "x"}]
(fake / "issue.json").write_text(json.dumps({"number": 7, "title": "T", "body": "the body", "user": {"login": owner}}), encoding="utf-8")
(fake / "p1.json").write_text(json.dumps(page1), encoding="utf-8")
(fake / "p2.json").write_text(json.dumps([{"user": {"login": owner}, "body": "the last one", "created_at": "2027-01-02T00:00:00Z"}]), encoding="utf-8")
(fake / "gh").write_text(f"""#!/bin/sh
case "$*" in
  "api repos/{I}/issues/7") cat "{fake}/issue.json";;
  "api repos/{I}/issues/7/comments?per_page=100&page=1") cat "{fake}/p1.json";;
  "api repos/{I}/issues/7/comments?per_page=100&page=2") cat "{fake}/p2.json";;
  *) echo "HTTP 403: GitHub GraphQL is not available" >&2; exit 1;;
esac
""", encoding="utf-8"); os.chmod(fake / "gh", 0o755)
env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"}
if os.name != "nt":                                      # a shell script stands in for gh
    run = lambda *a: subprocess.run([sys.executable, *a], cwd=tree, capture_output=True, text=True, encoding="utf-8", env=env)
    got = run("tools/runner/view.py", "issue", "7")
    assert got.returncode == 0 and "issue #7: T" in got.stdout and "the body" in got.stdout and "the last one" in got.stdout and "2027-01-02T00:00:00Z" in got.stdout, (got.stdout[-300:], got.stderr)
    assert "bad" not in got.stdout and "[1 comment(s) from untrusted authors hidden]" in got.stdout
    bad = run("tools/runner/view.py", "issue", "8")
    assert bad.returncode == 1 and "403" in bad.stdout, "a refused read is an error, never an empty issue"
    tok = run("tools/runner/run_tokens.py", str(fake / "none.jsonl"))
    assert tok.returncode == 0 and tok.stdout.startswith("TOKENS: input="), (tok.stdout, tok.stderr)
print("ok #796 the issue reader and the token script run in the game checkout")
print("ALL game worker tests passed")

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

# #6890: one fake GitHub (REST shapes) for the runner's reads and writes: the factory task, a game PR, a game report issue
OWNER = "igalgerman"
def cm(body, at, who=OWNER): return {"user": {"login": who}, "body": body, "created_at": at, "html_url": ""}
gh = {"factory": [cm("Runner: started (pack lane, remote)", "2027-01-01T10:00:00Z"), cm("the owner's extra point", "2027-01-01T10:01:00Z"), cm("SPAM", "2027-01-01T10:02:00Z", "stranger")],
      "pr": [], "reports": [], "report_comments": []}
PR = {"number": 5, "title": "T", "body": f"Fixes {I}#7", "state": "open", "user": {"login": OWNER}, "head": {"ref": "lane/7", "sha": "abc", "repo": {"full_name": G}},
      "base": {"ref": "main", "repo": {"full_name": G}}, "created_at": "2027-01-01T10:05:00Z", "html_url": f"https://github.com/{G}/pull/5"}
prs = [PR]
def fake_run(cmd, *a, **k):
    cmd = [str(x) for x in cmd]
    if cmd[:3] == ["gh", "issue", "comment"]:
        assert cmd[3:6] == ["7", "--repo", I], cmd
        gh["factory"].append(cm(Path(cmd[cmd.index("--body-file") + 1]).read_text(encoding="utf-8"), f"2027-01-01T11:{len(gh['factory']):02d}:00Z")); return 0, ""
    if cmd[:2] != ["gh", "api"]: return 1, "HTTP 403: GraphQL"
    path = cmd[2]; page1 = "page=" not in path or re.search(r"[?&]page=1(&|$)", path)
    def lst(x): return 0, json.dumps(x if page1 else [])
    def issue(num, title, body, cs, **more): return 0, json.dumps({"number": num, "title": title, "body": body, "user": {"login": OWNER}, "comments": len(cs), "updated_at": f"u{num}-{len(cs)}-{len(gh['factory'])}", **more})
    if path == f"repos/{I}/issues/7": return issue(7, "The game task", 'Do the "thing".\n\n## Acceptance\n1. point one', gh["factory"], labels=[{"name": l} for l in gh.get("labels", ["area:game"])])
    if path.startswith(f"repos/{I}/issues/7/comments"): return lst(gh["factory"])
    if path.startswith(f"repos/{G}/pulls?"): return lst(prs)
    if path == f"repos/{G}/pulls/5": return 0, json.dumps({**PR, "comments": len(gh["pr"]), "updated_at": f"p{len(gh['pr'])}"})
    if path.startswith(f"repos/{G}/issues/5/comments"): return lst(gh["pr"])
    if path.startswith(f"repos/{G}/issues?"): return lst([{"number": 9, "title": "factory report #7", "body": b["body"], "user": b["user"], "created_at": b["created_at"]} for b in gh["reports"]])
    if path == f"repos/{G}/issues/9": return issue(9, "factory report #7", "", gh["report_comments"])
    if path.startswith(f"repos/{G}/issues/9/comments"): return lst(gh["report_comments"])
    return 1, "HTTP 404"
R.run = fake_run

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
    for want in (f"Fixes {I}#7", f"repos/{G}/pulls", f"repos/{G}/pulls/<PR>/ccr/ready_for_review", f"repos/{G}/issues/<PR>/comments", "factory report #7", "The game task", "point one", "the owner's extra point", "lane/7", "mp-tdd", "mp-pr",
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

# #6890: no game-session prompt tells the session to add a repository (the add raises a permission card nobody answers) or to reach the factory repo
ADDS = re.compile(r"add_repo|access push|add it (and clone|only)|\badd [^.]{0,60}\bto (your|the) session", re.I)
FACTORY_CALL = re.compile(rf"repos/{I}/|--repo {I}\b|view\.py (issue|acceptance) 7`\)")
repos.set_pr_repo(G)
game = {"worker": prompts["off", "pack", True, True],
        "review": R.remote_review_prompt(7, 5),
        "re-review": R.rereview_prompt(7, 5, "a" * 40, "b" * 40),
        "fix": R.remote_fix_prompt(7, "1. FIX: this point", "lane/7", 5),
        "resolve": R.remote_resolve_prompt(7, ["oren2/talents.js"], repo=G),
        "resume": R.resume_where(["game"])[1] + R.remote.sibling_line(G, "C:/work/factory", "C:/work/game")}
repos.set_pr_repo(I)
for k, p in game.items():
    assert not ADDS.search(p), (k, ADDS.search(p)[0])
    hit = FACTORY_CALL.search(p)
    assert not hit, (k, p[max(0, hit.start() - 200):hit.end() + 50])
    if k != "resume":
        assert "The game task" in p and "point one" in p and "SPAM" not in p, (k, "the task is in the prompt, trusted parts only")
assert f"repos/{G}/issues/5/comments -F body=@" in game["review"]
print("ok #6890 no game-session prompt adds a repository or calls the factory repo")
# the two report commands pass the guard of the game checkout
posts = [c.replace("<PR>", "5").replace("<file>", "/tmp/report") for c in re.findall(r"`(gh api -X POST repos/[^`]+/issues[^`]*)`", game["worker"])]
assert len(posts) == 2, posts
for c in posts: assert not guard.check(c, branch=lambda: "lane/7"), (c, guard.check(c, branch=lambda: "lane/7"))   # '' / None = allowed
print("ok #6890 both report commands pass the game guard")

# #6890: the session reports in the game repo; the runner copies that report to the factory issue, once
since = "2027-01-01T10:00:00Z"
def status(): return R.remote.status(7, run=fake_run, since=since)
def copies(): return [c["body"] for c in gh["factory"] if "game-relay" in c["body"]]
gh["pr"] = [cm("RESULT: DONE old run", "2027-01-01T09:00:00Z"), cm("VERDICT: PASS", "2027-01-01T10:10:00Z"), cm("RESULT: STUCK not ours", "2027-01-01T10:11:00Z", "stranger")]
assert status()["state"] == "working" and not copies(), copies()
gh["pr"].append(cm("SKILLS-USED: mp-tdd\nRESULT: DONE " + PR["html_url"], "2027-01-01T10:20:00Z"))
st = status()
assert st["state"] == "done" and PR["html_url"] in st["line"] and len(copies()) == 1 and "SKILLS-USED: mp-tdd" in copies()[0], (st, copies())
assert status()["state"] == "done" and len(copies()) == 1, "copied once only"
# no PR yet: the report is the game issue 'factory report #7' and its comments
del prs[:]; del gh["factory"][3:]
gh["pr"] = []
gh["reports"] = [cm("QUESTION: which colour, red or blue?", "2027-01-01T10:30:00Z")]
st = status()
assert st["state"] == "question" and "red or blue" in st["line"] and len(copies()) == 1, (st, copies())
gh["report_comments"] = [cm("RESULT: STUCK no way", "2027-01-01T10:40:00Z")]
st = status()
assert st["state"] == "stuck" and len(copies()) == 2, (st, copies())
print("ok #6890 a game session's report reaches the factory issue once, trusted and of this run only")
# a game PR of an issue without a game label (the thread knows the PR's repo): its report is copied too; a factory task's status reads no game repo
gh["labels"] = []; gh["report_comments"].append(cm("RESULT: DONE x", "2027-01-01T10:50:00Z"))
assert status()["state"] == "stuck" and len(copies()) == 2, "a factory task: nothing copied"
repos.set_pr_repo(G)
assert status()["state"] == "done" and len(copies()) == 3, copies()
repos.set_pr_repo(None)
print("ok #6890 a game PR's report is copied whatever the labels; a factory task reads no game repo")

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

"""#6540: while main's tests run, a few PRs that share no file with the untested commits may merge (merge_group_max); red, unknown, shared or a protected area waits.
Seam: merge.merge_pr against a fake GitHub (commits on main, their workflow runs and check runs, one open PR). Run: python3 tools/runner/test_merge_group.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, sys, threading, time
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, merge as MG, main_red as M, localcfg
import fakegh
fakegh.install()

HEAD = "f" * 40
DONE, RUNNING, WAITING = ("completed", "success"), ("in_progress", None), ("queued", None)
RED, CANCELLED = ("completed", "failure"), ("completed", "cancelled")

class GitHub:
    """main = commits, newest first. A run that is WAITING or CANCELLED has no `tests` check yet (as on GitHub): only the quick kidname check is there, and it is green."""
    def __init__(s, *main, files=("tools/x.py",), checks="SUCCESS"):
        s.main, s.files, s.checks, s.calls, s.down, s.labels, s.patch, s.previous, s.head = list(main), list(files), checks, [], "", [], "+x = 1", {}, HEAD
        s.merged, s.slow = [], 0
    def commit(s, ref): return s.main[0] if ref == "main" else next(c for c in s.main if c["sha"] == ref)
    def gh(s, *a, **k):
        s.calls.append(a)
        if a[0] == "api" and s.down and re.search(s.down, a[1]): return 1, "HTTP 502"
        if a[:2] == ("pr", "view"):
            return 0, json.dumps({"number": 7, "state": "OPEN", "isDraft": False, "labels": [], "headRefOid": s.head, "headRefName": "lane/5", "body": "Fixes #5", "mergeable": "MERGEABLE",
                                  "commits": [{"committedDate": "2030-01-01T10:00:00Z"}],
                                  "comments": [{"body": "VERDICT: PASS\nTEST: T0", "createdAt": "2030-01-01T11:00:00Z", "author": {"login": "igalgerman"}}],
                                  "autoMergeRequest": None, "files": [{"path": f} for f in s.files],
                                  "statusCheckRollup": [{"name": "tests", "workflowName": "tests", "conclusion": s.checks, "status": "COMPLETED" if s.checks else "IN_PROGRESS", "startedAt": "2030-01-01T12:00:00Z"}]})
        if a[:2] == ("pr", "diff"):
            return 0, "\n".join(f"diff --git a/{path} b/{path}\n{s.patch}" for path in s.files)
        if a[:2] == ("pr", "merge"):
            assert "--squash" in a and "--match-head-commit" in a, a
            time.sleep(s.slow); s.land(list(s.files)); s.merged.append(a[2]); return 0, ""
        if a[0] != "api": return 0, ""
        path = a[1].split("repos/", 1)[1].split("/", 2)[2]
        if m := re.match(r"commits/(\w+)/check-runs\?", path):
            c = s.commit(m[1]); st, con = c["tests"]
            rows = [{"name": "name-check", "status": "completed", "conclusion": "success", "check_suite": {"id": 2}}]
            if c["tests"] not in (WAITING, CANCELLED): rows.append({"name": "tests", "status": st, "conclusion": con, "check_suite": {"id": 1}, "html_url": "u"})
            if c.get("shard"): rows.append({"name": "shard (1)", "status": "completed", "conclusion": c["shard"], "check_suite": {"id": 1}, "html_url": "u"})
            return 0, json.dumps({"check_runs": [{**r, "head_sha": c["sha"]} for r in rows]})
        if m := re.match(r"actions/runs\?head_sha=(\w+)", path):
            c = s.commit(m[1]); st, con = c["tests"]
            rows = [{"name": "kidname", "check_suite_id": 2, "status": "completed", "conclusion": "success", "run_attempt": 1}]
            if not c.get("no_run"): rows.append({"name": "tests", "check_suite_id": 1, "status": st, "conclusion": con, "run_attempt": c.get("attempt", 1)})
            return 0, json.dumps({"workflow_runs": rows})
        if path.startswith("commits?"): return 0, "[]"                 # nothing landed on main after this PR's CI started
        if m := re.match(r"commits/(\w+)$", path):
            i = s.main.index(s.commit(m[1])); c = s.main[i]
            parents = [{"sha": s.main[i + 1]["sha"]}] if i + 1 < len(s.main) else []
            return 0, json.dumps({"sha": c["sha"], "parents": parents * c.get("parents", 1), "commit": {"message": f"Change (#{c['pr'] - 1}) (#{c['pr']})\n\nbody (#999)"},
                                  "files": [{"filename": f, **({"previous_filename": c["was"]} if c.get("was") else {})} for f in c["files"]]})
        if path == "pulls/7": return 0, json.dumps({"changed_files": len(s.files)})
        if path.startswith("pulls/7/files"): return 0, json.dumps([{"filename": f, "status": "renamed" if f in s.previous else "modified", "patch": s.patch, **({"previous_filename": s.previous[f]} if f in s.previous else {})} for f in s.files])
        return 0, ""
    def land(s, files):
        """A merge: a new commit on main. GitHub keeps one running and one waiting run of main, a newer push cancels the waiting one."""
        for c in s.main:
            if c["tests"] == WAITING: c["tests"] = CANCELLED
        s.main.insert(0, commit(100 + len(s.main), files, WAITING if any(c["tests"] == RUNNING for c in s.main) else RUNNING))

def commit(pr, files, tests, **more): return {"sha": f"{pr:040x}", "pr": pr, "files": list(files), "tests": tests, **more}
BASE = lambda: commit(50, ["tools/base.py"], DONE)
A = lambda **k: commit(51, ["tools/a.py"], k.pop("tests", RUNNING), **k)

R.HIS_REASON = lambda pr, log=None: ""
R.ISSUE_LABELS = lambda n, log=None: G.labels
R.GATE = R.GATE_APPROVED = lambda *a, **k: "none"
R.MERGE_OK = lambda *a: "open"; R.APPROVER_OK = lambda *a, **k: True; R.REVIEW_OK = lambda *a, **k: True; R.AUTO_OK = lambda *a, **k: False      # every gate of the PR itself is open: only main decides
R.OWNER_GATE_NOTE = lambda *a, **k: None
_block = R.merge_block
R.merge_block = lambda pr, *a, **k: ""
R.gh = lambda *a, **k: G.gh(*a, **k)
R.run = lambda cmd, **k: G.gh(*cmd[1:]) if cmd[0] == "gh" else (0, "")
R.CFG["merge_group_max"] = 2

def attempt(world):
    global G
    G = world; before = len(G.merged)
    rc, line = MG.merge_pr("7")
    assert (rc == 0) == (len(G.merged) == before + 1), (rc, line, G.merged)
    return rc == 0, line
def merges(world, why=""):
    ok, line = attempt(world); assert ok, f"{why}: {line}"
def waits(world, *words):
    ok, line = attempt(world); assert not ok and "main CI is" in line and all(w in line for w in words), (words, line)

# 1. main's tests run, the last finished run was green: a PR on other files merges, then one more; the third waits. A green main opens the way again.
g = GitHub(A(), BASE()); merges(g, "no shared file")
g.files = ["tools/y.py"]; merges(g, "the second one")
assert [c["tests"] for c in g.main] == [WAITING, CANCELLED, RUNNING, DONE]
g.files = ["tools/z.py"]; waits(g, "pending", "2")
g.main[2]["tests"] = DONE; g.main[0]["tests"] = RUNNING      # the first run ends green, the newest starts: the replaced one in the middle still counts as untested
merges(g, "two untested commits: one more")
g.files = ["tools/w.py"]; waits(g, "pending")
g.main[0]["tests"] = DONE; merges(g, "main green: as today")

# 2. a shared file is refused: with any untested commit, also a replaced one, also under an old name; the built game copies never count
waits(GitHub(A(), BASE(), files=["tools/a.py", "docs/n.md"]), "tools/a.py")
waits(GitHub(commit(52, ["tools/b.py"], WAITING), A(), BASE(), files=["tools/a.py"]), "tools/a.py")
waits(GitHub(commit(52, ["tools/b.py"], WAITING, was="tools/old.py"), A(), BASE(), files=["tools/old.py"]), "tools/old.py")
g = GitHub(A(), BASE(), files=["tools/new.py"]); g.previous = {"tools/new.py": "tools/a.py"}; waits(g, "tools/a.py")
merges(GitHub(A(), BASE(), files=["tools/base.py"]), "the last green commit itself was tested")
assert MG.group_shared([{"files": {"oren2/index.html", "oren2/talents.js"}}], {"oren2/index.html"}) == []      # game-tree-ok: only path names

# 3. red is refused: main itself, an older untested commit, a failed shard of a run that is not over, a red run that was started again
waits(GitHub(A(tests=RED), BASE()), "red")
waits(GitHub(commit(52, ["tools/b.py"], RUNNING), A(tests=RED), BASE()), "red")
waits(GitHub(A(shard="failure"), BASE()), "red")
waits(GitHub(A(attempt=2), BASE()))
waits(GitHub(commit(52, ["tools/b.py"], WAITING), A(attempt=2), BASE()))

# 4. unknown is refused: a read that failed, no run of the tests yet, a merge commit, no green commit in reach
for down in ("check-runs", r"actions/runs", r"commits/main$", r"pulls/7/files", r"pulls/7$"):
    g = GitHub(A(), BASE()); g.down = down; waits(g)
g = GitHub(commit(52, ["tools/b.py"], WAITING), A(), BASE()); g.down = rf"commits/{51:040x}"; waits(g)
waits(GitHub(A(no_run=True), BASE()))
waits(GitHub(A(parents=2), BASE()))
waits(GitHub(A()))
waits(GitHub(commit(52, [f"tools/{i}.py" for i in range(300)], RUNNING), BASE()))      # GitHub may have cut the list of files

# 5. a waiting test run is never a green main (GitHub shows only the quick kidname check then)
assert M.classify({"sha": "x", "runs": [{"name": "name-check", "workflow": "kidname", "status": "completed", "conclusion": "success"}], "workflows": [{"name": "tests", "status": "queued"}]})[0] == "pending"

# 6. the PR's own checks must be green, on the head that was reviewed
waits(GitHub(A(), BASE(), checks="")); waits(GitHub(A(), BASE(), checks="FAILURE"))
g = GitHub(A(), BASE()); g.head = "e" * 40; G = g
assert MG.main_merge_hold(R.gh, [5], pr="7", sha=HEAD), "another head than the reviewed one"

# 7. these areas wait for a green main as before; with a green main they merge
for f in (".github/workflows/tests.yml", ".github/actions/playwright/action.yml", "tools/runner/merge.py", "tools/runner/merge_rules.py", "tools/runner/approver.py", "tools/runner/main_red.py",
          "tools/runner/runner_ci.py", "tools/split/guards.py", "tools/runner/close_gate.py", "tools/runner/trust.py", ".claude/hooks/x.py", "tools/name_guard.py", "tools/console/deploy.py",
          "tools/runner/deploy_watch.py", "tools/console/migrations/0099_x.sql", "oren2/talents.js", "oren2/index.html"):      # game-tree-ok: only path names
    waits(GitHub(A(), BASE(), files=["docs/n.md", f]), f)
    merges(GitHub(A(tests=DONE), BASE(), files=["docs/n.md", f]), f)
g = GitHub(A(), BASE(), files=["tools/x.py"]); g.previous = {"tools/x.py": "tools/runner/merge.py"}; waits(g, "tools/runner/merge.py")
g = GitHub(A(), BASE(), files=["tools/runner/config.toml"]); g.patch = "@@ -1 +1 @@\n-merge_group_max = 2\n+merge_group_max = 9"; waits(g, "config.toml")
merges(GitHub(A(), BASE(), files=["FLOW.md", "tools/runner/watchdog.py", "tools/test_x.py"]), "any other file")

# 8. the repair of a red main merges as before; nothing else does
g = GitHub(A(tests=RED), BASE()); g.labels = ["P0", "main-red"]; merges(g, "the repair")

# 9. one switch: 0 (or no setting) = one at a time, a bigger number is never more than 2
for off in (0, None):
    R.CFG["merge_group_max"] = off; g = GitHub(A(), BASE()); waits(g, "pending")
    assert not [c for c in g.calls if "pulls/7" in str(c)], "off: no extra read"
R.CFG["merge_group_max"] = 9; waits(GitHub(commit(53, ["tools/c.py"], WAITING), commit(52, ["tools/b.py"], CANCELLED), A(), BASE()))
R.CFG["merge_group_max"] = 2
assert localcfg.load()["merge_group_max"] == 2, "the shipped setting"

# 10. no gate is skipped: a PR its own guard refuses is refused before main is asked
R.merge_block = lambda pr, *a, **k: "no review PASS"
g = GitHub(A(), BASE()); ok, line = attempt(g); assert not ok and "no review PASS" in line and not [c for c in g.calls if "check-runs" in str(c)], line
R.merge_block = lambda pr, *a, **k: ""

# 11. two merges at the same moment: main is checked and merged by one at a time, so together they never pass the limit
G = GitHub(commit(52, ["tools/b.py"], WAITING), A(), BASE()); G.slow = 0.3
got = []; ts = [threading.Thread(target=lambda: got.append(MG.merge_pr("7")[0])) for _ in range(2)]
for t in ts: t.start()
for t in ts: t.join()
assert sorted(got) == [0, 1] and len(G.merged) == 1, (got, G.merged)
print("OK test_merge_group #6540")

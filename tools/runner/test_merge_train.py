"""#6813: 2 to 4 ready PRs of one repo are tested together once (a candidate: main + these PRs) and merge together; a red or conflicting one leaves, the others go on.
Seam: merge_group.join, the call every ready PR makes in merge._ci_integrate, against a fake GitHub whose trees are real contents. Run: python3 tools/runner/test_merge_train.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import hashlib, json, re, sys
sys.argv.append("--dry-run")
import runner as R, merge as MG, merge_group as T, localcfg
import fakegh
fakegh.install()

h = lambda x: hashlib.sha1(json.dumps(x, sort_keys=True).encode()).hexdigest()
DAY = 86400
WF = open(R.ROOT / ".github/workflows/tests.yml", encoding="utf-8").read()

class Hub:
    """One repo. A commit = {files: {path: text}, parent, msg}; a PR changes whole files. Two PRs that change the same file to another text conflict."""
    def __init__(s, repo):
        s.repo, s.commits, s.refs, s.prs, s.bad, s.runs, s.merged, s.log, s.workflow, s.down, s.after_merge = repo, {}, {}, {}, set(), [], [], [], WF, "", None
        s.main_state, s.cand_state, s.red_main = "success", None, False
        s.refs["main"] = s.commit({"base.txt": "0"}, None, "start")
    def commit(s, files, parent, msg):
        sha = h([files, parent, msg, len(s.commits)]); s.commits[sha] = {"files": dict(files), "parent": parent, "msg": msg}; return sha
    def pr(s, n, files, **more):
        s.prs[n] = {"files": files, "head": h([s.repo, n, files]), "state": "OPEN", "labels": [], "green": True, "block": "", **more}; return s.prs[n]
    def files(s, ref): return s.commits[s.refs.get(ref, ref)]["files"]
    def tree(s, sha): return h(s.commits[sha]["files"])
    def apply(s, base, p):
        """main's text of a file the PR was not built on = a conflict."""
        now = s.files(base)
        if any(f in now and now[f] not in (t, p.get("old", {}).get(f, "0")) for f, t in p["files"].items()): return None
        return {**now, **p["files"]}
    def land(s, files, msg):
        s.refs["main"] = s.commit(files, s.refs["main"], msg); return s.refs["main"]
    def state_of(s, sha):
        if sha == s.refs["main"]: return "failure" if s.red_main else s.main_state
        if s.cand_state is not None: return s.cand_state
        names = {n for n, p in s.prs.items() if all(s.commits[sha]["files"].get(f) == t for f, t in p["files"].items())}
        return "failure" if any(b <= names for b in map(set, s.bad)) else "success"
    def gh(s, *a):
        s.log.append(a)
        if s.down and re.search(s.down, " ".join(map(str, a))): return 1, "HTTP 502"
        if a[:2] == ("pr", "view"):
            p = s.prs[int(a[2])]
            return 0, json.dumps({"number": int(a[2]), "state": p["state"], "isDraft": False, "headRefOid": p["head"], "headRefName": p.get("branch", f"lane/{a[2]}"), "labels": [{"name": l} for l in p["labels"]], "body": "",
                                  "isCrossRepository": False, "files": [{"path": f} for f in p["files"]],
                                  "statusCheckRollup": [{"name": "tests", "workflowName": "tests", "status": "COMPLETED", "conclusion": "SUCCESS" if p["green"] else "FAILURE"}]})
        if a[:2] == ("pr", "merge"):
            p = s.prs[int(a[2])]; assert "--squash" in a and a[a.index("--match-head-commit") + 1] == p["head"] and "--admin" not in a, a
            files = s.apply("main", p)
            if files is None: return 1, "merge conflict"
            if p.get("server_adds"): files = {**files, **p["server_adds"]}
            s.land(files, f"PR {a[2]} (#{a[2]})\n\n" + a[a.index("--body") + 1]); p["state"] = "MERGED"; s.merged.append(int(a[2]))
            if s.after_merge: s.after_merge(int(a[2]))
            return 0, ""
        assert a[0] == "api", a
        args = [x for x in a[1:] if not x.startswith("-")]; path = next(x for x in args if x.startswith("repos/"))
        assert path.startswith(f"repos/{s.repo}/"), ("a call to the other repo", path)
        path, f = path[len(f"repos/{s.repo}/"):], dict(x.split("=", 1) for x in args if "=" in x and not x.startswith("repos/"))
        if "DELETE" in a: s.refs.pop(path.split("git/refs/heads/")[1]); return 0, ""
        if path == "git/refs":
            name = f["ref"].removeprefix("refs/heads/"); s.refs[name] = f["sha"]
            if name.startswith("merge-group/"): s.runs.append(f["sha"])
            return 0, "{}"
        if path == "merges":
            p = next(p for p in s.prs.values() if p["head"] == f["head"]); files = s.apply(f["base"], p)
            if files is None: return 1, "gh: Merge conflict (HTTP 409)"
            s.refs[f["base"]] = sha = s.commit(files, s.refs[f["base"]], f["commit_message"])
            return 0, json.dumps({"sha": sha, "commit": {"tree": {"sha": s.tree(sha)}}})
        if path.startswith("contents/.github/workflows/tests.yml"):
            import base64; return 0, json.dumps({"content": base64.b64encode(s.workflow.encode()).decode()})
        if m := re.match(r"commits/([\w/.-]+)/check-runs", path):
            sha = s.refs.get(m[1], m[1]); st = s.state_of(sha)
            return 0, json.dumps({"check_runs": [] if st == "none" else [{"name": "tests", "head_sha": sha, "status": "in_progress" if st == "pending" else "completed", "conclusion": None if st == "pending" else st, "check_suite": {"id": 1}, "html_url": "https://run/1"}]})
        if m := re.match(r"actions/runs\?head_sha=(\w+)", path):
            st = s.state_of(m[1])
            return 0, json.dumps({"workflow_runs": [] if st == "none" else [{"name": "tests", "check_suite_id": 1, "status": "in_progress" if st == "pending" else "completed", "conclusion": None if st == "pending" else st, "run_attempt": 1}]})
        if m := re.match(r"commits/(\w+)$", path):
            sha = s.refs.get(m[1], m[1]); c = s.commits[sha]
            return 0, json.dumps({"sha": sha, "parents": [{"sha": c["parent"]}], "commit": {"message": c["msg"], "tree": {"sha": s.tree(sha)}}})
        if re.match(r"issues/\d+/comments", path): s.comments = getattr(s, "comments", []) + [(int(path.split("/")[1]), f["body"])]; return 0, "{}"
        raise AssertionError(a)

clock = [1_800_000_000.0]
class Time:
    """The wait of a thread: one step of the clock, then the other PRs take their turn."""
    time = staticmethod(lambda: clock[0])
    strftime, localtime = staticmethod(R.time.strftime), staticmethod(R.time.localtime)
    on_sleep = None
    @staticmethod
    def sleep(s):
        clock[0] += s
        if Time.on_sleep: Time.on_sleep()

HUB = {}
R.gh = lambda *a, **k: HUB[R.cur_repo()].gh(*a)
R.run = lambda cmd, **k: R.gh(*cmd[1:]) if cmd[0] == "gh" else (0, "")
R._approver_files_read = lambda pr, log=None: ([{"path": f} for f in HUB[R.cur_repo()].prs[int(pr)]["files"]], {f: "+x" for f in HUB[R.cur_repo()].prs[int(pr)]["files"]}, "ok")
R.ISSUE_LABELS = lambda n, log=None: HUB[R.cur_repo()].prs.get(n, {}).get("issue_labels", [])
R.merge_block = lambda pr, *a, **k: HUB[R.cur_repo()].prs[int(pr)]["block"]
import review_log
review_log.head_covered = lambda pr, sha, runs: not HUB[R.cur_repo()].prs[int(pr)].get("unreviewed")
NOTED = []
MG.APPROVER_NOTICE = lambda pr, sha, log=None: NOTED.append(pr)
R.OWNER_GATE_NOTE = lambda *a, **k: None
T.CLOCK = Time
GAME = R.repos.GAME
assert GAME and GAME != R.REPO, "two repos"

def fresh(repo=None, size=4, proven=True):
    repo = repo or R.REPO
    R.CFG["merge_group_size"] = size; Time.on_sleep = None; NOTED.clear()
    HUB[repo] = hub = Hub(repo)
    T.save(repo, {"proven": clock[0] - 2 * DAY} if proven else {})
    return hub

class Stop(Exception): pass
def one(hub, n):
    """PR n takes ONE look: what join answers, or 'waits'."""
    def stop(): raise Stop
    prev, Time.on_sleep = Time.on_sleep, stop
    try:
        with R.in_repo(hub.repo): got = T.join(n, n, hub.prs[n]["head"], None)
        return "alone" if got is None else got
    except Stop: return "waits"
    except MG.GateUnreadable as e: return f"next pass: {e}"
    finally: Time.on_sleep = prev
def ready(hub, *ns):
    """The PRs became ready while an earlier test ran: they are in the line, oldest first."""
    st = T.load(hub.repo)
    for i, n in enumerate(ns): st.setdefault("ready", {})[str(n)] = {"n": n, "pr": n, "sha": hub.prs[n]["head"], "since": clock[0] - 100 + i, "seen": clock[0]}
    T.save(hub.repo, st)
def rounds(hub, *ns, most=30):
    """The PRs take turns until each has an answer."""
    got = {}
    for _ in range(most):
        for n in ns:
            if n not in got and (a := one(hub, n)) != "waits": got[n] = a
        if len(got) == len(ns): return got
        clock[0] += 60
    raise AssertionError((got, hub.log[-5:]))
MERGED = lambda n: (0, f"merged PR #{n}")

for repo in (R.REPO, GAME):      # Acceptance 1, 2, 8: the same in both repos
    src = "oren2/talents.js" if repo == GAME else "tools/a.py"      # game-tree-ok: only path names
    # 1. one ready PR goes alone at once; no candidate, no wait to fill a group
    hub = fresh(repo); hub.pr(1, {src: "1"}); assert one(hub, 1) == "alone" and not hub.runs

    # 2. four ready: ONE candidate = main + the four, oldest first, one test run; green = four squash commits in the same order, the last tree is the tested one
    hub = fresh(repo)
    for n in (1, 2, 3, 4): hub.pr(n, {src if n == 1 else f"tools/f{n}.py": str(n)})
    ready(hub, 3, 1, 4, 2); start = hub.refs["main"]
    got = rounds(hub, 1, 2, 3, 4); assert got == {n: MERGED(n) for n in (1, 2, 3, 4)}, got
    assert hub.merged == [3, 1, 4, 2] and len(hub.runs) == 1, (hub.merged, hub.runs)
    cand, sha, msgs = hub.runs[0], hub.refs["main"], []
    assert hub.tree(sha) == hub.tree(cand), "what merged is what was tested"
    while sha != start: msgs.append(hub.commits[sha]["msg"]); sha = hub.commits[sha]["parent"]
    assert len(msgs) == 4 and all(f"\nMerge-group: {cand}" in "\n" + m for m in msgs), "each squash commit names the candidate (the reuse job reads it)"
    assert sorted(NOTED) == [1, 2, 3, 4], "the notices of a normal merge are made once per PR"

# 3. the two repos never wait for each other: a group under test in one, the other starts and merges its own
a, b = fresh(R.REPO), fresh(GAME); a.cand_state = "pending"
for hub in (a, b): hub.pr(1, {"tools/a.py": "1"}); hub.pr(2, {"tools/b.py": "2"}); ready(hub, 1, 2)
assert one(a, 1) == one(a, 2) == "waits" and rounds(b, 1, 2) == {1: MERGED(1), 2: MERGED(2)} and not a.merged
with R.in_repo(GAME): game_lock = MG.main_lock(1).path
assert game_lock != MG.main_lock(1).path, "one merge lock per repo"

def pair(**more):
    hub = fresh(**more); hub.pr(1, {"tools/a.py": "1"}); hub.pr(2, {"tools/b.py": "2"}); ready(hub, 1, 2); return hub

# 4. main moved while the candidate was tested: nothing of it merges, a new candidate is built on the new main
hub = pair(); hub.cand_state = "pending"; assert one(hub, 1) == "waits"
new = hub.land({**hub.files("main"), "tools/hand.py": "x"}, "by hand"); hub.cand_state = None
assert rounds(hub, 1, 2) == {1: MERGED(1), 2: MERGED(2)} and len(hub.runs) == 2 and hub.commits[hub.runs[1]]["files"]["tools/hand.py"] == "x"
# ... also when it moves in the last moment, between the first and the second merge: the rest is built and tested again
hub = pair(); hub.after_merge = lambda n: n == 1 and hub.land({**hub.files("main"), "tools/hand.py": "x"}, "by hand")
got = rounds(hub, 1, 2); assert got[1] == MERGED(1) and hub.merged[0] == 1 and len([x for x in hub.merged if x == 2]) == (got[2] != "alone"), got
assert got[2] == "alone", "one is left: it goes alone, as today"
# ... a tree that is not the tested one after the first merge stops the group too
hub = pair(); hub.prs[1]["server_adds"] = {"tools/odd.py": "?"}; got = rounds(hub, 1, 2); assert hub.merged == [1] and got[2] == "alone", (hub.merged, got)

# 5. a head that changed after the test never merges on it
hub = pair(); hub.cand_state = "pending"; assert one(hub, 1) == "waits"
hub.prs[2]["head"] = "e" * 40; hub.cand_state = None
assert one(hub, 1) in ("waits", "alone") and hub.merged == [], hub.merged

# 6. red: halves, until the bad one is alone; it leaves with the reason and goes to its fix round, the good ones merge
hub = fresh()
for n in (1, 2, 3, 4): hub.pr(n, {f"tools/f{n}.py": str(n)})
hub.bad = [{3}]; ready(hub, 1, 2, 3, 4); got = rounds(hub, 1, 2, 3, 4)
assert sorted(hub.merged) == [1, 2, 4] and got[3][0] == 6 and got[3][1].startswith("CI RED\n") and "https://run/1" in got[3][1], got
assert [n for n, t in hub.comments] == [3] and "https://run/1" in hub.comments[0][1], "the reason is on the PR"
assert len(hub.runs) == 5, "1234 red, 12 green, 34 red, 3 red, 4 green"
assert one(hub, 3) == "alone", "the same head is not put in a group again"
# ... two that only break together: the first lands, the second leaves
hub = pair(); hub.bad = [{1, 2}]; got = rounds(hub, 1, 2); assert hub.merged == [1] and got[2][0] == 6, got

# 7. a conflict leaves the same way; the others are tested and merge without it
hub = fresh(); hub.pr(1, {"tools/a.py": "1"}); hub.pr(2, {"tools/a.py": "other"}); hub.pr(3, {"tools/c.py": "3"}); ready(hub, 1, 2, 3)
got = rounds(hub, 1, 2, 3); assert hub.merged == [1, 3] and got[2] == "alone" and len(hub.runs) == 1, got
assert [n for n, t in hub.comments] == [2] and "conflict" in hub.comments[0][1]

# 8. who never joins: each goes the way of today (it waits for a green main there)
ALONE = [".github/workflows/tests.yml", ".github/actions/playwright/action.yml", "tools/runner/merge.py", "tools/runner/merge_group.py", "tools/runner/approver.py", "tools/runner/trust.py", ".claude/hooks/x.py", "tools/name_guard.py",
         "tools/console/deploy.py", "oren2/cf/tools/deploy.sh", "oren2/ci/tour.js", "oren2/cf/migrations/0099_x.sql", "oren2/cf/wrangler.toml", "tools/runner/credit_tick.py", "tools/playlog.py", "oren2/kidname.json", "tools/split/mirror.py", ".mirror-state",
         "tools/runner/api_key_store.py", "tools/runner/secret_x.py"]      # game-tree-ok: only path names
for f in ALONE:
    hub = fresh(); hub.pr(1, {f: "1"}); hub.pr(2, {"tools/b.py": "2"}); hub.pr(3, {"tools/c.py": "3"}); ready(hub, 2, 3)
    assert one(hub, 1) == "alone", f
    assert rounds(hub, 2, 3) == {2: MERGED(2), 3: MERGED(3)}, "the others do not wait for it"
for more in ({"labels": ["mirror"]}, {"branch": "mirror/abc"}, {"labels": ["owner-merge"]}, {"labels": ["no-automerge"]}, {"green": False}, {"issue_labels": ["P0", "main-red"]}):
    hub = fresh(); hub.pr(1, {"tools/a.py": "1"}, **more); hub.pr(2, {"tools/b.py": "2"}); ready(hub, 2)
    assert one(hub, 1) == "alone" and not hub.runs, more
for f in ("oren2/talents.js", "oren2/index.html", "oren2/core.html", "oren2/keyboard.js", "tools/runner/watchdog.py", "docs/n.md"):      # game-tree-ok: only path names
    hub = fresh(); hub.pr(1, {f: "1"}); hub.pr(2, {"tools/b.py": "2"}); ready(hub, 2); assert one(hub, 1) == "waits" and len(hub.runs) == 1, f

# 9. nothing starves: the oldest ready PR is in every next group, whatever keeps coming
hub = fresh(size=2)
for n in range(1, 8): hub.pr(n, {f"tools/f{n}.py": str(n)})
ready(hub, 5, 1, 2); hub.cand_state = "pending"
assert one(hub, 1) == "waits" and {m["pr"] for m in T.load(hub.repo)["group"]["prs"]} == {5, 1}, "the two oldest"
clock[0] += 60; assert one(hub, 7) == "waits"; clock[0] += 5; assert one(hub, 6) == "waits"
hub.cand_state = None; rounds(hub, 1, 5, 2, 7, 6); assert hub.merged[:4] == [5, 1, 2, 7], hub.merged

# 10. no gate is skipped: each is asked again for the tested head right before the merge; a refusal stops the whole group, nothing merges
for spoil, word in (({"block": "PR has label blocked"}, "blocked"), ({"unreviewed": True}, "review"), ({"state": "CLOSED"}, "open"), ({"green": False}, "green")):
    hub = pair(); hub.cand_state = "pending"; assert one(hub, 2) == one(hub, 1) == "waits"
    hub.cand_state = None; hub.prs[2].update(spoil)
    got = one(hub, 1); assert hub.merged == [] and got == "alone", (spoil, got)
    assert word in (x := one(hub, 2)) or x == "alone", (spoil, x)
hub = pair(); hub.cand_state = "pending"; one(hub, 1); hub.cand_state = None; hub.prs[2]["block"] = "cannot read the owner gate of #2"
assert one(hub, 1) == "waits" and hub.merged == [] and T.load(hub.repo)["group"], "an unreadable gate waits, the tested candidate is kept"
hub.prs[2]["block"] = ""; clock[0] += 60; assert one(hub, 1) == MERGED(1) and hub.merged == [1, 2]

# 11. main red or unreadable: no candidate; a red main stops a tested one; a main whose tests still run is fine (the candidate holds that main and runs everything)
hub = pair(); hub.red_main = True; assert one(hub, 1) == "alone" and not hub.runs
hub = pair(); hub.down = "check-runs"; assert one(hub, 1) == "alone" and not hub.runs
hub = pair(); hub.main_state = "pending"; assert rounds(hub, 1, 2) == {1: MERGED(1), 2: MERGED(2)}
hub = pair(); hub.cand_state = "pending"; one(hub, 1); hub.cand_state = None; hub.red_main = True; assert one(hub, 1) == "waits" and hub.merged == []

# 12. a candidate with no test run, or a read that fails, merges nothing; in the end every PR goes on alone
hub = pair(); hub.cand_state = "none"; got = rounds(hub, 1, 2, most=60); assert got == {1: "alone", 2: "alone"} and hub.merged == [], got
for down in ("merges", "git/refs", "commits/main$"):
    hub = pair(); hub.down = down; assert one(hub, 1) == "alone" and hub.merged == [], down
# ... a repo whose own tests.yml does not test candidates yet stays one at a time
hub = pair(); hub.workflow = "on:\n  push:\n    branches: [main]\n"; assert one(hub, 1) == "alone" and not hub.runs

# 13. the switch: 0 = today, with no extra read; more than 4 is 4. Groups of 2 first, 4 only after a day with no red main from a group
for off in (0, None, 1):
    hub = fresh(size=off); hub.pr(1, {"tools/a.py": "1"}); hub.pr(2, {"tools/b.py": "2"}); ready(hub, 2); assert one(hub, 1) == "alone" and not hub.log, off
def group_size(hub):
    for n in range(1, 7): hub.pr(n, {f"tools/f{n}.py": str(n)})
    ready(hub, *range(1, 7)); hub.cand_state = "pending"; one(hub, 1); return len(T.load(hub.repo)["group"]["prs"])
assert group_size(fresh(size=9)) == 4 and group_size(fresh(proven=False)) == 2 and group_size(fresh(size=3)) == 3
hub = pair(proven=False); rounds(hub, 1, 2); first = T.load(hub.repo)["proven"]; assert first <= clock[0]
clock[0] = first + DAY - 60; assert T.limit(T.load(hub.repo)) == 2; clock[0] += 120; assert T.limit(T.load(hub.repo)) == 4
hub.red_main = True; hub.pr(8, {"tools/x.py": "8"}); hub.pr(9, {"tools/y.py": "9"}); ready(hub, 8, 9); assert one(hub, 8) == "alone"
assert T.limit(T.load(hub.repo)) == 2, "the red commit is one of a group: two at a time for another day"
hub = pair(); hub.red_main = True; one(hub, 1); assert T.limit(T.load(hub.repo)) == 4, "a red main that no group made changes nothing"
assert localcfg.load()["merge_group_size"] == 4, "the shipped setting"

# 14. a runner that stopped after the start: the state is on disk, one thread alone finishes the group; the temporary branches are gone with the next group
hub = pair(); hub.cand_state = "pending"; one(hub, 1); hub.cand_state = None; clock[0] += 3600
assert one(hub, 2) == MERGED(2) and hub.merged == [1, 2] and one(hub, 1) == MERGED(1)
hub.pr(3, {"tools/f3.py": "3"}); hub.pr(4, {"tools/f4.py": "4"}); ready(hub, 3, 4); hub.cand_state = "pending"; one(hub, 3)
assert len([r for r in hub.refs if r != "main"]) == 1, hub.refs

# 15. the real path: the merge step of a task asks the group first, before it merges main into the PR
import inspect
src = inspect.getsource(MG._ci_integrate); assert 0 < src.index("merge_group") < src.index("mech_update(pr"), "called before the branch update"
assert src.index("merge_block(pr, log, sha=sha)") < src.index("merge_group"), "and after the guard"
import approver; assert approver.merge_system_path("tools/runner/merge_group.py"), "the Opus approver decides every change of it"

# 16. the merge command of a group has its own live guard: only a green candidate, and only on the main tree it tested the PR on
hub = pair(); hub.cand_state = "pending"; one(hub, 1); g = T.load(hub.repo)["group"]; before = hub.tree(hub.refs["main"])
for state in ("pending", "failure", "cancelled", "none"):
    hub.cand_state = state; assert "not green" in MG.group_refusal(R.gh, hub.repo, g["cand"], before), state
hub.cand_state = None; assert MG.group_refusal(R.gh, hub.repo, g["cand"], before) == ""
for other in ("", "another tree"): assert "main is not the tree" in MG.group_refusal(R.gh, hub.repo, g["cand"], other)
hub.down = "check-runs"
try: MG.group_merge(1, R.gh, sha=hub.prs[1]["head"], repo=hub.repo, cand=g["cand"], before=before); raise AssertionError("an unreadable candidate merged")
except MG.StaleCI: assert hub.merged == []

# 17. the line fills by itself: no seeded state from here on, the PRs arrive only through join. The first goes alone at once and stays available; the next one takes it into ONE candidate
def arrive(count, **more):
    hub = fresh(**more)
    for n in range(1, count + 1): hub.pr(n, {f"tools/f{n}.py": str(n)})
    return hub
def own(hub, n, call, *a):
    with R.in_repo(hub.repo): return call(n, *a or (hub.prs[n]["head"],))
for repo in (R.REPO, GAME):
    for apart in (0, 1, 60, 590):
        hub = arrive(2, repo=repo); assert one(hub, 1) == "alone" and not hub.runs, "one ready PR goes alone at once"
        clock[0] += apart; assert one(hub, 2) == "waits" and len(hub.runs) == 1, apart
        assert rounds(hub, 1, 2) == {1: MERGED(1), 2: MERGED(2)} and hub.merged == [1, 2] and len(hub.runs) == 1, (apart, hub.merged)
    # ... four that each went alone and had to wait (main was red): one candidate of four when main is fine again
    hub = arrive(4, repo=repo); hub.red_main = True
    for n in (1, 2, 3, 4):
        assert one(hub, n) == "alone" and own(hub, n, T.claim); own(hub, n, T.free); clock[0] += 1
    hub.red_main = False; got = rounds(hub, 3, 1, 4, 2)
    assert got == {n: MERGED(n) for n in (1, 2, 3, 4)} and hub.merged == [1, 2, 3, 4] and len(hub.runs) == 1, (got, hub.runs)
# ... four at the same moment: nobody waits to fill a group, two and then the other two
hub = arrive(4); hub.cand_state = "pending"; first = [one(hub, n) for n in (1, 2, 3, 4)]; assert first == ["alone", "waits", "waits", "waits"] and len(hub.runs) == 1, first
hub.cand_state = None; rounds(hub, 1, 2, 3, 4); assert hub.merged == [1, 2, 3, 4] and len(hub.runs) == 2

# 18. never in a candidate and on its own way at the same time
hub = arrive(3); one(hub, 1); assert own(hub, 1, T.claim) and one(hub, 2) == "alone" and not hub.runs, "its own merge started: no group takes it"
own(hub, 1, T.free, "f" * 40); assert one(hub, 2) == "alone", "its head moved on: it comes back with its next join"
own(hub, 1, T.free); hub.cand_state = "pending"; assert one(hub, 2) == "waits" and len(hub.runs) == 1, "its own way has to wait: available again"
assert not own(hub, 1, T.claim) and one(hub, 1) == "waits", "in the candidate: it may not start its own way, it asks join again"
hub.prs[1]["labels"] = ["owner-merge"]; assert one(hub, 1) == "waits", "also when it may not join any more: the gates judge the candidate"
hub.prs[1]["labels"] = []; hub.cand_state = None; rounds(hub, 1, 2); assert not own(hub, 1, T.claim), "merged by its group: no second merge"
hub = arrive(2); one(hub, 1); hub.cand_state = "pending"; one(hub, 2); hub.prs[1]["head"] = "d" * 40
assert own(hub, 1, T.claim) and not T.load(hub.repo).get("group"), "a candidate with an old head of it is over before it goes alone"
hub = arrive(2); one(hub, 1); hub.prs[1]["labels"] = ["owner-merge"]; assert one(hub, 1) == "alone" and one(hub, 2) == "alone" and not hub.runs, "it may not join any more: out of the line"
for off in (0, None): hub = arrive(1, size=off); assert own(hub, 1, T.claim) and not hub.log and "ready" not in T.load(hub.repo), "the switch is off"
hub = arrive(1); real, T.join = T.join, lambda *a, **k: 1 / 0
with R.in_repo(hub.repo): assert T.alone(1, 1, hub.prs[1]["head"], None) is None, "the group code failed: alone, as before"
T.join = real
print("OK test_merge_train #6813")

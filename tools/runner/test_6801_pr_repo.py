"""#6801: every cloud session for a PR starts in the checkout of the PR's OWN repo (the game repo for a game PR), with a prompt that names it;
a factory PR starts as before; one PR number in both repos never mixes; no checkout = no start and one line.
Run: python3 tools/runner/test_6801_pr_repo.py"""
import ast, json, os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import runner as R, watchdog as W, merge, hand_review as H, review_log as RL, trust
import time; time.sleep = lambda s: None

HERE = Path(__file__).resolve().parent
FACTORY, GAME = R.REPO, "someone/the-game-under-test"
FDIR, GDIR = tempfile.mkdtemp(prefix="factory-"), tempfile.mkdtemp(prefix="game-")
R.repos.GAME = GAME
R.CFG["main_checkout"] = FDIR
R.remote.CFG["main_checkout"], R.remote.CFG["game_checkout"] = FDIR, GDIR
H1, H2 = "a" * 40, "b" * 40
PR = 154

starts = []
def fake_start(n, task, cwd, *a, **k):
    starts.append((n, task, cwd, k)); return {"ok": True, "url": "https://claude.ai/code/session_1", "session": "s"}
def last():
    assert starts, "nothing started"
    return starts[-1]

def game_session(what, task, cwd):
    assert cwd == GDIR, f"{what}: started in {cwd}, not the game checkout"
    assert GAME in task, f"{what}: the prompt does not name the game repo"
def factory_session(what, task, cwd):
    assert cwd == FDIR, f"{what}: started in {cwd}, not the factory checkout"
    assert GAME not in task, f"{what}: a factory prompt names the game repo"

# the PR's repo is what pr_where / pr_view say; every gh read is faked (no network)
where = {"repo": GAME}
R.remote.pr_where = lambda n, run=None, state="open", repo=None, merged_since=None: (PR, f"lane/{n}", where["repo"])
def pr_json(repo, n=7, head=H1):
    ref = f"{FACTORY}#{n}"
    return {"number": PR, "headRefName": f"lane/{n}", "body": f"Fixes {ref}", "headRefOid": head, "labels": []}
R.gh = lambda *a, **k: (1, "")
R.run = lambda *a, **k: (1, "HTTP 404")      # #6890: a game prompt reads the task through run: no real gh
R.one_context_block = lambda *a, **k: ""
R.review_start = lambda *a, **k: ("go", "")
R.hand_review_plan = lambda pr, view=None, pr_view=None: {"model": "opus", "effort": "medium", "head": H1}
R.pr_diff = lambda pr: ""
R.head_oid = R.head_oid_live = lambda pr, *a, **k: H1
R.floors = lambda role, m=None: (m or "sonnet", "medium")
R.label_pick = lambda n: ("opus", "medium")
RUNS = Path(os.environ["RUNNER_RUNS"]); R.RUNS = RUNS

# ---- review by hand (#6801: the trial read the factory PR of the same number)
for repo, check in ((GAME, game_session), (FACTORY, factory_session)):
    where["repo"] = repo; R.repos.set_pr_repo(None)
    out = R.cloud_job(7, "review", start=fake_start, prs_of=lambda n: [], pr_view=lambda pr: pr_json(repo))
    assert out.startswith("started"), out
    _, task, cwd, _ = last(); check("hand review", task, cwd)
    assert f"gh pr diff {PR} --repo {repo}" in task, task
print("ok hand review starts in the PR's repo")

# ---- a named PR (--pr=N): the SAME number in both repos, only the one that belongs to the issue is taken
def both_view(owner_repo):
    def view(pr):
        here = R.cur_repo()
        if here == owner_repo:
            R.head_oid = R.head_oid_live = lambda *a, _h=(H1 if here == GAME else H2), **k: _h      # two repos, two heads
            return pr_json(here)
        return {**pr_json(here, n=999), "body": "Fixes #999", "headRefName": "lane/999"}      # the other repo's PR of that number: not this issue's
    return view
for repo, check in ((GAME, game_session), (FACTORY, factory_session)):
    R.repos.set_pr_repo(None); starts.clear()
    out = R.cloud_job(7, "review", start=fake_start, pr=PR, pr_view=both_view(repo))
    assert out.startswith("started"), (repo, out)
    _, task, cwd, _ = last(); check("hand review --pr", task, cwd)
    R.repos.set_pr_repo(None); starts.clear()
    out = R.cloud_job(7, "fix", text="VERDICT: FIX rename the thing", start=fake_start, pr=PR, pr_view=both_view(repo))
    assert out.startswith("started"), (repo, out)
    _, task, cwd, _ = last(); check("hand fix --pr", task, cwd)
    if repo == GAME:
        assert f"repos/{GAME}/issues/<PR>/comments" in task and f"gh issue comment 7 --repo {FACTORY}" not in task, "#6890: a game fix reports on its PR"
# both repos hold a PR of that number that belongs to the issue: nothing starts
R.repos.set_pr_repo(None); starts.clear()
out = R.cloud_job(7, "review", start=fake_start, pr=PR, pr_view=lambda pr: {**pr_json(R.cur_repo()), "body": f"Fixes {FACTORY}#7"})
assert out.startswith("refused") and not starts, out
print("ok one PR number in both repos never mixes")

# ---- fix round and review of a lane (the thread knows the PR's repo from find_pr)
def lane_fix(repo):
    R.repos.set_pr_repo(repo); starts.clear()
    R.remote_fix(7, "", "VERDICT: FIX rename the thing", lambda *a: {"ok": False}, fake_start, lambda: {"state": "done", "line": "RESULT: DONE x", "comments": []},
                 lambda s: None, lambda: 0, br="lane/7", pr=PR)
    return last()
for repo, check in ((GAME, game_session), (FACTORY, factory_session)):
    _, task, cwd, _ = lane_fix(repo); check("lane fix", task, cwd)
    narrow = R.narrow_brief(7, "VERDICT: FIX x", "lane/7", PR, "")
    assert (GAME in narrow) == (repo == GAME), narrow
    if repo == GAME: assert f"repos/{GAME}/issues/<PR>/comments" in narrow and "add_repo" not in narrow, narrow

def lane_review(repo):
    R.repos.set_pr_repo(repo); starts.clear()
    R.wait_for_review = lambda *a, **k: ("c", "VERDICT: PASS")
    R.remote_review(7, PR, "", fake_start, None, lambda s: None, lambda: 0)
    return last()
real_wait = R.wait_for_review
for repo, check in ((GAME, game_session), (FACTORY, factory_session)):
    _, task, cwd, _ = lane_review(repo); check("lane review", task, cwd)
R.wait_for_review = real_wait
print("ok lane review and fix round start in the PR's repo")

# ---- tester: by hand and in a lane
R.tester_claim = lambda pr, expected="": ("go", {"headRefOid": H1}, {}, "tok")
R.tester_check = lambda pr, now: R.tester
import tester as tester_module
tester_module.release = lambda *a, **k: None
R.tester_model = lambda level: "sonnet"
for repo, check in ((GAME, game_session), (FACTORY, factory_session)):
    R.repos.set_pr_repo(repo); starts.clear()
    ok, msg_ = R.start_cloud_tester(7, PR, "T2", start=fake_start)
    assert ok, msg_
    _, task, cwd, _ = last(); check("tester by hand", task, cwd)
    starts.clear()
    R.remote_tester(7, PR, "T2", fake_start, lambda: {"state": "done", "line": "TEST: PASS", "body": "b"}, lambda s: None, lambda: 0)
    _, task, cwd, _ = last(); check("lane tester", task, cwd)
print("ok tester starts in the PR's repo")

# ---- approver
R._approver_rerun = lambda *a, **k: None
R._approver_carried = lambda *a, **k: False
merge._approver_reject_carried = lambda *a, **k: False
R._approver_files = lambda pr, log=None: ([{"path": "tools/x.py", "status": "modified"}], {})
R.skip_model_run = lambda *a, **k: ""
R._pr_comments = lambda pr, log=None: []
real_remote_start = R.remote.start
R.remote.start = fake_start
def approve(repo, sha):
    R.repos.set_pr_repo(repo); starts.clear()
    R.head_oid_live = lambda *a, **k: sha
    return merge._approver_ask_locked(PR, sha, [7], {"labels": []})
for repo, check, sha in ((GAME, game_session, H1), (FACTORY, factory_session, H2)):
    assert approve(repo, sha), "approver not started"
    _, task, cwd, _ = last(); check("approver", task, cwd)
print("ok approver starts in the PR's repo")

# ---- no game checkout: no start, one line with the reason, nothing held
R.remote.CFG["game_checkout"] = str(Path(GDIR) / "gone")
R.repos.set_pr_repo(GAME); starts.clear(); where["repo"] = GAME
out = R.cloud_job(7, "review", start=fake_start, prs_of=lambda n: [], pr_view=lambda pr: pr_json(GAME))
assert "no checkout" in out and "\n" not in out and not starts, out
out = R.cloud_job(7, "fix", text="VERDICT: FIX x", start=fake_start, prs_of=lambda n: [], pr_view=lambda pr: pr_json(GAME))
assert "no checkout" in out and not starts, out
slept = []
rv, verdict = R.remote_review(7, PR, "", fake_start, None, slept.append, lambda: 0)
assert "no checkout" in rv and not verdict and not starts and not slept, (rv, slept)
ok, msg_ = R.start_cloud_tester(7, PR, "T2", start=fake_start)
assert not ok and "no checkout" in msg_ and not starts, msg_
body, line = R.remote_tester(7, PR, "T2", fake_start, lambda: {"state": "working"}, lambda s: None, lambda: 0)
assert "no checkout" in body and not line and not starts, body
assert not approve(GAME, "c" * 40) and not starts
R.remote.CFG["game_checkout"] = GDIR; R.remote.start = real_remote_start
R.repos.set_pr_repo(None)
print("ok a missing checkout starts nothing")

# ---- watchdog: the review gap and the name redo list the game repo's PRs too
old = "2020-01-01T00:00:00Z"
def gap_pr(repo, n, name_red=False):
    checks = [{"name": "name-check" if name_red else "ci", "status": "COMPLETED", "conclusion": "FAILURE" if name_red else "SUCCESS"}]
    return {"number": PR, "isDraft": False, "labels": [], "autoMergeRequest": None, "statusCheckRollup": checks, "updatedAt": old, "createdAt": old,
            "headRefName": f"lane/{n}", "headRefOid": (H1 if repo == GAME else H2), "body": f"Fixes {FACTORY}#{n}", "comments": [], "commits": []}
lists = {FACTORY: [gap_pr(FACTORY, 8)], GAME: [gap_pr(GAME, 7)]}
W._pl_read = lambda fields: (0, json.dumps(lists[FACTORY]))
W._snap_repo = lambda rp: lists[rp]
W.alarm = lambda *a, **k: None
W.log = lambda s: None
W.locked_issues = lambda: set()
W.held_numbers = lambda: set()
W.open_numbers_with_label = lambda l: set()
W.R.skip_model_run = lambda *a, **k: ""
W.R.review_start = lambda *a, **k: ("go", "")
R.review_plan = lambda *a, **k: {"model": "opus", "effort": "medium", "why": ""}
seen = Path(tempfile.mkdtemp()) / "gap.json"
starts.clear()
W.review_gap_tick(now=1e10, ts=[], launch=fake_start, seen_path=seen)
got = {n: (task, cwd) for n, task, cwd, _ in starts}
assert set(got) == {7, 8}, got.keys()
game_session("review gap", *got[7]); factory_session("review gap", *got[8])
assert len(json.loads(seen.read_text())) == 2, "one PR number in both repos: two marks"
starts.clear()
W.review_gap_tick(now=1e10, ts=[], launch=fake_start, seen_path=seen)
assert not starts, "the same heads are not reviewed twice"
print("ok review gap lists and reviews game PRs")

redo = []
def redo_gh(*a, **k):
    repo = R.cur_repo()
    if a[:2] == ("pr", "list"): return 0, json.dumps([gap_pr(repo, 7 if repo == GAME else 8, name_red=True)])
    if a[:2] == ("pr", "view"): return 0, json.dumps(gap_pr(repo, 7, name_red=True))
    redo.append((repo, a)); return 0, ""
W.R.gh = redo_gh
R.remote.launch = fake_start
starts.clear()
W.name_redo_tick()
got = {n: (task, cwd) for n, task, cwd, _ in starts}
assert len(starts) == 2, "the same PR number in both repos: two redos"
assert [c for _, task, c, _ in starts] == [FDIR, GDIR], [c for _, _, c, _ in starts]
game_session("name redo", starts[1][1], starts[1][2]); factory_session("name redo", starts[0][1], starts[0][2])
assert [r for r, a in redo if a[:2] == ("pr", "comment")] == [FACTORY, GAME], redo
print("ok name redo covers the game repo")

# ---- the review log of hand / gap starts keeps the repos apart
d = Path(tempfile.mkdtemp())
with R.in_repo(GAME): H.note(PR, H1, 7, "opus", "medium", "hand", since="2026-12-31T10:00:00Z", runs=d)
cm = [{"author": {"login": trust.BOTS[0]}, "createdAt": "2026-12-31T10:20:00Z", "body": "VERDICT: PASS"}]
assert H.settle(PR, cm, head_now="", runs=d) == 0, "the factory PR of the same number never settles a game start"
asked = []
assert H.settle_pending(lambda pr: (asked.append(R.cur_repo()), (cm, H1))[1], runs=d) == 1 and asked == [GAME], asked
print("ok review log settles in the PR's repo")

# ---- #6801 (learn-quest PR 154 never merged): the merge safety net covers the game repo too, with its own state per repo
def ready_pr(repo, n):
    said = {"author": {"login": trust.BOTS[0]}, "createdAt": old, "body": "TEST: T0\nVERDICT: PASS"}
    return {**gap_pr(repo, n), "mergeable": "MERGEABLE", "files": [{"path": "docs/a.md"}], "title": "t", "comments": [said], "commits": [{"committedDate": old}]}
ready = {FACTORY: [ready_pr(FACTORY, 8)], GAME: [ready_pr(GAME, 7)]}      # both are PR 154
W._pl_read = lambda fields: (0, json.dumps(ready[FACTORY]))
W._snap_repo = lambda rp: ready[rp]
def tick_gh(*a, **k):
    if a[:2] == ("issue", "list"): return 0, "[]"
    if a[:2] == ("pr", "diff"): return 0, "diff --git a/docs/a.md b/docs/a.md\n"
    return 1, ""
W.R.gh = tick_gh
merged, notes = [], []
refuse = {GAME}
def fake_merge(pr, **k):
    repo = R.cur_repo(); merged.append((repo, str(pr)))
    return (1, "REFUSED: the game says no") if repo in refuse else (0, "merged")
merge.merge_pr = fake_merge
W.merge_gap_note = lambda rule, subject, text, *a, **k: notes.append((subject, text))
def tick(at):
    merged.clear(); notes.clear(); W._mergegap["last"] = 0; W.mergegap_tick(now=at)
R.repos.set_pr_repo(None)
tick(1e10)
assert sorted(merged) == sorted([(FACTORY, str(PR)), (GAME, str(PR))]), merged
assert R.cur_repo() == FACTORY, "the tick leaves the thread's PR repo as it was"
assert len(notes) == 1 and notes[0][0] != f"pr-{PR}" and GAME in notes[0][1], ("a game PR's gate text never lands on the factory PR of the same number", notes)
game_name = GAME.split("/")[-1]
mine, theirs = (json.loads((RUNS / f).read_text()) for f in ("mergegap.json", f"mergegap-{game_name}.json"))
assert not mine.get(str(PR), {}).get("told") and theirs[str(PR)]["told"] and theirs[str(PR)]["head"] == H1, (mine, theirs)
rows = json.loads((RUNS / f"mergegap-{game_name}_prs.json").read_text())["rows"]
assert [r["sha"] for r in rows] == [H1], rows
assert [r["sha"] for r in json.loads((RUNS / "mergegap_prs.json").read_text())["rows"]] == [H2], "the factory snapshot stays the factory's"
refuse = {FACTORY}; tick(1e10 + 600)
assert len(notes) == 1 and notes[0][0] == f"pr-{PR}", ("the game's 'already told' never silences the factory PR", notes)
assert (GAME, str(PR)) not in merged, "the same game head is not asked again"
# a 'not now' he gave on the factory PR never counts for the game PR of the same number
import merge_ok as MOK, mergegap as MG
MOK_last = MOK.last_refusal
MOK.last_refusal = lambda pr: "f" * 40
(RUNS / f"mergegap-{game_name}.json").write_text(json.dumps({str(PR): {"declined": H1}}))
tick(1e10 + 1200)
assert json.loads((RUNS / f"mergegap-{game_name}.json").read_text())[str(PR)].get("notnow") == H1, "the game PR keeps its own 'not now'"
MOK.last_refusal = MOK_last
# a new card of one repo's PR never retires the other repo's card of the same number
def card(repo, head):
    return {"author": {"login": trust.BOTS[0]}, "body": f"<!-- owner-q:k{head[:4]} -->\n" + MOK.question(PR, head, "t", "VERDICT: PASS", repo)}
import owner_q as OQ
cards = [card(FACTORY, H2), card(GAME, H1)]
open_was = OQ.open_questions
OQ.open_questions = lambda cs: [{"key": str(i), "text": c["body"]} for i, c in enumerate(cs)]
assert [h for _, h in MOK.old_head_cards(PR, "c" * 40, cards, {}, repo=GAME)] == [H1]
assert [h for _, h in MOK.old_head_cards(PR, "c" * 40, cards, {}, repo=FACTORY)] == [H2]
OQ.open_questions = open_was
print("ok the merge safety net covers both repos, each with its own state")

# ---- walk: every place in tools/runner that starts a cloud session with a checkout takes it from the PR's own repo
PR_CWD = ("pr_checkout", "pr_start", "resolve_cwd")
STARTERS = {"start", "launch", "rstart"}
NOT_FOR_A_PR = {      # function: why its cloud session is not a PR's (an issue worker or a desk job), so it takes another checkout
    "runner.py:remote_worker": "the worker of an issue: the checkout of the issue's route (#793)",
    "runner.py:remote_resume": "the same worker session continued for an issue",
    "runner.py:remote_task": "a step session: its caller passes cwd (resolve_cwd)",
    "runner.py:planner": "a diagnosis of an issue, no PR",
    "runner.py:cap_adapters": "holds planner (above)",
    "remote.py:start": "the start itself: cwd is its caller's",
    "remote.py:routed_start": "the checkout of the issue's route (#793)",
    "remote.py:main": "the command line of remote.py: an issue start by hand",
    "ai_observer.py:fallback": "a desk job, no PR",
    "nightly.py:retro_fallback": "a desk job, no PR",
    "usage_review.py:tick": "a desk job, no PR",
}
def walk(sources):
    bad = []
    for name, src in sources:
        for fn in ast.walk(ast.parse(src)):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)): continue
            body = ast.get_source_segment(src, fn)
            for c in ast.walk(fn):
                if not isinstance(c, ast.Call) or len(c.args) < 3: continue
                f, where_ = c.func, ast.unparse(c.args[2]).lower()
                of_remote = ast.unparse(f).split(".")[-2:-1] == ["remote"] and ast.unparse(f).split(".")[-1] in STARTERS      # remote.launch, R.remote.start, _R().remote.start
                passed_in = (getattr(f, "id", "") in STARTERS or isinstance(f, ast.BoolOp)) and ("cwd" in where_ or "checkout" in where_)      # a start function handed in, given a folder
                if not (of_remote or passed_in) or f"{name}:{fn.name}" in NOT_FOR_A_PR: continue
                if not any(p + "(" in body for p in PR_CWD) or "main_checkout" in where_:
                    bad.append(f"{name}:{fn.name} (line {c.lineno})")
    return sorted(set(bad))
assert walk([("x.py", "def tick():\n    remote.launch(1, 'p', CFG.get('main_checkout', '.'))\n")]) == ["x.py:tick (line 2)"], "the walk catches a start in the factory checkout"
assert walk([("x.py", "def tick():\n    cwd, err = pr_checkout(repo)\n    remote.launch(1, 'p', cwd)\n")]) == []
sources = [(p.name, p.read_text(encoding="utf-8")) for p in sorted(HERE.glob("*.py")) if not p.name.startswith("test_")
           and p.name not in ("safety_box.py", "codex_launch.py", "codex_task.py", "codex_call.py", "codex_judge.py", "agy_task.py", "agy_launch.py", "tool_update.py")]      # these `launch` a local process, no cloud session
bad = walk(sources)
assert not bad, "these start a cloud session and do not use the PR's own repo: " + ", ".join(bad)
print("ok every PR start uses the PR's own repo")

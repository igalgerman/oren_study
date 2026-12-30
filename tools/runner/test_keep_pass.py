"""#5719: a head that only the runner's own scripts made keeps the review PASS, end to end: the real script pushes to a temporary origin, then the rule is asked.
One case per script path: a main merge the script had to solve, a wording fix, a CI-rule fix. And CI still decides: a kept head is merged only on its own green checks.
Run: python3 tools/runner/test_keep_pass.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import repos; repos.GAME = ""      # the one-repo mode, as test_head_moved.py
import fakegh, mechsync, review_cut as RC, review_log as RL, runner as R, script_heads as SH
R.HIS_REASON = lambda pr, log=None: ""

BUILD = ("import pathlib\nd=pathlib.Path(__file__).parent\ns='<html>'+(d/'talents.js').read_text()\n"
         "(d/'index.html').write_text(s)\n(d/'cf'/'public'/'index.html').write_text('site '+s)\n")
BUDGET = "oren2/tests/budget.txt"
base = Path(tempfile.mkdtemp(prefix="keep-pass-")); dev = base / "dev"

def G(*a, cwd=dev):
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
def real_run(cmd, cwd=None, **k):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8"); return p.returncode, p.stdout + p.stderr
def git(a): return real_run(["git", *a], cwd=dev)
def put(name, text): f = dev / name; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text, encoding="utf-8", newline="\n")
def commit(msg, br): G("add", "-A"); G("commit", "-qm", msg); G("push", "-q", "origin", br); return G("rev-parse", "HEAD")

G("init", "-q", "--bare", "-b", "main", "origin.git", cwd=base); G("clone", "-q", str(base / "origin.git"), "dev", cwd=base)
for c in ("user.email t@t", "user.name t"): G("config", *c.split())
put("oren2/build_talents.py", BUILD); put("oren2/talents.js", "t1\n"); put(BUDGET, "default 60\nfoo 90\n"); put("a.md", "the old words\n")
(dev / "oren2/cf/public").mkdir(parents=True); subprocess.run([sys.executable, "build_talents.py"], cwd=dev / "oren2", check=True)
commit("base", "main")

R.run, R.mech_root = real_run, lambda *a, **k: (str(dev), "")
MAIN = f"{R.REMOTE}/{R.BRANCH}"
def lane(pr, files):
    """A PR branch whose head has an Opus PASS -> (branch, that head)."""
    G("checkout", "-q", "-B", f"lane/{pr}", "origin/main")
    for name, text in files.items(): put(name, text)
    head = commit("the PR", f"lane/{pr}"); RL.record(pr, head, "opus", "medium", "review", "pass", R.RUNS); return f"lane/{pr}", head
def skip(pr, head): return RC.skip_head(pr, head, R.RUNS, {}, lambda: git, MAIN)
def pushed(br): G("fetch", "-q", "origin"); return G("rev-parse", f"origin/{br}")
def kept(pr, old, new):
    """The PASS stays because of the script's record, and only because of it."""
    assert new != old, "the script pushed a new head"
    rec = R.RUNS / SH.FILE; text = rec.read_text(encoding="utf-8"); rec.write_text("", encoding="utf-8")
    assert skip(pr, new) == "", "with no record the same head is reviewed"
    rec.write_text(text, encoding="utf-8")
    assert skip(pr, new) == "main-merge" and RL.opus_pass(pr, new, R.RUNS)

# 1. a main merge the script had to solve: both sides gave the same suite a budget line, so the PR's own diff is not the same after it
br, A = lane(1, {BUDGET: "default 60\nfoo 90\nbar 100\n"})
G("checkout", "-q", "main"); put(BUDGET, "default 60\nfoo 90\nbar 200\n"); commit("main moves", "main"); G("checkout", "-q", br)
assert git(["merge", "--no-commit", MAIN])[0], "git alone cannot make this merge"
G("merge", "--abort")
rc, out, B = R.update_lane(str(dev), br, None)
assert rc == 0 and B == pushed(br), (rc, out)
assert not mechsync.only_main_moved(git, A, B, MAIN), "the rule of before #5719 sees a change here"
kept(1, A, B)
put("a.md", "a model was here\n"); C = commit("a change of a model on top", br)
assert skip(1, C) == "", "a change of a model on top is reviewed"
print("ok #5719 a main merge the script solved keeps the PASS")

# 2. the two script fixes, through the runner's own step
FIXES = {"wording": 'VERDICT: FIX WORDING a.md: "old words" -> "new words"',
         "CI rule": "VERDICT: FIX only one of oren2/index.html and oren2/cf/public/index.html changed: run build_talents.py and commit both"}      # game-tree-ok: text of a temporary repo
for pr, (name, point) in enumerate(FIXES.items(), 2):
    br, A = lane(pr, {"oren2/talents.js": f"t{pr}\n"}); G("checkout", "-q", "--detach")
    rest, done = R.narrow_script(pr, pr, br, point)
    assert not rest and done and done["pushed"], (name, rest, done)
    kept(pr, A, pushed(br))
print("ok #5719 a wording fix and a CI-rule fix by script keep the PASS")

# 3. CI still runs on a kept head: the merge step reads the checks of that head, and only green ones merge it
KEPT = pushed("lane/2"); assert RL.opus_pass(2, KEPT, R.RUNS)
assert "skip" not in G("log", "-1", "--format=%B", KEPT) and "[no ci]" not in G("log", "-1", "--format=%B", KEPT), "the script's commit starts CI like any other"
def merge_step(bucket):
    calls, st = [], {"merged": False}
    def fake_gh(*a, **k):
        calls.append(a)
        if reply := fakegh.main_ci_reply(a): return reply
        if a[:2] == ("pr", "view"):
            if "isDraft,labels,body" in a: return 0, '{"isDraft":false,"labels":[]}'
            return 0, json.dumps({"headRefOid": KEPT, "mergeable": "MERGEABLE", "state": "MERGED" if st["merged"] else "OPEN"})
        if a[:2] == ("pr", "checks"): return 0, json.dumps([{"name": "tests", "bucket": bucket}])
        if a[:2] == ("pr", "merge") and "--disable-auto" not in a:
            if "--auto" in a: return 1, "Pull request is in clean status"
            st["merged"] = True
        return 0, ""
    saved = R.gh, R.remote.pr_for, R.remote.pr_where, R.time.sleep, R.mech_update
    R.gh, R.time.sleep, R.mech_update = fake_gh, lambda s: None, lambda *a, **k: (0, "", "")
    R.remote.pr_for = lambda n, run=None, state="open", **k: (2, "lane/2")
    R.remote.pr_where = lambda n, run=None, state="open", repo=None: (2, "lane/2", R.REPO)
    try: rc = R.ci_integrate(2, str(dev), None, None, KEPT)[0]
    finally: R.gh, R.remote.pr_for, R.remote.pr_where, R.time.sleep, R.mech_update = saved
    return rc, any(c[:2] == ("pr", "checks") for c in calls), [c[-1] for c in calls if c[:2] == ("pr", "merge") and "--disable-auto" not in c and "--auto" not in c]
assert merge_step("fail") == (6, True, []), "red CI on the kept head: no merge, whatever the PASS says"
assert merge_step("pass") == (0, True, [KEPT]), "green CI on the kept head: merged, exactly that head"
print("ok #5719 CI decides on a kept head")

# 4. PRs 6492 and 6588 (29 Dec): the review of A was started outside this run, its verdict is posted on the PR but the watchdog has not logged it yet when the
# script merges main (A -> B, 23 s after the PASS on 6492). The question "is B reviewed?" reads the posted verdict first, so no second review starts.
import hand_review as HR
def posted(pr, verdict):
    """A PR whose head A was reviewed by a noted start; main moved and the script pushed B -> (A, B)."""
    br = f"lane/{pr}"; G("checkout", "-q", "-B", br, "origin/main"); put(f"pr{pr}.txt", "x\n"); A = commit("the PR", br)
    HR.note(pr, A, pr, "opus", "medium", "gap", since="2026-12-29T04:50:00Z", runs=R.RUNS)
    G("checkout", "-q", "main"); put("other.txt", f"{pr}\n"); commit("main moves", "main"); G("checkout", "-q", br)
    rc, out, B = R.update_lane(str(dev), br, None)
    assert rc == 0 and B, (pr, rc, out)      # #6672: an empty head failed once on CI only as `AssertionError: [5]` below; say why here
    COMMENTS[pr] = [{"author": {"login": "igalgerman"}, "createdAt": "2026-12-29T05:04:50Z", "body": f"Review of PR #{pr}, head {A[:7]}. Read-only.\n{verdict}"}] if verdict else []
    HEAD[pr] = B; return A, B
COMMENTS, HEAD, reads = {}, {}, []
def live_view(pr, repo, fields, call, **k): reads.append(pr); return 0, json.dumps({"comments": COMMENTS[pr], "headRefOid": HEAD[pr]})
R.pr_rest.view, saved_view = live_view, R.pr_rest.view
ask = lambda pr: R.skip_model_run(pr, HEAD[pr], git_factory=lambda: git)
try:
    A, B = posted(5, "VERDICT: PASS-NOTES a small note")
    assert ask(5) == "main-merge" and RL.opus_pass(5, A, R.RUNS) and RL.opus_pass(5, B, R.RUNS) and reads == [5], reads
    assert ask(5) == "same-head" and reads == [5], "logged now: nothing is read again"
    for pr, said in ((6, "VERDICT: FIX a.md is wrong"), (7, "")):
        posted(pr, said); assert ask(pr) == "", (said, "a FIX or a review still running keeps nothing")
    reads.clear(); HEAD[8] = B; assert ask(8) == "" and not reads, "no noted start for the PR: no read"
    posted(9, "VERDICT: PASS"); R.pr_rest.view = lambda *a, **k: (1, "HTTP 502"); assert ask(9) == "", "unreadable: reviewed, as before"
finally: R.pr_rest.view = saved_view
print("ok #5719 a posted PASS that is not logged yet is kept over a main merge")

# 5. the real run (process_locked) that waits for a review another start holds logs it as joined (script_heads.count passes it over); its own review is not
import review_claim
from unittest.mock import Mock
NEW = "e" * 40
def run_log(n, claim, step):
    """One run of task n, resumed at `step`, whose review start answers `claim` -> the last model review row of its PR."""
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    calls = []
    def integrate(*a, **k):
        calls.append(1)
        if step == "merge" and len(calls) == 1: return 9, "no PASS recorded for this head"
        raise R.MergeOkWaiting("waiting", pr=n, sha=NEW, issues=[n])
    fakes = {"find_pr": lambda n_: n, "ensure_pr_ready": lambda *a, **k: n, "head_oid": lambda pr: NEW, "head_oid_live": lambda pr: NEW, "pr_diff": lambda pr: "", "gh": lambda *a, **k: (0, "{}"),
             "run": lambda *a, **k: (0, ""), "review_start": lambda *a, **k: (claim, "k"), "skip_model_run": lambda *a, **k: "", "tests_gate": lambda *a, **k: None, "mech_update": lambda *a, **k: (0, "", ""),
             "main_red_gate": lambda *a, **k: None, "remote_review": lambda *a, **k: ("VERDICT: PASS", "VERDICT: PASS"), "fresh_tester": lambda: Mock(**{"gate.return_value": ("merge", "T0", "")}),
             "ci_integrate": integrate, "block": lambda *a, **k: None, "set_labels": lambda *a, **k: None, "severity_round": lambda n_, pr, rnd, rv, verdict, **k: {"rv": rv, "verdict": verdict, "stronger": False, "park": ""}}
    saved = {k: getattr(R, k) for k in fakes}; where, claimed = R.remote.pr_where, review_claim.claimed_at
    for k, v in fakes.items(): setattr(R, k, v)
    R.remote.pr_where, review_claim.claimed_at = lambda *a, **k: (n, f"lane/{n}", R.REPO), lambda *a: "2026-12-29T04:50:00Z"
    R.set_resume(n, step, "", NEW)
    try: out = R.process_locked({"number": n, "labels": ["pack"], "title": "t", "body": "", "createdAt": ""}, "remote")
    finally:
        for k, v in saved.items(): setattr(R, k, v)
        R.remote.pr_where, review_claim.claimed_at = where, claimed
    got = [r for r in RL.rows(R.RUNS) if r.get("pr") == n and r.get("kind") in ("review", "rereview")]
    assert got, out
    return got[-1]
for n, step, kind in ((51, "review", "review"), (52, "merge", "rereview")):
    assert (row := run_log(n, "held", step)).get("joined") is True and row["kind"] == kind and row["verdict"] == "pass", row
    assert "joined" not in (row := run_log(n + 10, "go", step)) and row["kind"] == kind, row
print("ok #5719 a run that waits for another start's review logs one review, not two")

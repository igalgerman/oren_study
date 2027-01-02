# Tests for #344: the PR head moved after the review PASS. Only merges of main -> merge the new head; any other commit -> one re-review.
# python3 tools/runner/test_head_moved.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import subprocess, sys
from pathlib import Path
sys.argv.append("--dry-run")
import repos; repos.GAME = ""   # #792: this suite is the one-repo mode (game_repo unset); two-repo cases: test_repos.py
import runner as r, prfake
import starts; starts.day_limit = lambda: 0      # #4957: this suite re-enters one issue many times in a second; the day rule has its own test (test_4957_day_rule.py)
r.HIS_REASON = lambda pr, log=None: ""      # #5299: tested in test_5299_no_merge_card.py
r.REVIEW_OK = lambda *a, **k: True      # #2644: the Opus-review log is tested in test_automerge_gate.py

repo = Path(tempfile.mkdtemp(prefix="head-moved-"))
def g(*a):
    p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True)
    assert p.returncode == 0, (a, p.stdout, p.stderr)
    return p.stdout.strip()
def write(name, text): (repo / name).write_text(text, encoding="utf-8", newline="\n")
def commit(msg): g("add", "-A"); g("commit", "-qm", msg); return g("rev-parse", "HEAD")
def git(args): p = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
MAIN = f"{r.REMOTE}/{r.BRANCH}"

g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
lines = [f"line {i}" for i in range(1, 11)]
write("a.txt", "\n".join(lines) + "\n"); write("b.txt", "b\n"); write("lane.txt", "lane\n")
m0 = commit("m0")
g("checkout", "-qb", "lane")
write("lane.txt", "lane change\n"); A = commit("A")                       # the reviewed head
g("checkout", "-q", "main"); write("b.txt", "b on main\n"); m1 = commit("m1")
g("update-ref", f"refs/remotes/{MAIN}", m1)

g("checkout", "-q", "lane"); g("merge", "-q", "--no-edit", "main"); B = g("rev-parse", "HEAD")   # B = clean merge of main
assert r.head_moved(git, A, A, MAIN) == "same"
assert r.head_moved(git, A, B, MAIN) == "main"
write("lane.txt", "more code\n"); C = commit("C")                         # C = a code change after the merge
assert r.head_moved(git, A, C, MAIN) == "code"

g("checkout", "-q", "-B", "evil", A); g("merge", "-q", "--no-commit", "main")
write("lane.txt", "sneaky\n"); D = commit("evil merge")                    # a merge commit that also changes code
assert r.head_moved(git, A, D, MAIN) == "code"

g("checkout", "-q", "-B", "other", m0); write("b.txt", "not main\n"); X = commit("side")
g("checkout", "-q", "-B", "side", A); g("merge", "-q", "--no-edit", "other"); S = g("rev-parse", "HEAD")
assert r.head_moved(git, A, S, MAIN) == "code"                             # a merge of a branch that is not main
assert r.head_moved(git, A, m1, MAIN) == "code"                            # reviewed sha is not in the head's history (force-push)

# conflicting merge of main: edits only inside the conflict region = still only a merge of main; an edit outside = code
g("checkout", "-q", "main"); write("a.txt", "\n".join(lines[:4] + ["line 5 main"] + lines[5:]) + "\n"); m2 = commit("m2")
g("update-ref", f"refs/remotes/{MAIN}", m2)
g("checkout", "-q", "-B", "lane2", A); write("a.txt", "\n".join(lines[:4] + ["line 5 lane"] + lines[5:]) + "\n"); A2 = commit("A2")
def conflict_merge(extra_top):
    g("checkout", "-q", "-B", "res", A2)
    subprocess.run(["git", "merge", "-q", "main"], cwd=repo, capture_output=True)   # conflicts in a.txt
    top = ["line 1 changed"] if extra_top else lines[:1]
    write("a.txt", "\n".join(top + lines[1:4] + ["line 5 both"] + lines[5:]) + "\n")
    return commit("resolved")
assert r.head_moved(git, A2, conflict_merge(False), MAIN) == "main"
assert r.head_moved(git, A2, conflict_merge(True), MAIN) == "code"
# #3009: a commit that only rebuilds the two built files (after a merge of main) is no new code; with any other file it is
g("checkout", "-q", "-B", "rb", B); (repo / "oren2" / "cf" / "public").mkdir(parents=True)
write("oren2/index.html", "built\n"); write("oren2/cf/public/index.html", "built\n"); RB = commit("rebuild")
assert r.head_moved(git, A, RB, MAIN) == "main"
write("oren2/index.html", "built 2\n"); write("lane.txt", "sneaky 2\n"); RC = commit("rebuild + code")
assert r.head_moved(git, A, RC, MAIN) == "code"
print("ok head_moved")

# ci_merge: `gh pr merge` says 'Head branch was modified' -> ('moved',), not merge-failed
assert r.head_modified("GraphQL: Head branch was modified. Review and try the merge again.")
assert not r.head_modified("auto-merge is not allowed")
assert r.ci_merge(lambda: [{"name": "tests", "bucket": "pass"}], None, lambda: "moved", lambda s: None) == ("moved",)

# ci_integrate with fakes: reviewed A, head B = merge of main -> merges B; head C = code -> rc 8 (re-review), no merge
import fakegh
def ci(head, moved_once=False):
    calls, st = [], {"head": A if moved_once else head, "merged": False}
    def fake_gh(*a, **k):
        calls.append(a)
        if reply := fakegh.main_ci_reply(a):
            return reply
        if a[:2] == ("pr", "view"):
            if "isDraft,labels,body" in a: return 0, '{"isDraft":false,"labels":[]}'
            if "headRefOid" in a: return 0, '{"headRefOid":"%s"}' % st["head"]      # #911: JSON, no -q
            if "mergeable" in a and "state,mergeable" not in a: return 0, '{"mergeable":"MERGEABLE"}'
            return 0, '{"state":"%s","mergeable":"MERGEABLE"}' % ("MERGED" if st["merged"] else "OPEN")
        if a[:2] == ("pr", "checks"): return 0, '[{"name":"tests","bucket":"pass"}]'
        if a[:2] == ("pr", "merge") and "--disable-auto" in a: return 0, ""
        if a[:2] == ("pr", "merge"):
            st["head"] = head                                              # the push lands just before the merge (the #262 resolver)
            want = a[a.index("--match-head-commit") + 1]
            if want != st["head"]: return 1, "GraphQL: Head branch was modified. Review and try the merge again."
            if "--auto" in a: return 1, "Pull request is in clean status"
            st["merged"] = True; return 0, ""
        return 0, ""
    real_run = r.run
    def fake_run(cmd, cwd=None, **k):
        if cmd[:2] == ["git", "fetch"]: return 0, ""
        if cmd[:1] == ["git"]: return real_run(cmd, cwd=repo)
        return 0, ""
    saved = r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep
    r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep = fake_gh, fake_run, (lambda n, run=None, state="open": (338, "claude/x")), (lambda n, run=None, state="open", repo=None: (338, "claude/x", r.REPO)), (lambda s: None)
    try: return r.ci_integrate(344, str(repo), None, None, A), calls
    finally: r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep = saved
g("update-ref", f"refs/remotes/{MAIN}", m1)
res, calls = ci(B)
assert res[0] == 0, res
assert any(x[:2] == ("pr", "merge") and x[-1] == B for x in calls), calls      # merged with the new sha
res, calls = ci(C)
assert res[0] == 8 and C[:7] in res[1], res
assert not any(x[:2] == ("pr", "merge") and "--disable-auto" not in x for x in calls)   # never merged unreviewed code
res, calls = ci(B, moved_once=True)                                        # head moves to B after the runner read it
assert res[0] == 0 and any(x[:2] == ("pr", "merge") and x[-1] == B for x in calls), (res, calls)
res, calls = ci(C, moved_once=True)
assert res[0] == 8, res
print("ok ci_integrate head moved")

# rc 8 is not a STUCK reason: process() re-reviews the new head once (cloud reviewer), then integrates again
_src = Path(r.__file__).read_text(encoding="utf-8")
_proc = _src.split("def process_locked", 1)[1].split("def close_windows", 1)[0]
assert "in (8, 9)" in _proc and "rereview_prompt(" in _proc and "cloud_review(" in _proc.split("in (8, 9)", 1)[1]   # #2142: rc 9 (no sha read before the review) re-reviews too
assert "record the head at the verdict" not in _proc   # the sha comes from the pre-review read only
assert "only the commits after" in r.rereview_prompt(344, 338, A, B) and A in r.rereview_prompt(344, 338, A, B)
print("ok re-review on code change")

# #594: every merge of main into a game PR rebuilds index.html. Fakes: a bare 'origin', a fake build_talents.py.
# main changes talents.js (its built files not rebuilt); the runner's merge-main step must push BOTH rebuilt files.
base = Path(tempfile.mkdtemp(prefix="rebuild-594-"))
def G(cwd, *a):
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    assert p.returncode == 0, (a, p.stdout, p.stderr)
    return p.stdout.strip()
G(base, "init", "-q", "--bare", "-b", "main", "origin.git")
dev = base / "dev"; G(base, "clone", "-q", str(base / "origin.git"), "dev")
for c in ("user.email t@t", "user.name t"): G(dev, "config", *c.split())
(dev / "oren2" / "cf" / "public").mkdir(parents=True)
(dev / "oren2" / "build_talents.py").write_text(
    "import pathlib\nd=pathlib.Path(__file__).parent\ns='<html>'+(d/'talents.js').read_text()+(d/'arcade.js').read_text()\n"
    "(d/'index.html').write_text(s)\n(d/'cf'/'public'/'index.html').write_text('site '+s)\n", encoding="utf-8")
(dev / "oren2" / "talents.js").write_text("t1\n"); (dev / "oren2" / "arcade.js").write_text("a1\n")
subprocess.run([sys.executable, "build_talents.py"], cwd=dev / "oren2", check=True)
G(dev, "add", "-A"); G(dev, "commit", "-qm", "m0"); G(dev, "push", "-q", "origin", "main")
G(dev, "checkout", "-qb", "lane/77"); (dev / "oren2" / "arcade.js").write_text("a2 lane\n")
subprocess.run([sys.executable, "build_talents.py"], cwd=dev / "oren2", check=True)
G(dev, "add", "-A"); G(dev, "commit", "-qm", "lane"); G(dev, "push", "-q", "origin", "lane/77")
G(dev, "checkout", "-q", "main"); (dev / "oren2" / "talents.js").write_text("t2 main\n")
G(dev, "commit", "-qam", "main moves talents.js"); G(dev, "push", "-q", "origin", "main")
G(dev, "checkout", "-q", "lane/77")
saved_run = r.run; lane_head = G(dev, "rev-parse", "HEAD")
r.run = lambda cmd, cwd=None, **k: (lambda p: (p.returncode, p.stdout + p.stderr))(subprocess.run(cmd, cwd=cwd, capture_output=True, text=True))
try: rc, msg, sha = r.update_lane(str(dev), "lane/77", None)
finally: r.run = saved_run
assert rc == 0, msg
assert sha == G(dev, "rev-parse", "origin/lane/77"), "the merge + rebuild were pushed"
import script_heads
assert script_heads.links(r.RUNS)[sha]["old"] == lane_head and script_heads.links(r.RUNS)[sha]["how"] == "main", "#5719: the head a script pushed is recorded"
pushed = G(dev, "show", "origin/lane/77:oren2/index.html")
assert pushed == "<html>t2 main\na2 lane", pushed                       # rebuilt: main's talents.js + the lane's arcade.js
assert G(dev, "show", "origin/lane/77:oren2/cf/public/index.html") == "site " + pushed
assert G(dev, "status", "--porcelain") == "", "nothing left uncommitted"
print("ok #594 merge of main pushes the rebuilt built files")

# #594: every prompt that merges main or fixes a PR says: rebuild right after the merge, commit BOTH built files in the same push
for p in (r.resolve_prompt(5, ["a"]), r.remote_resolve_prompt(5, ["a"]), r.remote_resolve_prompt(5, ["t"], ci=True),
          r.ci_fix_prompt(5, ["t"]), r.remote_fix_prompt(5, "VERDICT: FIX x"), r.remote_worker_prompt(5, "pack"),
          r.worker_prompt(5, "pack"), r.worker_prompt(5, "pack", review_text="VERDICT: FIX x")):
    assert r.REBUILD in p, p
assert "build_talents.py" in r.REBUILD and "oren2/index.html" in r.REBUILD and "oren2/cf/public/index.html" in r.REBUILD
assert "merg" in r.REBUILD and "same push" in r.REBUILD
print("ok #594 prompts say rebuild after merging main")

# #1137: a P0/P1 fix of the runner: the one review starts while CI still runs (nothing reads CI before it), the merge needs both,
# and start->merge minutes are logged
import json, time
def flow(verdict, ci_rc=0, labels=("P0", "pack"), path="tools/runner/runner.py", n=1137):
    __import__("shutil").rmtree(r.RUNS / "fixlock", ignore_errors=True)      # #5913: every flow is its own world, all on PR 9
    seen = []
    class Tester:
        def gate(self, *a, **k): return "merge", "T0", ""
    def fake_gh(*a, **k):
        if a[:2] == ("pr", "checks"): seen.append("ci-read")
        return 0, "{}"
    def fake_ci(*a, **k):
        seen.append("ci+merge"); return ci_rc, "merged" if not ci_rc else "CI timed out"
    merged_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 5))
    fakes = {"gh": fake_gh, "run": lambda *a, **k: (0, ""), "set_labels": lambda *a, **k: None, "ensure_pr_ready": lambda n, line="": 9,
             "mech_update": lambda *a, **k: (0, "", ""), "precheck_text": lambda *a, **k: None, "head_oid": lambda pr: "a" * 40, "branch_of": lambda n: f"lane/{n}",
             "remote_worker": lambda *a, **k: "RESULT: DONE", "remote_review": lambda *a, **k: (seen.append("review") or (verdict, verdict)),
             "fresh_tester": Tester, "pr_diff": lambda pr: "", "find_pr": lambda n: 9, "live": lambda name: False, "ci_integrate": fake_ci,
             "block": lambda *a: seen.append("blocked"), "find_pr_merged": lambda n, s=None: True, "deploy_main": lambda log: "deployed",
             "sync_main": lambda log: "", "finish_issue": lambda *a, **k: True, "live_proof": lambda: (None, ""), "live_proof_retry": lambda: (None, ""), "merged_proof": lambda n: "",
             "start_pregen": lambda log: "", "remove_worktree": lambda *a: None, "close_windows": lambda n: None}
    rfakes = {"checkout_for": lambda repo: (str(repo_dir), "", ""), "pr_where": lambda *a, **k: (9, f"lane/{n}", r.REPO),
              "find_pr": lambda *a, **k: {"number": 9, "files": [{"path": path}], "mergedAt": merged_at}}
    saved = {k: getattr(r, k) for k in fakes}; rsaved = {k: getattr(r.remote, k) for k in rfakes}
    set_email = r.gitid.set_email
    for k, v in fakes.items(): setattr(r, k, v)
    for k, v in rfakes.items(): setattr(r.remote, k, v)
    r.gitid.set_email = lambda *a, **k: None
    (r.RUNS / "stats.jsonl").write_text(json.dumps({"ts": int(time.time()) - 23 * 60, "issue": n, "event": "start"}) + "\n")   # an earlier run of this issue
    (r.RUNS / "runner.log").write_text("")
    (r.RUNS / "review_log.jsonl").unlink(missing_ok=True)   # #4356: a PASS row of an earlier run on the same head would skip the review
    t_flow = time.time(); real_sleep = r.time.sleep; r.time.sleep = lambda s: None   # #4758: no real 20 s waits
    try: out = r.process_locked({"number": n, "labels": list(labels), "createdAt": "", "body": ""}, "remote")
    finally:
        r.time.sleep = real_sleep
        assert time.time() - t_flow < 10, "#4758: flow() must not really sleep (CI duration F7): %.0fs" % (time.time() - t_flow)
        for k, v in saved.items(): setattr(r, k, v)
        for k, v in rsaved.items(): setattr(r.remote, k, v)
        r.gitid.set_email = set_email
    events = [json.loads(l) for l in (r.RUNS / "stats.jsonl").read_text().splitlines()]
    return out, seen, [e for e in events if e["event"] == "runner_fix_merge"], (r.RUNS / "runner.log").read_text(encoding="utf-8")
repo_dir = Path(tempfile.mkdtemp(prefix="flow-1137-"))
for p in ("P0", "P1"):
    out, seen, ev, log = flow("VERDICT: PASS", labels=(p, "pack"))
    assert out.startswith("DONE") and seen == ["review", "ci+merge"], (out, seen)
    assert len(ev) == 1 and ev[0]["minutes"] == 23, ev
    assert f"runner fix #1137 ({p}): start->merge 23 min" in log, log
    mg = [e for e in map(json.loads, (r.RUNS / "stats.jsonl").read_text().splitlines()) if e["event"] == "merged"]
    assert [e.get("pr") for e in mg] == [9], mg      # #3557: the runner's merged line names its PR, so the merge counters count PRs
out, seen, ev, log = flow("")                                    # no VERDICT: no merge, whatever CI says
assert out.startswith("BLOCKED") and "ci+merge" not in seen and not ev, (out, seen)
out, seen, ev, log = flow("VERDICT: PASS", ci_rc=7)              # PASS but CI not green: not merged
assert out.startswith("BLOCKED") and seen[:2] == ["review", "ci+merge"] and not ev, (out, seen)
assert not flow("VERDICT: PASS", labels=("P2", "pack"))[2]       # only P0/P1
assert not flow("VERDICT: PASS", path="oren2/talents.js")[2]     # only fixes of the runner
print("ok #1137 parallel review, merge needs both, start->merge logged")

# #1219: the real flow (process -> process_locked) with fakes: a run past review PASS holds no lane (off_lane), it stays off the lane
# through a conflict resolve and the tester wait, a review FIX / TEST: FAIL takes the lane back, and the marker is gone when the run ends
def flow1219(verdicts, tests=("merge",), ci_rcs=(0,), n=1219, labels=("pack",), push=True, stale=False, premark=False, edit=None, redo=None, prs=None, meta0=None, pc=False, premerge=None, gh=None, bounce=0, ci=None, fixres="RESULT: DONE", resume=None, live=None):
    __import__("shutil").rmtree(r.RUNS / "fixlock", ignore_errors=True)      # #5913: every flow is its own world, all on PR 9
    seen = []
    open_prs = {9, 10} if redo else {9}      # #4686: redo = "review" / "fix": PR 9 is closed (name-check redo) during that step and PR 10 is its replacement
    cur = lambda: 10 if redo and 9 not in open_prs else 9
    pr_log = prs if prs is not None else []
    mark = lambda tag: seen.append((tag, r.off_lane(n)))
    vs, ts, cs = list(verdicts), list(tests), list(ci_rcs)
    class Tester:
        def gate(self, *a, **k):
            mark("test"); t = ts.pop(0)
            return ("fix", "T2", "VERDICT: FIX the test failed") if t == "fix" else ("merge", "T0", "")
    def fake_review(*a, **k):
        mark("review"); pr_log.append(("review", a[1])); v = vs.pop(0)
        if redo == "review": open_prs.discard(9)
        return v, v
    def fake_ci(*a, **k):
        mark("ci"); rc = cs.pop(0); return rc, "CONFLICT (content): Merge conflict in x.txt" if rc == 2 else "merged"
    head = ["a" * 40]
    meta = list(meta0 or ["body0", "pack"])                   # #4180: the PR body and the PR labels as the fix round finds them
    def fake_fix(*a, **k):
        mark("fix"); pr_log.append(("fix", k.get("pr")))
        if redo == "fix": open_prs.discard(9)
        head[0] = chr(ord(head[0][0]) + 1) * 40 if push else head[0]
        if edit == "body": meta[0] = "body1 (Refs, not Fixes)"        # a fix round that only edits the PR description
        if edit == "label": meta[1] = "pack,reviewed"                 # a fix round that only changes a PR label
        if edit == "link": meta[0] = f"Summary\nFixes #{n}"           # #4275: the fix round adds the missing closing line
        return fixres
    mechs = []
    def fake_mech(*a, **k):                                   # #5829: call 1 = before the review, call 2 = the script merge of main before the fix round
        mechs.append(1)
        if premerge != "merged" or len(mechs) != 2: return 0, "", ""
        head[0] = "b" * 40; return 0, "", head[0]
    def fake_state(pr): return crap.pr_state(head[0], meta[0], meta[1].split(","))      # #4032: a real fix round pushes a new commit (push=False: it pushed nothing)
    def fake_resolve(*a, **k): mark("resolve"); return "RESULT: DONE"
    fakes = {"gh": gh or (lambda *a, **k: (0, "{}")), "run": lambda *a, **k: (0, ""), "set_labels": lambda *a, **k: None, "ensure_pr_ready": lambda n, line="": cur(), "pr_is_open": lambda pr: int(pr) in open_prs,
             "mech_update": fake_mech, "precheck_text": lambda *a, **k: None, "head_oid": (lambda pr: "a" * 40) if stale else (lambda pr: head[0]), "head_oid_live": lambda pr: head[0], "pr_state_live": fake_state, "branch_of": lambda n: f"lane/{n}",   # stale: the cached read never sees the push (#4032)
             "remote_worker": lambda *a, **k: "RESULT: DONE", "remote_review": fake_review, "remote_fix": fake_fix, "remote_task": fake_resolve,
             "fresh_tester": Tester, "pr_diff": lambda pr: "", "find_pr": lambda n: cur(), "live": lambda name: False, "ci_integrate": fake_ci,
             "block": lambda *a: seen.append(("blocked", None)), "find_pr_merged": lambda n, s=None: True, "deploy_main": lambda log: "deployed",
             "sync_main": lambda log: "", "finish_issue": lambda *a, **k: True, "live_proof": lambda: (None, ""), "live_proof_retry": lambda: (None, ""), "merged_proof": lambda n: "",
             "start_pregen": lambda log: "", "remove_worktree": lambda *a: None, "close_windows": lambda n: None,
             "disable_auto": lambda *a, **k: None, "relay_report": lambda *a, **k: None, "record_refusal": lambda *a, **k: True,
             "narrow_on": lambda: False}      # #4338: these flows test the model fix round; narrow script fixes (no model) are tested in their own suite
    rfakes = {"checkout_for": lambda repo: (str(repo_dir), "", ""), "pr_where": lambda *a, **k: (9, f"lane/{n}", r.REPO),
              "find_pr": lambda *a, **k: {"number": 9, "files": [], "mergedAt": ""}}
    if pc:      # #4275: the REAL pre-check: the shared cache (`pr view`) keeps the PR as it was before the fix round, only a REST read sees the edit
        pr_now = lambda: {"body": meta[0], "labels": [{"name": x} for x in meta[1].split(",") if x], "files": [{"path": "tools/runner/x.py", "additions": 3}, {"path": "tools/runner/test_x.py", "additions": 3}], "statusCheckRollup": [], "state": "OPEN", "mergeable": "MERGEABLE"}
        fakes.update(gh=prfake.gh(pr_now, stale=pr_now()), wait_tools_green=lambda *a, **k: "green")
        del fakes["precheck_text"]
    if bounce:      # #5600: the pre-check sends the head back `bounce` times (a CI check failed); `ci` = the conclusion of the `tools` check of the head read later
        left = [bounce]
        def fake_precheck(*a, **k):
            if not left[0]: return None
            left[0] -= 1
            return r.precheck.verdict_text(["CI check failed: tools"])
        fakes.update(precheck_text=fake_precheck, wait_tools_green=lambda *a, **k: "green")
    view = r.pr_rest.view
    if ci: r.pr_rest.view = lambda *a, **k: (0, json.dumps({"statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": ci}]}))
    if live: r.pr_rest.view = lambda *a, **k: live(head[0], seen)      # #5892: the PR as GitHub has it now
    if resume: r.set_resume(n, *(resume if isinstance(resume, tuple) else ("fix", resume, "0" * 40)))      # #5892: a resume at fix with this stored verdict, or (step, verdict, head)
    saved = {k: getattr(r, k) for k in fakes}; rsaved = {k: getattr(r.remote, k) for k in rfakes}
    set_email = r.gitid.set_email
    for k, v in fakes.items(): setattr(r, k, v)
    for k, v in rfakes.items(): setattr(r.remote, k, v)
    r.gitid.set_email = lambda *a, **k: None
    (r.RUNS / "review_log.jsonl").unlink(missing_ok=True)   # #4356: no PASS row of an earlier flow on the same head
    if premark: r.run_cap.fix_pushed(n, "a" * 40, "a" * 40)          # #4032: an earlier fix round on this head pushed nothing
    real_sleep = r.remote._sleep; r.remote._sleep = lambda s: None   # #5829: no real waits, as in flow() (#4758)
    try: out = r.process({"number": n, "labels": list(labels), "createdAt": "", "body": ""}, "remote")
    finally:
        r.remote._sleep = real_sleep
        r.pr_rest.view = view
        for k, v in saved.items(): setattr(r, k, v)
        for k, v in rsaved.items(): setattr(r.remote, k, v)
        r.gitid.set_email = set_email
    return out, seen
crap = r.run_cap
repo_dir = Path(tempfile.mkdtemp(prefix="flow-1219-"))
PASS, FIX = "VERDICT: PASS", "VERDICT: FIX change x"
assert r.FREE_AT_PASS
# 1. PASS -> CI + merge: off the lane from the tester wait on; the marker is gone when the run ends
out, seen = flow1219([PASS])
assert out.startswith("DONE") and seen == [("review", True), ("test", True), ("ci", True)], (out, seen)
assert not r._pass_file(1219).exists()
# 2. PASS -> conflict (rc 2) -> resolve round -> merge: still off the lane through the resolve round
out, seen = flow1219([PASS], ci_rcs=(2, 0))
assert out.startswith("DONE") and seen == [("review", True), ("test", True), ("ci", True), ("resolve", True), ("ci", True)], (out, seen)
assert not r._pass_file(1219).exists()
# 3. review FIX: never off the lane while fixing; the second review runs on the lane, its PASS frees it again
out, seen = flow1219([FIX, PASS])
assert out.startswith("DONE") and seen == [("review", True), ("fix", False), ("review", True), ("test", True), ("ci", True)], (out, seen)
# 4. PASS, then TEST: FAIL turned into a FIX: the lane is taken back for the fix, freed again at the next PASS
out, seen = flow1219([PASS, PASS], tests=("fix", "merge"))
assert out.startswith("DONE") and seen == [("review", True), ("test", True), ("fix", False), ("review", True), ("test", True), ("ci", True)], (out, seen)
# 5. the run ends BLOCKED past a PASS (CI not green): the marker is gone, the lane is not held by a dead run
out, seen = flow1219([PASS], ci_rcs=(7,))
assert out.startswith("BLOCKED") and not r._pass_file(1219).exists(), (out, seen)
assert not r.off_lane(1219)
# 6. a second start refused by the held issue lock is SKIPPED (#4798: not a failure, names the holder) and must not delete the live run's marker
r.mark_pass(1220)
_lines = []; _ll = r.log_line; r.log_line = _lines.append
try:
    with r.FileLock("issue-1220", note="first start"):
        res = r.process({"number": 1220, "labels": ["pack"]}, "remote")
finally: r.log_line = _ll
assert res == f"SKIPPED: already running (lock held by pid {os.getpid()}, first start)", res
assert not res.startswith("BLOCKED") and not __import__("sos").start_failed(res)
assert any("#1220" in l and "argv" in l and "thread" in l and f"pid {os.getpid()}" in l and "first start" in l for l in _lines), _lines   # #4798: the second starter is named
assert r._pass_file(1220).exists(); r.clear_pass(1220)
# #4870: the first run released the lock between the refusal and the holder read: the text says so, never "pid ?"
_t = r.start_refused_text(1221)
assert _t.startswith("SKIPPED: already running") and "pid ?" not in _t and "just ended" in _t, _t
# 7. switch off (free_lane_at_pass = false): the PASS marker never frees the lane in the same flow
r.FREE_AT_PASS = False
try: out, seen = flow1219([PASS])
finally: r.FREE_AT_PASS = True
assert out.startswith("DONE") and seen == [("review", False), ("test", False), ("ci", False)], (out, seen)
print("ok #1219 flow: lane freed at PASS, kept free through resolve, taken back at FIX / TEST: FAIL, marker gone at the end")

# #4032: the two Blocked branches of the fix round, and the head read that is never the stale cache
out, seen = flow1219([FIX], push=False, n=4032)
assert out.startswith("BLOCKED") and "pushed no new commit" in out, out
assert [t for t, _ in seen if t != "blocked"] == ["review", "fix"], seen                                 # one fix round, no second review
assert r.run_cap.fix_repeats(4032, "a" * 40), "the no-push head is marked"
out, seen = flow1219([FIX], n=4033, premark=True)                                      # the head already carries a no-push mark: no fix round at all
assert out.startswith("BLOCKED") and "not repeated" in out and [t for t, _ in seen if t != "blocked"] == ["review"], (out, seen)
out, seen = flow1219([FIX, PASS], n=4034, stale=True)                                  # the cached head stays old, the live head moved: the fix did push
assert out.startswith("DONE") and [t for t, _ in seen][:3] == ["review", "fix", "review"], (out, seen)
assert not r.run_cap.fix_repeats(4034, "a" * 40), "a stale cached head never marks the old head"
# head_oid_live: a REST read; the cached `pr view` answer (stale) is never used
calls = []
def gh_live(*a, **k):
    calls.append(a)
    return (0, "b" * 40 + "\n") if a[0] == "api" else (0, json.dumps({"headRefOid": "a" * 40}))
saved_gh = r.gh; r.gh = gh_live
try: got = r.head_oid_live(9)
finally: r.gh = saved_gh
assert got == "b" * 40 and calls and calls[0][0] == "api" and "pulls/9" in calls[0][1], (got, calls)
# #4686: a name-check redo closes the PR the run points to and opens a new one: the run follows the NEW PR (no review verdict or fix round goes to the closed one, no STUCK for it)
for when, nn in (("review", 4686), ("fix", 4687)):
    pl = []
    out, seen = flow1219([FIX, PASS], n=nn, redo=when, push=when != "fix", prs=pl)
    assert out.startswith("DONE") and "BLOCKED" not in out and not [1 for t, _ in seen if t == "blocked"], (when, out, seen)
    assert [x for x in pl if x[0] == "review"] == [("review", 9), ("review", 10)], (when, pl)      # the second review is of the new PR
    assert [x for x in pl if x[0] == "fix"] == ([] if when == "review" else [("fix", 9)]), (when, pl)      # a fix round never starts on a closed PR (a fix running when the PR closes may end on it)
# #4180: a fix round whose only asked point was the PR body / a PR label made progress: the review goes on by itself (no BLOCKED)
for what, nn in (("body", 4180), ("label", 4181)):
    out, seen = flow1219([FIX, PASS], push=False, edit=what, n=nn)
    assert out.startswith("DONE") and [t for t, _ in seen][:3] == ["review", "fix", "review"], (what, out, seen)
    assert not r.run_cap.fix_repeats(nn, "a" * 40), "a body/label-only round is no no-push round"
# the same round with NOTHING changed (no commit, same body, same labels) is still STUCK
out, seen = flow1219([FIX], push=False, n=4182)
assert out.startswith("BLOCKED") and "pushed no new commit" in out and r.run_cap.fix_repeats(4182, "a" * 40), out
# #5600: the pre-check asked for a fix for a red CI check, the fix round found nothing to change and CI on the head is green now: to review, not STUCK
for res, nn in (("RESULT: DONE", 5600), ("RESULT: STUCK nothing to change, the check passes", 5601)):
    out, seen = flow1219([PASS], push=False, bounce=1, ci="SUCCESS", fixres=res, n=nn)
    assert out.startswith("DONE") and [t for t, _ in seen][:2] == ["fix", "review"] and not [1 for t, _ in seen if t == "blocked"], (res, out, seen)
    assert not r.run_cap.fix_repeats(nn, "a" * 40), "no no-push mark: a later review FIX may still start a round"
# ... but with CI still red on the head, or for reviewer points, nothing changes
for kw, nn in (({"bounce": 1, "ci": "FAILURE"}, 5602), ({"ci": "SUCCESS"}, 5603)):
    out, seen = flow1219([FIX], push=False, n=nn, **kw)
    assert out.startswith("BLOCKED") and "pushed no new commit" in out, (kw, out, seen)
# pr_state: pure; a head, body or label change shows, the order of labels does not
s0 = crap.pr_state("a" * 40, "b", ["x", "y"])
assert s0 == crap.pr_state("a" * 40, "b", ["y", "x"]) and len({s0, crap.pr_state("c" * 40, "b", ["x", "y"]), crap.pr_state("a" * 40, "B", ["x", "y"]), crap.pr_state("a" * 40, "b", ["x"])}) == 4
assert crap.fix_pushed(4183, s0, crap.pr_state("a" * 40, "b2", ["x", "y"])) and not crap.fix_repeats(4183, "a" * 40)
assert not crap.fix_pushed(4183, s0, s0) and crap.fix_repeats(4183, "a" * 40), "the mark holds the head, as before"
# #4275: the pre-check bounced the PR for its description; the fix round changed only that. The next pre-check reads the PR live (REST),
# not the shared cache that still holds the old text: no second fix round, no BLOCKED, the review starts
out, seen = flow1219([PASS], push=False, edit="link", n=4275, meta0=["body0", "pack"], pc=True)
assert out.startswith("DONE") and [t for t, _ in seen if t != "blocked"] == ["fix", "review", "test", "ci"], (out, seen)
# #6838: a `blocked` label is a deliberate hold: no fix round (no worker takes the label off), no review, a wait
out, seen = flow1219([PASS], push=False, n=4276, meta0=["Summary\nFixes #4276", "pack,blocked"], pc=True)
assert out.startswith("WAITING") and not seen, (out, seen)
print("ok #4275: after a body/label-only fix round the pre-check judges the live PR, not the cached old one")
print("ok #4180: a fix round that only edits the PR body or a label is progress; no change at all stays STUCK")
print("ok #4032: Blocked branches (no push, marked head) and the uncached head read")
# #5851: the head-branch read before the fix round answers nothing (exit 0): the run ends as 'retry next pass', the issue is not blocked and no fix starts; no such PR = blocked as before
_nobr = lambda ans: lambda *a, **k: ans if a[:1] == ("api",) and str(a[1]).endswith("/pulls/9") else (0, "{}")
out, seen = flow1219([FIX], n=5851, gh=_nobr((0, "")))
assert out.startswith("RETRY next pass") and seen == [("review", True)], (out, seen)
out, seen = flow1219([FIX], n=5852, gh=_nobr((1, "gh: Not Found (HTTP 404)")))
assert out.startswith("BLOCKED") and "unreadable" in out and seen == [("review", True), ("blocked", None)], (out, seen)
print("ok #5851: an empty head-branch read never blocks")
# #5982: modules out of step in that read (#2591): the run does one full reload and tries again next pass; the second time it blocks
def _mix(*a, **k):
    if a[:1] == ("api",) and str(a[1]).endswith("/pulls/9"): raise TypeError("gh() got an unexpected keyword argument 'log'")
    return 0, "{}"
_fr, _loads = r.fresh_remote, []; r.fresh_remote = lambda force=False: _loads.append(force); r._MISMATCH_RETRIED.discard(5982)
try: _runs = [flow1219([FIX], n=5982, gh=_mix)[0] for _ in range(2)]
finally: r.fresh_remote = _fr; r._MISMATCH_RETRIED.discard(5982)
assert _runs[0].startswith("RETRY next pass") and "TypeError" in _runs[0] and True in _loads and _runs[1].startswith("BLOCKED"), (_runs, _loads)
print("ok #5982: a code mismatch in the head-branch read reaches the full reload")
# #5829: a FIX whose only point is a conflict with main, and main is already merged into the PR (by the script right before the round, or earlier): no fix model, no BLOCKED, the review goes on
CONFLICT = "VERDICT: FIX the PR conflicts with main: merge origin/main and push"
def mergeable(yes): return lambda *a, **k: (0, json.dumps({"number": 9, "mergeable": yes, "head": {"sha": "a" * 40, "ref": "lane/x"}})) if a[0] == "api" and a[1].endswith("pulls/9") and "--jq" not in a else (0, "{}")
for how, g_, nn in (("merged", None, 5829), ("current", mergeable(True), 5830)):
    out, seen = flow1219([CONFLICT, PASS], push=False, premerge=how, gh=g_, n=nn)
    assert out.startswith("DONE") and [t for t, _ in seen] == ["review", "review", "test", "ci"], (how, out, seen)
    assert not r.run_cap.fix_repeats(nn, "a" * 40) and not r.run_cap.fix_repeats(nn, "b" * 40), "no no-push mark"
# the other half: another point next to the conflict, or a conflict that is still there, needs the fix round; no push there is still STUCK
for v, how, g_, nn in ((CONFLICT + "; add a test for x", "merged", None, 5831), (CONFLICT, "current", mergeable(False), 5832), (FIX, "merged", None, 5833)):
    out, seen = flow1219([v], push=False, premerge=how, gh=g_, n=nn)
    assert out.startswith("BLOCKED") and "pushed no new commit" in out and [t for t, _ in seen if t != "blocked"] == ["review", "fix"], (v, how, out, seen)
# a fix round whose head-branch read is refused by the budget guard: retried next pass, not blocked, no fix started on a guessed branch
out, seen = flow1219([FIX], n=5834, gh=lambda *a, **k: (1, "GitHub budget guard: under 40% left, retry in 12 s") if ".head.ref" in a else (0, "{}"))
assert out.startswith("RETRY next pass") and [t for t, _ in seen] == ["review"], (out, seen)
print("ok #5829: a merge-only fix round and a refused branch read are not STUCK")
# #5892: a head that already has its PASS gets no fix round. The run was resumed at fix with the pre-check verdict of an older head (PRs 5779, 5743, 5467 on 24 Dec);
# the PR as GitHub has it now holds a newer PASS and the approver's APPROVE
OLD_CI = r.precheck.verdict_text(["CI check failed: tools"])
OLD_CONFLICT = r.precheck.verdict_text(["the PR conflicts with main: merge origin/main, push"])
def said(body, at): return {"body": body, "createdAt": at, "author": {"login": "igalgerman"}}
def pr_now(*comments, ci="SUCCESS", during=()):
    """The live PR: its head was committed at 20:51; `during` = comments that are there only once the fix round ran."""
    return lambda head, seen: (0, json.dumps({"number": 9, "headRefOid": head, "mergeable": "MERGEABLE", "commits": [{"committedDate": "2026-12-24T20:51:36Z"}],
        "comments": [*comments, *(during if "fix" in [t for t, _ in seen] else ())], "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": ci}]}))
steps = lambda seen: [t for t, _ in seen]
before, passed = "2026-12-24T18:44:15Z", "2026-12-24T20:58:24Z"
approve = said("approver PR #9 head " + "a" * 40 + " APPROVE 0123456789abcdef", "2026-12-24T21:05:49Z")
for old, body, nn in ((OLD_CI, "TEST: T0\nVERDICT: PASS", 5892), (OLD_CONFLICT, "TEST: T0\nVERDICT: PASS-NOTES a small note", 5893)):
    out, seen = flow1219([], push=False, resume=old, live=pr_now(said(old, before), said(body, passed), approve), n=nn)
    assert out.startswith("DONE") and steps(seen) == ["test", "ci"], (out, seen)      # no fix, no second review: tester gate, CI, merge
    assert not r.run_cap.fix_repeats(nn, "a" * 40)
# red CI on such a head is the CI round's work (with the real failing checks), and it still blocks when it does not help
out, seen = flow1219([], push=False, resume=OLD_CI, live=pr_now(said("VERDICT: PASS", passed), ci="FAILURE"), ci_rcs=(6, 6, 6), n=5894)
assert out.startswith("BLOCKED") and steps(seen) == ["test", "ci", "resolve", "ci", "resolve", "ci"], (out, seen)
# the PASS arrives while the fix round runs, and the round pushes nothing: no STUCK, no no-push mark, no second review
late = said("TEST: T0\nVERDICT: PASS", "2099-01-01T00:00:00Z")
for res, nn in (("RESULT: DONE", 5895), ("RESULT: STUCK nothing to fix", 5896)):
    for kw in ({"resume": FIX}, {}):
        out, seen = flow1219([] if kw else [FIX], push=False, fixres=res, live=pr_now(said(OLD_CONFLICT, before), during=[late]), n=nn, **kw)
        assert out.startswith("DONE") and steps(seen) == ([] if kw else ["review"]) + ["fix", "test", "ci"], (res, kw, out, seen)
        assert not r.run_cap.fix_repeats(nn, "a" * 40)
# the other half: no PASS on this head (none, one of an older head, a newer FIX, a failed test, an unreadable PR, a PASS older than this run's own FIX) = the fix round as before, and STUCK when it pushes nothing
fix_after = said("VERDICT: FIX change y", "2026-12-24T21:10:00Z")
for what, lv, vs, res0, nn in (("no verdict", pr_now(said(OLD_CI, before)), [], FIX, 5900), ("old PASS", pr_now(said("VERDICT: PASS", before)), [], FIX, 5901),
                               ("newer FIX", pr_now(said("VERDICT: PASS", passed), fix_after), [], FIX, 5902), ("CI red after the PASS", pr_now(said("VERDICT: PASS", passed), said(OLD_CI, "2026-12-24T21:10:00Z"), ci="FAILURE"), [], OLD_CI, 5903),
                               ("TEST: FAIL", pr_now(said("TEST: T2\nVERDICT: PASS", passed), said("TEST: FAIL the button does nothing", "2026-12-24T21:10:00Z")), [], FIX, 5904),
                               ("unreadable", lambda head, seen: (1, "HTTP 502"), [], FIX, 5905), ("no commit read", lambda head, seen: (0, json.dumps({"number": 9, "headRefOid": head, "commits": [], "comments": [said("VERDICT: PASS", before)]})), [], FIX, 5906),
                               ("this run's FIX is newer", pr_now(said("VERDICT: PASS", passed)), [FIX], None, 5907)):
    for name in ("resume", "resume_verdict", "resume_sha"): r._resume_file(nn, name).unlink(missing_ok=True)
    out, seen = flow1219(vs, push=False, resume=res0, live=lv, n=nn, bounce=int(res0 == OLD_CI))      # #6217: a resume on a bounce runs the pre-check again: the check is still red there
    assert out.startswith("BLOCKED") and "pushed no new commit" in out and steps(seen) == ["review"] * len(vs) + ["fix", "blocked"], (what, out, seen)
    assert r.run_cap.fix_repeats(nn, "a" * 40), what
# the tester failed the passed head in this very run (its comment is not read yet): the fix round runs, the PASS does not cancel it
out, seen = flow1219([PASS], tests=("fix", "merge"), resume=("merge", PASS, "a" * 40), live=pr_now(said("TEST: T2\nVERDICT: PASS", passed)), n=5908)
assert out.startswith("DONE") and steps(seen) == ["test", "fix", "review", "test", "ci"], (out, seen)
print("ok #5892: a passed head gets no fix round and no STUCK; without a PASS on the head nothing changes")

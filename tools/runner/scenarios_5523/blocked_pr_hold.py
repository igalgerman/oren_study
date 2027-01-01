# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6838 (31 Dec, #6788 #6792 #6831): three PRs carried `blocked` as a deliberate hold (merge stop). The runner read the refused merge as 'merge step failed',
    resumed twice and marked the tasks stuck. A held PR is a wait: no label, no resume count, no merge; the label off and the next pass reaches the merge by itself."""
    global R, W, Path, tempfile
    import json, tempfile, review_log, restfake
    from pathlib import Path
    H, PR = "a1" * 20, 620
    labels, issue_labels, blocked, merged = [{"name": "blocked"}], [], [], []
    quiet = lambda *a, **k: None
    for name in ("set_where", "remove_worktree", "close_windows", "no_review_mark", "mark_pass", "clear_pass"): setattr(R, name, quiet)
    R.disable_auto = lambda *a, **k: True
    R.set_labels = lambda n, add=(), remove=(): issue_labels.extend(add) or True
    def gh(*a, **k):
        if a[0] == "api" and a[1].endswith(f"/pulls/{PR}"):
            return 0, json.dumps({"number": PR, "state": "open", "labels": labels, "head": {"sha": H, "ref": "lane/701"}, "base": {"ref": "main"}, "body": "", "user": {"login": "w"}})
        return 0, json.dumps({"labels": labels, "body": "Fixes #701", "title": "t", "files": [], "baseRefName": R.BRANCH, "headRefOid": H, "comments": []})
    R.gh = gh; R.run = restfake.wrap(lambda cmd, *a, **k: (0, '{"comments": []}'))
    R.fresh_remote = lambda force=False: R.remote
    R.remote.pr_where = lambda *a, **k: (PR, f"lane/701", R.repos.INFRA)
    R.find_pr = lambda n: PR; R.head_oid = R.head_oid_live = lambda p: H
    R.pr_diff = lambda p: "diff --git a/docs/x.md b/docs/x.md\n--- a/docs/x.md\n+++ b/docs/x.md\n@@ -1 +1,2 @@\n ctx\n+x\n"
    R.live_tester_snapshot = lambda p: {"number": PR, "state": "OPEN", "isDraft": False, "headRefOid": H, "commits": [], "comments": []}
    R.remote_tester = lambda *a, **k: ("TEST: PASS", "TEST: PASS")
    R.red_resume_gate = quiet; R.red_integrate = lambda n, pr, log, sha, kind, merge: merge()
    R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha
    R.block = lambda n, why, *a, **k: blocked.append(why)
    R.stat = quiet
    R.RUNS = W.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-6838-"))
    review_log.record(PR, H, "opus", "medium", "review", "pass", R.RUNS)
    issue = {"number": 701, "labels": ["pack"]}

    R.set_resume(701, "merge", "VERDICT: PASS", H)
    got = R.process_locked(dict(issue), "remote")
    assert got.startswith("WAITING:") and "blocked" in got and not blocked, (got, blocked)
    assert not {"blocked", "stuck", "needs-orchestrator"} & set(issue_labels), issue_labels
    assert not R._resume_file(701, "resumes").exists() and R.held_pr(701)

    R.set_resume(701, "fix", "VERDICT: FIX\n- a point", H)      # a stored fix step: held before the fix round
    got = R.process_locked(dict(issue), "remote")
    assert got.startswith("WAITING:") and "blocked" in got and not blocked, (got, blocked)

    labels.clear()
    f = R._resume_file(701, "pr_hold"); f.write_text(json.dumps({**json.loads(f.read_text()), "checked": 0}))
    assert not R.held_pr(701) and not f.exists(), "the label is off: the hold ends by itself"
    R.merge_ok_wait = quiet; R.merge_block = lambda *a, **k: ""; R.mech_update = lambda *a, **k: (0, "", ""); R.queue_merge_hold = quiet
    def ci_merge(*a, **k):
        merged.append(H); raise R.Blocked("reached the merge")
    R.ci_merge = ci_merge
    R.set_resume(701, "merge", "VERDICT: PASS", H)
    got = R.process_locked(dict(issue), "remote")
    assert merged == [H] and blocked == ["reached the merge"], (got, merged, blocked)

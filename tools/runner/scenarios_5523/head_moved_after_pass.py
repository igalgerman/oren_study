# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6748 (30 Dec, #6696 #6676 #6709: 'tester refused: head moved'). The runner read the reviewed head from the 180 s cache and kept it although the verdict
    named the newer head: a false refusal. A head with unreviewed lines is reviewed again (no blocked task), and the tester never plays it on the old PASS."""
    global R, W, Path, tempfile, sys
    import tempfile, restfake, provider_run
    from pathlib import Path
    H1, H2, H3, H4 = "a1" * 20, "b2" * 20, "c3" * 20, "d4" * 20      # a sha has digits (reviewed_head.py)
    PR = 610
    quiet = lambda *a, **k: None
    for name in ("set_where", "set_labels", "remove_worktree", "close_windows", "mech_update", "no_review_mark", "mark_pass", "clear_pass"): setattr(R, name, quiet)
    R.gh = lambda *a, **k: (0, '{"comments": []}'); R.run = restfake.wrap(lambda cmd, *a, **k: (0, '{"comments": []}'))
    R.fresh_remote = lambda force=False: R.remote
    R.remote.pr_where = lambda n, run=None: (PR, f"lane/{n}", R.repos.INFRA)
    R.remote.start = lambda *a, **k: {"ok": True, "url": "session"}
    R.find_pr = lambda n: PR; R.ensure_pr_ready = lambda n, r: PR; R.follow_open_pr = lambda n, p, log: p
    R.skip_model_run = lambda *a, **k: ""; R.tests_gate = lambda *a, **k: None
    R.tester_head_unchanged = lambda old, new: False      # every move here changes the PR's own lines
    provider_run.test = lambda *a, **k: None

    def case(n, cached=H1, live=H1, resume="review", during_review=(), named=(), on_snapshot=None, during_test=()):
        """One runner pass. during_review[i] / named[i] = the head after, and the head named by, review i+1; on_snapshot = a head that lands between the review
        and the tester; during_test[i] = the head that lands while tester run i+1 is waited for. -> (heads named by the reviews, heads the tester played, blocks)."""
        head, reviews, tested, blocked = [live], [], [], []
        R.RUNS = W.R.RUNS = Path(tempfile.mkdtemp(prefix="runs-6748-"))
        R.head_oid = lambda p: cached if cached else head[0]
        R.head_oid_live = lambda p: head[0]
        R.pr_diff = lambda p: f"diff --git a/oren2/talents.js b/oren2/talents.js\n--- a/oren2/talents.js\n+++ b/oren2/talents.js\n@@ -1 +1,2 @@\n ctx\n+x = '{head[0]}'\n"      # game-tree-ok: a path string in a fake diff
        def review(*a, **k):
            i = len(reviews)
            if i < len(during_review): head[0] = during_review[i]
            sha = named[i] if i < len(named) else head[0]
            reviews.append(sha)
            return f"Review of PR #{PR} (issue #{n}) at head {sha}\nTEST: T2\nVERDICT: PASS", "VERDICT: PASS"
        R.remote_review = review
        def snapshot(p):
            if on_snapshot: head[0] = on_snapshot
            return {"number": PR, "state": "OPEN", "isDraft": False, "headRefOid": head[0], "commits": [], "comments": []}
        R.live_tester_snapshot = snapshot
        def play(*a, **k):
            i = len(tested); tested.append(k["head"])
            if i < len(during_test):
                head[0] = during_test[i]
                return "PR head moved while waiting for the tester", ""
            return "TEST: PASS", "TEST: PASS"
        R.remote_tester = play
        def stat(n_, lane, event, **kw):
            if event == "test_pass": raise R.Blocked("reached the merge")
        R.stat = stat
        R.block = lambda n_, why, *a, **k: blocked.append(why)
        R.set_resume(n, resume, "VERDICT: PASS", live)
        R.process_locked({"number": n, "labels": ["pack"]}, "remote")
        return reviews, tested, blocked

    merged = ["reached the merge"]
    # #6696 / #6676: a commit landed before the PASS, the cache still shows the old head, the verdict names the new one
    assert (got := case(801, cached=H1, live=H2)) == ([H2], [H2], merged), got
    # a commit landed during the review and the reviewer read it: the head the verdict names is adopted
    assert (got := case(802, cached="", live=H1, during_review=(H2,))) == ([H2], [H2], merged), got
    # #6709: the PR's lines changed after what the reviewer read: a second review, the tester never plays the new head on the old PASS
    assert (got := case(803, cached="", live=H1, during_review=(H2,), named=(H1,))) == ([H1, H2], [H2], merged), got
    # the same between the PASS and the tester, on a resume at merge
    assert (got := case(804, cached="", live=H1, resume="merge", on_snapshot=H2)) == ([H2], [H2], merged), got
    # the head moves while the tester is waited for
    assert (got := case(805, cached="", live=H1, during_test=(H2,))) == ([H1, H2], [H1, H2], merged), got
    # a head that never stands still is a real failure: blocked with the reason, after two more reviews
    got = case(806, cached="", live=H1, during_review=(H2, H3, H4), named=(H1, H2, H3))
    assert got == ([H1, H2, H3], [], ["tester (T2): tester refused: head moved"]), got

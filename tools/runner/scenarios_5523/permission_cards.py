# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6034 (25 Dec): five cloud sessions hung about 9 to 13 h on a permission card: `rm -f shots/*` and `rm ../../../r3.py` after a `cd`, and `sed -n` on a saved tool output.
    The real start of every kind of cloud session (worker, reviewer, tester, approver, fix, lane A) through a fake hc: its prompt forbids what opened the cards."""
    global R
    import approver, owner_order, tester
    lane_a = owner_order.LANE_A_MARK + " " + owner_order.lane_a_prompt(716, R.REPO, cloud=True)
    kinds = {"worker": R.remote_worker_prompt(711, "pack"), "reviewer": R.remote_review_prompt(712, 9), "tester": tester.prompt(713, 9, "T3", "https://x"),
             "approver": approver.prompt(714, 9, "a" * 40, R.REPO, "c0de"), "fix": R.remote_fix_prompt(715, "VERDICT: FIX x", "lane/715", 9), "lane A": lane_a, "long": "x" * 200_000}
    for i, (kind, task) in enumerate(kinds.items()):
        calls = []
        assert R.remote.launch(711 + i, task, ".", run=lambda c, env=None: (calls.append(c), (0, ""))[1])["ok"], kind
        sent = calls[-1][-1]
        for must in ("permission card", "fresh output folder", "never delete files to clean up", "tool-results", "Read tool", "never with sed", "update_environment", "QUESTION:"):
            assert must in sent, f"{kind}: {must!r} is not in the prompt"
        assert owner_order.is_lane_a_task(sent) == (kind == "lane A"), kind
        assert "--permission-mode bypassPermissions" in " ".join(calls[-1]), "the permission mode stays as it was"

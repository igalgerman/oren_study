# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5930 (25 Dec): 30 unchanged open PRs, all re-read in one pass once older than 300 s: the merge step's 60 s ran out reading them, 4 passes merged nothing."""
    global CLOCK, W, ghcache, json
    import pr_list
    ghcache._clock = lambda: CLOCK[0]
    def gh(*a, **k):
        left = ghcache.quick_left()
        if left is not None and left < 1: return 124, "skipped: no time left for GitHub (quick budget spent)"      # as runner.run
        if a[:2] == ("pr", "list"):
            if "comments" in a[-1]: return 1, "exceeds the node limit"
            CLOCK[0] += 2
            return 0, json.dumps([{"number": n, "updatedAt": "u", "headRefOid": f"h{n}", "mergeStateStatus": "CLEAN"} for n in range(1, 31)])
        CLOCK[0] += 2      # one PR's heavy fields go over REST, about 5 calls
        return 0, json.dumps({f: [] for f in pr_list.HEAVY})
    def loop(budget):
        CLOCK[0] += 360; pr_list.new_pass()
        with ghcache.quick(budget), pr_list.reusing(W.PR_HEAVY_REUSE_S): return pr_list.read(gh, "number,comments")
    assert loop(600), "the first read (empty cache)"
    for i in range(8): assert len(loop(W.budget_of("mergegap_tick")) or []) == 30, f"pass {i + 1}: the merge step got no PR list"

# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6659 (29 Dec, tasks 6565 and 5763): GitHub closed a game task at the merge and the run stopped before the live check, so nothing looked at it
    again; and the general smoke line closed a task whose own live point was open. The watchdog's pass reopens it, with no worker and no count in health Q5."""
    global CLOCK, R, WORLD, iso, json, minutes
    for n in (702, 703, 704, 705, 706): WORLD.finish(n)
    WORLD.finish(701)
    state, said, gh0, run0 = {"s": "CLOSED", "labels": ["pack"]}, [], WORLD.gh, R.run
    at = CLOCK[0] - 600
    merged = {"number": 88, "mergedAt": iso(at), "headRefName": "lane/701", "state": "MERGED"}
    body = "## Acceptance\n- [ ] After merge, the voice check run on the live site is read and the result is one comment here.\n"
    def view():
        return {"open": [], "prs": [merged], "closed": [{"number": 701, "closedAt": iso(at + 2), "labels": [{"name": "pack"}]}] if state["s"] == "CLOSED" else []}
    def gh(*a, **k):
        if a[:2] == ("api", "graphql") and "number=701" in a:      # #6664: the closing event names the merged PR
            event = {"createdAt": iso(at + 2), "closer": {"__typename": "PullRequest", "mergedAt": iso(at)}}
            return 0, json.dumps({"data": {"repository": {"issue": {"state": state["s"], "closedAt": iso(at + 2), "timelineItems": {"nodes": [event]}}}}})
        if a[0] == "api" and a[1].endswith("issues/701"): return 0, state["s"].lower() + ("\t" + iso(at + 2) if "closed_at" in a[-1] else "")
        if a[:3] == ("issue", "view", "701"): return 0, json.dumps({"labels": [{"name": l} for l in state["labels"]], "comments": [], "state": state["s"], "body": body})
        if a[:3] == ("issue", "reopen", "701"): state["s"] = "OPEN"; return 0, ""
        if a[:3] == ("issue", "comment", "701"): said.append(a[-1]); return 0, ""
        if a[:3] == ("issue", "close", "701"): state["s"] = "CLOSED"; said.append("closed"); return 0, ""
        return gh0(*a, **k)
    R.gh, R.ghcache.view = gh, view
    R.remote.pr_for = lambda n, *a, **k: (None, None)
    R.remote.find_pr = lambda n, *a, **k: {"number": 88, "body": ""}
    R.remote.find_pr_repo = lambda n, *a, **k: ({"number": 88, "body": ""}, R.REPO)
    R.reopened_at = lambda *a, **k: ""
    R.merged_is_game, R.merged_proof = (lambda n, **k: True), (lambda n: "")
    R.live_proof_retry = lambda: (True, "LIVE: production smoke ok on the site: page loads")
    R.RUNS.mkdir(parents=True, exist_ok=True)
    minutes(15)
    assert state["s"] == "OPEN", f"the closed task with an open live point was not reopened in 15 minutes: {said}"
    assert any("not yet proven live" in s for s in said) and "closed" not in said, said
    assert not WORLD.workers(), WORLD.workers()
    import stats
    assert any(e.get("event") == "reopen" and e.get("issue") == 701 for e in stats.read_events(R.RUNS / "stats.jsonl")), "Q5 must know it is the tool's own reopen"

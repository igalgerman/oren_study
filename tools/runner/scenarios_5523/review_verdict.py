# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6256 (26 Dec): three tasks blocked "reviewer posted no VERDICT": a full review report with no VERDICT line, a verdict that came after 63 minutes,
    and a run that joined a claimed review but never saw its earlier verdict, or waited on a holder that said nothing."""
    global R, CLOCK, T0, iso, json
    import remote, review_claim
    comments, starts_ = [], []                     # (minute it appears, body)
    def rest(run, *a, **k):
        return 0, json.dumps({"comments": [{"createdAt": iso(T0 + m * 60), "body": b} for m, b in comments if T0 + m * 60 <= CLOCK[0]]})
    remote.rest, remote.trust.only = rest, lambda cs: cs
    def sleep(s): CLOCK[0] += s
    def review(posts, join="", at=0):
        """One cloud review: posts = per started session the [(minutes after its start, body)]. -> (verdict kind, sessions started, minutes it took)."""
        CLOCK[0] = T0 + at * 60; starts_.clear(); todo = list(posts)
        def start(*a, **k):
            starts_.append(1)
            comments.extend((int((CLOCK[0] - T0) // 60) + m, b) for m, b in (todo.pop(0) if todo else []))
            return {"ok": True, "url": "u"}
        rv, verdict, _ = R.cloud_review(701, 7010, "", start, lambda since: remote.review_status(7010, since=since, repo="o/r"), task="t", join=join, sleep=sleep, clock=lambda: CLOCK[0])
        return R.parse_verdict(verdict)[0], len(starts_), (CLOCK[0] - T0) / 60 - at
    report = "Review of the PR.\nFINDING: 4 [code] @a.py:1 small thing"
    # #6143: the report has no VERDICT line: asked again after a few minutes, not after the whole wait
    kind, n, took = review([[(10, report)], [(10, "VERDICT: PASS")]]); assert (kind, n) == ("pass", 2) and took <= 45, (kind, n, took)      # 10 + 10 grace + 10, and the TOKENS grace of each
    comments.clear()
    # ...and a verdict that follows the report in a second comment is taken, with no second session
    kind, n, took = review([[(10, report), (14, "VERDICT: PASS")]]); assert (kind, n) == ("pass", 1), (kind, n, took)
    comments.clear()
    # #6182: the verdict of a slow reviewer (63 min) is still taken, also after the retry for a silent session started at 45 min (#6384)
    kind, n, took = review([[(63, "VERDICT: PASS")]]); assert (kind, n) == ("pass", 2) and took <= 70, (kind, n, took)
    comments.clear()
    # #6182: the holder of the claim posted its verdict before this run joined it
    CLOCK[0] = T0; tk = review_claim.take(R.RUNS, 7010, "a" * 40, "diff --git a/f b/f\n+x\n", "gap", now=CLOCK[0])
    join = review_claim.claimed_at(R.RUNS, 7010, tk[1]); assert join == iso(T0), join
    comments.append((3, "VERDICT: PASS"))
    kind, n, took = review([], join=join, at=5); assert (kind, n) == ("pass", 0), (kind, n, took)
    comments.clear()
    # #6107: the holder said nothing: this run starts its own review
    kind, n, took = review([[(10, "VERDICT: PASS")]], join=join, at=5); assert (kind, n) == ("pass", 1), (kind, n, took)
    assert review_claim.TTL_S > R.REVIEW_WAIT_S, "a claim outlives the wait for its review"

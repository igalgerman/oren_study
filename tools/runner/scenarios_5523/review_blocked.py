# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6384 (27-28 Dec): a refused, dead or unread cloud review waited 90 min and said "posted no VERDICT" (#5842, #5694, #5494). Five paths; each now
    ends in a re-ask, a retry or a block that names the real reason."""
    global R, CLOCK, T0, iso, json
    import remote
    issue, pr, reviews = [], [], []                  # (minute it appears, comment dict)
    down = {"pr": False}
    def c(body, who="igalgerman"): return {"body": body, "author": {"login": who}}
    def seen(box): return [{**x, "createdAt": iso(T0 + m * 60)} for m, x in box if T0 + m * 60 <= CLOCK[0]]
    def rest(run, kind, sub, *a, **k):
        if kind == "pr" and down["pr"]: return 1, "HTTP 403: API rate limit exceeded"
        return 0, json.dumps({"comments": seen(pr if kind == "pr" else issue)})
    def sh(cmd, env=None):                           # the PR reviews read (REST)
        assert cmd[:2] == ["gh", "api"] and "/pulls/7010/reviews" in cmd[2], cmd
        return 0, json.dumps([{"body": x["body"], "user": x["author"], "submitted_at": x["createdAt"]} for x in seen(reviews)])
    remote.rest, remote.sh = rest, sh
    R.fresh_remote = lambda force=False: remote      # the code on disk does not change here; ~770 import walks took most of this scenario's time (reload itself: hot_reload.py, test_runner.py)
    def sleep(s): CLOCK[0] += s
    def review(*posts):
        """One cloud review. posts = per started session the [(box, minutes after its start, comment)]. -> (kind, sessions, minutes, the reason a block names)."""
        issue.clear(); pr.clear(); reviews.clear(); CLOCK[0] = T0
        todo, starts_ = list(posts), []
        def start(*a, **k):
            starts_.append(1)
            for box, m, x in (todo.pop(0) if todo else []): box.append((int((CLOCK[0] - T0) // 60) + m, x))
            return {"ok": True, "url": "u"}
        rv, verdict, _ = R.cloud_review(701, 7010, "", start, lambda since: remote.review_status(7010, since=since, repo="o/r"), task="t", sleep=sleep, clock=lambda: CLOCK[0])
        return R.parse_verdict(verdict)[0], len(starts_), (CLOCK[0] - T0) / 60, verdict or rv

    # 1. the guard refused the comment; the reviewer said STUCK on the issue (#5694)
    stuck = "RESULT: STUCK the review of PR 7010 is done but its comment could not be posted: the guard refused it"
    kind, n, took, why = review([(issue, 10, c(stuck))])
    assert kind == "none" and n == 1 and took <= 20 and "could not be posted" in why, (kind, n, took, why)
    kind, n, took, why = review([(pr, 10, c(stuck))])
    assert kind == "none" and took <= 20 and "could not be posted" in why, (kind, n, took, why)
    # ...a STUCK that is not about a review (another session's) does not end the wait
    kind, n, took, why = review([(issue, 5, c("RESULT: STUCK cloud resolve silent")), (pr, 20, c("VERDICT: PASS"))])
    assert (kind, n) == ("pass", 1), (kind, n, took, why)

    # 2. a verdict outside a plain PR comment line. Bold and indented lines are read:
    for line in ("**VERDICT: PASS**", "**VERDICT:** PASS", "   VERDICT: PASS", "VERDICT: **PASS**"):
        kind, n, took, why = review([(pr, 10, c("report\n" + line))])
        assert (kind, n) == ("pass", 1) and took <= 20, (line, kind, n, took, why)
    # A trusted submitted PR review can carry the verdict. An issue verdict still needs a re-ask.
    kind, n, took, why = review([(reviews, 10, c("VERDICT: PASS"))])
    assert (kind, n) == ("pass", 1) and took <= 20, (kind, n, took, why)
    kind, n, took, why = review([(issue, 10, c("VERDICT: PASS"))], [(issue, 10, c("VERDICT: PASS"))])
    assert kind == "none" and n == 2 and took <= 50 and "on the issue" in why, (kind, n, took, why)
    # ...and the real PR comment that follows wins
    kind, n, took, why = review([(issue, 10, c("VERDICT: PASS")), (pr, 14, c("VERDICT: PASS"))])
    assert (kind, n) == ("pass", 1), (kind, n, took, why)

    # 3. a report with no VERDICT, FINDING or TEST line: asked again after a few minutes
    report = c("## Standards\nAll good.\n## Spec\nAll good.\nSKILLS-USED: mp-code-review")
    kind, n, took, why = review([(pr, 10, report)], [(pr, 10, c("VERDICT: PASS"))])
    assert (kind, n) == ("pass", 2) and took <= 45, (kind, n, took, why)

    # 4. a dead or stalled session: one retry of our own, then a block that names it
    kind, n, took, why = review([], [(pr, 10, c("VERDICT: PASS"))])
    assert (kind, n) == ("pass", 2) and took <= 60, (kind, n, took, why)
    kind, n, took, why = review([], [])
    assert kind == "none" and n == 2 and took <= 95 and "dead, stalled or limit-hit" in why and "first session" in why, (kind, n, took, why)
    # ...the first session is still heard after the retry started (a slow review, #6182: 63 min)
    kind, n, took, why = review([(pr, 63, c("VERDICT: PASS"))])
    assert (kind, n) == ("pass", 2) and took <= 70, (kind, n, took, why)
    # ...a usage-limit hit triggers one retry and names the reason if it persists
    real, R.requeue_limit_hit = R.requeue_limit_hit, lambda *a, **k: True
    kind, n, took, why = review([])
    assert kind == "none" and n == 2 and took <= 25 and "usage limit" in why, (kind, n, took, why)
    R.requeue_limit_hit = real

    # 5. the PR comments cannot be read, or the verdict is by an untrusted author
    down["pr"] = True
    kind, n, took, why = review([])
    assert kind == "none" and n == 1 and took <= 20 and "could not be read" in why and "403" in why, (kind, n, took, why)
    down["pr"] = False
    fake = c("VERDICT: PASS", "stranger")
    for box in (pr, issue, reviews):
        kind, n, took, why = review([(box, 10, fake)], [(box, 10, fake)])
        assert kind == "none", ("an untrusted verdict is never accepted", kind, why)
        if box is pr: assert "untrusted" in why and "stranger" not in why, why

    # the reviewer is told where to say it is stuck
    p = R.remote_review_prompt(701, 7010)
    assert "RESULT: STUCK review of PR #7010" in p and "/issues/701/comments -F body=@" in p, p[-900:]

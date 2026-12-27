def scenario():
    """#5851 (25 Dec): two tasks were blocked at the fix round with 'the head branch of PR #n is unreadable'; a read a moment later worked. GitHub answers once with an empty body:
    the retry must reach GitHub, not the empty answer kept by the pass memo or the ETag store."""
    global R, REAL_GH, REAL_RUN, ghcache, subprocess
    asked, healthy = [], []
    def fake(argv, *a, **k):
        a_, done = [str(x) for x in argv], lambda rc, out="", err="": subprocess.CompletedProcess(argv, rc, out, err)
        if a_[0] != "gh" or not any(x.endswith("/pulls/9") for x in a_): return done(1, "", "no processes in tests")
        asked.append(a_); head = "" if "-i" not in a_ else 'HTTP/2.0 200 OK\nEtag: W/"x"\r\n\r\n'
        if any(x.startswith("If-None-Match") for x in a_): return done(1, 'HTTP/2.0 304 Not Modified\nEtag: W/"x"\r\n\r\n', "gh: HTTP 304\n")
        return done(0, head + ("lane/701\n" if len(asked) > 1 and healthy else ""))
    subprocess.run, R.gh, R.run = fake, REAL_GH, REAL_RUN
    R.remote._sleep = lambda s: None
    with ghcache.pass_memo():
        try: R.run_branch(701, 9); assert False, "no branch was read"
        except R.remote.ReadRefused as e: assert R.is_transient(e)
        assert len(asked) == R.remote.RETRIES, asked
        asked.clear(); healthy.append(1)
        assert R.run_branch(701, 9) == "lane/701", asked
    assert "PR #9" in (R.RUNS / "runner.log").read_text(encoding="utf-8")

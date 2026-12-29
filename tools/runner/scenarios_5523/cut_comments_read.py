# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6537 (29 Dec): GitHub cut the list of open issues with comments ("unexpected end of JSON input") and both passes of due_tick were skipped."""
    global WORLD, CLOCK, W
    import task_trigger as TT
    sent, posted = [], []
    TT._send = lambda to, text: sent.append((to, text)) or 0
    TT.load_cfg = lambda path=None: {"groups": {}}
    WORLD.issues[706].update(body="Due: 2026-01-01 09:00\nDue-task: executor\n")
    def gh(*a, **k):
        if a[:2] == ("issue", "list") and "comments" in a[-1].split(","): return 1, "unexpected end of JSON input"
        if a[:2] == ("issue", "view"): return 0, '{"comments": []}'
        if a[:2] == ("issue", "comment"): posted.append(a[2])
        return WORLD.gh(*a)
    W.due_tick(gh=gh, now=CLOCK[0])
    assert posted == ["706"], f"the due reminder did not go out: {posted}"
    assert [to for to, t in sent if "#706" in t] == ["executor"], f"the finished-task pass was skipped: {sent}"

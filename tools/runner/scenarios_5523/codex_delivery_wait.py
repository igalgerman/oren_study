# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6798 (31 Dec): the wait pass judges a snapshot taken before Codex delivered: it still says `hand` and no PR. The live read says delivered: no INBOX WAITS notice."""
    global W, json
    import groom
    stale = {"number": 701, "title": "t", "body": "", "labels": ["ready-for-agent", "hand"], "state": "OPEN", "comments": []}
    def gh(*args, **kw):
        if args[:2] == ("issue", "view") and args[3:] == ("--json", "labels"): return 0, json.dumps({"labels": [{"name": "ready-for-agent"}]})
        assert args[0] == "api" and "/pulls?head=" in args[1], args
        return 0, json.dumps([{"number": 90, "draft": False}])
    real, W.R.gh, sent = W.R.gh, gh, []
    try: groom.inbox_waits(1_800_000_000, [stale], {}, sent.append, log=lambda t: None, live=W._wait_live)
    finally: W.R.gh = real
    assert not any("no end condition" in t for t in sent), sent

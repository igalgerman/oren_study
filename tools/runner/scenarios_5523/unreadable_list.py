# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#4587 (24 Dec): three runs wait on their first worker and the open-PR list cannot be read: net_due_tick tries the list once, not once per run (65-120 s on the main loop)."""
    global CLOCK, R, W, json
    runs = (701, 702, 703)
    (R.RUNS / "stats.jsonl").write_text("".join(json.dumps({"issue": n, "event": "start", "ts": 1}) + "\n" for n in runs), encoding="utf-8")
    tried, read = [], W._pass_prs
    W._pass_prs = lambda rp: tried.append(rp) or read(rp)
    R.run = lambda cmd, *a, **k: (1, "HTTP 503: Service Unavailable")
    R.find_pr, R.repos.GAME = lambda n: None, None
    W.net_due_tick([{"name": f"run-{n}", "state": "live", "virtual": True} for n in runs], now=CLOCK[0])
    assert len(tried) == 1, f"the unreadable list was tried {len(tried)} times in one pass"

# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6755 (30 Dec, task 6676): a Codex run ended at the plan limit, its message named the hour, and the task was sent to Codex again twice before it. The run's
    real event lines -> the block the run writes -> the router: no start before the hour, a start after it."""
    global R, json, tomllib, Path
    import codex_task as T, provider_run as X, providers as P
    now = 1_800_000_000.0
    out = json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit. Try again in 1 hour 44 minutes."}})
    until = T.limit_until(T.parse(out, "", 1, False).get("why", "") + out, now)
    assert until == now + 6240, until
    P.note_block("codex", "local", "limit", "x", R.RUNS, now, until=until, named=True)      # what codex_task writes
    ran = []
    def run(n, e, c): ran.append(n); return 1, "RESULT: LIMIT plan limit (usage limit)"
    c = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")); c["role_routing"] = {r: "router" for r in P.ROLES}
    use = {"claude": {"pct": 30, "reset": now + 3e5}, "codex": {"pct": 0, "reset": now + 3e5}}
    for later in (22 * 60, 63 * 60):
        assert "wait" in X.worker(701, ["pack", "model:opus", "effort:medium"], c, runs=R.RUNS, now=lambda: now + later, run={"codex": run}, usage=use, only="extra")
    assert not ran, f"a Codex run started before the named hour: {ran}"
    X.worker(701, ["pack", "model:opus", "effort:medium"], c, runs=R.RUNS, now=lambda: until + 1, run={"codex": run}, usage=use, only="extra")
    assert ran == [701], ran

# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5997 (24-25 Dec): the server's Codex had no code-mode host: 37 runs did nothing, each ended as a failure of its task, and the next task started. The run's
    real event lines -> the result line -> the router: the provider is blocked after the first one, and the extra slot starts no second task on it."""
    global R, json, tomllib, Path
    import codex_task as T, provider_run as X, providers as P
    host = "Code Mode is unavailable because failed to spawn code-mode host /opt/codex/codex-code-mode-host: host executable was not found."
    out = "\n".join(json.dumps(e) for e in ({"type": "thread.started", "thread_id": "a-1"}, {"type": "item.completed", "item": {"type": "error", "message": host}},
                                            {"type": "item.completed", "item": {"type": "agent_message", "text": "RESULT: FAILED the workspace cannot be edited"}}, {"type": "turn.completed"}))
    ran, now = [], 1_800_000_000.0
    def run(n, e, c): ran.append(n); return 1, "RESULT: FAILED " + T.parse(out, "", 0, False)["why"]
    c = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")); c["role_routing"] = {r: "router" for r in P.ROLES}
    use = {"claude": {"pct": 30, "reset": now + 3e5}, "codex": {"pct": 0, "reset": now + 3e5}}
    for n in (701, 702): assert "wait" in X.worker(n, ["pack", "model:opus", "effort:medium"], c, runs=R.RUNS, now=lambda: now, run={"codex": run}, usage=use, only="extra"), n
    assert ran == [701], f"a second task started on the broken Codex: {ran}"
    assert [b["kind"] for b in P.state(R.RUNS)["blocks"].values()] == ["error"], P.state(R.RUNS)

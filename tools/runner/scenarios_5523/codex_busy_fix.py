# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6372 (29-30 Dec): Codex PRs with a review FIX sat for 2-6 h: each fix found another Codex run going, was refused and waited an hour for the next try.
    The real automatic pass and the real handoff while Codex's one run is busy all the time: within 35 min the PR is a Claude lane's and nobody alarms."""
    global CLOCK, R, WORLD, alarm_keys, minutes
    import codex_auto as A, codex_task as T, provider_run as X, providers as P, types
    env = types.SimpleNamespace(runs=R.RUNS / "codex")
    labels = WORLD.issues[701]["labels"]; labels.remove("ready-for-agent"); labels.append("hand")
    def set_labels(n, add=(), remove=()):
        WORLD.issues[n]["labels"] = [l for l in WORLD.issues[n]["labels"] if l not in remove] + [l for l in add if l not in WORLD.issues[n]["labels"]]
        return True
    R.set_labels = set_labels
    T.record_approval(env, 701, "words", "astra", "high"); P.note_record(701, "worker", {"provider": "codex"}, R.RUNS)
    tries = []
    def busy(n, model, effort): tries.append(n); return 1      # as codex_task fix: "another Codex run is going", nothing started
    for _ in range(7):
        A.tick(env, busy, R.FIX_ROUNDS, lambda n: {"pr": 9, "ci_red": [], "sha": "a" * 40}, lambda i: "fix", lambda n, t: None,
               handoff=lambda n: X.to_claude(R, n), alive=lambda pid: True, now=lambda: CLOCK[0])
        minutes(5)
    assert len(tries) >= 3 and T.rounds(env, 701) == 0, f"{tries}: a refused fix is tried again and uses no round"
    assert T.handed(env, 701) and not X.has_it(701, R.RUNS) and "ready-for-agent" in WORLD.issues[701]["labels"] and "hand" not in WORLD.issues[701]["labels"], WORLD.issues[701]
    assert not alarm_keys(), alarm_keys()

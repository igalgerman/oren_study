# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6272 (26 Dec): 8 Codex fix runs that ended FAILED with nothing pushed used up the fix rounds of 4 PRs, two of them while the failed check's CI was still going.
    The real automatic pass and the real handoff: no start while the log cannot be read, one failed run, no second one, the task is a Claude lane's and nobody alarms."""
    global R, WORLD, minutes, alarm_keys
    import codex_auto as A, codex_task as T, provider_run as X, providers as P, types
    env = types.SimpleNamespace(runs=R.RUNS / "codex")
    labels = WORLD.issues[701]["labels"]; labels.remove("ready-for-agent"); labels.append("hand")
    def set_labels(n, add=(), remove=()):
        WORLD.issues[n]["labels"] = [l for l in WORLD.issues[n]["labels"] if l not in remove] + [l for l in add if l not in WORLD.issues[n]["labels"]]
        return True
    R.set_labels = set_labels
    T.record_approval(env, 701, "words", "astra", "high"); P.note_record(701, "worker", {"provider": "codex"}, R.RUNS)
    ran, going = [], [True]
    def fails(n, model, effort): ran.append(n); T.start_fix_mark(env, n); return 1
    def auto(): A.tick(env, fails, R.FIX_ROUNDS, lambda n: {"pr": 9, "ci_red": ["tools"], "sha": "a" * 40}, lambda i: "merge", lambda n, t: None,
                       handoff=lambda n: X.to_claude(R, n), alive=lambda pid: True, ci_going=lambda n, pr: going[0])
    auto(); assert not ran and T.rounds(env, 701) == 0 and "hand" in WORLD.issues[701]["labels"], "a fix started while CI was still going"
    going[0] = False
    for _ in range(4): auto()
    assert ran == [701] and T.rounds(env, 701) == 0, f"{ran}: the failed run used a round or ran again"
    assert not X.has_it(701, R.RUNS) and {"ready-for-agent"} <= set(WORLD.issues[701]["labels"]) and "hand" not in WORLD.issues[701]["labels"], WORLD.issues[701]
    minutes(5); assert 701 in WORLD.workers(), f"no Claude worker took the PR: {WORLD.workers()}"
    assert not alarm_keys(), alarm_keys()

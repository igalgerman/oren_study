# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5666 (24 Dec, #653): the rolling canary kept the failed attempts of earlier runs: every later run was refused at pick (rule 11)."""
    global CLOCK, R, WORLD, alarm_keys, json, minutes, os, steady
    import canary as C
    os.environ["HYGIENE_GROOM"] = "on"
    R.CANARY_SLOT = 1                        # as config.toml: the canary has its own slot, not a normal lane (#910)
    steady()
    with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f:
        for k in (3, 2, 1): f.write(json.dumps({"event": "blocked", "why": "stuck", "issue": 799, "ts": CLOCK[0] - k * 3600}) + "\n")
    canary = {**WORLD.issues[701], "number": 799, "title": C.TITLE, "labels": C.LABELS.split(",")}
    WORLD.issues[799] = canary
    minutes(3); assert 799 not in WORLD.workers(), "rule 11 refuses the pick"
    def gh(cmd, env=None):
        if cmd[:3] == ["gh", "issue", "list"]: return 0, json.dumps([{"number": 799, "title": C.TITLE, "state": "CLOSED", "labels": canary["labels"]}])
        return 0, ""
    assert C._open(gh, {}, CLOCK[0], "test", lambda m: None), "the new run opens"
    minutes(5); assert 799 in WORLD.workers(), f"the new canary run is still refused: {WORLD.workers()}"
    assert not alarm_keys(), alarm_keys()

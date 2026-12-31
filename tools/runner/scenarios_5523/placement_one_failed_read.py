# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6665 (30 Dec): one failed or skipped read of the machine record raised PLACEMENT and advised a settings change, five times in five days."""
    global CLOCK, R
    import json, placement as P
    cfg = {"this_machine": "pc", "machines": {"pc": {}, "server": {}}, "groups": {g: "pc" for g in P.GROUPS}}
    said = []
    def down(): raise OSError("gh: HTTP 502")
    def good(): return json.dumps({"groups": cfg["groups"]})
    def ask(read, after):
        CLOCK[0] += after
        return P.why_not("control", R.RUNS, cfg, read, lambda g, t: said.append(t) or True)
    for _ in range(5):
        assert ask(down, 60) and not ask(good, 60)      # held for that pass only, started again on the next good read
    assert not said, said
    assert all(ask(down, 60) for _ in range(P.LASTS_S // 60 + 3))
    assert len(said) == 1 and "change no setting" in said[0], said

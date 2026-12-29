# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#2026: F6 (review fix rate) stayed red because pre-check bounces (no reviewer ran), tester FAILs and a resumed run's repeated verdict were counted as review FIXes.
    The real stats writer, stats reader and health collector: 8 PASS + 2 reviewer FIX + all that noise reads 0.2, not red."""
    global CLOCK, R
    import health as H, precheck, stats
    bounce = precheck.verdict_text(["CI check failed: tools"])
    for n in range(8): R.stat(900 + n, "pack", "review_pass")
    for n in range(2): R.stat(910 + n, "pack", "review_fix", cause="review", head="a" * 40)
    for n in range(6): R.stat(920 + n, "pack", "review_fix", cause="ci_rule", head="b" * 40, **({"bounce": True} if precheck.is_bounce(bounce) else {}))
    R.stat(930, "pack", "review_fix", cause="test", head="c" * 40)
    R.stat(910, "pack", "review_fix", cause="review", head="a" * 40)
    events = [e for e in stats.read_events() if 900 <= (e.get("issue") or 0) < 940]
    spec = H.SPECS["F6"]
    got = H.norm(spec, spec["fn"]({"now": max(e["ts"] for e in events) + 1, "events": events}), None)
    assert got == (0.2, "g"), f"{got} from {len(events)} events"

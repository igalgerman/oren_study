# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5263 (22 Dec): nothing was startable between two alarm ticks, yet the lanes-idle alarm counted those minutes too. The clock restarts there."""
    global Path, tempfile
    import idle_kind, lane_count
    w, st, t = Path(tempfile.mkdtemp()), {}, 1_800_000_000
    assert idle_kind.check(st, 0, 2, 2, t) is None
    lane_count.write_working(w, t + 300, [], ready=[])
    assert idle_kind.check(st, 0, 2, 2, t + 660, full_at=lane_count.full_at(w), names=[5]) is None

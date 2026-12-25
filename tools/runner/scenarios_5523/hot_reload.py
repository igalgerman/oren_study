# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5690 (24 Dec): a step that imports a module for the first time made the next tick reload every module (20 full reloads in 45 min, one more gap-check thread each)."""
    global Path, W, minutes, steady, sys, working
    steady(); logs = []
    W._fresh_at["t"] = max(p.stat().st_mtime for p in Path(W.HERE).glob("*.py")) + 1      # every file is older than the last pass
    for n in W.local_modules(): sys.modules[n]._loaded_mtime = W._mtime(sys.modules[n])
    sys.modules.pop("journal_merges", None); import journal_merges
    assert W.fresh(logs.append) == [] and not logs, logs
    minutes(5); working("after a first-time import")

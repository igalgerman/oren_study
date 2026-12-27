# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5711 (24 Dec): 7 open tasks had no P label: nothing added one at filing, and the observer backstop skipped `hand` / `manual` ones."""
    global CLOCK, R
    import observer as ob
    added = []
    R.set_labels = lambda n, add=(), remove=(): added.append((n, list(add), list(remove)))
    R.gh = lambda *a, **k: (0, "")
    iss = lambda n, *l: {"number": n, "title": f"t{n}", "labels": list(l), "body": "", "label_times": {}, "touched_min_ago": 99, "no_run_min": 99}
    sn = {"issues": [iss(901, "hand", "in-progress"), iss(902, "manual", "ready-for-human"), iss(903, "bug")], "orchestrator": "busy",
          "orchestrator_idle_min": 0, "open_prs": [], "integrating": False, "terminals": []}
    ob.snapshot = lambda now=None, st=None: sn
    ob.run_once(now=CLOCK[0])
    assert sorted(added) == [(901, ["P2"], []), (902, ["P2"], []), (903, ["P1"], [])], added

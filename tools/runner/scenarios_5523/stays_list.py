# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5931 (25-27 Dec): PRs that each added a state file edited the same long line of STAYS in tools/move/test_switch.py, so the merge step ended in CONFLICTS.
    Two such branches on real git, through the merge step's own main merge: both names are kept and no model is asked."""
    global REAL_PROCESSES, subprocess
    import test_list_files as L, mechsync
    subprocess.run, subprocess.Popen = REAL_PROCESSES
    path = "tools/move/test_switch.py"
    adds = lambda name: lambda repo: L.add(repo, path, name)
    work = L.branches(adds("~a.json"), adds("~b.json"), extra=(path,))
    rc, out, new = mechsync.sync(L.run, work, "origin", "main", "lane/1")
    assert rc == 0 and new, (rc, out)
    text = (work / path).read_text(encoding="utf-8")
    assert '"~a.json": CACHE,' in text and '"~b.json": CACHE,' in text, "both new names are kept"
    L.check_sorted(path, text)

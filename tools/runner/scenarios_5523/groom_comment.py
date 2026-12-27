# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5570 (24 Dec, task 5565): a cloud groom worker posts its list and says DONE a minute later; the close check reads the list, not the watchdog's older snapshot."""
    global R, REAL_GH, REAL_RUN, WORLD, json, minutes, subprocess
    WORLD.issues[707] = {"number": 707, "labels": ["manual", "pack"], "title": "Find work: groom the backlog", "body": "", "comments": []}
    minutes(1)                                                   # the watchdog's snapshot: no worker comment yet
    said = "Made ready-for-agent: #2540 #5356"                    # posted now, by no write of this PC: nothing marks the issue dirty
    subprocess.run = lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 0, json.dumps([{"body": said}]), "")   # GitHub (REST)
    R.gh, R.run = REAL_GH, REAL_RUN
    assert __import__("findwork").groom_close_ok(R.groom_comments(707)), "the close check read an old comment list"

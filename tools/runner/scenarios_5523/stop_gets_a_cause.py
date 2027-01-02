# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6812 (27 to 31 Dec, 318 stops on 111 tasks): a run that ended for a technical reason waited for a person. The watchdog pass writes its cause and starts it again once;
    a guard refusal with the same labels stays where it is."""
    global R, W, json, Path
    import wait_labels as WL
    def task(n): return {"number": n, "state": "OPEN", "title": "t", "labels": ["in-progress", "pack", "bug"], "body": "x", "comments": [], "author": {"login": "igalgerman"}}
    tasks = {n: task(n) for n in (704, 705)}
    def gh(*a, **k):
        if a[:2] == ("issue", "edit"):
            t = tasks[int(a[2])]
            for flag, val in zip(a[3::2], a[4::2]):
                if flag == "--add-label": t["labels"].append(val)
                elif flag == "--remove-label": t["labels"].remove(val)
                else: t["body"] = Path(val).read_text(encoding="utf-8")
        return 0, ""
    R.gh = gh
    W._send_to = lambda who, text: None
    WL.merge_time = lambda r, n: 0
    W.importlib.reload = lambda m: m
    def go(): W.auto_wait_pass({"open": json.loads(json.dumps(list(tasks.values()))), "prs": [], "open_complete": True}, lambda n: json.loads(json.dumps(tasks[n])), lambda t: None)
    go()
    for n, why in ((704, "cloud worker silent 45 min (https://x)"), (705, "RESULT: STUCK the command guard refused the step")):
        WL.note_stop(n, why, "", R.RUNS); tasks[n]["labels"] = ["blocked", "needs-orchestrator", "pack", "bug"]
    for _ in range(4): go()
    assert "ready-for-agent" in tasks[704]["labels"] and "Stop: " not in tasks[704]["body"], tasks[704]
    assert "ready-for-agent" not in tasks[705]["labels"] and "Stop: guard or permission" in tasks[705]["body"], tasks[705]

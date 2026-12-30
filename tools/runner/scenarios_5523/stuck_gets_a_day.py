# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6722 (30 Dec, 23 stuck tasks): a stuck task with no day wakes nobody, so it stayed. The watchdog pass must give it a day within 24 hours."""
    global R, W, json, Path
    task = {"number": 703, "state": "OPEN", "title": "t", "labels": ["stuck", "pack", "bug"], "body": "Hold: something broke", "comments": [],
            "author": {"login": "igalgerman"}}
    def gh(*a, **k):
        if a[:2] == ("issue", "edit"):
            for flag, val in zip(a[3::2], a[4::2]):
                if flag == "--add-label": task["labels"].append(val)
                elif flag == "--remove-label": task["labels"].remove(val)
                else: task["body"] = Path(val).read_text(encoding="utf-8")
        return 0, ""
    R.gh = gh
    W.importlib.reload = lambda m: m
    W.auto_wait_pass({"open": [json.loads(json.dumps(task))], "prs": [], "open_complete": True}, lambda k: task, lambda t: None)
    assert "set by script #6722" in task["body"] and "stuck" in task["labels"], task

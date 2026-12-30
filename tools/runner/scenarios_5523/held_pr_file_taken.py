# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5830 (25 Dec): a task whose PR waited for the merge OK read ready, blocked, ready four times in 90 min: a run that took one of its files, or one unread gate, ended its mark.
    The real watchdog pass, pick rules and pr_waits: the mark stays through both and goes when the gate opens."""
    global R, REAL_WAITS, json, Path
    import watchdog as W
    sha, gate, by = "a" * 40, ["closed"], {702: {"number": 702, "state": "OPEN", "labels": ["ready-for-agent"], "body": "Files: tools/a.py\n## Acceptance\n- [ ] x", "comments": []}}
    pr = {"number": 9, "state": "OPEN", "headRefName": "lane/702", "labels": [], "body": ""}
    def gh(*a):
        if a[0] == "label": return 0, ""
        i = by[int(a[2])]
        for flag, val in zip(a[3::2], a[4::2]):
            if flag == "--add-label": i["labels"].append(val)
            elif flag == "--remove-label": i["labels"].remove(val)
            else: i["body"] = Path(val).read_text(encoding="utf-8")
        return 0, ""
    R.gh, R.MERGE_OK, R.MERGE_OK_POST, R._mark_refused = gh, lambda *a: gate[0], lambda *a: None, lambda *a: None
    R.pr_waits, R.held_refuse = REAL_WAITS
    R.resume_lookup = lambda n: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": sha, "review": "", "test": "", "ci_red": []} if n == 702 else None
    hold = R.RUNS / "702" / "merge_ok_hold"; hold.parent.mkdir(parents=True, exist_ok=True)
    def one(state):
        gate[0] = state; hold.write_text(json.dumps({"pr": 9, "sha": sha}), encoding="utf-8"); (R.RUNS / "auto_wait_pr.json").unlink(missing_ok=True)
        W.auto_wait_pass({"open": json.loads(json.dumps(list(by.values()))), "prs": [pr]}, by.get, lambda t: None)
        return set(by[702]["labels"])
    held = {"waiting-owner", "auto-wait"}      # #6594: `blocked` only names a task
    assert one("closed") == held, by
    by[703] = {"number": 703, "state": "OPEN", "labels": ["in-progress"], "body": "Files: tools/a.py"}
    assert one("closed") == held, "a run took its file: still held for the merge OK"
    del by[703]
    assert one("error") == held, "one unread gate ends no wait"
    assert one("open") == {"ready-for-agent"}, by

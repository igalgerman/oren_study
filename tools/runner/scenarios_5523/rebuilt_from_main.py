def scenario():
    """#5425 (23 Dec): a reviewed PR rebuilt from main waited for the unmerged parent of its first try, until someone noticed. It takes its merge step; a really stacked one waits."""
    global R, WORLD, json, minutes, steady
    steady()
    parent, shas = "a" * 40, {31: ["c" * 40], 32: ["a" * 40, "d" * 40], 30: ["a" * 40]}
    def gh(*a, **k):
        if a[:2] == ("issue", "view"): return 0, json.dumps({"state": "OPEN", "labels": []})
        if a[:2] == ("pr", "view"): return 0, json.dumps({"state": "OPEN", "headRefName": "lane/790", "body": ""})
        path = a[1].partition("?")[0] if a[0] == "api" else ""
        if "/compare/" in path: return 0, "diverged" if path.endswith("c" * 40) else "ahead"
        if "/pulls/" not in path: return WORLD.gh(*a, **k)
        pr = int(path.split("/pulls/")[1].split("/")[0])
        if path.endswith("/commits"): return 0, json.dumps([{"sha": s} for s in shas[pr]])
        return 0, json.dumps({"body": "", "commits": len(shas[pr]), "head": {"ref": f"lane/{pr + 760}", "sha": shas[pr][-1]}, "base": {"ref": "main"}})
    prs = {n: {"pr": pr, "sha": shas[pr][-1], "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "test": "TEST: PASS"} for n, pr in ((791, 31), (792, 32))}
    R.gh, R.resume_lookup, R.pr_waits = gh, prs.get, lambda n, *a, **k: R.stack_waits(n, prs.get(n))
    for n in prs:
        WORLD.issues[n] = {**WORLD.issues[701], "number": n, "labels": ["ready-for-agent", "pack", "P0"]}
        (R.RUNS / str(n)).mkdir(exist_ok=True); (R.RUNS / str(n) / "stacked_on").write_text(json.dumps({"790": {"pr": 30, "sha": parent}}), encoding="utf-8")
    for n in WORLD.workers(): WORLD.finish(n)
    minutes(5)
    assert 791 in WORLD.workers() and 792 not in WORLD.workers(), WORLD.workers()

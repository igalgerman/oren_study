# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5945 (25 Dec, tasks 5924-5926): a picked task that needs a private report starts no cloud worker (it could not send the report); the trigger hands it to the executor, once."""
    global R, WORLD, CLOCK, minutes, working
    import task_trigger as TT
    WORLD.issues[706].update(title="Private report: code reviews, factory and server points (18)", labels=["ready-for-agent", "pack", "P0"])
    started, sent, i = [], [], WORLD.issues[706]
    def labels(n, add=(), remove=()): L = WORLD.issues[n]["labels"]; L[:] = [l for l in L if l not in {*add, *remove}] + list(add); return True
    def start(chosen, wmap, **k):      # the poller: every pick goes through the real process()
        for c in chosen: labels(c["number"], add=["in-progress"], remove=["ready-for-agent"]); R.process(c, wmap[c["number"]])
        return [(c["number"], "started") for c in chosen]
    R.set_labels, R.start_chosen, R.find_pr, R.fast_ok = labels, start, lambda n, *a, **k: None, lambda l: False
    R.process_one = lambda issue, where="local": started.append(issue["number"]) or WORLD.add_run(issue["number"]) or "DONE"
    state = {}
    def trigger(): TT.tick(send=lambda to, text: sent.append((to, text)) or 0, alarm=lambda *a: None, now=CLOCK[0], cfg={"groups": {}}, st=state, issues=WORLD.open())
    for _ in range(12): minutes(10); trigger()
    assert 706 not in started and started, f"the private report task started in a lane: {started}"
    assert [to for to, t in sent if "#706" in t] == ["executor"], (i["labels"], sent)
    working("the other tasks run")

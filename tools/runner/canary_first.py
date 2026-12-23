"""#5096: the canary starts at the head of a runner pass. #910 gave it its own slot, but run_pass started all its picks at the very end, after the GitHub reads about every
other ready and blocked task: a long pass made the canary's 'start' step late (10 min), and a pass ended at the pass.lock limit did not start it at all.
Same rules as every other pick (governor stop, locks, start checks, open PR, fresh work); only the moment is earlier. runner.py is at its size ceiling, so it lives here."""

def start(R, issues, gv, refuse, local):
    """Start the ready canary now -> start_chosen's results ([] = nothing started here; the rest of the pass goes on as before). A started canary gets the in-progress
    label in `issues`, so the same pass never picks it twice. Never raises on an ordinary error: one log line."""
    if R.CANARY_SLOT <= 0 or R.DRY or not (R.USE_HERDR and R.TERM): return []      # no herdr = start_chosen is not used: the pass runs its picks itself, at the end
    mine = [i for i in issues if "canary" in i["labels"]]
    if not any("ready-for-agent" in i["labels"] for i in mine): return []
    old, R._COUNT_ONLY.v = R.count_only(), True      # the picks of the full list log the refusals and write the run-cap state, not this short look
    try:
        pairs = R.pass_now(mine, gv, refuse)
    except Exception as e:
        R.log_line(f"{R.now()} canary first: {e!r}; it stays an ordinary pick of this pass (#5096)"); return []
    finally: R._COUNT_ONLY.v = old
    try:
        chosen = R.drop_over([c for c, _ in pairs])
        chosen = R.read_ok_each("open-pr", chosen, lambda cs: R.open_pr_resumes(cs, R.resume_lookup), fresh=R.cache_fresh, local=local)
        chosen = R.read_ok_each("fresh-work", chosen, R.hold_fresh, fresh=R.cache_fresh, local=local)
        if not chosen: return []
        out = R.start_chosen(chosen, {c["number"]: w for c, w in pairs})
    except Exception as e:
        R.log_line(f"{R.now()} canary first: {e!r}; it stays an ordinary pick of this pass (#5096)"); return []
    begun = {n for n, r in out if r == "started"}
    for i in issues:
        if i["number"] in begun: i["labels"] = i["labels"] + ["in-progress"]
    return [(n, r) for n, r in out if n in begun]

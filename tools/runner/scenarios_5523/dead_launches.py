# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#3574 (24 Dec 20:07): a pass said "11 started, 0 free" while 10 of the 11 runs had ended within 90 s. The real end of each run -> the pass log says which start holds
    no lane and why, the lanes read as free, and the next passes fill them."""
    global R, WORLD, contextlib, io, json, minutes, working
    real, dead = R.start_chosen, []
    def start(chosen, wmap, **k):
        for c in chosen:
            if len(dead) < 3: dead.append(c["number"]); R.process(c, "remote")
        return [(c["number"], "started") for c in chosen]
    R.start_waits, R.process_one = (lambda issue: ""), (lambda issue, where="local": "WAITING: cloud start refused (busy), held 1 h")
    WORLD.usage(); R.start_chosen = start
    with contextlib.redirect_stdout(io.StringIO()): R.run_pass()
    log = (R.RUNS / "pass_steps.log").read_text(encoding="utf-8")
    assert dead and all(f"started #{n} holds no lane: ended (WAITING: cloud start refused" in log for n in dead), log
    assert json.loads((R.RUNS / "pass.json").read_text(encoding="utf-8"))["free"] >= len(dead), "a lane whose run ended is free"
    R.start_chosen = real; minutes(5); working("the free lanes are filled")

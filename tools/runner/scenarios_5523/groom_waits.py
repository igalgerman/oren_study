# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5617 (24 Dec): every groom run is skipped on purpose for a whole tight week: the watchdog's groom step raises no idle alarm; once the week is calm and
    no run ever finishes, it raises ONE."""
    global CLOCK, W, WORLD, os, threading
    import groom as G
    os.environ["HYGIENE_GROOM"] = "on"
    week = {"week_pct": 95.0, "week_projected": 130.0}
    G.IO.update({"week": lambda: week, "tokens_today": lambda now: 0, "cache": lambda: {}, "world": lambda: {}, "events": lambda: [], "gh": None,
                 "propose": lambda t: (False, "down", 0), "propose_retry": lambda t: (False, "down", 0), "tell": lambda t: None})
    idle = lambda: [t for r, s, t in WORLD.alarms if (r, s) == ("HYGIENE", "groom-idle")]
    def hours(n):
        for _ in range(n):
            CLOCK[0] += 3600; W.groom_tick()
            for t in threading.enumerate():
                if t is not threading.current_thread(): t.join(60)
    G.run = lambda *a, **k: dict.fromkeys(("scope", "proposed", "applied", "questions", "rejected", "shadow", "line"), 0)      # the job itself is stopped: no run ever records a finish
    hours(72); assert not idle(), f"an alarm while waiting on purpose: {idle()}"
    week.update(week_pct=40.0, week_projected=80.0)
    hours(25); assert not idle(), f"the 26 h did not start over when the wait ended: {idle()}"
    hours(3); assert len(idle()) == 1, f"a job that stopped must still alarm once: {idle()}"

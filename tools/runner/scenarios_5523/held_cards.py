# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5953 (25 Dec 04:07): three merge cards made by the WAITS-NO-CARD step were held for the 09:00 round, and the alarm still called them missing."""
    global CLOCK, Path, W, WORLD, alarm_keys, calendar, tempfile
    import owner_q as OQ, owner_auto, nocard_fix as NF
    OQ.AUTO_HOME = Path(tempfile.mkdtemp()); owner_auto.approve(home=OQ.AUTO_HOME, gate_open=True)
    CLOCK[0] = calendar.timegm((2026, 12, 25, 2, 7, 0))
    def card(n):      # as the code before 27 Dec left it: queued once, held for the round
        pend = OQ._state().get("pending", [])
        if not any(p["window"] == f"#{n}" for p in pend):
            OQ._save({**OQ._state(), "pending": pend + [{"window": f"#{n}", "question": f"QUESTION: merge OK for PR {n}?", "gates": [n], "held_until_round": True, "held_at": CLOCK[0]}]})
        return f"PR #{n}: merge-OK card asked"
    NF._real = lambda: dict(read=None, find_pr=lambda n: n, ask_pr=card, give_back=None, asked_about=None, answered=None)
    text = "WAITS-NO-CARD (board): 3 issue(s) wait for the owner but have no open question or merge card for 16 min: #5668, #5770, #5818. Action: create the card or correct the label/reason."
    W.names_alarm_send(text); W.join_bg()
    assert OQ.held_issues() == {5668, 5770, 5818} and not alarm_keys(), (OQ.held_issues(), WORLD.alarms)
    CLOCK[0] += 6 * 3600      # 10:07: the round never posted them
    W.names_alarm_send(text); W.join_bg()
    assert alarm_keys() == ["WAITS-NO-CARD board"], WORLD.alarms

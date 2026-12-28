# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, minutes, tick, ...).
def scenario():
    """#6449 (28 Dec): 0 ready tasks (all blocked), the manager silent: hours of standstill and no phone line. Now: exactly one."""
    global R, W, WORLD, os, tick
    import owner_push, progress_alarm as PA
    rung = []
    owner_push.ring = lambda text: rung.append(text) or 1
    W.importlib.reload = lambda m: m                       # the step reloads progress_alarm, which would drop the fake beat path
    PA.BEAT = os.path.join(str(R.RUNS), "manager-silent")    # the manager is silent: no file
    for i in WORLD.issues.values(): i["labels"] = ["blocked", "pack", "P1"]
    for _ in range(180):
        tick(); W.progress_alarm_tick()
    assert not WORLD.workers(), WORLD.workers()
    assert len(rung) == 1 and "אין אף משימה מוכנה" in rung[0], rung

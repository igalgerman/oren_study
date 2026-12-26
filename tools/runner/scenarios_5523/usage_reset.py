# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global CLOCK, WORLD, minutes, working
    WORLD.week = 99.5; WORLD.week_reset = CLOCK[0] + 1800
    minutes(10); assert not WORLD.workers(), "the week is used up: no start"
    CLOCK[0] = WORLD.week_reset + 60         # the reset passes; the reader still shows the old week's numbers
    WORLD.reader = False; minutes(3)
    WORLD.reader, WORLD.week, WORLD.five = True, 0.0, 0.0; WORLD.week_reset = CLOCK[0] + 7 * 86400
    minutes(10); working("after the weekly reset")

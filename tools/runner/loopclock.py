"""#2080: test helper. The watchdog loop tests end the loop with a fake sleep. Give the watchdog module its OWN `time`
(`W.time = Clock(sleep)`), never `time.sleep = ...`: that is the process-wide function, and subprocess polls with it
(boot_head's git call), so under load the fake fired inside git and ended the loop before its first tick."""
import time

class Clock:
    def __init__(self, sleep): self.sleep = sleep
    def __getattr__(self, k): return getattr(time, k)

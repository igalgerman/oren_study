"""#2080: test helper. The watchdog loop tests end the loop with a fake sleep. Give the watchdog module its OWN `time`
(`W.time = Clock(sleep)`), never `time.sleep = ...`: that is the process-wide function, and subprocess polls with it
(boot_head's git call), so under load the fake fired inside git and ended the loop before its first tick.
#5650: the fake is only for the thread that made the Clock (the one that runs the loop). The watchdog's other threads
(fast pass, pass lock) read the same `W.time`; they get the real sleep."""
import threading, time

class Clock:
    def __init__(self, sleep): self._fake, self._owner = sleep, threading.get_ident()
    def sleep(self, s): return (self._fake if threading.get_ident() == self._owner else time.sleep)(s)
    def __getattr__(self, k): return getattr(time, k)

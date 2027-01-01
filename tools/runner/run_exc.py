"""#6469: the runner's exception classes. A run in flight reloads runner.py (fresh(), the watchdog's reload_all) while it waits; a class defined there
would then be a NEW class that the run's older `except` misses. Here they are defined ONCE per process: a reload of this file keeps the same classes
(like the never-two guards, #345), so a changed class applies after a restart."""

if "Blocked" not in globals():
    class Refused(Exception):
        """#137: the cloud refused to start a session (CLI error, usage limit, no network): run locally or wait, never STUCK."""

    class Dead(Exception):
        """#841: the cloud session showed no sign of life for `minutes`: the caller puts the issue back in the queue."""
        def __init__(self, url, minutes): super().__init__(f"{url} silent {minutes} min"); self.url, self.minutes = url, minutes

    class Blocked(Exception):
        pass

    class Ended(Exception):
        """#234: the issue was closed or its lane PR merged elsewhere while the run waited: end as DONE, free the lane."""

    class EndedMerged(Ended):
        """#1841: the worker's DONE names a PR that is already MERGED for this issue (or the issue is closed): done, not 'no open PR'."""

    class MainRedWaiting(Blocked):
        """CI has an outside failure or its replacement run has yet to finish."""


    class TestsPending(Blocked):
        """#5544: the test checks of PR `pr` are still queued or running: a wait (tests_wait), never a block.
        #5019: tests_gate() (runner_gate.py) first waits again while its wait budget lasts."""
        def __init__(self, msg, pr=None):
            super().__init__(msg); self.pr = pr

    class Parked(Exception):
        """The issue waits for the owner (question unanswered for park_minutes): lane freed, windows stay open, the run exits cleanly."""

if "PrHeld" not in globals():      # its own guard: a process that loaded this file before #6838 gets the class at the next reload
    class PrHeld(Blocked):
        """#6838: PR `pr` carries the `blocked` label, a deliberate hold: a wait (pr_held_wait), never a block, a FIX or a merge."""
        def __init__(self, msg, pr):
            super().__init__(msg); self.pr = pr

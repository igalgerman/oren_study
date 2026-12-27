"""The cross-process lock file, split from runner.py (#5692: it may not grow, #5450). runner.py re-exports FileLock; starts.py uses it too, also in a
process that never loaded runner (then `runs` is given). Names the tests patch on runner are read from sys.modules["runner"] at call time."""
import os, sys, time as clock
from pathlib import Path

__all__ = ["FileLock"]
NEW_S = 5      # #5692: the lock file is made first and gets its pid a moment later: with no readable pid it counts as held for this long

def _name(name, module): return getattr(sys.modules.get("runner"), name, None) or module()

class FileLock:
    """Cross-process lock: lock file holding our pid (+ #181: a note and the time taken); stale (dead pid) locks are taken over.
    wait=0: give up at once; else look again every `every` seconds. Not reentrant."""
    def __init__(self, name, wait=0, note="", runs=None, every=20):
        self.dir = Path(runs or sys.modules["runner"].RUNS)
        self.path, self.wait, self.note, self.every = self.dir / f"{name}.lock", wait, note, every
    def info(self):
        """-> (pid, note, since) of the current holder, or None. Old files hold only a pid."""
        try:
            parts = self.path.read_text(encoding="utf-8").split("\n")
            pid = int(parts[0].strip())
        except (OSError, ValueError, IndexError):
            return None
        note = parts[1].strip() if len(parts) > 1 else ""
        try: since = float(parts[2])
        except (IndexError, ValueError):
            try: since = self.path.stat().st_mtime
            except OSError: since = clock.time()
        return pid, note, since
    def _state(self):
        """'free' (no lock file) | 'held' | 'stale' (dead pid, or no readable pid for NEW_S)."""
        i = self.info()
        if i: return "held" if _name("pid_alive", lambda: __import__("procs").alive)(i[0]) else "stale"
        try: return "held" if clock.time() - self.path.stat().st_mtime < NEW_S else "stale"
        except OSError: return "free"
    def held_by_other(self): return self._state() == "held"
    def __enter__(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()}\n{self.note}\n{clock.time():.0f}".encode()); os.close(fd)
                return self
            except FileExistsError:
                state = self._state()
                if state == "stale": self.path.unlink(missing_ok=True)
                if state != "held": continue      # 'free' = released just now: never unlink here, the file may be the next holder's (#5692)
                if not self.wait: raise sys.modules["runner"].Blocked("busy")
                gh = _name("ghcache", lambda: __import__("ghcache"))
                with gh.waiting(f"lock {self.path.stem}"): gh.sleep_while(self.held_by_other, self.every)   # #5638
    def __exit__(self, *a):
        """Remove the lock, only when it holds our own pid (#5692)."""
        for last in (False,) * 20 + (True,):
            if (self.info() or (None,))[0] != os.getpid(): return
            try: return self.path.unlink(missing_ok=True)
            except PermissionError:      # Windows: another process reads the file at this moment
                if last: raise
                clock.sleep(0.05)

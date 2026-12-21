"""#2802: under OREN_TEST=1 a test never reaches a real channel (hc, Slack, Console) or starts a detached process: the call raises.
A test that patched the stdlib function it goes through (subprocess.run / Popen, urlopen) has a fake and is not blocked. No imports of runner modules."""
import os, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

def _block(what): raise RuntimeError(f"BLOCKED (#2802): a test reached a real channel ({what}); pass a fake")
def _on(): return os.environ.get("OREN_TEST") == "1"

def popen(what):
    """A detached/real process start (subprocess.Popen not patched)."""
    if _on() and subprocess.Popen.__module__ == "subprocess": _block(what)

def run(what):
    """A real subprocess.run (hc)."""
    if _on() and getattr(subprocess.run, "__module__", "") == "subprocess": _block(what)

def http(what):
    """A real urlopen (Slack, Console)."""
    if _on() and urllib.request.urlopen.__module__ == "urllib.request": _block(what)

def active(argv0=None, env=None):
    """#3678: True in a test: OREN_TEST=1, or the running script is named test_*.py (a file run alone, with no helper or env var of its own)."""
    e = os.environ if env is None else env
    if e.get("OREN_TEST") == "1": return True
    a = sys.argv[0] if argv0 is None and sys.argv else (argv0 or "")
    return os.path.basename(str(a)).startswith("test_")

def gh_write(cmd, env=None):
    """#3678: a test never starts a REAL gh write (a comment, an issue, a label...): raises RuntimeError, so nothing can swallow it into a queued record.
    Not blocked: a gh read, a test that patched subprocess.run (a fake), a fake gh in the temp dir on PATH. Called before any process or token work."""
    if not cmd or os.path.basename(str(cmd[0])).lower() not in ("gh", "gh.exe") or not active(): return
    import ghcache                                   # lazy: testguard itself imports no runner module
    c = list(map(str, cmd)); c[0] = "gh"
    if not ghcache.is_write(c) or getattr(subprocess.run, "__module__", "") != "subprocess": return
    found = shutil.which("gh", path=(env if env is not None else os.environ).get("PATH", ""))
    try:
        if found and Path(tempfile.gettempdir()).resolve() in Path(found).resolve().parents: return
    except OSError: pass
    raise RuntimeError(f"BLOCKED (#3678): a test started a real gh write ({' '.join(map(str, cmd[1:4]))}); pass a fake gh (a function, a patched subprocess.run or a fake gh in a temp dir on PATH)")

def owner_reach(what):
    """#4343: a test never reaches the REAL owner channel (console card, phone push): raises unless the test passed its own fake."""
    if active() and getattr(subprocess.run, "__module__", "") == "subprocess" and urllib.request.urlopen.__module__ == "urllib.request": _block(what)   # a patched subprocess.run / urlopen is a fake, as in run() and http()

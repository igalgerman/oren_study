"""#2802: under OREN_TEST=1 a test never reaches a real channel (hc, Slack, Console) or starts a detached process: the call raises.
A test that patched the stdlib function it goes through (subprocess.run / Popen, urlopen) has a fake and is not blocked. No imports of runner modules."""
import os, subprocess, urllib.request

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

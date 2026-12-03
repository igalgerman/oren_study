"""#1111: ONE helper for every text-mode subprocess call in the tools (gh, git, powershell output has Hebrew in it).
On Windows `subprocess.run(..., text=True)` decodes with the console code page (cp1255) and crashes on UTF-8 bytes.
`run()` is subprocess.run with text=True, encoding='utf-8', errors='replace' as defaults; a caller may still override them.
CI: tools/test_utf8run.py fails on any text-mode subprocess call in tools/ that sets no encoding."""
import os, subprocess

def run(cmd, **kw):
    kw.pop("universal_newlines", None)
    kw["text"] = True
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    kw.setdefault("creationflags", 0x08000000 if os.name == "nt" else 0)   # #1890: no console flash in a tick
    return subprocess.run(cmd, **kw)

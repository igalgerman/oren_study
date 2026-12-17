"""#3379: one atomic write for the runner's state files: temp file in the same folder, then os.replace.
If the write or the rename fails the temp file is removed (and the error re-raised, so each caller keeps its own handling).
A start-up sweep (first write of a process into a folder) removes this file's own old temp files (> 1 hour).
Never prints or logs file content."""
import os, threading, time
from pathlib import Path

SWEEP_AGE = 3600
_swept = set()

def tmp_name(path):
    path = Path(path)
    return path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")

def _is_own_tmp(name, target, prefix=None, suffix=".tmp"):
    """Names this helper (and the older per-file spellings: `x.tmp`, `x.<pid>.tmp`, `<stem>.<pid>.tmp`) made for `target`."""
    if not name.endswith(suffix): return False
    if prefix: return name.startswith(prefix)
    t = Path(target)
    return name.startswith(t.name + ".") or name.startswith(t.stem + ".") or name.startswith("." + t.name + ".")

def sweep(path, max_age=SWEEP_AGE, now=None, prefix=None, suffix=".tmp"):
    """Remove the temp files of `path` older than max_age; returns how many. Never raises."""
    n = 0
    try:
        now = time.time() if now is None else now
        for f in Path(path).parent.iterdir():
            try:
                if _is_own_tmp(f.name, path, prefix, suffix) and f.is_file() and now - f.stat().st_mtime > max_age: f.unlink(); n += 1
            except OSError: pass
    except OSError: pass
    return n

def write_text(path, text, retries=0, newline=None, tmp=None, wait=0.2):
    """Atomic text write (utf-8). `retries`: extra os.replace tries on PermissionError (Windows reader holds the file, #726)."""
    path = Path(path)
    key = (str(path.parent), path.name)
    if key not in _swept: _swept.add(key); sweep(path)
    tmp = Path(tmp) if tmp else tmp_name(path)
    try:
        tmp.write_text(text, encoding="utf-8", **({"newline": newline} if newline else {}))
        for i in range(retries + 1):
            try: os.replace(tmp, path); return
            except PermissionError:
                if i == retries: raise
                time.sleep(wait)
    except BaseException:
        try: tmp.unlink()
        except OSError: pass
        raise

def replace_failed(tmp):
    try: os.unlink(tmp)
    except OSError: pass

def replace(tmp, dst):
    """For writers that build the temp file themselves: os.replace, removing the temp file if it fails."""
    try: os.replace(tmp, dst)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise

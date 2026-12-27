"""#3379: one atomic write for the runner's state files: temp file in the same folder, then os.replace.
If the write or the rename fails the temp file is removed (and the error re-raised, so each caller keeps its own handling).
A start-up sweep (first write of a process into a folder) removes this file's own old temp files (> 1 hour).
Never prints or logs file content."""
import os, threading, time
from pathlib import Path

SWEEP_AGE = 3600
_swept = set()
# #3613: how long os.replace waits out a Windows lock on the target (another writer, antivirus, sync): 10 tries, 0.2-1 s apart, about 7 s.
REPLACE_WAITS = (0.2, 0.4, 0.8) + (1.0,) * 6
TRIES = len(REPLACE_WAITS) + 1

def _replace_retry(tmp, dst, waits=REPLACE_WAITS, sleep=None):
    """os.replace (through Path.replace), retried on PermissionError once per wait; the last error is raised."""
    for w in waits:
        try: return Path(tmp).replace(dst)
        except PermissionError: (sleep or time.sleep)(w)
    Path(tmp).replace(dst)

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

def write_text(path, text, retries=None, newline=None, tmp=None, wait=0.2):
    """Atomic text write (utf-8). os.replace is retried on PermissionError (Windows lock, #726 #3613): by default REPLACE_WAITS;
    `retries`: instead that many extra tries, `wait` seconds apart."""
    path = Path(path)
    key = (str(path.parent), path.name)
    if key not in _swept: _swept.add(key); sweep(path)
    tmp = Path(tmp) if tmp else tmp_name(path)
    try:
        tmp.write_text(text, encoding="utf-8", **({"newline": newline} if newline else {}))
        _replace_retry(tmp, path, REPLACE_WAITS if retries is None else (wait,) * retries)
    except BaseException:
        try: tmp.unlink()
        except OSError: pass
        raise

def replace_failed(tmp):
    try: os.unlink(tmp)
    except OSError: pass

def replace(tmp, dst, sleep=None):
    """For writers that build the temp file themselves: the same retried os.replace, removing the temp file if it fails."""
    try: _replace_retry(tmp, dst, sleep=sleep)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise

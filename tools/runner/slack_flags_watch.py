"""#3368 watchdog side of the Slack bridge flags log (slack_flags.log, lines `<epoch> dropped <word>`): ONE alarm to the orchestrator
when a `*:failed` word repeats over a limit in an hour (again at most every 6 h per word), and a 1 MB size cap that keeps one old copy
and loses nothing written in the last 24 h. Plain functions, no Slack, no network; slack_bridge.py is untouched."""
import os, time
from pathlib import Path

LIMIT, WINDOW, REPEAT = 30, 3600, 6 * 3600     # more than 30 in one hour; one alarm per word per 6 h
MAX_BYTES, KEEP = 1_000_000, 24 * 3600         # rotate over 1 MB; the last 24 h always stay in the live file

def _parse(line):
    p = line.split(None, 2)
    if len(p) < 3 or p[1] != "dropped" or not p[0].isdigit(): return None
    return int(p[0]), p[2].split()[0]

def failed_counts(lines, now, window=WINDOW):
    """{flag word ending in ':failed': count in the last `window` s}"""
    out = {}
    for ln in lines:
        r = _parse(ln)
        if r and r[1].endswith(":failed") and now - window <= r[0] <= now + 60: out[r[1]] = out.get(r[1], 0) + 1
    return out

def alarms(path, now, state, send):
    """state: {word: last alarm epoch} (kept by the caller). send(text) -> the orchestrator, never the owner. Returns the words alarmed."""
    try: lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: return []
    sent = []
    for w, n in sorted(failed_counts(lines, now).items()):
        if n > LIMIT and now - state.get(w, 0) >= REPEAT:
            send(f"SLACK bridge flag `{w}` repeated {n} times in the last hour (slack_flags.log). The bridge keeps swallowing this error: find the cause (#3368).")
            state[w] = now; sent.append(w)
    return sent

def rotate(path, now, max_bytes=MAX_BYTES, keep=KEEP):
    """Over max_bytes: lines older than `keep` s go to <path>.1 (replacing the old copy), the rest stay live. True when rotated."""
    p = Path(path)
    try:
        if p.stat().st_size <= max_bytes: return False
        tmp = p.with_name(p.name + ".rot"); os.replace(p, tmp)      # the bridge's next append starts a fresh live file
    except OSError: return False
    try:
        old, new = [], []
        for ln in tmp.read_text(encoding="utf-8", errors="replace").splitlines(True):
            r = _parse(ln)
            (old if r and now - r[0] > keep else new).append(ln if ln.endswith("\n") else ln + "\n")
        with p.open("a", encoding="utf-8") as f: f.writelines(new)
        p.with_name(p.name + ".1").write_text("".join(old), encoding="utf-8")
    finally:
        tmp.unlink(missing_ok=True)   # #3379: the rotate file never stays behind
    return True

#!/usr/bin/env python3
"""#5286 Only the owner types into the inspector's chat window. Every other line sent to the inspector (roles, watchdog, Dot, bridge alarms) is queued here
instead (term_adapter.raw calls hold()), and the inspector reads it: `python3 tools/runner/inspector_queue.py wait` (run in the background; it returns when something
is queued, so the inspector wakes) or `... read` (now). Typed as before: the owner's own words ([owner>...]), slash commands, and everything until the inspector's
first wait/read (a session started before this change has no reader: nothing may be lost).
Files (local, never GitHub): .runs/inspector_queue.jsonl, inspector_queue.pos (read up to here), inspector_queue.reader (the reader exists), inspector_queue.alarmed."""
import json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import atomic_io as AW, msg

LOG, POS, READER, ALARMED = "inspector_queue.jsonl", "inspector_queue.pos", "inspector_queue.reader", "inspector_queue.alarmed"
STALE_S, WAIT_S, POLL_S = 30 * 60, 110 * 60, 5      # WAIT_S is under the 2 h limit of a background command

def _runs(runs=None): return msg._runs(runs)
def owners_words(text):
    import handoff
    t = str(text).lstrip()
    return bool(handoff.OWNER_RE.match(t)) and not handoff.ALARM_OWNER_RE.match(t)

def hold(to, text, runs=None, now=None):
    """-> True when the line was queued (do not type it). Any error -> False: typed is better than lost."""
    try:
        t = str(text); r = _runs(runs)
        if runs and Path(runs).resolve() == (HERE / ".runs").resolve(): r = _runs()      # a sender in a git worktree: the queue of the main checkout (msg.shared_runs, #4026)
        if to != "inspector" or t.startswith("/") or owners_words(t) or not (r / READER).exists(): return False
        with open(r / LOG, "a", encoding="utf-8", newline="\n") as f: f.write(json.dumps({"ts": time.time() if now is None else now, "text": t}) + "\n")
        return True
    except Exception: return False

def _unread(r):
    """-> (records, new read position). A half-written last line stays for the next read."""
    try: pos = int((r / POS).read_text(encoding="utf-8"))
    except (OSError, ValueError): pos = 0
    try: data = (r / LOG).read_bytes()
    except OSError: return [], 0
    if pos > len(data): pos = 0
    end = data.rfind(b"\n") + 1; out = []
    for line in data[pos:end].splitlines():
        try: out.append(json.loads(line))
        except ValueError: pass
    return out, max(pos, end)

def read(runs=None):
    r = _runs(runs); r.mkdir(parents=True, exist_ok=True); (r / READER).touch()
    recs, pos = _unread(r)
    try: AW.write_text(r / POS, str(pos))
    except OSError as e:      # #3613: a lock that outlasts the retries: hand the lines out anyway (they come again), the waiter lives on
        print(f"inspector_queue: read position not saved ({type(e).__name__}); these lines may come again", file=sys.stderr)
    return [x.get("text", "") for x in recs]

def wait(runs=None, timeout_s=WAIT_S, sleep=time.sleep, clock=time.time):
    end = clock() + timeout_s
    while True:
        got = read(runs)
        if got or clock() >= end: return got
        sleep(POLL_S)

def stale(runs=None, now=None):
    """True: a reader exists and the oldest queued line is unread for STALE_S, so nothing sent to the inspector reaches it. Never raises."""
    try:
        r = _runs(runs); recs, _ = _unread(r); now = time.time() if now is None else now
        return bool(recs) and (r / READER).exists() and now - recs[0].get("ts", now) >= STALE_S
    except Exception: return False

def tick(runs, alarm, now=None):
    """The watchdog's safety net: queued lines unread for STALE_S -> ONE alarm for the batch (again only after the queue was read). Never raises."""
    try:
        now = time.time() if now is None else now; r = _runs(runs)
        recs, _ = _unread(r)
        if not recs or now - recs[0].get("ts", now) < STALE_S: return False
        first = str(recs[0].get("ts"))
        try:
            if (r / ALARMED).read_text(encoding="utf-8") == first: return False
        except OSError: pass
        if alarm(f"the inspector has not read its queue: {len(recs)} messages, the oldest {int((now - recs[0]['ts']) // 60)} min. "
                 "Restart it: python3 tools/runner/recover.py refresh inspector") is False: return False
        AW.write_text(r / ALARMED, first); return True
    except Exception: return False

def main(argv):
    if argv not in (["wait"], ["read"]):
        print("usage: inspector_queue.py wait | read", file=sys.stderr); return 2
    got = wait() if argv == ["wait"] else read()
    print("\n\n".join(got) if got else "nothing queued")
    if argv == ["wait"]: print("\n(run `inspector_queue.py wait` in the background again)")
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""#5286 Only the owner types into the inspector's chat window. Every other line sent to the inspector (roles, watchdog, Dot, bridge alarms) is queued here
instead (term_adapter.raw calls hold()), and the inspector reads it: `python3 tools/runner/inspector_queue.py wait` (run in the background; it returns when something
is queued, so the inspector wakes) or `... read` (now). Typed as before: the owner's own words ([owner>...]), slash commands, and everything until the inspector's
first wait/read (a session started before this change has no reader: nothing may be lost).
#5705 Handing out and marking read are two steps: `wait` / `read` print the lines and the number to acknowledge them with (`wait --ack N`, `read --ack N` or `ack N`).
Not acknowledged = handed out again, so a session that dies with the batch loses nothing. `wait` stops without reading when its parent session is gone or a newer
`wait` took over. Once a day the watchdog's tick trims the log below the acknowledged position; positions count from the first line ever, the trimmed log
starts with {"base": N}.
Files (local, never GitHub): .runs/inspector_queue.jsonl, inspector_queue.pos (acknowledged up to here), inspector_queue.reader (the reader exists; holds the
current waiter), inspector_queue.alarmed, inspector_queue.trimmed (time of the last trim), inspector_queue.lock (append / acknowledge / trim)."""
import contextlib, json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import atomic_io as AW, msg, procs

try: import fcntl
except ImportError: fcntl = None            # Windows PC: msvcrt lock below

LOG, POS, READER, ALARMED = "inspector_queue.jsonl", "inspector_queue.pos", "inspector_queue.reader", "inspector_queue.alarmed"
TRIMMED, LOCK = "inspector_queue.trimmed", "inspector_queue.lock"
STALE_S, WAIT_S, POLL_S, TRIM_S = 30 * 60, 110 * 60, 5, 24 * 3600      # WAIT_S is under the 2 h limit of a background command

class Batch(list):
    """The lines handed out; .pos acknowledges them; .stopped: why a waiter gave up without reading ('' = it did not)."""
    def __init__(self, lines=(), pos=0, stopped=""):
        super().__init__(lines); self.pos, self.stopped = pos, stopped

@contextlib.contextmanager
def _locked(r):
    """One at a time: a trim rewrites the log, so no line may be appended (and no position saved) while it runs."""
    with open(r / LOCK, "a+b") as fh:
        if fcntl: fcntl.flock(fh, fcntl.LOCK_EX)
        else:
            import msvcrt
            while True:
                try: fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1); break
                except OSError: time.sleep(0.05)
        yield

def _runs(runs=None): return msg._runs(runs)
def owners_words(text):
    import handoff
    t = str(text).lstrip()
    return bool(handoff.OWNER_RE.match(t)) and not handoff.ALARM_OWNER_RE.match(t)

def _typed(r):
    """#6177: an inspector on Codex: nothing wakes it when a background wait ends, so its lines are typed."""
    import codex_role; return codex_role.on_codex("inspector", r)

def hold(to, text, runs=None, now=None):
    """-> True when the line was queued (do not type it). Any error -> False: typed is better than lost."""
    try:
        t = str(text); r = _runs(runs)
        if runs and Path(runs).resolve() == (HERE / ".runs").resolve(): r = _runs()      # a sender in a git worktree: the queue of the main checkout (msg.shared_runs, #4026)
        if to != "inspector" or t.startswith("/") or owners_words(t) or not (r / READER).exists() or _typed(r): return False
        with _locked(r):
            base, data = _load(r)
            if _pos(r) > base + len(data):      # repaired before the log grows past it and the lines below it count as read
                try: AW.write_text(r / POS, str(base))
                except OSError: pass
            with open(r / LOG, "a", encoding="utf-8", newline="\n") as f: f.write(json.dumps({"ts": time.time() if now is None else now, "text": t}) + "\n")
        return True
    except Exception: return False

def _load(r):
    """-> (base, lines): the log without its header; base = the position of its first byte."""
    try: data = (r / LOG).read_bytes()
    except OSError: return 0, b""
    if data.startswith(b'{"base":'):
        head, _, rest = data.partition(b"\n")
        try: return int(json.loads(head)["base"]), rest
        except (ValueError, KeyError, TypeError): pass
    return 0, data

def _pos(r):
    try: return int((r / POS).read_text(encoding="utf-8"))
    except (OSError, ValueError): return 0

def _done(r, base, data):
    """-> how many bytes of the log are acknowledged. A position past the end belongs to another log (a machine switch): nothing is."""
    n = _pos(r) - base
    return n if 0 <= n <= len(data) else 0

def _unread(r):
    """-> (records, position after them). A half-written last line stays for the next read."""
    base, data = _load(r); end = data.rfind(b"\n") + 1
    start = _done(r, base, data)
    out = []
    for line in data[start:end].splitlines():
        try: out.append(json.loads(line))
        except ValueError: pass
    return out, base + max(start, end)

def read(runs=None):
    """The unacknowledged lines. Moves nothing: ack(batch.pos) does."""
    r = _runs(runs); r.mkdir(parents=True, exist_ok=True); (r / READER).touch()
    recs, pos = _unread(r)
    return Batch([x.get("text", "") for x in recs], pos)

def ack(pos, runs=None):
    """The reader has the lines up to pos. Never moves back, never past the log."""
    r = _runs(runs); r.mkdir(parents=True, exist_ok=True)
    try:
        with _locked(r):
            base, data = _load(r)
            new = min(int(pos), base + data.rfind(b"\n") + 1)
            if new > base + _done(r, base, data): AW.write_text(r / POS, str(new))
    except OSError as e:      # #3613: a lock that outlasts the retries: the lines come again, the reader lives on
        print(f"inspector_queue: read position not saved ({type(e).__name__}); these lines may come again", file=sys.stderr)

def trim(runs=None, now=None):
    """Once a day: drop what is below the acknowledged position."""
    r = _runs(runs); now = time.time() if now is None else now
    try:
        if now - float((r / TRIMMED).read_text(encoding="utf-8")) < TRIM_S: return
    except (OSError, ValueError): pass
    if not (r / LOG).exists(): return
    with _locked(r):
        base, data = _load(r); cut = min(_done(r, base, data), data.rfind(b"\n") + 1)
        if cut > 0: AW.write_text(r / LOG, json.dumps({"base": base + cut}) + "\n" + data[cut:].decode("utf-8", "replace"), newline="\n")
    AW.write_text(r / TRIMMED, str(now))

def _ancestors():
    """-> a check: is any process above us (the session that started this waiter) gone? Only those running now are watched."""
    import qwin
    query = qwin._proc if os.name == "nt" else qwin._proc_linux
    def up(pid, ctime):
        i = query(pid)
        return bool(i) and i["ctime"] == ctime and (i["alive"] if os.name == "nt" else procs.alive(pid))
    seen = [(p, i["ctime"]) for p, i in qwin._chain_info()[1:] if p > 1 and up(p, i["ctime"])]
    return lambda: not all(up(p, c) for p, c in seen)

def wait(runs=None, timeout_s=WAIT_S, sleep=time.sleep, clock=time.time):
    r = _runs(runs); r.mkdir(parents=True, exist_ok=True)
    orphaned = _ancestors()      # first: a session that ends while we start must be noticed
    me = f"{os.getpid()} {time.time_ns()}"; AW.write_text(r / READER, me)      # the newest waiter is the reader
    end = clock() + timeout_s
    def gave_up():
        if orphaned(): return "the session that started this wait is gone"
        try: owner = (r / READER).read_text(encoding="utf-8")
        except OSError: owner = me      # unreadable for a moment (Windows lock): go on
        return "" if owner == me else "another reader took over"
    while True:
        why = gave_up()
        if why: return Batch(stopped=why)
        got = read(r)
        why = gave_up()      # #6721: asked again after the read: a line that arrived after the session ended must not go to this dead waiter
        if why: return Batch(stopped=why)
        if got or clock() >= end: return got
        sleep(POLL_S)

def stale(runs=None, now=None):
    """True: a reader exists and the oldest queued line is unread for STALE_S, so nothing sent to the inspector reaches it. Never raises."""
    try:
        r = _runs(runs); recs, _ = _unread(r); now = time.time() if now is None else now
        return bool(recs) and (r / READER).exists() and not _typed(r) and now - recs[0].get("ts", now) >= STALE_S
    except Exception: return False

def tick(runs, alarm, now=None):
    """The watchdog's safety net: queued lines unread for STALE_S -> ONE alarm for the batch (again only after the queue was read). Never raises."""
    try:
        now = time.time() if now is None else now; r = _runs(runs)
        try: trim(r, now)
        except OSError: pass      # the next tick tries again
        import inspector_off
        if inspector_off.on(): return False      # #6835: silent on purpose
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
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "ack" and len(rest) == 1 and rest[0].isdigit():
        ack(rest[0]); return 0
    if cmd not in ("wait", "read") or rest and not (len(rest) == 2 and rest[0] == "--ack" and rest[1].isdigit()):
        print("usage: inspector_queue.py wait [--ack N] | read [--ack N] | ack N", file=sys.stderr); return 2
    if rest: ack(rest[1])
    got = wait() if cmd == "wait" else read()
    if got.stopped:
        print(f"wait stopped, nothing read: {got.stopped}. Do not start it again for this one."); return 0
    print("\n\n".join(got) if got else "nothing queued")
    if got: print("\n(acknowledge these, or they come again: run `inspector_queue.py " + (f"wait --ack {got.pos}` in the background)" if cmd == "wait" else f"ack {got.pos}`)"))
    elif cmd == "wait": print("\n(run `inspector_queue.py wait` in the background again)")
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

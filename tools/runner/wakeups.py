"""#1751: count the orchestrator wake-ups that ended with nothing done, so usage fixes can be measured.
A wake-up = a message from another session or the watchdog (a user line that starts with `<hc from=`) in the orchestrator transcript.
It is EMPTY when the turn it started has no tool call at all (the model only answered and went back to sleep).
Local log (one line per empty wake-up): .runs/orch_empty_wakeups.log = `<epoch> <YYYY-MM-DD HH:MM>`; the daily usage line shows the last 24 h (usage_report.py).
Reads only structure (types, timestamps), never message text beyond the first 20 chars. Never raises."""
import json, os, time
from pathlib import Path
import handoff as H

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
LOG, STATE = "orch_empty_wakeups.log", "orch_wakeups.json"
DAY = 86400

def _is_wake(o):
    if o.get("type") != "user" or o.get("isMeta") or o.get("isSidechain"): return False
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): return False
        c = next((b.get("text") for b in c if isinstance(b, dict) and isinstance(b.get("text"), str)), "")
    return isinstance(c, str) and c.lstrip()[:20].startswith("<hc from=")

def _is_turn_start(o):
    """A wake-up or an owner message: both end the turn before them."""
    return _is_wake(o) or H._owner_line(o)

def _has_tool(o):
    c = (o.get("message") or {}).get("content")
    return o.get("type") == "assistant" and isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_use" for b in c)

def empty_wakeups(objs, after, idle):
    """pure: transcript objects (oldest first) -> epochs of the wake-ups after `after` whose turn is over (a later turn started, or `idle`) and had no tool call."""
    out, cur = [], None            # cur = [epoch, is_wake, tool_seen]
    def close():
        if cur and cur[1] and not cur[2] and cur[0] is not None and cur[0] > after: out.append(cur[0])
    for o in objs:
        if _is_turn_start(o):
            close(); cur = [H._epoch(o.get("timestamp")), _is_wake(o), False]
        elif cur is not None and _has_tool(o): cur[2] = True
    if idle: close()
    return out

def tick(path, idle, now=None, runs=None):
    """Watchdog hook: append the new empty wake-ups of the orchestrator transcript `path` to the log. -> how many were added (0 on any error)."""
    now, runs = now or time.time(), Path(runs or RUNS)
    try:
        sf = runs / STATE
        try: after = float(json.loads(sf.read_text(encoding="utf-8")).get("after", 0))
        except (OSError, ValueError, AttributeError): after = 0.0
        objs = H._tail(path)
        found = empty_wakeups(objs, after, idle)
        starts = [e for e in (H._epoch(o.get("timestamp")) for o in objs if _is_turn_start(o)) if e]
        runs.mkdir(parents=True, exist_ok=True)
        if found:
            with open(runs / LOG, "a", encoding="utf-8", newline="\n") as f:
                for e in found: f.write(f"{int(e)} {time.strftime('%Y-%m-%d %H:%M', time.localtime(e))}\n")
        # everything up to the newest closed turn is seen: with idle all turns are closed, else the last start is still open
        done = (max(starts) if idle else (sorted(starts)[-2] if len(starts) > 1 else after)) if starts else after
        sf.write_text(json.dumps({"after": max(after, done)}), encoding="utf-8")
        return len(found)
    except Exception: return 0

def count(now=None, hours=24, runs=None):
    """Empty wake-ups in the last `hours` h from the local log (0 when there is no log: nothing was counted)."""
    now, runs = now or time.time(), Path(runs or RUNS)
    n = 0
    try:
        for l in (runs / LOG).read_text(encoding="utf-8").splitlines():
            try:
                if now - hours * 3600 <= int(l.split()[0]) <= now: n += 1
            except (ValueError, IndexError): pass
    except OSError: pass
    return n

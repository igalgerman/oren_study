"""#3357 Notes to the inspector: tagged (`NEEDS OWNER:` / `NEEDS YOU:` / `OWNER REPORT:`) or untagged. Counts only, from the inspector's own transcript.
A note is a user message in the transcript whose head is `[from>inspector KIND id]` (tools/runner/msg.py); its text after the head decides:
tagged = starts with NEEDS OWNER:, NEEDS YOU: or OWNER REPORT: (a report the owner asked for, #5203). More than UNTAGGED_MAX untagged in a day -> ONE alarm to the orchestrator that day.
No text is stored or returned, only the two counts (play data and message text never leave the machine, #786).
Usage: python3 tools/runner/inspector_notes.py   (prints the nightly line)"""
import json, re, sys, time
from pathlib import Path

UNTAGGED_MAX = 5
HEAD = re.compile(r"^\s*\[[^\]>\s]+>inspector\s+[A-Z]+\s+[^\]]*\]\s*(.*)$", re.S)
TAG = re.compile(r"^\s*(?:NEEDS (?:OWNER|YOU)|OWNER REPORT):", re.I)

def _texts(content):
    if isinstance(content, str): return [content]
    if isinstance(content, list): return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return []

def count(jsonl, since=0):
    """-> (tagged, untagged) of the notes in a transcript text, only entries with a timestamp >= since (epoch s; no timestamp = counted)."""
    tagged = untagged = 0
    for line in (jsonl or "").splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if not isinstance(e, dict) or e.get("type") != "user": continue
        ts = e.get("timestamp")
        if since and isinstance(ts, str):
            try:
                import datetime as D; t = D.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
                if t < since: continue
            except ValueError: pass
        for txt in _texts((e.get("message") or {}).get("content")):
            m = HEAD.match(txt)
            if not m: continue
            if TAG.match(m.group(1)): tagged += 1
            else: untagged += 1
    return tagged, untagged

def line(tagged, untagged):
    return f"inspector notes: {tagged} tagged, {untagged} untagged"

def should_alarm(untagged, state, day):
    """True once per day when untagged > UNTAGGED_MAX; records the day in state (a dict)."""
    if untagged <= UNTAGGED_MAX or state.get("alarm_day") == day: return False
    state["alarm_day"] = day; return True

def alarm_text(untagged):
    return f"ALARM: {untagged} untagged notes reached the inspector today (max {UNTAGGED_MAX}); senders: tag NEEDS OWNER:/NEEDS YOU:, send status to the journal (#3357)."

def night(transcripts, now, state_path, send, day):
    """transcripts: list of jsonl texts (the inspector's sessions of the last day). -> the nightly line; sends ONE alarm via send(text) when due."""
    t = u = 0
    for x in transcripts:
        a, b = count(x, now - 86400); t += a; u += b
    try: st = json.loads(Path(state_path).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    if not isinstance(st, dict): st = {}
    if should_alarm(u, st, day):
        if send(alarm_text(u)) not in (0, None): st.pop("alarm_day", None)
        try: Path(state_path).parent.mkdir(parents=True, exist_ok=True); Path(state_path).write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass
    return line(t, u)

def night_now(now=None):
    """The real thing for nightly.py: reads the inspector transcripts of the last day (its folder = the main checkout's parent), sends to the orchestrator."""
    import runner as R, nightly
    now = time.time() if now is None else now
    mc = Path(R.CFG.get("main_checkout", str(R.ROOT)))
    d = Path.home() / ".claude" / "projects" / nightly.project_dir(mc.parent)
    # This folder may also hold other sessions' transcripts (any session started in that folder). The count stays right: only
    # messages whose head is `[from>inspector ...]` (HEAD above) are counted, and those reach only the inspector.
    texts = []
    try: texts = [p.read_text(encoding="utf-8", errors="replace") for p in d.glob("*.jsonl") if now - p.stat().st_mtime < 86400]
    except OSError: pass
    return night(texts, now, R.RUNS / "inspector_notes.json", lambda t: R.hc("send", "orchestrator", t, timeout=30)[0], time.strftime("%Y-%m-%d", time.localtime(now)))

if __name__ == "__main__": print(night_now()); sys.exit(0)

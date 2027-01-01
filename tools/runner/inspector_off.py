#!/usr/bin/env python3
"""#6835 A trial without the inspector, behind one setting: `inspector_off = true` (config.toml, off by default; config.local.toml wins).
While it is on, every message for the inspector goes to the orchestrator. Two places ask here: msg.send, so that the open ask names the role that answers,
and the terminal seam term_adapter.raw, which every other sender passes (alerts, watchdog, Slack, console, Dot).
- The head becomes `[from>orchestrator ...]`; a note at the END says who it was for and whether the owner is needed. At the end, because the text's first words
  are read by other rules (NEEDS OWNER, the owner's own words, automatic alarms).
- No loop: what the orchestrator sends to the inspector, and the inspector's copy of an orchestrator alarm, are kept in the log and wake nobody.
- The watchdog neither starts, refreshes nor calls a silent inspector stuck (away()).
- Each such message is also kept in .runs/inspector_off.jsonl (local, never GitHub): `python3 tools/runner/inspector_off.py list`.
Way back: set it to false. The next message goes to the inspector, and the watchdog starts its window within a few minutes if it is closed."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))

LOG = "inspector_off.jsonl"
COPY = "[copy of an orchestrator alarm, not your task]"      # alerts.COPY_NOTE
HEAD = re.compile(r"\s*\[([^\]>]+)>inspector([^\]]*)\] ?")
OWNER_NEED = re.compile(r"\W*(\d{4}-\d\d-\d\d \d\d:\d\d IL\W*)?(NEEDS OWNER|NEEDS YOU|P0)\b", re.I)      # msg.INSPECTOR_OK, also after the time of alerts.stamped

def on():
    """Read fresh from the main checkout's settings (a worker's git worktree has no config.local.toml). Any error = off, as before this change."""
    try:
        import localcfg, msg
        return localcfg.load(msg.shared_runs(HERE).parent).get("inspector_off") is True
    except Exception: return False

def away():
    """The control roles that are silent on purpose: the watchdog leaves them alone."""
    return ("inspector",) if on() else ()

def note(frm, body):
    if frm == "owner": what = " These are the owner's own words: you answer him."
    elif OWNER_NEED.match(body): what = " THIS NEEDS THE OWNER: put his card up now, as the inspector would (the command: ORCHESTRATOR.md, 'Owner questions')."
    else: what = ""
    return f"\n(For the inspector, who is off (#6835): you act for it.{what})"

def keep(text, sent, runs=None, now=None):
    """One line in the log. Never raises."""
    try:
        import msg
        p = msg._runs(runs) / LOG; p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f: f.write(json.dumps({"ts": time.time() if now is None else now, "sent": bool(sent), "text": str(text)}, ensure_ascii=False) + "\n")
    except Exception: pass

def route(to, text, runs=None):
    """-> (to, text) to send, or None: kept, nobody is woken. text carries its [from>to] head (handoff.factory_text). Everything not for the inspector passes unchanged."""
    t = str(text)
    if to != "inspector" or t.startswith("/") or not on(): return to, text
    m = HEAD.match(t); frm, rest, body = (m[1], m[2], t[m.end():]) if m else ("factory", "", t)
    sent = frm != "orchestrator" and COPY not in t
    keep(t, sent, runs)
    return ("orchestrator", f"[{frm}>orchestrator{rest}] {body}{note(frm, body)}") if sent else None

def main(argv):
    if argv != ["list"]: print("usage: inspector_off.py list", file=sys.stderr); return 2
    import msg
    try: rows = [json.loads(l) for l in (msg._runs() / LOG).read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError: rows = []
    for r in rows: print(f"{time.strftime('%m-%d %H:%M', time.localtime(r['ts']))} {'to the orchestrator' if r['sent'] else 'kept only'}: {r['text']}")
    print(f"{len(rows)} messages for the inspector while it was off; the setting is {'on' if on() else 'off'}"); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

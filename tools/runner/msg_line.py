#!/usr/bin/env python3
"""#3347 (part of #3316, epic #3309) The nightly MSG line: messages sent in 24 h by kind, replies missing, raw `hc send` calls, and a 7-day check.
COUNTS ONLY, never a message text, a name or an id: sent = journal events `messages/msg_sent` (msg.py, ids and kinds only); missing = open ASK/TASK in msg_open.json older than 1 h
that wait on no owner and are alarmed (msg.tick sets done_at on alarm) or not done; raw = count_raw_hc_send.py (#3345) over the transcripts, `?` when the transcripts are not readable here (unknown, never 0).
7-DAY CHECK: one row a day in `<runs>/msg_line.json` (the same day twice = one row). After 7 rows the line says `7d ready top=<cause> N` (cause = raw | missing | none):
then the orchestrator files that cause as ONE issue (duplicate check first) or closes #3347 with "none"."""
import json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
STATE = "msg_line.json"; MISSING_AFTER = 3600; DAYS = 7

def _runs(runs=None):
    if runs: return Path(runs)
    import factory_journal as J; return J.runs_dir()

def raw_now(now=None):
    """-> raw `hc send` calls in the last 24 h of transcripts, or None when they cannot be read here."""
    try:
        import count_raw_hc_send as C
        root = Path(os.environ.get("CLAUDE_PROJECTS") or Path.home() / ".claude" / "projects")
        return C.count(root, now=now)["raw"] if root.is_dir() else None
    except Exception: return None

def day(runs, now, raw=None):
    import factory_journal as J
    sent = {}
    for e in J.read(since=now - 86400, until=now + 1, source="messages", event="msg_sent", runs=runs):
        k = str((e.get("detail") or {}).get("kind") or "?"); sent[k] = sent.get(k, 0) + 1
    try: o = json.loads((Path(runs) / "msg_open.json").read_text(encoding="utf-8")).get("open") or {}
    except (OSError, ValueError, AttributeError): o = {}
    missing = sum(1 for a in o.values() if isinstance(a, dict) and not a.get("waits_owner") and not a.get("origin") and (a.get("alarmed") or not a.get("done_at")) and now - a.get("at", now) >= MISSING_AFTER)
    return {"sent": sent, "missing": missing, "raw": raw}

def _rows(runs, now, d):
    p = Path(runs) / STATE
    try: rows = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): rows = {}
    if not isinstance(rows, dict): rows = {}
    k = str(int(now // 86400)); old = rows.get(k) or {}
    rows[k] = {"sent": sum(d["sent"].values()), "missing": d["missing"], "raw": d["raw"] if d["raw"] is not None else old.get("raw")}
    rows = dict(sorted(rows.items(), key=lambda kv: int(kv[0]))[-DAYS:])
    try:
        import atomic_io as AW; p.parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, json.dumps(rows))
    except Exception: pass
    return rows

def night_line(runs=None, now=None, raw="auto"):
    now = time.time() if now is None else now
    try:
        runs = _runs(runs); d = day(runs, now, raw_now(now) if raw == "auto" else raw)
        sent = ", ".join(f"{k} {n}" for k, n in sorted(d["sent"].items())) or "none"
        line = f"MSG (24 h): sent {sent}; replies missing {d['missing']}; raw sends {'?' if d['raw'] is None else d['raw']}"
        rows = _rows(runs, now, d)
        if len(rows) < DAYS: return line + f"; 7d collecting {len(rows)}/{DAYS}"
        tot = {"raw": sum(r.get("raw") or 0 for r in rows.values()), "missing": sum(r.get("missing") or 0 for r in rows.values())}
        top = max(tot, key=tot.get)
        return line + (f"; 7d ready top={top} {tot[top]}" if tot[top] else "; 7d ready top=none")
    except Exception as e: return f"MSG: unavailable ({e!r})"

if __name__ == "__main__":
    if sys.argv[1:]: print("usage: msg_line.py (no arguments)", file=sys.stderr); sys.exit(2)
    print(night_line())

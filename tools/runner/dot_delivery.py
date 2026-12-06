"""#2626 the inspector -> dot link keeps a delivery log: every post is read back and marked FOUND (delivered) or FAILED. COUNTS AND IDS ONLY, never the text.
Log: <runs>/slack_delivery.jsonl, one line per post: {at, id, status: FOUND|NOT VERIFIED|FAILED, tries}. `rate_line()` is the daily-report line."""
import json, os, time
from pathlib import Path

RETRY_S, ALARM_S = 120, 600      # an unverified post is posted once more after RETRY_S; still unverified = alarm (never later than ALARM_S)
def LOG():
    return Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs") / "slack_delivery.jsonl"

def log(rid, status, tries, now=None):
    try:
        p = LOG(); p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f: f.write(json.dumps({"at": int(now or time.time()), "id": rid, "status": status, "tries": tries}) + "\n")
    except OSError: pass

def rate_line(now=None, window_s=86400):
    """-> 'Dot link delivery: 9 of 10 posts read back (90%), 1 failed' for the last day ('' when nothing was posted). Last line per id counts."""
    now = now or time.time(); last = {}
    try: rows = LOG().read_text(encoding="utf-8").splitlines()
    except OSError: return ""
    for l in rows:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and now - r.get("at", 0) <= window_s: last[r.get("id")] = r.get("status")
    n = len(last); ok = sum(s == "FOUND" for s in last.values())
    if not n: return ""
    return f"Dot link delivery: {ok} of {n} posts read back ({round(100 * ok / n)}%), {sum(s == 'FAILED' for s in last.values())} failed"

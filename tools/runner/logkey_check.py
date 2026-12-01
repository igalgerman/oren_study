#!/usr/bin/env python3
"""#1567 start check for cloud sessions (inbox, ask, workers): does the cloud proxy add the read-only log key?
  python3 tools/runner/logkey_check.py          # GET /api/log/summary?days=1 with NO key header; the proxy adds it
200 = key present, prints 'log key ok', rc 0. 401 = prints 'cloud log key missing', rc 1, and asks the owner (Hebrew, exact steps)
at most once per 24 h through owner_q (never more often). Other errors (offline, 5xx) are not a missing key: rc 0, one note.
The key itself is never read, printed or posted."""
import json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev")
URL = SITE + "/api/log/summary?days=1"
DAY_S = 24 * 3600
MSG = "cloud log key missing"
QUESTION = ("QUESTION: סשנים בענן לא יכולים לקרוא את יומן המשחק (המפתח חסר). "
            "ב-claude.ai/code ← Settings ← Environments ← הסביבה של ה-runner ← Network secrets ← להוסיף סוד: "
            "host = oren-game.pages.dev, header = x-admin-key, הערך = LOG_READ_KEY (מפתח הקריאה בלבד, לא DIAG_KEY). "
            "אחרי השמירה הבדיקה עוברת מעצמה.")


def status(get=None):
    """HTTP status of the summary request without a key header."""
    if get: return get(URL)
    req = urllib.request.Request(URL, headers={"user-agent": "oren-logkey-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except OSError: return 0


def run(get=None, ask=None, state=None, now=None):
    """-> (rc, line). Asks the owner at most once per 24 h while the key is missing."""
    code = status(get)
    if code == 200: return 0, "log key ok"
    if code != 401: return 0, f"log key not checked (status {code})"
    now = time.time() if now is None else now
    sp = Path(state) if state else None
    if sp is None:
        import runner as R; sp = R.RUNS / "logkey_check.json"
    try: last = json.loads(sp.read_text()).get("asked", 0)
    except (OSError, ValueError): last = 0
    if now - last >= DAY_S:
        if ask is None:
            import owner_q; ask = lambda q: owner_q.post("#1567", q)
        ask(QUESTION)
        sp.parent.mkdir(parents=True, exist_ok=True); sp.write_text(json.dumps({"asked": now}))
    return 1, MSG


if __name__ == "__main__":
    rc, line = run(); print(line); sys.exit(rc)

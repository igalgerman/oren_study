#!/usr/bin/env python3
"""#1567 start check for cloud sessions (inbox, ask, workers): does the cloud proxy add the read-only log key?
  python3 tools/runner/logkey_check.py          # GET /api/log/summary?days=1 with NO key header; the proxy adds it
200 = key present, prints 'log key ok', rc 0. 401 = prints 'cloud log key missing', rc 1, and asks the owner (Hebrew, exact steps)
at most once per 24 h through owner_q (never more often); each day's question carries the Israel date, so owner_q (which never
re-posts an identical question) posts a fresh reminder. While the key is missing #1567 is kept open with `ready-for-human`; on 200 it is
closed ('log key ok'). Other errors (offline, 5xx) are not a missing key: rc 0, one note.
The key itself is never read, printed or posted."""
import json, os, sys, time, urllib.error, urllib.request
from pathlib import Path
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
SITE = os.environ.get("OREN_SITE", "https://oren-game.pages.dev")
URL = SITE + "/api/log/summary?days=1"
DAY_S = 24 * 3600
MSG = "cloud log key missing"
ISSUE = "1567"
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


def question(now=None):
    """The ask text of one day: the Israel date makes it a new question for owner_q's duplicate check (the daily reminder)."""
    import israel_time
    return QUESTION + f" (תזכורת {israel_time.fmt(now)[:10]})"


def _plain_gh(*args):
    """#1625: gh with the plain login (no GitHub App token, no runner import) in the INFRA repo. -> (rc, out)"""
    import subprocess, repos, scrub
    try:
        cmd, _ = scrub.scrub_cmd(["gh", *args, "--repo", repos.INFRA])       # #783: the privacy scrub also covers this path
        p = utf8run.run(cmd, capture_output=True, timeout=60)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError) as e: return 1, str(e)


def _gh(gh=None, plain=None, notes=None):
    """#1625: the gh the issue part uses. In a cloud session the App JWT path (runner -> ghauth) can crash: the `cryptography` module fails to
    load and its panic is a BaseException. Then the call is made once with the plain gh login (`plain`), and the line says so (`notes`).
    A real stop (Ctrl-C, SystemExit) is never swallowed."""
    notes = [] if notes is None else notes
    def call(*a, **kw):
        try:
            if gh: return gh(*a, **kw)
            import runner as R; return R.gh(*a, **kw)
        except (KeyboardInterrupt, SystemExit): raise
        except BaseException:
            pass
        rc, out = (plain or _plain_gh)(*a)
        notes[:] = ["skipped, no working gh login"] if rc else ["plain gh login"]
        return rc, out
    call.notes = notes
    return call


def issue_state(gh):
    """-> (state, labels) of #1567, or (None, []) when gh failed."""
    try:
        rc, out = gh("issue", "view", ISSUE, "--json", "state,labels")
        d = json.loads(out); return d["state"], [l["name"] for l in d["labels"]]
    except Exception: return None, []


def keep_open(gh):
    """401: #1567 is open and `ready-for-human` (the merge of its PR closes it while the key is still missing)."""
    state, labels = issue_state(gh)
    if state == "CLOSED":
        gh("issue", "reopen", ISSUE)
        import stats; stats.mark_reopen(ISSUE)      # #4213: kept open on purpose, not a regression for health Q5
    if state and "ready-for-human" not in labels: gh("issue", "edit", ISSUE, "--add-label", "ready-for-human")


def close_if_done(gh):
    """200: close #1567 when it is still open with `ready-for-human`."""
    state, labels = issue_state(gh)
    if state == "OPEN" and "ready-for-human" in labels:
        gh("issue", "edit", ISSUE, "--remove-label", "ready-for-human")
        gh("issue", "close", ISSUE, "--comment", "log key ok")


def last_asked(sp):
    """#2566: when the owner was last asked (state file .runs/logkey_check.json); 0 when unknown."""
    try: return json.loads(Path(sp).read_text()).get("asked", 0)
    except (OSError, ValueError): return 0

def run(get=None, ask=None, state=None, now=None, gh=None, plain=None):
    """-> (rc, line). Asks the owner at most once per 24 h while the key is missing."""
    code = status(get)
    g = _gh(gh, plain)
    if code == 200:
        if gh or not os.environ.get("OREN_TEST"): close_if_done(g)
        return 0, "log key ok" + (f" (issue update: {g.notes[0]})" if g.notes else "")
    if code != 401: return 0, f"log key not checked (status {code})"
    now = time.time() if now is None else now
    sp = Path(state) if state else None
    if sp is None:
        import runner as R; sp = R.RUNS / "logkey_check.json"
    last = last_asked(sp)
    if now - last >= DAY_S:
        if gh or not os.environ.get("OREN_TEST"): keep_open(g)
        if ask is None:
            import owner_q; ask = lambda q: owner_q.post("#" + ISSUE, q, why="מפתח הקריאה של יומן המשחק דורש בדיקה שרק החשבון שלך יכול לעשות", keep="secret", card=owner_q.worker_card("#" + ISSUE))   # #3399, #3737
        ask(question(now))
        sp.parent.mkdir(parents=True, exist_ok=True); sp.write_text(json.dumps({"asked": now}))
    return 1, MSG


if __name__ == "__main__":
    rc, line = run(); print(line); sys.exit(rc)

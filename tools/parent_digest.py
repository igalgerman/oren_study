#!/usr/bin/env python3
"""#684 daily message to the parent's phone: three short Hebrew lines after a play day.

  python3 tools/parent_digest.py day 2026-11-27     # send the day's message (once; nothing on a day without play)

Delivery (#896: Telegram is removed): the three lines are written to the private data folder (~/.oren/digest/<day>.txt, outside the
repo) and printed; no message channel carries the kid's play. Which channel (if any) takes them next is the owner's decision.
Built from the play log by fixed rules (no paid API, no model). The log is read with tools/playlog.py (own site API).
Only the three lines: counts and mission ids, no raw events, no kid answers, no names. Kept once per day
(marker ~/.oren/digest/<day>.sent). Hebrew for the parent, so no nikud.
"""
# Play data never goes to GitHub (#786): this digest stays in the private data folder, never in an issue, PR or file in the repo.
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import job_reason
import playlog as PL

HOME = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")


def digest(ev):
    """Pure: events of one day -> three Hebrew lines, or None when there was no play (no mission started, no question)."""
    if not any(e.get("k") in ("mis", "mdone", "q") for e in ev): return None
    stats = {}                                           # mission -> [done, skip, left, tapped]
    for e in ev:
        if e.get("k") == "mleft" and str(e.get("m", "")).startswith("arc-"): continue   # #3122 an arcade round left early is not a stuck mission
        k = {"mdone": 0, "mskip": 1, "mleft": 2, "mis": 3}.get(e.get("k"))
        if k is not None: stats.setdefault(e.get("m", "?"), [0, 0, 0, 0])[k] += 1
    right = sum(1 for e in ev if e.get("k") == "ans" and e.get("ok"))
    wrong = sum(1 for e in ev if e.get("k") == "ans" and not e.get("ok"))
    # loved: finished most often, ties by starts; stuck: skipped/left most often, then wrong answers
    loved = max(((m, s) for m, s in stats.items() if s[0]), key=lambda x: (x[1][0], x[1][3], x[0]), default=None)
    stuck = max(((m, s) for m, s in stats.items() if s[1] + s[2]), key=lambda x: (x[1][1] + x[1][2], x[0]), default=None)
    l1 = f"אהב היום: {loved[0]} (הושלם {loved[1][0]} פעמים)" if loved else f"היום שיחק {len(stats)} משימות"
    if stuck: l2 = f"נתקע ב: {stuck[0]} (דילג או עזב {stuck[1][1] + stuck[1][2]} פעמים)"
    elif wrong: l2 = f"נתקע בשאלות: {wrong} תשובות שגויות מתוך {right + wrong}"
    else: l2 = "לא נתקע היום"
    pick = (loved or stuck or (next(iter(stats), "?"), None))[0]
    l3 = f"שאלה לשאול אותו: ספר לי איך שיחקת ב{pick}?" if not stuck else f"שאלה לשאול אותו: מה היה קשה ב{stuck[0]}?"
    return [l1, l2, l3]


FAILED = ("no key", "read failed", "delivery failed")


def marker(day): return HOME / "digest" / f"{day}.sent"


def keep(day, text):
    """The default delivery: the message in the private data folder + stdout. -> 1 when written, 0 when not."""
    try:
        out = HOME / "digest" / f"{day}.txt"; out.parent.mkdir(parents=True, exist_ok=True); out.write_text(text + "\n", encoding="utf-8")
    except OSError: return 0
    print(text); return 1


def run(day, get=None, send=None):
    """-> 'sent' | 'no-play' | 'already', or what failed: one of FAILED. The marker is written only after the delivery took the message."""
    send = send or (lambda t: keep(day, t))
    if marker(day).exists(): return "already"
    if get is None:
        key = PL.day_read_key()
        if not key: return "no key"
        get = PL.http_get(key, "digest")
    try: ev = PL.fetch_day(get, day)[1]   # #5092 through the private copy of the day
    except (OSError, ValueError, RuntimeError): return "read failed"
    skip = PL.automated(ev) | PL.adults(ev)                              # #1455 tour/preview/test sessions (and #3388 adult try-outs) never reach the parent's message
    ev = [e for e in ev if e.get("sid", "?") not in skip]
    lines = digest(ev)
    if lines is None: return "no-play"
    if not send("\n".join(lines)): return "delivery failed"
    marker(day).parent.mkdir(parents=True, exist_ok=True); marker(day).write_text("1")
    return "sent"


def main(argv):
    if len(argv) == 2 and argv[0] == "day":
        r = run(argv[1]); print(r)
        if r not in FAILED: return 0
        job_reason.say(r); return 1
    print("usage: parent_digest.py day YYYY-MM-DD"); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

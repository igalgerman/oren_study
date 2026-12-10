#!/usr/bin/env python3
"""#3390 seen-in-play list (docs/agents/seen-in-play.md): kid-facing game changes that still need a check in real play. ZERO tokens.
The list holds neutral lines about the game only (issue number, a question "does X work as intended?", a status, the day it was added): never play data.
It reads the list and ONE date from the private presence file (HOME/game_health/presence.json: last_real_day). It never writes GitHub or the repo.

  python3 tools/seen_in_play.py          prints the waiting lines and the idle count (the play review reads this)

parse(text) -> rows [{issue, question, status, since, follow}]; problems(text) -> what breaks the neutral-list rule (CI: tools/test_seen_in_play.py);
idle_count(rows, last_real_day, today) -> how many lines have waited MORE than IDLE_DAYS with no real play in the last IDLE_DAYS days;
idle_line(n) -> the ONE Hebrew line for the weekly owner round (tools/runner/owner_todo.py weekly_text, once per week by that round's own gate)."""
import json, os, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "docs" / "agents" / "seen-in-play.md"
STATUSES = ("waiting", "seen fine", "follow-up filed")
IDLE_DAYS = 7
ROW = re.compile(r"^\|\s*#(\d+)\s*\|\s*(.+?)\s*\|\s*(waiting|seen fine|follow-up filed(?: #\d+)?)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*$")
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()

def parse(text):
    rows = []
    for line in text.splitlines():
        m = ROW.match(line.strip())
        if m: rows.append({"issue": int(m[1]), "question": m[2], "status": m[3].split(" #")[0], "since": m[4], "follow": m[3]})
    return rows

def problems(text):
    """-> list of strings. Every table row must parse, ask a question about the game, and carry no digit (a number, a time or a count from play cannot ride along);
    the only digits allowed are the issue number and the date columns, which the row pattern already holds apart."""
    bad = []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s.startswith("| #"): continue
        m = ROW.match(s)
        if not m: bad.append(f"line {n}: not a row of the list (issue, question, status, date)"); continue
        q = m[2]
        if not q.endswith("?"): bad.append(f"line {n}: the check is not a question")
        if re.search(r"\d", q): bad.append(f"line {n}: a digit in the question (a number must not ride along)")
        if re.search(r"\b(minutes?|seconds?|per day|times|answered|answers?|said|typed|wrote|score)\b", q, re.I): bad.append(f"line {n}: the question describes play, not the game")
    return bad

def waiting(rows): return [r for r in rows if r["status"] == "waiting"]

def _ord(day): return int(time.mktime(time.strptime(day, "%Y-%m-%d")) // 86400)

def idle_count(rows, last_real_day, today):
    """Waiting lines older than IDLE_DAYS, when there was no real play day in the last IDLE_DAYS days (or ever). Else 0: play is there, the review is the action."""
    if last_real_day and _ord(today) - _ord(last_real_day) <= IDLE_DAYS: return 0
    return sum(1 for r in waiting(rows) if _ord(today) - _ord(r["since"]) > IDLE_DAYS)

def idle_line(n):
    if n <= 0: return ""
    return "👁 שינוי אחד עדיין לא נראה במשחק" if n == 1 else f"👁 {n} שינויים עדיין לא נראו במשחק"

def last_real_day(home=None):
    try: d = json.loads((Path(home or HOME) / "game_health" / "presence.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    v = d.get("last_real_day") if isinstance(d, dict) else None
    return v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None

def weekly_line(now=None, home=None, path=None):
    """The idle alarm's line for the weekly owner round ('' when nothing is idle). Pure reads."""
    now = time.time() if now is None else now
    try: rows = parse(Path(path or LIST).read_text(encoding="utf-8"))
    except OSError: return ""
    return idle_line(idle_count(rows, last_real_day(home), time.strftime("%Y-%m-%d", time.localtime(now))))

def main(argv):
    try: rows = parse(LIST.read_text(encoding="utf-8"))
    except OSError: print("seen-in-play: list missing"); return 1
    w = waiting(rows)
    for r in w: print(f"#{r['issue']} (since {r['since']}): {r['question']}")
    print(f"seen-in-play: {len(w)} waiting of {len(rows)}")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

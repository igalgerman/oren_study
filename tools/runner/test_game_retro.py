#!/usr/bin/env python3
"""#2108: the nightly game retro. Static + pure, no network, no play data.
Proofs: the prompt section in docs/agents/cloud-tasks.md, the neutral-text check (kid-name guard + no play data), the 7-recommendation cap,
the answer-line check, the idle alarm (24 h after the last retro), the watchdog step.
Run: python3 tools/runner/test_game_retro.py"""
import os
os.environ["OREN_TEST"] = "1"
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import game_retro as G, israel_time as IT, name_guard as NG

def il(y, mo, d, h, mi=0):
    from datetime import datetime, timezone
    guess = datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp() - 2 * 3600
    return guess - (IT.offset_hours(guess) - 2) * 3600

# ---- the prompt section: schedule, privacy, loop ----
text = (ROOT / "docs" / "agents" / "cloud-tasks.md").read_text(encoding="utf-8")
m = re.search(r"^## Game retro.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
assert m, "cloud-tasks.md has no section 'Game retro'"
sec = m.group(1).lower()
for must in ("nightly game retro", "23:30", "game retro <date>", "at most 7", "answer", "play-review", "opus", "stop at once", "not on main",
             "private", "never the kid", "counts", "24 h", "no game retro"):
    assert must in sec, f"prompt lacks: {must}"
print("ok prompt section + scheduled task named")

# ---- the retro issue body: parse, cap, answers ----
def body(n, answered):
    out = ["Game retro (cloud scheduled task, #2108)."]
    for i in range(n):
        a = f" | ANSWER: #{100 + i}" if i < answered else ""
        out.append(f"GAME-RETRO: make mission {i} easier | EVIDENCE: #{200 + i}{a}")
    return "\n".join(out)
recs = G.parse_recs(body(7, 5))
assert len(recs) == 7 and sum(1 for r in recs if r["answer"]) == 5
missing = G.unanswered(body(7, 5))
assert [r["n"] for r in missing] == [6, 7], missing           # fails with the 2 missing ones
assert G.unanswered(body(7, 7)) == []
assert G.unanswered("GAME-RETRO: x | EVIDENCE: #1 | ANSWER: declined: duplicate") == []
assert G.unanswered("GAME-RETRO: x | EVIDENCE: #1 | ANSWER: ") != []
assert G.over_cap(body(8, 8)) and not G.over_cap(body(7, 0))
print("ok recommendations, cap 7, answer lines")

# ---- neutral text: kid-name guard + no play data ----
assert G.neutral_problems(body(3, 3), ([], [])) == []
bad = "GAME-RETRO: Dummy had 12 minutes on Tuesday | EVIDENCE: #3"
assert G.neutral_problems(bad, (["xx"], ["Dummy"]))             # the name guard
assert G.neutral_problems("GAME-RETRO: 45% quit at screen 3 | EVIDENCE: #3", ([], []))   # a percentage
assert G.neutral_problems("GAME-RETRO: 12 minutes per day | EVIDENCE: #3", ([], []))     # minutes
assert G.neutral_problems("GAME-RETRO: he said \"בננה\" | EVIDENCE: #3", ([], []))        # a quoted word
assert G.neutral_problems("GAME-RETRO: 3 sessions stalled | EVIDENCE: #3", ([], [])) == []   # counts are fine
# the guard really uses the real forms when configured (dummy env name)
forms = NG.known_forms(env={"KID_NAME": '{"he": "דמי", "en": "Dummy"}'})
assert G.neutral_problems("GAME-RETRO: Dummy is stuck | EVIDENCE: #3", forms)
print("ok neutral text")

# ---- idle alarm: no game retro 24 h after the last one ----
slot = G.slot_ts(il(2026, 12, 5, 12, 0)); assert IT.now_il(slot).strftime("%H:%M") == "23:30"
last = slot
st = {}
assert G.idle_due(last + 23 * 3600, last, st) is False
assert G.idle_due(last + 24 * 3600, last, st) is True
assert G.idle_due(last + 25 * 3600, last, st) is False        # once per missed day
assert G.idle_due(last + 49 * 3600, last, st) is True         # the next missed day alarms again
assert G.idle_due(last + 30 * 3600, None, {}) is True         # never a retro: alarm too

# ---- tick: reads the issues, alarms once, tells the unanswered ----
def fake_gh(items, comments=None):
    def gh(path):
        return {"items": items}
    return gh
alarms = []; st = {}
import datetime as D
now = D.datetime(2026, 12, 5, 21, 40, tzinfo=D.timezone.utc).timestamp() + 30 * 3600
issue = [{"number": 9, "title": "Game retro 2026-12-05", "created_at": "2026-12-05T21:40:00Z", "body": body(7, 5)}]
t0 = G.tick(now, st, fake_gh(issue), "o/r", lambda r, s, t: alarms.append((r, s, t)))
assert t0 == "ok" and any(a[0] == "GAME-RETRO-IDLE" for a in alarms), alarms
assert any(a[0] == "GAME-RETRO-ANSWERS" and "2 recommendation" in a[2] for a in alarms), alarms
assert G.tick(now + 60, st, fake_gh(issue), "o/r", lambda *a: alarms.append(a)) == "gate"
alarms = []
fresh = [{"number": 10, "title": "Game retro 2026-12-06", "created_at": "2026-12-06T21:40:00Z", "body": body(7, 7)}]
import datetime as D
ts = D.datetime(2026, 12, 6, 21, 40, tzinfo=D.timezone.utc).timestamp()
assert G.tick(ts + 3600, {}, fake_gh(fresh), "o/r", lambda *a: alarms.append(a)) == "ok" and alarms == [], alarms
assert G.tick(ts, {}, lambda p: 1 / 0, "o/r", lambda *a: alarms.append(a)) == "error"
assert "game_retro_tick" in (HERE / "watchdog.py").read_text(encoding="utf-8"), "a watchdog step runs it"
print("ok idle alarm + tick")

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
for must in ("23:30", "game-retro-<date>", "private drop", "play-review", "opus", "not a claude.ai scheduled task", "no github issue",
             "inspector", "26 h", "game-retro-idle", "never the owner"):
    assert must in sec, f"prompt lacks: {must}"
print("ok prompt section (PC-side, drop only)")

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
assert G.idle_due(last + 25 * 3600, last, st) is False        # 26 h grace after the slot
assert G.idle_due(last + 26 * 3600, last, st) is True
assert G.idle_due(last + 27 * 3600, last, st) is False        # once per missed day
assert G.idle_due(last + 51 * 3600, last, st) is True         # the next missed day alarms again
assert G.idle_due(last + 30 * 3600, None, {}) is True         # never a retro: alarm too

# ---- run_once: the report goes to the drop only (fake claude, fake drop) ----
now = il(2026, 12, 5, 23, 40)
st = {}; puts = []; logs = []
assert G.due(now, st) and not G.due(il(2026, 12, 5, 12, 0) + 0, {"done_slot": int(G.slot_ts(il(2026, 12, 5, 12, 0)))})
r = G.run_once(now, st, ask=lambda p: (True, "REPORT private " + p[:20]), put=lambda n, t: puts.append((n, t)) or 200, log=logs.append)
assert r == "dropped" and puts and puts[0][0] == "game-retro-2026-12-05" and puts[0][1].startswith("REPORT"), puts
assert st["last_drop"] == now and not G.due(now + 3600, st), st
assert all("REPORT" not in l for l in logs), "the log never holds the report"
st2 = {}
assert G.run_once(now, st2, ask=lambda p: (False, "boom"), put=lambda *a: 1 / 0) == "failed" and "done_slot" not in st2
assert not G.due(now + 3600, st2) and G.due(now + 7 * 3600, st2)            # retry only after 6 h
st3 = {}
assert G.run_once(now, st3, ask=lambda p: (True, "x"), put=lambda n, t: 401) == "failed" and "done_slot" not in st3
p = G.build_prompt("2026-12-05"); assert "playlog.py day 2026-12-05" in p and "never copy the kid's real name" in p
print("ok run_once: drop only, retry, no content in the log")

# ---- tick: starts the run when due, idle alarm 24 h after the last report, old issues still checked ----
def fake_gh(items):
    return lambda path: {"items": items}
import datetime as D
alarms = []; ran = []
st = {}
t = il(2026, 12, 5, 23, 45)
assert G.tick(t, st, fake_gh([]), "o/r", lambda *a: alarms.append(a), ask=lambda p: (True, "R"), put=lambda n, tx: ran.append(n) or 200) == "ok"
assert ran == ["game-retro-2026-12-05"] and alarms == [], (ran, alarms)       # first sight of the step: no alarm yet
assert G.tick(t + 60, st, fake_gh([]), "o/r", lambda *a: alarms.append(a)) == "gate"
assert G.tick(t + 24 * 3600 + 120, st, fake_gh([]), "o/r", lambda *a: alarms.append(a), ask=lambda p: (False, "down"), put=lambda *a: 200) == "ok"
assert alarms == [], alarms      # one night is not missed yet (26 h grace)
assert G.tick(t + 27 * 3600, st, fake_gh([]), "o/r", lambda *a: alarms.append(a), ask=lambda p: (False, "down"), put=lambda *a: 200) == "ok"
assert any(a[0] == "GAME-RETRO-IDLE" for a in alarms), alarms                  # 26 h after the last slot with no new report
n = len(alarms)
assert G.tick(t + 27 * 3600 + 4000, st, fake_gh([]), "o/r", lambda *a: alarms.append(a)) == "ok" and len(alarms) == n   # once per missed day
# review FIX: a good night must not alarm: yesterday's report at 23:36, today's first tick 23:59 starts a DEFERRED job (a thread), the idle check runs at once
alarms = []; stg = {}; deferred = []
y = il(2026, 12, 5, 23, 36)
assert G.tick(y, stg, fake_gh([]), "o/r", lambda *a: alarms.append(a), ask=lambda p: (True, "R"), put=lambda n, tx: 200) == "ok" and stg["last_drop"] == y
assert G.tick(il(2026, 12, 6, 23, 59), stg, fake_gh([]), "o/r", lambda *a: alarms.append(a), launch=deferred.append, ask=lambda p: (True, "R"), put=lambda n, tx: 200) == "ok"
assert alarms == [] and len(deferred) == 1, (alarms, len(deferred))
deferred[0]()
assert stg["done_slot"] == int(G.slot_ts(il(2026, 12, 6, 23, 59))) and alarms == []
launched = []
assert G.tick(t + 40 * 3600, {"last": 0}, fake_gh([]), "o/r", lambda *a: None, launch=launched.append) == "ok" and len(launched) == 1   # off the watchdog thread
# old 'Game retro <date>' issues: unanswered lines still reported once
old = [{"number": 9, "title": "Game retro 2026-12-05", "created_at": "2026-12-05T21:40:00Z", "body": body(7, 5)}]
alarms = []
G.tick(t + 30 * 3600, {"done_slot": int(G.slot_ts(t + 30 * 3600)), "last_drop": t + 29 * 3600}, fake_gh(old), "o/r", lambda *a: alarms.append(a))
assert any(a[0] == "GAME-RETRO-ANSWERS" and "2 recommendation" in a[2] for a in alarms), alarms
assert G.tick(t, {}, lambda p: 1 / 0, "o/r", lambda *a: None, put=lambda *a: 200, ask=lambda p: (True, "x")) == "error"
assert "game_retro_tick" in (HERE / "watchdog.py").read_text(encoding="utf-8"), "a watchdog step runs it"
print("ok idle alarm + tick")

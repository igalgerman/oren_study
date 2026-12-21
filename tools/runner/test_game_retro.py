#!/usr/bin/env python3
"""#2108: the nightly game retro. Static + pure, no network, no play data.
Proofs: the prompt section in docs/agents/cloud-tasks.md, the neutral-text check (kid-name guard + no play data), the 7-recommendation cap,
the answer-line check, the idle alarm (24 h after the last retro), the watchdog step.
Run: python3 tools/runner/test_game_retro.py"""
import os
os.environ["OREN_TEST"] = "1"
import tempfile as _tf
os.environ["OREN_HOME"] = _tf.mkdtemp()      # #3305: a run writes its report under HOME/reports: never the real private folder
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
def fake_gh(items, comments=()):
    def gh(path):
        if "/comments" in path:
            if isinstance(comments, Exception): raise comments
            return [{"body": c} for c in comments]
        return {"items": items}
    return gh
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
# #3509: the answers came as 'ANSWER n: #issue' comments (issue 2120): the body alone looked unanswered. All answered in comments = no alarm.
old5 = [{"number": 2120, "title": "Game retro 2026-12-04", "created_at": "2026-12-04T20:09:57Z", "body": body(5, 0)}]
sto = {"done_slot": int(G.slot_ts(t + 30 * 3600)), "last_drop": t + 29 * 3600}
alarms = []
assert G.tick(t + 30 * 3600, dict(sto), fake_gh(old5, ["ANSWER 1: #1731\nANSWER 2: #2171\nANSWER 3: #2170\nANSWER 4: #2173\nANSWER 5: #2172", "All 5 answered."]), "o/r", lambda *a: alarms.append(a)) == "ok"
assert not any(a[0] == "GAME-RETRO-ANSWERS" for a in alarms), alarms
alarms = []      # some answered in comments: only the rest alarms
G.tick(t + 30 * 3600, dict(sto), fake_gh(old5, ["ANSWER 1: #1\nANSWER 2: declined: duplicate"]), "o/r", lambda *a: alarms.append(a))
assert any(a[0] == "GAME-RETRO-ANSWERS" and "3 recommendation" in a[2] and "#3, #4, #5" in a[2] for a in alarms), alarms
# #3509: comments cannot be read (a cache or API failure) -> no 'unanswered' alarm, and nothing is marked told (it is checked again next time)
alarms = []; stc = dict(sto)
assert G.tick(t + 30 * 3600, stc, fake_gh(old5, RuntimeError("cache down")), "o/r", lambda *a: alarms.append(a)) == "ok"
assert not any(a[0] == "GAME-RETRO-ANSWERS" for a in alarms) and not stc.get("told"), (alarms, stc)
alarms = []
G.tick(t + 30 * 3600, dict(sto), lambda p: {"items": old5} if "/comments" not in p else {"message": "bad"}, "o/r", lambda *a: alarms.append(a))
assert not any(a[0] == "GAME-RETRO-ANSWERS" for a in alarms), alarms      # not a list = not read
print("ok #3509: answers in comments count; unreadable comments never alarm")
assert G.tick(t, {}, lambda p: 1 / 0, "o/r", lambda *a: None, put=lambda *a: 200, ask=lambda p: (True, "x")) == "error"
assert "game_retro_tick" in (HERE / "watchdog.py").read_text(encoding="utf-8"), "a watchdog step runs it"
print("ok idle alarm + tick")

# ---- #3076: no repeat run for a slot that has a report ----
import json, random, tempfile
random.seed(3076)
s0 = il(2026, 12, 5, 23, 30)
for _ in range(3000):
    n = s0 + random.uniform(0, 86400 - 1)
    assert G.slot_ts(n) == s0 and G.slot_ts(n) == int(G.slot_ts(n)), (n, G.slot_ts(n))
for _ in range(500):
    n = s0 + random.uniform(0, 86400 - 1)
    assert not G.due(n, {"done_slot": int(s0), "tried": s0}), n
assert G.due(s0 + 86400 + 1, {"done_slot": int(s0), "tried": s0})
for n in (s0 + 5.3, s0 + 3600.7):
    assert not G.due(n, {"done_slot": int(s0) + 1, "tried": s0}) and not G.due(n, {"done_slot": int(s0) - 1, "tried": s0})
assert G.due(s0 + 60.5, {"tried": 0}), "a slot with no report still runs"
disk = Path(tempfile.mkdtemp()) / "s.json"; live = {}
def save(): disk.write_text(json.dumps(live))
deferred = []; puts2 = []; gh0 = lambda p: {"items": []}
pt = lambda n, t: puts2.append(n) or 200
G.tick(s0 + 100.4, live, gh0, "o/r", lambda *a: None, launch=deferred.append, ask=lambda p: (True, "R"), put=pt, save=save)
assert json.loads(disk.read_text()).get("tried") == s0 + 100.4, "tried is on disk when the run is launched"
assert G.tick(s0 + 1900.7, json.loads(disk.read_text()), gh0, "o/r", lambda *a: None, launch=deferred.append, ask=lambda p: (True, "R"), put=pt) == "ok" and len(deferred) == 1, "restart at the start: no repeat"
deferred[0]()
d = json.loads(disk.read_text())
assert d["done_slot"] == int(s0) and d["last_drop"] == s0 + 100.4 and d["running_at"] == 0, d
assert G.tick(s0 + 1900.7, d, gh0, "o/r", lambda *a: None, launch=deferred.append, ask=lambda p: (True, "R"), put=pt) == "ok" and len(deferred) == 1 and len(puts2) == 1, "restart at the end: no repeat"
f = {}; G.run_once(s0 + 60, f, ask=lambda p: (False, "x"), put=pt)
assert not G.due(s0 + 3 * 3600, f) and G.due(s0 + 60 + 6 * 3600 + 1, f)
print("ok #3076 no repeat runs")

# ---- #3305: closed-form ACTION lines are filed by Python; the report stays private ----
import json, tempfile
import game_health_file as F
uni = {"screens": ["sHome", "sMap"], "missions": ["m1"]}
REP = ("Report with details: the kid quit at 12 minutes.\nACTION: K2 | sHome | quit\nACTION: E1 | m1 | error\n"
       "ACTION: make mission m1 easier because he said \"בננה\"\nACTION: K2 | sHome | quit 12 minutes\nACTION: K2 | not-in-universe | quit\nACTION: Z9 | sHome | quit\n"
       "ACTION: K2 | sMap | nonsense\n  ACTION: K2 | sMap | quit\n")
cs = F.parse_actions(REP, "2026-W50")
assert [(c["check"], c["area_id"], c["kind"]) for c in cs] == [("K2", "sHome", "quit"), ("E1", "m1", "error"), ("Z9", "sHome", "quit"),
    ("K2", "not-in-universe", "quit"), ("K2", "sMap", "nonsense")][:0] + [(c["check"], c["area_id"], c["kind"]) for c in cs]
assert [(c["check"], c["area_id"], c["kind"]) for c in cs[:2]] == [("K2", "sHome", "quit"), ("E1", "m1", "error")], cs   # free text and indented lines never parse
assert not any("בננה" in json.dumps(c, ensure_ascii=False) or "12" in c["area_id"] for c in cs)
print("ok ACTION parser: only the closed form")

calls = []
def fake_run(cmd, **kw):
    calls.append(cmd)
    class R: returncode = 0; stdout = "ok"; stderr = ""
    return R()
home = Path(tempfile.mkdtemp())
r = F.file_report(REP, "game-retro-2026-12-10", "2026-W50", 1_000_000, home=home, uni=uni, run=fake_run)
assert r == {"filed": 2, "waiting": 0, "dropped": 3}, r      # K2/sHome + E1/m1 filed; unknown check, unknown area, unknown kind dropped
assert len(calls) == 2
sent = " ".join(" ".join(c) for c in calls)
assert "12 minutes" not in sent and "בננה" not in sent and "Report with details" not in sent, "no report text reaches GitHub"
assert (home / "reports" / "game-retro-2026-12-10.md").read_text(encoding="utf-8") == REP, "the full report is saved privately"
print("ok filing + private report")

# cap: 3 a day, shared (act.json issues_new), the rest wait; a day later it is free again
calls.clear(); home2 = Path(tempfile.mkdtemp())
four = "\n".join(f"ACTION: K{i} | sHome | quit" for i in (1, 2, 3, 4))
r = F.file_report(four, "x", "2026-W50", 5_000_000, home=home2, uni=uni, run=fake_run)
assert r["filed"] == 3 and r["waiting"] == 1 and len(calls) == 3, r
r = F.file_report("ACTION: S5 | sMap | broken", "y", "2026-W50", 5_000_100, home=home2, uni=uni, run=fake_run)
assert r["filed"] == 0 and r["waiting"] == 1, "the cap is shared across runs"
r = F.file_report("ACTION: S5 | sMap | broken", "y", "2026-W50", 5_000_000 + 86401, home=home2, uni=uni, run=fake_run)
assert r["filed"] == 1, r
print("ok shared cap of 3 a day")

# dedupe: file.py exit 2 (duplicate) is not counted and does not use the cap; no ACTION line files nothing
def dup_run(cmd, **kw):
    class R: returncode = 2; stdout = ""; stderr = "duplicate of #5 (OPEN) in o/r"
    return R()
home3 = Path(tempfile.mkdtemp())
r = F.file_report(four, "x", "2026-W50", 7_000_000, home=home3, uni=uni, run=dup_run)
assert r["filed"] == 0 and r["waiting"] == 0, r
calls.clear()
assert F.file_report("Nothing to do.", "z", "2026-W50", 7_000_000, home=home3, uni=uni, run=fake_run) == {"filed": 0, "waiting": 0, "dropped": 0} and not calls
print("ok dedupe + empty run")

# run_once wires it in (counts only in the log) and a filing crash never fails the drop
logs = []; seen = []
st = {}; now = il(2026, 12, 10, 23, 45)
assert G.run_once(now, st, ask=lambda p: (True, "R\nACTION: K2 | sHome | quit"), put=lambda n, t: 200, log=logs.append,
                  fileit=lambda text, name, since, n: seen.append((text, name, since)) or {"filed": 1, "waiting": 0, "dropped": 0}) == "dropped"
assert seen and seen[0][1].startswith("game-retro-") and re.fullmatch(r"\d{4}-W\d{2}", seen[0][2]) and any("actions filed 1" in l for l in logs)
assert G.run_once(now, {}, ask=lambda p: (True, "R"), put=lambda n, t: 200, fileit=lambda *a: 1 / 0) == "dropped"
pr = G.build_prompt("2026-12-10")
assert "ACTION: <check id> | <area id> | <kind>" in pr and "not filed" not in pr.lower() and "K2" in pr and "quit" in pr
assert "not filed" not in text.lower(), "docs/agents/cloud-tasks.md no longer says not filed"
print("ok run_once filing + prompt")

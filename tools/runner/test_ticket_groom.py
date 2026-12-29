"""#2783 daily ticket cleanup: synthetic tickets -> the findings, the reversible fixes (label + one short comment), the report line, the missed-run alarm.
Run: python3 tools/runner/test_ticket_groom.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"
import time, json
from pathlib import Path
import ticket_groom as G

NOW = time.mktime(time.strptime("2026-12-08 06:30", "%Y-%m-%d %H:%M"))
DAY = 86400
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
GOOD = "## Problem\nx\n\n## Acceptance\n- one thing\n"
def issue(n, title="Thing %d", labels=("ready-for-agent", "pack", "model:sonnet", "effort:medium", "P2"), body=GOOD, state="OPEN", age=1):
    return {"number": n, "title": title % n if "%d" in title else title, "state": state, "labels": list(labels), "body": body,
            "createdAt": iso(NOW - age * DAY), "updatedAt": iso(NOW - age * DAY)}
def kinds(res, n=None): return sorted(f["kind"] for f in res["fixes"] if n is None or f["number"] == n)

# --- a clean backlog: nothing to do
res = G.analyze([issue(1), issue(2, "Another one")], [], NOW)
assert res["fixes"] == [] and res["left"] == [] and res["file"] == [], res

# --- missing Acceptance / lane / model / effort -> needs-triage + ONE comment naming what is missing; no Acceptance also drops ready-for-agent
res = G.analyze([issue(3, body="## Problem\nno list"), issue(4, labels=("ready-for-agent", "P2")), issue(5, "Five", labels=("needs-triage", "P2"), body="x")], [], NOW)
f3 = [f for f in res["fixes"] if f["number"] == 3]
assert len(f3) == 1 and f3[0]["kind"] == "incomplete" and "needs-triage" in f3[0]["add"] and "ready-for-agent" in f3[0]["remove"] and "Acceptance" in f3[0]["comment"], f3
# #1474 (reopened): ready-for-agent with an Acceptance list is never given needs-triage for a missing lane / model / effort label
assert not [f for f in res["fixes"] if f["number"] == 4], res["fixes"]
res6 = G.analyze([issue(6, labels=("pack", "P2"), body="no list"), issue(7, labels=("ready-for-agent", "pack", "P2"), body="no list")], [], NOW)
f6 = [f for f in res6["fixes"] if f["number"] == 6]
assert len(f6) == 1 and "needs-triage" in f6[0]["add"] and "Acceptance" in f6[0]["comment"] and not any(w in f6[0]["comment"] for w in ("model", "effort")), f6   # #3845: no Acceptance = flagged; a missing model / effort label never is
f7 = [f for f in res6["fixes"] if f["number"] == 7]
assert len(f7) == 1 and "ready-for-agent" in f7[0]["remove"], f7   # ready but no Acceptance: unchanged
assert not [f for f in res["fixes"] if f["number"] == 5], "already needs-triage: no second comment"
assert any(n == 5 for n, _ in res["left"]), "already flagged ones are counted as left"

# --- #5160: the owner-questions issue is never checked for an Acceptance list, with or without its mailbox label
res = G.analyze([issue(205, "Questions for the owner", labels=("pack", "P3"), body="x"), issue(206, "Questions for the owner", labels=("standing",), body="x")], [], NOW)
assert res["fixes"] == [] and res["left"] == [], res

# --- #4231: a followup waits on purpose: never needs-triage, but a closed blocker is still lifted
res = G.analyze([issue(90, labels=("followup", "P3"), body="x"), issue(91, labels=("followup", "blocked", "pack"), body="Blocked by: #92"), issue(92, state="CLOSED")], [], NOW)
assert not [f for f in res["fixes"] if f["number"] == 90], res
assert kinds(res, 91) == ["blocker-closed"], res

# --- exempt issues are never touched (owner waits, parked on purpose, running, retro/alarm bookkeeping)
ex = [issue(10 + i, labels=(l,), body="") for i, l in enumerate(("ready-for-human", "later", "manual", "in-progress", "retro", "ai-observer", "owner-order"))]
assert G.analyze(ex, [], NOW)["fixes"] == [], "exempt"

# --- blocked label with no Blocked-by line -> blocked removed (reversible) + comment; with a Blocked-by line nothing
res = G.analyze([issue(20, labels=("blocked", "pack", "model:sonnet", "effort:medium")), issue(21, labels=("blocked", "pack", "model:sonnet", "effort:medium"), body=GOOD + "\nBlocked by: #20\n")], [], NOW)
assert kinds(res, 20) == ["blocked-no-line"] and "blocked" in res["fixes"][0]["remove"], res
assert kinds(res, 21) == []

# --- #5703: blocked + needs-orchestrator / parked-final with no line is the runner's stuck / held state, not a forgotten label: never removed; a plain one beside them still is
st = ("pack", "model:sonnet", "effort:medium")
res = G.analyze([issue(22, "Stuck", labels=("blocked", "needs-orchestrator") + st), issue(23, "Held for good", labels=("blocked", "parked-final") + st), issue(24, "Plain", labels=("blocked",) + st)], [], NOW)
assert kinds(res, 22) == [] and kinds(res, 23) == [] and kinds(res, 24) == ["blocked-no-line"], res

# --- a closed blocker: blocked label + every blocker closed -> unblocked, ready-for-agent; a Blocked-by line naming a closed issue on an unlabelled issue -> a comment only
b = [issue(30, state="CLOSED"), issue(31, labels=("blocked", "pack", "model:sonnet", "effort:medium"), body=GOOD + "\nBlocked by: #30\n"),
     issue(32, body=GOOD + "\nBlocked by: #30\n")]
res = G.analyze(b, [], NOW)
f31 = [f for f in res["fixes"] if f["number"] == 31]; f32 = [f for f in res["fixes"] if f["number"] == 32]
assert len(f31) == 1 and f31[0]["kind"] == "blocker-closed" and "blocked" in f31[0]["remove"] and "ready-for-agent" in f31[0]["add"], f31
assert len(f32) == 1 and f32[0]["kind"] == "outdated-line" and not f32[0]["add"] and not f32[0]["remove"] and "#30" in f32[0]["comment"], f32
res = G.analyze([issue(33, state="CLOSED"), issue(34, labels=("blocked", "pack", "model:sonnet", "effort:medium"), body=GOOD + "\nBlocked by: #33, #35\n")], [], NOW)
assert kinds(res, 34) == [], "one blocker is unknown/open: stays blocked"

# --- duplicates: same title after normalising -> the NEWER one gets a comment naming the older; nothing is closed
d = [issue(40, "Fix the back button on the map", age=5), issue(41, "Fix the Back button on the map!", age=1), issue(42, "Totally different")]
res = G.analyze(d, [], NOW)
f = [x for x in res["fixes"] if x["kind"] == "duplicate"]
assert len(f) == 1 and f[0]["number"] == 41 and "#40" in f[0]["comment"] and not f[0]["add"] and not f[0]["remove"], f
assert any(n == 41 for n, _ in res["left"]), "a duplicate waits for the orchestrator to close it"
assert G.analyze([issue(43, "Daily retro 2026-12-01", labels=("retro",)), issue(44, "Daily retro 2026-12-02", labels=("retro",))], [], NOW)["fixes"] == []
assert not [x for x in G.analyze([issue(45, "Batch: map (3)"), issue(46, "Batch: map (4)")], [], NOW)["fixes"] if x["kind"] == "duplicate"], "numbers in a title do not make two batches duplicates"

# --- outdated: open and untouched 30+ days -> listed only, never changed
res = G.analyze([issue(50, age=45)], [], NOW)
assert res["fixes"] == [] and [n for n, t in res["left"] if n == 50 and "45" in t], res

# --- overdue live proof: a Due line 1+ day past on an issue that names a live proof -> one comment, listed
lp = issue(60, "Live proof of #7", body=GOOD + "\nDue: 2026-12-05 10:00\n"); fut = issue(61, "Live proof of #8", body=GOOD + "\nDue: 2026-12-20 10:00\n")
res = G.analyze([lp, fut, issue(62, body=GOOD + "\nDue: 2026-12-05 10:00\n")], [], NOW)
assert kinds(res, 60) == ["live-proof-overdue"] and kinds(res, 61) == [] and kinds(res, 62) == [], res
assert any(n == 60 for n, _ in res["left"])

# --- failure with no open ticket: the last run event of an issue is `blocked` and no open issue names it -> ONE new ticket (filed, not decided)
ev = [{"ts": NOW - 3600, "issue": 70, "event": "blocked"}, {"ts": NOW - 7200, "issue": 71, "event": "blocked"}, {"ts": NOW - 3600, "issue": 71, "event": "merged"},
      {"ts": NOW - 3 * DAY, "issue": 72, "event": "blocked"}, {"ts": NOW - 3600, "issue": 73, "event": "blocked"}]
res = G.analyze([issue(70, state="CLOSED"), issue(73)], ev, NOW)
assert len(res["file"]) == 1 and "#70" in res["file"][0][0] and "#71" not in res["file"][0][0] and "#72" not in res["file"][0][0], res["file"]
res = G.analyze([issue(70, state="CLOSED"), issue(73), issue(80, title="Why #70 failed")], ev, NOW)
assert res["file"] == [], "an open issue names it: has a ticket"

# --- the report line: plain words, what was fixed and what is left
line = G.report_line({"fixed": {"incomplete": 2, "duplicate": 1}, "filed": 1, "left": [(5, "x"), (6, "y")], "ok": True})
assert line.startswith("TICKET CLEANUP (#2783):") and "fixed 3" in line and "filed 1" in line and "left 2" in line and "#5" in line, line
assert "fixed 0" in G.report_line({"fixed": {}, "filed": 0, "left": [], "ok": True}) and "left 0" in G.report_line({"fixed": {}, "filed": 0, "left": [], "ok": True})
assert "no GitHub" in G.report_line({"ok": False}) or "could not" in G.report_line({"ok": False})

# --- the tick: once a day at/after the hour, applies fixes through gh, comments carry the (#2783) marker, state remembers, no owner push
class FakeGH:
    def __init__(self, issues): self.issues, self.calls = issues, []
    def __call__(self, *a):
        self.calls.append(a)
        if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in self.issues])
        return 0, ""
def run(now, issues, runs, **kw):
    gh = FakeGH(issues); filed = []; told = []
    out = G.tick(now, runs, gh, lambda t, b: (filed.append((t, b)), (0, "https://x/issues/1"))[1], told.append, hour=5, events=[], **kw)
    return out, gh, filed, told
runs = tempfile.mkdtemp(prefix="tg-")
sick = [issue(90, body="no list", labels=("ready-for-agent", "pack", "model:sonnet", "effort:medium"))]
early = time.mktime(time.strptime("2026-12-08 04:00", "%Y-%m-%d %H:%M"))
assert run(early, sick, runs)[0] is None, "before the hour: nothing"
out, gh, filed, told = run(NOW, sick, runs)
assert out and out["ok"] and out["fixed"] == {"incomplete": 1}, out
edits = [c for c in gh.calls if c[:2] == ("issue", "edit")]; cm = [c for c in gh.calls if c[:2] == ("issue", "comment")]
assert len(edits) == 1 and "--add-label" in edits[0] and "needs-triage" in edits[0] and "--remove-label" in edits[0] and len(cm) == 1 and "(#2783)" in cm[0][-1], gh.calls
assert not [c for c in gh.calls if c[0] in ("pr", "api") or (c[0] == "issue" and c[1] in ("close", "delete", "transfer"))], "nothing merged, deleted or closed"
assert len(told) == 1 and told[0].startswith("TICKET CLEANUP (#2783)"), told
assert run(NOW + 3600, sick, runs)[0] is None, "once a day"
assert G.last_day(runs) == "2026-12-08" and "TICKET CLEANUP" in G.last_report(runs)
# GitHub unreadable: nothing recorded as done, tried again after the retry time, never raises
runs2 = tempfile.mkdtemp(prefix="tg-")
bad = lambda *a: (1, "boom")
assert G.tick(NOW, runs2, bad, lambda t, b: (0, ""), lambda t: None, hour=5, events=[]) is None and G.last_day(runs2) is None
assert G.tick(NOW + 60, runs2, bad, lambda t, b: (0, ""), lambda t: None, hour=5, events=[]) is None
r3 = run(NOW + 2 * 3600, [], runs2)[0]; assert r3 and r3["ok"], "retried and done"
# a failure with no ticket is filed through the injected filer
runs4 = tempfile.mkdtemp(prefix="tg-")
gh4 = FakeGH([issue(70, state="CLOSED")]); filed4 = []
o4 = G.tick(NOW, runs4, gh4, lambda t, b: (filed4.append((t, b)), (0, "u"))[1], lambda t: None, hour=5, events=[{"ts": NOW - 60, "issue": 70, "event": "blocked"}])
assert o4["filed"] == 1 and len(filed4) == 1 and "#70" in filed4[0][0]
# #2821: a failed run whose issue was closed at/after the failed event is handled: nothing filed
def _closed(n, t): return {**issue(n, state="CLOSED"), "closedAt": iso(t)}
for ev in ("blocked", "red_escalated"):
    res = G.analyze([_closed(71, NOW - 30)], [{"ts": NOW - 60, "issue": 71, "event": ev}], NOW)
    assert res["file"] == [], (ev, res)
# closed before the failed event, no open ticket names it: still one ticket
res = G.analyze([_closed(72, NOW - 600)], [{"ts": NOW - 60, "issue": 72, "event": "blocked"}], NOW)
assert len(res["file"]) == 1 and "#72" in res["file"][0][0], res
# an open issue: nothing filed
assert G.analyze([issue(73)], [{"ts": NOW - 60, "issue": 73, "event": "blocked"}], NOW)["file"] == []
# the gh list call asks for closedAt, and tick() uses it
gh5 = FakeGH([_closed(74, NOW - 30)]); filed5 = []
o5 = G.tick(NOW, tempfile.mkdtemp(prefix="tg-"), gh5, lambda t, b: (filed5.append((t, b)), (0, "u"))[1], lambda t: None, hour=5, events=[{"ts": NOW - 60, "issue": 74, "event": "blocked"}])
lst = [c for c in gh5.calls if c[:2] == ("issue", "list")][0]
assert "closedAt" in lst[lst.index("--json") + 1].split(",") and filed5 == [] and o5["filed"] == 0, (lst, filed5)
# a comment is not repeated the next day (state remembers key per issue+kind for 7 days)
runs5 = tempfile.mkdtemp(prefix="tg-")
dup = [issue(40, "Fix the back button", age=5), issue(41, "Fix the back button", age=1)]
o5, g5, *_ = run(NOW, dup, runs5); assert o5["fixed"] == {"duplicate": 1}
o6, g6, *_ = run(NOW + DAY, dup, runs5); assert o6["fixed"] == {} and not [c for c in g6.calls if c[:2] == ("issue", "comment")], o6

t = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
import json as _j, tempfile as _t, time as _tm   # #4314: the state says when a run found nothing
_r = _t.mkdtemp(); _n = t("2026-12-08 12:00")   # fixed noon: the real clock before 01:00 made tick() skip (too early)
_o = G.tick(_n, _r, lambda *a: (0, "[]"), lambda *a: (0, ""), lambda *_: None, hour=1, events=[], log=lambda *_: None)
assert _o and _j.loads((Path(_r) / "ticket_groom.json").read_text())["nothing"] is True
# #4376: the tick test uses a fixed time, so it holds whatever the machine's clock/zone is (every offset puts the fixed 09:00 at another hour)
import os as _os
for _tz in ("UTC", "Asia/Jerusalem", "Etc/GMT+12", "Etc/GMT-14"):
    _os.environ["TZ"] = _tz; _tm.tzset(); _r2 = _t.mkdtemp()
    _n2 = time.mktime(time.strptime("2026-12-08 09:00", "%Y-%m-%d %H:%M"))
    assert G.tick(_n2, _r2, lambda *a: (0, "[]"), lambda *a: (0, ""), lambda *_: None, hour=1, events=[], log=lambda *_: None), _tz
# --- #3525: a freshly promoted polish list (ready-for-agent, P3, lane, model, effort, Acceptance) produces no "incomplete" fix
res = G.analyze([issue(8, "Polish backlog (pack)", labels=("pack", "ready-for-agent", "P3", "model:sonnet", "effort:medium"))], [], NOW)
assert not [f for f in res["fixes"] if f["kind"] == "incomplete"], res["fixes"]
# --- #3649: a collecting polish list (lane + later) produces no "incomplete" fix
res = G.analyze([issue(9, "Polish backlog (pack)", labels=("pack", "later"))], [], NOW)
assert not [f for f in res["fixes"] if f["kind"] == "incomplete"], res["fixes"]
# --- #5162: a system item (standing / rolling-list, no_lane.system_item) is never flagged incomplete, whatever its title; an ordinary issue still is
for _mark in ("standing", "rolling-list"):
    res = G.analyze([issue(10, "Owner question channel", labels=(_mark, "P2"), body="x")], [], NOW)
    assert res["fixes"] == [] and res["left"] == [], (_mark, res)
res = G.analyze([issue(11, labels=("P2",), body="x")], [], NOW)
assert [f["add"] for f in res["fixes"] if f["kind"] == "incomplete"] == [["needs-triage"]], res["fixes"]
print("test_ticket_groom: ok")

# --- wiring: the watchdog runs it every pass (a daily check with no manual start) and the hour is a config key
W = (Path(__file__).resolve().parent / "watchdog.py").read_text(encoding="utf-8")
assert '("ticket_groom_tick", ticket_groom_tick)' in W and "GROOM-FAILED" in W and "TGR.tick(" in W and "GH.step(" in W   # #5068 (b): missed / failed -> one forced re-run, then ONE GROOM-FAILED (test_5068_groom_failed.py)
assert "ticket_groom_hour" in (Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")
print("ok wiring")

# #3845: a missing model or effort label alone never sets needs-triage (the runner defaults both)
_r = G.analyze([issue(95, labels=("pack", "P2"))], [], NOW)
assert not [f for f in _r["fixes"] if f["number"] == 95], _r["fixes"]
print("ok: #3845 no model/effort check")

# --- #4897: the repo has more issues than one list call returns. A stub with a real `--limit` + `--state`: the newest N of the asked state only.
class LimitGH:
    def __init__(self, issues, view=True): self.issues, self.view, self.calls = issues, view, []
    def __call__(self, *a):
        self.calls.append(a)
        if a[:2] == ("issue", "list"):
            st, lim = a[a.index("--state") + 1], int(a[a.index("--limit") + 1])
            rows = sorted((i for i in self.issues if st == "all" or i["state"] == st.upper()), key=lambda i: -i["number"])[:lim]
            return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in rows])
        if a[:2] == ("issue", "view"):
            if not self.view: return 1, "boom"
            i = [x for x in self.issues if str(x["number"]) == str(a[2])]
            return (0, json.dumps({k: i[0].get(k) for k in ("number", "state", "closedAt")})) if i else (1, "not found")
        return 0, ""
# 1200 newer closed issues push the old ones out of any "newest 1000" window
newer = [{**issue(5000 + k, state="CLOSED"), "closedAt": iso(NOW - 5 * DAY)} for k in range(1200)]
def tick4897(issues, events, view=True):
    gh = LimitGH(issues, view); filed = []
    out = G.tick(NOW, tempfile.mkdtemp(prefix="tg-"), gh, lambda t, b: (filed.append((t, b)), (0, "u"))[1], lambda t: None, hour=5, events=events, log=lambda *_: None)
    return out, gh, filed
# an old open issue is checked: blocked label with no line gets its fix
old_blocked = issue(100, labels=("blocked", "pack", "model:sonnet", "effort:medium"))
out, gh, _ = tick4897([old_blocked] + newer, [])
assert out and out["fixed"].get("blocked-no-line") == 1 and any(c[:3] == ("issue", "edit", "100") for c in gh.calls), (out, gh.calls[:3])
# the #2051 case: an old OPEN issue with a failed run in the last 24 h files nothing
out, gh, filed = tick4897([issue(2051)] + newer, [{"ts": NOW - 3600, "issue": 2051, "event": "blocked"}])
assert filed == [] and out["filed"] == 0, filed
# a failed run of an issue whose state cannot be read files nothing (lookup fails / pure analyze with no state)
out, gh, filed = tick4897([issue(2052, state="CLOSED")] + newer, [{"ts": NOW - 3600, "issue": 2052, "event": "blocked"}], view=False)
assert filed == [] and out["filed"] == 0, filed
assert G.analyze([], [{"ts": NOW - 60, "issue": 9999, "event": "blocked"}], NOW)["file"] == [], "unknown state: never filed"
# the #4894 case: an old issue closed AFTER its failed run (blocked 00:10, closed 00:13) files nothing: the lookup reads closedAt
out, gh, filed = tick4897([{**issue(3120, state="CLOSED"), "closedAt": iso(NOW - 3600 + 180)}] + newer, [{"ts": NOW - 3600, "issue": 3120, "event": "blocked"}])
assert filed == [] and out["filed"] == 0, filed
assert any(c[:3] == ("issue", "view", "3120") and "closedAt" in c[c.index("--json") + 1] for c in gh.calls), gh.calls[-3:]
# an old issue really closed before its failed run, no open ticket names it: still one ticket (#2821 kept)
out, gh, filed = tick4897([{**issue(3121, state="CLOSED"), "closedAt": iso(NOW - 2 * DAY)}] + newer, [{"ts": NOW - 3600, "issue": 3121, "event": "blocked"}])
assert len(filed) == 1 and "#3121" in filed[0][0], filed
# gh calls stay small: at most 2 list calls + 1 lookup per unknown failed issue (none for a known one)
lists = [c for c in gh.calls if c[:2] == ("issue", "list")]; views = [c for c in gh.calls if c[:2] == ("issue", "view")]
assert len(lists) <= 2 and len(views) == 1, (lists, views)
assert any(c[c.index("--state") + 1] == "open" for c in lists), lists
out, gh, filed = tick4897([issue(5001 + 1200, state="CLOSED")] + newer, [{"ts": NOW - 3600, "issue": 6100, "event": "blocked"}])
assert not [c for c in gh.calls if c[:2] == ("issue", "view")], "a failed issue already in the lists: no lookup"
assert G.analyze([{"number": 7, "state": "OPEN", "title": "", "body": "", "labels": [], "lookup": True}], [{"ts": NOW - 60, "issue": 7, "event": "blocked"}], NOW) == {"fixes": [], "left": [], "file": []}, "a lookup row only gives the state"
print("ok: #4897 old open issues checked, unknown state never filed")
# #4870: an open list that comes back exactly OPEN_LIMIT rows long may be cut off: one log line says so (never silent)
_lim = G.OPEN_LIMIT; G.OPEN_LIMIT = 3; said = []
try:
    G.tick(NOW, tempfile.mkdtemp(prefix="tg-"), LimitGH([issue(k) for k in range(1, 5)]), lambda t, b: (0, "u"), lambda t: None, hour=5, events=[], log=said.append)
    assert any("OPEN_LIMIT" in l and "3" in l for l in said), said
    said.clear()
    G.tick(NOW, tempfile.mkdtemp(prefix="tg-"), LimitGH([issue(k) for k in range(1, 3)]), lambda t, b: (0, "u"), lambda t: None, hour=5, events=[], log=said.append)
    assert not any("OPEN_LIMIT" in l for l in said), said
finally: G.OPEN_LIMIT = _lim
print("ok: #4870 a full open list is logged")

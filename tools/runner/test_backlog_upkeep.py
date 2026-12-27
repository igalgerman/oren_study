"""#3293 daily backlog upkeep: pure rules + the tick with fakes. Run: python3 tools/runner/test_backlog_upkeep.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, sys, time
from pathlib import Path
sys.argv.append("--dry-run")
import nightly as N
import backlog_upkeep as U

N.STATE = Path(tempfile.mkdtemp()) / "nightly.state.json"
NOW = time.mktime((2026, 12, 11, 8, 0, 0, 0, 0, -1))
def iso(age_h): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - age_h * 3600))
def I(n, labels=(), title=None, age_h=5, body=""): return {"number": n, "title": title or f"t{n}", "labels": ["creator:agent", *labels], "createdAt": iso(age_h), "body": body, "author": {"login": "oren-study-bot[bot]"}}

# triage: only needs-triage older than 1 h
iss = [I(1, ["needs-triage"], age_h=3), I(2, ["needs-triage"], age_h=0.2), I(3, ["ready-for-agent"])]
assert U.triage_list(iss, NOW) == [1], U.triage_list(iss, NOW)

# stale: a merged PR that says Fixes #n (>24 h ago) closes a plain open issue, never owner/game/in-progress ones
REPO = N.R.REPO
prs = [{"number": 90, "mergedAt": iso(30), "body": f"Fixes {REPO}#4\nCloses #5, fixes #6 and Fixes #7 and Fixes #9"},
       {"number": 91, "mergedAt": iso(2), "body": "Fixes #8"},
       {"number": 92, "mergedAt": iso(30), "body": "Fixes other/repo#14 and Closes #15 and Fixes #16"}]
iss = [I(4), I(5, ["owner-order"]), I(6, ["core"]), I(7, ["ready-for-human"]), I(8), I(9, ["owner-reported"]), I(14), I(15), I(16)]
got = U.merged_fixes(iss, prs, NOW, reopened=lambda n, at: n == 16)
assert got == [(4, 90), (15, 92)], got           # own-repo ref ok; other/repo#14 is NOT local #14; #9 owner-reported and #16 reopened are kept open

# duplicates: the same normalized title, the newer one closes (never owner-labelled)
iss = [I(10, title="Fix  the Login", age_h=9), I(11, title="fix the login", age_h=2), I(12, ["owner-order"], title="fix the login", age_h=1), I(13, title="other")]
assert U.duplicates(iss) == [(11, 10)], U.duplicates(iss)

# #4394: rolling 'Polish backlog (<lane>)' lists share a title by design (a frozen list + the next rolling one): never closed, any lane label
assert U.duplicates([I(50, ["pack"], title="Polish backlog (pack)", age_h=9), I(51, ["pack"], title="Polish backlog (pack)", age_h=2)]) == []
assert U.duplicates([I(52, title="Polish backlog (pack)", age_h=9), I(53, title="polish  backlog (pack)", age_h=2)]) == []
# other rolling issues (Follow-up (<area>), Canary, Credit lane proposals, Health) are ONE per title by design: a second one IS a real duplicate, so still closed (Health is label-protected)
assert U.duplicates([I(54, title="Follow-up (tools): rolling list of leftover findings", age_h=9), I(55, title="Follow-up (tools): rolling list of leftover findings", age_h=2)]) == [(55, 54)]

# recurring trackers (retro / health) share titles and are never closed as duplicates
assert U.duplicates([I(40, ["retro"], title="Daily retro", age_h=9), I(41, ["retro"], title="Daily retro", age_h=2)]) == []

# reopened_after: a reopened event after the merge, or unreadable events, means do not close
_j = U._json
U._json = lambda *a: [{"event": "closed", "created_at": iso(40)}, {"event": "reopened", "created_at": iso(10)}]
assert U.reopened_after(1, NOW - 20 * 3600) is True and U.reopened_after(1, NOW - 5 * 3600) is False
U._json = lambda *a: None
assert U.reopened_after(1, NOW) is True
U._json = _j

# ready shortage: below lanes * PER_LANE
ready = [I(20, ["ready-for-agent"]), I(21, ["ready-for-agent", "blocked"]), I(22, ["ready-for-agent", "in-progress"])]
assert U.ready_count(ready) == 1
assert U.shortage(1, 6) is not None and U.shortage(12, 6) is None

# summary line
assert U.summary(2, 1, 0, 5, 12) == "BACKLOG UPKEEP: triage 2 sent, closed 1 stale + 0 duplicate, ready 5/12 needed"

# due once a day at the hour; 26 h alarm
st = {}
assert not U.due(time.mktime((2026, 12, 11, 5, 0, 0, 0, 0, -1)), st, hour=7)
assert U.due(NOW, {}, hour=7) is True
assert U.due(NOW, {"upkeep_day": "2026-12-11"}, hour=7) is False
assert U.missed(NOW, {"upkeep_at": NOW - 27 * 3600, "since": NOW - 40 * 3600}) is True
assert U.missed(NOW, {"upkeep_at": NOW - 20 * 3600}) is False
assert U.missed(NOW, {}) is False

# tick with fakes
calls, sent, closed, alarms, logs = [], [], [], [], []
ISS = [I(1, ["needs-triage"], age_h=3), I(4), I(30, ["ready-for-agent"])]
PRS = [{"number": 90, "mergedAt": iso(30), "body": "Fixes #4"}]
def fake_gh(*a):
    calls.append(a)
    if list(a[:2]) == ["issue", "list"]:
        import json; return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in ISS])
    if list(a[:2]) == ["pr", "list"]:
        import json; return 0, json.dumps(PRS)
    if a[0] == "api": return 0, "[]"
    if list(a[:2]) == ["issue", "close"]: closed.append(a[2]); return 0, ""
    return 0, ""
U.GH = fake_gh
send = lambda who, text: (sent.append((who, text)), 0)[1]
r = U.tick(NOW, send, lambda *a: alarms.append(a), logs.append, hour=7)
assert r, logs
assert r.startswith("BACKLOG UPKEEP"), r
assert closed == ["4"], closed
assert any(w == "inbox" and "#1" in t for w, t in sent), sent
assert any(w == "orchestrator" and "ready" in t for w, t in sent), sent     # 1 ready < 2
assert N.load_state()["upkeep_day"] == "2026-12-11"
assert U.tick(NOW + 60, send, lambda *a: alarms.append(a), logs.append, hour=7) is None   # once a day
assert alarms == []
N.save_state({"upkeep_at": NOW - 27 * 3600})
U.tick(NOW, send, lambda *a: alarms.append(a), logs.append, hour=23)             # before the hour, but 26 h missed
assert len(alarms) == 1 and alarms[0][0] == "BACKLOG-UPKEEP-IDLE", alarms
# never ran: the first tick seeds the 26 h clock, so a hook that never gets due still alarms later
N.save_state({}); al = []
U.tick(NOW, send, lambda *a: al.append(a), logs.append, hour=23)
assert N.load_state()["upkeep_at"] == NOW and al == []
U.tick(NOW + 27 * 3600, send, lambda *a: al.append(a), logs.append, hour=30)
assert len(al) == 1, al

# #6305: the daily threshold follows the saved governor decision.
PRS = []
for allowed, ready, should_warn in [(1, 16, False), (1, 2, False), (1, 1, True), (0, 1, True)]:
    (N.R.RUNS / "governor.json").write_text(json.dumps({"at": NOW, "lanes": allowed, "stop": False}), encoding="utf-8")
    ISS = [I(n, ["ready-for-agent"]) for n in range(1, ready + 1)]
    N.save_state({"upkeep_at": NOW})
    sent.clear()
    line = U.tick(NOW, send, lambda *a: alarms.append(a), logs.append)
    assert bool(sent) == should_warn, sent
    if should_warn:
        assert sent[0][0] == "orchestrator" and "ready work is low (1 ready, the lanes can use ~2 in 24 h)" in sent[0][1], sent
    assert line and f"ready {ready}/2 needed" in line, line

# ---------- #5704: the shared classifier, the snapshot log, undo ----------
import hygiene_log as HL, groom_apply as GA, rundir
# neither path closes a hands-off, owner or game task; the controls (plain factory tasks) still close
PRIV, GAMET = I(60, ["privacy"]), I(61, ["area:game"])
OWN = {**I(62), "labels": ["creator:owner"]}
QUOTE = I(63, body="Owner order: do this")                                         # his words, on an issue the bot opened: needs the author
KEEP_L = [I(70 + k, [l]) for k, l in enumerate(sorted({"owner-order", "owner-decision", "ready-for-human", "in-progress", "core", "game", "owner-reported", "retro", "health"}))]
ALL = [PRIV, GAMET, OWN, QUOTE, *KEEP_L, I(64)]
pr1 = [{"number": 90, "mergedAt": iso(30), "body": "\n".join(f"Fixes #{i['number']}" for i in ALL)}]
assert U.merged_fixes(ALL, pr1, NOW) == [(64, 90)], U.merged_fixes(ALL, pr1, NOW)
for t in (*ALL[:-1],):
    pair = [{**t, "number": 1000, "title": "same words", "createdAt": iso(9)}, {**t, "title": "same words", "createdAt": iso(2)}]
    assert U.duplicates(pair) == [], t
assert U.duplicates([I(65, title="same words", age_h=9), I(66, title="same words", age_h=2)]) == [(66, 65)]

class Hub:
    """A small GitHub: list, view, close, reopen, comment, edit over a dict; `log_at_close` = the log lines there when a close arrived."""
    def __init__(s, issues, prs): s.i = {i["number"]: {**i, "state": "OPEN"} for i in issues}; s.prs = prs; s.closed = []; s.log_at_close = []; s.fail_close = False; s.fields = ""
    def __call__(s, *a, input=None):
        a = list(a); wrap = lambda i: {**i, "labels": [{"name": l} for l in i["labels"]]}
        if a[:2] == ["issue", "list"]: s.fields = a[a.index("--json") + 1]; return 0, json.dumps([{k: v for k, v in wrap(i).items() if k in s.fields.split(",")} for i in s.i.values() if i["state"] == "OPEN"])
        if a[:2] == ["pr", "list"]: return 0, json.dumps(s.prs)
        if a[0] == "api": return 0, "[]"                                            # no 'reopened' event: only the immune mark protects
        n = int(a[2])
        if a[1] == "view": return 0, json.dumps(wrap(s.i[n]))
        if a[1] == "close":
            s.log_at_close.append([e["issue"] for e in HL.read() if e.get("kind") == "close"])
            if s.fail_close: return 1, "boom"
            s.i[n]["state"] = "CLOSED"; s.closed.append(n)
        if a[1] == "reopen": s.i[n]["state"] = "OPEN"
        return 0, ""
def upkeep(hub, now=NOW):
    U.GH = hub; N.save_state({"upkeep_at": now}); out = []
    return U.tick(now, lambda w, t: 0, lambda *a: None, out.append, hour=0), out
def fresh_log(): (rundir.runs() / HL.NAME).unlink(missing_ok=True)

fresh_log()
hub = Hub([I(4, ["pack"], body="the body"), I(10, title="twin", age_h=9), I(11, title="twin", age_h=2), QUOTE], [{"number": 90, "mergedAt": iso(30), "body": "Fixes #4, fixes #63"}])
line_, _ = upkeep(hub)
assert sorted(hub.closed) == [4, 11] and "closed 1 stale + 1 duplicate" in line_, (hub.closed, line_)
assert "author" in hub.fields.split(",") and hub.i[63]["state"] == "OPEN", "the author is read, so a task that quotes the owner stays open"
assert hub.log_at_close == [[4], [4, 11]], "the log line is written before each close"
e4 = next(e for e in HL.read() if e.get("issue") == 4)
assert e4["kind"] == "close" and e4["undo"]["snap"]["4"] == {"state": "OPEN", "body": "the body", "labels": ["creator:agent", "pack"]}, e4
# undo reopens both; a second pass on the next day closes neither
gh2 = lambda argv, input=None: hub(*argv, input=input)
for n in (4, 11):
    res = GA.undo(issue=n, gh=gh2, runs=rundir.runs()); assert res and all(ok for _, ok, _ in res) and hub.i[n]["state"] == "OPEN", res
hub.closed.clear(); line_, _ = upkeep(hub, NOW + 86400)
assert hub.closed == [] and "closed 0 stale + 0 duplicate" in line_, (hub.closed, line_)
# the owner's "undo <number>" (the daily summary) takes the same way back
import hygiene_summary as HS
fresh_log(); hub = Hub([I(4)], [{"number": 90, "mergedAt": iso(30), "body": "Fixes #4"}]); upkeep(hub)
ok, t = HS.undo(HS.actions(HL.read())[0], gh2, path=rundir.runs() / HL.NAME); assert ok and hub.i[4]["state"] == "OPEN" and 4 in HL.immune(), t
# an issue both paths name is closed (and logged) once
fresh_log(); hub = Hub([I(10, title="twin", age_h=9), I(11, title="twin", age_h=2)], [{"number": 90, "mergedAt": iso(30), "body": "Fixes #11"}]); upkeep(hub)
assert hub.closed == [11] and len(HS.actions(HL.read())) == 1, hub.closed
# a log that cannot be written = no close, and the watchdog log says so
fresh_log(); real_log = rundir.runs() / HL.NAME; real_log.mkdir()
hub = Hub([I(4), I(10, title="twin", age_h=9), I(11, title="twin", age_h=2)], [{"number": 90, "mergedAt": iso(30), "body": "Fixes #4"}]); line_, out = upkeep(hub)
assert hub.closed == [] and hub.log_at_close == [] and "closed 0 stale + 0 duplicate" in line_ and any("not closed" in x for x in out), (hub.closed, out)
real_log.rmdir()
# a close GitHub refused is not shown as done and has nothing to undo
hub = Hub([I(4)], [{"number": 90, "mergedAt": iso(30), "body": "Fixes #4"}]); hub.fail_close = True; line_, _ = upkeep(hub)
assert "closed 0 stale" in line_ and HS.actions(HL.read()) == [] and GA.undo(issue=4, gh=gh2, runs=rundir.runs()) == [], HL.read()
print("test_backlog_upkeep: OK")

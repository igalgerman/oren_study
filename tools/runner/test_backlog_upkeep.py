"""#3293 daily backlog upkeep: pure rules + the tick with fakes. Run: python3 tools/runner/test_backlog_upkeep.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import sys, time
from pathlib import Path
sys.argv.append("--dry-run")
import nightly as N
import backlog_upkeep as U

N.STATE = Path(tempfile.mkdtemp()) / "nightly.state.json"
NOW = time.mktime((2026, 12, 11, 8, 0, 0, 0, 0, -1))
def iso(age_h): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - age_h * 3600))
def I(n, labels=(), title=None, age_h=5, body=""): return {"number": n, "title": title or f"t{n}", "labels": list(labels), "createdAt": iso(age_h), "body": body}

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
r = U.tick(NOW, send, lambda *a: alarms.append(a), logs.append, lanes=6, hour=7)
assert r, logs
assert r.startswith("BACKLOG UPKEEP"), r
assert closed == ["4"], closed
assert any(w == "inbox" and "#1" in t for w, t in sent), sent
assert any(w == "orchestrator" and "ready" in t for w, t in sent), sent     # 1 ready < 12
assert N.load_state()["upkeep_day"] == "2026-12-11"
assert U.tick(NOW + 60, send, lambda *a: alarms.append(a), logs.append, lanes=6, hour=7) is None   # once a day
assert alarms == []
N.save_state({"upkeep_at": NOW - 27 * 3600})
U.tick(NOW, send, lambda *a: alarms.append(a), logs.append, lanes=6, hour=23)             # before the hour, but 26 h missed
assert len(alarms) == 1 and alarms[0][0] == "BACKLOG-UPKEEP-IDLE", alarms
# never ran: the first tick seeds the 26 h clock, so a hook that never gets due still alarms later
N.save_state({}); al = []
U.tick(NOW, send, lambda *a: al.append(a), logs.append, lanes=6, hour=23)
assert N.load_state()["upkeep_at"] == NOW and al == []
U.tick(NOW + 27 * 3600, send, lambda *a: al.append(a), logs.append, lanes=6, hour=30)
assert len(al) == 1, al
print("test_backlog_upkeep: OK")

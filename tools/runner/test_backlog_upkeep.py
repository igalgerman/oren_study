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
prs = [{"number": 90, "mergedAt": iso(30), "body": "Fixes igalgerman/oren_study#4\nCloses #5, fixes #6 and Fixes #7"},
       {"number": 91, "mergedAt": iso(2), "body": "Fixes #8"}]
iss = [I(4), I(5, ["owner-order"]), I(6, ["core"]), I(7, ["ready-for-human"]), I(8)]
got = U.merged_fixes(iss, prs, NOW)
assert got == [(4, 90)], got

# duplicates: the same normalized title, the newer one closes (never owner-labelled)
iss = [I(10, title="Fix  the Login", age_h=9), I(11, title="fix the login", age_h=2), I(12, ["owner-order"], title="fix the login", age_h=1), I(13, title="other")]
assert U.duplicates(iss) == [(11, 10)], U.duplicates(iss)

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
print("test_backlog_upkeep: OK")

# #3572: the outgoing control session is archived at a handover, only when safe: python tools/runner/test_3572_archive_old.py
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archive_old as A

def run(old, live, ask=False, rc=0, archive_cmd="x {session}"):
    calls, logs, alarms = [], [], []
    d = dict(archive=lambda s: (calls.append(s), (rc, "boom" if rc else "ok"))[1], has_question=lambda role: ask, log=logs.append, alarm=alarms.append, now=lambda: 1796990400)
    if archive_cmd is None: d.pop("archive")
    return A.archive_outgoing("inbox", old, live, d), calls, logs, alarms

OLD = {"session": "s-old", "title": "x-inbox-1101-0900", "addr": "t:1", "status": "idle"}
NEW = {"address": "t:2", "state": "live", "status": "idle"}

# a fake handover archives exactly the outgoing session
r, calls, logs, alarms = run(OLD, [NEW])
assert r == "archived" and calls == ["s-old"] and len(logs) == 1 and "inbox" in logs[0] and OLD["title"] in logs[0] and not alarms, (r, calls, logs, alarms)
# the successor must be live and a different terminal: a single live session is never archived
for live in ([], [{"address": "t:1", "state": "live"}], [{"address": "t:2", "state": "finished"}]):
    r, calls, logs, alarms = run(OLD, live); assert r == "skipped" and calls == [], (live, r, calls)
# the outgoing session still working, or an unanswered owner question: not archived
r, calls, *_ = run({**OLD, "status": "working"}, [NEW]); assert r == "skipped" and calls == []
r, calls, *_ = run(OLD, [NEW], ask=True); assert r == "skipped" and calls == []
# no session id recorded: nothing to archive
r, calls, *_ = run({**OLD, "session": ""}, [NEW]); assert r == "skipped" and calls == []
# archive fails: one alarm line, no crash
r, calls, logs, alarms = run(OLD, [NEW], rc=1); assert r == "failed" and len(alarms) == 1 and "inbox" in alarms[0], (r, alarms)
# no way to archive configured: an alarm, never a guess
r, calls, logs, alarms = run(OLD, [NEW], archive_cmd=None); assert r == "failed" and len(alarms) == 1
# the command builder: only {session} is filled, empty = none
assert A.archive_fn("") is None
assert A.archive_fn("true {session}", run=lambda a: (0, "")) is not None
got = []; A.archive_fn("tool arch {session}", run=lambda a: (got.append(a), (0, ""))[1])("s9"); assert got == [["tool", "arch", "s9"]], got
print("ok")

# wired into refresh(): the old session is read before the kill, archived after the restart; a failing archive never fails the refresh
import recover as rc, tempfile, time as _t
from pathlib import Path
def fake(rcode=0, archive_rc=None):
    tmp = Path(tempfile.mkdtemp()); live = tmp / "inbox-state.md"; live.write_text("old"); calls = []; terms = [{"address": "t:1", "state": "live", "status": "idle"}]
    def hc(*a):
        calls.append(a)
        if a[0] == "kill": terms[:] = [{"address": "t:2", "state": "live", "status": "idle"}]
        return 0, "HANDOFF SAVED" if a[0] == "read" else ""
    arch = []
    d = dict(hc=hc, find=lambda r: terms[0], start=lambda r: rcode, live_file=live, queue="", patterns=None, wait_min=1, now=_t.time, sleep=lambda s: live.write_text("new"),
             tell=lambda *a: None, log=lambda m: None, state_file=tmp / "h.json",
             outgoing=lambda r, t: {"session": "s-old", "title": "T", "addr": t["address"], "status": t["status"]},
             archive_old=lambda old, lv: arch.append((old["session"], lv)))
    return d, arch
d, arch = fake(); r, _ = rc.refresh("inbox", d); assert r == 0 and arch == [("s-old", [{"address": "t:2", "state": "live", "status": "idle"}])], (r, arch)
d, arch = fake(rcode=1); r, _ = rc.refresh("inbox", d); assert r == 1 and arch == [], "failed start: nothing archived"
d, arch = fake(); d["archive_old"] = lambda *a: 1 / 0; r, _ = rc.refresh("inbox", d); assert r == 0
print("ok wired")

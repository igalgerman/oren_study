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

# #3572 fix round: a POSTED, unanswered owner question of the role blocks the archive (fail closed when unreadable)
import owner_q
class _R: pass
_st, _qc, _oq = owner_q._state, owner_q.question_comments, owner_q.open_questions
owner_q._state = lambda: {"pending": []}
owner_q.question_comments = lambda gh=None: [{"body": "x"}]
owner_q.open_questions = lambda cs: [{"key": "k", "window": "inbox", "source": "inbox"}]
assert rc._open_question(_R(), "inbox") is True, "posted + unanswered: not archived"
owner_q.open_questions = lambda cs: [{"key": "k", "window": "#12", "source": "orchestrator"}]
assert rc._open_question(_R(), "inbox") is False and rc._open_question(_R(), "orchestrator") is True, "source window counts too"
owner_q.open_questions = lambda cs: []; assert rc._open_question(_R(), "inbox") is False
owner_q._state = lambda: {"pending": [{"window": "inbox"}]}; assert rc._open_question(_R(), "inbox") is True, "queued"
owner_q._state = lambda: {"pending": []}; owner_q.question_comments = lambda gh=None: None; assert rc._open_question(_R(), "inbox") is True, "unreadable: fail closed"
owner_q._state, owner_q.question_comments, owner_q.open_questions = _st, _qc, _oq

# recover(): a dead role started again -> the previous (dead) session is archived after the restart, read BEFORE the start
def rec_d(start_rc=0):
    seq, arch = [], []
    ts = [{"name": "inspector", "state": "live", "address": "t:9", "status": "idle", "labels": {"name": "inspector"}}]
    d = dict(spaces=lambda: {"oren": "s1"}, control_space="oren", worker_space="oren", terminals=lambda: ts,
             start=lambda name, sid: (seq.append(("start", name)), start_rc)[1],
             outgoing=lambda r, t: (seq.append(("outgoing", r)), {"session": "s-" + r, "title": "T", "addr": "", "status": ""})[1],
             archive_old=lambda r, old, lv: arch.append((r, old["session"], len(lv))))
    return d, seq, arch
d, seq, arch = rec_d(); lines = []; rc.start_tabs(d, lines)
assert [x for x in arch] == [("orchestrator", "s-orchestrator", 0), ("inbox", "s-inbox", 0), ("executor", "s-executor", 0)], arch   # inspector was live: untouched
assert seq.index(("outgoing", "inbox")) < seq.index(("start", "inbox")), "old session read before the start"
d, seq, arch = rec_d(start_rc=1); rc.start_tabs(d, []); assert arch == [], "failed start: nothing archived"

# the alarm to the orchestrator is once per role per day; the journal line every time
sent, jl = [], []
class R2: RUNS = Path(tempfile.mkdtemp()); hc = staticmethod(lambda *a, **k: sent.append(a))
rc._alarm_daily(R2, "inbox", "m1", jl.append, now=10**9); rc._alarm_daily(R2, "inbox", "m2", jl.append, now=10**9 + 1000); rc._alarm_daily(R2, "inbox", "m3", jl.append, now=10**9 + 86401)
assert jl == ["m1", "m2", "m3"] and [a[2] for a in sent] == ["m1", "m3"], sent

# owner script: --check changes nothing, unknown flag exit 2, writes archive_cmd with backup, undo, refuses without {session}
import importlib.util, json, subprocess
HERE = Path(__file__).resolve().parents[1]; SC = HERE / "owner_scripts" / "3572_archive_cmd.py"
sp = importlib.util.spec_from_file_location("o3572", SC); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
root = Path(tempfile.mkdtemp()); (root / "tools" / "runner").mkdir(parents=True); bk = Path(tempfile.mkdtemp()) / "b"
assert subprocess.run([sys.executable, str(SC), "--nope"], capture_output=True).returncode == 2
assert S.main(check=True, cmd="x {session}", root=root, backup_dir=bk) == 0 and not (root / S.LOCAL).exists() and not bk.exists()
assert S.main(cmd="x", root=root, backup_dir=bk) == 1 and not (root / S.LOCAL).exists(), "no {session}: nothing changed"
assert S.main(cmd="x {session}", root=root, backup_dir=bk) == 0 and 'archive_cmd = "x {session}"' in (root / S.LOCAL).read_text() and (bk / "config.local.toml").exists()
assert S.main(cmd="y {session}", root=root, backup_dir=bk) == 1, "already set"
assert S.main(undo=True, root=root, backup_dir=bk) == 0 and "archive_cmd" not in (root / S.LOCAL).read_text()
reg = [x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text())["scripts"] if x["id"] == "3572"][0]
assert reg["file"] == SC.name and reg["status"] == "pending" and reg["kind"] == "owner-only"
seed = [x for x in json.loads((Path(__file__).parent / "owner_todo_seed.json").read_text(encoding="utf-8")) if x.get("issue") == 3572][0]
assert 1 <= len(seed["steps_he"]) <= 3 and seed["check"] == "archive-cmd"
print("ok fix round")

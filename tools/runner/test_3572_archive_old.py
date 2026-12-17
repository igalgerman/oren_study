# #3572: the outgoing control session is archived after a handover, only when it is safe. Run: python3 tools/runner/test_3572_archive_old.py
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archive_old as A

OLD = {"session": "s-old", "title": "px-inbox-1112-0900", "addr": "t:1"}
NEW = {"address": "t:2", "state": "live", "status": "idle", "name": "inbox", "argv": ["claude", "--remote-control", "px-inbox-1112-1100"]}

def run(old, terms, ask=False, rc=0, way=True):
    calls, journal, alarms, logs = [], [], [], []
    d = dict(archive=lambda o: (calls.append(o["session"]), (rc, "boom" if rc else "ok"))[1], has_question=lambda role: ask,
             journal=lambda event, severity, detail: journal.append((event, severity, detail)), alarm=lambda subject, text: alarms.append((subject, text)), log=logs.append)
    if not way: d.pop("archive")
    return A.archive_outgoing("inbox", old, terms, d), calls, journal, alarms

# a fake handover archives exactly the outgoing session, with ONE journal line (role, old title, info) and no alarm
r, calls, journal, alarms = run(OLD, [NEW, {**NEW, "address": "t:7", "name": "orchestrator", "argv": []}])
assert r == "archived" and calls == ["s-old"] and not alarms, (r, calls, alarms)
assert len(journal) == 1 and journal[0][0] == "control_session_archived" and journal[0][1] == "info", journal
assert journal[0][2]["role"] == "inbox" and journal[0][2]["title"] == "inbox-1112-0900", journal   # the title without its prefix (the journal refuses private names)

# never the only live session: no live successor of the role, the successor is the old terminal, or it carries the same title
for terms in ([], [{**NEW, "state": "finished"}], [{**NEW, "name": "inspector"}], [{**NEW, "argv": ["claude", "--remote-control", OLD["title"]]}],
              [{**NEW, "address": "t:1", "argv": []}]):
    r, calls, journal, alarms = run(OLD, terms)
    assert r == "skipped" and calls == [] and not alarms and not journal, (terms, r, calls)
# the successor got the old terminal's address again (its own title shows it is new): still archived
r, calls, *_ = run(OLD, [{**NEW, "address": "t:1"}]); assert r == "archived" and calls == ["s-old"], r
# never while the old session still runs (its terminal is still live: working, blocked or idle)
for st in ("working", "blocked", "idle"):
    r, calls, *_ = run(OLD, [NEW, {"address": "t:1", "state": "live", "status": st, "name": "inbox-old"}]); assert r == "skipped" and calls == [], st
# never with an unanswered owner question of the role
r, calls, *_ = run(OLD, [NEW], ask=True); assert r == "skipped" and calls == []
# nothing to name the old session by: nothing archived
r, calls, *_ = run({**OLD, "session": "", "title": ""}, [NEW]); assert r == "skipped" and calls == []

# the archive fails: one warn line in the journal and one alarm naming the role, no crash
r, calls, journal, alarms = run(OLD, [NEW], rc=1)
assert r == "failed" and calls == ["s-old"] and len(alarms) == 1 and alarms[0][0] == "inbox" and "boom" in alarms[0][1], alarms
assert [j[:2] for j in journal] == [("control_session_archive_failed", "warn")] and journal[0][2]["title"] == "inbox-1112-0900", journal
# no way to archive is configured: a warn line in the journal, never a guess and no orchestrator alarm (nobody can act on it)
r, calls, journal, alarms = run(OLD, [NEW], way=False)
assert r == "failed" and calls == [] and not alarms and journal[0][:2] == ("control_session_archive_failed", "warn") and journal[0][2]["reason"] == "no archive way configured", journal
print("ok rule")

# the archive command: config archive_cmd is an argv list; {session} and {title} are filled; empty = no way; a missing value = nothing runs
assert A.archive_fn([]) is None and A.archive_fn("") is None
got = []; fake = lambda a: (got.append(a), (0, ""))[1]
assert A.archive_fn(["tool", "archive", "--title", "{title}", "{session}"], run=fake)(OLD) == (0, "") and got == [["tool", "archive", "--title", "px-inbox-1112-0900", "s-old"]], got
got.clear(); rc, out = A.archive_fn(["tool", "{title}"], run=fake)({"session": "s-old", "title": ""}); assert rc == 1 and "title" in out and got == [], (rc, out, got)
got.clear(); A.archive_fn("tool arch {session}", run=fake)(OLD); assert got == [["tool", "arch", "s-old"]], got
print("ok command")

# wired into refresh(): the outgoing session is read BEFORE the kill and archived only AFTER a successful restart; an archive error never fails the refresh
import time as _t
from pathlib import Path
import recover as rc
def refresh_d(start_rc=0):
    tmp = Path(tempfile.mkdtemp()); live = tmp / "inbox-state.md"; live.write_text("old"); seq = []
    def hc(*a):
        seq.append(a[0])
        if a[0] == "send": live.write_text("new")
        return 0, ""
    d = dict(hc=hc, find=lambda r: {"address": "t:1", "status": "idle"}, start=lambda r: (seq.append("start"), start_rc)[1], live_file=live, queue="", patterns=[],
             wait_min=1, now=_t.time, sleep=lambda s: None, tell=lambda *a: None, log=lambda m: None, state_file=tmp / "h.json",
             outgoing=lambda r, t: (seq.append("outgoing"), {"session": "s-old", "title": "T", "addr": t["address"]})[1],
             archive_old=lambda r, old: seq.append(("archive", r, old["session"], old["addr"])))
    return d, seq
d, seq = refresh_d(); r, _ = rc.refresh("inbox", d)
assert r == 0 and seq.index("outgoing") < seq.index("kill") < seq.index("start") < seq.index(("archive", "inbox", "s-old", "t:1")), seq
d, seq = refresh_d(start_rc=1); r, _ = rc.refresh("inbox", d); assert r == 1 and not [x for x in seq if x[0] == "archive"], "failed start: nothing archived"
d, seq = refresh_d(); d["archive_old"] = lambda *a: 1 / 0; r, _ = rc.refresh("inbox", d); assert r == 0, "an archive error never fails the refresh"
d, seq = refresh_d(); d.pop("outgoing"); d.pop("archive_old"); assert rc.refresh("inbox", d)[0] == 0, "callers without the archive keys work as before"
print("ok refresh")

# recover(): a dead role is started again -> its previous session is read BEFORE the start and archived after a successful start; a live role is untouched
def rec_d(start_rc=0):
    seq = []
    ts = [{"name": "inspector", "state": "live", "address": "t:9", "status": "idle"}]
    d = dict(spaces=lambda: {"ctl": "s1"}, control_space="ctl", worker_space="ctl", terminals=lambda: ts,
             start=lambda name, sid: (seq.append(("start", name)), start_rc)[1],
             outgoing=lambda r, t: (seq.append(("outgoing", r, t)), {"session": "s-" + r, "title": "T", "addr": ""})[1],
             archive_old=lambda r, old: seq.append(("archive", r, old["session"])))
    return d, seq
d, seq = rec_d(); rc.start_tabs(d, [])
assert [x for x in seq if x[0] == "archive"] == [("archive", r, "s-" + r) for r in ("orchestrator", "inbox", "executor")], seq   # inspector was live: untouched
assert seq.index(("outgoing", "inbox", None)) < seq.index(("start", "inbox")) < seq.index(("archive", "inbox", "s-inbox")), seq
d, seq = rec_d(start_rc=1); rc.start_tabs(d, []); assert not [x for x in seq if x[0] == "archive"], "failed start: nothing archived"
d, seq = rec_d(); d["archive_old"] = lambda *a: 1 / 0; lines = []; rc.start_tabs(d, lines); assert sum(l.startswith("started ") for l in lines) == 3, lines
print("ok recover")

# overlap hand-over: the outgoing session is read at the name swap (before the new copy is recorded) and archived when the old copy is closed;
# the close of a fresh copy that never came up archives nothing
import json, overlap as O
def ov_io(names, seq, starting=()):
    return dict(find=lambda n: names.get(n), status=lambda a: "starting" if a in starting else "idle", busy=lambda r, a: False, mtime=lambda r: 2e9, owner_age=lambda r: None, tokens=lambda r: 1, limit=lambda r: 10,
                send=lambda a, t: seq.append(("send", a)), spawn=lambda r: "s-new", rename=lambda a, n: (seq.append(("rename", a, n)), names.update({n: a}))[1],
                close=lambda a: seq.append(("close", a)), alarm=lambda r, t: seq.append(("alarm",)), record=lambda r, sid: seq.append(("record", sid)), hpy="h", sd="s",
                outgoing=lambda r, a: (seq.append(("outgoing", a)), {"session": "s-old", "title": "T", "addr": a})[1],
                archive_old=lambda r, old: seq.append(("archive", r, old["session"], old["addr"])))
def ov_tick(st, names, seq, now, starting=()):
    sf = Path(tempfile.mkdtemp()) / "h.json"; sf.write_text(json.dumps({"_overlap": {"inbox": st}}))
    O.tick(dict(roles=["inbox"], live={"inbox": names.get("inbox")}, cfg={"handoff_overlap": True}, now=now, state_file=sf, io=ov_io(names, seq, starting), log=lambda m: None))
    return json.loads(sf.read_text())["_overlap"].get("inbox", {})
seq = []; names = {"inbox": "a-old", "inbox-next": "a-new"}
st = ov_tick({"phase": "ready", "since": 1e9, "new_sid": "s-new"}, names, seq, 1e9 + 10)
assert seq.index(("outgoing", "a-old")) < seq.index(("record", "s-new")) and st["outgoing"]["session"] == "s-old" and not [x for x in seq if x[0] == "archive"], (seq, st)
names = {"inbox-old": "a-old", "inbox": "a-new"}; seq = []
st = ov_tick(st, names, seq, 2e9 + 10)
assert seq.index(("close", "a-old")) < seq.index(("archive", "inbox", "s-old", "a-old")) and st.get("phase") == "idle", seq
seq = []; st = ov_tick({"phase": "spawning", "since": 1.0, "outgoing": {"session": "s-x"}}, {"inbox": "a-old", "inbox-next": "a-new"}, seq, 1e9, starting=("a-new",))
assert ("close", "a-new") in seq and not [x for x in seq if x[0] == "archive"], seq
print("ok overlap")

# the PC glue: the outgoing session comes from control_sessions.json (id + the Remote Control title recorded at start) or, when the old terminal
# is known, from its own argv; the archive line lands in the REAL factory journal (role, old title without its prefix, event time)
import factory_journal as FJ, owner_q, alerts
class FakeR:
    RUNS = Path(tempfile.mkdtemp()); CFG = {"archive_cmd": []}; TERMS = []
    hc_json = staticmethod(lambda *a, **k: {"terminals": FakeR.TERMS})
rc.record_session(FakeR.RUNS, "inbox", "s-old", "/cwd", title="px-inbox-1112-0900")
assert rc._outgoing(FakeR, "inbox", None) == {"session": "s-old", "title": "px-inbox-1112-0900", "addr": ""}
assert rc._outgoing(FakeR, "inbox", {"address": "t:1", "argv": ["claude", "--remote-control", "px-inbox-1112-0800"]})["title"] == "px-inbox-1112-0800"
assert rc._outgoing(FakeR, "executor", None) == {"session": "", "title": "", "addr": ""}, "never recorded: nothing to archive"

_oq = (owner_q._read_state, owner_q.question_comments, owner_q.open_questions)
owner_q._read_state = lambda: ({"pending": []}, True); owner_q.question_comments = lambda gh=None: [{"body": "x"}]; owner_q.open_questions = lambda cs: []
sent = []; _ra = alerts.raise_alarm; alerts.raise_alarm = lambda rule, subject, text, **k: sent.append((rule, subject, text))
FakeR.TERMS = [NEW]; ok = []
FakeR.CFG = {"cloud_archive": True, "archive_cmd": ["tool", "{title}"]}
import archive_old; _fn = archive_old.archive_fn; archive_old.archive_fn = lambda cmd, run=None: _fn(cmd, run=lambda a: (ok.append(a), (0, ""))[1])
assert rc._archive_old(FakeR, "inbox", OLD) == "archived" and ok == [["tool", "px-inbox-1112-0900"]], ok
ev = FJ.read(event="control_session_archived")
assert len(ev) == 1 and ev[0]["detail"] == {"role": "inbox", "title": "inbox-1112-0900"} and ev[0]["severity"] == "info" and ev[0]["ts"] > 0, ev
archive_old.archive_fn = lambda cmd, run=None: _fn(cmd, run=lambda a: (1, "denied"))
assert rc._archive_old(FakeR, "inbox", OLD) == "failed" and sent and sent[-1][:2] == ("ARCHIVE-FAILED", "inbox"), sent
assert FJ.read(event="control_session_archive_failed")[-1]["severity"] == "warn"
FakeR.CFG = {"cloud_archive": True}; n = len(sent); assert rc._archive_old(FakeR, "inbox", OLD) == "failed" and len(sent) == n, "no way configured: journal only"
# an open owner question of the role (queued, or posted and unanswered by window or asking source), or an unreadable store: nothing archived
FakeR.CFG = {"cloud_archive": True, "archive_cmd": ["tool", "{title}"]}; ok.clear(); archive_old.archive_fn = lambda cmd, run=None: _fn(cmd, run=lambda a: (ok.append(a), (0, ""))[1])
for st, cs, oq in ((({"pending": [{"window": "inbox"}]}, True), [], []), (({"pending": []}, True), [{"body": "x"}], [{"window": "inbox", "source": "inbox"}]),
                   (({"pending": []}, True), [{"body": "x"}], [{"window": "#12", "source": "inbox"}]), (({"pending": []}, True), None, []), (({}, False), [], [])):
    owner_q._read_state = lambda st=st: st; owner_q.question_comments = lambda gh=None, cs=cs: cs; owner_q.open_questions = lambda c, oq=oq: oq
    assert rc._open_question(FakeR, "inbox") is True and rc._archive_old(FakeR, "inbox", OLD) == "skipped", (st, cs, oq)
owner_q.open_questions = lambda c: [{"window": "orchestrator", "source": "orchestrator"}]; owner_q.question_comments = lambda gh=None: []; owner_q._read_state = lambda: ({"pending": []}, True)
assert rc._open_question(FakeR, "inbox") is False, "another role's question does not block"
assert ok == [], "nothing ran while a question was open"
owner_q._read_state, owner_q.question_comments, owner_q.open_questions = _oq; alerts.raise_alarm = _ra; archive_old.archive_fn = _fn
print("ok glue")

# #3617: the real archive path is OFF by default (config cloud_archive = false) and switched on by ONE config line; off = nothing runs, no journal line, no alarm
import tomllib
assert tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))["cloud_archive"] is False, "off by default in config.toml"
r, calls, journal, alarms = run(OLD, [NEW]); d_off = dict(archive=lambda o: calls.append(o["session"]) or (0, ""), has_question=lambda role: False, journal=lambda *a: journal.append(a), alarm=lambda *a: alarms.append(a), log=lambda m: None, enabled=False)
calls.clear(); journal.clear(); assert A.archive_outgoing("inbox", OLD, [NEW], d_off) == "skipped" and calls == [] and not journal and not alarms, "off: nothing runs"
d_off["enabled"] = True; assert A.archive_outgoing("inbox", OLD, [NEW], d_off) == "archived" and calls == ["s-old"] and len(journal) == 1, "on: archives with ONE journal line"
n = len(ok); FakeR.CFG = {"archive_cmd": ["tool", "{title}"]}; FakeR.TERMS = [NEW]; ok.clear()
archive_old.archive_fn = lambda cmd, run=None: _fn(cmd, run=lambda a: (ok.append(a), (0, ""))[1])
assert rc._archive_old(FakeR, "inbox", OLD) == "skipped" and ok == [], "config without cloud_archive: the command never runs"
FakeR.CFG = {"cloud_archive": False, "archive_cmd": ["tool", "{title}"]}; assert rc._archive_old(FakeR, "inbox", OLD) == "skipped" and ok == []
archive_old.archive_fn = _fn
print("ok off by default")

# owner script (no scripted archive way on the PC): --check changes nothing, unknown flag exit 2, sets archive_cmd in config.local.toml with a backup, undo
import importlib.util, subprocess, tomllib
HERE = Path(__file__).resolve().parents[1]; SC = HERE / "owner_scripts" / "3572_archive_cmd.py"
sp = importlib.util.spec_from_file_location("o3572", SC); S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
root = Path(tempfile.mkdtemp()); (root / "tools" / "runner").mkdir(parents=True); loc = root / "tools" / "runner" / "config.local.toml"; bk = Path(tempfile.mkdtemp()) / "b"
loc.write_text("governor_week_stop = 99\n\n[control_models]\ninbox = \"x\"\n", encoding="utf-8"); before = loc.read_text(encoding="utf-8")
assert subprocess.run([sys.executable, str(SC), "--nope"], capture_output=True).returncode == 2
cmd = ["C:\\tools\\arch.exe", "--title", "{title}"]
assert S.main(check=True, cmd=cmd, root=root, backup_dir=bk) == 0 and loc.read_text(encoding="utf-8") == before and not bk.exists(), "--check changes nothing"
assert S.main(cmd=["tool", "x"], root=root, backup_dir=bk) == 1 and loc.read_text(encoding="utf-8") == before, "no {session}/{title}: nothing changed"
assert S.main(cmd=[], root=root, backup_dir=bk) == 1 and loc.read_text(encoding="utf-8") == before
assert S.main(cmd=cmd, root=root, backup_dir=bk) == 0 and (bk / "config.local.toml").read_text(encoding="utf-8") == before
got = tomllib.loads(loc.read_text(encoding="utf-8")); assert got["archive_cmd"] == cmd and got["governor_week_stop"] == 99 and got["control_models"] == {"inbox": "x"}, got
assert S.main(cmd=cmd, root=root, backup_dir=bk) == 0, "already done"
assert S.main(cmd=["tool", "{session}"], root=root, backup_dir=bk) == 1 and tomllib.loads(loc.read_text(encoding="utf-8"))["archive_cmd"] == cmd, "another one set: --undo first"
assert S.main(undo=True, root=root, backup_dir=Path(tempfile.mkdtemp()) / "u") == 0 and tomllib.loads(loc.read_text(encoding="utf-8")) == tomllib.loads(before)
assert S.main(undo=True, root=root, backup_dir=bk) == 0, "nothing to undo"
reg = [x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "3572"]
assert len(reg) == 1 and reg[0]["file"] == SC.name and reg[0]["status"] == "standing" and reg[0]["kind"] == "owner-only" and reg[0]["reason"] == "settings", reg
print("ok owner script")

# the watchdog's restart of a dead control role (finished or closed tab) is a handover too: read before the start, archived after a successful start only
sys.argv.append("--dry-run")
import watchdog as W
_o, _a, _s = rc._outgoing, rc._archive_old, rc.start_control
def wd(start_rc):
    seq = []
    W.R.hc = lambda *a, **k: (seq.append(a), (0, '{"state": "live"}' if a[:1] == ("get",) else ""))[1]
    W.log = lambda m: None; W.alarm = lambda *a, **k: None; W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-"))
    W.R.FileLock = lambda n: type("L", (), {"held_by_other": lambda self: False})()
    rc.start_control = lambda R, name, sid=None: (seq.append(("start", name)), start_rc)[1]
    rc._outgoing = lambda R, role, t: (seq.append(("outgoing", role, (t or {}).get("address"))), {"session": "s-" + role, "title": "", "addr": (t or {}).get("address", "")})[1]
    rc._archive_old = lambda R, role, old: seq.append(("archive", role, old["session"], old["addr"]))
    W.check_control([{"name": "inbox", "state": "finished", "address": "t:9"}, {"name": "orchestrator", "state": "live", "address": "t:1"},
                     {"name": "inspector", "state": "live", "address": "t:2"}, {"name": "executor", "state": "live", "address": "t:3"}], now=1000)
    return seq
seq = wd(0)
assert seq.index(("outgoing", "inbox", "t:9")) < seq.index(("start", "inbox")) < seq.index(("archive", "inbox", "s-inbox", "t:9")), seq
seq = wd(1); assert ("start", "inbox") in seq and not [x for x in seq if x[0] == "archive"], seq
rc._outgoing, rc._archive_old, rc.start_control = _o, _a, _s
assert rc._archive_old(FakeR, "executor", {"session": "", "title": "", "addr": ""}) == "skipped", "nothing recorded: skipped without reading the terminals"
print("ok watchdog restart")

"""#4352 task trigger: groups of watched issues and 'Due-task: executor' send ONE TASK each. Run: python3 tools/runner/test_task_trigger.py
Fake gh, fake send, fake alarm: group close, all close, due passed, sent only once, missed = named alarm."""
import os, tempfile; os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys, time
os.environ["OREN_HOME"] = HOME = tempfile.mkdtemp(prefix="home-5203-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import task_trigger as T

local = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
now = local("2026-12-16 10:00")
CFG = {"final_report": "reports/owner-done-1216.md", "groups": {"a": [1, 2], "b": [3]}}
issues = {1: "OPEN", 2: "OPEN", 3: "OPEN"}
extra = []          # more issues (body) for Due-task
def mk_gh():
    def gh(*a):
        if a[:2] == ("issue", "list"):
            return 0, json.dumps([{"number": n, "state": s, "author": {"login": "igalgerman"}, "title": f"t{n}", "body": ""} for n, s in issues.items()] + extra)
        return 1, "bad"
    return gh
sent, alarms, fail = [], [], [False]
def send(to, text):
    if fail[0]: return 1
    sent.append((to, text)); return 0
alarm_text = []
alarm = lambda rule, subject, text: (alarms.append((rule, subject)), alarm_text.append(text))
def run(t, st):
    return T.tick(gh=mk_gh(), send=send, alarm=alarm, now=t, cfg=CFG, st=st)

st = {}
assert run(now, st) == [] and sent == []                       # nothing closed
issues[1] = "CLOSED"; assert run(now, st) == [] and sent == []  # group a not done yet
issues[2] = "CLOSED"
assert run(now, st) == ["group:a"], sent                       # last issue of a closes -> ONE task
assert len(sent) == 1 and sent[0][0] == "executor" and "a" in sent[0][1] and "partial" in sent[0][1].lower()
assert run(now + 60, st) == [] and len(sent) == 1               # only once
st2 = json.loads(json.dumps(st))                                # restart: state survives
assert run(now + 120, st2) == [] and len(sent) == 1
issues[3] = "CLOSED"
assert run(now + 180, st) == ["final"], sent   # all closed -> ONE final; no partial that repeats it (#5203)
fin = [s for _, s in sent if "owner-done-1216" in s]
assert len(fin) == 1 and len(sent) == 2, sent
assert run(now + 240, st) == [] and len(sent) == 2
# state file on disk survives a restart (default state path)
T.tick(gh=mk_gh(), send=send, alarm=alarm, now=now + 300, cfg=CFG)   # loads+saves .runs/task_trigger.json
n = len(sent); T.tick(gh=mk_gh(), send=send, alarm=alarm, now=now + 400, cfg=CFG); assert len(sent) == n, "disk state: once only"

# --- Due-task: executor ---
issues.update({1: "OPEN", 2: "OPEN", 3: "OPEN"})
sent.clear(); st = {}
extra[:] = [{"author": {"login": "igalgerman"}, "number": 9, "state": "OPEN", "title": "re-measure", "body": "x\nDue: 2026-12-20 09:00\nDue-task: executor\n"},
            {"author": {"login": "igalgerman"}, "number": 10, "state": "OPEN", "title": "plain", "body": "Due: 2026-12-18 09:00\n"},                 # no Due-task -> nothing
            {"author": {"login": "igalgerman"}, "number": 11, "state": "OPEN", "title": "future", "body": "Due: 2026-12-30 09:00\nDue-task: executor"}]
assert run(local("2026-12-19 10:00"), st) == [] and sent == []                   # time not passed
assert run(local("2026-12-20 09:05"), st) == ["due:9:2026-12-20 09:00"] and len(sent) == 1 and "#9" in sent[0][1]
assert run(local("2026-12-20 10:00"), st) == [] and len(sent) == 1               # once
# PC was off: the next pass sends it
sent.clear(); st = {}
assert run(local("2026-12-21 08:00"), st) == ["due:9:2026-12-20 09:00"] and len(sent) == 1

# --- missed = named alarm: a send that fails for more than 2 h raises ONE alarm ---
sent.clear(); alarms.clear(); st = {}; fail[0] = True
t0 = local("2026-12-20 09:05")
run(t0, st); assert alarms == [], alarms                         # first failure: retry next pass
run(t0 + 3600, st); assert alarms == []
run(t0 + 2 * 3600 + 1, st); assert alarms == [("TASK-TRIGGER-MISSED", "due:9:2026-12-20 09:00")], alarms
run(t0 + 3 * 3600, st); assert len(alarms) == 1, "one alarm per event"
fail[0] = False
assert run(t0 + 4 * 3600, st) == ["due:9:2026-12-20 09:00"] and len(sent) == 1   # retried and delivered

# --- #4370: the pass itself cannot run for 2 h -> ONE named alarm with the reason; a good pass clears it ---
alarms.clear(); sent.clear(); st = {}
def bad_gh(*a): return 1, "gh: connection refused"
def boom_gh(*a): raise RuntimeError("kaboom")
q0 = local("2026-12-22 09:00")
T.tick(gh=bad_gh, send=send, alarm=alarm, now=q0, cfg=CFG, st=st); assert alarms == []
T.tick(gh=bad_gh, send=send, alarm=alarm, now=q0 + 3600, cfg=CFG, st=st); assert alarms == []
assert T.tick(gh=bad_gh, send=send, alarm=alarm, now=q0 + 2 * 3600 + 1, cfg=CFG, st=st) is None
assert [a[0] for a in alarms] == ["TASK-TRIGGER-PASS-FAILED"] and "connection refused" in alarm_text[-1], (alarms, alarm_text)
T.tick(gh=bad_gh, send=send, alarm=alarm, now=q0 + 3 * 3600, cfg=CFG, st=st); assert len(alarms) == 1, "one alarm"
assert T.tick(gh=mk_gh(), send=send, alarm=alarm, now=q0 + 4 * 3600, cfg=CFG, st=st) is not None
assert "fail_since" not in st and "fail_alarmed" not in st, st      # a good pass clears the state
T.tick(gh=bad_gh, send=send, alarm=alarm, now=q0 + 5 * 3600, cfg=CFG, st=st); assert len(alarms) == 1   # a new failure starts a new 2 h clock
# an exception in the pass counts the same, with its text as the reason
alarms.clear(); st = {}
T.tick(gh=boom_gh, send=send, alarm=alarm, now=q0, cfg=CFG, st=st)
T.tick(gh=boom_gh, send=send, alarm=alarm, now=q0 + 2 * 3600 + 1, cfg=CFG, st=st)
assert [a[0] for a in alarms] == ["TASK-TRIGGER-PASS-FAILED"] and "kaboom" in alarm_text[-1], (alarms, alarm_text)

# --- #5068: `hand` issues. With a Due line = waiting before it, the executor at it (the existing due key, no second message); without = ONE at a time ---
sent.clear(); alarms.clear(); st = {}; extra[:] = [
    {"author": {"login": "igalgerman"}, "number": 20, "state": "OPEN", "title": "hand with a due time", "body": "x\nDue: 2026-12-24 10:00\n", "labels": ["hand", "ready-for-agent"]},
    {"author": {"login": "igalgerman"}, "number": 21, "state": "OPEN", "title": "hand p2", "body": "plain", "labels": ["hand", "ready-for-agent", "P2"]},
    {"author": {"login": "igalgerman"}, "number": 22, "state": "OPEN", "title": "hand p1", "body": "plain", "labels": ["hand", "ready-for-agent", "P1"]},
    {"author": {"login": "igalgerman"}, "number": 23, "state": "OPEN", "title": "owner step", "body": "plain", "labels": ["manual", "ready-for-agent"]},
    {"author": {"login": "igalgerman"}, "number": 24, "state": "OPEN", "title": "hand blocked", "body": "Blocked by: #22", "labels": ["hand", "ready-for-agent"]},
    {"author": {"login": "igalgerman"}, "number": 25, "state": "OPEN", "title": "hand not ready", "body": "plain", "labels": ["hand"]}]
h0 = local("2026-12-23 10:00")
assert run(h0, st) == ["hand:22"] and len(sent) == 1 and "#22" in sent[0][1] and sent[0][0] == "executor", (sent, st)      # P1 first; manual, blocked, not ready, Due: never
assert run(h0 + 60, st) == [] and len(sent) == 1, "one at a time: 22 is still open"
extra[2]["state"] = "CLOSED"
assert run(h0 + 120, st) == [] and len(sent) == 1, "the gap between two is 30 min"
assert run(h0 + 1900, st) == ["hand:21"] and "#21" in sent[1][1], sent       # 22 closed, gap over: the next one (24 is blocked by 22 closed: waits for its own pass)
assert run(h0 + 4000, st) == [] , "21 is still open"
extra[1]["state"] = "CLOSED"
assert run(h0 + 8000, st) == ["hand:24"], sent                                 # its blocker is closed now
assert run(local("2026-12-24 09:00"), st) == [] and not any("#20" in t for _, t in sent), "before its Due time it waits, it is not idle and not sent"
extra[3:5] = [dict(extra[3], state="CLOSED"), dict(extra[4], state="CLOSED")]
assert run(local("2026-12-24 10:05"), st) == ["due:20:2026-12-24 10:00"] and len(sent) == 4 and "#20" in sent[-1][1], sent   # the one due message, not a hand message
assert run(local("2026-12-24 11:30"), st) == [] and len(sent) == 4
# an owner worker with a live tab gets nothing
import json as _j, os as _o
_o.makedirs(RUNS, exist_ok=True); open(_o.path.join(RUNS, "owner_task.json"), "w", encoding="utf-8").write(_j.dumps({"workers": [{"issue": 30, "state": "live"}]}))
extra[:] = [{"author": {"login": "igalgerman"}, "number": 30, "state": "OPEN", "title": "owner worker", "body": "plain", "labels": ["hand", "ready-for-agent"]}]
sent.clear(); st = {}
assert run(local("2026-12-25 10:00"), st) == [] and sent == [], "a live owner worker has it"
extra[:] = []

# --- #5203: no task asks for a relay or a NEEDS YOU line; the report is a private file, sent nowhere (#5270); the executor closes to the watchdog ---
issues.update({1: "OPEN", 2: "OPEN", 3: "OPEN"}); sent.clear(); st = {}
def run_d(t): return T.tick(gh=mk_gh(), send=send, alarm=alarm, now=t, cfg=CFG, st=st)
d0 = local("2026-12-26 10:00")
extra[:] = [{"author": {"login": "igalgerman"}, "number": 9, "state": "OPEN", "title": "re-measure", "body": "Due: 2026-12-26 09:00\nDue-task: executor"}]
issues[1] = issues[2] = "CLOSED"
assert run_d(d0) == ["group:a", "due:9:2026-12-26 09:00"], sent
for _, t in sent:
    assert "do not message the inspector" in t.lower() and "msg.py send watchdog RESULT" in t and "Dot route" not in t, t
    assert "NEEDS YOU:" not in t and "NEEDS OWNER:" not in t, t
reports = os.path.join(HOME, "reports")
assert all(os.path.join(reports, f) in t for f, (_, t) in zip(("partial-a.md", "due-9-2026-12-26.md"), sent)), sent
extra[:] = []
# the final report task still comes, and no report text is queued for Slack
issues[3] = "CLOSED"; assert run_d(d0 + 180) == ["final"], sent
assert "never to Slack" in sent[-1][1], sent
os.makedirs(reports, exist_ok=True); open(os.path.join(reports, "owner-done-1216.md"), "w", encoding="utf-8").write("all done")
import slack_io as SIO
run_d(d0 + 240); assert SIO._outbox() == [], "no report is queued for Slack"
# a partial report does not repeat an issue an earlier report already covered
CFG2 = {"final_report": "x/f.md", "groups": {"a": [1, 2], "c": [2, 4], "d": [1]}}
issues.update({1: "CLOSED", 2: "CLOSED", 4: "OPEN", 5: "OPEN"}); CFG2["groups"]["z"] = [5]; sent.clear(); st = {"sent": {"group:a": d0}}
assert T.tick(gh=mk_gh(), send=send, alarm=alarm, now=d0, cfg=CFG2, st=st) == [] and sent == [], (sent, "d holds only reported issues")
assert "group:d" in st["sent"]
issues[4] = "CLOSED"
assert T.tick(gh=mk_gh(), send=send, alarm=alarm, now=d0, cfg=CFG2, st=st) == ["group:c"]
assert "#4" in sent[0][1] and "#2" not in sent[0][1], sent
del issues[4], issues[5]

# #5203 two items queued within one millisecond (two Dot replies) never share a file name
real_time = time.time; time.time = lambda: d0
try:
    for n in ("one", "two"): SIO.queue_as({"op": "reply", "text": n}, "inspector")
finally: time.time = real_time
assert sorted(i["text"] for i in SIO._outbox()) == ["one", "two"]

# --- #5203 Acceptance 3: a report the owner asked for (the final one, or an issue with the line 'Report-to: owner') reaches the inspector for his chat; every other report stays quiet ---
import re as _re
import inspector_notes, inspector_queue, msg
ASKED = _re.compile(r'msg\.py send inspector RESULT "(OWNER REPORT: [^"]+)" --re <this task id>')
issues.update({1: "CLOSED", 2: "CLOSED", 3: "OPEN"}); sent.clear(); st = {}
r0 = local("2026-12-27 10:00")
extra[:] = [{"number": 40, "author": {"login": "igalgerman"}, "state": "OPEN", "title": "asked", "body": "x\nDue: 2026-12-27 09:00\nDue-task: executor\nReport-to: owner\n"},
            {"number": 41, "author": {"login": "igalgerman"}, "state": "OPEN", "title": "quiet", "body": "Due: 2026-12-27 09:00\nDue-task: executor\nthe report to: owner is not a line of its own"},
            {"number": 42, "author": {"login": "igalgerman"}, "state": "OPEN", "title": "hand asked", "body": "Report-to: owner", "labels": ["hand", "ready-for-agent"]}]
assert run(r0, st) == ["group:a", "due:40:2026-12-27 09:00", "due:41:2026-12-27 09:00", "hand:42"], sent
partial, asked, quiet, hand = [t for _, t in sent]
issues[3] = "CLOSED"; extra[2]["state"] = "CLOSED"; assert run(r0 + 60, st) == ["final"], sent
final = sent[-1][1]
for t in (asked, hand, final):
    assert ASKED.search(t) and "send watchdog" not in t and "Do not message the inspector" not in t, t      # one closing message, to the inspector
    assert "never to Slack" in t and "NEEDS YOU:" not in t and "NEEDS OWNER:" not in t, t
for t in (partial, quiet): assert not ASKED.search(t) and "send inspector" not in t and "Do not message the inspector" in t, t
assert os.path.join(HOME, "reports", "hand-42.md") in hand and os.path.join(HOME, "reports", "owner-done-1216.md") in final
# the message as the task words it: really arrives in the inspector's queue, counts as tagged, and closes the task; not delivered = the task stays open (its 30-minute alarm)
R3 = tempfile.mkdtemp(prefix="runs-5203-"); inspector_queue.read(R3)
hc = lambda op, to, text, timeout=0: (0 if inspector_queue.hold(to, text, R3) else 1, "")
task = msg.send("watchdog", "executor", "TASK", final, runs=R3, hc=lambda *a, **k: (0, ""))["id"]
words = ASKED.search(final).group(1)
assert msg.send("executor", "inspector", "RESULT", words, re=task, runs=R3, hc=lambda *a, **k: (1, "down"))["rc"] == 1 and task in msg.load(R3)["open"]
assert msg.send("executor", "inspector", "RESULT", words, re=task, runs=R3, hc=hc)["rc"] == 0 and msg.load(R3)["open"] == {}
got = inspector_queue.read(R3); assert len(got) == 1 and words in got[0], got
assert inspector_notes.count(json.dumps({"type": "user", "message": {"content": got[0]}})) == (1, 0), "an asked-for report is not an untagged note"
extra[:] = []

# a private report the owner also asked for: both lines, the OWNER REPORT first
both = T._report_how({"number": 43, "title": "Private report: x", "body": "Report-to: owner"}, "hand:43", {})
assert 0 <= both.find("send inspector RESULT") < both.find("send orchestrator RESULT"), both

# --- the alarm has a Hebrew name ---
import alarm_names as AN
assert AN.name_he("TASK-TRIGGER-MISSED") != AN.GENERIC and AN.name_he("TASK-TRIGGER-PASS-FAILED") != AN.GENERIC
# --- the shipped list file parses and names the owner's groups ---
cfg = T.load_cfg(); assert cfg["groups"]["re-measure"] == [4358] and len(cfg["groups"]) == 5
# --- review 5859 finding 1 ---
issues.update({1: "OPEN", 2: "OPEN", 3: "OPEN"})
W = lambda login, n, body, labels=(): {"number": n, "state": "OPEN", "title": f"a{n}", "body": body, "labels": list(labels), **({"author": {"login": login}} if login else {})}
for login, good in (("someone-else", False), (None, False), ("app/other-app", False), ("igalgerman", True), ("app/oren-study-bot", True)):
    for case in (W(login, 40, "Due: 2026-12-27 09:00\nDue-task: executor"), W(login, 41, "plain", ["hand", "ready-for-agent"])):
        extra[:] = [case]; sent.clear()
        got = run(local("2026-12-27 10:00"), {})
        assert bool(got) == good and bool(sent) == good, (login, case["number"], got, sent)
extra[:] = []
fields = []
T.tick(gh=lambda *a: fields.append(a[-1]) or (0, "[]"), send=send, alarm=alarm, now=now, cfg=CFG, st={})
assert "author" in fields[0].split(","), fields
print("task_trigger tests OK")

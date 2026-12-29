"""#4971: watchdog.due_tick shares ONE GitHub read per pass (the open issues with comments) between due.py and task_trigger.py:
no `--state all` list of every issue, no per-issue `issue view` when the listed comments already hold the reminder, and the slow part named in the log.
Run: python3 tools/runner/test_watchdog.py"""
import os, sys, tempfile, json, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, due, task_trigger, p0_watch

logs = []
alarms = []
W.log = logs.append
W.alarm = lambda rule, subject, text: alarms.append((rule, subject, text))
W.tell = lambda *a, **k: None
p0_watch.tick = lambda *a, **k: []                     # reads the ghcache file, not gh: not part of this pass
sent = []
task_trigger._send = lambda to, text: sent.append(text) or 0
task_trigger.load_cfg = lambda path=None: {"groups": {"g1": [900, 901]}}   # both not open -> closed

local = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
reminded = {"body": due.comment_text("2026-12-01 10:00")}
issues = [{"author": {"login": "igalgerman"}, "number": 10, "title": "a", "state": "OPEN", "labels": [], "body": "Due: 2026-12-01 10:00", "comments": [reminded]},   # already reminded
          {"author": {"login": "igalgerman"}, "number": 11, "title": "b", "state": "OPEN", "labels": [], "body": "Due: 2026-12-01 11:00", "comments": []},           # due now
          {"author": {"login": "igalgerman"}, "number": 12, "title": "c", "state": "OPEN", "labels": [], "body": "Due: 2026-12-01 09:00\nDue-task: executor", "comments": []},
          {"author": {"login": "igalgerman"}, "number": 13, "title": "h", "state": "OPEN", "labels": [{"name": "hand"}, {"name": "ready-for-agent"}], "body": "Blocked by: #900", "comments": []}]   # #5068: `hand`, its blocker is closed (not in the open list)
calls = []
def gh(*a):
    calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps(issues)
    if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": []})
    return 0, ""

def run_pass():
    calls.clear(); sent.clear(); alarms.clear(); due._st.clear(); W._task_trigger_at[0] = 0; W._p0_watch_at[0] = 0
    W.due_tick(gh=gh, now=local("2026-12-01 12:00"))

run_pass()
lists = [c for c in calls if c[:2] == ("issue", "list")]
assert len(lists) == 1, f"one shared issue list per pass, got {lists}"
assert "all" not in lists[0], f"no list of every issue (open AND closed): {lists[0]}"
views = [c[2] for c in calls if c[:2] == ("issue", "view")]
assert "10" not in views, f"no per-issue read when the listed comments hold the reminder: {views}"
assert [c[2] for c in calls if c[:2] == ("issue", "comment")] == ["11", "12"], calls
assert [(rule, subject.split(":")[0]) for rule, subject, _ in alarms] == [("DUE-REACHED", "#11")], alarms
assert any("FINAL report" in t for t in sent), f"task_trigger still sees a group closed (not in the open list): {sent}"
assert any("#12" in t for t in sent), f"task_trigger still sees the Due-task issue: {sent}"
assert any("HAND task #13" in t for t in sent), f"the shared list carries the labels: a ready hand issue still goes to the executor (#5068): {sent}"

# the time of each part is logged when it is slow, so the next slow call is named (#3855)
real = due.tick
due.tick = lambda *a, **k: (time.sleep(0.05), [])[1]
W.DUE_SLOW_S = 0.01
run_pass()
due.tick = real
assert any("due_tick" in l and "due" in l and "s" in l for l in logs), logs

# #6537: the list with comments is cut -> the list without them; both passes run
def cut_gh(*a):
    if a[:2] == ("issue", "list") and "comments" in a[-1].split(","):
        calls.append(a); return 1, "unexpected end of JSON input"
    if a[:2] == ("issue", "list"):
        calls.append(a); return 0, json.dumps([{k: v for k, v in i.items() if k != "comments"} for i in issues])
    return gh(*a)
calls.clear(); sent.clear(); logs.clear(); due._st.clear(); W._task_trigger_at[0] = 0
task_trigger._save_state({})      # each event is sent once: forget the earlier passes
W.due_tick(gh=cut_gh, now=local("2026-12-01 12:00"))
assert "11" in [c[2] for c in calls if c[:2] == ("issue", "comment")], calls
assert any("FINAL report" in t for t in sent) and any("#12" in t for t in sent) and any("HAND task #13" in t for t in sent), sent
assert not any("unreadable" in l and "skipped" not in l for l in logs), logs

# both reads fail: neither part reads GitHub again by itself
calls.clear(); due._st.clear(); W._task_trigger_at[0] = 0
W.due_tick(gh=lambda *a: (calls.append(a), (1, "gh: timeout"))[1], now=local("2026-12-01 12:00"))
assert [c[:2] for c in calls] == [("issue", "list")] * 2, calls

# due_tick reads stop at its step budget (soft), not at the 120 s abandon limit
assert "due_tick" in W.SOFT_BUDGET_STEPS
print("test_watchdog OK")

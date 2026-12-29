"""#1177: main red for more than 30 minutes -> ONE P0 issue; green again -> closed. Fake clock, fake gh. Run: python3 tools/runner/test_main_red.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import main_red as M

T0 = 1_800_000_000; MIN = 60
RED = {"sha": "abcdef1234567", "runs": [
    {"name": "tests", "workflow": "tests", "status": "completed", "conclusion": "failure", "html_url": "https://x/run/1"},
    {"name": "kidname", "workflow": "kidname", "status": "completed", "conclusion": "success", "html_url": "https://x/run/2"},
    {"name": "tools", "workflow": "tests", "status": "completed", "conclusion": "timed_out", "html_url": "https://x/run/3"}]}
GREEN = {"sha": "fedcba7654321", "runs": [
    {"name": "tests", "workflow": "tests", "status": "completed", "conclusion": "success", "html_url": "https://x/run/9"},
    {"name": "deploy", "workflow": "deploy", "status": "completed", "conclusion": "skipped", "html_url": "https://x/run/8"}]}
PENDING = {"sha": "fedcba7654321", "runs": [
    {"name": "tests", "workflow": "tests", "status": "in_progress", "conclusion": None, "html_url": "https://x/run/7"}]}

class Fake:
    """gh state: `read` is what the check-runs call returns (None = gh failed), `open` the open main-red issues (None = unreadable)."""
    def __init__(s):
        s.read, s.open, s.filed, s.closed, s.logs, s.next = RED, [], [], [], [], 500
        s.comments, s.reopened = [], []
        s.state = Path(tempfile.mkdtemp(prefix="mr-")) / "main_red.json"
    def io(s):
        def file(title, body, labels):
            s.filed.append((title, body, labels)); s.next += 1; s.open = [s.next]; return s.next
        def close(n, text): s.closed.append((n, text)); s.open = [x for x in (s.open or []) if x != n]; return True
        def comment(n, text): s.comments.append((n, text)); return True
        def reopen(n): s.reopened.append(n); s.open = [n]; return True
        return M.IO(read=lambda: s.read, find_open=lambda: s.open, file=file, close=close, log=s.logs.append, comment=comment, reopen=reopen)
    def go(s, mins): return M.tick(T0 + mins * MIN, s.io(), s.state)

# #4723: a long post-deploy job (pregen) is no CI gate: gates green + pregen running = green; a failed gate is still red
PREGEN = {"name": "pregen", "workflow": "deploy", "status": "in_progress", "conclusion": None, "html_url": "https://x/run/6"}
assert M.classify({"sha": "x", "runs": GREEN["runs"] + [PREGEN]})[0] == "green"
assert M.classify({"sha": "x", "runs": RED["runs"] + [PREGEN]})[0] == "red"
assert M.classify({"sha": "x", "runs": [PREGEN]})[0] == "pending"
assert M.classify({"sha": "x", "runs": GREEN["runs"] + [dict(PREGEN, status="completed", conclusion="failure")]})[0] == "green"
# classify: failure/timed_out = red (names + first failing run link); all done = green; anything else = unknown
assert M.classify(RED)[0] == "red" and M.classify(RED)[1] == ["tests", "tools"] and M.classify(RED)[2] == "https://x/run/1"
assert M.classify(GREEN) == ("green", [], "https://x/run/9")
assert M.classify(PENDING)[0] == "pending" and M.classify({"sha": "x", "runs": []})[0] == "pending" and M.classify(None)[0] == "unreadable"
assert M.classify({"sha": "x", "runs": RED["runs"] + PENDING["runs"]})[0] == "red"      # a failure is a failure even while another check runs

# #5694: only the `tests` and `kidname` workflows are judged: a failed deploy job files its own 'Deploy failed' task (one fault, one P0)
DEPLOY = {"name": "deploy", "workflow": "deploy", "status": "completed", "conclusion": "failure", "html_url": "https://x/actions/runs/5/job/1"}
assert M.classify({"sha": "x", "runs": GREEN["runs"] + [DEPLOY]})[0] == "green"
assert M.classify({"sha": "x", "runs": [DEPLOY]})[0] == "pending" and M.classify({"sha": "x", "runs": [dict(DEPLOY, workflow="")]})[0] == "pending"
assert M.classify({"sha": "x", "runs": [dict(DEPLOY, name="name-check", workflow="kidname")]})[:2] == ("red", ["name-check"])
d1 = Fake(); d1.read = {"sha": "x" * 9, "runs": GREEN["runs"] + [DEPLOY]}
assert [d1.go(m) for m in (0, 31, 300)] == ["green"] * 3 and not d1.filed, "a failed deploy check opens no main-red task"
d2 = Fake(); d2.read = {"sha": "x" * 9, "runs": RED["runs"] + [DEPLOY]}; again = []
io2 = d2.io()._replace(rerun=lambda runs: again.append([r["name"] for r in runs]) or False)
assert M.tick(T0, io2, d2.state) == "waiting" and M.tick(T0 + 31 * MIN, io2, d2.state) == "filed", "a failed tests check still does"
assert "deploy" not in d2.filed[0][0] + d2.filed[0][1] and all("deploy" not in names for names in again), (d2.filed, again)
# the real read: the check run says only its suite; the suite's workflow comes from the runs of that commit (every page: a main head collects a skipped check per comment)
class _RR:
    REPO = "o/r"; CFG = {}; ROOT = "/r"; down = ""
    @classmethod
    def run(cls, cmd):
        import json, re
        path = cmd[-1]; page = int((re.search(r"&page=(\d+)", path) or [0, 1])[1])
        if cls.down and cls.down in path: return 1, "HTTP 502"
        if path.startswith("repos/o/r/commits/main/check-runs?"):
            noise = [{"name": "sweep", "head_sha": "s" * 40, "status": "completed", "conclusion": "skipped", "check_suite": {"id": 1000 + i}} for i in range(100)]
            last = [{"name": n, "head_sha": "s" * 40, "status": "completed", "conclusion": "failure", "check_suite": {"id": i}, "html_url": "u"} for n, i in (("tools", 1), ("deploy", 2), ("other-app", 3))]
            return 0, json.dumps({"check_runs": noise if page == 1 else last})
        assert path.startswith("repos/o/r/actions/runs?head_sha=" + "s" * 40), path
        return 0, json.dumps({"workflow_runs": [{"check_suite_id": 1, "name": "tests"}, {"check_suite_id": 2, "name": "deploy"}]})
got = M.default_io(_RR, print).read()
assert got["sha"] == "s" * 40 and M.classify(got)[:2] == ("red", ["tools"]), M.classify(got)
for _RR.down in ("check-runs", "actions/runs"): assert M.default_io(_RR, print).read() is None, "a failed read is unreadable, never green"

# red for less than 30 minutes opens nothing
f = Fake()
assert f.go(0) == "waiting" and f.go(29) == "waiting" and not f.filed
# more than 30 minutes -> exactly one P0 issue naming the failing checks and the run link, labels the runner can start
assert f.go(31) == "filed" and len(f.filed) == 1
title, body, labels = f.filed[0]
assert "tests" in title and "tools" in title and "kidname" not in title and "abcdef1" in title, title
assert "https://x/run/1" in body and "https://x/run/3" in body and "tests" in body and "tools" in body, body
assert {"P0", "ready-for-agent", "main-red", "pack"} <= set(labels), labels
# no second issue while one is open (a later tick, and a reload = a fresh IO/process reading the same state file)
assert f.go(40) == "exists" and f.go(300) == "exists" and len(f.filed) == 1
f.state.unlink()                                   # even with the state file lost, the open issue is found by its label/title
assert f.go(301) == "waiting" and f.go(335) == "exists" and len(f.filed) == 1       # the count restarts, the open issue is still found
# an open main-red issue filed by someone else (found by find_open) is not doubled
g = Fake(); g.open = [77]
assert g.go(0) == "waiting" and g.go(45) == "exists" and not g.filed
# main green again -> the issue is closed with the green run link; nothing is left to close afterwards
assert f.go(400) == "exists"                       # still red
f.read = GREEN
assert f.go(410) == "closed" and f.closed and f.closed[0][0] == 501 and "https://x/run/9" in f.closed[0][1], f.closed
assert f.go(420) == "green" and len(f.closed) == 1 and not f.open
# a new red episode counts from its own start (30 min again) and files a new issue
f.read = {**RED, "sha": "1111111aaaaaaa"}
assert f.go(500) == "waiting" and f.go(520) == "waiting" and len(f.filed) == 1
assert f.go(531) == "filed" and len(f.filed) == 2 and "1111111" in f.filed[1][0]

# an unreadable CI state (gh failure) or a pending run neither opens nor closes, and does not restart or finish the 30-minute count
h = Fake()
assert h.go(0) == "waiting"
h.read = None
assert h.go(20) == "unreadable" and h.go(45) == "unreadable" and not h.filed          # 45 min of red are NOT lost to the gh failure ...
h.read = RED
assert h.go(46) == "filed" and len(h.filed) == 1                                      # ... and the count started at minute 0
h2 = Fake()
assert h2.go(0) == "waiting"
h2.read = PENDING
assert h2.go(20) == "pending" and not h2.closed
h2.read = RED
assert h2.go(31) == "filed"
k = Fake(); k.go(0); k.read = GREEN; k.go(5)                                          # green resets the count: a red at minute 10 starts fresh
k.read = RED
assert k.go(10) == "waiting" and k.go(39) == "waiting" and not k.filed and k.go(41) == "filed"
# open issue + pending / unreadable CI: not closed
c = Fake(); c.go(0); c.go(31)
c.read = PENDING; assert c.go(40) == "pending" and not c.closed
c.read = None; assert c.go(41) == "unreadable" and not c.closed
# issue list unreadable (None) when it is time to file: nothing filed, retried next tick (no double, no loss)
u = Fake(); u.go(0); u.open = None
assert u.go(40) == "unreadable" and not u.filed
u.open = []; assert u.go(41) == "filed" and len(u.filed) == 1
# green + issue list unreadable: not closed, state kept; closed on the next tick
w = Fake(); w.go(0); w.go(31); w.read = GREEN; w.open = None
assert w.go(35) == "unreadable" and not w.closed
w.open = [501]; assert w.go(36) == "closed" and len(w.closed) == 1

# a close that fails (gh failure / rate limit on the comment or PATCH) keeps the state; the next green tick closes it
x = Fake(); x.go(0); x.go(31); x.read = GREEN
good_close = x.io().close; fails = [1]
def flaky(n, text):
    if fails: fails.pop(); return False
    return good_close(n, text)
xio = x.io()._replace(close=flaky)
assert M.tick(T0 + 35 * MIN, xio, x.state) == "unreadable" and x.open == [501] and M._load(x.state).get("issue") == 501
assert M.tick(T0 + 36 * MIN, xio, x.state) == "closed" and x.open == [] and M._load(x.state) == {}
assert any("failed" in l for l in x.logs)
# a second red episode on the SAME sha with the same failing checks gets another title (file.py refuses an exact duplicate title)
y = Fake(); y.go(0); y.go(31); y.read = GREEN; y.go(40); y.read = RED; y.go(100)
assert y.go(131) == "filed" and len(y.filed) == 2 and y.filed[0][0] != y.filed[1][0], [t for t, _, _ in y.filed]
# filing refused (file.py exit 2): logged once, retried every tick
z = Fake(); z.go(0); zio = z.io()._replace(file=lambda *a: None)
assert [M.tick(T0 + m * MIN, zio, z.state) for m in (31, 32, 33)] == ["unreadable"] * 3
assert sum("filing failed" in l for l in z.logs) == 1, z.logs
assert z.go(34) == "filed" and "file_failed" not in M._load(z.state)

# the 2-minute gate lives in the state file: a reload of the module (the watchdog reloads it every tick) keeps it
import importlib
class _R: CFG = {"main_red_min": 30}
g2 = Fake(); reads = []
def counted(): reads.append(1); return RED
gio = g2.io()._replace(read=counted)
assert M.run(_R, print, now=T0, state_file=g2.state, io=gio) == "waiting"
M = importlib.reload(M)
assert M.run(_R, print, now=T0 + 60, state_file=g2.state, io=gio) is None and len(reads) == 1      # 1 min later, after a reload: gated
assert M.run(_R, print, now=T0 + 121, state_file=g2.state, io=gio) == "waiting" and len(reads) == 2
assert M._load(g2.state).get("since") == T0                                                         # the gate does not touch the count

# find_open reads every page (issues and PRs share the pages)
class _RP:
    REPO = "o/r"; CFG = {}; ROOT = "/r"
    @staticmethod
    def run(cmd):
        import json, re
        page = int(re.search(r"&page=(\d+)", cmd[-1])[1])
        rows = [{"number": page * 1000 + i, "title": "x", "labels": []} for i in range(100 if page < 3 else 7)]
        if page == 2: rows[50] = {"number": 2050, "title": "y", "labels": [{"name": "main-red"}]}
        return 0, json.dumps(rows)
assert M.default_io(_RP, print).find_open() == [2050]

# the filing command goes through tools/file.py (labels, project default), and parses the issue number from its URL
cmd = M.file_cmd("T", "B", ["P0", "main-red"], python="py", root=Path("/r"))
assert cmd[:3] == ["py", str(Path("/r") / "tools" / "file.py"), "issue"] and "--title" in cmd and cmd.count("--label") == 2, cmd
assert M.issue_number("https://github.com/o/r/issues/512\n") == 512 and M.issue_number("boom") is None
# find_open filter: label main-red or the title prefix, never a PR
rows = [{"number": 1, "title": "x", "labels": [{"name": "main-red"}]}, {"number": 2, "title": M.TITLE + ": tests (abc)", "labels": []},
        {"number": 3, "title": "other", "labels": [{"name": "P0"}]}, {"number": 4, "title": "pr", "labels": [{"name": "main-red"}], "pull_request": {}}]
assert M.open_main_red(rows) == [1, 2]
# #2154: under OREN_TEST=1 the watchdog step must never reach the real gh (runner.real_gh_blocked raised RuntimeError and the step crashed every pass)
class _Boom:
    REPO = "o/r"; CFG = {}; ROOT = "/r"
    @staticmethod
    def run(cmd): raise RuntimeError("BLOCKED (#1161): a test reached the real gh")
assert os.environ.get("OREN_TEST") == "1"
assert M.run(_Boom, print, now=T0 + 10_000, state_file=str(Path(tempfile.mkdtemp()) / "mr.json")) is None   # no injected io, test mode: no gh call, no crash
import watchdog as W
assert W.main_red_tick() is None                                                                    # the real step, real runner.run: no RuntimeError
# #3227: one red streak = one issue. A new red commit (new head sha) in the SAME streak is a comment on the open issue, never a second issue
q = Fake(); q.go(0); assert q.go(31) == "filed" and len(q.filed) == 1
assert q.go(40) == "exists" and not q.comments                                   # same sha: nothing to say
q.read = {**RED, "sha": "bbbbbbb2222222"}
assert q.go(50) == "exists" and len(q.filed) == 1 and len(q.comments) == 1, (q.filed, q.comments)
assert q.comments[0][0] == 501 and "bbbbbbb" in q.comments[0][1], q.comments
assert q.go(55) == "exists" and len(q.comments) == 1                            # the same new sha is not commented twice
q.read = {**RED, "sha": "ccccccc3333333"}
assert q.go(60) == "exists" and len(q.comments) == 2 and len(q.filed) == 1
# the worker closed the streak's issue (its PR merged) while main is still red on a newer commit: the SAME issue is reopened, no second issue
q.open = []; q.read = {**RED, "sha": "ddddddd4444444"}
assert q.go(70) == "exists" and len(q.filed) == 1 and q.reopened == [501] and q.comments[-1][0] == 501 and "ddddddd" in q.comments[-1][1], (q.filed, q.reopened, q.comments)
# only after main was green in between: a new streak files a new issue
q.read = GREEN; assert q.go(80) == "closed"
q.read = {**RED, "sha": "eeeeeee5555555"}
assert q.go(100) == "waiting" and q.go(131) == "filed" and len(q.filed) == 2
# #6540: several PRs may merge while main's tests run: the task names every PR merged since main was last green, on filing, on a new red commit and on a reopen
class _RG:
    """main, newest first: 73 red, 72 replaced by it (cancelled), 71 red before it, 70 green."""
    REPO = "o/r"; CFG = {}; ROOT = "/r"; green = True
    rows = {"a" * 40: ("b" * 40, "Fix x (#60) (#73)", "failure"), "b" * 40: ("c" * 40, "Y (#72)", "cancelled"), "c" * 40: ("d" * 40, "Z (#71)", "failure"), "d" * 40: ("e" * 40, "Old (#70)", "success")}
    @classmethod
    def run(cls, cmd):
        import json, re
        path = cmd[-1]; sha = re.search(r"(?:commits/|head_sha=)(\w+)", path)[1]; sha = "a" * 40 if sha == "main" else sha
        if sha == "d" * 40 and not cls.green: return 1, "HTTP 502"
        parent, title, end = cls.rows[sha]
        if "check-runs" in path: return 0, json.dumps({"check_runs": [{"name": "tests", "head_sha": sha, "status": "completed", "conclusion": end, "check_suite": {"id": 1}, "html_url": "u"}] if end != "cancelled" else []})
        if "actions/runs" in path: return 0, json.dumps({"workflow_runs": [{"check_suite_id": 1, "name": "tests", "status": "completed", "conclusion": end}]})
        return 0, json.dumps({"sha": sha, "parents": [{"sha": parent}], "commit": {"message": title + "\n\n(#1)"}, "files": []})
real = M.default_io(_RG, print)
v = Fake(); vio = v.io()._replace(read=real.read, group=real.group)
assert M.tick(T0, vio, v.state) == "waiting" and M.tick(T0 + 31 * MIN, vio, v.state) == "filed"
body = v.filed[0][1]; assert "#73, #72, #71" in body and "#70" not in body and "#60" not in body and "incomplete" not in body, body
_RG.green = False; v.state.write_text(M.json.dumps({**M._load(v.state), "sha": "old"}))      # the green commit cannot be read: the names it has, and it says so
assert M.tick(T0 + 40 * MIN, vio, v.state) == "exists" and "#73, #72, #71" in v.comments[-1][1] and "incomplete" in v.comments[-1][1], v.comments
_RG.green = True; v.open = []
assert M.tick(T0 + 50 * MIN, vio, v.state) == "exists" and v.reopened == [501] and "#73, #72, #71" in v.comments[-1][1]
def _down(): raise OSError("no network")
u2 = Fake(); uio = u2.io()._replace(group=_down); M.tick(T0, uio, u2.state)
assert M.tick(T0 + 31 * MIN, uio, u2.state) == "filed" and "Fix or revert" in u2.filed[0][1], "a failed look never stops the task"

# #6555: main's newest `tests` run cut off (cancelled / timed out) is neither green nor red: its failed jobs run again once, then ONE alarm
def head(conclusion, attempt=1, status="completed", sha="f" * 40, checks=None):
    """main's head as read_head gives it. `checks` default = what GitHub gave on 29 Dec: the cut job `tools` is cancelled and the required job `tests` fails."""
    if checks is None: checks = [("tools", "cancelled"), ("tests", "failure")]
    return {"sha": sha, "runs": [{"name": n, "workflow": "tests", "status": "completed", "conclusion": c, "html_url": "u"} for n, c in checks],
            "workflows": [{"id": 77, "name": "tests", "status": status, "conclusion": conclusion, "run_attempt": attempt, "html_url": "https://github.com/o/r/actions/runs/77"}]}
LOG = ("2026-12-29T11:59:09.5545001Z == tools/runner/test_usage_roles.py (0.2s)\n2026-12-29T11:59:33.4644456Z == tools/runner/test_value_gate.py (1.2s)\n"
       "2026-12-29T11:59:33.4700000Z   printed by a test: == not/a_result.py (9s)\n2026-12-29T11:59:55.9208369Z Cleaning up orphan processes\n")
class Cut(Fake):
    def __init__(s):
        super().__init__(); s.reruns, s.alarms, s.ok = [], [], True
        s.jobs = [{"id": 5, "name": "console", "conclusion": "success"}, {"id": 6, "name": "tools", "conclusion": "cancelled"}, {"id": 7, "name": "tests", "conclusion": "failure"}]
    def cio(s):
        def rerun(runs): s.reruns.append([r["html_url"] for r in runs]); return s.ok
        return s.io()._replace(rerun=rerun, jobs=lambda run_id: s.jobs, job_log=lambda job_id: LOG if job_id == 6 else "", alarm=lambda sha, text: s.alarms.append((sha, text)))
    def cut(s, mins): return M.cut_tick(T0 + mins * MIN, s.read, s.cio(), s.state)
for end in ("cancelled", "timed_out"):
    a = Cut(); a.read = head(end)
    assert a.cut(0) == "rerun" and a.reruns == [["https://github.com/o/r/actions/runs/77"]], (end, a.reruns)
    assert a.cut(2) == "waiting" and len(a.reruns) == 1, "once, also while the API still shows the first try"
    a.read = head(None, 2, "in_progress", checks=[]); assert a.cut(4) == "waiting" and not a.alarms
    a.read = head("success", 2, checks=[("tools", "success"), ("tests", "success")])
    assert a.cut(20) == "ok" and len(a.reruns) == 1 and not a.alarms
    assert M.commit_state(a.read) == "green" and M.classify(a.read)[0] == "green", "a rerun that ended in success is green: merges go on"
# the second try does not end green: one alarm with the job name and the last finished test; merges stay held
for end in ("cancelled", "timed_out", "failure"):
    a = Cut(); a.read = head("cancelled"); assert a.cut(0) == "rerun"
    a.read = head(end, 2)
    assert a.cut(30) == "alarmed" and a.cut(32) == "held" and len(a.alarms) == 1 and len(a.reruns) == 1, (end, a.alarms)
    text = a.alarms[0][1]
    assert "tools" in text and "tools/runner/test_value_gate.py" in text and "not/a_result" not in text and "console" not in text and "actions/runs/77" in text, text
    assert M.commit_state(a.read) != "green" and M.classify(a.read)[0] != "green"
# a cut run with no failed check run at all is not green either (merges held), and nothing is filed or closed on it
bare = head("cancelled", checks=[("tools", "cancelled")])
assert M.classify(bare)[0] == "pending" and M.commit_state(bare) != "green"
# a newer push replaced it: the old sha's state is dropped, the new head is judged by itself; a red run and a green one are not this check's work
a = Cut(); a.read = head("cancelled"); a.cut(0)
a.read = head(None, status="in_progress", sha="e" * 40, checks=[]); assert a.cut(2) == "waiting" and len(a.reruns) == 1 and not a.alarms
a.read = head("failure", sha="d" * 40); assert a.cut(3) == "none" and len(a.reruns) == 1
a.read = None; assert a.cut(4) == "unreadable"
# a second try somebody started by hand and cut again: that was the one rerun, alarm
a = Cut(); a.read = head("cancelled", 2); assert a.cut(0) == "alarmed" and not a.reruns
# GitHub refuses the rerun: tried again, after 3 refusals one alarm
a = Cut(); a.ok = False; a.read = head("cancelled")
assert [a.cut(m) for m in (0, 2, 4, 6)] == ["waiting", "waiting", "alarmed", "held"] and len(a.reruns) == 3 and len(a.alarms) == 1
# the real path: run() does it on the first look (within 5 minutes: the gate is 2 minutes), no model, no second rerun by the 30-minute main-red step
a = Cut(); a.read = head("cancelled")
class _RC: CFG = {"main_red_min": 30}
assert M.run(_RC, print, now=T0, state_file=a.state, io=a.cio()) == "waiting" and len(a.reruns) == 1
a.read = head("cancelled", 2); M.run(_RC, print, now=T0 + 3 * MIN, state_file=a.state, io=a.cio())
assert M.run(_RC, print, now=T0 + 40 * MIN, state_file=a.state, io=a.cio()) == "filed" and len(a.reruns) == 1 and len(a.alarms) == 1, (a.reruns, a.alarms)
assert M.MIN_GAP_S <= 5 * MIN
import alerts
assert alerts.instant("MAIN-CUT", "x"), "merges stand still: never held for the 3 h digest"
assert "main_red_tick" not in [n for n, _ in W._tail_steps()] and "main_red_tick" in W.BG_STEPS, "the slow tail groups take up to 23 min: it runs every loop"
import inspect; assert 'bg_step("main_red_tick", main_red_tick)' in inspect.getsource(W.tick)
# the real gh calls: the jobs of the run and the job's log, REST only
class _RJ:
    REPO = "o/r"; CFG = {}; ROOT = "/r"; seen = []
    @classmethod
    def run(cls, cmd):
        import json
        cls.seen.append(cmd[-1])
        if "/runs/77/jobs" in cmd[-1]: return 0, json.dumps({"jobs": [{"id": 6, "name": "tools", "conclusion": "cancelled"}]})
        return 0, LOG
rio = M.default_io(_RJ, print)
assert rio.jobs(77)[0]["name"] == "tools" and M.last_finished(rio.job_log(6)) == "tools/runner/test_value_gate.py"
assert _RJ.seen == ["repos/o/r/actions/runs/77/jobs?per_page=100", "repos/o/r/actions/jobs/6/logs"], _RJ.seen
print("test_main_red: ok")

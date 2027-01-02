"""#4343 part 1B: the creator fixes at the source (design section 13, rows 2 and 6-12), the verification of the merged rows 1, 3, 4 and 5, the shared still-true check, the flags,
and the fold script with its undo. Fake gh / fake io everywhere: no test reaches GitHub or the owner channel. Run: python3 tools/runner/test_creator_fixes.py"""
import json, os, sys, tempfile, time
from contextlib import contextmanager
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-creatorfixes-"); os.environ["OREN_TEST"] = "1"
os.environ["HYGIENE_MEASURED"] = "off"   # #4916 has its own test (test_task_hygiene.py)
os.environ["HYGIENE_VALUE_GATE"] = "off"   # #5716 has its own test (test_value_gate.py)
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import hygiene_flags as HF, hygiene_log as HL, still_true as ST, diagnosis_rule as DR, alarm_text as AT, fold_followups as FF
import health_act as A, main_red as MR, crash_issue as CI, parked as P, canary as CN, severity as S
import runner as R

fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

@contextmanager
def flag(name, val):
    k = "HYGIENE_" + name.upper().replace("-", "_"); old = os.environ.get(k); os.environ[k] = val
    try: yield
    finally:
        if old is None: os.environ.pop(k, None)
        else: os.environ[k] = old

def logged(source=None):
    return [e for e in HL.read() if source is None or e["source"] == source]

T0 = 1_800_000_000

# ---------------------------------------------------------------- flags
check({"diagnosis", "health", "main-red", "alarm-text", "bug-reports", "batch", "polish", "canary", "still-true"} <= set(HF.FLAGS), "all nine creator-fix flags are defined")
check(all(HF.on(n) for n in ("diagnosis", "health", "main-red", "alarm-text", "bug-reports", "batch", "polish", "canary", "still-true")), "every creator-fix flag defaults to on")
with flag("main-red", "off"): check(not HF.on("main-red") and HF.on("batch"), "HYGIENE_<NAME>=off turns off that fix only")
fp = Path(tempfile.mkdtemp()) / "f.json"; fp.write_text(json.dumps({"batch": "off"}))
check(HF.state("batch", fp) == "off" and HF.state("polish", fp) == "on", "the flag file is read when no env var is set")
try: HF.state("nope"); check(False, "an unknown flag raises")
except KeyError: pass

# ---------------------------------------------------------------- still-true (shared registry)
check(ST.check("no-such-kind", {}) is None and ST.ready_after("no-such-kind", {}) is True, "a filer with no registered check behaves as today (proceed)")
ST.register("t-kind", lambda i: i.get("ok")); ps = {}
check(ST.ready_after("t-kind", {"ok": True}, passes=ps, key="a") and not ST.ready_after("t-kind", {"ok": False}, passes=ps, key="b"), "ready only when the check passes")
check(ST.check("t-kind", {"ok": True}) is True and ST.check("t-kind", {"ok": False}) is False, "check() answers True/False")
check(set(ST.NEED) == {"alarm-text", "health"} and ST.NEED["alarm-text"] == 2, "alarm-text needs two passes")
for kind in ("main-red", "deploy", "health", "alarm-text"): check(ST.registered(kind), f"{kind} registers a still-true check")
ps = {}; a1 = ST.ready_after("alarm-text", {"active": True}, passes=ps, key="x"); a2 = ST.ready_after("alarm-text", {"active": True}, passes=ps, key="x")
check(not a1 and a2, "alarm-text: not ready on the first pass, ready on the second")
ps = {}; ST.ready_after("alarm-text", {"active": True}, passes=ps, key="x"); ST.ready_after("alarm-text", {"active": False}, passes=ps, key="x")
check(not ST.ready_after("alarm-text", {"active": True}, passes=ps, key="x"), "a failed pass resets the count")
ST.register("t-bad", lambda i: 1 / 0); check(ST.check("t-bad", {}) is None and not ST.ready_after("t-bad", {}, passes={}), "a check that cannot read has no verdict and holds")
with flag("still-true", "off"): check(ST.check("t-kind", {"ok": False}) is None and ST.ready_after("alarm-text", {"active": False}, passes={}), "flag still-true off: no check, proceed as today")
check(ST.check("deploy", {"status": "failure"}) and not ST.check("deploy", {"status": "failure", "superseded_only": True}) and not ST.check("deploy", {"status": "success"}), "deploy check: a green or superseded-only run is not a failed deploy")

# ---------------------------------------------------------------- row 2: diagnosis
task = {"number": 50, "state": "open"}
check(DR.counted(["worker", "review", "wait", "fix", "merge", "approver"]) == 2, "row 2: only worker and fix runs count")
check(DR.decide(task, ["worker"] * 3 + ["review"] * 5, 6)["action"] == "none", "row 2: reviews and waits do not trip the cap")
d = DR.decide(task, ["worker"] * 4 + ["fix"] * 2, 6, pr={"green": True, "reviewed": True})
check(d["action"] == "comment-ready" and "ready to merge" in d["text"], "row 2: green and reviewed PR -> one ready-to-merge comment, no diagnosis")
d = DR.decide(task, ["worker"] * 6, 6, pr={"green": False, "reviewed": True})
check(d["action"] == "comment-diagnosis" and d["text"], "row 2: at the cap with no green PR -> the diagnosis is a comment on the parent")
check(DR.decide({"number": 50, "state": "CLOSED"}, ["worker"] * 9, 6)["action"] == "skip-closed", "row 2: a closed task gets no diagnosis")
check(DR.decide(task, ["worker"] * 9, 6, done={50})["action"] == "skip-done", "row 2: one per task, ever")
with flag("diagnosis", "off"): check(DR.decide(task, ["worker"] * 9, 6, done={50})["action"] == "file-issue", "row 2: flag off = today's issue")
posted = []; marked = []
check(DR.apply(DR.decide(task, ["worker"] * 6, 6), 50, lambda n, t: posted.append((n, t)) or True, marked.append) and posted[0][0] == 50 and marked == [50], "row 2: apply posts on the parent and marks it")
check(any(e["issue"] == 50 and e["kind"] == "fold" for e in logged("diagnosis_rule")), "row 2: the fold is logged")

# ---------------------------------------------------------------- row 6: health
check(A.reopen_rule(100, 50, 0) == "wait" and A.reopen_rule(100, 150, 0) == "reopen" and A.reopen_rule(100, 150, 1) == "line", "row 6: reopen_rule (answered reading waits, new evidence reopens once, then a line)")
ms = {"Z1": {"c": "r", "v": 5, "since": T0}}; filed = []
env = {"still_true": True}; st = {}
A.ladder(st, ms, T0, {}, lambda id, t, b: filed.append(id) or ("created", 7), env, sleep=lambda s: None)
check(filed == [], "row 6: not filed on the first read")
A.ladder(st, ms, T0 + 60, {}, lambda id, t, b: filed.append(id) or ("created", 7), env, sleep=lambda s: None)
check(filed == ["Z1"], "row 6: filed when the reading is still bad on the second read")
filed2 = []; A.ladder({}, ms, T0, {}, lambda id, t, b: filed2.append(id) or ("created", 7), {}, sleep=lambda s: None)
check(filed2 == ["Z1"], "row 6: a ladder with no still-true env files at once, as today")
class GH:
    def __init__(self, items): self.items, self.calls = items, []
    def __call__(self, path, method="GET", fields=None):
        self.calls.append((path, method, fields))
        return {"items": self.items} if path.startswith("search/") else {"number": 99}
item = {"number": 5, "title": "Health: Z1 x", "state": "closed", "closed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0))}
lines = []; rule = {"since": T0 - 10, "reopened": {}, "line": lambda *a: lines.append(a)}
g = GH([item]); how = A.file_express("Z1", "Health: Z1 x", "b", g, "o/r", now=T0 + 10 ** 6, rule=rule)
check(how == ("wait", 5) and not [c for c in g.calls if c[1] == "PATCH"], f"row 6: red since before the answer: no reopen ({how})")
rule = {"since": T0 + 5000, "reopened": {}, "line": lambda *a: lines.append(a)}; g = GH([item])
how = A.file_express("Z1", "Health: Z1 x", "b", g, "o/r", now=T0 + 10 ** 6, rule=rule)
check(how == ("reopened", 5) and rule["reopened"] == {"5": 1}, f"row 6: new evidence after the answer reopens once ({how})")
g = GH([item]); how = A.file_express("Z1", "Health: Z1 x", "b", g, "o/r", now=T0 + 10 ** 6, rule=rule)
check(how == ("line", 5) and lines and not [c for c in g.calls if c[1] == "PATCH"], f"row 6: the second reopen becomes one line in the rolling list ({how})")
check(any(e["issue"] == 5 for e in logged("health_act")), "row 6: the line is logged")
seen = len(lines); logs = len(logged("health_act"))
again = lambda id, at: A.file_express(id, f"Health: {id} x", "b", GH([{**item, "title": f"Health: {id} x"}]), "o/r", now=at, rule=rule)
check(again("Z1", T0 + 10 ** 6 + 360) == ("line", 5) and len(lines) == seen and len(logged("health_act")) == logs, "the next health tick of the same day adds no second line and no second log entry")
check(again("Z1", T0 + 10 ** 6 + 86400) == ("line", 5) and len(lines) == seen + 1, "a metric still red the next day gets its one line for that day")
check(again("Z2", T0 + 10 ** 6 + 86400) == ("line", 5) and len(lines) == seen + 2, "another metric on the same day gets its own line")
with flag("health", "off"):
    g = GH([item]); how = A.file_express("Z1", "Health: Z1 x", "b", g, "o/r", now=T0 + 10 ** 6, rule={"since": 0, "reopened": {"5": 3}, "line": lambda *a: 1 / 0})
    check(how == ("reopened", 5), f"row 6: flag off reopens as today ({how})")
g = GH([]); A.rolling_line(g, "o/r", "Z1", 5, "x")
check(any(c[1] == "POST" and c[0].endswith("/issues") for c in g.calls) and any(c[0].endswith("/comments") for c in g.calls), "row 6: rolling_line makes the list when missing and adds one line")

# ---------------------------------------------------------------- row 7: main red
class IOm:
    def __init__(self, rerun=True):
        self.filed, self.reruns, self.logs, self.red = [], [], [], True
        self.io = MR.IO(read=lambda: {"sha": "abcdef123", "runs": [{"name": "tests", "workflow": "tests", "conclusion": "failure" if self.red else "success", "status": "completed", "html_url": "https://x/actions/runs/5/job/1"}]},
                        find_open=lambda: [], file=lambda t, b, l: self.filed.append((t, l)) or 321, close=lambda n, t: True, log=self.logs.append,
                        comment=lambda n, t: True, reopen=lambda n: True, rerun=(lambda runs: self.reruns.append(len(runs)) or True) if rerun else None)
sf = Path(tempfile.mkdtemp()) / "mr.json"; m = IOm()
r = [MR.tick(T0 + k, m.io, sf, min_s=60) for k in (0, 100, 200)]
check(r == ["waiting", "rerun", "filed"] and m.reruns == [1] and len(m.filed) == 1 and "P0" in m.filed[0][1], f"row 7: wait, ONE re-run, then the confirmed red files top priority at once ({r})")
sf = Path(tempfile.mkdtemp()) / "mr.json"; m = IOm(rerun=False)
check([MR.tick(T0 + k, m.io, sf, min_s=60) for k in (0, 100)] == ["waiting", "filed"], "row 7: no rerun hook = file at once, as today")
sf = Path(tempfile.mkdtemp()) / "mr.json"; m = IOm()
with flag("main-red", "off"): check([MR.tick(T0 + k, m.io, sf, min_s=60) for k in (0, 100)] == ["waiting", "filed"] and m.reruns == [], "row 7: flag off files at once")
sf = Path(tempfile.mkdtemp()) / "mr.json"; m = IOm(); MR.tick(T0, m.io, sf, min_s=60); MR.tick(T0 + 100, m.io, sf, min_s=60); m.red = False
check(MR.tick(T0 + 150, m.io, sf, min_s=60) == "green" and m.filed == [], "row 7: a red that clears after the re-run files nothing")

# ---------------------------------------------------------------- row 8: alarm text
check(AT.cause_key("Seen on day 3: step X lags (2026-12-14)") == AT.cause_key("Seen on day 4: step X lags (2026-12-15) #12") != AT.cause_key("Seen on day 3: step Y lags"), "row 8: cause_key ignores day numbers and dates")
state = {}; made = []; cm = []
fl = lambda t, b: made.append(t) or 40
r1 = AT.file_alarm("Seen on day 1: queue stuck", "b", True, [], fl, lambda n, t: cm.append(n) or True, state, now=T0)
r2 = AT.file_alarm("Seen on day 1: queue stuck", "b", True, [], fl, lambda n, t: cm.append(n) or True, state, now=T0 + 60)
check(r1 == ("held", None) and r2 == ("filed", 40) and len(made) == 1, f"row 8: ready only after the check passed twice ({r1}, {r2})")
r3 = AT.file_alarm("Seen on day 2: queue stuck", "b", True, [{"number": 40, "title": "Seen on day 1: queue stuck"}], fl, lambda n, t: cm.append(n) or True, state, now=T0 + 90000)
check(r3 == ("comment", 40) and cm == [40] and len(made) == 1, "row 8: one open issue per cause, a repeat is a comment")
st2 = {}; AT.file_alarm("Seen on day 1: other", "b", True, [], fl, cm.append, st2); r4 = AT.file_alarm("Seen on day 1: other", "b", False, [], fl, cm.append, st2); r5 = AT.file_alarm("Seen on day 1: other", "b", True, [], fl, cm.append, st2)
check(r4 == ("held", None) and r5 == ("held", None), "row 8: a pass that fails resets the count")
with flag("alarm-text", "off"): check(AT.file_alarm("Seen on day 1: z", "b", False, [{"number": 1, "title": "Seen on day 1: z"}], fl, cm.append, {})[0] == "filed", "row 8: flag off files as today")
check({e["kind"] for e in logged("alarm_text")} >= {"hold", "fold"}, "row 8: the hold and the fold are logged")

# ---------------------------------------------------------------- row 9: bug reports by scripts
try: raise KeyError("secret")
except KeyError as e_: E = e_
class Fk:
    def __init__(s): s.filed, s.comments, s.state, s.c = [], [], Path(tempfile.mkdtemp()) / "ci.json", {}
    def rec(s, name, t): return CI.record(name, E, t, file=lambda *a: s.filed.append(a) or 800, state_file=s.state, counts=s.c, comment=lambda n, tx: s.comments.append((n, tx)) or True)
f = Fk()
for i in range(3): f.rec("q_tick", T0 + i)
check(len(f.filed) == 1, "row 9: three crashes file ONE issue")
for i in range(10): f.rec("q_tick", T0 + 100 + i)
check(len(f.filed) == 1 and f.comments == [], "row 9: repeats the same day are only counted")
for i in range(4): f.rec("q_tick", T0 + 90000 + i)
check(len(f.filed) == 1 and len(f.comments) == 1 and "Crash count" in f.comments[0][1], f"row 9: the next day ONE count comment, never a new issue ({f.comments})")
check(any(e["issue"] == 800 for e in logged("crash_issue")), "row 9: the count is logged")
f = Fk()
with flag("bug-reports", "off"):
    for i in range(3): f.rec("q_tick", T0 + i)
    for i in range(4): f.rec("q_tick", T0 + 90000 + i)
check(f.comments == [], "row 9: flag off = no count comment (today)")
check(CI.real_file("t", "b", []) is None, "row 9: under a test the real filer files nothing")
offender = "import crash_issue as C\nC.real_file('x', 'y', [])\n"
check(CI.real_filer_calls(offender) == [2] and CI.real_filer_calls("C.real_file = lambda *a: 1\n" + offender) == [] and CI.real_filer_calls("# C.real_file(1)\n") == [], "row 9: the CI scanner flags an unfaked real_file call")
tests = sorted(Path(__file__).resolve().parent.glob("test_*.py")) + sorted(Path(__file__).resolve().parents[1].glob("test_*.py"))
bad = {t.name: CI.real_filer_calls(t.read_text(encoding="utf-8", errors="replace")) for t in tests if t.name != Path(__file__).name}
check(not any(bad.values()), f"row 9 CI check: no test calls the real filer: {[k for k, v in bad.items() if v]}")

# ---------------------------------------------------------------- row 10: batch issues
def iss(n, title, state="OPEN", labels=(), body="", at=None): return {"number": n, "title": title, "state": state, "labels": list(labels), "body": body, "createdAt": at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - 3600)), "updatedAt": at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0))}
BODY = "Members:\n- [ ] #2  a\n- [ ] #3  b\n- [ ] #4  c\n## Acceptance\nx"
batch = iss(1, "Batch: runner (#2, #3, #4)", labels=["ready-for-agent"], body=BODY)
pl = P.batch_clean([batch, iss(2, "a", "CLOSED"), iss(3, "b"), iss(4, "c")])
check(len(pl) == 1 and pl[0]["action"] == "strike" and "~~#2  a~~ (closed)" in pl[0]["body"] and "- [ ] #3" in pl[0]["body"], f"row 10: a closed member is struck ({pl})")
pl = P.batch_clean([batch, iss(2, "a", "CLOSED"), iss(3, "b", "CLOSED"), iss(4, "c", "CLOSED")]); check(len(pl) == 1 and pl[0]["action"] == "close", "row 10: a batch with no open member closes")
check(P.batch_clean([batch, iss(2, "a", "CLOSED"), iss(3, "b", "CLOSED")])[0]["action"] == "strike", "row 10: a member that is not known counts as open")
class W:
    def __init__(s, issues): s.issues, s.calls = issues, []
    def __call__(s, *a, **kw):
        s.calls.append((a, kw))
        if a[:2] == ("issue", "list"): return 0, json.dumps([{**x, "labels": [{"name": l} for l in x["labels"]]} for x in s.issues])
        if a[:2] == ("pr", "list"): return 0, "[]"
        return 0, ""
def tick(w, st, now, **kw): return P.tick(w, lambda m: None, lambda m: None, now=now, questions=lambda: set(), st=st, api=lambda path: (0, "[]"), **kw)
w = W([batch, iss(2, "a", "CLOSED"), iss(3, "b"), iss(4, "c")]); st = {}
tick(w, st, T0)
check(any(a[:2] == ("issue", "edit") and a[2] == "1" and "~~#2" in kw.get("input", "") for a, kw in w.calls), "row 10: tick strikes the closed member")
n = len(w.calls); tick(w, st, T0 + 7200)
check(not [c for c in w.calls[n:] if c[0][:2] == ("issue", "edit") and c[0][2] == "1"], "row 10: once a day")
w = W([batch, iss(2, "a", "CLOSED"), iss(3, "b", "CLOSED"), iss(4, "c", "CLOSED")]); tick(w, {}, T0)
check(any(a[:3] == ("issue", "close", "1") and "--comment" in a for a, kw in w.calls), "row 10: tick closes a batch with no open member")
check({e["kind"] for e in logged("parked") if e["issue"] == 1} >= {"rewrite", "close"} or {e["kind"] for e in logged("parked")} >= {"close"}, "row 10: strike and close are logged")
with flag("batch", "off"):
    w = W([batch, iss(2, "a", "CLOSED"), iss(3, "b", "CLOSED"), iss(4, "c", "CLOSED")]); tick(w, {}, T0)
    check(not [a for a, kw in w.calls if a[:2] in (("issue", "close"), ("issue", "edit")) and a[2] == "1"], "row 10: flag off leaves the batch alone (today)")

# ---------------------------------------------------------------- row 11: polish lists
check(not P.code_note("- CI not run yet") and not P.code_note("- no change needed here") and P.code_note("- rename the helper in talents.js"), "row 11: notes that are not code tasks are recognised")
with flag("polish", "off"): check(P.code_note("- CI not run yet"), "row 11: flag off keeps every note")
due = iss(10, "Polish backlog (core)", labels=["core", "later"], body="Rolling list\n\n" + "\n".join(f"- n{k}" for k in range(8)), at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - 90000)))
check(P.polish_due(due, [], T0) and not P.polish_due(due, [], T0, last=T0 - 86400) and P.polish_due(due, [], T0, last=T0 - 8 * 86400), "row 11: one list per lane per week")
with flag("polish", "off"): check(P.polish_due(due, [], T0, last=T0 - 86400), "row 11: flag off = no weekly limit")
mixed = {**due, "body": "Rolling list\n\n" + "\n".join(f"- n{k}" for k in range(8)) + "\n- CI not run yet"}
w = W([mixed]); tick(w, {}, T0)
ed = [kw.get("input", "") for a, kw in w.calls if a[:2] == ("issue", "edit") and "ready-for-agent" in a]
check(ed and "CI not run yet" not in ed[0] and "- n7" in ed[0], f"row 11: a note that is no code task is dropped from the promoted list ({ed})")
check(any("not code tasks" in e["why"] for e in logged("parked")), "row 11: the dropped note is logged")
two = [iss(20, "Polish backlog (pack)", labels=["pack", "later"], body="L\n\n- old one", at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - 600))),
       iss(21, "Polish backlog (pack)", labels=["pack", "later"], body="L\n\n- new one", at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - 300)))]
check(P.twin_lists(two) == [(two[1], two[0])] and P.twin_lists(two[:1]) == [], "row 11: twin_lists keeps the newest")
w = W(two); tick(w, {}, T0)
check(any(a[:3] == ("issue", "close", "20") for a, kw in w.calls) and any(a[:3] == ("issue", "comment", "21") and "- old one" in kw.get("input", "") for a, kw in w.calls), "row 11: the twin's notes move to the newer list, then it closes")
check(any(e["issue"] == 20 and e["kind"] == "fold" for e in logged("parked")), "row 11: the twin merge is logged")
st = {}; w = W([due]); tick(w, st, T0); n = len(w.calls)
w2 = W([{**due, "number": 11, "labels": ["core", "later"]}]); tick(w2, st, T0 + 7200)
check(not [1 for a, kw in w2.calls if a[:2] == ("issue", "edit") and "ready-for-agent" in a], "row 11: a second list of the lane is not promoted within the week")
w3 = W([{**due, "number": 11, "labels": ["core", "later"]}]); tick(w3, st, T0 + 8 * 86400)
check([1 for a, kw in w3.calls if a[:2] == ("issue", "edit") and "ready-for-agent" in a], "row 11: after the week it is")

# ---------------------------------------------------------------- row 12: canary
check(CN.due({"started": T0 - 7 * 3600}, T0, 0) is None, "row 12: not after 6 h")
check(CN.due({"started": T0 - 7 * 3600}, T0, T0 - 600) is None, "row 12: a tools change inside the day does not start another")
check(CN.due({"started": T0 - 25 * 3600}, T0, 0) == "every 24 h", "row 12: once a day")
with flag("canary", "off"):
    check(CN.due({"started": T0 - 7 * 3600}, T0, 0, gap_min=360) == "every 6 h", "row 12: flag off = today's cadence (config canary_minutes is 1440 since #4344, so the old gap is passed)")

# ---------------------------------------------------------------- rows 1, 3, 4, 5 (merged on 15 Dec): one check each
F = S.parse_findings("FINDING: 3 @tools/runner/a.py:2 first\nFINDING: 4 @tools/runner/gone.py:1 stale")
rd = lambda p: "a\nb\n" if p == "tools/runner/a.py" else None
p1 = S.plan_followup(5, F, 0, None, read=rd, day="2026-12-15")
check(p1["action"] == "create" and len(p1["issue_lines"]) == 1 and len(p1["dropped"]) == 1, "row 1: one rolling issue per area; a finding whose line is gone is dropped")
p2 = S.plan_followup(6, F[:1], 3, "x\n" + p1["issue_lines"][0], read=rd)
check(p2["action"] == "none", "row 1: the same finding is not added twice (fingerprint)")
check(S.plan_followup(7, F[:1], S.FOLLOWUP_LIMIT, None, read=rd)["action"] == "none" and S.FOLLOWUP_LIMIT == 20, "row 1: the limit of 20 holds")
nb, k = S.prune_body("- [3/medium] old fp:aaaaaaaa d:2026-12-01\n- [3/medium] new fp:bbbbbbbb d:2026-12-12", "2026-12-15")
check(k == 1 and "] old" not in nb and "new" in nb, "row 1: lines older than 7 days are pruned")
import nightly as N, retro_answers as RA
check(N.standing_in([{"number": 9, "title": "Daily retro"}, {"number": 4, "title": "Daily retro"}, {"number": 2, "title": "Daily retro 2026-12-01"}])["number"] == 4, "row 3: ONE standing retro issue (the lowest number)")
rep = "<!-- retro-day 2026-12-01 -->\nRETRO: cap the core lane | EVIDENCE: #1\n"
check(RA.DROP_DAYS == 3 and RA.standing_status([rep], "2026-12-10")[1] and not RA.standing_status([rep], "2026-12-03")[1], "row 3: an unanswered proposal drops after 3 days")
import deploy_watch as W4
J = lambda *js: [{"name": n, "conclusion": c, "steps": []} for n, c in js]
check(W4.classify_run(J(("deploy", "success"), ("pregen", "cancelled")))[0] == "ignore" and W4.classify_run(J(("deploy", "cancelled")), "cancelled")[0] == "ignore" and W4.classify_run(J(("deploy", "failure")))[0] == "real", "row 4: a green deploy with a cancelled pregen run, or a superseded run, is no alarm")
import findwork as FW
check(FW.groom_close_ok(["groomed, made ready: #12 #13"]) and not FW.groom_close_ok(["grooming done"]), "row 5: a groom close must list the issues it made ready")

# ---------------------------------------------------------------- the fold script and its undo
runs = Path(tempfile.mkdtemp())
OLDA = {"number": 100, "title": "Follow-up from PR #10: low-priority review findings", "labels": [{"name": "followup"}], "body": "intro\n- [3/medium] @tools/runner/a.py:3 one (PR #10) fp:aaaaaaaa\n- [4/low] @tools/runner/b.py:9 two (PR #10) fp:bbbbbbbb"}
OLDB = {"number": 101, "title": "Follow-up from PR #11: low-priority review findings", "labels": [{"name": "followup"}], "body": "- [3/medium] @oren2/talents.js:5 game point (PR #11) fp:cccccccc"}
OLDC = {"number": 102, "title": "Follow-up from PR #12: low-priority review findings", "labels": [{"name": "followup"}, {"name": "in-progress"}], "body": "- [3/medium] @tools/runner/a.py:3 running (PR #12)"}
ROLL = {"number": 200, "title": S.followup_title("runner"), "labels": [{"name": "followup"}], "body": "head\n- [3/medium] @tools/runner/a.py:3 one (PR #10) fp:aaaaaaaa d:2026-12-14"}
class FG:
    def __init__(s): s.calls, s.n = [], 900
    def __call__(s, *a, **kw):
        s.calls.append(a)
        if a[:2] == ("issue", "list"): return 0, json.dumps([OLDA, OLDB, OLDC, ROLL])
        if a[:2] == ("issue", "create"): s.n += 1; return 0, f"https://github.com/o/r/issues/{s.n}"
        return 0, ""
fg = FG(); out = []
dry = FF.apply(fg, runs, day="2026-12-16", apply_=False, say=out.append)
check([a[:2] for a in fg.calls] == [("issue", "list")] and len(dry) == 2 and not (runs / FF.UNDO).exists(), f"fold: the dry run writes nothing ({fg.calls})")
fg = FG(); done = FF.apply(fg, runs, day="2026-12-16", apply_=True, say=out.append)
closes = [a for a in fg.calls if a[:2] == ("issue", "close")]
check(len(done) == 2 and sorted(a[2] for a in closes) == ["100", "101"] and all("--comment" in a for a in closes), f"fold: each fold is a comment + close, the running one is left ({closes})")
ed = [a for a in fg.calls if a[:2] == ("issue", "edit")]
check(len(ed) == 1 and ed[0][2] == "200" and "bbbbbbbb" in ed[0][-1] and ed[0][-1].count("aaaaaaaa") == 1 and any(a[:2] == ("issue", "create") and "Follow-up (game)" in " ".join(a) for a in fg.calls), "fold: the duplicate line is not added twice, the new one is; the game area gets its rolling issue")
check((runs / FF.UNDO).exists() and len(json.loads((runs / FF.UNDO).read_text())["folds"]) == 2 and len(logged("fold_followups")) == 2, "fold: an undo file and one log line per fold")
fg2 = FG(); n = FF.undo(fg2, runs, say=out.append)
check(n == 2 and sorted(a[2] for a in fg2.calls if a[:2] == ("issue", "reopen")) == ["100", "101"], "fold: undo reopens the old issues")
check(any(a[:3] == ("issue", "close", "901") for a in fg2.calls) and not (runs / FF.UNDO).exists(), "fold: undo closes the rolling issue made by the fold and removes the file")
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): rcs = (FF.main(["--bogus"]), FF.main(["--apply", "--undo"]))
check(rcs == (2, 2), "fold: an unknown flag exits 2")

# deploy failed: the filer asks the shared check; a False verdict files nothing, none registered = as today
import deploy_watch as DW
gh_calls = []
def _gh(*a): gh_calls.append(a); return 0, "https://x/issues/7"
ST.register("deploy", lambda i: False)
done_ = DW.apply([("fail", "body")], [], _gh)
check(done_ == ["deploy no longer failing: nothing filed"] and not [c for c in gh_calls if c[:2] == ("issue", "create")], f"deploy filer honours a False still-true: {done_}")
ST.unregister("deploy"); gh_calls.clear()
done_ = DW.apply([("fail", "body")], [], _gh)
check([c for c in gh_calls if c[:2] == ("issue", "create")], "deploy filer with no check files as today")
ST.register("deploy", lambda i: i.get("status") not in ("success", "superseded") and not i.get("superseded_only"))

# ---------------------------------------------------------------- the wiring into the real code paths (fix round)
# row 2 in run_cap.on_cap: the diagnosis is a comment on the parent, no new issue; the planner runs on the parent; one per task
import run_cap as RC, starts as STS
cm, filed2, planned = [], [], []
adapters = dict(set_labels=lambda n, add=(), remove=(): True, file_issue=lambda t, b: filed2.append(t) or 999,
                start_planner=lambda diag, n, prompt: planned.append((diag, n)) or True, comment=lambda k, t: cm.append((k, t)) or True)
rd = Path(tempfile.mkdtemp()); STS._write(77, {"count": 6}, rd)
check(RC.on_cap(77, "run cap", runs=rd, now=T0, **adapters) == "replanned" and not filed2 and planned == [(77, 77)] and any(k == 77 and "only diagnosis" in t for k, t in cm), f"row 2 wired: comment on the parent, no issue, planner on the parent: {filed2} {planned} {cm}")
check(STS._read(77, rd).get("diag_done") is True, "row 2 wired: the task is marked done (one per task)")
with flag("diagnosis", "off"):
    STS._write(78, {"count": 6}, rd); filed2.clear(); planned.clear()
    RC.on_cap(78, "run cap", runs=rd, now=T0, **adapters)
    check(filed2 and planned == [(999, 78)], "row 2 flag off: today's diagnosis issue")

# row 2, the planner through the REAL starts.take as remote.launch does it: the one plan-<n> start of a parked task is let through, not counted, once
def real_planner(diag, task, prompt):
    try: STS.take(diag, f"plan-{task}", runs=rd)
    except STS.LimitHit: return False
    return True
STS._write(79, {"count": 6, "parked": T0}, rd); filed2.clear(); cm.clear()
adapters2 = {**adapters, "start_planner": real_planner}
check(RC.on_cap(79, "run cap", runs=rd, now=T0, **adapters2) == "replanned" and STS._read(79, rd).get("planner") is True, f"row 2: the planner started through the real starts.take: {STS._read(79, rd)}")
check(STS._read(79, rd).get("count") == 6 and not STS._read(79, rd).get("planner_pending"), "row 2: the planner start is not counted and the exemption is used up")
try: STS.take(79, "plan-79", runs=rd); check(False, "row 2: a second plan start is refused")
except STS.LimitHit: pass
try: STS.take(79, "worker", runs=rd); check(False, "row 2: a worker start of the parked task is still refused")
except STS.LimitHit: pass
check(not any("diagnosis issue #79" in t for _, t in cm) and any("the diagnosis is the comment above" in t for _, t in cm), f"row 2: the texts do not point at an issue that does not exist: {cm}")
check("the comment above" in RC._prompt(79, 79, "x") and "Diagnosis issue: #79" not in RC._prompt(79, 79, "x") and "Diagnosis issue: #5" in RC._prompt(79, 5, "x"), "row 2: the planner prompt names the comment, not an issue")

# row 8 in the real filer tools/file.py: a repeat is a comment; a first one is filed NOT ready until the check passed twice, and then the SAME issue is made ready
tools = Path(__file__).resolve().parent.parent
AT_STATE = {}
cmts = []
r1 = AT.for_filing("Seen on day 3: loop slow", [{"number": 40, "title": "Seen on day 1: loop slow", "labels": ["ready-for-agent", "creator:alarm"]}], lambda n, t: cmts.append(n) or True, AT_STATE, active=True, now=T0)
check(r1 == ("comment", 40, False) and cmts == [40], f"row 8: a repeat of an open ready cause is a comment: {r1} {cmts}")
r2 = AT.for_filing("Seen on day 3: other thing", [], lambda n, t: True, AT_STATE, active=True, now=T0)
check(r2 == ("file", False), f"row 8: first pass: filed, not ready: {r2}")
r3 = AT.for_filing("Seen on day 4: other thing", [{"number": 41, "title": "Seen on day 3: other thing", "labels": [{"name": "creator:alarm"}]}], lambda n, t: True, AT_STATE, active=True, now=T0)
check(r3 == ("comment", 41, True), f"row 8: the repeat is the second look: the open issue is made ready: {r3}")
check(AT.for_filing("Seen on day 3: loop slow", [{"number": 50, "title": "Seen on day 1: loop slow", "labels": ["ready-for-agent", "creator:agent"]}], lambda n, t: 1 / 0, {}, active=True, now=T0)[0] == "file", "#4655: an open issue of another creator is never matched (no comment, no relabel)")
check(AT.for_filing("Seen on day 5: gone", [], lambda n, t: True, {}, active=False, now=T0) == ("file", False), "row 8: an alarm no longer raised is not made ready")
check(AT.is_alarm_title("Board false alarm WAITS-NO-CARD: counts x") and AT.is_alarm_title("Seen on day 2: x") and not AT.is_alarm_title("Make the map bigger"), "row 8: alarm texts are recognised by a rule name or 'Seen on day'")
check(AT.cause_of("Board false alarm WAITS-NO-CARD: a") == AT.cause_of("WAITS-NO-CARD fires again at night"), "row 8: one cause per alarm rule")
sent_ = {"CI|x": {"last": T0 - 60}, "WATCHDOG|x": {"last": T0 - 60}}
check(AT.alarm_active("Seen on day 2: WATCHDOG slow", T0, sent_) is True and AT.alarm_active("Seen on day 2: a special decide", T0, sent_) is False and AT.alarm_active("t", T0, "bad") is None, "row 8: the live fact comes from the alert log, whole words only")
import file as FILE
saved8 = {k: getattr(FILE, k) for k in ("gh", "issue_list", "duplicates", "overlap_note", "open_issues")}
calls8 = []
class _P:
    returncode, stdout, stderr = 0, json.dumps({"html_url": "u", "number": 5}), ""
def fake_gh8(args, **kw): calls8.append(list(args)); return _P()
import io, contextlib
FILE.gh = fake_gh8; FILE.issue_list = lambda repo, run=None, timing=None: ([], "live"); FILE.duplicates = lambda repo, title, run=None, items=None: []; FILE.overlap_note = lambda repo, t, b, run=None, items=None: []
(R.RUNS / "alerts.json").write_text(json.dumps({"sent": {"WAITS-NO-CARD|x": {"last": time.time()}}}), encoding="utf-8")   # the alarm is raised now: the live fact
openrows = []; FILE.open_issues = lambda repo, run=None, items=None: openrows
try:
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        rc8 = FILE.main(["issue", "--title", "Board false alarm WAITS-NO-CARD: new", "--body", "b\n\n## Acceptance\n- x", "--label", "ready-for-agent", "--creator", "alarm"])
        create = [c for c in calls8 if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/issues")]
        calls8.clear(); openrows[:] = [{"number": 5, "title": "Board false alarm WAITS-NO-CARD: new", "labels": [{"name": "creator:alarm"}]}]
        rc9 = FILE.main(["issue", "--title", "WAITS-NO-CARD again", "--body", "b\n\n## Acceptance\n- x", "--creator", "alarm"])
    check(rc8 == 0 and create and "labels[]=ready-for-agent" not in create[0], f"row 8 via file.py: filed without ready-for-agent on the first pass: {create}")
    check(rc9 == 0 and not [c for c in calls8 if c[3:4] and c[3].endswith("/issues")] and any(c[3].endswith("/issues/5/labels") for c in calls8 if len(c) > 3), f"row 8 via file.py: the second look makes #5 ready, nothing new filed: {calls8}")
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        calls8.clear(); rc10 = FILE.main(["issue", "--title", "Fix WAITS-NO-CARD false alarms", "--body", "b\n\n## Acceptance\n- x", "--label", "ready-for-agent"])   # an agent issue that only NAMES the rule
        create10 = [c for c in calls8 if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/issues")]
    check(rc10 == 0 and create10 and "labels[]=ready-for-agent" in create10[0] and not any(c[3].endswith("/comments") for c in calls8 if len(c) > 3), f"row 8 via file.py: an agent issue naming a rule is filed normally, not folded: {calls8}")
finally:
    for k, v in saved8.items(): setattr(FILE, k, v)
check("alarm_text.for_filing" in (tools / "file.py").read_text(encoding="utf-8"), "row 8: tools/file.py calls alarm_text.for_filing")

with flag("bug-reports", "off"): check(CI.real_file("t", "b", []) is None, "row 9: the test guard does not depend on the bug-reports flag")

# ---------------------------------------------------------------- #4311: diagnosis counts only worker/fix runs, still-true check, never a second one
rd4 = Path(tempfile.mkdtemp())
for k in ("resolve-90", "resolve-90", "resolve-90", "review-90", "review-90", "review-90", "plan-90", "approver-5"): STS.take(90, k, runs=rd4, lim=6)
STS.take(90, "remote-90", runs=rd4, lim=6); STS.take(90, "remote-90", runs=rd4, lim=6)
check(STS.count(90, rd4) == 2, f"#4311: 6 resolve/review runs and 2 worker runs count as 2: {STS.count(90, rd4)}")
try: [STS.take(90, "redo-pr90", runs=rd4, lim=6) for _ in range(4)]; ok_ = True
except STS.LimitHit: ok_ = False
check(ok_ and STS.count(90, rd4) == 6, "#4311: the cap is not hit by waits and merge rounds, 6 worker/fix runs still fill it")
try: STS.take(90, "remote-90", runs=rd4, lim=6); check(False, "#4311: the 7th worker/fix run hits the cap")
except STS.LimitHit: pass
# the two in-run merge-main resolve paths (runner.py resolve_round): the cloud start (take_as via with_effort -> remote.start -> launch) and the local agent() take the free name
import remote as RM, runner as RN
rd5 = Path(tempfile.mkdtemp()); oldrun = STS.RUNS
STS.RUNS = rd5
try:
    RM.HC = "hc"
    ok_run = lambda cmd, env=None: (0, json.dumps({"ok": True, "session": "s", "url": "u"}) if "--cloud" in cmd else "")
    RN.with_effort(RM.launch, "medium", None, take_as="resolve-91-1")(91, "t", "/tmp", run=ok_run)
    RN.with_effort(RM.launch, "medium", None, take_as=None)(91, "t", "/tmp", run=ok_run)
    check(STS.count(91, rd5) == 1, f"#4311: an in-run cloud merge-main resolve is free, a red-CI fix start counts: {STS.count(91, rd5)}")
finally: STS.RUNS = oldrun
import inspect
src_ = inspect.getsource(RN)
check('take_as=None if kind["ci"] else f"resolve-{n}-{rounds[0]}"' in src_ and src_.count('take_as=None if kind["ci"]') == 2, "#4311: both resolve_round paths (cloud + local agent) pass the free name for a merge-main resolve")
# still-true: closed -> nothing; open + green reviewed PR -> ONE ready comment; neither -> the diagnosis comment
def cap_case(n, **kw):
    STS._write(n, {"count": 6}, rd4); cm.clear(); filed2.clear(); planned.clear()
    return RC.on_cap(n, "run cap", runs=rd4, now=T0, **adapters, **kw)
check(cap_case(91, task_state=lambda k: "closed") == "skip" and not cm and not planned and not filed2, f"#4311: a closed task: no comment, no planner, no issue: {cm}")
check(cap_case(92, pr_status=lambda k: {"green": True, "reviewed": True}) == "skip" and len(cm) == 1 and "ready to merge" in cm[0][1] and cm[0][0] == 92 and not planned and not filed2, f"#4311: a green reviewed PR: one ready-to-merge comment, no diagnosis: {cm}")
RC.on_cap(92, "run cap", runs=rd4, now=T0, **adapters, pr_status=lambda k: {"green": True, "reviewed": True})
check(len(cm) == 1, "#4311: the ready-to-merge comment is not repeated")
check(cap_case(93, pr_status=lambda k: {"green": True, "reviewed": False}) == "replanned" and planned == [(93, 93)] and not filed2 and "only diagnosis" in cm[0][1], "#4311: a green PR without a review gets the diagnosis as a comment on the parent")
# never a second diagnosis: the state is reset by hand between rounds
STS.reset(93, rd4); STS._write(93, {**STS._read(93, rd4), "count": 6}, rd4); cm.clear(); planned.clear()
check(RC.on_cap(93, "run cap", runs=rd4, now=T0 + 99, **adapters) == "parked-final" and not cm and not planned and not filed2, f"#4311: a second cap hit after a reset parks it, no comment, no planner: {cm} {planned}")

# the state-format of the new alarm_text file is a plain dict
check(isinstance(FILE._alarm_state(), dict), "alarm state reads as a dict")

print("FAIL: " + "; ".join(fails) if fails else "ok test_creator_fixes")
sys.exit(1 if fails else 0)

"""#3335: one open issue per alarm cause (deploy failed, live tour failed, canary step, watchdog step crash): reuse + comment, a new streak after a
close names the old issue, at most one comment per hour per issue, one shared helper. Synthetic data. Run: python3 tools/runner/test_3335_alarm_reuse.py"""
import os, re, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-3335-"); os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import alarm_issue as A, deploy_watch as W, crash_issue as CI, canary as C

T0, H = 1_800_000_000, 3600
# ---- helper
st = {}
assert A.may_comment(st, 5, T0) and not A.may_comment(st, 5, T0 + 59 * 60) and A.may_comment(st, 5, T0 + H) and A.may_comment(st, 6, T0 + 1), "one per hour per issue"
assert A.open_number([{"number": 3, "title": "Deploy failed"}, {"number": 4, "title": "Live tour failed after deploy abc"}], prefix="Live tour failed") == "4"
assert A.follow_line(None) == "" and "#9" in A.follow_line(9)
import ast
for f in ("deploy_watch", "crash_issue", "canary"):
    assert "alarm_issue" in (Path(__file__).parent / f"{f}.py").read_text(encoding="utf-8"), f"{f} uses the shared helper"

# ---- deploy failed + live tour (deploy_watch.apply)
class GH:
    def __init__(s): s.calls = []
    def __call__(s, *a):
        s.calls.append(list(a)); return (0, "https://github.com/o/i/issues/90\n") if a[:2] == ("issue", "create") else (0, "")
def real(g): return [c for c in g.calls if c[0] != "label"]
fail = lambda sha: ("fail", W.fail_body(sha * 40, "u"))
g, s = GH(), {}
W.apply([fail("a")], [], g, st=s, now=T0)
assert [c[:2] for c in real(g)] == [["issue", "create"]] and A.last_issue(s, "deploy") == 90, real(g)
g = GH(); W.apply([fail("b")], [{"number": 90, "title": "Deploy failed"}], g, st=s, now=T0 + 600)
assert [c[:3] for c in real(g)] == [["issue", "comment", "90"]], "the open issue is reused: a comment with the new commit"
g = GH(); W.apply([fail("c")], [{"number": 90, "title": "Deploy failed"}], g, st=s, now=T0 + 1200)
assert real(g) == [], "a second comment within the hour is held"
g = GH(); W.apply([fail("d")], [{"number": 90, "title": "Deploy failed"}], g, st=s, now=T0 + H + 700)
assert [c[:3] for c in real(g)] == [["issue", "comment", "90"]], "an hour later: comments again"
g = GH(); W.apply([fail("e")], [], g, st=s, now=T0 + 5 * H)      # #90 was closed meanwhile (not in the open list)
cr = real(g)[0]; assert cr[:2] == ["issue", "create"] and "Follows #90" in cr[cr.index("--body") + 1], cr
# live tour: one open issue for the cause, whatever the sha
tour = lambda sha, prev="fail": ("tour", sha * 40, "merge", "story: broken", prev, "o/g")
g, s = GH(), {}
W.apply([tour("a")], [], g, files_of=lambda r, x: ["oren2/a.js"], st=s, now=T0)
c = real(g); assert c[0][:2] == ["issue", "create"] and "Live tour failed after deploy aaaaaaa" in c[0], c
TI = [{"number": 90, "title": "Live tour failed after deploy aaaaaaa"}]
g = GH(); W.apply([tour("b")], TI, g, files_of=lambda r, x: ["oren2/a.js"], st=s, now=T0 + 600)
c = real(g); assert [x[:3] for x in c] == [["issue", "comment", "90"]] and "bbbbbbb" in c[0][-1], ("a new sha is a comment on the open tour issue", c)
g = GH(); W.apply([tour("c")], TI, g, files_of=lambda r, x: ["oren2/a.js"], st=s, now=T0 + 900)
assert real(g) == [], "comment cap: once per hour"
g = GH(); W.apply([tour("d")], [], g, files_of=lambda r, x: ["oren2/a.js"], st=s, now=T0 + 6 * H)
c = real(g); assert c[0][:2] == ["issue", "create"] and "Follows #90" in c[0][c[0].index("--body") + 1], ("new streak after a close names the old issue", c)

# ---- canary step P0
class Run:
    def __init__(s, open_rows): s.calls, s.rows = [], open_rows
    def __call__(s, cmd, env=None):
        s.calls.append(cmd)
        if cmd[:3] == ["gh", "issue", "list"]: return 0, json.dumps(s.rows)
        if cmd[:3] == ["gh", "issue", "create"]: return 0, "https://github.com/o/i/issues/55\n"
        return 0, ""
logs = []
r, s = Run([]), {}
C._p0(r, "pr", 7, "late", logs.append, st=s, now=T0)
assert any(c[:3] == ["gh", "issue", "create"] for c in r.calls) and A.last_issue(s["alarm"], "canary:pr") == 55
r = Run([{"number": 55, "title": C.p0_title("pr")}]); C._p0(r, "pr", 8, "late", logs.append, st=s, now=T0 + 600)
assert [c[:3] for c in r.calls if c[1] == "issue" and c[2] in ("create", "comment")] == [["gh", "issue", "comment"]] and "8" in r.calls[-1][-1], ("open P0 of the step: a comment with the new canary", r.calls)
r = Run([{"number": 55, "title": C.p0_title("pr")}]); C._p0(r, "pr", 9, "late", logs.append, st=s, now=T0 + 900)
assert not [c for c in r.calls if c[2] in ("create", "comment")], "comment cap"
r = Run([]); C._p0(r, "pr", 10, "late", logs.append, st=s, now=T0 + 8 * H)
cr = next(c for c in r.calls if c[1:3] == ["issue", "create"]); assert "Follows #55" in cr[cr.index("--body") + 1], cr

# ---- watchdog step crash (crash_issue): the group's issue closed -> a new streak files a new issue naming it; a comment only once per hour
def boom(): raise KeyError("x")
try: boom()
except KeyError as e: E = e
class Fk:
    def __init__(s): s.filed, s.comments, s.state, s.c, s.n, s.closed = [], [], Path(tempfile.mkdtemp(prefix="c3335-")) / "ci.json", {}, 800, set()
    def file(s, title, body, labels): s.filed.append((title, body)); s.n += 1; return s.n
    def comment(s, num, text): s.comments.append((num, text)); return True
    def is_open(s, num): return num not in s.closed
    def rec(s, name, t): return CI.record(name, E, t, file=s.file, state_file=s.state, counts=s.c, comment=s.comment, is_open=s.is_open)
f = Fk()
for i in range(3): f.rec("a_tick", T0 + i)
assert len(f.filed) == 1
for i in range(3): f.rec("b_tick", T0 + 100 + i)
assert len(f.filed) == 1 and len(f.comments) == 1, "another step with the same cause: a comment on the open issue"
for i in range(3): f.rec("c_tick", T0 + 200 + i)
assert len(f.filed) == 1 and len(f.comments) == 1, "second comment within the hour is held"
for i in range(3): f.rec("d_tick", T0 + 2 * H + i)
assert len(f.filed) == 1 and len(f.comments) == 2, "an hour later it comments again"
f.closed.add(801); CI.ok("a_tick", counts=f.c)
for i in range(3): f.rec("a_tick", T0 + 9 * H + i)
assert len(f.filed) == 2 and "Follows #801" in f.filed[1][1], ("the closed issue's cause came back: a new issue naming the old one", f.filed)
print("ok #3335 one open issue per alarm cause")

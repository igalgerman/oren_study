"""#1827 (4): an agent-owned watchdog step that keeps crashing goes to a worker lane as ONE issue by itself. Fake clock, fake filing.
Run: python3 tools/runner/test_crash_issue.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import crash_issue as C

T0 = 1_800_000_000; H = 3600
class Fake:
    def __init__(s): s.filed = []; s.comments = []; s.state = Path(tempfile.mkdtemp(prefix="ci-")) / "crash_issue.json"; s.c = {}; s.next = 700
    def file(s, title, body, labels): s.filed.append((title, body, labels)); s.next += 1; return s.next
    def comment(s, num, text): s.comments.append((num, text)); return True
    def rec(s, name, exc, t): return C.record(name, exc, t, file=s.file, state_file=s.state, counts=s.c, comment=s.comment)

def boom():
    raise KeyError("secret-play-detail")
try: boom()
except KeyError as e: E = e

f = Fake()
# fewer than 3 crashes in a row: nothing filed (a one-off error is logged by the watchdog, not an issue)
assert f.rec("x_tick", E, T0) is None and f.rec("x_tick", E, T0 + 60) is None and f.filed == []
# a success in between resets the count
C.ok("x_tick", counts=f.c); assert f.rec("x_tick", E, T0 + 120) is None and f.rec("x_tick", E, T0 + 180) is None and f.filed == []
# the 3rd in a row files ONE issue
n = f.rec("x_tick", E, T0 + 240); assert n == 701 and len(f.filed) == 1, f.filed
title, body, labels = f.filed[0]
assert "x_tick" in title and "KeyError" in title, title
assert "secret-play-detail" not in title + body, "the exception text never goes to GitHub (it may hold play data, #786)"
assert "test_crash_issue.py" in body and "boom" in body, "the crash site (file and function) is named"
assert "## Acceptance" in body and "Out of scope" in body
assert {"ready-for-agent", "pack", "bug"} <= set(labels) and any(l.startswith("P") for l in labels), labels
# not again for the same crash within 24 h, also not after more crashes
for i in range(5): assert f.rec("x_tick", E, T0 + 300 + i * 60) is None
assert len(f.filed) == 1
# a watchdog reload keeps the filed mark (state file): a fresh counter still does not file again
f2 = Fake(); f2.state = f.state
for i in range(4): f2.rec("x_tick", E, T0 + 600 + i)
assert f2.filed == [] and f2.comments == []
# #2487: even after 24 h the same group never files a new issue
for i in range(3): f.rec("x_tick", E, T0 + 25 * H + i)
assert len(f.filed) == 1 and [c for c in f.comments if "Crash count" not in c[1]] == []   # #4343 row 9: a repeat is a count comment (once a day), never a new issue or a step comment
# #2487: 3 steps with one cause = ONE issue listing 3 steps (the 1st in the issue, the others as comments); a 4th step with another cause = a 2nd issue
g3 = Fake()
for k, st_name in enumerate(("a_tick", "b_tick", "c_tick")):
    for i in range(3): g3.rec(st_name, E, T0 + k * 3700 + i)      # #3335: one comment per hour per issue: the steps crash an hour apart
assert len(g3.filed) == 1 and [c[0] for c in g3.comments] == [701, 701], (g3.filed, g3.comments)
assert "a_tick" in g3.filed[0][1] and "b_tick" in g3.comments[0][1] and "c_tick" in g3.comments[1][1]
assert json.loads(g3.state.read_text())[C.sig("a_tick", E)]["steps"] == ["a_tick", "b_tick", "c_tick"]
for i in range(5): g3.rec("b_tick", E, T0 + 100 + i)                   # an already listed step adds nothing
assert len(g3.comments) == 2
def boom2():
    raise KeyError("other")
try: boom2()
except KeyError as e2: E2 = e2
for i in range(3): g3.rec("d_tick", E2, T0 + 200 + i)
assert len(g3.filed) == 2 and len(g3.comments) == 2 and "d_tick" in g3.filed[1][0], "another cause = its own issue"
assert "boom2" in g3.filed[1][1] and "boom2" not in g3.filed[0][1]
# same exception type at another line is another group
assert C.sig("a", E) != C.sig("a", E2) and C.sig("a", E).startswith("KeyError @ test_crash_issue.py:")
# a failed comment leaves no mark: the next crash adds it
g4 = Fake()
for i in range(3): g4.rec("a_tick", E, T0 + i)
g4.comment = lambda *a: False
for i in range(3): g4.rec("b_tick", E, T0 + 10 + i)
assert g4.comments == [] and json.loads(g4.state.read_text())[C.sig("a_tick", E)]["steps"] == ["a_tick"]
# a filing failure is retried on the next crash (not marked)
g = Fake(); g.file = lambda *a: None
for i in range(4): g.rec("z_tick", E, T0 + i)
g2 = Fake(); g2.state = g.state
for i in range(3): g2.rec("z_tick", E, T0 + 100 + i)
assert len(g2.filed) == 1, "a failed filing leaves no mark: the next crash files it"
# a filing that itself raises never raises out of the watchdog
h = Fake(); h.file = lambda *a: 1 / 0
for i in range(4): h.rec("w_tick", E, T0 + i)
# #2148: under a test (OREN_TEST=1) the default filer is never the real one: test_tick_steps crashes steps on purpose and filed junk issues #2147-#2158
real = []; C.real_file = lambda *a: real.append(a) or 999
tc = {}
for i in range(5): assert C.record("t_tick", E, T0 + 700000 + i, state_file=Fake().state, counts=tc) is None
assert real == [], "a test never reaches the real filer"
# outside a test the default filer is the real one (the rule itself still works)
os.environ.pop("OREN_TEST"); tc = {}
for i in range(3): n = C.record("t_tick", E, T0 + 800000 + i, state_file=Fake().state, counts=tc)
os.environ["OREN_TEST"] = "1"
import time as _t
for _ in range(100):
    if real and not C._filing: break                           # the filer ran AND the thread cleared its mark (the mark is dropped just after the filer returns)
    _t.sleep(0.05)
assert n is None and len(real) == 1, (n, real)                  # with the real filer the filing runs in its own thread (review of PR 2159): record() returns at once
assert "t_tick" in real[0][0] and not C._filing, "the filing thread is done and cleared"
# no thread for a crash that files nothing (fewer than 3 in a row, or filed lately)
import threading; before = threading.active_count(); tc = {}; os.environ.pop("OREN_TEST")
C.record("q_tick", E, T0 + 900000, state_file=Fake().state, counts=tc); C.record("q_tick", E, T0 + 900001, state_file=Fake().state, counts=tc)
os.environ["OREN_TEST"] = "1"; assert threading.active_count() == before and len(real) == 1
# review fix: the real comment is a plain `gh api` POST, no --repo (gh api rejects it), through R.run (privacy scrub)
import runner as R
seen = []; _run = R.run; R.run = lambda cmd, **kw: seen.append(cmd) or (0, "")
try: assert C.real_comment(701, "hi") is True
finally: R.run = _run
assert len(seen) == 1 and seen[0][:5] == ["gh", "api", "-X", "POST", f"repos/{R.REPO}/issues/701/comments"] and "--repo" not in seen[0], seen
# the watchdog hook: _step_failed calls record, step() success calls ok (source check: no live watchdog here)
src = (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
assert "crash_issue" in src and src.count("crash_issue") >= 2, "watchdog wires record() into _step_failed and ok() into step()"
print("ok #1827 a crashing step becomes one worker issue")

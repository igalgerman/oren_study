"""#2328: main has no finished tests run for N min -> ONE alarm per head sha (Slack dot + orchestrator, no owner mention). Run: python3 tools/runner/test_main_idle.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar, time
from pathlib import Path
import main_idle as M

T0 = calendar.timegm((2026, 12, 5, 10, 0, 0))
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
HEAD = {"sha": "a" * 40, "date": iso(T0)}
def run(sha, status="completed", conc="success"): return {"head_sha": sha, "status": status, "conclusion": conc}

# decide
assert M.decide(T0 + 3000, HEAD, [], 40) == "idle"                                    # 50 min, no run at all
assert M.decide(T0 + 600, HEAD, [], 40) == "young"                                    # a fresh merge is not idle yet
assert M.decide(T0 + 3000, HEAD, [run("a" * 40)], 40) == "ok"
assert M.decide(T0 + 3000, HEAD, [run("a" * 40, conc="failure")], 40) == "ok"         # red is finished (main_red handles it)
assert M.decide(T0 + 3000, HEAD, [run("a" * 40, conc="cancelled")], 40) == "idle"     # cancelled does not count
assert M.decide(T0 + 3000, HEAD, [run("a" * 40, "in_progress", None)], 40) == "idle"
assert M.decide(T0 + 3000, HEAD, [run("b" * 40)], 40) == "idle"                       # another sha's run does not count
assert M.decide(T0 + 3000, None, [], 40) == "unreadable" and M.decide(T0 + 3000, HEAD, None, 40) == "unreadable"

# tick: one alarm to Slack dot AND the orchestrator, once per sha, no owner tag
sf = Path(tempfile.mkdtemp()) / "s.json"; sent = {"post": [], "tell": []}
tick = lambda now, runs, head=HEAD: M.tick(now, lambda: (head, runs), sent["post"].append, sent["tell"].append, sf, 40, lambda *_: None)
assert tick(T0 + 3000, []) == "alarmed" and len(sent["post"]) == 1 and len(sent["tell"]) == 1
assert "@" not in sent["post"][0] and "owner" not in sent["post"][0].lower() and "40+ min" in sent["post"][0]
assert tick(T0 + 3300, []) == "again" and len(sent["post"]) == 1                      # same sha: silent
assert tick(T0 + 3300, [run("a" * 40)]) == "ok"
head2 = {"sha": "c" * 40, "date": iso(T0 + 4000)}
assert tick(T0 + 7000, [], head2) == "alarmed" and len(sent["post"]) == 2             # a new sha alarms again

# a failing sender never raises and the other still gets it
sf2 = Path(tempfile.mkdtemp()) / "s.json"; got = []
def bad(t): raise RuntimeError("slack down")
assert M.tick(T0 + 3000, lambda: (HEAD, []), bad, got.append, sf2, 40, lambda *_: None) == "alarmed" and len(got) == 1
def boom(): raise OSError("gh down")
assert M.tick(T0, boom, got.append, got.append, sf2, 40, lambda *_: None) == "unreadable"

# run(): gated by MIN_GAP_S, and a test run without an injected read makes no gh call
class R:
    CFG = {"main_idle_min": 40}
sf3 = Path(tempfile.mkdtemp()) / "s.json"
assert M.run(R, print, got.append, now=T0 + 3000, state_file=sf3, read=lambda: (HEAD, []), post=got.append) == "alarmed"
assert M.run(R, print, got.append, now=T0 + 3100, state_file=sf3, read=lambda: (HEAD, []), post=got.append) is None
assert M.run(R, print, got.append, now=T0 + 3000 + 301, state_file=sf3, read=lambda: (HEAD, []), post=got.append) == "again"
assert M.run(R, print, got.append) is None
print("test_main_idle: ok")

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

# tick: one alarm to the orchestrator, never Slack (#5270), once per sha, no owner tag
sf = Path(tempfile.mkdtemp()) / "s.json"; sent = {"tell": []}
tick = lambda now, runs, head=HEAD: M.tick(now, lambda: (head, runs), sent["tell"].append, sf, 40, lambda *_: None)
assert tick(T0 + 3000, []) == "alarmed" and len(sent["tell"]) == 1
assert "@" not in sent["tell"][0] and "owner" not in sent["tell"][0].lower() and "40+ min" in sent["tell"][0]
assert tick(T0 + 3300, []) == "again" and len(sent["tell"]) == 1                      # same sha: silent
assert tick(T0 + 3300, [run("a" * 40)]) == "ok"
head2 = {"sha": "c" * 40, "date": iso(T0 + 4000)}
assert tick(T0 + 7000, [], head2) == "alarmed" and len(sent["tell"]) == 2             # a new sha alarms again

# a failing sender never raises
sf2 = Path(tempfile.mkdtemp()) / "s.json"; got = []
def bad(t): raise RuntimeError("slack down")
assert M.tick(T0 + 3000, lambda: (HEAD, []), bad, sf2, 40, lambda *_: None) == "alarmed"
def boom(): raise OSError("gh down")
assert M.tick(T0, boom, got.append, sf2, 40, lambda *_: None) == "unreadable"

# run(): gated by MIN_GAP_S, and a test run without an injected read makes no gh call
class R:
    CFG = {"main_idle_min": 40}
sf3 = Path(tempfile.mkdtemp()) / "s.json"
assert M.run(R, print, got.append, now=T0 + 3000, state_file=sf3, read=lambda: (HEAD, [])) == "alarmed"
assert M.run(R, print, got.append, now=T0 + 3100, state_file=sf3, read=lambda: (HEAD, [])) is None
assert M.run(R, print, got.append, now=T0 + 3000 + 301, state_file=sf3, read=lambda: (HEAD, [])) == "again"
assert M.run(R, print, got.append) is None
print("test_main_idle: ok")

# #5302 (27 Dec): the branch list came back without a finished run: ask once more by head_sha before alarming
import json as _j
class FakeR:      # answers only the three real reads; anything else fails like gh does
    REPO, CFG = "o/r", {"branch": "main"}
    def __init__(self, by_sha): self.by_sha, self.asked = by_sha, []
    def run(self, cmd):
        path = cmd[2]; self.asked.append(path); base = "repos/o/r/actions/workflows/tests.yml/runs?"
        if path == "repos/o/r/commits/main": return 0, _j.dumps({"sha": "a" * 40, "commit": {"committer": {"date": "2027-01-01T00:00:00Z"}}})
        if path == base + "branch=main&event=push&per_page=30": return 0, _j.dumps({"workflow_runs": []})
        if path == base + "head_sha=" + "a" * 40 + "&event=push&per_page=30":
            return (1, "HTTP 502") if self.by_sha is None else (0, _j.dumps({"workflow_runs": self.by_sha}))
        return 1, "HTTP 404"
def once(by_sha):      # the watchdog's real path: no read given (OREN_TEST off for this one call, the fake is all it can reach)
    del os.environ["OREN_TEST"]
    fake, said = FakeR(by_sha), []
    got = M.run(fake, lambda *a: None, said.append, now=1_900_000_000, state_file=Path(tempfile.mkdtemp()) / "s.json", read=None)
    os.environ["OREN_TEST"] = "1"
    return got, said
fin = [{"head_sha": "a" * 40, "status": "completed", "conclusion": "success"}]
assert once(fin) == ("ok", []), once(fin)                                         # found by sha: no alarm
got, said = once([]); assert got == "alarmed" and len(said) == 1, (got, said)      # still nothing: the alarm stays
assert once(None) == ("unreadable", [])                                           # the second read failed: changes nothing
print("ok #5302 main_idle asks by head_sha before alarming")

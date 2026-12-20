"""#4827 observer findings are told ONCE (tracked issue + board line); P0/SOS still wakes. Run: python3 tools/runner/test_observer_route.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import observer_route as O, observer_streak as S, ai_observer as A

class IO:
    def __init__(s): s.woke, s.made, s.board_, s.open = [], [], [], {}
    def tell(s, t): s.woke.append(t)
    def board(s, t): s.board_.append(t)
    def find_open(s, mk): return s.open.get(mk, 0)
    def create(s, title, body, labels):
        n = 900 + len(s.made); s.made.append((title, body, labels)); s.open[O.marker(O.key(body.split("\n\n")[1]))] = n; return n

F = "OBSERVER: PRs #4756 (#4264) green and reviewed but unmerged -> orchestrator: merge it"
P0 = "OBSERVER: P0 canary #4786 has no comment -> orchestrator: check now"
SOS = "OBSERVER: SOS is on and nobody answers -> orchestrator: look"

# a new finding: ONE issue, one board line, no wake
io = IO(); r = O.route([F], io)
assert len(io.made) == 1 and io.woke == [] and len(io.board_) == 1 and "1 new" in io.board_[0] and "[observer-finding #4756]" in io.made[0][0] and io.made[0][2] == []
# the same finding again (any wording): not told again, no new issue, no wake
F_again = "OBSERVER: #4756 still green, still unmerged, other words -> orchestrator: merge"
r = O.route([F, F_again], io)
assert len(io.made) == 1 and io.woke == [] and r["tracked"] == ["#4756", "#4756"] and r["filed"] == []
# P0 and SOS still wake at once, and file no issue
io = IO(); r = O.route([P0, SOS], io)
assert len(io.woke) == 1 and "P0" in io.woke[0] and "SOS" in io.woke[0] and io.made == []
# a filing failure is counted, not lost silently, never a wake
io = IO(); io.create = lambda *a: 0; r = O.route([F], io)
assert r["failed"] == ["#4756"] and io.woke == [] and "1 not filed" in io.board_[0]
print("ok route")

# report(): the cloud relay uses it; a repeat inside the same state is dropped by `fresh` AND by the tracked issue
A.STATE = Path(os.environ["RUNNER_RUNS"]) / "ai.json"; A.LAST = Path(os.environ["RUNNER_RUNS"]) / "ai.last"
io = IO(); A.ROUTE_IO = io; told = []
A.report(True, F + "\n" + P0, told.append, lambda m: None, 1_000_000.0)
assert len(io.made) == 1 and len(io.woke) == 1 and told == []        # the wake goes through io.tell here; the board gets the count
A.report(True, F + "\n" + P0, told.append, lambda m: None, 1_000_000.0 + 7 * 3600)   # past the 6 h repeat filter
assert len(io.made) == 1                                              # tracked: no second issue
print("ok report")

# streak: the repeat count is a board line (no wake) and is skipped when a tracked issue is open
sio = S.LiveIO.__new__(S.LiveIO); calls = []
sio.run = lambda cmd, **k: (calls.append(cmd), (0, ""))[1]
import notes; boards = []; notes.board = lambda t, path=None: boards.append(t) or 0
sio.tell("orchestrator", "[observer-streak #5]: reported 3 of the last 4 rounds"); assert boards and calls == []
sio.tell("orchestrator", "[observer-streak #5]: P0 canary reported 3 of the last 4 rounds"); assert calls     # P0 wakes
sio.find_open = lambda mk: 77 if mk == "[observer-finding #5]" else 0; assert sio.tracked("#5") and not sio.tracked("#6")
class IO2(IO):
    def __init__(s): super().__init__(); s.told, s.comments = [], []
    tracked = lambda s, k: True
    def comment(s, n, b): s.comments.append(n)
    def tell(s, r, t): s.told.append(t)
    def issue_state(s, n): return "open"
    def declined(s, n): return False
io = IO2(); st = {}
for i in range(4): S.process_round([F], st, io, f"feed{i}", "2026-12-01")
assert io.comments == [] and io.told == []
print("ok streak"); print("ALL OK")

"""#3759: the observer's repeated finding gets one escalation (owner order of 12 Dec). Run: python3 tools/runner/test_observer_streak.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import observer_streak as S

class IO:
    def __init__(s): s.comments, s.made, s.told, s.states, s.open_marker, s.declined_n = [], [], [], {}, {}, set()
    def comment(s, n, body): s.comments.append((n, body))
    def create(s, title, body, labels): s.made.append((title, body, labels)); n = 900 + len(s.made); s.states[n] = "open"; return n
    def tell(s, role, text): s.told.append((role, text))
    def issue_state(s, n): return s.states.get(n)
    def find_open(s, marker): return s.open_marker.get(marker, 0)
    def declined(s, n): return n in s.declined_n

F = "OBSERVER: #141 ready-for-human but still Blocked by #140 (open) -> orchestrator: label blocked"
F2 = "OBSERVER: #141 something else entirely, other words, other kind -> worker: fix it"   # same number, other wording and kind
OTHER = "OBSERVER: PR #77 red check nobody fixes -> worker: fix"
NONE = "OBSERVER: the runner log shows the same error again -> orchestrator: look"
def rounds(io, st, seq, day="2026-12-01"):
    for i, fs in enumerate(seq): S.process_round(fs, st, io, f"feed{i}", day)

# ---- point 1: matched by the number only; the role is the one in the finding line ----
assert S.item(F) == S.item(F2) == "#141" and S.item(OTHER) == "#77" and S.item(NONE) is None
assert S.role(F) == "orchestrator" and S.role(F2) == "worker" and S.role(OTHER) == "worker"
assert S.role("OBSERVER: #5 x -> owner: decide") == "orchestrator" and S.role("OBSERVER: #5 x") == "orchestrator"   # never the owner
io, st = IO(), {}
rounds(io, st, [[F], [F2], [F]])                       # three different wordings/kinds, one number: it counts
assert len(io.comments) == 1 and io.comments[0][0] == 141 and io.told[0][0] == "orchestrator"
io, st = IO(), {}
rounds(io, st, [[OTHER]] * 3)
assert io.told == [("worker", io.told[0][1])] and "#77" in io.told[0][1]
print("ok point 1")

# ---- point 2: comment on the named item, never an issue, never `manual`; an issue only when no item is named ----
io, st = IO(), {}
rounds(io, st, [[F]] * 3)
n, body = io.comments[0]
assert n == 141 and "feed2" in body and "orchestrator" in body and io.made == []
io, st = IO(), {}
rounds(io, st, [[NONE]] * 3)
assert io.comments == [] and len(io.made) == 1 and io.made[0][2] == [] and "manual" not in io.made[0][2] and "worker" not in io.made[0][1] and "orchestrator" in io.made[0][1]
assert len(io.told) == 1
rounds(io, st, [[NONE]] * 4)                           # its issue is open: nothing more, no new send
assert len(io.made) == 1 and len(io.told) == 1
io.states[901] = "closed"
rounds(io, st, [[NONE]] * 2); assert len(io.made) == 1  # after the close: not at once
rounds(io, st, [[NONE]]);     assert len(io.made) == 2  # 3 new rounds
io, st = IO(), {}
io.open_marker[S.marker(S.text_key(NONE))] = 555        # an open issue for that exact problem already exists
rounds(io, st, [[NONE]] * 4); assert io.made == [] and io.told == []
print("ok point 2")

# ---- point 3: a `declined` answer silences it while the item is unchanged ----
io, st = IO(), {}
io.declined_n.add(141)
rounds(io, st, [[F]] * 6); assert io.comments == [] and io.told == []
io.declined_n.clear()                                    # the item changed: the answer no longer holds
rounds(io, st, [[F]] * 3); assert len(io.comments) == 1
assert S.DECLINED.search("ANSWER 2: declined: not a problem") and S.DECLINED.search("OBSERVER: declined: x") and not S.DECLINED.search("ANSWER 2: #55")
print("ok point 3")

# ---- point 4: 3 of the last 4 rounds (a gap is allowed), and at most 3 escalations a day ----
io, st = IO(), {}
rounds(io, st, [[F], [], [F]]); assert io.comments == []        # 2 of 3
rounds(io, st, [[F]]);          assert len(io.comments) == 1    # 3 of the last 4 (a gap in between)
io, st = IO(), {}
rounds(io, st, [[F], [], [], [F], [F]]); assert io.comments == []   # 3 hits but over 5 rounds: the window is 4
io, st = IO(), {}
many = [f"OBSERVER: #{n} problem {n} -> worker: fix" for n in range(201, 206)]
rounds(io, st, [many] * 3, day="2026-12-02")
assert len(io.comments) == 3 and len(io.told) == 3              # cap: 3 a day
rounds(io, st, [many] * 1, day="2026-12-03")                    # next day: the waiting ones go
assert len(io.comments) == 5
print("ok point 4")

# ---- no play data / name in the text ----
import scrub
scrub.names = lambda: ["KIDNAME"]; scrub._CACHE.clear()
io, st = IO(), {}
rounds(io, st, [["OBSERVER: #141 KIDNAME played 42 min -> orchestrator: x"]] * 3)
assert "KIDNAME" not in io.comments[0][1]
io, st = IO(), {}
rounds(io, st, [["OBSERVER: KIDNAME logs again -> orchestrator: x"]] * 3)
assert "KIDNAME" not in io.made[0][1] and "KIDNAME" not in io.made[0][0]
print("ok privacy")

# ---- only trusted comments are read ----
cs = [{"body": F, "user": {"login": "stranger"}, "created_at": "2026-12-01T00:00:00Z"},
      {"body": F, "user": {"login": "igalgerman"}, "created_at": "2026-12-01T03:00:00Z"}]
assert [c["created_at"] for c in S.trusted(cs)] == ["2026-12-01T03:00:00Z"]
print("ok trusted")

# ---- the relay feeds every unseen trusted round ----
import ai_observer as A
A.STATE = Path(os.environ["RUNNER_RUNS"]) / "st.json"
io = IO(); A.STREAK_IO = io
cs = [{"body": F, "user": {"login": "igalgerman"}, "created_at": f"2026-12-01T0{i}:00:00Z", "html_url": f"https://x/{i}"} for i in range(3)]
A.streak_rounds(cs, "")
assert len(io.comments) == 1 and "https://x/2" in io.comments[0][1]
A.streak_rounds(cs, "2026-12-01T02:00:00Z")      # already seen: no new round
assert len(io.comments) == 1
print("ok relay")
print("ALL OK")

"""#3759: a finding unchanged for 3 observer rounds opens ONE issue with an owner role. Run: python3 tools/runner/test_observer_streak.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import observer_streak as S

class IO:
    def __init__(s): s.made, s.told, s.states, s.open_marker = [], [], {}, {}
    def create(s, title, body, labels): s.made.append((title, body, labels)); n = 900 + len(s.made); s.states[n] = "open"; return n
    def tell(s, role, text): s.told.append((role, text))
    def issue_state(s, n): return s.states.get(n)
    def find_open(s, marker): return s.open_marker.get(marker, 0)

F = "OBSERVER: #141 ready-for-human but still Blocked by #140 (open) -> orchestrator: label blocked"
F2 = "OBSERVER: #141 label ready-for-agent contradicts Blocked by #140, again -> inbox: fix label"   # reworded, same issue + kind
OTHER = "OBSERVER: PR #77 red check nobody fixes -> worker: fix"

# ---- kind and role by a written rule ----
assert S.kind(F) == "labels" and S.kind(OTHER) == "ci" and S.kind("OBSERVER: #5 something odd -> x") == "other"
assert S.role("labels") == "inbox" and S.role("ci") == "orchestrator" and S.role("other") == "orchestrator"
assert S.item(F) == S.item(F2) == "#141|labels" and S.item(OTHER) == "#77|ci"
assert S.item("OBSERVER: no number here -> x") is None
print("ok kind")

# ---- 1 or 2 rounds open none; the 3rd opens exactly one ----
io, st = IO(), {}
S.process_round([F], st, io, "feed#1"); S.process_round([F2], st, io, "feed#2")
assert io.made == [] and io.told == []
S.process_round([F], st, io, "feed#3")
assert len(io.made) == 1 and len(io.told) == 1
title, body, labels = io.made[0]
assert "manual" in labels and "#141" in body and "feed#3" in body and "inbox" in body, (title, body, labels)
assert io.told[0][0] == "inbox"
print("ok three rounds")

# ---- a gap breaks the streak ----
io, st = IO(), {}
S.process_round([F], st, io, "a"); S.process_round([F], st, io, "b"); S.process_round([], st, io, "c"); S.process_round([F], st, io, "d")
assert io.made == []
print("ok gap")

# ---- while open: nothing more, no new send ----
io, st = IO(), {}
for i in range(3): S.process_round([F], st, io, f"r{i}")
for i in range(6): S.process_round([F2], st, io, f"s{i}")
assert len(io.made) == 1 and len(io.told) == 1
# ---- after close: only after 3 NEW rounds ----
io.states[901] = "closed"
S.process_round([F], st, io, "t1"); S.process_round([F], st, io, "t2")
assert len(io.made) == 1
S.process_round([F], st, io, "t3")
assert len(io.made) == 2 and len(io.told) == 2
print("ok open/closed")

# ---- an existing open issue for that exact problem: no new issue ----
io, st = IO(), {}
io.open_marker[S.marker("#141|labels")] = 555
for i in range(4): S.process_round([F], st, io, f"u{i}")
assert io.made == [] and io.told == []
print("ok existing issue")

# ---- different finding kinds are separate; two findings in a round make two issues at 3 ----
io, st = IO(), {}
for i in range(3): S.process_round([F, OTHER], st, io, f"v{i}")
assert len(io.made) == 2
print("ok two findings")

# ---- no play data / name in the issue ----
io, st = IO(), {}
leak = "OBSERVER: #141 ready-for-human, KIDNAME played 42 min -> orchestrator: label blocked"
import scrub
scrub.names = lambda: ["KIDNAME"]; scrub._CACHE.clear()
for i in range(3): S.process_round([leak], st, io, f"w{i}")
assert "KIDNAME" not in io.made[0][1] and "KIDNAME" not in io.made[0][0]
print("ok privacy")

# ---- only trusted comments are read (via the relay's reader) ----
import trust
cs = [{"body": F, "user": {"login": "stranger"}, "created_at": "2026-12-01T00:00:00Z"},
      {"body": F, "user": {"login": "igalgerman"}, "created_at": "2026-12-01T03:00:00Z"}]
assert [c["created_at"] for c in S.trusted(cs)] == ["2026-12-01T03:00:00Z"]
print("ok trusted")
print("ALL OK")

# ---- the relay feeds every unseen trusted round ----
import ai_observer as A
A.STATE = Path(tempfile.mkdtemp()) / "s.json" if False else Path(os.environ["RUNNER_RUNS"]) / "st.json"
io = IO(); A.STREAK_IO = io
cs = [{"body": F, "user": {"login": "igalgerman"}, "created_at": f"2026-12-01T0{i}:00:00Z", "html_url": f"https://x/{i}"} for i in range(3)]
A.streak_rounds(cs, "")
assert len(io.made) == 1 and "https://x/2" in io.made[0][1]
A.streak_rounds(cs, "2026-12-01T02:00:00Z")      # already seen: no new round
assert len(io.made) == 1
print("ok relay")

#!/usr/bin/env python3
"""#3338 (epic #3309 topic 3): a fix issue closes by symptom. Pure + fake io, no network. Run: python3 tools/runner/test_close_by_symptom.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import close_by_symptom as C

def rep(date, recs=(), syms=()):
    """A synthetic day report comment: SYMPTOM lines first, then RETRO lines."""
    return "\n".join([f"<!-- retro-day {date} -->", f"Daily retro {date}",
                      *[f"SYMPTOM: {n} | NOW: {'gone' if a == 0 else 'still there'} | COUNT: {b} -> {a}" for n, b, a in syms],
                      *[f"RETRO: {r} | EVIDENCE: #1" for r in recs], "HANDOFF-INSPECTOR:\nx"])

S1 = "main stays red after merges"
FILED = [rep("2026-12-01", [S1, "other thing"]), "ANSWER 1: #500", "ANSWER 2: declined: no"]
def thread(*nights): return FILED + [rep(d, syms=[(S1, b, a)]) for d, b, a in nights]

# the link: RETRO n -> ANSWER n names the ticket
assert [(t["ticket"], t["name"], t["date"]) for t in C.tracked(C.parse_reports(FILED))] == [(500, S1, "2026-12-01")]

# judging over two nights counted AFTER the merge (closed 2026-12-03): 0 = gone, lower than when filed = better, not lower = still
def st(nights, closed="2026-12-03"):
    return C.decide(thread(*nights), {500: closed})[0]["status"]
assert st([("2026-12-02", 4, 4), ("2026-12-03", 4, 4), ("2026-12-04", 4, 4), ("2026-12-05", 4, 4)]) == "still"
assert st([("2026-12-02", 4, 4), ("2026-12-04", 4, 0), ("2026-12-05", 0, 0)]) == "gone"
assert st([("2026-12-04", 4, 2), ("2026-12-05", 2, 2)]) == "better"          # lower than filed on a night, not lower on the other: not "still on both"
assert st([("2026-12-04", 4, 4), ("2026-12-05", 4, 1)]) == "better"
assert st([("2026-12-04", 4, 5), ("2026-12-05", 5, 6)]) == "still"          # worse than filed is still there
assert st([("2026-12-04", 4, 4)]) == "watching"                                # one night counted after the merge is not enough
assert st([("2026-12-02", 4, 4), ("2026-12-03", 4, 4)]) == "watching"         # nights up to the merge day do not count
assert C.decide(thread(("2026-12-04", 4, 4), ("2026-12-05", 4, 4)), {500: None})[0]["status"] == "watching"   # not merged (open): nothing to judge
assert C.decide(FILED, {500: "2026-12-03"})[0]["status"] == "watching"         # no SYMPTOM line at all yet
print("ok judging")

# 1) the retro keeps a SYMPTOM line while its fix is watched, not one night only
assert C.watched(FILED, {500: None}) == [S1]                                   # filed, not merged
assert C.watched(thread(("2026-12-04", 4, 4)), {500: "2026-12-03"}) == [S1]    # merged, one night
assert C.watched(thread(("2026-12-04", 4, 4), ("2026-12-05", 4, 4)), {500: "2026-12-03"}) == []   # judged: no longer watched
assert C.watched(thread(("2026-12-04", 4, 0), ("2026-12-05", 0, 0)), {500: "2026-12-03"}) == []
ct = (HERE.parents[1] / "docs" / "agents" / "cloud-tasks.md").read_text(encoding="utf-8")
assert "close_by_symptom.py" in ct and "watched" in ct, "the retro prompt must say: keep the SYMPTOM line while the fix is watched"
assert ct.count("\n## Nightly retro\n") == 1, "#5239: one Nightly retro heading"
assert "Play data never goes to GitHub" in ct.split("\n## Nightly retro\n")[1].split("\n## ")[0], "#5239: the play-data line stays in that section"

# fake io for the PC step
class IO:
    def __init__(self, comments, closed, fail_reopen=False):
        self.comments, self.closed, self.fail, self.reopened, self.notes, self.state = comments, closed, fail_reopen, [], [], {"reopened": {}}
    def read_comments(self): return self.comments
    def closed_on(self, n): return self.closed.get(n)
    def reopen(self, n, text):
        if self.fail: return False
        self.reopened.append((n, text)); return True
    def notify(self, text): self.notes.append(text)
    def load(self): return self.state
    def save(self, s): self.state = s

BAD = thread(("2026-12-04", 4, 4), ("2026-12-05", 4, 4))
io = IO(BAD, {500: "2026-12-03"})
# 3) still there on both nights: reopen ONCE, with the evidence
assert C.step(io, now=1000) == [500]
assert len(io.reopened) == 1 and io.reopened[0][0] == 500
ev = io.reopened[0][1]
assert "did not move" in ev and "4" in ev and "2026-12-04" in ev and "2026-12-05" in ev and "2026-12-01" in ev, ev
# 4) goes to the orchestrator, not straight to a lane: the comment/notify says so, the labels are changed by reopen()
assert len(io.notes) == 1 and "#500" in io.notes[0] and io.notes[0].startswith("[") is False
assert C.HAND_LABELS == {"add": ["blocked", "needs-orchestrator"], "remove": ["ready-for-agent", "in-progress"]}
# real_io().reopen applies the hand-off labels (fake gh)
import runner as R
calls = []
R.gh = lambda *a: (calls.append(a) or (0, "{}"))
R.REPO = "o/r"
assert C.real_io().reopen(7, "x") is True
flat = [" ".join(map(str, c)) for c in calls]
assert any("issues/7" in c and "state=open" in c for c in flat)
for l in C.HAND_LABELS["add"]: assert any("issues/7/labels" in c and f"labels[]={l}" in c and "POST" in c for c in flat), l
for l in C.HAND_LABELS["remove"]: assert any("DELETE" in c and f"issues/7/labels/{l}" in c for c in flat), l
# inline `| ANSWER: #n` on the RETRO line is tracked; two RETRO lines sharing a long prefix do not share a SYMPTOM
inl = [f"<!-- retro-day 2026-12-01 -->\nRETRO: {S1} | EVIDENCE: #1 | ANSWER: #501"]
assert [(t["ticket"], t["name"]) for t in C.tracked(C.parse_reports(inl))] == [(501, S1)]
assert not C.same(S1 + " on mondays", S1)
# the cloud-side hook is gone: post-retro does not reopen; the PC relay (cloud_retro) does
src = (HERE / "nightly.py").read_text(encoding="utf-8")
assert "close_by_symptom" in src.split("def cloud_retro")[1].split("def retro_if_due")[0]
assert "close_by_symptom" not in src.split('"post-retro"')[1]
# 5) no second reopen, no new issue (the ticket closed again and the number is still bad)
io.closed = {500: "2026-12-06"}
assert C.step(io, now=2000) == [] and len(io.reopened) == 1 and len(io.notes) == 1
assert C.reopened_count(io.state) == 1
# gone or better: stays closed
for good in ([("2026-12-04", 4, 0), ("2026-12-05", 0, 0)], [("2026-12-04", 4, 2), ("2026-12-05", 2, 3)]):
    g = IO(thread(*good), {500: "2026-12-03"})
    assert C.step(g, now=1) == [] and not g.reopened and not g.notes
# a failed reopen is retried next tick and is not counted
f = IO(BAD, {500: "2026-12-03"}, fail_reopen=True)
assert C.step(f, now=1) == [] and C.reopened_count(f.state) == 0
f.fail = False; assert C.step(f, now=2) == [500]
# an unreadable thread does nothing
assert C.step(IO(None, {}), now=1) == []
# no play data / kid name in anything the step writes: counts and ids only
assert "{{KID_NAME" not in ev and "SYMPTOM:" not in ev
print("ok step")

# 6) the SCOREBOARD line carries the count
import scoreboard as SB
assert SB.line(None, None, None, None, None, None, 2).endswith("fixes reopened by symptom 2")
assert SB.line(None, None, None, None, None, None).endswith("fixes reopened by symptom unknown")
print("test_close_by_symptom: ok")

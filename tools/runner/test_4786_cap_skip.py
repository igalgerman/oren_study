"""#4786: a task parked at the run cap at the top of the ready list never stops the lanes, and is not picked again while it stays at the cap.
Seam: runner.pass_choice (what a pass starts) and the runner.log lines it writes.
Run: python3 tools/runner/test_4786_cap_skip.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, starts

def it(n, *labels, day=10): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-{day:02d}T00:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
R.stats.read_events = lambda *a, **k: []
starts.ON_LIMIT = None
GV = {"lanes": 1, "stop": False}
lines = []; R.log_line = lines.append
def picks(issues): return [c["number"] for c, _ in R.pass_choice(issues, 0, GV["lanes"], GV, 0, lambda n: False, off=lambda n: False, refuse=lambda n: False)]

# the parked task is first in the ready order (older, higher priority); a startable one waits below it
starts._write(4544, {"count": starts.limit() + 1, "stage": "replanned", "released": True})
ISS = [it(4544, "P1", "game", "pack", day=1), it(4600, "P3", "game", "pack", day=9)]

# 1. one lane: the refused first pick does not stop the pass, the second pick starts in the same pass
assert picks(ISS) == [4600], picks(ISS)
# 2. the refusal is logged once, then not again while the task stays at the cap (it is no pick any more)
assert sum("#4544" in l and "run cap" in l for l in lines) == 1, lines
for _ in range(3): assert picks(ISS) == [4600]
assert sum("#4544" in l for l in lines) == 1, f"#4544 was picked (and refused) again while at the cap: {lines}"
# 3. alone in the queue it starts nothing and the pass says why
assert picks(ISS[:1]) == [] and any("run cap" in w and "#4544" in w for w in R.PICK_WHY), R.PICK_WHY
# 3b. a capped task is still an open blocker: an issue 'Blocked by' it does not start
dep = {**it(4601, "P1", "game", "pack", day=2), "body": "Blocked by: #4544\n\n## Acceptance\n- [ ] x\n"}
assert picks([ISS[0], dep, ISS[1]]) == [4600], picks([ISS[0], dep, ISS[1]])
# 4. released (re-spec: count reset) -> a pick again; parked again later -> logged again once
starts.reset(4544)
assert picks(ISS) == [4544], picks(ISS)
starts._write(4544, {"count": starts.limit(), "stage": "replanned", "released": True})
lines.clear(); picks(ISS); picks(ISS)
assert sum("#4544" in l and "run cap" in l for l in lines) == 1, lines
print("ok #4786 cap skip")

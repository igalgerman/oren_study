"""#5575: a task whose fix round was refused by a limit stays parked once (no release for a resolve / review step, no new park, no STUCK);
a park the orchestrator confirmed (starts.py confirm <n>) is never released by script. Run: python3 tools/runner/test_5575_park_loop.py"""
import os, sys, tempfile
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-5575-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_DIAGNOSIS"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakegh; fakegh.install()
sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import starts, run_cap, runner as R
fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

parks = []
starts.ON_DAY = lambda n, lim: parks.append(n)
starts.ON_LIMIT = lambda n, c, what: parks.append(n)
starts.HEAD_OF = lambda n, what: "ab12cd3"
starts.day_limit = lambda: 5
FIX = "VERDICT: FIX\n1. x (a.py:1)"

def resume(n, verdict="", mergeable="MERGEABLE", labels=("blocked", "manual"), sha="ab12cd3"):
    R._resume_file(n, "resumes").parent.mkdir(parents=True, exist_ok=True)
    info = {"pr": n + 1, "sha": sha, "mergeable": mergeable, "verdict": verdict, "lane": n}
    return R.auto_resume([{"number": n, "labels": list(labels)}], lambda _: info, lambda *a, **k: None, lambda *a: None, lambda *a: None)

def fix_start(n):
    try: starts.take(n, f"remote-{n}", day_lim=5); return "ran"
    except starts.LimitHit: return "refused"

# ---------- 1. the fix of a RED review is refused by the day limit: parked once, never released for a resolve / review step again
starts._day_add(10, 5, RUNS)
check(fix_start(10) == "refused" and parks == [10], f"the day limit parks the fix, got {parks}")
for verdict, mergeable in (("", "CONFLICTING"), (FIX, "CONFLICTING"), ("", "MERGEABLE")):
    check(resume(10, verdict, mergeable) == [], f"released for a step ({verdict[:12]!r}, {mergeable}) after its fix was refused")
check(parks == [10], f"one park only, got {parks}")

# 1b. the same for the run cap
starts._write(11, {"count": 9}, RUNS)
check(fix_start(11) == "refused", "the run cap refuses the fix")
check(resume(11, mergeable="CONFLICTING") == [], "cap: released for resolve after the refused fix")

# 1c. finished work still goes on: a head with a PASS is merged
check(resume(10, "VERDICT: PASS", sha="ff99aa0") == [(10, "merge")], "a PASS on a new head is released for the merge")

# 1d. the limit no longer refuses (a new day): the step is released again
starts.clear_day(10, RUNS)
check(resume(10, mergeable="CONFLICTING") == [(10, "resolve")], "a new day: the fix could run, so the step is released")

# 1e. a PR step with no refused fix is still released (#5279)
starts._write(12, {"count": 2, "day_hold": True}, RUNS); starts._day_add(12, 5, RUNS)
check(resume(12) == [(12, "review")], "no fix refused yet: the review runs")

# ---------- 2. a refused cloud fix session is a park, never STUCK
refused = lambda *a, **k: {"ok": False, "limit": True, "error": "#13: more than 5 model starts today"}
try:
    got = R.remote_fix(13, "", FIX, None, refused, None, lambda s: None, lambda: 0)
    check(False, f"a refused fix start must raise LimitHit, got {got!r}")
except starts.LimitHit: pass

# ---------- 3. a park the orchestrator confirmed is never released by script
starts._write(20, {"count": 2, "day_hold": True}, RUNS)
edits = []
starts.confirm(20, RUNS, edit=lambda *a: edits.append(a))
check(edits and "blocked" in edits[0] and "hand" in edits[0], f"confirm puts the hold labels on, got {edits}")
for verdict, mergeable in (("", "MERGEABLE"), ("", "CONFLICTING"), ("VERDICT: PASS", "MERGEABLE")):
    check(resume(20, verdict, mergeable, labels=("blocked", "hand")) == [], f"confirmed park released ({verdict!r}, {mergeable})")
wrote = []
real_gh, R.gh = R.gh, lambda *a, **k: (wrote.append(a), (0, ""))[1]
check(R.set_labels(20, add=["ready-for-agent"], remove=["blocked"]) is False and not wrote, f"set_labels released a confirmed park: {wrote}")
R.set_labels(20, add=["blocked"], remove=["in-progress"])
check(len(wrote) == 1, "adding to the hold is still written")
starts._write(21, {**starts._read(20, RUNS), "stage": "replanned", "why": "token ceiling"}, RUNS)
check(run_cap.release_token(21, starts._read(21, RUNS), RUNS, 6) is False, "release_token freed a confirmed park")
starts.reset(20, RUNS)
wrote.clear(); R.set_labels(20, remove=["blocked"])
check(len(wrote) == 1, "a hand reset ends the confirmation")
R.gh = real_gh

if fails: print("FAIL:\n" + "\n".join(fails)); sys.exit(1)
print("OK test_5575_park_loop")

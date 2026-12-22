"""#2051: a run the runner ends before the session's TOKENS comment (the issue closed / PR merged under it, or the quiet-PR rule) still waits
the token grace, so its run line is not stamped with zero tokens (resolve runs of 22 Dec, 16 and 90 s late). Run: python3 tools/runner/test_2051_late_tokens.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-2051c-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import runner as R
R.RUNS = Path(RUNS)
last = lambda: json.loads((Path(RUNS) / "stats.jsonl").read_text().splitlines()[-1])
ok_start = lambda *a: {"ok": True}
clock = [0]
sleep = lambda s: clock.__setitem__(0, clock[0] + s)
LATE = "Resolve worker: nothing to resolve.\nRESULT: DONE https://p\n`TOKENS: input=94 output=17 cache_read=455`"

def session(first):
    """get_status: the first poll is `first`; the session's comment lands only two polls later."""
    polls = [0]
    def get():
        polls[0] += 1
        return dict(first, comments=[LATE] if polls[0] >= 3 else [])
    return get

# 1. a resolve whose issue closed / PR merged under it: still ends as Ended, and its resolve_done line has the late tokens
R.stat(1, "pack", "start")
try: R.remote_task(1, "resolve", ok_start, session({"state": "working", "line": ""}), sleep, lambda: clock[0], ended=lambda: True)
except R.Ended: pass
else: raise AssertionError("an ended resolve must still raise Ended")
R.stat(1, "pack", "resolve_done", where="remote"); assert (last()["input"], last()["cache_read"]) == (94, 455), last()

# 2. a resolve ended by the quiet-PR rule waits too
by_pr = {"state": "done", "line": f"RESULT: DONE https://p ({R.remote.BY_PR})"}
R.stat(2, "pack", "start"); R.remote_task(2, "resolve", ok_start, session(by_pr), sleep, lambda: clock[0])
R.stat(2, "pack", "resolve_done", where="remote"); assert last()["input"] == 94, last()

# 3. a fix round ended by the quiet-PR rule waits too
R.stat(3, "pack", "start"); R.remote_fix(3, "", "1. fix the button", lambda *a: {"ok": False}, ok_start, session(by_pr), sleep, lambda: clock[0])
R.stat(3, "pack", "fix_done", where="remote"); assert last()["input"] == 94, last()
print("ok")

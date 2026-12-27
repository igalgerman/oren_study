"""#4338: the runner wiring of narrow fix rounds. A cloud fix round with narrow rounds on starts a NEW session whose prompt holds only the review points and
the PR diff (no issue body, no Acceptance); a round whose points were all fixed by script needs no model and is no FIX-NOT-FRESH alarm.
CI-only, fake remote (no real cloud session). Run: python3 tools/runner/test_narrow_fix_runner.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as R

BODY = "## Problem\nLONG-HISTORY-TALK\n\n## Acceptance\n- ACCEPT-ALPHA\n"
REVIEW = "Review.\nVERDICT: FIX narrow the check to words after HANDOFF SAVED"
DIFF = "diff --git a/tools/runner/a.py b/tools/runner/a.py\n+HANDOFF = 'SAVED'\n"

brief = R.narrow_brief(7, REVIEW, "lane/7", 70, DIFF)
assert "narrow the check" in brief and "+HANDOFF = 'SAVED'" in brief and "lane/7" in brief and "TOKENS:" in brief, brief
assert "LONG-HISTORY-TALK" not in brief and "ACCEPT-ALPHA" not in brief and "worker-sheet" not in brief, brief

# #4338: the local fix round: the last-line RESULT instruction, no cloud-only TOKEN_NOTE
local = R.narrow_brief(7, REVIEW, "lane/7", 70, DIFF, local=True)
assert "very last line of your final message must be `RESULT: DONE" in local and "narrow the check" in local, local
assert "TOKENS:" not in local and R.TOKEN_NOTE.strip() not in local, local
assert "very last line" not in brief, brief
from pathlib import Path
assert "pr_diff(pr), local=True) if _narrow else worker_prompt(" in (Path(R.__file__).read_text()), "the local fix call (staged_call) must use local=True"

# the fix round itself: the brief goes to a NEW session (fresh), the saved worker session gets nothing
sent, started, info = [], [], {}
res = R.remote_fix(7, "session_A", REVIEW, lambda s, t: sent.append(t) or {"ok": True}, lambda n, t, cwd, **k: started.append(t) or {"ok": True},
                   lambda: {"state": "done", "line": "RESULT: DONE https://p"}, lambda s: None, lambda: 0, br="lane/7", pr=70,
                   fresh=lambda: R.narrow_brief(7, REVIEW, "lane/7", 70, DIFF), info=info)
assert res == "RESULT: DONE https://p" and not sent and len(started) == 1 and info["fix_session"] == "fresh", (sent, started, info)
assert "+HANDOFF = 'SAVED'" in started[0] and "ACCEPT-ALPHA" not in started[0]

# a round fixed by script: no model, no FIX-NOT-FRESH alarm
assert R.fix_not_fresh(7, "remote", {"fix_session": "script"}) == ""
assert R.fix_not_fresh(7, "remote", {"fix_session": "resumed"})

# narrow_script: no script point = the text unchanged and no worktree is made
rest, done = R.narrow_script(7, 70, "lane/7", REVIEW)
assert rest == REVIEW and done is None, (rest, done)

# #5719: a script fix records the head it pushed (script_heads), and whether it did ALL the points; a failed push records nothing. git is faked
import script_heads as SH, narrow_fix as NF
HEADS, real = [], (R.run, R.mech_root, NF.run_actions)
def fake_run(a, **k):
    if a[1:3] == ["worktree", "add"]: os.makedirs(a[-2], exist_ok=True)
    return (0, HEADS.pop(0) + "\n") if a[1:2] == ["rev-parse"] else (0, "")
R.run, R.mech_root = fake_run, lambda *a, **k: (tempfile.gettempdir(), "")
WORDING = 'VERDICT: FIX WORDING a.md: "old" -> "new"'
def script_round(old, new, text, **res):
    HEADS[:] = [old, new]; NF.run_actions = lambda *a, **k: {"done": 1, "failed": [], "pushed": True, **res}
    return R.narrow_script(7, 70, "lane/7", text)[0], SH.links(R.RUNS).get(new)
rest, row = script_round("a1", "a2", WORDING)
assert not rest and row and (row["old"], row["how"], row["all"]) == ("a1", "fix", True), (rest, row)
rest, row = script_round("b1", "b2", WORDING, failed=["WORDING b.md"])
assert rest and row and row["all"] is False, ("points left for the model", rest, row)
assert script_round("c1", "c2", WORDING, pushed=False)[1] is None, "nothing pushed, nothing recorded"
R.run, R.mech_root, NF.run_actions = real
print("ok test_narrow_fix_runner")

"""#1051: every role prompt keeps the skill it must name. Run: python3 tools/runner/test_role_skills.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, recover as C

REQUIRED = {   # role -> (prompt text, skills it must name)
    "worker local": (R.worker_prompt(1, "pack"), ["mattpocock-skills:tdd", "mattpocock-skills:pr"]),
    "worker cloud": (R.remote_worker_prompt(1, "pack"), ["mattpocock-skills:tdd", "mattpocock-skills:pr"]),
    "worker bug": (R.remote_worker_prompt(1, "pack", bug=True), ["diagnosing-bugs"]),
    "reviewer local": (R.review_prompt(1, 2), ["mattpocock-skills:code-review"]),
    "reviewer cloud": (R.remote_review_prompt(1, 2), ["mattpocock-skills:code-review"]),
    "inbox": (C.INBOX_PROMPT, ["mattpocock-skills:triage", "writing-for-agents"]),
    "orchestrator": (C.ORCH_PROMPT, ["code-review", "batch"]),
    "inspector": (C.INSPECTOR_PROMPT, ["owner-round", "batch"]),
}
bad = [f"{role}: {sk}" for role, (text, skills) in REQUIRED.items() for sk in skills if sk not in text]
assert not bad, "role prompts lost a required skill: " + "; ".join(bad)
assert "if you have it" not in R.remote_review_prompt(1, 2), "the cloud reviewer must not treat code-review as optional"

# #1213: sub-agents of control sessions run on Sonnet (launch setting) and the role files say so; the executor keeps per-task models
import json, pathlib
for role in ("orchestrator", "inbox", "inspector", "executor"):
    argv = C.control_argv(role, "/m", "/p")[1]
    has = "--settings" in argv
    assert has == (role != "executor"), f"{role}: --settings {'missing' if not has else 'must not be set'}"
    if has: assert json.loads(argv[argv.index("--settings") + 1])["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == "sonnet"
root = pathlib.Path(__file__).resolve().parents[2]
for f in ("ORCHESTRATOR.md", "docs/roles/EXECUTOR.md"):
    assert "#1213" in (root / f).read_text(encoding="utf-8"), f + " lost the Sonnet sub-agent rule (#1213)"
print("OK role skills")

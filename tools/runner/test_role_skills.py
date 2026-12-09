"""#1051: every role prompt keeps the skill it must name. Run: python3 tools/runner/test_role_skills.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, recover as C

REQUIRED = {   # role -> (prompt text, skills it must name)
    "worker local": (R.worker_prompt(1, "pack"), ["mattpocock-skills:tdd", "mattpocock-skills:pr"]),
    "worker cloud": (R.remote_worker_prompt(1, "pack"), ["mattpocock-skills:tdd", "mattpocock-skills:pr"]),
    "worker bug": (R.remote_worker_prompt(1, "pack", bug=True), ["diagnosing-bugs"]),
    "reviewer local": (R.review_prompt(1, 2), ["mp-code-review"]),
    "reviewer cloud": (R.remote_review_prompt(1, 2), ["mp-code-review"]),
    "inbox": (C.INBOX_PROMPT, ["mattpocock-skills:triage", "writing-for-agents"]),
    "orchestrator": (C.ORCH_PROMPT, ["mp-code-review", "batch"]),
    "inspector": (C.INSPECTOR_PROMPT, ["owner-round", "batch"]),
}
bad = [f"{role}: {sk}" for role, (text, skills) in REQUIRED.items() for sk in skills if sk not in text]
assert not bad, "role prompts lost a required skill: " + "; ".join(bad)
assert "if you have it" not in R.remote_review_prompt(1, 2), "the cloud reviewer must not treat code-review as optional"
# #3228: the reviewer prompts name the project skill (the plugin name could not load in 17 cloud reviews); the docs-only light text is unchanged
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
assert os.path.exists(os.path.join(ROOT, ".claude", "skills", "mp-code-review", "SKILL.md")), "the project skill mp-code-review is missing"
for name, text in (("review_prompt", R.review_prompt(1, 2)), ("remote_review_prompt", R.remote_review_prompt(1, 2)), ("api_review_prompt", R.api_review_prompt(1, 2)),
                   ("ORCH_PROMPT", C.ORCH_PROMPT)):
    assert "mattpocock-skills:code-review" not in text, name + " still names the plugin skill mattpocock-skills:code-review"
assert "Skip the code-review skill" in R.LIGHT_REVIEW
print("OK role skills")

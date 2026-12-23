"""#1051: every role prompt keeps the skill it must name. Run: python3 tools/runner/test_role_skills.py"""
import os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, recover as C

REQUIRED = {   # role -> (prompt text, skills it must name)
    "worker local": (R.worker_prompt(1, "pack"), ["mattpocock-skills:tdd", "mattpocock-skills:pr"]),
    "worker cloud": (R.remote_worker_prompt(1, "pack"), ["mp-tdd", "mp-pr"]),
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
# #3329: cloud sessions cannot load the plugin: the cloud prompts name the project copy first and never the plugin name before it
for name, text in (("remote_worker_prompt", R.remote_worker_prompt(1, "pack")), ("remote_worker_prompt bug", R.remote_worker_prompt(1, "pack", bug=True)),
                   ("remote_review_prompt", R.remote_review_prompt(1, 2)), ("api_review_prompt", R.api_review_prompt(1, 2))):
    assert "mattpocock-skills:" not in text, name + " still tells the cloud session to load a plugin name"
    for sk in re.findall(r"\.claude/skills/(mp-[a-z-]+)", text):
        assert os.path.exists(os.path.join(ROOT, ".claude", "skills", sk, "SKILL.md")), sk
assert "mp-tdd" in R.remote_worker_prompt(1, "pack") and "mp-pr" in R.remote_worker_prompt(1, "pack")
assert "SKILL-LOAD-FAILED" in R.SKILL_NOTE_CLOUD and "mattpocock-skills:" not in R.SKILL_NOTE_CLOUD
assert "mattpocock-skills:tdd" in R.worker_prompt(1, "pack")   # local sessions keep the plugin name first
print("OK role skills")
# #4354: a tools task loads only what it names; the full prompt stays the default
_t = R.remote_worker_prompt(1, "pack", tools=True); _f = R.remote_worker_prompt(1, "pack")
assert R.is_tools_task("Fix runner", "edit tools/runner/runner.py") and not R.is_tools_task("x", "tools/a.py and oren2/talents.js")
assert "three-repos" not in _t and "implement-spec.md" not in _t and "only for the parts your task names" in _t
assert "three-repos" in _f and "implement-spec.md" in _f and "worker-sheet.md" in _f   # #4788: the one-page sheet, not FLOW.md whole
assert "by function" not in _t and "never read them whole" in _t and "never read them whole" in _f
assert "mp-tdd" in _t and "mp-pr" in _t and "FLOW.md" in _t
print("OK #4354 prompt")

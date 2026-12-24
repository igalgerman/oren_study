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
# #5793: skills and /status state only what is so
def doc(p): return open(os.path.join(ROOT, ".claude", p), encoding="utf-8").read()
_o = doc("skills/owner-round/SKILL.md")
assert "While self-managed is on" in _o and "take the recommended option" in _o and "as a notice" in _o and "Telegram" not in _o
assert "owner_q.py ask <window>" in _o, "self-managed off: judgment items are still filed"
assert "one screen" in doc("commands/status.md").split("Collect", 1)[1] and "8 lines" not in doc("commands/status.md")
_w = doc("skills/owner-task/SKILL.md")
assert "`handoff_owner_task_tokens`" in _w and "handoff_restart_tokens" not in _w
_t = doc("skills/three-repos/SKILL.md")
assert "inbox and workers only when an issue touches the move" in _t.split("---")[1] and "every role" not in _t
for _h in ("(6 Dec)", "part F cancelled", "REPLACED", "4 Dec", "28 Nov"):
    assert _h not in _t, "history note in three-repos: " + _h
assert "No rename" in _t and "FRESH public `sw-factory`" in _t
for _s in ("flow-upkeep", "flow-inspector", "flow-tester"):
    _x = doc(f"skills/{_s}/SKILL.md")
    assert "moved" not in _x.lower() and "text unchanged" not in _x, "history note in " + _s
print("OK role skills")
# #4354: a tools task loads only what it names; the full prompt stays the default
_t = R.remote_worker_prompt(1, "pack", tools=True); _f = R.remote_worker_prompt(1, "pack")
assert R.is_tools_task("Fix runner", "edit tools/runner/runner.py") and not R.is_tools_task("x", "tools/a.py and oren2/talents.js")
assert "three-repos" not in _t and "implement-spec.md" not in _t and "only for the parts your task names" in _t
assert "three-repos" in _f and "implement-spec.md" in _f and "worker-sheet.md" in _f   # #4788: the one-page sheet, not FLOW.md whole
assert "by function" not in _t and "never read them whole" in _t and "never read them whole" in _f
assert "mp-tdd" in _t and "mp-pr" in _t and "FLOW.md" in _t
print("OK #4354 prompt")
# #5796: the project skill copies: no dead link, no wait for a person who is not there, no vague line
def _doc(p): return open(os.path.join(ROOT, *p.split("/")), encoding="utf-8").read()
_S = {n: _doc(f".claude/skills/{n}/SKILL.md") for n in ("mp-tdd", "mp-triage", "mp-diagnosing-bugs", "mp-code-review")}
_D = "docs/agents/skills/diagnosing-bugs.md"
for p in (".claude/skills/mp-tdd/SKILL.md", ".claude/skills/mp-triage/SKILL.md", ".claude/skills/mp-diagnosing-bugs/SKILL.md", _D):
    body = re.sub(r"<!--.*?-->", "", _doc(p), flags=re.S)
    for ln in re.findall(r"\]\(([^)#\s]+)[^)]*\)", body) + re.findall(r"`(scripts/[\w./-]+)`", body):
        assert ln.startswith("http") or os.path.exists(os.path.join(ROOT, os.path.dirname(p), ln)), f"{p}: link to a missing file: {ln}"
assert all(w in _S["mp-triage"] for w in ("behaviour wanted", "acceptance points", "out of scope")), "mp-triage must say what an agent brief holds"
assert "`/mp-triage`" in _S["mp-triage"] and "`/triage`" not in _S["mp-triage"]
_t = _S["mp-tdd"]
assert "With a person in the chat, confirm them" in _t and "unattended, take them from the issue's Acceptance and name them in the PR" in _t
assert "With a person in the chat, ask:" in _t and "`mp-code-review` skill" in _t and "`code-review` skill" not in _t
for text in (_S["mp-diagnosing-bugs"], _doc(_D)):
    assert "if one kind of loop does not work, try the next on the list" in text.lower() and "Be aggressive" not in text
assert _S["mp-code-review"].count("Report every finding, each in a line or two.") == 2 and "400 words" not in _S["mp-code-review"]
print("OK #5796 skill copies")

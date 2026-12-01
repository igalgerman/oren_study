"""#1597: the skill usage check, the wired-in inventory and the visible load failure. Run: python3 tools/runner/test_skill_usage.py"""
import os, re, sys, tempfile, json
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import skill_usage as S, runner as R

ROOT = Path(__file__).resolve().parents[2]
def use(i, name): return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": "Skill", "input": {"skill": name}}]}}
def res(i, err=False): return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "is_error": err, "content": "x"}]}}
def start(text): return {"type": "user", "message": {"content": text}}

# roles come from the real runner prompts
assert S.role_of(R.remote_worker_prompt(1, "pack")) == "worker"
assert S.role_of(R.remote_worker_prompt(1, "pack", bug=True)) == "worker-bug"
assert S.role_of(R.remote_review_prompt(1, 2)) == "reviewer"
assert S.role_of(R.remote_review_prompt(1, 2, plan={"light": True})) == "reviewer-light"
assert S.role_of("hello") == ""

# scan: full name or short, failed load not counted as used
assert S.scan([use("a", "mattpocock-skills:tdd"), res("a"), use("b", "pr"), res("b", True)]) == (["tdd"], ["pr"])
assert S.scan([use("a", "pr"), res("a", True), use("b", "pr"), res("b")]) == (["pr"], [])   # retry that worked

# a review without code-review is flagged; with it, not; a docs-only light review needs none
rows = [start(R.remote_review_prompt(1, 2)), use("a", "Explore")]
r = S.row_for(rows, "s1", now=10**7)
assert r["role"] == "reviewer" and r["missing"] == ["code-review"], r
assert S.row_for([start(R.remote_review_prompt(1, 2)), use("a", "mattpocock-skills:code-review"), res("a")])["missing"] == []
assert S.row_for([start(R.remote_review_prompt(1, 2, plan={"light": True}))])["missing"] == []
assert S.row_for([start(R.remote_worker_prompt(1, "pack")), use("a", "tdd"), res("a")])["missing"] == ["pr"]
assert S.row_for([start("some other session")]) is None

# alarm text + once per 3 h
runs = Path(tempfile.mkdtemp()); S.record(r, runs); S.record(S.row_for([start(R.remote_review_prompt(1, 2))], "s2", 10**7), runs)
got = []; txt = S.tick(lambda rule, subj, t: got.append(t), now=10**7+500, runs=runs)
assert "reviewer without code-review x2" in txt and len(got) == 1, (txt, got)
S.tick(lambda rule, subj, t: got.append(t), now=10**7+600, runs=runs); assert len(got) == 1, "alarm repeated inside 3 h"
assert S.alarm_text([r], now=10**7 + 2 * S.DAY) == "", "old rows do not alarm"
assert S.alarm_text([{"ts": 1, "role": "worker", "missing": []}], now=2) == ""

# a failed load is visible: every worker/reviewer prompt says how
for p in (R.remote_worker_prompt(1, "pack"), R.worker_prompt(1, "pack"), R.remote_review_prompt(1, 2), R.api_review_prompt(1, 2)):
    assert "SKILL-LOAD-FAILED" in p, p[:80]

# inventory: every copy in docs/agents/skills is in the README table, and the table names no missing file
readme = (ROOT / "docs/agents/skills/README.md").read_text(encoding="utf-8")
files = {f.name for f in (ROOT / "docs/agents/skills").glob("*.md") if f.name != "README.md"}
named = set(re.findall(r"`([\w-]+\.md)`", readme))
assert files <= named, f"skill copies not wired in README: {sorted(files - named)}"
assert named <= files, f"README names missing files: {sorted(named - files)}"
for sk in S.REQUIRED["worker"] + S.REQUIRED["reviewer"] + S.REQUIRED["worker-bug"]:
    assert sk in readme, f"required skill {sk} missing in the inventory"
print("OK skill usage")

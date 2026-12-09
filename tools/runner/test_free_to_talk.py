"""#3205: every role stays free to talk. Run: python3 tools/runner/test_free_to_talk.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import startup as S, recover as C, role_answer as A, tempfile as T
from pathlib import Path

# 1. the startup check: every role's instructions carry the rule
assert S.RULE_MARK in C.ORCH_PROMPT + Path(S.ROOT, "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert S.free_missing() == [], S.free_missing()
d = Path(T.mkdtemp()); (d / "docs/roles").mkdir(parents=True)
for f in ("ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md", "docs/agents/free-to-talk.md"): (d / f).parent.mkdir(parents=True, exist_ok=True); (d / f).write_text("x")
miss = S.free_missing(d)
assert sorted(m.split(":")[0] for m in miss) == ["docs", "executor", "inspector", "orchestrator"], miss
assert S.free_missing(d, prompts={}) == miss
# every real prompt must fail the check when it loses the rule
for name, text in S.rule_prompts().items():
    assert S.RULE_MARK in text, name
    bad = S.free_missing(prompts={**S.rule_prompts(), name: text.replace(S.RULE_MARK, "")})
    assert bad == [f"{name}: prompt lacks '{S.RULE_MARK}'"], (name, bad)
assert set(S.rule_prompts()) == {"inbox prompt", "orchestrator prompt", "inspector prompt", "governor TALK", "governor PROMPT", "governor hourly"}
assert S.main(["free"]) == 0

# 2. first answer within 2 min, alarm at 5 min without any answer
now = 10000.0
asks = {"orchestrator": now - 400, "executor": now - 100}
assert A.late(asks, now) == ["orchestrator"]
assert A.late({"x": now - 299}, now) == []
st = {}; A.ask(st, "executor", 50.0); A.answer(st, "executor", 130.0)
assert st.get("lat") == [("executor", 80.0)] and "executor" not in st["open"]
assert A.slow([("executor", 80.0), ("inspector", 130.0)]) == ["inspector"]
print("OK free to talk")

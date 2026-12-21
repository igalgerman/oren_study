"""#3330: every control role has a handoff context limit in config.toml and it is not too high; the orchestrator's soft limit/gap are the lowered values.
Run: python3 tools/runner/test_3330_handoff_limits.py (CI only)"""
import os; os.environ["OREN_TEST"] = "1"
import tomllib
from pathlib import Path

CFG = tomllib.loads((Path(__file__).parent / "config.toml").read_text(encoding="utf-8"))
ROLES = ("orchestrator", "inspector", "executor", "inbox")
MAX_SOFT = {r: 120000 for r in ROLES}   # ceilings (#4353: owner order 16 Dec, one number = handoff_restart_tokens)
MAX_HARD = 130000
MAX_GAP_H = {"orchestrator": 1.5, "executor": 1.5}   # #3430: the executor gap     # the orchestrator's refresh gap ceiling (hours)

role = CFG.get("handoff_context_tokens_role") or {}
missing = [r for r in ROLES if r not in role]
assert not missing, f"control role(s) without a handoff limit in handoff_context_tokens_role: {missing}"
high = {r: role[r] for r in ROLES if int(role[r]) > MAX_SOFT[r]}
assert not high, f"handoff limit too high (max {MAX_SOFT}): {high}"
assert 0 < int(CFG["handoff_hard_tokens"]) <= MAX_HARD, f"handoff_hard_tokens missing or over {MAX_HARD}"
gap = CFG.get("handoff_every_h_role") or {}
for r, mx in MAX_GAP_H.items():
    assert r in gap and float(gap[r]) <= mx, f"{r}: handoff_every_h_role must be set and <= {mx} h, got {gap.get(r)}"
assert float(gap["orchestrator"]) == 1.5, f"#3886: orchestrator gap is 1.5 h, got {gap['orchestrator']}"
assert all(int(role[r]) == int(CFG["handoff_restart_tokens"]) for r in ROLES), "#4353: every role limit equals handoff_restart_tokens"
print("OK handoff limits")

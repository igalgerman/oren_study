"""#3330: every control role has a handoff context limit in config.toml and it is not too high; the orchestrator's soft limit/gap are the lowered values.
Run: python3 tools/runner/test_3330_handoff_limits.py (CI only)"""
import os; os.environ["OREN_TEST"] = "1"
import tomllib
from pathlib import Path

CFG = tomllib.loads((Path(__file__).parent / "config.toml").read_text(encoding="utf-8"))
ROLES = ("orchestrator", "inspector", "executor", "inbox")
MAX_SOFT = {"orchestrator": 60000, "inspector": 70000, "executor": 70000, "inbox": 90000}   # ceilings (#2880, #3330); raising one needs a new measurement
MAX_HARD = 130000
MAX_GAP_H = {"orchestrator": 1.0}     # the orchestrator's refresh gap ceiling (hours)

role = CFG.get("handoff_context_tokens_role") or {}
missing = [r for r in ROLES if r not in role]
assert not missing, f"control role(s) without a handoff limit in handoff_context_tokens_role: {missing}"
high = {r: role[r] for r in ROLES if int(role[r]) > MAX_SOFT[r]}
assert not high, f"handoff limit too high (max {MAX_SOFT}): {high}"
assert 0 < int(CFG["handoff_hard_tokens"]) <= MAX_HARD, f"handoff_hard_tokens missing or over {MAX_HARD}"
gap = CFG.get("handoff_every_h_role") or {}
for r, mx in MAX_GAP_H.items():
    assert r in gap and float(gap[r]) <= mx, f"{r}: handoff_every_h_role must be set and <= {mx} h, got {gap.get(r)}"
print("OK handoff limits")

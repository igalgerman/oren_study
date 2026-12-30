"""#4339 (factory 10x step 4): Opus medium is the default review effort; Opus high only for Tier R files, the core label, money and security; never below
medium. One config table sets it; the review log row names the effort and why; measure before/after; the quality guard brings the previous rule back.
Run: python3 tools/runner/test_review_effort.py"""
import json, os, sys, tempfile
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_effort as RE, review_log as RL, runner as R

def _d(*paths):
    return "".join(f"diff --git a/{p} b/{p}\n--- a/{p}\n+++ b/{p}\n@@ -1 +1 @@\n-a\n+b\n" for p in paths)

CFG = {"review_effort": {"tiered": True, "high_labels": ["core", "money", "security"]}}

# ---- 1. the rule: a Tier R path gets high, a plain tools PR gets medium (Acceptance test)
e, why = RE.pick(["pack"], [".github/workflows/ci.yml"], CFG, RUNS)
assert e == "high" and "Tier R" in why and ".github/workflows/ci.yml" in why, (e, why)
e, why = RE.pick(["pack"], ["tools/runner/merge.py"], CFG, RUNS); assert e == "high", why
e, why = RE.pick(["pack"], ["tools/runner/eta.py"], CFG, RUNS)
assert e == "medium" and "default" in why, (e, why)
# core, money, security labels; a Tier R issue label (owner merge) is Tier R too
for lab in ("core", "money", "security"):
    e, why = RE.pick([lab], ["tools/runner/eta.py"], CFG, RUNS); assert e == "high" and lab in why, (lab, e, why)
for lab in ("no-automerge", "owner-merge"):
    e, why = RE.pick([lab], ["docs/a.md"], CFG, RUNS); assert e == "high" and "Tier R" in why, (lab, why)
# money and security by file name (no such labels exist): the review is high (#5299: such a file is Tier R too, so the approver judges it; a test file is caught by its name)
for f, w in (("tools/runner/credit_review.py", "Tier R file"), ("tools/runner/auth_token.py", "Tier R file"), ("tools/runner/test_auth_token.py", "money or security file")):
    e, why = RE.pick(["pack"], [f], CFG, RUNS); assert e == "high" and w in why and f in why, (f, e, why)
assert R.review_plan(["pack"], "x", _d("tools/runner/auth_token.py"))["effort"] == "high"
# an issue effort label or a high worker effort no longer raises the review (only the four reasons do)
assert RE.pick(["effort:high"], ["tools/runner/eta.py"], CFG, RUNS, effort="xhigh")[0] == "medium"
# never below medium
assert RE.pick([], [], CFG, RUNS, effort="low")[0] == "medium"

# ---- 2. flag off (owner) = the previous rule: floors with the issue effort (effort:high -> high, asked xhigh stays)
OFF = {"review_effort": {"tiered": False}}
e, why = RE.pick(["effort:high"], ["tools/runner/eta.py"], OFF, RUNS); assert e == "high" and "previous rule" in why, (e, why)
assert RE.pick([], ["tools/runner/eta.py"], OFF, RUNS, effort="xhigh")[0] == "xhigh"
assert RE.pick(["core"], [".github/workflows/a.yml"], OFF, RUNS)[0] == "medium", "previous rule: no Tier R raise"
# a missing table = the new rule on (one place: config.toml [review_effort])
assert RE.pick(["core"], [], {}, RUNS)[0] == "high" and RE.pick([], ["tools/a.py"], {}, RUNS)[0] == "medium"
toml = (Path(R.__file__).parent / "config.toml").read_text(encoding="utf-8")
assert "[review_effort]" in toml and "tiered = true" in toml.split("[review_effort]", 1)[1].split("\n[", 1)[0], "the rule lives in config.toml [review_effort]"
assert R.CFG.get("review_effort", {}).get("high_labels") == ["core", "money", "security"], R.CFG.get("review_effort")

# ---- 3. the runner's review plan uses the rule and carries why; the review log row names effort and why
p = R.review_plan(["pack"], "x", _d(".github/workflows/ci.yml"))
assert p["model"] == "opus" and p["effort"] == "high" and "Tier R" in p["why"], p
p = R.review_plan(["pack"], "x", _d("tools/runner/eta.py"))
assert p["model"] == "opus" and p["effort"] == "medium" and p["why"], p
R.record_review(77, "abc", p, "review", "pass", n=7)
row = [r for r in RL.rows(RUNS) if r.get("pr") == 77][-1]
assert row["effort"] == "medium" and row["why"] == p["why"], row
src = Path(R.__file__).read_text(encoding="utf-8")
assert "#4339" in src.split("def process_locked", 1)[1] and "review effort {plan['effort']} ({plan.get('why')" in src, "the run log line names the effort and why"

# ---- 4. measure: weighted M per review, fix-verdict rate, escapes
T0 = 1_000_000
rows = [{"ts": T0 + i, "pr": i, "head": "h", "kind": "review", "model": "opus", "effort": "medium", "verdict": "fix" if i % 4 == 0 else "pass",
         "tokens": {"input": 100000, "output": 50000, "cache_read": 0}} for i in range(8)]
ev = [{"ts": T0 + 10, "issue": 1, "event": "merged"}, {"ts": T0 + 20, "issue": 1, "event": "start"}, {"ts": T0 + 30, "issue": 2, "event": "merged"}]
m = RE.measure(rows, ev, T0, T0 + 100)
assert m["reviews"] == 8 and m["fix_rate"] == 25.0 and m["escapes"]["count"] == 1 and m["escapes"]["total"] == 2, m
assert m["weighted_m_per_review"] > 0
line = RE.measure_line(m, "after")
assert "REVIEW-EFFORT after" in line and "fix verdicts 25 percent" in line and "escapes 1 of 2" in line, line

# ---- 5. the quality guard: fix-verdict rate falls > 5 points over 50 reviews -> the previous rule returns by the flag
def mk(n, start, fix_every):
    return [{"ts": start + i, "pr": i, "head": "h", "kind": "review", "model": "opus", "effort": "medium", "verdict": "fix" if i % fix_every == 0 else "pass"} for i in range(n)]
S = 5_000_000
before, after = mk(50, S - 1000, 3), mk(50, S, 10)                # ~34 % before, 10 % after
g = RE.guard(before + after, [], S)
assert g["decision"] == "revert" and "fix" in g["why"], g
assert RE.guard(before + mk(50, S, 3), [], S)["decision"] == "keep"
assert RE.guard(before + mk(20, S, 10), [], S)["decision"] == "wait", "fewer than 50 reviews after the switch: wait"
# escape rate rises -> revert
esc_b = [{"ts": S - 900000 + i * 10, "issue": 100 + i, "event": "merged"} for i in range(50)]
esc_a = [{"ts": S + i * 10, "issue": 200 + i, "event": "merged"} for i in range(50)] + [{"ts": S + 2000, "issue": 200 + i, "event": "start"} for i in range(5)]
g = RE.guard(before + mk(50, S, 3), esc_b + esc_a, S)
assert g["decision"] == "revert" and "escape" in g["why"], g
# check_guard writes the guard file; pick then runs the previous rule
GR = tempfile.mkdtemp(prefix="runs-guard-")
RE.mark_since(GR, now=S)
with open(Path(GR) / "review_log.jsonl", "w", encoding="utf-8") as f:
    for r in before + after: f.write(json.dumps(r) + "\n")
res = RE.check_guard(GR)
assert res and res["decision"] == "revert", res
assert RE.read_guard(GR)["off"] and RE.pick(["core"], [".github/workflows/a.yml"], CFG, GR) == ("medium", RE.pick(["core"], [".github/workflows/a.yml"], CFG, GR)[1])
assert "guard" in RE.pick(["core"], [], CFG, GR)[1]
# the runner checks the guard after each review and marks the switch time
assert "review_effort\").check_guard(RUNS)" in src and "review_effort\").mark_since(RUNS)" in src

# ---- 6. CLI: unknown flag exit 2
assert RE.main(["measure", "--bad", "x"]) == 2 and RE.main([]) == 2
assert RE.main(["measure", "--runs", GR]) == 0 and RE.main(["guard", "--runs", GR]) == 0
print("ok #4339 review effort")

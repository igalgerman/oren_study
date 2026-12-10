"""#1482: executor helpers run on Sonnet unless the owner asked for Opus (hook), headless starts log their caller, usage alarm minimum."""
import io, json, os, re, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import executor_guard as G
import usage_entities as UE

# --- the hook: Opus / Fable sub-agents of the executor
assert G.decide({"model": "sonnet", "prompt": "x"}) == "" and G.decide({"prompt": "x"}) == "" and G.decide({"model": "haiku"}) == ""
assert G.decide({"model": "opus", "prompt": "usage analysis"}), "opus without the marker is denied"
assert G.decide({"model": "claude-opus-5-5", "description": "task"}), "an Opus id is denied too"
assert G.decide({"model": "opus", "description": "TASK 7 owner-opus: deep analysis"}) == "", "owner asked for Opus: allowed"
assert G.decide({"model": "fable", "prompt": "owner-opus"}) and G.decide({"model": "claude-fable-5-2"}), "Fable is denied without owner-fable"
assert G.decide({"model": "fable", "description": "plan owner-fable"}) == "", "owner-fable allows Fable (#3333)"
assert G.decide({"model": "claude-fable-5-2", "prompt": "Owner-Fable: write the plan"}) == "", "owner-fable in the prompt allows Fable"
assert G.decide({"model": "fable", "description": "owner-opus"}), "owner-opus does not allow Fable"
assert G.decide({"model": "opus", "description": "owner-fable"}), "owner-fable does not allow Opus"
assert G.decide(None) == "" and G.decide("x") == ""

def call(d):
    out = io.StringIO(); real = sys.stdout; sys.stdout = out
    try: rc = G.main(io.StringIO(json.dumps(d)))
    finally: sys.stdout = real
    return rc, out.getvalue()
rc, o = call({"tool_name": "Agent", "tool_input": {"model": "opus", "prompt": "x"}})
assert rc == 0 and json.loads(o)["hookSpecificOutput"]["permissionDecision"] == "deny"
assert call({"tool_name": "Agent", "tool_input": {"model": "sonnet"}}) == (0, "")
assert call({"tool_name": "Bash", "tool_input": {"model": "opus"}}) == (0, ""), "only Agent calls"
assert G.main(io.StringIO("not json")) == 0
print("ok executor guard")

# --- every headless `claude -p` start logs its caller
tmp = Path(tempfile.mkdtemp()); UE.RUNS = tmp
UE.log_start("governor", "sonnet", now=1000)
UE.log_start("observer", "sonnet", now=1001)
rows = [json.loads(l) for l in (tmp / "headless_starts.jsonl").read_text().splitlines()]
assert [r["entity"] for r in rows] == ["governor", "observer"] and rows[0]["ts"] == 1000 and rows[0]["by"] and "prompt" not in rows[0]
here = Path(__file__).resolve().parent
for f in sorted(here.glob("*.py")):
    if f.name.startswith("test_") or f.name == "usage_entities.py": continue
    src = f.read_text(encoding="utf-8")
    if re.search(r'"claude"\)?(?: or "claude")?(?:,|\])\s*"-p"|\[claude, "-p"|cmd = \[shutil\.which\("claude"\) or "claude", "-p"', src) or re.search(r'"-p",\s*"--model"', src):
        assert "log_start(" in src, f"{f.name} starts a headless claude -p without usage_entities.log_start (#1482)"
print("ok headless starts log their caller")
print("PASS test_executor_guard")

"""#1482: executor helpers run on Sonnet unless the owner asked for Opus (hook), headless starts log their caller, usage alarm minimum."""
import io, json, os, re, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import executor_guard as G
import trust
import usage_entities as UE

# --- the hook: Opus / Fable sub-agents of the executor
assert G.decide({"model": "sonnet", "prompt": "x"}) == "" and G.decide({"prompt": "x"}) == "" and G.decide({"model": "haiku"}) == ""
assert G.decide({"model": "opus", "prompt": "usage analysis"}), "opus without the marker is denied"
assert G.decide({"model": "claude-opus-5-5", "description": "task"}), "an Opus id is denied too"
assert G.decide({"model": "opus", "description": "TASK 7 owner-opus: deep analysis"}) == "", "owner asked for Opus: allowed"
# --- Fable: only the owner's Fable order (#4803), gh faked
ISS = {10: {"labels": [{"name": "owner-order"}], "body": "Draw the mockup on Fable please", "comments": []},
       11: {"labels": [{"name": "creator:owner"}], "body": "mockup", "comments": [{"author": {"login": trust.OWNER}, "body": "use fable for this"}]},
       12: {"labels": [{"name": "owner-now"}], "body": "mockup", "comments": [{"author": {"login": "someone-else"}, "body": "fable"}]},
       13: {"labels": [{"name": "factory"}], "body": "run it on Fable", "comments": []},
       14: {"labels": [{"name": "owner-order"}], "body": "a plain task, no model named", "comments": []},
       15: {"labels": ["owner-now"], "body": "FABLE", "comments": []}}
seen = []
def fake(n):
    seen.append(n)
    if n not in ISS: raise RuntimeError("HTTP 404: issue not found")
    return ISS[n]
D = lambda ti: G.decide(ti, fetch=fake)
assert D({"model": "fable", "prompt": "owner-opus"}) and D({"model": "claude-fable-5-2"}), "Fable is denied without owner-fable"
assert D({"model": "fable", "description": "plan owner-fable"}), "a bare owner-fable no longer allows Fable (#4803)"
assert D({"model": "fable", "description": "owner-fable #10 mockup"}) == "", "owner order naming Fable in the body allows Fable"
assert D({"model": "claude-fable-5-2", "description": "Owner-Fable #11: write the plan"}) == "", "an owner comment naming Fable allows Fable"
assert D({"model": "fable", "description": "owner-fable #15"}) == "", "plain label strings count too"
r = D({"model": "fable", "description": "owner-fable #12"}); assert "owner comment" in r, r   # a non-owner comment does not count
r = D({"model": "fable", "description": "owner-fable #13"}); assert "no owner label" in r, r
r = D({"model": "fable", "description": "owner-fable #14"}); assert "names Fable" in r, r
r = D({"model": "fable", "description": "owner-fable #99"}); assert "#99 could not be read" in r and "404" in r, r
assert D({"model": "fable", "description": "owner-opus"}), "owner-opus does not allow Fable"
assert D({"model": "sonnet", "description": "owner-fable #13"}) == "" and 13 not in seen[-1:], "no gh read for a non-Fable model"
assert G.fable_reason({"model": "opus"}) == "" and G.fable_reason(None) == "", "fable_reason only judges Fable"

# --- the gh read: cache, error
import types
calls = []
def run_ok(argv, **kw):
    calls.append(argv); return types.SimpleNamespace(returncode=0, stdout=json.dumps(ISS[10]), stderr="")
cf = Path(tempfile.mkdtemp()) / "c.json"
assert G.gh_issue(10, now=1000, run=run_ok, cache=cf) == ISS[10] and calls[0][:4] == ["gh", "issue", "view", "10"]
assert G.gh_issue(10, now=1000 + G.CACHE_TTL - 1, run=run_ok, cache=cf) == ISS[10] and len(calls) == 1, "cached"
G.gh_issue(10, now=1000 + G.CACHE_TTL + 1, run=run_ok, cache=cf); assert len(calls) == 2, "cache expires"
def run_bad(argv, **kw): return types.SimpleNamespace(returncode=1, stdout="", stderr="gh: auth required")
try: G.gh_issue(20, now=1, run=run_bad, cache=cf); raise SystemExit("gh error must raise")
except RuntimeError as e: assert "auth required" in str(e)
r = G.fable_reason({"model": "fable", "description": "owner-fable #20"}, fetch=lambda n: G.gh_issue(n, now=1, run=run_bad, cache=cf))
assert "could not be read" in r and "auth required" in r, r
print("ok fable only on the owner's Fable order")
assert G.decide({"model": "opus", "description": "owner-fable"}), "owner-fable does not allow Opus"
assert G.decide(None) == "" and G.decide("x") == ""

def call(d):
    out = io.StringIO(); real = sys.stdout; sys.stdout = out
    try: rc = G.main(io.StringIO(json.dumps(d)))
    finally: sys.stdout = real
    return rc, out.getvalue()
rc, o = call({"tool_name": "Agent", "tool_input": {"model": "opus", "prompt": "x"}})
assert json.loads(call({"tool_name": "Agent", "tool_input": {"model": "fable", "description": "owner-fable"}})[1])["hookSpecificOutput"]["permissionDecision"] == "deny"
assert rc == 0 and json.loads(o)["hookSpecificOutput"]["permissionDecision"] == "deny"
assert call({"tool_name": "Agent", "tool_input": {"model": "sonnet"}}) == (0, "")
assert call({"tool_name": "Bash", "tool_input": {"model": "opus"}}) == (0, ""), "only Agent calls"
assert G.main(io.StringIO("not json")) == 0
# #4841: --fable-only (orchestrator, inbox, inspector): only the Fable check, never the executor's Opus rule
def call_fo(d):
    out = io.StringIO(); real = sys.stdout; sys.stdout = out
    try: rc = G.main(io.StringIO(json.dumps(d)), fetch=fake, fable_only=True)
    finally: sys.stdout = real
    return rc, out.getvalue()
assert call_fo({"tool_name": "Agent", "tool_input": {"model": "opus", "prompt": "x"}}) == (0, ""), "fable-only: Opus allowed"
assert json.loads(call_fo({"tool_name": "Agent", "tool_input": {"model": "fable", "description": "draw"}})[1])["hookSpecificOutput"]["permissionDecision"] == "deny"
assert json.loads(call_fo({"tool_name": "Agent", "tool_input": {"model": "fable", "description": "owner-fable #13"}})[1])["hookSpecificOutput"]["permissionDecision"] == "deny"
assert call_fo({"tool_name": "Agent", "tool_input": {"model": "fable", "description": "owner-fable #10 mockup"}}) == (0, ""), "the owner's Fable order"
assert 'fable_only="--fable-only" in sys.argv' in (Path(__file__).resolve().parent / "executor_guard.py").read_text(encoding="utf-8")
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

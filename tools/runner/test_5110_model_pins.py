"""#5110: one config line per alias pins or unpins the Claude model version of every start; stats keep the full model id.
Run: python3 tools/runner/test_5110_model_pins.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import ast, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.argv.append("--dry-run"); sys.path.insert(0, str(HERE))
import model_pins as MP

OPUS, SONNET = "claude-opus-9-1", "claude-sonnet-9-1"      # made-up ids
PINNED = {"model_pins": {"sonnet": SONNET, "opus": OPUS, "haiku": ""}}
NONE = {"model_pins": {"sonnet": "", "opus": ""}}

# the table: empty = the alias; a full id stays; a value that is no id of that family is ignored (the merge gate matches the word opus)
assert MP.model_id("opus", PINNED) == OPUS and MP.model_id("haiku", PINNED) == "haiku" and MP.model_id("opus", NONE) == "opus"
assert MP.model_id(OPUS, PINNED) == OPUS and MP.model_id("claude-fable-5-2", PINNED) == "claude-fable-5-2"
for bad in (SONNET, 'claude-opus-1"; rm -rf x', "opus"):
    assert MP.model_id("opus", {"model_pins": {"opus": bad}}) == "opus", bad
assert MP.env(PINNED) == {"ANTHROPIC_DEFAULT_SONNET_MODEL": SONNET, "ANTHROPIC_DEFAULT_OPUS_MODEL": OPUS} and MP.env(NONE) == {}
assert MP.short(OPUS) == "opus" and MP.short("sonnet") == "sonnet" and MP.short("claude-fable-5-2") == "claude-fable-5-2"

# argv: unpinned = unchanged; pinned = full id after --model and the env in --settings (merged into one already there)
argv = ["claude", "-p", "--model", "opus", "prompt"]
assert MP.pin(argv, NONE) == argv
got = MP.pin(argv, PINNED)
assert got[got.index("--model") + 1] == OPUS and got[-1] == "prompt" and json.loads(got[got.index("--settings") + 1]) == {"env": MP.env(PINNED)}, got
got = MP.pin(["claude", "--settings", json.dumps({"env": {"A": "1"}, "hooks": {}}), "--model", "sonnet"], PINNED)
assert got.count("--settings") == 1 and json.loads(got[2]) == {"env": {"A": "1", **MP.env(PINNED)}, "hooks": {}} and got[-1] == SONNET, got

# the real config.toml has the table, and ships unpinned
import localcfg
table = localcfg._read(HERE / "config.toml")["model_pins"]
assert set(table) == {"sonnet", "opus", "haiku"} and not any(table.values()), table

# one config line reaches the starts: local (control role, sub-agents) and cloud
MP.load = lambda: PINNED
import recover, remote
cwd, a = recover.control_argv("inbox", "/m", "/p", models={"inbox": {"model": "sonnet", "effort": "medium"}}, subagent_model="opus")
st = json.loads(a[a.index("--settings") + 1])
assert a[a.index("--model") + 1] == SONNET and st["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == OPUS and st["env"]["ANTHROPIC_DEFAULT_OPUS_MODEL"] == OPUS and "hooks" in st, a
assert f"--model {OPUS} " in remote.start_command("opus", "medium")
MP.load = lambda: NONE
assert "--model opus " in remote.start_command("opus", "medium")

# walk: every command list that starts claude with --model goes through MP.pin; the SDK lanes through MP.model_id
def claude_word(e):
    if isinstance(e, ast.Constant): return e.value == "claude"
    if isinstance(e, ast.Name): return e.id in ("claude", "CLAUDE")
    return isinstance(e, ast.BoolOp) and any(claude_word(v) for v in e.values)

def unpinned(src):
    tree = ast.parse(src)
    pinned = {id(x) for c in ast.walk(tree) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "pin" for a in c.args for x in ast.walk(a)}
    bad = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.List) and id(n) not in pinned
           and any(isinstance(e, ast.Constant) and e.value == "--model" for e in n.elts) and any(claude_word(e) for e in n.elts)]
    bad += [c.lineno for c in ast.walk(tree) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "ClaudeAgentOptions"
            for k in c.keywords if k.arg == "model" and getattr(getattr(k.value, "func", None), "attr", "") != "model_id"]
    return bad

assert unpinned('x = ["claude", "--model", m]') == [1] and unpinned('x = MP.pin(["claude", "--model", m])') == []
missing = [f"{f.name}:{n}" for f in sorted(HERE.glob("*.py")) if not f.name.startswith("test_") for n in unpinned(f.read_text(encoding="utf-8"))]
assert not missing, "Claude starts that ignore [model_pins]: " + ", ".join(missing)

# stats keep the full id of the run (from the TOKENS line); the short names stay
import run_tokens, usage_monitor, review_log
t = Path(tempfile.mkdtemp()) / "t.jsonl"
t.write_text(json.dumps({"type": "assistant", "message": {"id": "a", "model": OPUS, "usage": {"input_tokens": 1, "output_tokens": 2}}}) + "\n", encoding="utf-8")
line = run_tokens.line(t)
assert line == f"TOKENS: input=1 output=2 cache_read=0 model={OPUS}", line
assert usage_monitor.parse_tokens([line])["model"] == OPUS and "model" not in usage_monitor.parse_tokens(["TOKENS: input=1 output=2 cache_read=0"])
import runner as R
R.RUNS = Path(tempfile.mkdtemp(prefix="runs-5110-"))
R.stat(5, "pack", "start", model="opus"); R.note_tokens(5, "reviewer", [line]); R.stat(5, "pack", "review_pass", review_model="opus")
ev = [json.loads(l) for l in (R.RUNS / "stats.jsonl").read_text(encoding="utf-8").splitlines()]
assert ev[0]["model"] == "opus" and "model_id" not in ev[0] and ev[1]["model_id"] == OPUS, ev
review_log.record(5, "abc", "opus", "medium", "review", "pass", R.RUNS, tokens=usage_monitor.parse_tokens([line]))
row = review_log.rows(R.RUNS)[-1]
assert row["model"] == "opus" and row["model_id"] == OPUS and review_log.opus_pass(5, "abc", R.RUNS), row
MP.load = lambda: PINNED      # pinned: the start line already knows the id
R.stat(6, "pack", "start", model="sonnet")
assert json.loads((R.RUNS / "stats.jsonl").read_text(encoding="utf-8").splitlines()[-1])["model_id"] == SONNET
print("ok")

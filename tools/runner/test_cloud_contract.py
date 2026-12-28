# #2659: the cloud start/send args remote.py builds are checked against the recorded CLI contract (claude_cli_contract.json).
# python tools/runner/test_cloud_contract.py   (CI: tools/run_tool_tests.py runs every tools/runner/test_*.py on each PR)
import os, tempfile, json, shlex
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import remote as r

C = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "claude_cli_contract.json"), encoding="utf-8"))
FLAGS = C["flags"]

def check(argv):
    """argv = the claude argv after the binary, flags and values only (no prompt). -> contract violations (empty = ok)."""
    bad, i = [], 0
    while i < len(argv):
        a = argv[i]
        spec = FLAGS.get(a) if a.startswith("-") else None
        if spec is None: bad.append(f"unknown flag or argument {a}"); i += 1; continue
        if spec["takes"] == "value":
            if i + 1 >= len(argv): bad.append(f"{a} has no value"); break
            v = argv[i + 1]
            if "values" in spec and v not in spec["values"]: bad.append(f"{a} value {v!r} not in contract")
            i += 1
        i += 1
    return bad

def start_argv(model, effort):
    """Expand the bash -c line as bash does: -> claude's argv after the binary, WITHOUT the final prompt slot."""
    line = r.start_command(model, effort)
    assert not C["prompt"]["file_redirect"] and "<" not in line and "|" not in line, f"prompt must be an argument, not redirected or piped: {line}"
    parts = shlex.split(line.split('"$0" ', 1)[1].replace('"$1"', "PROMPT_SLOT"))
    assert parts[-2:] == ["--cloud", "PROMPT_SLOT"], parts      # --cloud's value is the ONE prompt argument, last
    return parts[:-1]                                           # up to and including --cloud, which check() sees without its value
def flags_ok(argv): return check(argv + ["x"])                  # give the trailing --cloud a value

for model in (None, "opus", "sonnet"):
    for effort in (None, "medium", "xhigh"):
        assert flags_ok(start_argv(model, effort)) == [], (model, effort, start_argv(model, effort))

# (2) the whole `hc run` line for a long prompt: $0 = claude, $1 = ONE prompt argument, nothing else, line within the limit
calls = []
r.launch(1, ("word " * 5000 + "\nRESULT: DONE\n" + 'x"y') * 3, ".", run=lambda c, env=None: (calls.append(c), (0, ""))[1], model="opus", effort="high")
run_cmd = [c for c in calls if len(c) > 3 and c[1] == "run"][0]
i = run_cmd.index("-c")
assert run_cmd[i + 1] == r.start_command("opus", "high") and run_cmd[i + 2] == r.claude() and len(run_cmd) == i + 4, run_cmd
assert "\n" not in run_cmd[-1] and '"' not in run_cmd[-1], "prompt is one line without double quotes"
assert len(" ".join(run_cmd)) <= r.MAX_CMD_CHARS, len(" ".join(run_cmd))

# send: claude -p --cloud <id> --output-format json <text>
sent = []
r.send("session_A", "hello", run=lambda c, env=None: (sent.append(c), (0, '{"ok": true}'))[1])
assert sent[0][-1] == "hello" and check(sent[0][1:-1]) == [], sent[0]

# the checker itself fails on what broke #2575 and on anything unknown
assert check(["--cloud", "x", "--bogus"]) == ["unknown flag or argument --bogus"]
assert check(["--permission-mode", "yolo", "--cloud", "x"])
assert check(["--cloud"]) == ["--cloud has no value"]
assert check(["--cloud", "<", "file.txt"]), "file redirect must fail (PR 2572)"
orig = r.start_command
try:
    r.start_command = lambda m=None, e=None: orig(m, e).replace('--cloud "$1"', '--cloud < "$1"')
    try: start_argv(None, None); raise SystemExit("redirected prompt not caught")
    except AssertionError: pass
    r.start_command = lambda m=None, e=None: orig(m, e).replace("--permission-mode", "--perm-mode")
    assert flags_ok(start_argv(None, None)), "unknown flag in start command not caught"
finally:
    r.start_command = orig
print("ok")

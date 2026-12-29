"""#6467: every cloud prompt whose run changes files says to use the Edit and Write tools, never a shell script (guard #800 refuses that shape).
Run: python3 tools/runner/test_6467_edit_tool_prompt.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # no added projects
import tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import runner as R
import remote as RM
import starts; starts.day_limit = lambda: 0
import repos

repos.GAME = ""
MUST = ("Change and create files with the Edit and Write tools", "never with a script or heredoc", "send through the shell",
        "if the guard refuses a command, stop and report", "try no other way")

# a very long list of review points
POINTS = "VERDICT: FIX " + "; ".join(f"point {i}: the test of behaviour {i} is missing in tools/runner/some_file_{i}.py" for i in range(600))
DIFF = "+ changed line\n" * 3000
FILES = [{"path": f"tools/runner/f{i}.py", "additions": 1, "deletions": 1} for i in range(200)]
ISSUE = "## Acceptance\n" + "- [ ] a point\n" * 400

def prompts():
    out = {"cloud worker": R.remote_worker_prompt(7, "pack", bug=True, retry=True),
           "cloud fix": R.remote_fix_prompt(7, POINTS, "lane/7", 9),
           "fresh-session fix brief": R.fresh_fix_prompt(7, POINTS, "lane/7", ISSUE, FILES, 9),
           "narrow fix": R.narrow_brief(7, POINTS, "lane/7", 9, DIFF),
           "CI fix": R.remote_resolve_prompt(7, ["tests"], "lane/7", ci=True),
           "conflict resolve": R.remote_resolve_prompt(7, ["a.py"], "lane/7")}
    # an added project's task has its own worker and fix prompt
    old = (repos.route, repos.extras, R.cur_repo)
    repos.route, repos.extras, R.cur_repo = lambda labels: "o/extra", lambda: {"o/extra": "extra"}, lambda: "o/extra"
    project = __import__("projects"); get = project.get; project.get = lambda name: {"test": "make test"}
    try:
        out["project worker"] = R.remote_worker_prompt(7, "pack")
        out["project fix"] = R.remote_fix_prompt(7, POINTS, "lane/7", 9)
    finally:
        repos.route, repos.extras, R.cur_repo = old
        project.get = get
    return out

def sent(prompt, limit):
    """The prompt argument remote.launch really puts on the command line, under the length cap `limit`."""
    got, old = [], RM.MAX_CMD_CHARS
    RM.MAX_CMD_CHARS = limit
    try: res = RM.launch(sent.n, prompt, ".", run=lambda a, **k: (got.append(a), (0, ""))[1])
    finally: RM.MAX_CMD_CHARS = old
    assert res["ok"], res
    sent.n += 1                                              # a new issue per start: the start limits are not the subject here
    return next(a for a in got if "--bg" in a)[-1]

sent.n = 7000

def missing(texts):
    return [name for name, t in texts.items() if not all(m in t for m in MUST)]

all_prompts = prompts()
assert not missing(all_prompts), f"prompts without the sentence: {missing(all_prompts)}"
print("ok every cloud prompt has the sentence")

for limit in (RM.default_cmd_chars("nt"), RM.default_cmd_chars("posix")):
    capped = {name: sent(t, limit) for name, t in all_prompts.items()}
    assert not missing(capped), f"limit {limit}: prompts that lost the sentence: {missing(capped)}"
assert any("left out of the middle" in t for t in (sent(p, RM.default_cmd_chars("nt")) for p in all_prompts.values())), "the cap was not exercised"
print("ok the sentence is whole after the launch cap")

# local runs are out of scope
assert "Edit and Write tools" not in R.narrow_brief(7, POINTS, "lane/7", 9, DIFF, local=True)
print("ok 6467")

"""#2027: the repo-rule tests that fail most often in a PR's own CI (state-file fixture, no_window lint, infra/game split, utf8, projects, watchdog guard) run BEFORE
every worker push (GIT_PUSH), when the diff touches tools/, docs/ or a root .md file. Run: python3 tools/test_pre_push_rules.py"""
import os, subprocess, sys, tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import pre_push_rules as P

# the files a diff touches decide: nothing under tools/, docs/ or a root .md = nothing to run (a game-only PR stays as fast as before)
assert P.needs_rules(["oren2/talents.js", "oren2/README.md"]) is False
assert P.needs_rules(["oren2/talents.js", "tools/runner/pool_wait.py"]) is True
assert P.needs_rules([]) is False
# #3985: the size caps of the start-up files fail on a docs-only diff too (FLOW.md, CLAUDE.md, a role file), so such a diff runs the rules
for f in ("FLOW.md", "CLAUDE.md", "docs/roles/EXECUTOR.md"):
    assert P.needs_rules([f]) is True, f"{f}: over its cap fails in CI, the rules must run before the push"

# the rules are real files, and the top cause of the last 24 h (a new state file with no fixture) is among them
assert "tools/runner/test_state_formats.py" in P.RULE_TESTS
# the 8 Dec CI failures found only after the push (new watchdog step without a D1 budget, non-idempotent migration, step-order assertion)
for t in ("tools/runner/test_d1_budget.py", "tools/test_console_path.py", "tools/runner/test_journal_view.py"):
    assert t in P.RULE_TESTS, f"{t}: failed in a PR's own CI, must run before the push"
# #3985: the rule tests that failed in the PR runs of 13-14 Dec and 20-21 Dec and were not on the list
for t in ("tools/runner/test_three_repos.py", "tools/test_owner_scripts_caps_3537.py", "tools/runner/test_repos.py", "tools/runner/test_runner_split.py",
          "tools/runner/test_atomic_tmp_cleanup.py", "tools/runner/test_3420_rate_log.py", "tools/test_localcfg_readers.py", "tools/runner/test_no_telegram.py",
          "tools/runner/test_term_adapter_4647.py", "tools/split/test_owner_scripts.py"):
    assert t in P.RULE_TESTS, f"{t}: failed in a PR's own CI, must run before the push"
for t in P.RULE_TESTS: assert (ROOT / t).is_file(), f"{t}: listed in RULE_TESTS but missing"

# #3985: infrastructure changes must run the same machine-path check as CI.
plan = StringIO()
with redirect_stdout(plan):
    assert P.main(["--check", "--files", "tools/pre_push_rules.py"]) == 0
assert "tools/test_machine_paths.py" in plan.getvalue().split(), plan.getvalue()

# a failing rule test stops the push (exit 1) and the failure names the file and shows its message; a passing one does not
tmp = Path(tempfile.mkdtemp())
bad, good = tmp / "test_bad.py", tmp / "test_good.py"
bad.write_text('assert False, "state files without an old-format fixture: x.json"\n'); good.write_text('print("ok")\n')
fails = P.run_rules([str(good), str(bad)], cwd=str(tmp))
assert len(fails) == 1 and fails[0][0] == str(bad) and "old-format fixture" in fails[0][1], fails
assert P.run_rules([str(good)], cwd=str(tmp)) == []

# changed_files reads the diff of the branch against its base
repo = Path(tempfile.mkdtemp())
def git(*a): subprocess.run(["git", "-C", str(repo), *a], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=P.no_window())
git("init", "-q", "-b", "main"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
(repo / "tools" / "runner").mkdir(parents=True)
(repo / "tools" / "runner" / "a.py").write_text("x = 1\n"); git("add", "-A"); git("commit", "-qm", "base"); git("branch", "base")
(repo / "tools" / "runner" / "a.py").write_text('x = "brand_new_state.json"\n'); git("add", "-A"); git("commit", "-qm", "new state file")
assert P.changed_files("base..HEAD", cwd=str(repo)) == ["tools/runner/a.py"]
# (test_state_formats.py itself proves a made-up new state file is named in its failure)

# main(): unknown flag exit 2; --check lists what it would run and changes nothing
assert P.main(["--bogus"]) == 2
assert P.main(["--check", "--files", "tools/x.py"]) == 0
assert P.main(["--check", "--files", "oren2/x.js"]) == 0

# the push guard of every worker prompt runs it (runner.GIT_PUSH), after the name guard
import runner as R
assert "tools/pre_push_rules.py" in R.GIT_PUSH and R.GIT_PUSH.endswith("&& git push"), R.GIT_PUSH
assert R.GIT_PUSH.index("name_guard") < R.GIT_PUSH.index("pre_push_rules")
# #3985: a worker without a runner prompt (owner task, hand work) reads the push step in these two files: both name the rules, not only the name guard
for f in ("FLOW.md", "docs/agents/worker-sheet.md"):
    assert "tools/pre_push_rules.py" in (ROOT / f).read_text(encoding="utf-8"), f"{f}: the push step does not name pre_push_rules.py"
# #5085: FLOW.md says the same as the worker sheet and GIT_PUSH: the name guard runs before EVERY push
assert "Before the first push run `python3 tools/name_guard.py`" not in (ROOT / "FLOW.md").read_text(encoding="utf-8")
print("test_pre_push_rules OK")

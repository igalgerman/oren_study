#!/usr/bin/env python3
"""#2027 pre-push rules: the repo-rule tests that fail most often in a PR's OWN CI run here first, before the push (GIT_PUSH in runner.py),
so a worker fixes them in the same session instead of after a red CI run, a review send-back and a new worker run.
In the last 24 h of PR runs (counts): test_state_formats 35 (a new .runs state file with no old-format fixture), test_infra_no_game_tree 7,
test_watchdog_guard 4, test_utf8run 3, test_d1_budget / test_console_path / test_journal_view (8 Dec, one run each), test_quiet 3 (the no_window lint, #1861), test_projects 1.
#3985: a new repo-rule test that fails in a PR's own CI is added here, else its failures only show after the push.
Runs only when the diff touches tools/, docs/ or a root .md file (a game-only PR is not slowed); a game-only checkout (no tools/runner/runner.py) skips it.
Usage: python3 tools/pre_push_rules.py [--check] [--files a b ...] [RANGE]    RANGE default origin/main..HEAD
--check: print what would run, run nothing. --files: use this list instead of the diff (tests). Exit 0 clean or nothing to run, 1 a rule test failed, 2 unknown flag."""
import subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULE_TESTS = [
    "tools/runner/test_state_formats.py",       # new state file: add its fixture + STATE_FILES entry, or list it in OTHER (FLOW.md "State files")
    "tools/runner/test_quiet.py",               # every subprocess call carries creationflags=no_window() (#284, #1861)
    "tools/test_infra_no_game_tree.py",         # infra tools do not read the game tree
    "tools/test_utf8run.py",
    "tools/test_projects.py",                   # no hard-coded repo names (#956)
    "tools/runner/test_watchdog_guard.py",
    "tools/runner/test_d1_budget.py",            # a new watchdog step needs a rows-read budget in d1_budget.json (8 Dec CI)
    "tools/test_console_path.py",               # a migration must be idempotent: ALTER TABLE ADD COLUMN twice fails (#869, 8 Dec CI)
    "tools/runner/test_no_duplicate_defs.py",   # a def name twice in one module after two PRs merged (journal_view _incident, 9 Dec CI)
    "tools/runner/test_journal_view.py",        # watchdog step order assertions (8 Dec CI)
    # #3985: failed in the PR runs of 13-14 Dec and 20-21 Dec
    "tools/runner/test_three_repos.py",         # size caps of the start-up files (CLAUDE.md, FLOW.md, role files: startup.py)
    "tools/test_owner_scripts_caps_3537.py",    # CLAUDE.md stays under its cap also after the waiting owner scripts
    "tools/runner/test_repos.py",               # no hard-coded repo name outside config.toml
    "tools/runner/test_runner_split.py",        # runner.py does not grow past its line ceiling (#4912)
    "tools/runner/test_atomic_tmp_cleanup.py",    # atomic writes remove their temp file on failure (#3379)
    "tools/runner/test_3420_rate_log.py",       # a test that reaches budget sets RUNNER_RUNS
    "tools/test_localcfg_readers.py",           # config.toml is read through localcfg (#1837)
    "tools/runner/test_no_telegram.py",           # no Telegram path comes back (#896)
    "tools/runner/test_term_adapter_4647.py",     # herdr calls go through term_adapter (#4647)
    "tools/split/test_owner_scripts.py",        # an owner script has its registry entry
    "tools/test_machine_paths.py",              # machine-specific paths must come from local settings (#3985)
]

def no_window():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)

def needs_rules(files):
    """tools/, and the docs the size caps cover (#3985): docs/ or a .md file in the root."""
    return any(f.startswith(("tools/", "docs/")) or ("/" not in f and f.endswith(".md")) for f in files)

def changed_files(rng, cwd=None):
    p = subprocess.run(["git", "diff", "--name-only", rng], cwd=cwd or str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=no_window())
    return [l for l in p.stdout.decode("utf-8", "replace").splitlines() if l.strip()] if p.returncode == 0 else []

def run_rules(tests, cwd=None):
    """-> [(test, last lines of its output)] for every test that exits non-zero."""
    def one(t):
        p = subprocess.run([sys.executable, t], cwd=cwd or str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=no_window())
        return t, p.returncode, "\n".join(p.stdout.decode("utf-8", "replace").strip().splitlines()[-12:])
    with ThreadPoolExecutor(4) as ex: return [(t, out) for t, rc, out in ex.map(one, tests) if rc != 0]      # 4 at a time, like CI (run_tool_tests.py)

def main(argv):
    check, files, rng, in_files = False, None, "origin/main..HEAD", False
    for a in argv:
        if a == "--check": check, in_files = True, False
        elif a == "--files": files, in_files = [], True
        elif a.startswith("--"): print(f"unknown flag {a}", file=sys.stderr); return 2
        elif in_files: files.append(a)
        else: rng = a
    if files is None and not (ROOT / "tools" / "runner" / "runner.py").is_file(): return 0     # game-only checkout
    if files is None: files = changed_files(rng)
    if not needs_rules(files): print("pre-push rules: no tools/ or docs change, nothing to run"); return 0
    if check: print("pre-push rules would run:\n  " + "\n  ".join(RULE_TESTS)); return 0
    bad = run_rules(RULE_TESTS)
    for t, out in bad: print(f"PRE-PUSH RULE FAILED: {t} (CI would fail on it)\n{out}", file=sys.stderr)
    if not bad: print(f"pre-push rules OK ({len(RULE_TESTS)} tests)")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

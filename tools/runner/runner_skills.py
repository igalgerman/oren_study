"""#5233 (#1597, #3836): the skill check of a finished cloud run. runner.py re-exports every name here (`from runner_skills import *`); names the tests
patch on runner are read through _R() at call time (test_runner_split.py checks it)."""
import sys

def _R(): return sys.modules["runner"]

__all__ = ['new_pr_of', 'run_pr', 'note_skills']

def new_pr_of(pr_was_open, st, pr=None, since=""):
    """pure (#3836): did this cloud worker session open a NEW PR? No when lane/<n> already had a PR before it started (a resume / verify-only round),
    and no when its result names no PR (a task that needs no PR); else yes. Only then is the mp-pr skill required.
    #5233: nor when the run's PR (`pr`, run_pr) was created before the session started (`since`): a verify-only round on a MERGED PR."""
    if pr_was_open or "" < str((pr or {}).get("createdAt") or "") < since: return False
    return bool((st or {}).get("pr")) or "/pull/" in str((st or {}).get("line") or "")

def run_pr(n, line):
    """#5233: the PR of a finished cloud run, any state and age: {number, createdAt, commits}; {} = no PR; None = unreadable (skills stay required)."""
    try: return _R().remote.find_pr_repo(n, _R().run, "all", line, "number,createdAt,commits")[0] or {}
    except (_R().remote.ReadRefused, ValueError) as e: _R().log_line(f"#{n}: skill check could not read the PR: {e}"); return None

def note_skills(task, bodies, session, new_pr=None, code=None):
    """#1597: cloud sessions never leave a transcript here; their comment is the evidence. Records the row, never raises, no play data."""
    try:
        import skill_usage; skill_usage.note_comments(task, bodies, session, new_pr=new_pr, code=code)
    except Exception as e: _R().log_line(f"skill usage note: {e!r}")

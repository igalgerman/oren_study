"""#4692 (part of #4543): the watchdog's open-issue label reads (in-progress, blocked) and its other open-issue list reads go through the shared
REST snapshot (_gh_read: ETag, a 304 is free) and never make a GraphQL `gh issue list` call of their own.
Run: python3 tools/runner/test_4692_cheap_readers.py"""
import os, sys, json, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4692-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

ISSUES = [{"number": 1, "labels": [{"name": "in-progress"}], "updatedAt": "x"}, {"number": 2, "labels": [{"name": "blocked"}], "updatedAt": "x"},
          {"number": 3, "labels": [{"name": "in-progress"}, {"name": "blocked"}], "updatedAt": "x"}, {"number": 4, "labels": [], "updatedAt": "x"}]
direct, snap = [], []
def fake_direct(*a, **k): direct.append(a); return 0, "[]"
def fake_read(*a, **k): snap.append(a); return 0, json.dumps(ISSUES)
W.log = lambda *a: None
R.gh = fake_direct; W._gh_read = fake_read

assert W.in_progress_nums() == {1, 3}, W.in_progress_nums()
assert W.open_numbers_with_label("blocked") == {2, 3}
assert direct == [], f"a direct gh issue list was made: {direct}"
assert snap and all(a[:2] == ("issue", "list") and "--label" not in a for a in snap), snap

# a failed read: in_progress_nums = None (nothing dropped), a label set = empty
W._gh_read = lambda *a, **k: (1, "")
assert W.in_progress_nums() is None
assert W.open_numbers_with_label("blocked") is None
print("ok")

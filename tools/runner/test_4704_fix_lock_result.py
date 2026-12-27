"""#4704: a started fix lock ends when the round's session posted RESULT after the lock time, even when the PR head did not move. Fakes only.
Run: python3 tools/runner/test_4704_fix_lock_result.py"""
import os, tempfile, json, sys, datetime
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-4704-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L

T = 1_800_000_000.0
iso = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
runs = Path(RUNS); (runs / "fixlock").mkdir()
H = "a" * 40
def lock(n, started=True): (runs / "fixlock" / f"{n}-{H[:12]}.json").write_text(json.dumps({"who": "x", "at": T, "started": started}))
lock(10); lock(11)
heads = {10: H, 11: H}
assert L.fix_rounds(runs, T + 60, heads=heads) == {10, 11}
ME = {"login": "oren-study-bot[bot]"}
cm = {10: [{"author": ME, "body": "RESULT: DONE old", "createdAt": iso(T - 3600)}],                                  # older RESULT: another run's
      11: [{"author": ME, "body": "nothing to push\nRESULT: DONE already on the branch", "createdAt": iso(T + 60)}]}  # RESULT after the lock, head unmoved
assert L.sweep_fix_locks(runs, T + 120, lambda n: cm.get(n)) == [11]
assert L.fix_rounds(runs, T + 120, heads=heads) == {10}, "finished no-push round holds no lane; running round still counts"
assert L.sweep_fix_locks(runs, T + 130, lambda n: None) == [] and L.fix_rounds(runs, T + 130, heads=heads) == {10}, "unreadable comments: keeps counting"
lock(12, started=False); assert L.sweep_fix_locks(runs, T + 140, lambda n: [{"author": ME, "body": "RESULT: DONE", "createdAt": iso(T + 100)}]) == [10]
# #5924: the repo is public: a RESULT line from another author ends no round
lock(10)
assert L.sweep_fix_locks(runs, T + 150, lambda n: [{"author": {"login": "someone-else"}, "body": "RESULT: DONE", "createdAt": iso(T + 100)}]) == [] and 10 in L.fix_rounds(runs, T + 150, heads=heads)
print("ok test_4704_fix_lock_result")

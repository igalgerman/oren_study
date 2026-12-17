"""#4172: sos_tick stayed over its 120 s budget (122-214 s, 64-100 gh calls per tick) after the date-read fix. Cause: pending_nums -> _unchained ran
`blocker_open` (one `gh issue view`) for every parent of every owner-waiting issue on EVERY call, and one tick calls pending_nums many times
(pass_choice, ready_hold.split/blocked, open_uncovered_blockers). Now: a blocker's open state is read once per BLOCKER_TTL_S.
Run: python3 tools/runner/test_sos_blocker_reads.py"""
import os, sys, tempfile, json; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R
from pathlib import Path

reads = []
def fake_gh(*a, **k): reads.append(a[2]); return 0, json.dumps({"state": "OPEN", "labels": []})
R.gh = fake_gh
R._BLOCKER_CACHE.clear()
# 10 owner-waiting issues, each stacked on its own still-open parent
for n in range(100, 110):
    d = R.RUNS / str(n); d.mkdir(parents=True, exist_ok=True)
    (d / "merge_ok_hold").write_text(json.dumps({"pr": n, "sha": "abc"}), encoding="utf-8")
    (d / "stacked_on").write_text(json.dumps({str(n + 1000): {"pr": 1, "sha": "x"}}), encoding="utf-8")
issues = [{"number": n, "labels": ["ready-for-agent"], "body": ""} for n in range(100, 110)]
for _ in range(8): R.pending_nums(issues)                 # one tick asks many times
assert len(reads) <= 10, f"{len(reads)} gh reads for 10 parents (one per parent expected)"
print("ok: one read per blocker:", len(reads))

# a failed read is not remembered (unreadable = not open, retried next time)
reads.clear(); R._BLOCKER_CACHE.clear()
R.gh = lambda *a, **k: (reads.append(1), (1, ""))[1]
assert R.blocker_open(5) is False; assert R.blocker_open(5) is False
assert len(reads) == 2, "a failed read must not be cached"
# an old answer is read again
R._BLOCKER_CACHE.clear(); reads.clear()
R.gh = lambda *a, **k: (reads.append(1), (0, json.dumps({"state": "OPEN", "labels": []})))[1]
R.blocker_open(7); R._BLOCKER_CACHE[7] = (R._BLOCKER_CACHE[7][0] - R.BLOCKER_TTL_S - 1, True); R.blocker_open(7)
assert len(reads) == 2
print("ok: failed reads not kept, old answers re-read")

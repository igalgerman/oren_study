"""#3958: `owner_cards.py list` read every open PR's files one PR after the other (2+ GitHub calls each, ~5.5 min with ~30 PRs).
The reads of different PRs must overlap, and each PR needs at most 2 reads (its info + one page of files). Run: python3 tools/runner/test_owner_cards_speed.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, time, threading
sys.argv.append("--dry-run")
import owner_cards as OC, runner as R

N, DELAY = 30, 0.2
calls = []; lock = threading.Lock()
def fake_run(cmd, **kw):
    path = cmd[2]
    if "/pulls?" in path:
        return 0, json.dumps([{"number": i, "title": f"t{i}", "updated_at": "2026-12-01T00:00:00Z", "labels": []} for i in range(1, N + 1)]) if "page=1" in path else "[]"
    time.sleep(DELAY)
    with lock: calls.append(path)
    if path.endswith(tuple(f"/pulls/{i}" for i in range(1, N + 1))): return 0, json.dumps({"changed_files": 1})
    return 0, json.dumps([{"filename": "oren2/talents.js", "status": "modified", "patch": "@@ x"}])
R.run = fake_run
t = time.time(); rows = OC._rows(); took = time.time() - t
assert len(rows) == N and [r["number"] for r in rows] == list(range(1, N + 1)), "same rows, same order"
assert all([f["path"] for f in r["files"]] == ["oren2/talents.js"] for r in rows)
assert len(calls) <= 2 * N, f"{len(calls)} reads for {N} PRs: more than 2 per PR"
assert took < N * 2 * DELAY / 3, f"{took:.1f}s: the PR reads run one after the other (sequential would be {N*2*DELAY:.0f}s)"
print("ok", f"{took:.1f}s")

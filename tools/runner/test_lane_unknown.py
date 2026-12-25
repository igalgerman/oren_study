# #3273: working.json unknown must not read as 0 lanes; stale gh cache and a fresh start keep LANES IDLE quiet. python3 tools/runner/test_lane_unknown.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L, idle_kind

T = 1_800_000_000.0
runs = Path(tempfile.mkdtemp(prefix="runs-unk-"))
# 1) working.json unknown + one in-progress issue -> count 1 (not 0)
L.write_working(runs, T)                                   # unknown: true
issues = [{"number": 7, "labels": ["in-progress"]}, {"number": 8, "labels": ["ready-for-agent"]}]
r = L.running_for_governor(runs, T, 0, issues)
assert r["n"] == 1 and r["labels"] == [7], r
# a known count still wins
L.write_working(runs, T, [3, 4], 2, 0)
assert L.running_for_governor(runs, T, 0, issues)["n"] == 2
# no issues known at all: the old fallback number
L.write_working(runs, T)
assert L.running_for_governor(runs, T, 5, None) == {"n": 5, "labels": []}
# 2) last start: newest lock file within 6 min
(runs / "issue-9.lock").write_text("1\n"); os.utime(runs / "issue-9.lock", (T - 120, T - 120))
assert L.recent_start(runs, T) is True
os.utime(runs / "issue-9.lock", (T - 400, T - 400)); assert L.recent_start(runs, T) is False
# 3) idle_kind.check stays quiet right after a start, speaks after
st = {}
assert idle_kind.check(st, 0, 1, 2, T) is None
assert idle_kind.check(st, 0, 1, 2, T + 700, last_start=T + 600) is None          # started 100 s ago
assert idle_kind.check(st, 0, 1, 2, T + 700, last_start=T + 100)                    # started 10 min ago: alarm
# 4) stale gh cache: live_idle_full returns None (no STARVED from a 06:57 cache)
sys.argv.append("--dry-run")
import watchdog as W, ghcache
_load, _view = ghcache.load, ghcache.view
try:
    fake = {"ts": time.time() - 900, "open": [{"number": 7, "labels": [{"name": "ready-for-agent"}], "body": "", "createdAt": "2026-12-07T00:00:00Z"}], "prs": []}
    ghcache.load = ghcache.view = lambda *a, **k: fake
    assert W.live_idle_full() is None
finally: ghcache.load, ghcache.view = _load, _view
print("ok #3273")

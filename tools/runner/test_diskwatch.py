"""#1863 disk-free watch: levels, one owner alarm per drop, top consumers, stop-lanes, worktree cleanup (merged yes, open PR / dirty never).
Run: python3 tools/runner/test_diskwatch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import diskwatch as D

GB = 1024 ** 3
CFG = {}   # defaults 10 / 5 / 2

# levels at the four fake free-space values
assert [D.level(g, CFG) for g in (11, 9, 4, 1.5)] == ["ok", "warn", "alarm", "stop"], "levels"
assert D.level(5, CFG) == "warn" and D.level(2, CFG) == "alarm" and D.level(10, CFG) == "ok"       # the limit itself is the better side
assert D.level(9, {"disk_warn_gb": 8}) == "ok"                                                      # limits are config values

# tick(): what each value does (none, warning, owner alarm, stop-lanes)
P = Path(tempfile.mkdtemp()) / "disk.json"
def go(gb, st_path=P):
    owner, logs = [], []
    r = D.tick(free_gb=gb, cfg=CFG, path=st_path, notify=owner.append, log=logs.append, consumers=lambda: ["wt-1 3.0 GB"], cmd="CLEAN-CMD")
    return r, owner, logs
r, o, l = go(11); assert (r["level"], o, l) == ("ok", [], []), (r, o, l)
r, o, l = go(9); assert r["level"] == "warn" and o == [] and len(l) == 1 and "9" in l[0], (r, o, l)
r, o, l = go(4)
assert r["level"] == "alarm" and len(o) == 1 and "wt-1 3.0 GB" in o[0] and "CLEAN-CMD" in o[0], (r, o)
assert not r["stop_lanes"]
# still low: the same alarm is NOT sent again
r, o, l = go(3.5); assert o == [], o
r, o, l = go(1.5); assert r["level"] == "stop" and r["stop_lanes"] and o == [], (r, o)     # sinking further inside the same low state: no second alarm
assert "no new LOCAL work" in D.stop_text(1.5, CFG), D.stop_text(1.5, CFG)
# recovered in between (above the alarm limit) -> a new drop alarms again
r, o, l = go(7); assert o == [], o
r, o, l = go(4); assert len(o) == 1, o
# a fresh state straight into stop alarms once
P2 = Path(tempfile.mkdtemp()) / "disk.json"
r, o, l = go(1.5, P2); assert len(o) == 1 and r["stop_lanes"], (r, o)
# stop_lanes() reads the state file the tick wrote
assert D.stop_lanes_now(P2) is True and D.stop_lanes_now(Path(tempfile.mkdtemp()) / "none.json") is False
r, o, l = go(30, P2); assert D.stop_lanes_now(P2) is False

# top consumers: biggest first, pagefile never listed
d = Path(tempfile.mkdtemp())
for name, size in (("wt-1", 3000), ("wt-2", 9000), ("pagefile.sys", 99999), ("other", 10)):
    (d / name).mkdir(exist_ok=True) if name != "pagefile.sys" else None
    f = (d / name / "f") if name != "pagefile.sys" else (d / name)
    f.write_bytes(b"x" * size)
top = D.top_consumers([d], n=2)
assert [t.split()[0] for t in top] == ["wt-2", "wt-1"], top
assert not any("pagefile" in t for t in D.top_consumers([d], n=9))

# worktree cleanup: a merged PR's clean worktree goes, an open PR's never, a dirty one never, young ones wait for the sweep
NOW = 1_800_000_000; DAY = 86400
rows = [
    {"path": "wt-1", "branch": "lane/1", "dirty": False, "mtime": NOW - 3 * DAY},
    {"path": "wt-2", "branch": "lane/2", "dirty": False, "mtime": NOW - 3 * DAY},
    {"path": "wt-3", "branch": "lane/3", "dirty": True, "mtime": NOW - 3 * DAY},
    {"path": "wt-4", "branch": "lane/4", "dirty": False, "mtime": NOW - 3600},
    {"path": "wt-5", "branch": "lane/5", "dirty": False, "mtime": NOW - 3 * DAY},
    {"path": "wt-6", "branch": "lane/6", "dirty": False, "mtime": NOW - 3 * DAY},
]
prs = [{"headRefName": "lane/1", "state": "MERGED"}, {"headRefName": "lane/2", "state": "OPEN"},
       {"headRefName": "lane/3", "state": "MERGED"}, {"headRefName": "lane/4", "state": "MERGED"},
       {"headRefName": "lane/6", "state": "CLOSED"}, {"headRefName": "lane/6", "state": "OPEN"}]
got = D.sweep_candidates(rows, prs, NOW)
assert [w["path"] for w in got] == ["wt-1"], got            # no PR at all (wt-5) is not swept either
# right after a merge (no age needed): clean + merged only
assert D.removable_after_merge({"dirty": False, "branch": "lane/4"}, prs) is True
assert D.removable_after_merge({"dirty": False, "branch": "lane/2"}, prs) is False      # open PR
assert D.removable_after_merge({"dirty": True, "branch": "lane/1"}, prs) is False       # uncommitted work
assert D.removable_after_merge({"dirty": False, "branch": "lane/6"}, prs) is False      # one of its PRs still open

print("test_diskwatch: ok")

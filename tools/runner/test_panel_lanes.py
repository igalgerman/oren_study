# #2599: the Factory panel and startup.py state read the lane numbers from the SAME function (lane_count.plan). python3 tools/runner/test_panel_lanes.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import lane_count as L, ghcache as G, board as B

NOW = 1_800_000_000
def runs_dir(files):
    d = Path(tempfile.mkdtemp())
    for k, v in files.items(): (d / k).write_text(json.dumps(v), encoding="utf-8")
    return d
iss = lambda n, *lb: {"number": n, "labels": [{"name": l} for l in lb], "state": "OPEN"}

# 4) the same governor value into the panel and into the state line -> the same numbers
for gv in ({"at": NOW - 5, "lanes": 3, "stop": False}, {"at": NOW - 5, "lanes": 3, "stop": True}, {"at": NOW - 5, "lanes": 1, "stop": False}):
    d = runs_dir({"governor.json": gv, "gh_cache.json": {"ts": NOW, "open": [iss(5, "in-progress"), iss(6, "in-progress", "cloud"), iss(7, "ready-for-agent")], "prs": []}})
    panel = B.build(d, NOW)["plan"]
    li = [{"number": i["number"], "labels": [l["name"] for l in i["labels"]]} for i in json.load(open(d / "gh_cache.json"))["open"]]
    nums = L.working(li)
    line = L.state_line(nums, L.allowed_of(gv))
    assert line == f"lanes: working {panel['busy']} (#5, #6), allowed {panel['allowed']}", (line, panel)       # cloud lane (#6) counted by the panel too
    assert panel["allowed"] == (0 if gv["stop"] else gv["lanes"]), panel
    assert panel["warn"] == (panel["busy"] != panel["allowed"]), panel
# one function
p = L.plan({"lanes": 3, "stop": False}, [4, 8]); assert p == {"working": 2, "allowed": 3, "warn": True, "stop": False}, p
assert L.plan({"lanes": 2}, [4, 8])["warn"] is False

# 3) main CI: cancelled / skipped runs are not red; a real failure is, and names its run
def ci(*ctx, state="FAILURE"):
    return G.main_ci_of({"main": {"target": {"oid": "a", "committedDate": "x", "statusCheckRollup": {"state": state, "contexts": {"nodes": [
        {"__typename": "CheckRun", "name": n, "conclusion": c, "status": "COMPLETED"} for n, c in ctx]}}}}}, NOW)
assert ci(("tests", "CANCELLED"), ("deploy", "SKIPPED"))["state"] == "SUCCESS"
assert ci(("tests", "SKIPPED"))["state"] == "SUCCESS"
bad = ci(("tests", "FAILURE"), ("lint", "SUCCESS")); assert bad["state"] == "FAILURE" and bad["run"] == "tests", bad
assert ci(("tests", "CANCELLED"), state="PENDING")["state"] == "PENDING"
assert G.main_ci_of({"main": {"target": {"oid": "a", "statusCheckRollup": {"state": "FAILURE"}}}}, NOW)["state"] == "FAILURE"     # no contexts known: the rollup stands
assert B.build(runs_dir({"main_ci.json": bad}), NOW)["main_ci_run"] == "tests"
print("ok")

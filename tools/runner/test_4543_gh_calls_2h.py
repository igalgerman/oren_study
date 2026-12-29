"""#4543: (1) gh_calls_2h.py prints the highest count of counted App calls in any 2-hour window of the last 24 h, exit 1 over 1230.
(2) With a low budget (under 40% left) the background readers (governor, world_map, watchdog) wait longer, the merge-gate reads run with
no extra wait, and the rate-log line shows the level that was entered. The test fails if merging is slowed.
Run: python3 tools/runner/test_4543_gh_calls_2h.py"""
import os, subprocess, sys, tempfile, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tmp = tempfile.mkdtemp(prefix="runs-4543-")
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import budget as B, ghcache as G
import gh_calls_2h as C

NOW = 1_800_000_000; H = 3600
def line(t, **readers): return f"{t} normal 90% pool=core app=4000/5000 readers: " + (" ".join(f"{k}={v}" for k, v in readers.items()) or "none")

# ---------- 1. the script ----------
# a 2-hour window = 24 five-minute lines. A burst of 24 lines x 50 calls = 1200 sits inside the last 24 h; a bigger one is older than 24 h.
lines = [line(NOW - 5 * H + i * 300, watchdog=30, governor=20) for i in range(24)]           # 24 x 50 = 1200
lines += [line(NOW - 30 * H + i * 300, runner=100) for i in range(24)]                       # 2400, but 30 h ago: not counted
assert C.peak(lines, NOW)[0] == 1200, C.peak(lines, NOW)
assert C.peak(lines, NOW)[1] == {"watchdog": 720, "governor": 480}, C.peak(lines, NOW)       # per reader inside that window
# 304 answers are free: never counted
assert C.peak([line(NOW - 60, watchdog=7) + " 304: watchdog=999"], NOW)[0] == 7
# lines that cannot be read are skipped, an empty log is 0
assert C.peak(["odd line", ""], NOW)[0] == 0 and C.peak([], NOW)[0] == 0
# two bursts apart: the window is 2 h, so 1 h apart they add up, 3 h apart they do not
assert C.peak([line(NOW - 3 * H, a=400), line(NOW - 2 * H, a=400)], NOW)[0] == 800
assert C.peak([line(NOW - 6 * H, a=400), line(NOW - 2 * H, a=400)], NOW)[0] == 400
# top 3 readers by calls over the last 24 h
many = [line(NOW - 600, a=5, b=4, c=3, d=2, e=1)]
assert [r for r, _ in C.top_readers(many, NOW)] == ["a", "b", "c"], C.top_readers(many, NOW)

# two log lines in the same second must not crash the sort (it used to compare the dicts)
assert C.peak([line(NOW - 60, a=3), line(NOW - 60, b=4)], NOW)[0] == 7
# one script with several callers (governor:api, governor:pr) is one reader in the top 3, grouped by the part before ':'
grp = [line(NOW - 600, **{"governor:api": 5, "governor:pr": 4, "world_map": 6, "watchdog": 3, "runner": 2})]
assert C.top_readers(grp, NOW) == [("governor", 9), ("world_map", 6), ("watchdog", 3)], C.top_readers(grp, NOW)

# the command line: exit 0 under the goal, 1 over it, 2 for an unknown flag
def run(rows, *args):
    p = Path(tmp) / "gh_rate.log"; p.write_text("\n".join(rows) + "\n")
    return subprocess.run([sys.executable, str(HERE / "gh_calls_2h.py"), "--log", str(p), "--now", str(NOW), *args], capture_output=True, text=True)
r = run([line(NOW - 600, a=1000)])
assert r.returncode == 0 and r.stdout.split()[0] == "1000", (r.returncode, r.stdout, r.stderr)
r = run([line(NOW - 600, a=1231)])
assert r.returncode == 1 and r.stdout.split()[0] == "1231", (r.returncode, r.stdout)
r = run([line(NOW - 600, a=1230)])
assert r.returncode == 0, "1230 is the goal, not over it"
assert run([line(NOW - 600, a=5)], "--bogus").returncode == 2, "an unknown flag is refused"
r = run([line(NOW - 600, a=9, b=8, c=7, d=6)], "--readers")
assert [l.split()[0] for l in r.stdout.splitlines()[1:]] == ["a", "b", "c"], r.stdout

# ---------- 2. low budget: background readers wait longer, the merge gate does not ----------
B.STATE.unlink(missing_ok=True); B.LOG.unlink(missing_ok=True)
# NOTE: the issue's "polish" is not a reader name: polish runs inside runner.py, so the background readers tested here are the script names
# governor, world_map and watchdog (the names budget.allow gets).
BACKGROUND = ["governor", "world_map", "watchdog"]
read = ["gh", "api", "repos/x/y/branches/main"]
def asked(reader, now, merge=False):
    old = sys.argv[0]; sys.argv[0] = reader + ".py"
    try:
        if merge:
            with G.merge_reads(): return G.read_allowed(read, "app", now)
        return G.read_allowed(read, "app", now)
    finally: sys.argv[0] = old

# normal budget: a reader reads again at once
B.observe("app", 4000, 5000, now=NOW)                                    # 80% left
for rd in BACKGROUND: assert asked(rd, NOW)[0] and asked(rd, NOW + 1)[0], f"normal: {rd} must not wait"

# 35% left: every background reader waits, the merge-gate read does not
B.STATE.unlink(missing_ok=True); B.observe("app", 1750, 5000, now=NOW)
assert B.level(now=NOW) == "slow"
for rd in BACKGROUND:
    assert asked(rd, NOW + 10)[0], f"slow: first read of {rd} goes through"
    ok, why = asked(rd, NOW + 11)
    assert not ok and "retry in" in why, f"slow: a second read of {rd} within the gap must wait: {ok} {why}"
    assert asked(rd, NOW + 10 + B.gap(rd) + 1)[0], f"slow: {rd} reads again after its gap"
for rd in BACKGROUND + ["merge", "runner"]:
    for i in range(5):
        ok, why = asked(rd, NOW + 100 + i, merge=True)
        assert ok and not why, f"merging was slowed: {rd} on the merge path waited at 35%: {why}"
assert B.allow("merge", "app", NOW + 200)[0] and B.allow("merge", "app", NOW + 201)[0], "the merger itself never waits in slow mode"
# the merge path is never held below 20% by the slow rule either: only the critical rule applies (merge/canary callers read)
B.STATE.unlink(missing_ok=True); B.observe("app", 500, 5000, now=NOW)
assert B.level(now=NOW) == "critical"
assert not asked("governor", NOW + 300)[0], "critical: a background reader is refused"
assert asked("merge", NOW + 300)[0] and asked("canary", NOW + 300)[0], "critical: merger and canary still read"

# ---------- 3. the rate-log line shows the level that was entered ----------
B.LOG.unlink(missing_ok=True); B.STATE.unlink(missing_ok=True)
t = NOW
B.observe("app", 4000, 5000, now=t)
assert " normal 80% " in B.log_line([(t - 5, "app", "governor:api", "")], now=t, who="app", prune_now=t), "normal line"
t += 301; B.observe("app", 1750, 5000, now=t)
l = B.log_line([(t - 5, "app", "governor:api", "")], now=t, who="app", prune_now=t)
assert l and l.split()[1] == "slow" and l.split()[2] == "35%", l
t += 301; B.observe("app", 500, 5000, now=t)
l = B.log_line([(t - 5, "app", "governor:api", "")], now=t, who="app", prune_now=t)
assert l and l.split()[1] == "critical" and l.split()[2] == "10%", l
logged = B.LOG.read_text().splitlines()
assert [x.split()[1] for x in logged] == ["normal", "slow", "critical"], logged
print("ok #4543 2-hour call count, low budget slows readers not merging, log shows the level")

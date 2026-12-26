# #2597: working lanes N vs allowed M: one state line, over-cap warning (#3373: the under-use warning is the ONE idle alarm now, idle_kind), clear, one log line a minute. python3 tools/runner/test_lane_count.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L

T = 1_800_000_000.0; M = 60
iss = lambda n, *lb: {"number": n, "labels": list(lb)}

# working = in-progress issues (local and cloud alike), never `manual` ones
w = L.working([iss(5, "in-progress"), iss(3, "in-progress", "core"), iss(9, "manual", "in-progress"), iss(7, "ready-for-agent")])
assert w == [3, 5], w
# review fix 1: runs that hold no lane are not counted (post-PASS, core wait), nor the canary with its own slot; a cloud issue counts like a local one
off = lambda n: n in (21, 22)
w2 = L.working([iss(20, "in-progress", "cloud"), iss(21, "in-progress"), iss(22, "in-progress", "core"), iss(23, "in-progress", "canary")], off, True)
assert w2 == [20], w2
assert L.working([iss(23, "in-progress", "canary")], None, False) == [23]
# express runs may go above allowed by the express limit, no further
exi = [iss(30, "in-progress", "express"), iss(31, "in-progress", "express"), iss(32, "in-progress")]
assert L.express_extra(exi, [30, 31, 32], 4) == 2 and L.express_extra(exi, [30, 31, 32], 1) == 1 and L.express_extra(exi, [32], 4) == 0
ev, st = L.check({}, 3, 1, 2, "g", T, 2); assert ev is None, ev            # allowed 1 + 2 express in use: 3 is not over
ev, st = L.check({}, 4, 1, 2, "g", T, 2); assert ev and ev["kind"] == "over"
# #3998: every run the runner treats as exempt (runner.exempt_labels) is excused from the over-cap check, with the runner's limits (express_lanes, fast_lanes)
exs = [iss(40, "in-progress", "owner-order"), iss(41, "in-progress", "fast-path"), iss(42, "in-progress", "P0"), iss(43, "in-progress", "fast-path"), iss(44, "in-progress")]
sp = L.exempt_split(exs, [40, 41, 44], 4, 1); assert sp == {"owner-order": 1, "fast-path": 1}, sp          # owner order + fast path + an ordinary run
assert L.exempt_split(exs, [41, 43], 4, 1) == {"fast-path": 1}                                             # one fast slot: the second fast run is a real breach
assert L.exempt_split(exs, [42, 44], 4, 1) == {"express": 1} and L.exempt_split(exs, [42, 44], 0, 1) == {}   # P0 counts as express, up to express_lanes
assert L.exempt_split(exs, [44], 4, 1) == {} and L.exempt_split(None, [1], 4, 1) == {}
def _run(issues, allowed, **kw):
    dd = Path(tempfile.mkdtemp(prefix="runs-3998-")); (dd / "governor.json").write_text(json.dumps({"lanes": allowed}))
    lg, al = [], []; L.tick(T, issues, dd, lg.append, lambda *a: al.append(a), express_limit=4, fast_limit=1, **kw); return lg, al
lg, al = _run([iss(40, "in-progress", "owner-order"), iss(41, "in-progress", "fast-path")], 1)
assert not al and "WARN" not in "".join(lg), (lg, al)                                                         # owner-order + fast-path at allowed 1: no alarm
assert "outside the cap" in lg[0] and "owner-order" in lg[0] and "fast-path" in lg[0], lg                    # the lane line names how many are outside and why
lg, al = _run([iss(50, "in-progress"), iss(51, "in-progress")], 1)
assert len(al) == 1 and al[0][0] == "LANES-COUNT" and "over the cap" in al[0][2], (lg, al)                  # two ordinary runs still alarm
lg, al = _run([iss(41, "in-progress", "fast-path"), iss(43, "in-progress", "fast-path"), iss(44, "in-progress")], 1)
assert al, (lg, al)                                                                                         # one fast slot + one lane = 2 allowed: three runs are still an alarm
# 1) the state line
assert L.state_line([3, 5], 4) == "lanes: working 2 (#3, #5), allowed 4", L.state_line([3, 5], 4)
assert L.state_line([], 0) == "lanes: working 0 (none), allowed 0"
# limiting factor names why
gate = {"lanes": 1, "ci_gate": {"reason": "6 PRs waiting for CI/merge"}, "rule": "x", "why": "CI gate 3 -> 1 lanes (6 PRs waiting for CI/merge); week"}
assert "CI gate" in L.factor(gate, 3, True) and "6 PRs waiting" in L.factor(gate, 3, True)
assert "CI gate" not in L.factor({"lanes": 3, "rule": "r", "why": "week budget", "ci_gate": {"allowed": 3, "reason": "backlog clear (1 PRs waiting)"}}, 2, True)   # review fix 2: the gate is present but holds nothing
assert L.factor({"lanes": 3, "auto": {"room": 0}, "why": "w", "ci_gate": {"allowed": 3, "reason": "2 PRs waiting"}}, 2, True) == "day limit used"
assert L.factor({"lanes": 3, "rule": "r"}, 0, True) == "no ready work"
assert L.factor({"lanes": 3}, 2, False) == "poller down"
assert "day limit" in L.factor({"lanes": 3, "auto": {"room": 0}}, 2, True)
assert L.factor({"lanes": 3, "rule": "week budget"}, 2, True).startswith("governor")
# 2) #3373: no under-use warning any more (N<M with ready work is the ONE idle alarm, idle_kind.check): check() never returns "under"
ev, st = L.check({}, 1, 3, 4, "CI gate: 6 PRs waiting", T); assert ev is None
ev, st = L.check(st, 1, 3, 4, "CI gate: 6 PRs waiting", T + 60 * M); assert ev is None, ev
ev, st = L.check({}, 0, 3, 0, "no ready work", T); ev, st = L.check(st, 0, 3, 0, "no ready work", T + 30 * M); assert ev is None
# 3) over the cap: at once, and clears
ev, st = L.check({}, 5, 3, 2, "governor", T); assert ev and ev["kind"] == "over" and "working 5" in ev["text"], ev
ev, st = L.check(st, 3, 3, 2, "governor", T + M); assert ev and ev["kind"] == "clear"
# 4) the minute tick: one log line per minute with N, M, factor, ready; warn and clear each write one line; state in a file
logs, alarms = [], []
d = Path(tempfile.mkdtemp()); (d / "governor.json").write_text(json.dumps(gate | {"lanes": 3}), encoding="utf-8")
issues = [iss(1, "in-progress")] + [iss(10 + i, "ready-for-agent") for i in range(4)]
def tick(now, issues=issues): return L.tick(now, issues, d, logs.append, lambda r, s, t: alarms.append((r, t)))
tick(T); assert len(logs) == 1 and "working 1" in logs[0] and "allowed 3" in logs[0] and "ready 4" in logs[0], logs
assert "limiting factor lanes free: 1 of 3 working" in logs[0] and "CI gate" not in logs[0] and "governor" not in logs[0], logs      # #3373: the governor allowed 3 and 1 works: it is not the limit
tick(T + 30); assert len(logs) == 1                                  # not twice in one minute
tick(T + 10 * M); tick(T + 60 * M); assert not alarms and not any("under-use" in l for l in logs), (logs, alarms)      # #3373: no under-use warning from the lane count
big = issues + [iss(2, "in-progress"), iss(3, "in-progress"), iss(5, "in-progress")]                          # N=4 > M=3: over the cap, at once
tick(T + 70 * M, big); assert alarms and alarms[-1][0] == "LANES-COUNT" and alarms[-1][1].startswith("WARN over the cap"), (logs, alarms)
n = len(alarms); tick(T + 71 * M, big); assert len(alarms) == n          # the standing task is raised once, not every minute
tick(T + 72 * M, issues + [iss(2, "in-progress"), iss(3, "in-progress")])    # N == M
assert any("CLEAR" in l for l in logs) and alarms[-1][1].startswith("CLEARED"), (logs, alarms)
# the tick uses the runner's rule: a post-PASS run (off lane) is not counted
logs.clear(); L.tick(T + 80 * M, issues + [iss(2, "in-progress"), iss(3, "in-progress"), iss(4, "in-progress")], d, logs.append, lambda *a: alarms.append(a), off_lane=lambda n: n == 4); assert "working 3" in logs[0], logs
# reading them failed (None) = poller down, no warning, logged
logs.clear(); tick(T + 90 * M, None); assert len(logs) == 1 and "poller down" in logs[0], logs
# #3374: tell once per change of state: no "STILL" repeat every 30 min while nothing changed, one line when the limiting factor changes
d_keep, alarms_keep = d, alarms; logs, alarms = [], []
d = Path(tempfile.mkdtemp()); (d / "governor.json").write_text(json.dumps(gate | {"lanes": 3}), encoding="utf-8")
tick(T, big); assert len(alarms) == 1 and alarms[0][1].startswith("WARN over the cap"), alarms
for k in (11, 45, 90, 400): tick(T + k * M, big)
assert len(alarms) == 1 and not any("STILL" in a[1] for a in alarms), alarms
(d / "governor.json").write_text(json.dumps(gate | {"lanes": 3, "ci_gate": {"reason": "9 PRs waiting"}}), encoding="utf-8")
tick(T + 401 * M, big); assert len(alarms) == 2 and alarms[-1][1].startswith("CHANGED") and "9 PRs waiting" in alarms[-1][1], alarms[-1]
tick(T + 402 * M, big); tick(T + 500 * M, big); assert len(alarms) == 2, alarms
tick(T + 501 * M, issues + [iss(2, "in-progress"), iss(3, "in-progress")]); assert len(alarms) == 3 and alarms[-1][1].startswith("CLEARED"), alarms[-1]
d, alarms = d_keep, alarms_keep; logs = []
# 5) #2614: ONE count for the governor log, alarm and panel: tick writes working.json (local + cloud split), governor.tick reads it
import governor as G
wc = L.read_working(d, T + 90 * M + 10); assert wc is None, wc            # poller down: unknown, never a stale number
for n_, w_ in ((1, "local"), (2, "remote"), (3, "remote")): (d / str(n_)).mkdir(exist_ok=True); (d / str(n_) / "where").write_text(w_, encoding="utf-8")      # #2961: the run's record, no label
L.tick(T + 100 * M, [iss(1, "in-progress"), iss(2, "in-progress"), iss(3, "in-progress", "manual"), iss(4, "ready-for-agent")], d, logs.append, lambda *a: None)
wc = L.read_working(d, T + 100 * M + 30); wc.pop("full_at", None); assert wc == {"n": 2, "local": 1, "cloud": 1, "labels": [1, 2], "at": T + 100 * M, "ready": 1, "ready_nums": [4], "held": {}}, wc   # #3397: the can-start list is in the same record
assert L.read_working(d, T + 100 * M + 1000) is None                      # stale = unknown
assert "cloud 1" in logs[-1] and "local 1" in logs[-1], logs[-1]
e = G.entry(gate | {"lanes": 3}, T, {"n": wc["n"], "labels": wc["labels"]}); assert e["running"] == 2
assert L.running_for_governor(d, T + 100 * M + 30, 7) == {"n": 2, "labels": [1, 2]}          # the same number the panel prints
assert L.running_for_governor(d, T + 999 * M, 7) == {"n": 7, "labels": []}                    # unknown: fallback, never silent zero
e = G.entry(gate | {"lanes": 3}, T, {"n": 5, "types": {"new": 2, "review": 3}, "working": 1, "labels": [9]}); assert e["running"] == 1 and e["types"]["review"] == 3, e   # #2614: pipeline runs (5) no longer the running figure
assert G.entry(gate | {"lanes": 3}, T, {"n": 5, "types": {"new": 5}})["running"] == 5        # unknown working: old figure

# 9) #2961: local / cloud from the run record (and live cloud fix rounds), never the `cloud` label; the journal gets the same split
r9 = Path(tempfile.mkdtemp()); (r9 / "fixlock").mkdir(); (r9 / "governor.json").write_text(json.dumps({"lanes": 5}), encoding="utf-8")
for n_, w_ in ((91, "remote"), (92, "local")): (r9 / str(n_)).mkdir(); (r9 / str(n_) / "where").write_text(w_, encoding="utf-8")
(r9 / "fixlock" / "93-abc123.json").write_text(json.dumps({"who": "x", "at": T}), encoding="utf-8")      # live cloud fix round, no run record
assert L.cloud_nums(r9, [91, 92, 93, 94], {93}) == [91, 93] and L.split(r9, [91, 92, 93, 94], {93}) == (2, 2)
assert L.cloud_nums(r9, [95]) == [], "no record = local"
import journal_events as J9; seen9 = []; J9_old = J9.record_workers; J9.record_workers = lambda runs, now, nums, cloud=(), now_known=True, queued=(): seen9.append((list(nums), list(cloud)))
logs.clear(); L.tick(T + 1, [iss(91, "in-progress"), iss(92, "in-progress"), iss(93, "ready-for-agent")], r9, logs.append, lambda *a: None)
J9.record_workers = J9_old
assert "local 1, cloud 2" in logs[0], logs
w9 = L.read_working(r9, T + 2); assert (w9["local"], w9["cloud"]) == (1, 2), w9
assert seen9 and seen9[-1] == ([91, 92, 93], [91, 93]), seen9
# 7) #2668 review: a stale worker1.out is cleared at run start (runner.process_locked) and a local fix stage keeps the lane
import inspect, runner as _R; _R.FACTORY_MAX = 100   # #3766
assert 'glob("worker*.out")' in inspect.getsource(_R.process_locked), "old worker outputs must be removed at run start"
assert 'staged_call("fix"' in inspect.getsource(_R.process_locked), "the local fix agent must be staged"
assert 'staged_call("fix", n, agent, f"issue-{n}-resolve' in inspect.getsource(_R.process_locked), "a local CI-fix or conflict round must be staged: its board row said 'no worker' (#5260)"
sd = Path(tempfile.mkdtemp()); (sd / "70").mkdir(); (sd / "70" / "worker1.out").write_text("RESULT: STUCK x\n", encoding="utf-8")
assert L.finished(sd, 70)                       # stale output alone: finished (so the run start must clear it, tested above)
(sd / "70" / "worker1.out").unlink(); assert L.working([iss(70, "in-progress")], None, False, None, lambda n: L.finished(sd, n)) == [70]   # new live run, output gone: counts
(sd / "70" / "worker1.out").write_text("RESULT: DONE u\n", encoding="utf-8"); (sd / "stage-70").write_text("fix")
assert L.working([iss(70, "in-progress")], None, False, None, lambda n: L.finished(sd, n)) == [70]   # local fix round: stage file keeps the lane
# 6) #2668: cloud fix rounds count, finished lanes leave, the cap holds for --cloud-fix
rd = Path(tempfile.mkdtemp()); (rd / "fixlock").mkdir()
(rd / "fixlock" / "40-abc123.json").write_text(json.dumps({"who": "x", "at": T}), encoding="utf-8")      # live fix round, issue 40 has no in-progress label
(rd / "fixlock" / "41-def456.json").write_text(json.dumps({"who": "x", "at": T - 99999}), encoding="utf-8")  # dead round (past the lock limit)
assert L.fix_rounds(rd, T + 60) == {40}, L.fix_rounds(rd, T + 60)
(rd / "50").mkdir(); (rd / "50" / "worker1.out").write_text("blah\nRESULT: DONE https://x/pr/1\n", encoding="utf-8")
(rd / "51").mkdir(); (rd / "51" / "worker1.out").write_text("working on it\n", encoding="utf-8")
(rd / "52").mkdir(); (rd / "52" / "worker1.out").write_text("RESULT: DONE u\n", encoding="utf-8"); (rd / "stage-52").write_text("fix")
assert L.finished(rd, 50) and not L.finished(rd, 51) and not L.finished(rd, 52) and not L.finished(rd, 99)   # a lane in a fix/review stage is not finished
fi = [iss(40, "ready-for-agent"), iss(50, "in-progress"), iss(51, "in-progress"), iss(52, "in-progress"), iss(60, "in-progress", "manual"), iss(61, "in-progress", "post")]
w = L.working(fi, lambda n: n == 61, False, extra={40, 60, 77}, finished=lambda n: L.finished(rd, n))
assert w == [40, 51, 52], w      # fix round 40 counted (no label), 50 finished, 60 manual, 77 not open, 61 off lane
assert L.working([iss(61, "in-progress")], lambda n: True, False, extra={61}) == [61]      # an off-lane run in a fix round holds its lane again
(rd / "governor.json").write_text(json.dumps({"lanes": 2}), encoding="utf-8"); logs.clear(); alarms.clear()
L.tick(T + 60, fi + [iss(70, "in-progress")], rd, logs.append, lambda r, s, t: alarms.append((r, t)), off_lane=lambda n: n == 61)
assert "working 4 (#40, #51, #52, #70), allowed 2" in logs[0], logs      # the log, the alarm and working.json use this one number
assert alarms and "over the cap" in alarms[-1][1] and "working 4" in alarms[-1][1], alarms
assert L.read_working(rd, T + 70)["labels"] == [40, 51, 52, 70]
ok, why = L.fix_room(rd, 99, T + 70, ["ready-for-agent"], {"lanes": 2}); assert not ok and "over the cap" in why and "working 4" in why and "allowed 2" in why, why
assert L.fix_room(rd, 99, T + 70, ["P0"], {"lanes": 2})[0] and not L.fix_room(rd, 99, T + 70, ["express"], {"lanes": 2})[0]      # #3478: express counts inside the cap
assert L.fix_room(rd, 51, T + 70, ["in-progress"], {"lanes": 2})[0]          # issue 51 already holds a lane: no extra one
assert L.fix_room(rd, 99, T + 70, [], {"lanes": 5})[0]                       # room left
assert L.fix_room(rd, 99, T + 70, [], {"lanes": 2, "stop": True})[0] is False
assert L.fix_room(rd, 99, T + 9999, [], {"lanes": 2})[0]                     # count unknown (stale): never blocks a fix
# 7) #2711: a fix lock for an older head is a finished round; a live one without label still counts
rd2 = Path(tempfile.mkdtemp()); (rd2 / "fixlock").mkdir()
for n_, h_ in ((80, "a"), (81, "b"), (82, "c"), (83, "d")): (rd2 / "fixlock" / f"{n_}-{h_ * 12}.json").write_text(json.dumps({"who": "x", "at": T}), encoding="utf-8")
hd = {80: "f" * 40, 81: "b" * 12 + "1234567890", 82: "c" * 40}          # 80: head moved on; 81: still the locked head; 83: no open PR (#2977: merged / closed = over)
got = L.fix_rounds(rd2, T + 60, heads=hd)
assert got == {81, 82}, got
assert L.fix_rounds(rd2, T + 60) == {80, 81, 82, 83}      # no head info: old behaviour
(rd2 / "fixlock" / "84-nohead.json").write_text(json.dumps({"who": "x", "at": T}), encoding="utf-8")
assert 84 in L.fix_rounds(rd2, T + 60, heads={84: "e" * 40})      # a young nohead lock still counts while its PR is open
assert 84 not in L.fix_rounds(rd2, T + 60, heads={})      # #2977: ... and not once no open PR is left
import runner as R7
assert L.pr_heads(None) is None and L.pr_heads([]) == {}      # #2977: no PR list read = unknown (None), an empty open list = no round is live
assert L.pr_heads([{"state": "OPEN", "headRefOid": "h1", "body": f"Fixes {R7.REPO}#80"}, {"state": "MERGED", "headRefOid": "h2", "body": "Fixes #81"}]) == {80: "h1"}
assert L.pr_heads([{"state": "OPEN", "headRefOid": "h1", "body": "Fixes other/repo#80\nPart of #82"}]) == {82: "h1"}      # #5244: the runner's own rule (runner.pr_issues): another repo's issue is not ours
# the tick path (the real symptom): moved head = no lane, no over-cap alarm
rd3 = Path(tempfile.mkdtemp()); (rd3 / "fixlock").mkdir(); (rd3 / "fixlock" / "80-aaaaaaaaaaaa.json").write_text(json.dumps({"who": "x", "at": T}), encoding="utf-8")
(rd3 / "governor.json").write_text(json.dumps({"lanes": 0}), encoding="utf-8"); logs.clear(); alarms.clear()
L.tick(T + 60, [iss(80, "ready-for-agent")], rd3, logs.append, lambda r, s, t: alarms.append((r, t)), heads={80: "f" * 40})
assert "working 0" in logs[0] and "#80" not in logs[0] and not alarms, (logs, alarms)
logs.clear(); (rd3 / "lane_count.json").unlink(); L.tick(T + 60, [iss(80, "ready-for-agent")], rd3, logs.append, lambda r, s, t: alarms.append((r, t)), heads={80: "a" * 40})
assert "working 1 (#80)" in logs[0] and alarms, (logs, alarms)      # live round on the locked head still counts
print("OK")

# 8) #2752: a held-only backlog reads '0 startable, N held' with the holders; the governor counts the same startable split
import ready_hold as RH
held_only = [{"number": 201, "labels": ["ready-for-agent", "owner-merge"], "body": ""}, {"number": 202, "labels": ["ready-for-agent", "core"], "body": ""}]
spl = {"startable": [], "owner": [201], "core": [202]}
assert RH.text(spl) == "0 startable, 2 held (#201 owner, #202 core)", RH.text(spl)
assert RH.text({"startable": [1, 2], "owner": [], "core": []}) == "2 startable, 0 held"
assert L.ready(held_only) == 2 and L.ready(held_only, spl) == 0           # the old label count vs the startable split
d8 = Path(tempfile.mkdtemp()); (d8 / "governor.json").write_text(json.dumps({"lanes": 3}), encoding="utf-8"); lg8 = []; al8 = []
L.tick(T, held_only, d8, lg8.append, lambda r, s, t: al8.append(t), ready_split=lambda i: spl)
assert "ready 0 startable, 2 held (#201 owner, #202 core)" in lg8[0] and "no ready work" in lg8[0], lg8
L.tick(T + 20 * M, held_only, d8, lg8.append, lambda r, s, t: al8.append(t), ready_split=lambda i: spl)
assert not al8, al8                                   # held work raises no warning
lg8.clear(); L.tick(T + 40 * M, held_only, d8, lg8.append, lambda r, s, t: None, ready_split=lambda i: 1 / 0); assert "ready 2" in lg8[0], lg8   # split failed: old count
# the governor's Q (runner.ready_count) counts startable only
import runner as R8
hh = [{"number": 301, "labels": ["ready-for-agent", "owner-merge"], "body": ""}, {"number": 302, "labels": ["ready-for-agent", "pack"], "body": ""},
      {"number": 303, "labels": ["ready-for-agent", "later"], "body": ""}]
assert R8.ready_count(hh) == 1, R8.ready_count(hh)
assert R8.ready_count(hh[:1]) == 0
print("ok lane count + governor startable split (#2752)")

# 8) #2977: a run that is alive (issue-<n>.lock held by a live pid) and sits between stages (review over, fix round not started: no stage file) keeps its lane;
# the lane is free once the run has ended (dead pid, or no lock) -- also a RESULT line of a run that waits for nothing
import subprocess
bd = Path(tempfile.mkdtemp())
for n_ in (90, 91, 92): (bd / str(n_)).mkdir(); (bd / str(n_) / "worker1.out").write_text("RESULT: DONE https://x/pr/9\n", encoding="utf-8")
(bd / "issue-90.lock").write_text(f"{os.getpid()}\nrun\n{T:.0f}", encoding="utf-8")                    # alive run, no stage file: between review and the fix round
_p = subprocess.Popen([sys.executable, "-c", "pass"]); _p.wait()
(bd / "issue-91.lock").write_text(f"{_p.pid}\nrun\n{T:.0f}", encoding="utf-8")                          # the run's process is gone: ended
assert not L.finished(bd, 90), "a live run between stages must keep its lane"
assert L.finished(bd, 91) and L.finished(bd, 92), "a run that ended (dead pid / no lock) holds no lane"
bi = [iss(90, "in-progress"), iss(91, "in-progress"), iss(92, "in-progress")]
assert L.working(bi, None, False, None, lambda n: L.finished(bd, n)) == [90]
# the sequence of the issue: 1 lane allowed, #90 between review and fix; the minute tick counts it, the fix round needs no extra room, a new issue has none
(bd / "governor.json").write_text(json.dumps({"lanes": 1}), encoding="utf-8"); logs.clear(); alarms.clear()
L.tick(T + 5000, [iss(90, "in-progress")], bd, logs.append, lambda r, s, t: alarms.append((r, t)))
assert "working 1 (#90), allowed 1" in logs[0], logs
assert L.read_working(bd, T + 5001)["labels"] == [90]
assert L.fix_room(bd, 90, T + 5001, ["in-progress"], {"lanes": 1})[0]                                   # its own fix round goes
assert not L.fix_room(bd, 99, T + 5001, [], {"lanes": 1})[0]                                            # another issue waits
assert L.running_for_governor(bd, T + 5001, 0) == {"n": 1, "labels": [90]}      # the governor / scheduled pass reads running 1: it starts no new issue into that slot
(bd / "issue-90.lock").unlink(); L.tick(T + 6000, [iss(90, "in-progress")], bd, logs.append, lambda r, s, t: alarms.append((r, t)))
assert L.read_working(bd, T + 6001)["labels"] == [], "the run ended (lock gone, RESULT out): no lane stays held"
# #2977 the pid is checked with procs.alive (#5318: Windows and Linux), never the lock age
import procs as PR, time as _t
wd = Path(tempfile.mkdtemp(prefix="winrun-")); _old = PR.alive; alive_pids = {4242}
PR.alive = lambda pid: int(pid) in alive_pids
try:
    for n, pid in ((95, 4242), (96, 9999)):
        (wd / str(n)).mkdir(); (wd / str(n) / "worker1.out").write_text("RESULT: DONE https://x/pull/1\n", encoding="utf-8")
        lk = wd / f"issue-{n}.lock"; lk.write_text(f"{pid}\n", encoding="utf-8"); os.utime(lk, (_t.time() - L.FIX_LOCK_S - 600,) * 2)   # lock older than FIX_LOCK_S
    assert L.run_alive(wd, 95) and not L.finished(wd, 95), "live pid, old lock, between stages keeps its lane"
    assert not L.run_alive(wd, 96) and L.finished(wd, 96), "dead pid frees the lane"
finally: PR.alive = _old
print("lane_count tests ok")

# 9) #2977 (reopened 8 Dec): (a) a fix round whose PR is merged / closed is no lane (phantom lock), (b) the start gate and the alarm use ONE count,
# (c) the fix round after a review FIX waits for a free lane (mark_pass #2329 frees the lane, clear_pass took it back with no room check)
fd = Path(tempfile.mkdtemp()); (fd / "fixlock").mkdir(); (fd / "fixlock" / "77-" f"{'a' * 12}.json").write_text(json.dumps({"who": "by hand", "at": T}), encoding="utf-8")
assert L.fix_rounds(fd, T + 60, heads={}) == set() and L.fix_rounds(fd, T + 60, heads={5: "x" * 40}) == set()      # no open PR for #77: phantom lock is no lane
assert L.fix_rounds(fd, T + 60, heads={77: "a" * 40}) == {77} and L.fix_rounds(fd, T + 60) == {77}                 # live round on an open PR / PR list unknown: counts
tl = []; (fd / "governor.json").write_text(json.dumps({"lanes": 1}), encoding="utf-8")
L.tick(T + 60, [iss(77, "ready-for-agent"), iss(78, "in-progress")], fd, tl.append, lambda r, s, t: None, heads={})
assert "working 1 (#78), allowed 1" in tl[0], tl                                                                  # the reopened #77 is not counted
import runner as R9
gate_issues = [{"number": 77, "labels": ["ready-for-agent"], "body": "## Acceptance\n- [ ] a\n", "createdAt": "2026-12-01T00:00:00Z"},
               {"number": 78, "labels": ["in-progress", "pack"], "body": "", "createdAt": "2026-12-01T00:00:00Z"},
               {"number": 79, "labels": ["ready-for-agent", "pack"], "body": "## Acceptance\n- [ ] a\n", "createdAt": "2026-12-02T00:00:00Z"}]
pc = lambda iss_, **kw: R9.pass_choice(iss_, 0, 2, {"lanes": 2, "stop": False}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False, **kw)
base = [c["number"] for c, _ in pc(gate_issues)]
assert base, base                                                  # 78 holds one of 2 lanes: one more issue starts
# a live fix round of #77 (no in-progress label): one count -> the gate sees both lanes busy and starts nothing
assert pc(gate_issues, fx={77}) == [], pc(gate_issues, fx={77})
# a finished-but-in-progress issue holds no lane (the alarm's rule): the gate starts one more
assert [c["number"] for c, _ in pc(gate_issues, fin=lambda n: n == 78)] != [] and len(pc(gate_issues, fin=lambda n: n == 78)) >= len(pc(gate_issues))
# an off-lane (post-PASS) issue in a live fix round counts again, as in lane_count.working
pc1 = lambda iss_, **kw: R9.pass_choice(iss_, 0, 1, {"lanes": 1, "stop": False}, 0, lambda n: False, where=lambda n: "remote", **{"off": lambda n: n == 78, **kw})
two = [gate_issues[1], gate_issues[2]]
assert [c["number"] for c, _ in pc1(two)] == [79], "78 sits past PASS: its lane is free"
assert pc1(two, fx={78}) == [], "78 is in a live fix round: it holds its lane again (the same rule as lane_count.working)"
cnt = L.working([{"number": i["number"], "labels": i["labels"]} for i in gate_issues], None, False, {77}, None)
assert cnt == [77, 78], cnt                                         # the alarm's count for the same input = the gate's busy set
# (c) wait_for_fix_lane: another run holds the only lane -> waits (polls), goes when it frees; P0 / express at once; the claim is seen by the next waiter
wd9 = Path(tempfile.mkdtemp()); (wd9 / "governor.json").write_text(json.dumps({"lanes": 1}), encoding="utf-8")
L.write_working(wd9, T, [99], 0, 1)
clock9 = [T + 1]; sleeps = []
def sl9(s):
    sleeps.append(s); clock9[0] += s
    if len(sleeps) == 2: L.write_working(wd9, clock9[0], [], 0, 0)       # #99 ends
ok9 = L.wait_for_fix_lane(wd9, 5, ["ready-for-agent"], {"lanes": 1}, lambda: clock9[0], sl9, poll_s=60, max_wait_s=3600, log=lambda m: None)
assert ok9 and len(sleeps) == 2, sleeps                              # it waited two polls, then went
assert 5 in L.read_working(wd9, clock9[0])["labels"], L.read_working(wd9, clock9[0])      # claimed: the next waiter sees the lane taken
assert not L.fix_room(wd9, 6, clock9[0], [], {"lanes": 1})[0]        # a second fix round (issue 6) must wait now
sleeps.clear(); L.write_working(wd9, T, [99], 0, 1)
assert L.wait_for_fix_lane(wd9, 7, ["P0"], {"lanes": 1}, lambda: T + 2, sl9, log=lambda m: None) and not sleeps    # P0 goes at once
clock9[0] = T + 1; sleeps.clear(); stopped = []; L.write_working(wd9, T + 1, [99], 0, 1)
assert L.wait_for_fix_lane(wd9, 8, [], {"lanes": 1}, lambda: clock9[0], sl9, poll_s=60, max_wait_s=300, log=stopped.append, ended=lambda: len(sleeps) >= 2) is False   # the run ended while waiting: no fix, no claim
assert 8 not in L.read_working(wd9, clock9[0] + 1).get("labels", [])
clock9[0] = T + 1; sleeps.clear(); L.write_working(wd9, T + 1, [99], 0, 1)
sl9b = lambda x: (sleeps.append(x), clock9.__setitem__(0, clock9[0] + x), L.write_working(wd9, clock9[0], [99], 0, 1))      # #99 never ends
assert L.wait_for_fix_lane(wd9, 9, [], {"lanes": 1}, lambda: clock9[0], sl9b, poll_s=60, max_wait_s=300, log=lambda m: None) is True and sum(sleeps) >= 300   # never waits for ever: after max_wait it goes
# the runner waits BEFORE it takes the lane back
src = inspect.getsource(_R.process_locked)
assert src.index("wait_fix_lane(") < src.index("clear_pass(n)                          # #1219: a fix is worker time again"), "the fix round must wait for a lane before clear_pass"
print("lane count #2977 reopened ok")

# 11) #2977 (12-13 Dec recurrence): the wait for a lane (a) never takes a stale / unknown count as "free" (the watchdog's file older than 5 min), (b) never takes
# the waiter's OWN entry in the count for a held lane: it sits past PASS (off-lane), so its old entry in a lagging working.json is not the lane it asks for
wd11 = Path(tempfile.mkdtemp()); g11 = {"lanes": 1}; c11 = [T + 1000]; sl11 = []
def tick11(s):
    sl11.append(s); c11[0] += s
    if len(sl11) == 2: L.write_working(wd11, c11[0], [], 0, 0)          # the watchdog is back and reads 0 working
L.write_working(wd11, T, [99], 0, 1)                                    # stale (1000 s old): 99 may be long gone, or a new run may hold the lane
assert L.read_working(wd11, c11[0]) is None
assert L.wait_for_fix_lane(wd11, 5, [], g11, lambda: c11[0], tick11, poll_s=60, max_wait_s=3600, log=lambda m: None) is True and len(sl11) == 2, sl11   # waits for a fresh count
sl11.clear(); c11[0] = T + 1000; Path(wd11 / "working.json").unlink()
sl11b = lambda s: (sl11.append(s), c11.__setitem__(0, c11[0] + s))
assert L.wait_for_fix_lane(wd11, 6, [], g11, lambda: c11[0], sl11b, poll_s=60, max_wait_s=7200, log=lambda m: None) is True
assert L.STALE_WAIT_S <= sum(sl11) < L.STALE_WAIT_S + 120, sl11            # a count that never comes back does not hold the fix for ever: it goes after STALE_WAIT_S
sl11.clear(); assert L.wait_for_fix_lane(wd11, 7, ["P0"], g11, lambda: c11[0], sl11b, log=lambda m: None) and not sl11
# (b) own entry: working.json still lists 5 (counted before it went past PASS) AND 99 holds the only lane: 5 waits
L.write_working(wd11, T + 5000, [5, 99], 0, 2); c11[0] = T + 5001; sl11.clear()
def tick11b(s):
    sl11.append(s); c11[0] += s
    if len(sl11) == 1: L.write_working(wd11, c11[0], [5], 0, 1)          # 99 ended: only 5's own old entry is left
assert L.wait_for_fix_lane(wd11, 5, [], g11, lambda: c11[0], tick11b, poll_s=60, max_wait_s=3600, log=lambda m: None) is True and len(sl11) == 1, sl11
L.write_working(wd11, c11[0], [5], 0, 1)
assert L.fix_room(wd11, 5, c11[0], [], g11)[0]                            # --cloud-fix of a run that is counted: unchanged, it goes (it holds a lane already)
L.write_working(wd11, c11[0], [5, 99], 0, 2)
assert not L.fix_room(wd11, 5, c11[0], [], g11, own=False)[0]            # the waiter is not let through by its own entry
print("lane count #2977 recurrence ok")

# 10) #3037: floor 1 (#1516): 0 working and 0 allowed, no stop, no pace brake: one hand fix round starts; stop / brake still refuse and say why and until when; 1+ working: cap as before
fl = Path(tempfile.mkdtemp()); L.write_working(fl, T, [], 0, 0)
assert L.fix_room(fl, 35, T + 1, ["ready-for-agent"], {"lanes": 0})[0]                                   # floor: nothing works, nothing allowed: the fix goes
ok, why = L.fix_room(fl, 35, T + 1, [], {"lanes": 0, "stop": True}); assert not ok and "safety stop" in why, why
ok, why = L.fix_room(fl, 35, T + 1, [], {"lanes": 0, "pace_brake": True, "pace": {"brake_until": T + 600}}); assert not ok and "pace brake" in why and "until" in why, why
assert L.fix_room(fl, 35, T + 1, [], {"lanes": 0, "pace_brake": True, "pace": {"brake_until": T - 5}})[0]   # brake ended: floor applies again
L.write_working(fl, T, [99], 0, 1)
assert not L.fix_room(fl, 35, T + 1, [], {"lanes": 0})[0]                                                 # 1 working, 0 allowed: cap as today
assert not L.fix_room(fl, 35, T + 1, [], {"lanes": 1})[0]
print("ok fix floor (#3037)")

# 10) #3137: a fixlock whose cloud session never started (started: false) is never a lane
pf = Path(tempfile.mkdtemp()); (pf / "fixlock").mkdir()
(pf / "fixlock" / "50-aaaaaaaaaaaa.json").write_text(json.dumps({"who": "by hand", "at": T, "started": False}), encoding="utf-8")
(pf / "fixlock" / "51-bbbbbbbbbbbb.json").write_text(json.dumps({"who": "by hand", "at": T, "started": True}), encoding="utf-8")
assert L.fix_rounds(pf, T + 60) == {51}, L.fix_rounds(pf, T + 60)
print("lane_count #3137 ok")
assert L.state_line([3], 2, ready=26) == "lanes: working 1 (#3), allowed 2, 26 startable"   # #3643
# #3643: busy kinds for the GOV-LANES busy list
import tempfile, json as _j, time as _t
_rd = tempfile.mkdtemp(); (__import__("pathlib").Path(_rd) / "fixlock").mkdir()
(__import__("pathlib").Path(_rd) / "fixlock" / "3353-abc.json").write_text(_j.dumps({"at": _t.time()}))
_iss = [{"number": 3353, "labels": ["in-progress"]}, {"number": 9, "labels": ["manual", "in-progress"]}, {"number": 5, "labels": ["in-progress"]}]
assert L.busy_kinds([5, 9, 3353], _iss, _rd, _t.time()) == [(5, "lane"), (9, "owner worker"), (3353, "fix round")], L.busy_kinds([5, 9, 3353], _iss, _rd, _t.time())

# #4098: the lane line names the pass's blocker (while the governor is the limit); #3373: with a free lane it is kind A, never the governor
assert "runner pass: NO-START: #7" in L.factor({"why": "auto lanes"}, 3, True, "", "NO-START: #7 (saved 1 min ago)"), "blocker named"
assert "runner pass" not in L.factor({"why": "auto lanes"}, 3, True), "no blocker, no suffix"
print("ok #4098 alarm blocker")
# #3373: the lane line never names the governor when the governor allowed lanes (kind A: startable work, free lanes, nothing running)
g3 = {"lanes": 3, "rule": "week budget", "why": "auto lanes", "ci_gate": {"reason": "6 PRs waiting"}}
f = L.factor(g3, 4, True, "", "NO-START: #7 (saved 1 min ago)", 0)
assert f == "lanes free, nothing started: NO-START: #7 (saved 1 min ago)" and "governor" not in f and "CI gate" not in f, f
assert L.factor(g3, 4, True, "", "", 0) == "lanes free, nothing started", "no blocker recorded: still no governor"
assert L.factor({**g3, "auto": {"room": 0}}, 4, True, "", "", 2) == "lanes free: 2 of 3 working", "a day limit is not the reason while a lane is free"
assert L.factor(g3, 4, True, "", "", 3).startswith("governor"), "full lanes: the governor IS the limit"
assert L.factor({"lanes": 0, "rule": "budget 0", "why": "w"}, 4, True, "", "", 0).startswith("governor"), "allowed 0: the governor"
assert L.factor(g3, 4, True, "cloud pause", "", 0) == "cloud starts paused" and L.factor(g3, 0, True, "", "", 0) == "no ready work"
# the sample word the journal records for a zero-worker minute is the specific reason, never the catch-all 'governor' while lanes are allowed
import journal_events as JE
assert JE.why_kind(f) == "no start" and JE.why_kind(L.factor(g3, 4, True, "", "", 3)) == "governor" and JE.why_kind("no ready work") == "none ready"
d3 = Path(tempfile.mkdtemp()); (d3 / "governor.json").write_text(json.dumps(g3), encoding="utf-8"); lg3 = []
L.tick(T, [iss(10 + i, "ready-for-agent") for i in range(4)], d3, lg3.append, lambda *a: None, open_prs=0)
assert "working 0" in lg3[0] and "limiting factor lanes free, nothing started" in lg3[0] and "governor" not in lg3[0], lg3
# #3373 Acceptance 1: the lane line reads idle_kind.classify (the console and the scoreboard read it too): per case the kind of factor == the kind of classify
import idle_kind
for name, gv, nr, w, pz, want_word in (("0 of 3", g3, 4, 0, "", "lanes free, nothing started"), ("1 of 3", g3, 4, 1, "", "lanes free: 1 of 3 working"),
        ("3 of 3", g3, 4, 3, "", "governor"), ("0 of 0", {"lanes": 0, "rule": "budget 0", "why": "w"}, 4, 0, "", "governor"),
        ("paused", g3, 4, 0, "cloud pause", "cloud starts paused"), ("none ready", g3, 0, 0, "", "no ready work")):
    f = L.factor(gv, nr, True, pz, "", w); k = idle_kind.classify(w, L.allowed_of(gv), nr, paused=pz)["kind"]
    assert f.startswith(want_word), (name, f)
    got = {"lanes free, nothing started": "A", "lanes free: 1 of 3 working": "working", "cloud starts paused": "E", "no ready work": "C"}.get(want_word, "B" if L.allowed_of(gv) == 0 else "working")
    assert got == k, (name, f, k)           # factor's words and classify's kind say the same thing
assert L.factor(g3, 4, True, "", "NO-START: #7 (saved 1 min ago)", 1) == "lanes free: 1 of 3 working: NO-START: #7 (saved 1 min ago)", "1 of 3 working keeps the pass blocker and never says 'nothing started'"
assert JE.why_kind(L.factor(g3, 4, True, "", "", 1)) == "partly idle", "1 of 3 working is not 'no start'"
print("ok #3373 lane line reason")

# #4136: the sample's `owner` = the owner's own running work as the workers tile counts it: an open owner-worker issue needs no in-progress; blocked / waiting ones are not running
rd4 = Path(tempfile.mkdtemp())
(rd4 / "owner_task.json").write_text(json.dumps({"at": T, "workers": [{"issue": 96, "state": "waiting-owner"}, {"issue": 97, "state": "waiting"}, {"issue": 98, "state": "gone"}]}), encoding="utf-8")
own = [iss(90, "owner-worker"), iss(91, "owner-worker", "blocked"), iss(92, "owner-worker", "ready-for-human"), iss(93, "owner-worker", "in-progress"),
       iss(94, "owner-now"), iss(95, "manual", "in-progress"), iss(96, "owner-worker"), iss(97, "owner-worker"), iss(98, "owner-worker", "in-progress")]
assert L.owner_running(own, rd4, T, []) == [90, 93, 95], L.owner_running(own, rd4, T, [])
assert L.owner_running(own, rd4, T, [93]) == [90, 95], "one already counted in `workers` is not counted twice"
L.tick(T, [iss(90, "owner-worker")], rd4, lambda *a: None, lambda *a: None)
assert [e["detail"]["owner"] for e in map(json.loads, (rd4 / "journal" / "events.jsonl").read_text(encoding="utf-8").splitlines()) if e["event"] == "sample"] == [1]
print("ok #4136 owner count of the 24 h sample")

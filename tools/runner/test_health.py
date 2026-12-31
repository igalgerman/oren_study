"""#1222 System health build 1 (H1-H4 of docs/design/1068-system-health.md): core store + the collectors. Fake clock, fake events, fake gh / HTTP.
Run: python3 tools/runner/test_health.py"""
import json, os, re, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health as H

T0 = 1_800_000_000; M = 60; HR = 3600; DAY_S = 86400
iso = lambda t: __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime(t))
def val(id, ctx):
    """-> (value, colour) of one collector on a ctx (the same path tick() uses)."""
    spec = H.SPECS[id]
    r = spec["fn"](ctx)
    return H.norm(spec, r, ctx.get("cfg"))

# ---------- H1: registry + colours ----------
assert {"F1","F2","F3","F4","F5","F6","F7","F8","T1","T2","T3","Q1","Q2","Q3","Q4","Q5","Q6","Q7","Q8","O1","O2","G1","G2","G3",
        "C1","C2","C3","C4","C5","C6","S1","S2","S3","S4","I1","I2","I3","I4","I5"} <= set(H.SPECS), "every metric of sections 3 is registered"
# boundaries of EVERY metric from its own table row: just below the green line, on it, on the red line
def cols(id, *vs): return [H.colour(H.SPECS[id], v) for v in vs]
assert cols("F1", 59, 60, 179, 180) == ["g", "y", "y", "r"]            # < 60 / < 180 / >= 180
assert cols("F6", .25, .26, .40, .41) == ["g", "y", "y", "r"]          # <= .25 / <= .40 / > .40
assert cols("T1", 2, 1.5, 1, .9) == ["g", "y", "y", "r"]               # >= 2 / >= 1 / < 1
assert cols("T2", -3, -4, -9, -10) == ["g", "y", "y", "y"]   # never red (info only)
assert cols("Q4", 0, 1, 2) == ["g", "y", "r"]
assert cols("Q5", 1, 3, 4) == ["g", "y", "r"]
assert cols("I1", 1.9, 2, 5) == ["g", "y", "r"]
assert cols("I5", 9, 10, 15) == ["g", "y", "r"]
assert cols("C3", 3, 4, 10, 11) == ["g", "y", "y", "r"]
assert cols("S3", 0, 5, 29, 30) == ["g", "y", "y", "r"]
assert cols("F1", None) == ["n"]                                       # no data = grey, never red
assert cols("T2", -50) == ["y"]                                        # T2 is info only: never red
assert H.colour(H.SPECS["F1"], 100, th=[10, 20]) == "r"                # config [health] override
assert H.overall(["g", "n", "y", "g"]) == "y" and H.overall(["g", "r", "y"]) == "r" and H.overall(["n", "g"]) == "g" and H.overall(["n"]) == "n"

# ---------- H1: store, rollup, retention ----------
d = Path(tempfile.mkdtemp(prefix="hd-"))
rows = [{"ts": T0 + i * 300, "id": "F1", "v": float(i), "c": "g"} for i in range(24)] + [{"ts": T0 + 5, "id": "F2", "v": 7.0, "c": "g"}]
H.append_rows(d, rows)
assert len(H.read_rows(d / "metrics.jsonl")) == 25
H.rollup(d, T0 + 2 * HR)                                               # hour T0.. is complete
r = {(x["hour"], x["id"]): x for x in H.read_rows(d / "rollup.jsonl")}
h0 = T0 - T0 % HR
f1 = [x for x in H.read_rows(d / "rollup.jsonl") if x["id"] == "F1"]
assert sum(x["n"] for x in f1) == 24 and min(x["min"] for x in f1) == 0 and max(x["max"] for x in f1) == 23, f1
assert all(x["min"] <= x["p50"] <= x["p95"] <= x["max"] for x in f1)
H.rollup(d, T0 + 2 * HR); assert len(H.read_rows(d / "rollup.jsonl")) == len(f1) + 1, "a second rollup adds nothing"
# the current (incomplete) hour is not rolled up
H.append_rows(d, [{"ts": T0 + 10 * HR + 5, "id": "F1", "v": 1.0, "c": "g"}]); H.rollup(d, T0 + 10 * HR + 60)
assert not [x for x in H.read_rows(d / "rollup.jsonl") if x["hour"] >= T0 + 10 * HR - (T0 + 10 * HR) % HR]
# raw rows older than 7 days go, rolled-up rows stay; rollup older than 120 days goes
H.append_rows(d, [{"ts": T0 + 30 * HR * 24, "id": "F1", "v": 1.0, "c": "g"}])
H.prune(d, T0 + 8 * 86400); assert all(x["ts"] >= T0 + 86400 for x in H.read_rows(d / "metrics.jsonl"))
assert H.read_rows(d / "rollup.jsonl")
H.prune(d, T0 + 130 * 86400); assert not H.read_rows(d / "rollup.jsonl")
# a bad line in a file is skipped, never fatal
(d / "metrics.jsonl").write_text('not json\n{"ts": 1, "id": "X", "v": 1, "c": "g"}\n', encoding="utf-8"); assert len(H.read_rows(d / "metrics.jsonl")) == 1

# ---------- H1: one failing collector never stops the others ----------
H.SPECS["ZZ"] = {"group": "TEST", "label": "boom", "dir": "low", "th": (1, 2), "incl": False, "unit": "", "cap": None, "fn": lambda c: 1 / 0}
rows, errs = H.collect({"now": T0, "events": [], "cache": {}})
assert "ZZ" in errs and "F1" in {r["id"] for r in rows} and "ZZ" not in {r["id"] for r in rows}
del H.SPECS["ZZ"]
assert all(set(r) >= {"ts", "id", "v", "c"} and r["c"] in "gyrn" for r in rows)

# ---------- H1: backfill from stats.jsonl so baselines exist after day 1 ----------
def ev(t, issue, event, **k): return {"ts": int(t), "issue": issue, "lane": "pack", "event": event, **k}
evs = []
for i in range(30):                                                    # 30 issues over 2 days: start, +20 min worker_done, +30 min merged
    s = T0 - 2 * 86400 + i * 5000
    evs += [ev(s, i, "start", model="sonnet"), ev(s + 1200, i, "worker_done"), ev(s + 3000, i, "merged")]
bf = H.backfill_rows(evs, [], T0)
ids = {b["id"] for b in bf}
assert {"F2", "F3", "T1"} <= ids and not ids & {"F1", "I1", "G1"}, ids
assert all(b["hour"] % HR == 0 and b["n"] == 1 and b["p50"] == b["p95"] for b in bf)
f2 = [b["p50"] for b in bf if b["id"] == "F2"]; assert f2 and all(abs(x - 20) < .01 for x in f2), f2     # 20 min start to PR
f3 = [b["p50"] for b in bf if b["id"] == "F3"]; assert f3 and all(abs(x - 30) < .01 for x in f3), f3     # 30 min PR to merge

# ---------- H2: FLOW ----------
base = {"now": T0, "events": [], "cache": {}, "ready": [], "ready_seen": {}}
assert val("F1", {**base, "ready": [1, 2], "ready_seen": {1: T0 - 30 * M, 2: T0 - 200 * M}}) == (200.0, "r")
assert val("F1", {**base, "ready": [1], "ready_seen": {1: T0 - 59 * M}})[1] == "g"
assert val("F1", base) == (0.0, "g"), "nothing ready = no wait"
# #1832: ready wait counts only time with a free lane; a brake / full lanes does not
assert val("F1", {**base, "ready": [1], "ready_seen": {1: T0 - 900 * M}, "ready_free": {}}) == (0.0, "g"), "waiting during a brake is not ready wait"
assert val("F1", {**base, "ready": [1], "ready_seen": {1: T0 - 900 * M}, "ready_free": {1: T0 - 200 * M}}) == (200.0, "r"), "waiting with a free lane counts"
import tempfile as _tf
class _R:
    def __init__(s, lanes): s.n = lanes
    def total_lanes(s): return s.n
    def gate(s, o): return o, None
    def ready_issues(s, o): return o
_cache = {"open": [{"number": 7, "labels": ["ready-for-agent"]}]}
_st = {}
_rn = Path(_tf.mkdtemp())
H.snapshot(T0 - 300 * M, _rn, _st, cache=_cache, conf={}, R=_R(0))          # brake: 0 lanes
_c = H.snapshot(T0, _rn, _st, cache=_cache, conf={}, R=_R(0))
assert H.SPECS["F1"]["fn"](_c) == 0.0 and _st["ready_free"] == {}, "brake time not counted end to end"
H.snapshot(T0 + 10 * M, _rn, _st, cache=_cache, conf={}, R=_R(2))           # lanes free: clock starts
_c = H.snapshot(T0 + 70 * M, _rn, _st, cache=_cache, conf={}, R=_R(2))
# #3161: ready_free_seen follows the restarted free-lane clock after a brake and stays after the issue starts
_fs = {}
_fc = {"open": [{"number": 7, "labels": ["ready-for-agent"]}]}
H.snapshot(T0, _rn, _fs, cache=_fc, conf={}, R=_R(2))
H.snapshot(T0 + 10 * M, _rn, _fs, cache=_fc, conf={}, R=_R(0))              # brake: clock restarts
_f = H.snapshot(T0 + 610 * M, _rn, _fs, cache=_fc, conf={}, R=_R(2))
assert _f["ready_free_seen"][7] == T0 + 610 * M, "brake time between two free stretches not counted in F4"
_f = H.snapshot(T0 + 620 * M, _rn, _fs, cache={"open": []}, conf={}, R=_R(2))   # issue started: no longer ready
assert _f["ready_free_seen"][7] == T0 + 610 * M, "entry kept after the start"
# C1 busy = the ONE lane count (#3422, #3574: lane_count.held, the pass's own; a hand-started run fills the cap too): an in-progress issue that holds no lane (off_lane) is not busy, as for the IDLE alarm
class _RO(_R):
    def off_lane(s, n): return n == 8
    CANARY_SLOT = 0
_oc = {"open": [{"number": 7, "labels": ["in-progress"]}, {"number": 8, "labels": ["in-progress"]}, {"number": 9, "labels": ["in-progress", "manual"]}]}
_o = H.snapshot(T0, _rn, {}, cache=_oc, conf={}, R=_RO(1))
assert (_o["lanes_busy"], _o["lanes_allowed"]) == (2, 1), ("C1 busy must equal lane_count.held, not the raw in-progress count", _o["lanes_busy"])
# #1832 (24 Dec): only the tasks the free lanes can take wait on the runner (queue order); the rest wait their turn, so their age is not a ready wait
class _RQ(_R):
    def ready_issues(s, o): return [i for i in o if "in-progress" not in i["labels"]]
    def order_key(s, issues): return lambda i: (0 if "P1" in i["labels"] else 1, i["number"])
def _qi(n, *l): return {"number": n, "labels": ["ready-for-agent", *l]}
_qc = {"open": [_qi(20, "P3"), _qi(21, "P1"), _qi(22, "P2"), {"number": 8, "labels": ["in-progress"]}]}
_qs, _qn = {}, Path(_tf.mkdtemp())
_q = H.snapshot(T0, _qn, _qs, cache=_qc, conf={}, R=_RQ(2))                  # 2 lanes, 1 busy: 1 free
assert set(_q["ready_free"]) == {21}, ("one free lane = one waiting task, the queue head", _q["ready_free"])
_qc2 = {"open": [_qi(20, "P3"), _qi(22, "P2"), {"number": 8, "labels": ["in-progress"]}, {"number": 21, "labels": ["in-progress"]}]}
_q = H.snapshot(T0 + 200 * M, _qn, _qs, cache=_qc2, conf={}, R=_RQ(3))       # 21 started; the next head starts its clock now, not 200 min ago
assert H.SPECS["F1"]["fn"](_q) == 0.0, ("a task that waited its turn is not back-dated", _q["ready_free"])
_q = H.snapshot(T0 + 400 * M, _qn, _qs, cache=_qc2, conf={}, R=_RQ(3))       # the head is still not started with a lane free: that is the fault
assert abs(H.SPECS["F1"]["fn"](_q) - 200) < .01, H.SPECS["F1"]["fn"](_q)
# F5: same rule
_bc = {"open": [{"number": 9, "labels": ["blocked"]}]}
_bs = {}
H.snapshot(T0 - 600 * M, _rn, _bs, cache=_bc, conf={}, R=_R(0))
_b = H.snapshot(T0, _rn, _bs, cache=_bc, conf={}, R=_R(0))
assert H.SPECS["F5"]["fn"](_b) == 0.0, "blocked under a brake = 0"
H.snapshot(T0 + 10 * M, _rn, _bs, cache=_bc, conf={}, R=_R(2))
_b = H.snapshot(T0 + 70 * M, _rn, _bs, cache=_bc, conf={}, R=_R(2))
assert abs(H.SPECS["F5"]["fn"](_b) - 60) < .01, "blocked with a free lane counts"
assert abs(H.SPECS["F1"]["fn"](_c) - 60) < .01, "free lane time counts"
def runs(n, build_min, review_min, start0=T0 - 20 * HR, model="sonnet", i0=100):
    out = []
    for i in range(n):
        s = start0 + i * 600
        out += [ev(s, i0 + i, "start", model=model), ev(s + build_min * M, i0 + i, "worker_done", model=model), ev(s + (build_min + review_min) * M, i0 + i, "merged")]
    return out
e5 = runs(5, 50, 30)
assert val("F2", {**base, "events": e5}) == (50.0, "y")                # 45-90 -> yellow
assert val("F2", {**base, "events": runs(4, 50, 30)})[1] == "n"        # n < 5 -> grey
assert val("F2", {**base, "events": runs(5, 95, 10)})[1] == "r"
assert val("F3", {**base, "events": e5}) == (30.0, "g")
assert val("F3", {**base, "events": runs(5, 10, 100)})[1] == "r"
assert val("F4", {**base, "events": e5, "ready_seen": {100 + i: T0 - 20 * HR + i * 600 - 60 * M for i in range(5)}}) == (140.0, "g")   # 60 wait + 50 build + 30 review
# #3161: brake / full-lane time before the start is not wait: F4 uses the free-lane clock when there is one
assert val("F4", {**base, "events": e5, "ready_seen": {100 + i: T0 - 20 * HR + i * 600 - 600 * M for i in range(5)}, "ready_free_seen": {100 + i: T0 - 20 * HR + i * 600 - 60 * M for i in range(5)}}) == (140.0, "g")
assert val("F4", {**base, "events": runs(5, 200, 200)})[1] == "r"      # 400 min >= 6 h
# #1864: resumes keep the first start and first completion of the cycle.
resumed = []
ready_before, ready_after = {}, {}
for n in range(100, 105):
    start = T0 - 4 * HR
    resumed.extend([
        ev(start, n, "start"),
        ev(start + 50 * M, n, "worker_done"),
        ev(start + 60 * M, n, "start"),
        ev(start + 90 * M, n, "worker_done"),
        ev(start + 100 * M, n, "start"),
        ev(start + 100 * M, n, "worker_done"),
        ev(start + 130 * M, n, "merged"),
    ])
    ready_before[n] = start - 20 * M
    ready_after[n] = start + 10 * M
resumed_ctx = {**base, "events": resumed}
assert val("F2", resumed_ctx) == (50.0, "y")
assert val("F3", resumed_ctx) == (80.0, "y")
assert val("F4", resumed_ctx) == (130.0, "g")
assert val("F8", resumed_ctx) == (0.0, "g")  # F8 still measures the latest worker attempt.
assert val("F4", {**resumed_ctx, "ready_free_seen": ready_before}) == (150.0, "g")
assert val("F4", {**resumed_ctx, "ready_free_seen": ready_after}) == (130.0, "g")

# A merge ends the previous cycle. The reopened issue can resume again.
previous_cycle = runs(5, 10, 10, start0=T0 - 8 * HR)
reopened_ctx = {**base, "events": previous_cycle + resumed}
assert val("F2", reopened_ctx) == (50.0, "y")
assert val("F3", reopened_ctx) == (80.0, "y")
assert val("F4", reopened_ctx) == (130.0, "g")

# #6573: a worker_done with via "none" (an auto-resume: no model ran) takes no worker time, beside real runs of other issues ...
real5 = runs(5, 50, 30)
none6 = [e for n in range(300, 306) for e in (ev(T0 - 3 * HR, n, "start"), ev(T0 - 3 * HR + 1, n, "worker_done", via="none"), ev(T0 - 3 * HR + 1 + 40 * M, n, "merged"))]
assert val("F2", {**base, "events": real5 + none6}) == (50.0, "y") == val("F2", {**base, "events": real5})
assert val("F8", {**base, "events": real5 + none6}) == (50.0, "y") == val("F8", {**base, "events": real5})
# ... and a resume of the same issue leaves the real run before it as its latest worker attempt (also two resumes in a row)
same = runs(5, 50, 300) + [e for i in range(5) for t in (100, 200) for e in (ev(T0 - 20 * HR + i * 600 + t * M, 100 + i, "start"), ev(T0 - 20 * HR + i * 600 + t * M + 1, 100 + i, "worker_done", via="none"))]
assert val("F2", {**base, "events": same}) == (50.0, "y") and val("F8", {**base, "events": same}) == (50.0, "y")
# a Codex worker_done has no runner start: F2 never counts it from an older start of the same issue
codex6 = [e for n in range(300, 306) for e in (ev(T0 - 90 * HR, n, "start"), ev(T0 - 2 * HR, n, "worker_done", lane="codex", harness="codex"))]
assert val("F2", {**base, "events": real5 + codex6}) == (50.0, "y") and val("F2", {**base, "events": codex6}) == (None, "n")
# F3 and F4 still count the merge of such a cycle
assert val("F3", {**base, "events": none6}) == (40.0, "y") and 40 <= val("F4", {**base, "events": none6})[0] < 40.1
codex_merged = [e for n in range(300, 306) for e in (ev(T0 - 3 * HR, n, "start"), ev(T0 - 2 * HR, n, "worker_done", lane="codex", harness="codex"), ev(T0 - HR, n, "merged"))]
assert val("F3", {**base, "events": codex_merged}) == (60.0, "y") and val("F4", {**base, "events": codex_merged}) == (120.0, "g")

# The merge is in the window even when the cycle started before it.
long_cycle = runs(5, 1500, 60, start0=T0 - 27 * HR)
long_cycle.extend(ev(T0 - 90 * M, n, "start") for n in range(100, 105))
long_ctx = {**base, "events": long_cycle}
assert val("F2", long_ctx) == (1500.0, "r")
assert val("F3", long_ctx) == (60.0, "y")
assert val("F4", long_ctx) == (1560.0, "r")

# #6372: hours a PR waits for the owner are not merge time (F3); a wait for the Opus approver still counts.
def held(n_from=100, **wait):
    out = []
    for n in range(n_from, n_from + 5):
        s = T0 - 20 * HR
        out += [ev(s, n, "start"), ev(s + 10 * M, n, "worker_done"), ev(s + 20 * M, n, "waiting", **wait),
                ev(s + 620 * M, n, "start"), ev(s + 630 * M, n, "merged")]
    return out
for owner_wait in ({"why": "owner gate"}, {"why": "merge-OK", "owner": True}):
    assert val("F3", {**base, "events": held(**owner_wait)}) == (20.0, "g"), owner_wait      # 620 min minus the 600 held
for factory_wait in ({"why": "merge-OK"}, {"why": "main red"}, {"why": "limit hit"}):
    assert val("F3", {**base, "events": held(**factory_wait)}) == (620.0, "r"), factory_wait
# #3161: F4 leaves out the same owner wait (run_table's `held`); factory waits (Opus approver, parent PR, ...) still count.
for owner_wait in ({"why": "owner gate"}, {"why": "merge-OK", "owner": True}):
    assert val("F4", {**base, "events": held(**owner_wait)}) == (30.0, "g"), owner_wait      # 630 min minus the 600 held
for factory_wait in ({"why": "merge-OK"}, {"why": "parent PR"}):
    assert val("F4", {**base, "events": held(**factory_wait)}) == (630.0, "r"), factory_wait
# merged by hand while held (no new start): the wait ends at the merge; a repeated wait keeps its first start
hand = [e for e in held(why="owner gate") if not (e["event"] == "start" and e["ts"] > T0 - 19 * HR)]
hand += [ev(T0 - 20 * HR + 300 * M, n, "waiting", why="owner gate") for n in range(100, 105)]
assert val("F3", {**base, "events": hand}) == (10.0, "g")

# F5 / S4: oldest blocked issue without ready-for-human; the per-state counts ride along
lab = lambda *n: [{"name": x} for x in n]
c5 = {"open": [{"number": 1, "labels": lab("blocked")}, {"number": 2, "labels": lab("blocked", "ready-for-human")}, {"number": 3, "labels": lab("in-progress")}, {"number": 4, "labels": lab("ready-for-agent")}]}
assert val("F5", {**base, "cache": c5, "blocked_seen": {1: T0 - 30 * HR, 2: T0 - 90 * HR}})[1] == "r"
assert val("F5", {**base, "cache": c5, "blocked_seen": {1: T0 - 3 * HR}}) == (180.0, "g")
assert val("F5", {**base, "cache": {"open": []}}) == (0.0, "g")
# #1833: a blocked issue behind an OPEN blocker is a chain, not stuck; one whose blockers are all closed (or that names none) counts
cb = {"open": [{"number": 1, "labels": lab("blocked"), "body": "Blocked by: #3"}, {"number": 3, "labels": lab("in-progress"), "body": ""},
               {"number": 5, "labels": lab("blocked"), "body": "x\nBlocked by: #99, #3"}, {"number": 6, "labels": lab("blocked"), "body": "Blocked by: #99"}]}
assert val("F5", {**base, "cache": cb, "blocked_seen": {1: T0 - 90 * HR, 5: T0 - 80 * HR, 6: T0 - 3 * HR}}) == (180.0, "g")   # 1 and 5 wait on open #3; only 6 counts
assert val("F5", {**base, "cache": cb, "blocked_seen": {6: T0 - 30 * HR}})[1] == "r"                                       # closed blocker = really stuck
assert H.state_counts(c5, ready=[4]) == {"ready": 1, "running": 1, "blocked": 1, "waiting-owner": 1, "review": 0}
assert val("S4", {**base, "cache": c5, "blocked_seen": {1: T0 - 7 * HR}})[1] == "y"
# #5078: an issue held on purpose is not stuck: a hold label, or a Due line still in the future (due.due_of)
def held(*labels_, body=""): return {"open": [{"number": 1, "labels": lab("blocked", *labels_), "body": body}]}
due = lambda t: "Due: " + __import__("time").strftime("%Y-%m-%d %H:%M", __import__("time").localtime(t))
old = {1: T0 - 90 * HR}
for hold in ("manual", "later", "parked-final", "owner-merge", "no-automerge"):
    for id in ("F5", "S4"):
        assert val(id, {**base, "cache": held(hold), "blocked_seen": old}) == (0.0, "g"), (id, hold)
for id in ("F5", "S4"):
    assert val(id, {**base, "cache": held(body="x\n" + due(T0 + 2 * DAY_S)), "blocked_seen": old}) == (0.0, "g"), (id, "future Due")
    assert val(id, {**base, "cache": held(body="x\n" + due(T0 - 2 * DAY_S)), "blocked_seen": old}) == (5400.0, "r"), (id, "passed Due counts")
mix = {"open": [{"number": 1, "labels": lab("blocked", "manual")}, {"number": 2, "labels": lab("blocked", "needs-orchestrator")},
                {"number": 3, "labels": lab("blocked"), "body": due(T0 + 2 * DAY_S)}]}
for id in ("F5", "S4"):
    for x, col in ((359, "g"), (360, "y"), (1439, "y"), (1440, "r")):
        assert val(id, {**base, "cache": mix, "blocked_seen": {1: T0 - 90 * HR, 2: T0 - x * M, 3: T0 - 90 * HR}}) == (float(x), col), (id, x)
# F6 review fix rate
def revs(p, f): return [ev(T0 - 3600 - i, i, "review_pass") for i in range(p)] + [ev(T0 - 3600 - 100 - i, 50 + i, "review_fix") for i in range(f)]
assert val("F6", {**base, "events": revs(8, 2)}) == (0.2, "g")
assert val("F6", {**base, "events": revs(6, 4)})[1] == "y" and val("F6", {**base, "events": revs(5, 5)})[1] == "r"
assert val("F6", {**base, "events": revs(3, 1)})[1] == "n"
def fx(i, n, **k): return ev(T0 - 600 - i, n, "review_fix", **k)
_noise = [fx(1, 90, bounce=True), fx(2, 91, bounce=True), fx(3, 92, cause="test"), fx(4, 50, head="a"), fx(5, 50, head="a")]
assert round(val("F6", {**base, "events": revs(8, 0) + _noise})[0], 4) == 0.1111, "#2026: bounces, tester FAILs and a repeated verdict of one head are no review FIX"
assert round(val("F6", {**base, "events": revs(8, 0) + [fx(1, 50, head="a"), fx(2, 50, head="b"), fx(3, 51, head="a")]})[0], 4) == 0.2727, "#2026: another head or issue is another review"
# F7 CI duration of the `tests` workflow on PRs: from the Actions runs in their real slim shape (health.SLIM), never the cached PR rollup
def prrun(dur_min, end=T0 - HR, name="tests"):
    r = {k: None for k in H.SLIM}
    r.update(name=name, head_branch="lane/1", event="pull_request", status="completed", conclusion="success", run_attempt=1,
             created_at=iso(end - dur_min * M - 30), run_started_at=iso(end - dur_min * M), updated_at=iso(end))
    return r
F7 = lambda dur, n=5, **k: {**base, "runs": [prrun(dur, **k) for _ in range(n)]}
assert val("F7", F7(12)) == (12.0, "y")
assert val("F7", F7(20))[1] == "r" and val("F7", F7(5))[1] == "g"
assert val("F7", F7(12, n=4))[1] == "n" and val("F7", base)[1] == "n"
assert val("F7", F7(30, name="kidname"))[1] == "n", "only the tests workflow"
assert val("F7", F7(12, end=T0 - 25 * HR))[1] == "n", "only the last 24 h"
assert val("F7", {**base, "cache": {"prs": [{"statusCheckRollup": [{"state": "SUCCESS", "conclusion": "SUCCESS"}]}] * 5}})[1] == "n", "the cached rollup is not read"
# F8 worker time per model
assert val("F8", {**base, "events": runs(5, 100, 5, model="opus") + runs(5, 20, 5, start0=T0 - 10 * HR, i0=200)})[1] == "r"
assert val("F8", {**base, "events": runs(5, 20, 5)})[1] == "g" and val("F8", {**base, "events": runs(3, 100, 5)})[1] == "n"
# Codex completions have no runner start. A previous Claude attempt is unrelated.
codex_done = [ev(T0 - i * M, i, "worker_done", lane="codex", harness="codex", model="codex-model")
              for i in range(5)]
old_starts = [ev(done["ts"] - 249951, done["issue"], "start", model="opus") for done in codex_done]
replay = {**base, "events": runs(5, 20, 5) + old_starts + codex_done}
next_rows, _ = H.collect(replay)
next_f8 = next(row for row in next_rows if row["id"] == "F8")
assert (next_f8["v"], next_f8["c"]) == (20.0, "g"), next_f8
assert val("F8", {**base, "events": old_starts + codex_done}) == (None, "n")
measured_codex = [{**done, "worker_elapsed_s": 30 * M} for done in codex_done]
assert val("F8", {**base, "events": runs(5, 20, 5) + old_starts + measured_codex}) == (30.0, "g")
assert val("F8", {**base, "events": measured_codex}) == (30.0, "g")
assert val("F8", {**base, "events": [{**done, "worker_elapsed_s": 100 * M} for done in measured_codex]}) == (100.0, "r")
assert val("F8", {**base, "events": measured_codex, "now": T0 + DAY_S}) == (None, "n")
# T1 merges per hour, judged only with >= 3 ready
mer = lambda n: [ev(T0 - 3600 * 5 + i * 60, i, "merged") for i in range(n)]
assert val("T1", {**base, "events": mer(12), "ready": [1, 2, 3]}) == (2.0, "g")
assert val("T1", {**base, "events": mer(3), "ready": [1, 2, 3]})[1] == "r"
assert val("T1", {**base, "events": mer(3), "ready": [1]})[1] == "g", "not judged without ready work"
# #5275: T1 is per merged PR (stats.merged_count), not per issue: one issue with two merged PRs in the window counts as two
two_prs = [ev(T0 - HR + i * 60, 900, "merged", pr=5000 + i) for i in range(2)]
assert val("T1", {**base, "events": mer(10) + two_prs, "ready": [1, 2, 3]}) == (2.0, "g"), "10 merges + two PRs of one issue = 12"
# T2 closed minus created, 3 days; never red
iss = lambda **k: {"number": 1, "labels": lab("P1"), **k}
c2 = {"open": [iss(createdAt=iso(T0 - HR)) for _ in range(5)], "closed": [iss(createdAt=iso(T0 - 20 * 86400), closedAt=iso(T0 - HR)) for _ in range(1)]}
assert val("T2", {**base, "cache": c2}) == (-4.0, "y")
assert val("T2", {**base, "cache": {"open": [iss(createdAt=iso(T0 - HR)) for _ in range(30)], "closed": []}})[1] == "y"
# T3 slope of open P0-P2 over 7 days
grow = {"open": [iss(createdAt=iso(T0 - 7 * 86400 + i * 3600 * 4)) for i in range(40)], "closed_covered_from": 0, "closed_history": []}   # 6 per day
assert val("T3", {**base, "cache": grow})[1] == "r"
flat = {"open": [iss(createdAt=iso(T0 - 20 * 86400)) for _ in range(10)], "closed_covered_from": 0, "closed_history": []}
assert val("T3", {**base, "cache": flat}) == (0.0, "g")
assert val("T3", {**base, "cache": {"open": [{"number": 1, "labels": lab("P3"), "createdAt": iso(T0 - 5 * 86400)}], "closed_covered_from": 0, "closed_history": []}}) == (0.0, "g"), "P3 is not counted"

# ---------- H3: QUALITY + OWNER + GAME ----------
def run(name="tests", branch="main", event="push", conc="success", end=T0 - HR, att=1, sha="a", status="completed", dur=600):
    return {"id": 1, "name": name, "head_branch": branch, "event": event, "status": status, "conclusion": conc, "run_attempt": att, "head_sha": sha,
            "created_at": iso(end - dur), "run_started_at": iso(end - dur), "updated_at": iso(end)}
prs = lambda f, ok: [run(event="pull_request", branch="b", conc="failure", sha=f"f{i}") for i in range(f)] + [run(event="pull_request", branch="b", sha=f"s{i}") for i in range(ok)]
assert val("Q2", {**base, "runs": prs(1, 9)}) == (0.1, "g") and val("Q2", {**base, "runs": prs(2, 8)})[1] == "y" and val("Q2", {**base, "runs": prs(4, 6)})[1] == "r"
assert val("Q2", {**base, "runs": prs(1, 3)})[1] == "n"
assert val("Q2", {**base, "runs": prs(5, 5) + [run(name="deploy", event="pull_request", conc="failure")]})[0] == 0.5, "only the tests workflow"
assert val("Q3", {**base, "runs": [run()]}) == (0.0, "g")
assert val("Q3", {**base, "runs": [run(conc="failure", end=T0 - 10 * M)]}) == (10.0, "y")
assert val("Q3", {**base, "runs": [run(conc="failure", end=T0 - 20 * M), run(end=T0 - 3 * HR)]})[1] == "r"
assert val("Q3", {**base, "runs": [run(conc="failure", end=T0 - 3 * HR), run(end=T0 - 10 * M)]}) == (0.0, "g"), "the newest main run decides"
assert val("Q3", base)[1] == "n"
cm = lambda *s: [{"ts": T0 - 86400, "subject": x} for x in s]
assert val("Q4", {**base, "main_commits": cm("a", "b")}) == (0.0, "g") and val("Q4", {**base, "main_commits": cm("Revert x")})[1] == "y" and val("Q4", {**base, "main_commits": cm("Revert x", "Revert \"y\"")})[1] == "r"
assert val("Q4", {**base, "main_commits": [{"ts": T0 - 9 * 86400, "subject": "Revert old"}]})[0] == 0.0, "older than 7 days"
assert val("Q5", {**base, "reopened": [T0 - HR]}) == (1.0, "g") and val("Q5", {**base, "reopened": [T0 - HR] * 5})[1] == "r" and val("Q5", {**base, "reopened": [T0 - 9 * 86400]})[0] == 0.0
assert val("Q6", {**base, "flaky": {}}) == (0.0, "g") and val("Q6", {**base, "flaky": {"a": T0 - HR, "b": T0 - HR}})[1] == "y" and val("Q6", {**base, "flaky": {x: T0 for x in "abc"}})[1] == "r"
assert val("Q6", {**base, "flaky": {"old": T0 - 9 * 86400}})[0] == 0.0
# Q7 canary: last 3 runs
ch = lambda *ok: [(T0 - (len(ok) - i) * 30 * M, o) for i, o in enumerate(ok)]
assert val("Q7", {**base, "canary_hist": ch(True, True, True)})[1] == "g"
assert val("Q7", {**base, "canary_hist": ch(True, False, True)})[1] == "y"
assert val("Q7", {**base, "canary_hist": ch(True, True, False)})[1] == "r"
import canary as _CA   # #3665/#4576: the age limit = the real cadence (config canary_minutes) + give-up time, not the hygiene flag's name
_flag_was, _gap_was = _CA.HF.on, _CA.GAP_MIN
_CA.HF.on = lambda name, *a, **k: False      # the hygiene flag is off in this test, whatever the live config says; the gap is set here, never read from config.toml
_CA.GAP_MIN = 1440
_lim_h = 1440 / 60 + _CA.GIVE_UP_H
assert H._canary_limit_h() == _lim_h == 27 == _CA.cadence_h() + _CA.GIVE_UP_H, H._canary_limit_h()
assert val("Q7", {**base, "canary_hist": [(T0 - 4 * HR, True)]})[1] == "g", "quiet 4 h, on schedule: not red (#3665)"
assert val("Q7", {**base, "canary_hist": [(T0 - 17 * HR, True)]})[1] == "g", "#4576: quiet 17 h at the 1440-minute config is on schedule"
assert val("Q7", {**base, "canary_hist": [(T0 - (_lim_h - 1) * HR, True)]})[1] == "g", "just inside the schedule"
assert val("Q7", {**base, "canary_hist": [(T0 - (_lim_h + 1) * HR, True)]})[1] == "r", "overdue: no OK run for cadence + give-up"
_CA.GAP_MIN = 360; assert H._canary_limit_h() == 9, "flag off: the limit follows the config gap"
assert val("Q7", {**base, "canary_hist": [(T0 - 17 * HR, True)]})[1] == "r", "same 17 h is overdue at a 6 h cadence"
_CA.HF.on = lambda name, *a, **k: True; assert H._canary_limit_h() == 27 == _CA.cadence_h() + _CA.GIVE_UP_H, "flag on: canary.py runs daily, so Q7 waits for the daily run (no false red at a 6 h config)"
assert val("Q7", {**base, "canary_hist": [(T0 - 17 * HR, True)]})[1] == "g", "flag on, 360 min gap: 17 h is still on the daily schedule"
_CA.HF.on, _CA.GAP_MIN = _flag_was, _gap_was
assert val("Q7", {**base, "canary_hist": [(T0 - 4 * HR, True), (T0 - HR, False)]})[1] == "r", "last run failed stays red"
assert val("Q7", {**base, "canary_hist": []})[1] == "n"
# Q8 deploy success: the `deploy` commit statuses in gh_cache `deploys` (#815), newest first; commits without a deploy status are skipped
def dep(*states, voice=None, repo="o/game"):
    cs = [{"oid": f"s{i}", "title": "t", "ctx": ({"deploy": {"state": st}} if st else {}) | ({"voice-missing": {"description": voice}} if voice and i == 0 else {})} for i, st in enumerate(states)]
    return {repo: cs}
assert H.deploy_states(dep("SUCCESS", None, "FAILURE")) == ["SUCCESS", "FAILURE"]
assert H.deploy_states({**dep("FAILURE", repo="o/infra"), **dep("SUCCESS")}, "o/game") == ["SUCCESS"], "the game repo's deploys"
Q8 = lambda *st: {**base, "deploy_states": H.deploy_states(dep(*st))}
assert val("Q8", Q8("SUCCESS", "SUCCESS")) == (0.0, "g") and val("Q8", Q8("success")) == (0.0, "g")
assert val("Q8", Q8("SUCCESS", None, "FAILURE")) == (1.0, "y"), "ok after a failed deploy"
assert val("Q8", Q8("FAILURE", "SUCCESS")) == (2.0, "r") and val("Q8", Q8("ERROR"))[1] == "r"
assert val("Q8", Q8(None, None))[1] == "n" and val("Q8", base)[1] == "n"
# O1 / O2
assert val("O1", {**base, "owner_open": [30 * M, 2 * HR]})[1] == "g"
assert val("O1", {**base, "owner_open": [30 * M] * 4})[1] == "y", "more than 3 open"
assert val("O1", {**base, "owner_open": [13 * HR]})[1] == "y" and val("O1", {**base, "owner_open": [37 * HR]})[1] == "r" and val("O1", {**base, "owner_open": []}) == (0.0, "g")
assert val("O2", {**base, "owner_answers": [HR] * 5})[1] == "g" and val("O2", {**base, "owner_answers": [9 * HR] * 5})[1] == "r" and val("O2", {**base, "owner_answers": [HR] * 2})[1] == "n"
# G1 live site up: last 3 probes
pb = lambda *ok: [{"t": T0 - (len(ok) - i) * 300, "ok": o} for i, o in enumerate(ok)]
assert val("G1", {**base, "probes": pb(True, True, True)})[1] == "g" and val("G1", {**base, "probes": pb(True, False, True)})[1] == "y" and val("G1", {**base, "probes": pb(False, False, False)})[1] == "r"
assert val("G1", {**base, "probes": pb(True, True)})[1] == "n"
# G2 deploy age: game commits on main after the sha that really went live (deploy status SUCCESS, else the newest green deploy run)
G2 = lambda *mins: {**base, "game_pending": [T0 - m * M for m in mins]}
assert val("G2", G2(20, 5)) == (20.0, "g") and val("G2", G2()) == (0.0, "g")
assert val("G2", G2(29.9))[1] == "g" and val("G2", G2(30))[1] == "y" and val("G2", G2(59.9))[1] == "y" and val("G2", G2(60))[1] == "r"
assert val("G2", base)[1] == "n" and val("G2", {**base, "game_pending": None})[1] == "n"
assert H.deployed_sha(dep("FAILURE", None, "SUCCESS", "SUCCESS"), []) == "s2", "the newest SUCCESS, not a failed one"
drun = lambda sha, conc="success", end=T0 - HR, branch="main": {"name": "deploy", "head_branch": branch, "head_sha": sha, "conclusion": conc, "status": "completed", "updated_at": iso(end)}
assert H.deployed_sha({}, [drun("a", end=T0 - 2 * HR), drun("b"), drun("c", conc="failure", end=T0 - 5 * M), drun("d", branch="x", end=T0)]) == "b", "fallback: the newest green deploy run on main"
assert H.deployed_sha({}, []) is None
gl = []
def fgit(a):
    gl.append(a)
    if a[0] == "rev-parse": return "" if "zz" in a[-1] else "abc\n"
    return f"\0commit:{T0 - 40 * 60}\0\noren2/core.html\0\0commit:{T0 - 70 * 60}\0\noren2/arcade.js\0"
has_deploy_helper = (H.HERE.parent.parent / "oren2" / "ci" / "deploy_ci.py").is_file()  # game-tree-optional: CI also runs without the game tree
assert H.undeployed(fgit, "s2", ["oren2/"]) == ([T0 - 40 * 60, T0 - 70 * 60] if has_deploy_helper else None), gl
assert H.undeployed(lambda args: "abc" if args[0] == "rev-parse" else
                    f"\0commit:{T0 - 61 * 60}\0\noren2/tests/a.test.js\0oren2/docs/manual.md\0",
                    "s2", ["oren2/"]) == ([] if has_deploy_helper else None)
assert H.undeployed(fgit, "zz", ["g1/"]) is None, "a sha not in the local history = unknown (grey), not 0"
assert H._game_paths() and all(x.endswith("/") for x in H._game_paths()), "the game paths come from projects.toml"
# G3 audio coverage from the voice-missing status line the deploy workflow already posts
assert H.parse_voice_missing("voice missing: 0 of 700 sentences") == 100.0
assert H.parse_voice_missing("voice missing: 14 of 700 sentences (first 20)") == 98.0
assert H.parse_voice_missing("garbage") is None
assert H.voice_line(dep(None, "SUCCESS", voice="3 of 300 kid sentences")) == "3 of 300 kid sentences" and H.voice_line(dep("SUCCESS")) is None
assert val("G3", {**base, "audio_pct": 100.0})[1] == "g" and val("G3", {**base, "audio_pct": 98.0})[1] == "y" and val("G3", {**base, "audio_pct": 97.9})[1] == "r" and val("G3", base)[1] == "n"

# external reads: Actions runs, once per 10 min, only with the budget guard; site probe
calls = []
def fake_gh(path): calls.append(path); return json.dumps({"workflow_runs": [run(), run(conc="failure", att=2, sha="z")] * 3})
st = {}
a = H.fetch_runs(st, T0, "o/r", fake_gh, lambda r: (True, "")); assert len(calls) == 1 and a and "o/r" in calls[0]
H.fetch_runs(st, T0 + 5 * M, "o/r", fake_gh, lambda r: (True, "")); assert len(calls) == 1, "one call per 10 min"
H.fetch_runs(st, T0 + 11 * M, "o/r", fake_gh, lambda r: (True, "")); assert len(calls) == 2
lowb = []
st2 = {}; out = H.fetch_runs(st2, T0, "o/r", fake_gh, lambda r: lowb.append(r) or (False, "budget under 40%")); assert len(calls) == 2 and out == [] and lowb == ["health"], "no call when the budget is low"
assert "budget" in st2["runs_skip"]
st3 = {}; assert H.fetch_runs(st3, T0, "o/r", lambda p: (_ for _ in ()).throw(OSError("net")), lambda r: (True, "")) == [], "a failing read is no data, not a crash"
# #2027: Q2 needs ALL PR runs of the last 24 h: the read pages past the newest 100 and stops at the first run older than 25 h
paged = []
def page_gh(path):
    paged.append(path); n = int(path.split("&page=")[1])
    if n > 3: return json.dumps({"workflow_runs": []})
    return json.dumps({"workflow_runs": [{**run(name="tests", event="pull_request", conc="failure" if n == 2 and i < 40 else "success", end=T0 - n * HR - i), "id": n * 1000 + i} for i in range(100)]})
st5 = {}; got = H.fetch_runs(st5, T0, "o/r", page_gh, lambda r: (True, ""))
assert len(paged) == 4 and "page=2" in paged[1], "pages until a short page"
assert len(got) == 300, "no 150-run cap: every run of the window is kept"
assert val("Q2", {**base, "runs": got}) == (0.1333, "g"), "the rate counts every PR run of the window, not the newest 100"
old_gh_calls = []
def old_gh(path):
    old_gh_calls.append(path); n = int(path.split("&page=")[1])
    return json.dumps({"workflow_runs": [run(name="tests", event="pull_request", end=T0 - (30 if n == 1 else 40) * HR)] * 100})
st6 = {}; H.fetch_runs(st6, T0, "o/r", old_gh, lambda r: (True, "")); assert len(old_gh_calls) == 1, "stops at the first page older than 25 h"
st4 = {}; assert H.flaky_update(st4, [run(att=2, sha="x"), run(att=1, sha="y"), run(att=2, sha="w", conc="failure")], T0) == {"x": T0}
# #2160: a flaky commit record holds the failed job + step of attempt 1 (no play data), kept in step with the 7-day window, read from the jobs API once per commit
jobs1 = {"jobs": [{"name": "shard (2)", "conclusion": "failure", "steps": [{"name": "Checkout", "conclusion": "success"}, {"name": "Run suites", "conclusion": "failure"}]},
                  {"name": "tools", "conclusion": "success", "steps": []}, {"name": "tests", "conclusion": "failure", "steps": [{"name": "gate", "conclusion": "failure"}]}]}
jcalls = []
def fake_jobs(path): jcalls.append(path); return json.dumps(jobs1)
ok_ = lambda r: (True, "")
rx = dict(run(att=2, sha="x"), id=77)
st6 = {}; H.flaky_update(st6, [rx], T0, gh=fake_jobs, repo="o/r", allow=ok_)
assert st6["flaky_why"] == {"x": {"job": "shard (2)", "step": "Run suites"}} and jcalls == ["repos/o/r/actions/runs/77/attempts/1/jobs?per_page=100"], (st6, jcalls)
H.flaky_update(st6, [rx], T0 + 60, gh=fake_jobs, repo="o/r", allow=ok_); assert len(jcalls) == 1, "one lookup per commit"
st7 = {"flaky": {"x": T0}}; H.flaky_update(st7, [rx], T0 + 60, gh=fake_jobs, repo="o/r", allow=ok_); assert st7["flaky_why"]["x"]["job"] == "shard (2)", "a commit already counted gets its cause too"
st8 = {}; H.flaky_update(st8, [rx], T0, gh=lambda p: json.dumps({"jobs": [jobs1["jobs"][2]]}), repo="o/r", allow=ok_)
assert st8["flaky_why"]["x"] == {"job": "tests", "step": "gate"}, "only the gate job failed: the gate is named"
# #2160: a commit whose first attempt had no failed job and no job over its time limit is not flaky (green re-run, or cancelled by a newer request)
def gh_of(jobs, notes=()):
    seen = []
    def gh(path):
        seen.append(path)
        return json.dumps([{"message": m} for m in notes]) if "/annotations" in path else json.dumps({"jobs": jobs})
    return gh, seen
green = [{"id": 1, "name": "tools", "conclusion": "success"}, {"id": 2, "name": "tests", "conclusion": "success"}]
newer = [{"id": 3, "name": "changes", "conclusion": "cancelled", "steps": []}, {"id": 4, "name": "tests", "conclusion": "failure", "steps": [{"name": "gate", "conclusion": "failure"}]}]
slow = [{"id": 5, "name": "changes", "conclusion": "cancelled", "steps": [{"name": "Checkout", "conclusion": "cancelled"}]}, newer[1]]
for jobs, notes, why in ((green, (), "a green re-run"), (newer, ("Canceling since a higher priority waiting request for tests exists",), "cancelled by a newer request")):
    g, seen = gh_of(jobs, notes); s9 = {}
    assert H.flaky_update(s9, [rx], T0, gh=g, repo="o/r", allow=ok_) == {} and not s9["flaky_why"], (why, s9)
    n9 = len(seen); assert H.flaky_update(s9, [rx], T0 + 60, gh=g, repo="o/r", allow=ok_) == {} and len(seen) == n9, (why, "not counted again, not read again")
    assert val("Q6", {**base, "flaky": s9["flaky"]}) == (0.0, "g"), why
g, seen = gh_of(slow, ("The job has exceeded the maximum execution time of 3m0s",)); s9 = {}
assert H.flaky_update(s9, [rx], T0, gh=g, repo="o/r", allow=ok_) == {"x": T0} and s9["flaky_why"]["x"] == {"job": "changes", "step": "Checkout"}, ("a job over its time limit counts", s9)
assert "repos/o/r/check-runs/5/annotations" in seen, seen
s9 = {}; g, _ = gh_of(slow)
def no_notes(p):
    if "/annotations" in p: raise OSError("net")
    return g(p)
assert H.flaky_update(s9, [rx], T0, gh=no_notes, repo="o/r", allow=ok_) == {"x": T0} and not s9["flaky_why"], "a failed annotations read keeps the count"
g, _ = gh_of(newer)
assert H.flaky_update(s9, [rx], T0 + 60, gh=g, repo="o/r", allow=ok_) == {}, "... and the next tick reads it again"
# another run of the same commit that did fail keeps the commit counted
ry = dict(rx, id=78); s9 = {}
def two(p): return json.dumps({"jobs": green}) if "/runs/77/" in p else json.dumps(jobs1)
assert H.flaky_update(s9, [rx, ry], T0, gh=two, repo="o/r", allow=ok_) == {"x": T0} and s9["flaky_why"]["x"]["job"] == "shard (2)", s9
g, _ = gh_of(green); s9 = {"flaky": {"x": T0}}
assert H.flaky_update(s9, [rx], T0, gh=g, repo="o/r", allow=ok_) == {}, "a commit counted before the rule drops when its run is read"
st10 = {}; assert H.flaky_update(st10, [rx], T0, gh=lambda p: (_ for _ in ()).throw(OSError("net")), repo="o/r", allow=ok_) == {"x": T0} and not st10.get("flaky_why"), "a failing read keeps the count, retries next tick"
# a failed or skipped lookup is retried after the run left the recent list
def down(p): raise OSError("net")
for skip in ({"gh": down, "allow": ok_}, {"gh": fake_jobs, "allow": lambda r: (False, "low")}):
    g, seen = gh_of(green); s13 = {}; H.flaky_update(s13, [rx], T0, repo="o/r", **skip)
    s13 = json.loads(json.dumps(s13))      # through the state file
    assert H.flaky_update(s13, [], T0 + 60, gh=g, repo="o/r", allow=ok_) == {} and seen and not s13["flaky_todo"], s13
s13 = {}; H.flaky_update(s13, [rx], T0, gh=down, repo="o/r", allow=ok_)
assert H.flaky_update(s13, [], T0 + 60, gh=fake_jobs, repo="o/r", allow=ok_) == {"x": T0} and s13["flaky_why"]["x"]["job"] == "shard (2)" and not s13["flaky_todo"], s13
# another run of the commit that is still unread keeps it counted
def half(p):
    if "/runs/78/" in p: raise OSError("net")
    return json.dumps({"jobs": green})
s13 = {}; assert H.flaky_update(s13, [rx, ry], T0, gh=half, repo="o/r", allow=ok_) == {"x": T0} and s13["flaky_todo"] == {"78": "x"}, s13
n_ = len(jcalls); st11 = {}; H.flaky_update(st11, [rx], T0, gh=fake_jobs, repo="o/r", allow=lambda r: (False, "low")); assert not st11.get("flaky_why") and len(jcalls) == n_, "no lookup on a low budget"
st12 = {"flaky": {"x": T0 - 8 * 86400}, "flaky_why": {"x": {"job": "a", "step": "b"}, "gone": {"job": "c", "step": "d"}}}
H.flaky_update(st12, [], T0); assert st12["flaky_why"] == {}, "old causes dropped with their commit"
assert H.flaky_text({"flaky": {"x": T0, "y": T0}, "flaky_why": {"x": {"job": "shard (2)", "step": "Run suites"}, "y": {"job": "shard (2)", "step": "Run suites"}}}) == "Q6 flaky causes: 2x shard (2) / Run suites"
assert H.flaky_text({"flaky": {"x": T0}}) == "Q6 flaky causes: 1 commit, cause not recorded", H.flaky_text({"flaky": {"x": T0}})
assert H.flaky_text({}) == ""
pr_ = H.probe_site(st5 := {}, T0, "http://x/", lambda u: 200); assert pr_ and st5["probes"][-1]["ok"]
H.probe_site(st5, T0 + 60, "http://x/", lambda u: 200); assert len(st5["probes"]) == 1, "one probe per 5 min"
H.probe_site(st5, T0 + 301, "http://x/", lambda u: (_ for _ in ()).throw(OSError("down")) if u == "http://x/" else 200); assert st5["probes"][-1]["ok"] is False
# G1 (#4766): one transient blip (timeout / reset) must not count as a down site: the probe retries once at once
_calls = []
def _blip(u):
    _calls.append(u)
    if len(_calls) == 1: raise OSError("timed out")
    return 200
st6 = {}; H.probe_site(st6, T0, "http://x/", _blip); assert st6["probes"][-1]["ok"] is True and len(_calls) == 2, "retry once after a failure"
st7 = {}; H.probe_site(st7, T0, "http://x/", lambda u: 503); assert st7["probes"][-1]["ok"] is False, "a real outage still fails"
# G1 (#4766, 2nd red): the probing PC's own network down (after sleep, wifi drop) is not a site outage: when the site fails AND the
# control host (another provider) gives no answer at all, the probe is not counted; a control answer (any status) = network up, the failure counts
st8 = {}; H.probe_site(st8, T0, "http://x/", lambda u: (_ for _ in ()).throw(OSError("no network"))); assert not st8.get("probes"), "local network down: not counted"
assert not st8.get("site_hist") and st8["probe_at"] == T0, "nothing recorded; the next probe waits its 5 min"
st9 = {}; H.probe_site(st9, T0, "http://x/", lambda u: 503 if u == H.CONTROL_URL else (_ for _ in ()).throw(OSError("x"))); assert st9["probes"][-1]["ok"] is False, "control answered: site down counts"
# G1 (#4766, 3rd path): the real _http (urllib) RAISES HTTPError on a 4xx/5xx answer; a control host answering 403/503 is still an answer
# (network up), so the site failure must count, not be dropped as "PC offline"
import urllib.error
def _real_shape(u):
    if u == H.CONTROL_URL: raise urllib.error.HTTPError(u, 403, "rate limited", {}, None)
    raise urllib.error.HTTPError(u, 503, "down", {}, None)
st10 = {}; H.probe_site(st10, T0, "http://x/", _real_shape); assert st10.get("probes") and st10["probes"][-1]["ok"] is False, "control 403 (HTTPError) = network up: site down counts"
for i in range(5): H.probe_site(st5, T0 + 700 + i * 301, "http://x/", lambda u: 503)
assert len(st5["probes"]) == 3 and not any(p["ok"] for p in st5["probes"]), "only the last 3 kept; 503 is down"

# ---------- H4: CAPACITY + STUCK + INFRA ----------
# C1: the colour is the #1067 IDLE decision READ from usage_alarms.json; busy/allowed is only the shown value (no second computation)
cb = lambda busy, ua, allowed=5: {**base, "lanes_allowed": allowed, "lanes_busy": busy, "ready": [1, 2, 3, 4, 5, 6], "usage_alarms": ua, "sust": {}}
assert val("C1", cb(5, {"active": [], "state": {}})) == (1.0, "g")
assert val("C1", cb(1, {"active": [], "state": {}})) == (0.2, "g"), "low use alone is not red: IDLE has not fired"
assert val("C1", cb(1, {"active": [], "state": {"idle_since": T0 - 5 * M}})) == (0.2, "y"), "the IDLE clock runs = yellow"
assert val("C1", cb(1, {"active": ["IDLE"], "state": {"idle_since": T0 - 30 * M}})) == (0.2, "r"), "IDLE active = red"
assert val("C1", cb(4, {"active": ["IDLE", "UNDERUSE"]}))[1] == "r", "a free lane: the decision wins over the shown value"
# #3574 (2nd red, shown 1.0): the stored decision is older than the live count (usage_alarm_tick runs in a tail group); IDLE needs a free lane, so full lanes are never red/yellow
assert val("C1", cb(5, {"active": ["IDLE"], "state": {"idle_since": T0 - 30 * M}})) == (1.0, "g"), "lanes full now = the old IDLE decision has ended"
assert val("C1", cb(6, {"active": [], "state": {"idle_since": T0 - 5 * M}})) == (1.2, "g"), "over the cap is not idle either"
assert val("C1", cb(1, None)) == (0.2, "n") and val("C1", cb(None, None, allowed=None)) == (None, "n"), "no decision file = grey"
assert val("C1", cb(None, {"active": ["IDLE"]}, allowed=None)) == (0.0, "r")
assert "total_lanes" not in __import__("inspect").getsource(H.c1), "C1 never recomputes IDLE"
assert val("C2", {**base, "idle_ticks": [T0 - i * 300 for i in range(10)]}) == (50.0, "g") and val("C2", {**base, "idle_ticks": [T0 - i * 300 for i in range(30)]})[1] == "y"
assert val("C2", {**base, "idle_ticks": [T0 - i * 300 for i in range(40)] + [T0 - 2 * 86400]})[0] == 200.0, "only the last 24 h"
assert val("C3", {**base, "lock_min": 2}) == (2.0, "g") and val("C3", {**base, "lock_min": 12})[1] == "r" and val("C3", base) == (0.0, "g")
import runner as R0
class FR:                                                              # the real FileLock / pid_alive; records which lock is read
    names = []
    REPO = "o/r"
    @staticmethod
    def FileLock(name): FR.names.append(name); return R0.FileLock(name)
    pid_alive = staticmethod(R0.pid_alive)
R0.RUNS.mkdir(parents=True, exist_ok=True)
(R0.RUNS / "pass.lock").write_text(f"{os.getpid()}\npass\n{T0 - 12 * M}", encoding="utf-8")
(R0.RUNS / "integrate.lock").write_text(f"{os.getpid()}\nmerge\n{T0 - 2 * M}", encoding="utf-8")
cl = H.snapshot(T0, tempfile.mkdtemp(prefix="hlock-"), {}, cache={}, gh=lambda p: "{}", http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "", conf={}, R=FR)
assert FR.names == ["pass"] and cl["lock_min"] == 12.0 and val("C3", cl) == (12.0, "r"), (FR.names, cl.get("lock_min"))
(R0.RUNS / "pass.lock").write_text(f"{os.getpid()}\npass\n{T0 - 3 * M}", encoding="utf-8")
assert val("C3", H.snapshot(T0, tempfile.mkdtemp(prefix="hlock-"), {}, cache={}, gh=lambda p: "{}", allow=lambda r: (True, ""), git=lambda a: "", conf={}, R=FR)) == (3.0, "g")
(R0.RUNS / "pass.lock").unlink(); (R0.RUNS / "integrate.lock").unlink()
assert val("C3", H.snapshot(T0, tempfile.mkdtemp(prefix="hlock-"), {}, cache={}, gh=lambda p: "{}", allow=lambda r: (True, ""), git=lambda a: "", conf={}, R=FR)) == (0.0, "g"), "no lock = 0"
# #3120: the verdict on the C3 alerts stands next to the metric, with the limits it keeps
_src = Path(H.__file__).read_text(encoding="utf-8"); _note = _src[:_src.index('@metric("C3"')].rsplit("\n\n", 1)[-1]
assert "# #3120 verdict" in _note and "runner_spent.START_CHECK_S" in _note, "C3 must record the #3120 verdict"
assert H.SPECS["C3"]["th"] == (3, 10) and H.SPECS["C3"]["incl"] is True, "#3120: C3 limits unchanged"
assert val("C4", {**base, "budget_level": "normal", "crit_ticks": []}) == (0.0, "g")
assert val("C4", {**base, "budget_level": "slow", "crit_ticks": []})[1] == "y"
assert val("C4", {**base, "budget_level": "critical", "crit_ticks": [T0 - i * 300 for i in range(2)]})[1] == "y"
assert val("C4", {**base, "budget_level": "critical", "crit_ticks": [T0 - i * 300 for i in range(4)]}) == (20.0, "r")
al = lambda *a: {**base, "usage_alarms": {"active": list(a)}, "sust": {}}
assert val("C5", al())[1] == "g" and val("C5", al("UNDERUSE"))[1] == "y" and val("C5", al("BEHIND", "IDLE"))[1] == "y" and val("C5", al("OVERUSE"))[1] == "r"
assert val("C5", al("IDLE"))[1] == "g", "IDLE belongs to C1: no second alarm"
s5 = al("STALE"); assert val("C5", s5)[1] == "y"; s5["now"] = T0 + 61 * M; assert val("C5", s5)[1] == "r"
assert val("C5", base)[1] == "n"
wk = lambda **k: {"now": T0, "events": mer(10), "hist": [{"at": T0 - 24 * HR + i * 3600, "week": 10 + i * k.get("rate", 1.0)} for i in range(25)], "baseline": k.get("baseline", {})}
assert val("C6", wk())[1] == "g", "no baseline yet: shown only"
assert val("C6", {**wk(), "baseline": {"C6": 2.4}})[1] == "g"            # 24 pts / 10 merges = 2.4 = baseline
assert val("C6", {**wk(rate=1.6), "baseline": {"C6": 2.4}})[1] == "r" and val("C6", {**wk(rate=1.3), "baseline": {"C6": 2.4}})[1] == "y"
assert val("C6", {**wk(), "events": mer(3), "baseline": {"C6": 2.4}})[1] == "n"
# #3557: C6 is per merged PR, not per issue: a long task (one issue, many PRs) counted once made the same usage look dearer per merge
own = [ev(T0 - 5 * HR + i * 60, 900, "merged", pr=5000 + i, by="hand") for i in range(8)]      # one owner task, 8 PRs
assert val("C6", {**wk(), "events": mer(8) + own, "baseline": {"C6": 1.2}}) == (1.5, "g"), "24 points over 8 + 8 PRs"
twice = own + [ev(T0 - 5 * HR + 90, 900, "merged", pr=5000, by="auto")]                        # the watchdog and the runner both recorded PR 5000
assert val("C6", {**wk(), "events": mer(8) + twice, "baseline": {"C6": 1.2}}) == (1.5, "g"), "one PR recorded twice is one merge"
old = [ev(T0 - 5 * HR + 300, 900, "merged")] + own                                             # an old runner line has no PR number: it is one of these PRs
assert val("C6", {**wk(), "events": mer(8) + old, "baseline": {"C6": 1.2}}) == (1.5, "g"), "a line without a PR number is not a 17th merge"
# S1 silent cloud runs (minutes since the last comment/commit of an in-progress issue)
sc = lambda quiet: {"open": [{"number": 7, "labels": lab("in-progress"), "comments": [{"createdAt": iso(T0 - quiet * M), "body": "x"}]}], "prs": []}
assert val("S1", {**base, "cache": sc(10)})[1] == "g" and val("S1", {**base, "cache": sc(30)})[1] == "y" and val("S1", {**base, "cache": sc(50)})[1] == "r"
assert val("S1", {**base, "cache": {"open": [{"number": 7, "labels": lab("in-progress", "manual"), "comments": []}], "prs": []}}) == (0.0, "g")
prc = {"open": [{"number": 7, "labels": lab("in-progress"), "comments": [{"createdAt": iso(T0 - 90 * M), "body": "x"}]}],
       "prs": [{"number": 70, "headRefName": "lane/7", "state": "OPEN", "commits": [{"committedDate": iso(T0 - 5 * M)}]}]}
assert val("S1", {**base, "cache": prc})[1] == "g", "a commit on the lane branch is a sign of life"
# S2 oldest PR not held for the owner
pp = lambda age, *l, draft=False: {"number": 1, "state": "OPEN", "isDraft": draft, "createdAt": iso(T0 - age * M), "labels": lab(*l)}
assert val("S2", {**base, "cache": {"prs": [pp(30)]}}) == (30.0, "g") and val("S2", {**base, "cache": {"prs": [pp(300)]}})[1] == "y" and val("S2", {**base, "cache": {"prs": [pp(800)]}})[1] == "r"
assert val("S2", {**base, "cache": {"prs": [pp(800, "owner-merge"), pp(800, "no-automerge"), pp(800, draft=True), {**pp(800), "state": "MERGED"}]}}) == (0.0, "g")
# #4407: a PR whose LINKED ISSUE carries owner-merge (PR only `blocked`) waits for the owner: S2 and S3 skip it
lk = {"number": 9, "state": "OPEN", "createdAt": iso(T0 - 800 * M), "headRefName": "lane/3", "labels": lab("blocked"), "mergeable": "CONFLICTING"}
lkc = {"open": [{"number": 3, "labels": lab("owner-merge")}], "prs": [lk]}
assert val("S2", {**base, "cache": lkc}) == (0.0, "g") and val("S3", {**base, "cache": lkc, "dirty_seen": {9: T0 - 90 * M}}) == (0.0, "g"), "owner label only on the issue"
lkn = {"open": [{"number": 3, "labels": lab("P1")}], "prs": [lk]}
assert val("S2", {**base, "cache": lkn})[1] == "r" and val("S3", {**base, "cache": lkn, "dirty_seen": {9: T0 - 90 * M}})[1] == "r", "no owner label anywhere: still counted"
# #5028: a PR whose issue is STACKED (#3047) on a still-open blocker whose PR waits for the owner waits for the owner too: S2 skips it
sk = {"number": 9, "state": "OPEN", "createdAt": iso(T0 - 800 * M), "headRefName": "lane/31", "labels": []}
(Path(os.environ["RUNNER_RUNS"]) / "31").mkdir(parents=True, exist_ok=True)
(Path(os.environ["RUNNER_RUNS"]) / "31" / "stacked_on").write_text(json.dumps({"30": {"pr": 8, "sha": "abc"}}), encoding="utf-8")
assert val("S2", {**base, "cache": {"open": [{"number": 31, "labels": lab("blocked")}, {"number": 30, "labels": lab("P2")}], "prs": [sk]}}) == (0.0, "g"), "stacked on an open owner-held blocker"
assert val("S2", {**base, "cache": {"open": [{"number": 31, "labels": lab("blocked")}], "prs": [sk]}})[1] == "r", "blocker closed (merged): the stacked PR counts again"
# #5191: two steps. PR of task 33 has no stack record of its own; it names (Refs) task 32, which is stacked on 30 (owner-held): the merge guard refuses it, so it waits for the owner
(Path(os.environ["RUNNER_RUNS"]) / "32").mkdir(parents=True, exist_ok=True)
(Path(os.environ["RUNNER_RUNS"]) / "32" / "stacked_on").write_text(json.dumps({"30": {"pr": 8, "sha": "abc"}}), encoding="utf-8")
top = {"number": 10, "state": "OPEN", "createdAt": iso(T0 - 800 * M), "headRefName": "lane/33", "labels": [], "body": "Refs o/r#32\n\nFixes o/r#33", "commits": [{"committedDate": iso(T0 - 100 * M)}]}
two = {"open": [{"number": 33, "labels": lab("in-progress"), "createdAt": iso(T0 - 900 * M)}, {"number": 32, "labels": lab("blocked")}, {"number": 30, "labels": lab("P2")}], "prs": [top]}
assert val("S2", {**base, "cache": two}) == (0.0, "g"), "#5191: stack chain of two steps ends at an owner-held PR"
assert val("S2", {**base, "cache": {**two, "open": two["open"][:2]}})[1] == "r", "#5191: chain end closed: counted again"
done = {"number": 8, "state": "MERGED", "mergedAt": iso(T0 - 5 * M), "headRefName": "lane/30"}
assert val("S2", {**base, "cache": {**two, "prs": [top, done]}})[1] == "r", "#5191: the bottom PR merged (its issue stays open, a rolling list): nothing is held any more"
# #5191: three steps. PR of 34 names 33, whose PR names 32, which is stacked on 30: followed through the open PRs
third = {**top, 'number': 11, 'headRefName': 'lane/34', 'body': 'Refs o/r#33\n\nFixes o/r#34'}
three = {'open': [{'number': 34, 'labels': lab('in-progress'), 'createdAt': iso(T0 - 900 * M)}, {'number': 33, 'labels': lab('blocked')}, *two['open'][1:]], 'prs': [third, top]}
assert val('S2', {**base, 'cache': three}) == (0.0, 'g'), '#5191: stack chain of three steps ends at an owner-held PR'
assert val('S1', {**base, 'cache': three}) == (0.0, 'g'), '#5191: only waiting on a chain of three steps'
assert val('S2', {**base, 'cache': {**three, 'prs': [third, {**top, 'state': 'CLOSED'}]}})[1] == 'r', '#5191: the middle PR is closed: the chain is broken, counted again'
# #5191: S1 skips a task that only waits on such a chain; one that still has work (draft, conflict, red check) or no chain is counted
assert val("S1", {**base, "cache": two}) == (0.0, "g"), "#5191: only waiting on the chain"
for more in ({"isDraft": True}, {"mergeable": "CONFLICTING"}, {"statusCheckRollup": [{"conclusion": "FAILURE"}]}, {"body": "Fixes o/r#33"}):
    assert val("S1", {**base, "cache": {**two, "prs": [{**top, **more}]}})[1] == "r", f"#5191: still counted: {more}"
# #5425: a PR rebuilt from main is released by the merge guard for exactly this PR head: it no longer waits for the owner. A chain is released by the PR that names the record
def rec5425(n, free): (Path(os.environ["RUNNER_RUNS"]) / str(n) / "stacked_on").write_text(json.dumps({"30": {"pr": 8, "sha": "abc", **({"free": free} if free else {})}}), encoding="utf-8")
one5425 = {"open": [{"number": 31, "labels": lab("blocked")}, {"number": 30, "labels": lab("P2")}], "prs": [{**sk, "headRefOid": "c" * 40}]}
for free, want in ({"9": "c" * 40}, "r"), ({"9": "d" * 40}, "g"), ({"7": "c" * 40}, "g"), (None, "g"):
    rec5425(31, free); assert val("S2", {**base, "cache": one5425})[1] == want, f"#5425: release {free}"
chain5425 = {**two, "prs": [{**top, "headRefOid": "c" * 40}]}
rec5425(32, {"10": "c" * 40}); assert val("S2", {**base, "cache": chain5425})[1] == "r", "#5425: the PR that names task 32 is released from its record"
rec5425(32, {"12": "c" * 40}); assert val("S2", {**base, "cache": chain5425}) == (0.0, "g"), "#5425: another PR's release does not count"
rec5425(31, None); rec5425(32, None)
# S3 conflicting PRs, minutes since first seen
dirty = {"prs": [{"number": 5, "state": "OPEN", "mergeable": "CONFLICTING"}]}
assert val("S3", {**base, "cache": dirty, "dirty_seen": {5: T0 - 10 * M}}) == (10.0, "y") and val("S3", {**base, "cache": dirty, "dirty_seen": {5: T0 - 40 * M}})[1] == "r"
assert val("S3", {**base, "cache": {"prs": [{"number": 5, "state": "OPEN", "mergeable": "MERGEABLE"}]}}) == (0.0, "g")
assert val("S3", {**base, "cache": dirty, "dirty_seen": {5: T0}}) == (0.0, "y"), "a conflict seen this tick is yellow, not green"
# I1-I5
assert val("I1", {**base, "beat_age": {"watchdog": 60.0}}) == (1.0, "g") and val("I1", {**base, "beat_age": {"watchdog": 400.0}})[1] == "r" and val("I1", base)[1] == "n"
assert val("I2", {**base, "pass_age_min": 40, "ready": [1], "rate_limited": False})[1] == "r" and val("I2", {**base, "pass_age_min": 10, "ready": [1], "rate_limited": False})[1] == "g"
assert val("I2", {**base, "pass_age_min": 40, "ready": [], "rate_limited": False})[1] == "g" and val("I2", {**base, "pass_age_min": 40, "ready": [1], "rate_limited": True})[1] == "g", "judged only with ready work and no rate-limit skip"
assert val("I3", {**base, "control_alive": 4, "control_expected": 4, "ctx_tokens": {"orchestrator": 100000}, "ctx_limit": 150000}) [1] == "g"
assert val("I3", {**base, "control_alive": 3, "control_expected": 4})[1] == "r"
assert val("I3", {**base, "control_alive": 4, "control_expected": 4, "ctx_tokens": {"inbox": 140000}, "ctx_limit": 150000})[1] == "y"
assert val("I3", {**base, "control_alive": 4, "control_expected": 4, "ctx_tokens": {"inbox": 160000}, "ctx_limit": 150000})[1] == "r"
pc = lambda ram, cpu: {**base, "pc": {"ram_free": 100 - ram, "cpu": cpu}, "sust": {}}
assert val("I4", pc(50, 20))[1] == "g" and val("I4", pc(80, 20))[1] == "y" and val("I4", pc(50, 90))[1] == "y"
p4 = pc(92, 20); assert val("I4", p4)[1] == "y"; p4["now"] = T0 + 11 * M; assert val("I4", p4)[1] == "y", "#4678: 11 min of high load is still yellow"
p4["now"] = T0 + 59 * M; assert val("I4", p4)[1] == "y", "#4678: 59 min hold is yellow"
p4["now"] = T0 + 60 * M; assert val("I4", p4)[1] == "r", "#4678: red only after 60 min"
p4["now"] = T0 + 61 * M; p4["pc"] = {"ram_free": 50, "cpu": 20}; assert val("I4", p4)[1] == "g" and "I4" not in p4["sust"], "#4678: a drop below the limit resets the clock"
assert val("I4", base)[1] == "n"
assert val("I5", {**base, "beat_age": {"health": 120.0}})[1] == "g" and val("I5", {**base, "beat_age": {"health": 1000.0}})[1] == "r"

# ---------- H2-H4 boundaries: one table per metric, through the real collector (just below the line, on it, every band, grey) ----------
def table(id, build, cases, grey, bands=True):
    """cases = [(x, colour)]: build(x) -> ctx; grey = ctxs that must give 'n' (no data is grey, never red)."""
    bad = [(x, c, val(id, build(x))) for x, c in cases if val(id, build(x))[1] != c] + [("grey", g, val(id, g)) for g in grey if val(id, g)[1] != "n"]
    assert not bad, f"{id}: {bad}"
    assert not bands or {c for _, c in cases} >= {"g", "y"}, f"{id}: every band"
table("F2", lambda x: {**base, "events": runs(5, x, 5)}, [(44, "g"), (45, "y"), (89, "y"), (90, "r")], [base, {**base, "events": runs(4, 50, 5)}])
table("F3", lambda x: {**base, "events": runs(5, 10, x)}, [(39, "g"), (40, "y"), (89, "y"), (90, "r")], [base, {**base, "events": runs(4, 10, 50)}])
table("F4", lambda x: {**base, "events": runs(5, 100, x - 100)}, [(179, "g"), (180, "y"), (359, "y"), (360, "r")], [base, {**base, "events": runs(4, 100, 100)}])
blk = {"open": [{"number": 1, "labels": lab("blocked")}]}
# #1730: a stale closed issue among recent results cannot prove coverage.
short = {"open": grow["open"], "closed": [
    iss(createdAt=iso(T0 - 9 * 86400), closedAt=iso(T0 - 8 * 86400)),
    iss(createdAt=iso(T0 - 9 * 86400), closedAt=iso(T0 - 2 * 86400)),
], "closed_total": 400}
assert val("T3", {**base, "cache": short})[0] is None, "old outlier with holes: unknown"
assert val("T3", {**base, "cache": {**grow, "closed_covered_from": T0 - 6 * 86400}})[0] is None
assert val("T3", {**base, "cache": {**grow, "closed_covered_from": T0 - 7 * 86400}})[1] == "r"


for id in ("F5", "S4"):
    table(id, lambda x: {**base, "cache": blk, "blocked_seen": {1: T0 - x * M}}, [(359, "g"), (360, "y"), (1439, "y"), (1440, "r")], [base, {**base, "cache": None}])
table("F7", lambda x: F7(x), [(9, "g"), (10, "y"), (17, "y"), (18, "r")], [base, F7(12, n=4)])
table("F8", lambda x: {**base, "events": runs(5, x, 5)}, [(44, "g"), (45, "y"), (89, "y"), (90, "r")], [base, {**base, "events": runs(4, 50, 5)}])
table("T2", lambda x: {**base, "cache": {"open": [iss(createdAt=iso(T0 - HR))] * x, "closed": []}}, [(3, "g"), (4, "y"), (9, "y"), (10, "y")], [base])
def slope(x):
    """open P0-P2 that change by exactly x per day over the 7 days (x < 0: one closed per day)"""
    if x >= 0: return {"open": [iss(createdAt=iso(T0 - (7 - k) * DAY_)) for k in range(1, 8) for _ in range(x)] + [iss(createdAt=iso(T0 - 20 * DAY_))], "closed_covered_from": 0, "closed_history": []}
    return {"open": [iss(createdAt=iso(T0 - 20 * DAY_))], "closed_covered_from": 0, "closed_history": [iss(createdAt=iso(T0 - 20 * DAY_), closedAt=iso(T0 - (7 - k) * DAY_)) for k in range(1, 8) for _ in range(-x)]}
DAY_ = 86400
table("T3", lambda x: {**base, "cache": slope(x)}, [(-1, "g"), (0, "g"), (1, "y"), (5, "y"), (6, "r")], [base])
burst = {"open": [iss(createdAt=iso(T0 - 20 * DAY_))] + [iss(createdAt=iso(T0 - 2 * DAY_ + 100)) for _ in range(120)], "closed_covered_from": 0, "closed_history": []}   # #1730: ONE day of 120 filings, nothing else
assert val("T3", {**base, "cache": burst}) == (0.0, "g"), "a one-day burst of filings is not a trend (the largest daily jump is left out)"
two = {"open": [iss(createdAt=iso(T0 - 20 * DAY_))] + [iss(createdAt=iso(T0 - d * DAY_ + 100)) for d in (5, 2) for _ in range(120)], "closed_covered_from": 0, "closed_history": []}   # #1730: TWO burst days (10 and 12 Dec), nothing else
assert val("T3", {**base, "cache": two}) == (0.0, "g"), "two burst days are not a trend either (the middle daily change decides)"
assert val("T3", {**base, "cache": slope(20)})[1] == "r", "a steady rise is still red"
assert val("T3", {**base, "cache": slope(5)})[0] == 5.0 and val("T3", {**base, "cache": slope(-1)})[0] == -1.0
table("Q2", lambda x: {**base, "runs": prs(x, 20 - x)}, [(3, "g"), (4, "y"), (6, "y"), (7, "r")], [base, {**base, "runs": prs(1, 3)}])
table("Q3", lambda x: {**base, "runs": [run(conc="failure" if x else "success", end=T0 - x * M)]}, [(0, "g"), (1, "y"), (15, "y"), (16, "r")], [base, {**base, "runs": [run(event="pull_request")]}])
table("Q6", lambda x: {**base, "flaky": {f"s{i}": T0 - HR for i in range(x)}}, [(0, "g"), (1, "y"), (2, "y"), (3, "r")], [base])
table("O1", lambda x: {**base, "owner_open": [x]}, [(12 * HR - 60, "g"), (12 * HR, "y"), (36 * HR - 60, "y"), (36 * HR, "r")], [base])
table("O2", lambda x: {**base, "owner_answers": [x] * 5}, [(2 * HR - 60, "g"), (2 * HR, "y"), (8 * HR - 60, "y"), (8 * HR, "r")], [base, {**base, "owner_answers": [HR] * 4}])
table("C2", lambda x: {**base, "idle_ticks": [T0 - i * 300 for i in range(x)]}, [(12, "g"), (13, "y"), (36, "y"), (37, "r")], [base])
table("C4", lambda x: {**base, "budget_level": x[0], "crit_ticks": [T0 - i * 300 for i in range(x[1])]},
      [(("normal", 0), "g"), (("normal", 1), "y"), (("slow", 0), "y"), (("critical", 2), "y"), (("critical", 3), "r")], [base])
st5 = lambda x: {**base, "usage_alarms": {"active": ["STALE"]}, "sust": {"C5:STALE": T0 - x * M}}
table("C5", st5, [(0, "y"), (59, "y"), (60, "r")], [base], bands=False)     # STALE: red after 60 min
table("C5", lambda x: {**base, "usage_alarms": {"active": x}, "sust": {}}, [([], "g"), (["IDLE", "STOPPED"], "g"), (["BEHIND"], "y"), (["PLAN CHANGED"], "y"), (["OVERUSE"], "r")], [base])
c6 = lambda x: {"now": T0, "events": mer(12), "hist": [{"at": T0 - 24 * HR + i * 3600, "week": 10 + i * x} for i in range(25)], "baseline": {"C6": 2.0}}   # v = 2 * x
table("C6", c6, [(1.0, "g"), (1.25, "g"), (1.3, "y"), (1.5, "y"), (1.6, "r")], [base, {**c6(1.0), "events": mer(4)}, {**c6(1.0), "hist": []}])
table("S1", lambda x: {**base, "cache": sc(x)}, [(19, "g"), (20, "y"), (44, "y"), (45, "r")], [base, {**base, "cache": None}])
table("S2", lambda x: {**base, "cache": {"prs": [pp(x)]}}, [(239, "g"), (240, "y"), (719, "y"), (720, "r")], [base, {**base, "cache": None}])
table("S3", lambda x: {**base, "cache": dirty if x is not None else {"prs": []}, "dirty_seen": {5: T0 - (x or 0) * M}}, [(None, "g"), (0, "y"), (29, "y"), (30, "r")], [base, {**base, "cache": None}])
table("I2", lambda x: {**base, "pass_age_min": x, "ready": [1], "rate_limited": False}, [(14, "g"), (15, "y"), (29, "y"), (30, "r")], [base])
i3 = lambda x: {**base, "control_alive": 4, "control_expected": 4, "ctx_tokens": {"inbox": x * 1000}, "ctx_limit": 1000}
table("I3", i3, [(0.79, "g"), (0.8, "y"), (0.99, "y"), (1.0, "r")], [base, {**base, "control_expected": 4}, {**base, "control_alive": 4, "control_expected": 0}])
i4 = lambda x: {**base, "pc": {"ram_free": 100 - x[0], "cpu": x[1]}, "sust": {"I4": T0 - x[2] * M} if x[2] is not None else {}}
table("I4", i4, [((74, 0, None), "g"), ((75, 0, None), "y"), ((89, 0, None), "y"), ((90, 0, None), "y"), ((90, 0, 10), "y"), ((90, 0, 59.9), "y"), ((90, 0, 60), "r"),
                 ((0, 79, None), "g"), ((0, 80, None), "y"), ((0, 94, None), "y"), ((0, 95, 60), "r")], [base, {**base, "pc": {}}])
# no control_health file / no roles = grey (not "0 alive" red)
assert "control_alive" not in H.snapshot(T0, tempfile.mkdtemp(prefix="hci-"), {}, cache={}, gh=lambda p: "{}", allow=lambda r: (True, ""), git=lambda a: "", conf={})

# collectors never alarm, push or write to GitHub: they only return numbers (the existing alarms stay the only ones)
src = Path(H.__file__).read_text(encoding="utf-8")
for bad in ("owner_push", "alarm(", "notes.add", "hc send", "gh issue", "gh pr", "merge("):
    assert bad not in src, f"health.py must not contain {bad!r}: H1-H4 only measure"

# ---------- H1: tick end to end on a fake runs dir; the step is wired into the watchdog ----------
runs_d = Path(tempfile.mkdtemp(prefix="hrun-"))
(runs_d / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in runs(6, 20, 10, start0=T0 - 5 * HR)), encoding="utf-8")
(runs_d / "watchdog.beat").write_text(str(T0 - 30), encoding="utf-8")
snap = lambda now, runs_, st, **k: {**base, "now": now, "events": H.stats.read_events(Path(runs_) / "stats.jsonl"), "beat_age": {"watchdog": 30.0}}
out = H.tick(T0, runs=runs_d, snap=snap)
assert out and {r["id"] for r in out} >= {"F2", "I1"} and (runs_d / "health" / "metrics.jsonl").exists() and (runs_d / "health" / "health.beat").exists()
assert (runs_d / "health" / "state.json").exists() and json.loads((runs_d / "health" / "state.json").read_text())["metrics"]["F2"]["c"] in "gyrn"
assert H.tick(T0 + 60, runs=runs_d, snap=snap) is None, "one tick per 5 min"
assert H.tick(T0 + 301, runs=runs_d, snap=snap)
rows1 = len(H.read_rows(runs_d / "health" / "metrics.jsonl"))
bad_snap = lambda *a, **k: 1 / 0
assert H.tick(T0 + 700, runs=runs_d, snap=bad_snap) is None and len(H.read_rows(runs_d / "health" / "metrics.jsonl")) == rows1
assert int((runs_d / "health" / "health.beat").read_text()) == T0 + 301, "the beat is written only at the END of a successful tick"
txt = H.text(runs_d)
assert "F2" in txt and "overall" in txt.lower(), txt
wd = Path(__file__).with_name("watchdog.py").read_text(encoding="utf-8")
assert re.search(r"def health_tick\(", wd) and '("health_tick", health_tick)' in wd, "health_tick is one step of watchdog.tick()"
# the first tick backfills the rollup from stats.jsonl
assert (runs_d / "health" / "rollup.jsonl").exists() and any(x["id"] == "F2" for x in H.read_rows(runs_d / "health" / "rollup.jsonl"))
# the real snapshot on a fake runs dir: every source part is isolated; no source = grey, never a crash
sd = Path(tempfile.mkdtemp(prefix="hsnap-"))
cache_ = {"deploys": {H._game_repo() or "o/game": [{"oid": "head", "ctx": {}}, {"oid": "dep1", "ctx": {"deploy": {"state": "SUCCESS"}, "voice-missing": {"description": "7 of 700 kid sentences have no recording yet"}}}]},
          "open": [{"number": 9, "body": "## Acceptance\n- x", "labels": lab("ready-for-agent", "pack", "P2"), "createdAt": iso(T0 - HR), "comments": []},
                   {"number": 8, "labels": lab("in-progress"), "createdAt": iso(T0 - HR), "comments": [{"createdAt": iso(T0 - 5 * M), "body": "x"}]}], "closed": [], "prs": []}
(sd / "watchdog.beat").write_text(str(T0 - 20), encoding="utf-8"); (sd / "pass_start.json").write_text(json.dumps({"ts": T0 - 600}), encoding="utf-8")
(sd / "usage_alarms.json").write_text(json.dumps({"active": ["UNDERUSE"]}), encoding="utf-8")
(sd / "pc.json").write_text(json.dumps({"ram_free": 60.0, "cpu": 20.0}), encoding="utf-8")
gh_calls = []
def gh_(path):
    gh_calls.append(path)
    return json.dumps({"workflow_runs": [run()]})
trk = {}
cx = H.snapshot(T0, sd, trk, cache=cache_, gh=gh_, http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "dep1\n" if a[0] == "rev-parse" else
    (f"\0commit:{T0 - 100}\0\noren2/core.html\0\0commit:{T0 - 200}\0\noren2/arcade.js\0"
     if "--name-only" in a else f"{T0 - 100}\tfix\n{T0 - 200}\tRevert x\n"), conf={"health_site_url": "http://site/"})
assert cx["ready"] == [9] and cx["beat_age"]["watchdog"] == 20 and cx["pass_age_min"] == 10 and cx["usage_alarms"]["active"] == ["UNDERUSE"], {k: cx.get(k) for k in ("ready", "beat_age", "_errors")}
assert cx["audio_pct"] == 99.0 and cx["main_commits"] and len(cx["runs"]) == 1 and len(gh_calls) == 1 and "status" not in gh_calls[0], gh_calls
assert cx["deploy_states"] == ["SUCCESS"] and cx["game_pending"] == ([T0 - 100, T0 - 200] if has_deploy_helper else None), cx.get("_errors")
assert len(cx["probes"]) == 1 and cx["ready_seen"] == {9: T0}
rows_, errs_ = H.collect(cx)
assert {r["id"]: r["c"] for r in rows_}["I1"] == "g" and {r["id"]: r["c"] for r in rows_}["Q4"] == "y" and {r["id"]: r["c"] for r in rows_}["C5"] == "y"
# a second snapshot a minute later: no second read of runs or the status (10 min / 1 h limits), no second probe (5 min)
H.snapshot(T0 + 60, sd, trk, cache=cache_, gh=gh_, http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "", conf={"health_site_url": "http://site/"})
assert len(gh_calls) == 1, gh_calls
# #1808: a pass started 40 min ago whose run-pass window was seen live 1 min ago (watchdog.mark_pass_live -> live_at) is alive: I2 stays green
# with ready work; the same old start with no live_at still fires red
def i2_of(ps):
    d = Path(tempfile.mkdtemp(prefix="hi2-")); (d / "pass_start.json").write_text(json.dumps(ps), encoding="utf-8")
    c = H.snapshot(T0, d, {}, cache=cache_, gh=lambda p: json.dumps({"workflow_runs": []}), http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "", conf={})
    assert c["ready"] == [9], c.get("_errors")
    return c["pass_age_min"], {r["id"]: r["c"] for r in H.collect(c)[0]}["I2"]
age, col = i2_of({"ts": T0 - 40 * M, "live_at": T0 - M})
assert age == 1 and col == "g", ("#1808: a live pass window must not fire I2", age, col)
age, col = i2_of({"ts": T0 - 40 * M})
assert age == 40 and col == "r", ("#1808: an old start never seen live still fires I2", age, col)
# nothing on disk at all: the snapshot still returns a ctx and the parts that failed are listed
cx0 = H.snapshot(T0, tempfile.mkdtemp(prefix="hnone-"), {}, cache={}, gh=lambda p: 1 / 0, http=lambda u: 500, allow=lambda r: (True, ""), git=lambda a: "")
assert cx0["now"] == T0 and H.collect(cx0)[0]
# config [health] thresholds are read
assert H.load_cfg({"health": {"F1": [10, 20]}}) == {"F1": [10, 20]}
# #1730: the real config.toml tunes T3 (burst of P0-P2 filings); the override loads
assert "T3" in H.load_cfg(), "T3 override in config.toml"
print("test_health ok")

# #1865: Q5 ignores issues the system reopens on purpose (rolling canary, health filer); a real reopen still counts
_st = json.loads('{"seen_closed": {"1": 1, "2": 2, "3": 3}, "reopened": [99999, -604801]}')
_ctx = H.track(_st, {"cache": {"open": [{"number": 1, "title": "Canary: rolling end-to-end flow check (#330, #538)", "labels": []},
                                          {"number": 2, "title": "Health: F2 start to PR", "labels": []},
                                          {"number": 3, "title": "Fix the thing", "labels": []}], "closed": []}}, 100000)
assert _st["reopened"] == [{"ts": 99999, "issue": None}, {"ts": 100000, "issue": 3}], _st
assert not _st["seen_closed"], _st
_saved = json.loads(json.dumps(_st))
assert val("Q5", {**base, "now": 100000, **H.track(_saved, {"cache": {"open": []}}, 100000)})[0] == 2
print("test_health #1865 ok")

# #2028 / #4213: the runner's own reopens (finish_issue, logkey_check, game-health filer) are told apart by the `reopen` marker they write in stats.jsonl
# (stats.mark_reopen), never by labels. trends.py and main_red.py reopen their own titled issues. Any other closed-then-open issue counts, whatever its labels.
_L = lambda *a: [{"name": x} for x in a]
_mk = lambda n, ts: {"ts": ts, "issue": n, "event": "reopen"}
def _reopened(closed, open_, events, t0=200000, t1=200100):
    st = {}
    H.track(st, {"cache": {"open": [], "closed": [{"number": n, "title": t, "labels": _L(*l)} for n, t, l in closed]}}, t0)
    return H.track(st, {"events": events, "cache": {"open": [{"number": n, "title": t, "labels": _L(*l)} for n, t, l in open_], "closed": []}}, t1)["reopened"]
# closed at merge while the runner still works on it, reopened by finish_issue: the marker drops it
assert _reopened([(5, "A", ["in-progress"])], [(5, "A", [])], [_mk(5, 200050)]) == []
# a stale cache: health first saw it closed just after the runner's reopen
assert _reopened([(5, "A", [])], [(5, "A", ["ready-for-agent"])], [_mk(5, 199900)]) == []
# a real reopen counts even with a flow label (kept at close, or added by triage before the tick) or closed while in-progress
for _l in ("ready-for-agent", "blocked", "needs-triage", "needs-orchestrator", "in-progress", "ready-for-human"):
    assert len(_reopened([(6, "B", [_l])], [(6, "B", [_l])], [])) == 1, _l
# a marker of another issue, or of an earlier reopen (long before this close), hides nothing
assert len(_reopened([(6, "B", [])], [(6, "B", [])], [_mk(7, 200050), _mk(6, 100000)])) == 1
# by-design titled reopens
for _t in ("Repeated runner failure: x", "Main red for 30+ minutes"):
    assert _reopened([(8, _t, [])], [(8, _t, [])], []) == []
# stats.mark_reopen writes the line health reads
_md = tempfile.mkdtemp(prefix="mark-"); H.stats.mark_reopen(9, _md); _ev = H.stats.read_events(os.path.join(_md, "stats.jsonl"))
assert [(e["issue"], e["event"]) for e in _ev] == [(9, "reopen")] and _ev[0]["ts"] > 0, _ev
print("test_health #2028/#4213 ok")

# ---------- #3658: a frozen GitHub cache copy is grey, never a number ----------
class _R3658:
    REPO = "o/r"
    def total_lanes(self): return 2
    def gate(self, issues): return issues, []
    def ready_issues(self, issues): return [i for i in issues if "ready-for-agent" in i["labels"]]
    def run(self, a): return 1, ""
    off_lane = None; CANARY_SLOT = 0
_ip = {"number": 7, "labels": _L("in-progress"), "comments": [{"createdAt": iso(T0 - 3600)}]}      # last sign of life an hour before the freeze
_rd = {"number": 8, "labels": _L("ready-for-agent"), "comments": []}
_mk = lambda ts: {"ts": ts, "open": [_ip, _rd], "prs": [], "closed": [], "deploys": {}}
_snap = lambda now, ca, st: H.snapshot(now, tempfile.mkdtemp(prefix="h3658-"), st, cache=ca, gh=lambda p: "{}", http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "", conf={}, R=_R3658())
_gv = lambda ctx, id: val(id, ctx)
# stale (older than 15 min) = grey for S1-S4 and every other cache metric; the old copy is not read
_stale = _snap(T0, _mk(T0 - 16 * M), {})
assert _stale.get("cache_stale") and _stale["cache"] is None
_rows, _ = H.collect(_stale)
for _r in _rows:
    if _r["id"] in H.CACHE_IDS: assert (_r["v"], _r["c"]) == (None, "n"), _r
    if _r["id"] == "F5": assert "x" not in _r
assert {"S1", "S2", "S3", "S4"} <= set(H.CACHE_IDS)
# fresh = unchanged: S1 measures the hour of silence
_fresh = _snap(T0, _mk(T0 - 14 * M), {})
assert not _fresh.get("cache_stale") and val("S1", _fresh)[0] >= 59, val("S1", _fresh)
assert [r for r in H.collect(_fresh)[0] if r["id"] == "S1"][0]["c"] == "r"       # a real silence through a fresh copy is still red
# trackers neither updated nor reset by a stale tick
_trk = {}; _snap(T0, _mk(T0 - 1 * M), _trk); _cut = lambda t: json.dumps({k: v for k, v in t.items() if k != "runs_at"}, sort_keys=True)      # runs_at = the Actions-runs timer, not fed by the cache
_before = _cut(_trk)
_snap(T0 + 20 * M, _mk(T0 - 1 * M), _trk)
assert _cut(_trk) == _before, "stale tick must not touch trackers"
# frozen-cache replay: the copy freezes at T0, the clock runs on; no S1 number reaches rollup.jsonl, so no drift
_d = Path(tempfile.mkdtemp(prefix="h3658r-")); _frozen = _mk(T0)
H.hdir(_d); (_d / "health" / "rollup.jsonl").write_text("")      # no first-run backfill: only live ticks are judged
for _k in range(0, 7):
    _now = T0 + 2 * HR + _k * 5 * M * 3       # 2 h to 3.5 h after the freeze
    H.tick(_now, runs=_d, snap=lambda n, r, st, **kw: _snap(n, _frozen, st))
H.tick(T0 + 5 * HR, runs=_d, snap=lambda n, r, st, **kw: _snap(n, _frozen, st))
_rl = H.read_rows(_d / "health" / "rollup.jsonl")
assert not [r for r in _rl if r["id"] in H.CACHE_IDS], ("grey ticks add nothing to the rollup", [r for r in _rl if r["id"] in H.CACHE_IDS][:3])
print("test_health #3658 ok")

# ---------- #6573: a real tick (snapshot, state.json and stats.jsonl; only GitHub, the site and git are fake) ----------
def rtick(d, now, events=(), closed=(), gh=lambda p: "{}", age=0):
    """One real tick at `now`, `events` appended to stats.jsonl first, `closed` = [(number, close time)] in the GitHub cache copy, `age` = its age."""
    with open(d / "stats.jsonl", "a", encoding="utf-8") as f: f.writelines(json.dumps(e) + "\n" for e in events)
    ca = {"ts": now - age, "open": [], "prs": [], "deploys": {}, "closed": [{"number": n, "title": "t", "labels": [], "closedAt": iso(t)} for n, t in closed]}
    rows = H.tick(now, runs=d, cache=ca, gh=gh, http=lambda u: 200, allow=ok_, git=lambda a: "", conf={}, R=_R3658())
    assert rows is not None, H.load_state(d / "health").get("error")
    return {r["id"]: r["v"] for r in rows}
rdir = lambda: Path(tempfile.mkdtemp(prefix="h6573-"))
IDS = range(400, 405); each = lambda t, event, **k: [ev(t, n, event, **k) for n in IDS]; shut = lambda t: [(n, t) for n in IDS]

# Q6: the causes line comes out of a state saved by a tick, in the health text and in the night report
_d = rdir(); _run = dict(run(att=2, sha="x"), id=77)
rtick(_d, T0, gh=lambda p: json.dumps(jobs1 if "/jobs" in p else {"workflow_runs": [_run]}))
assert H.flaky_line_now(_d) == "Q6 flaky causes: 1x shard (2) / Run suites", H.load_state(_d / "health")
assert "Q6 flaky causes: 1x shard (2) / Run suites" in H.text(_d, conf={}).splitlines()

# F3 / F4: closed without a merge, reopened days later: the time counts from the second start (30 min to the PR, 50 more to the merge)
D0 = T0 - 5 * DAY_S; S2 = T0 - 2 * HR
second = each(S2, "start") + each(S2 + 30 * M, "worker_done") + each(S2 + 80 * M, "merged")
for first in (each(D0, "start") + each(D0 + 20 * M, "worker_done"), each(D0, "start")):      # with a PR before the close, and with none
    _d = rdir(); rtick(_d, D0 + 2 * HR, first, shut(D0 + HR))      # seen closed; no `ended` event, no run attached
    v = rtick(_d, T0, second)
    assert (v["F2"], v["F3"], v["F4"]) == (30.0, 50.0, 80.0), v
    # closed again by the merge: the second close does not hide the first one
    v = rtick(_d, T0 + 10 * M, (), shut(S2 + 80 * M)); assert (v["F3"], v["F4"]) == (50.0, 80.0), v
    # a stale GitHub copy forgets no close
    v = rtick(_d, T0 + 20 * M, age=16 * M); assert v["F3"] == 50.0, v
# the ready time seen before the close is no wait of the new cycle
_d = rdir(); rtick(_d, D0 + 2 * HR, each(D0, "start"), shut(D0 + HR))
_s = H.load_state(_d / "health"); _s["track"]["ready_free_seen"] = {str(n): T0 - 60 * HR for n in IDS}      # inside the 3 days it is kept
(_d / "health" / "state.json").write_text(json.dumps(_s), encoding="utf-8")
rtick(_d, T0 - 20 * HR, (), shut(T0 - 30 * HR)); v = rtick(_d, T0, second); assert v["F4"] == 80.0, v

# a task that stayed open keeps its first start
_d = rdir(); rtick(_d, D0 + 2 * HR, each(D0, "start") + each(D0 + 20 * M, "worker_done"))
v = rtick(_d, T0, second); assert (v["F3"], v["F4"]) == ((T0 - 40 * M - D0) / 60 - 20, (T0 - 40 * M - D0) / 60), v
# a task closed by its merge, the `merged` line written after the close: one cycle, its merge counted (also with a resume before the close)
_d = rdir(); a = T0 - 3 * HR
rtick(_d, T0 - HR, each(a, "start") + each(a + 30 * M, "worker_done") + each(a + 60 * M, "start") + each(a + 60 * M, "worker_done", via="none"), shut(a + 90 * M))
v = rtick(_d, T0, each(a + 95 * M, "merged"), shut(a + 90 * M)); assert (v["F2"], v["F3"], v["F4"]) == (30.0, 65.0, 95.0), v
print("test_health #6573 ok")

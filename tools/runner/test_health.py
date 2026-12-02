"""#1222 System health build 1 (H1-H4 of docs/design/1068-system-health.md): core store + the collectors. Fake clock, fake events, fake gh / HTTP.
Run: python3 tools/runner/test_health.py"""
import json, os, re, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health as H

T0 = 1_800_000_000; M = 60; HR = 3600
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
assert cols("C1", .8, .79, .5, .49) == ["g", "y", "y", "r"]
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
assert val("F4", {**base, "events": runs(5, 200, 200)})[1] == "r"      # 400 min >= 6 h
# F5 / S4: oldest blocked issue without ready-for-human; the per-state counts ride along
lab = lambda *n: [{"name": x} for x in n]
c5 = {"open": [{"number": 1, "labels": lab("blocked")}, {"number": 2, "labels": lab("blocked", "ready-for-human")}, {"number": 3, "labels": lab("in-progress")}, {"number": 4, "labels": lab("ready-for-agent")}]}
assert val("F5", {**base, "cache": c5, "blocked_seen": {1: T0 - 30 * HR, 2: T0 - 90 * HR}})[1] == "r"
assert val("F5", {**base, "cache": c5, "blocked_seen": {1: T0 - 3 * HR}}) == (180.0, "g")
assert val("F5", {**base, "cache": {"open": []}}) == (0.0, "g")
assert H.state_counts(c5, ready=[4]) == {"ready": 1, "running": 1, "blocked": 1, "waiting-owner": 1, "review": 0}
assert val("S4", {**base, "cache": c5, "blocked_seen": {1: T0 - 7 * HR}})[1] == "y"
# F6 review fix rate
def revs(p, f): return [ev(T0 - 3600 - i, i, "review_pass") for i in range(p)] + [ev(T0 - 3600 - 100 - i, 50 + i, "review_fix") for i in range(f)]
assert val("F6", {**base, "events": revs(8, 2)}) == (0.2, "g")
assert val("F6", {**base, "events": revs(6, 4)})[1] == "y" and val("F6", {**base, "events": revs(5, 5)})[1] == "r"
assert val("F6", {**base, "events": revs(3, 1)})[1] == "n"
assert val("Q1", {**base, "events": revs(8, 2)}) == (0.8, "g"), "Q1 = 1 - F6, shown only"
# F7 CI duration of the `tests` check on PRs
def pr(dur_min, end=T0 - HR): return {"number": 1, "statusCheckRollup": [{"name": "tests", "startedAt": iso(end - dur_min * M), "completedAt": iso(end), "conclusion": "SUCCESS"},
                                                                      {"name": "kidname", "startedAt": iso(end - 1), "completedAt": iso(end)}]}
assert val("F7", {**base, "cache": {"prs": [pr(12) for _ in range(5)]}}) == (12.0, "y")
assert val("F7", {**base, "cache": {"prs": [pr(20) for _ in range(5)]}})[1] == "r" and val("F7", {**base, "cache": {"prs": [pr(5) for _ in range(5)]}})[1] == "g"
assert val("F7", {**base, "cache": {"prs": [pr(12) for _ in range(4)]}})[1] == "n"
# F8 worker time per model
assert val("F8", {**base, "events": runs(5, 100, 5, model="opus") + runs(5, 20, 5, start0=T0 - 10 * HR, i0=200)})[1] == "r"
assert val("F8", {**base, "events": runs(5, 20, 5)})[1] == "g" and val("F8", {**base, "events": runs(3, 100, 5)})[1] == "n"
# T1 merges per hour, judged only with >= 3 ready
mer = lambda n: [ev(T0 - 3600 * 5 + i * 60, i, "merged") for i in range(n)]
assert val("T1", {**base, "events": mer(12), "ready": [1, 2, 3]}) == (2.0, "g")
assert val("T1", {**base, "events": mer(3), "ready": [1, 2, 3]})[1] == "r"
assert val("T1", {**base, "events": mer(3), "ready": [1]})[1] == "g", "not judged without ready work"
# T2 closed minus created, 3 days; never red
iss = lambda **k: {"number": 1, "labels": lab("P1"), **k}
c2 = {"open": [iss(createdAt=iso(T0 - HR)) for _ in range(5)], "closed": [iss(createdAt=iso(T0 - 20 * 86400), closedAt=iso(T0 - HR)) for _ in range(1)]}
assert val("T2", {**base, "cache": c2}) == (-4.0, "y")
assert val("T2", {**base, "cache": {"open": [iss(createdAt=iso(T0 - HR)) for _ in range(30)], "closed": []}})[1] == "y"
# T3 slope of open P0-P2 over 7 days
grow = {"open": [iss(createdAt=iso(T0 - 7 * 86400 + i * 3600 * 4)) for i in range(40)], "closed": []}   # 6 per day
assert val("T3", {**base, "cache": grow})[1] == "r"
flat = {"open": [iss(createdAt=iso(T0 - 20 * 86400)) for _ in range(10)], "closed": []}
assert val("T3", {**base, "cache": flat}) == (0.0, "g")
assert val("T3", {**base, "cache": {"open": [{"number": 1, "labels": lab("P3"), "createdAt": iso(T0 - 5 * 86400)}], "closed": []}}) == (0.0, "g"), "P3 is not counted"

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
assert val("Q7", {**base, "canary_hist": [(T0 - 4 * HR, True)]})[1] == "r", "no canary for 3 h"
assert val("Q7", {**base, "canary_hist": []})[1] == "n"
# Q8 deploy success (stats `deploy` events)
dp = lambda *ok: [ev(T0 - (len(ok) - i) * 10 * M, 1, "deploy", ok=o) for i, o in enumerate(ok)]
assert val("Q8", {**base, "events": dp(True)})[1] == "g" and val("Q8", {**base, "events": dp(False, True)})[1] == "y" and val("Q8", {**base, "events": dp(True, False)})[1] == "r"
assert val("Q8", base)[1] == "n"
# O1 / O2
assert val("O1", {**base, "owner_open": [30 * M, 2 * HR]})[1] == "g"
assert val("O1", {**base, "owner_open": [30 * M] * 4})[1] == "y", "more than 3 open"
assert val("O1", {**base, "owner_open": [13 * HR]})[1] == "y" and val("O1", {**base, "owner_open": [37 * HR]})[1] == "r" and val("O1", {**base, "owner_open": []}) == (0.0, "g")
assert val("O2", {**base, "owner_answers": [HR] * 5})[1] == "g" and val("O2", {**base, "owner_answers": [9 * HR] * 5})[1] == "r" and val("O2", {**base, "owner_answers": [HR] * 2})[1] == "n"
# G1 live site up: last 3 probes
pb = lambda *ok: [{"t": T0 - (len(ok) - i) * 300, "ok": o} for i, o in enumerate(ok)]
assert val("G1", {**base, "probes": pb(True, True, True)})[1] == "g" and val("G1", {**base, "probes": pb(True, False, True)})[1] == "y" and val("G1", {**base, "probes": pb(False, False, False)})[1] == "r"
assert val("G1", {**base, "probes": pb(True, True)})[1] == "n"
# G2 deploy age: oldest game commit on main newer than the last `deployed` event
gc = lambda *t: [{"ts": x, "subject": "g"} for x in t]
assert val("G2", {**base, "game_commits": gc(T0 - 20 * M), "events": [ev(T0 - 40 * M, 0, "deployed")]}) == (20.0, "g")
assert val("G2", {**base, "game_commits": gc(T0 - 90 * M), "events": [ev(T0 - 100 * M, 0, "deployed")]})[1] == "r"
assert val("G2", {**base, "game_commits": gc(T0 - 90 * M), "events": [ev(T0 - 10 * M, 0, "deployed")]}) == (0.0, "g")
# G3 audio coverage from the voice-missing status line the deploy workflow already posts
assert H.parse_voice_missing("voice missing: 0 of 700 sentences") == 100.0
assert H.parse_voice_missing("voice missing: 14 of 700 sentences (first 20)") == 98.0
assert H.parse_voice_missing("garbage") is None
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
st4 = {}; assert H.flaky_update(st4, [run(att=2, sha="x"), run(att=1, sha="y"), run(att=2, sha="w", conc="failure")], T0) == {"x": T0}
pr_ = H.probe_site(st5 := {}, T0, "http://x/", lambda u: 200); assert pr_ and st5["probes"][-1]["ok"]
H.probe_site(st5, T0 + 60, "http://x/", lambda u: 200); assert len(st5["probes"]) == 1, "one probe per 5 min"
H.probe_site(st5, T0 + 301, "http://x/", lambda u: (_ for _ in ()).throw(OSError("down"))); assert st5["probes"][-1]["ok"] is False
for i in range(5): H.probe_site(st5, T0 + 700 + i * 301, "http://x/", lambda u: 503)
assert len(st5["probes"]) == 3 and not any(p["ok"] for p in st5["probes"]), "only the last 3 kept; 503 is down"

# ---------- H4: CAPACITY + STUCK + INFRA ----------
cb = {**base, "lanes_allowed": 5, "lanes_busy": 5, "ready": [1, 2, 3, 4, 5, 6], "sust": {}}
assert val("C1", cb) == (1.0, "g")
low = {**cb, "lanes_busy": 1}
assert val("C1", low)[1] == "y" and low["sust"], "below 0.5 is yellow until it lasts 20 min"
low["now"] = T0 + 21 * M; assert val("C1", low)[1] == "r"
assert val("C1", {**cb, "ready": [1], "lanes_busy": 0})[1] == "g", "no queue = not judged"
assert val("C1", {**cb, "lanes_busy": 5, "sust": {"C1": T0 - HR}}) == (1.0, "g") and True
c1 = {**cb, "lanes_busy": 5, "sust": {"C1": T0 - HR}}; val("C1", c1); assert "C1" not in c1["sust"], "recovery clears the clock"
assert val("C2", {**base, "idle_ticks": [T0 - i * 300 for i in range(10)]}) == (50.0, "g") and val("C2", {**base, "idle_ticks": [T0 - i * 300 for i in range(30)]})[1] == "y"
assert val("C2", {**base, "idle_ticks": [T0 - i * 300 for i in range(40)] + [T0 - 2 * 86400]})[0] == 200.0, "only the last 24 h"
assert val("C3", {**base, "lock_min": 2}) == (2.0, "g") and val("C3", {**base, "lock_min": 12})[1] == "r" and val("C3", base) == (0.0, "g")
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
# S3 conflicting PRs, minutes since first seen
dirty = {"prs": [{"number": 5, "state": "OPEN", "mergeable": "CONFLICTING"}]}
assert val("S3", {**base, "cache": dirty, "dirty_seen": {5: T0 - 10 * M}}) == (10.0, "y") and val("S3", {**base, "cache": dirty, "dirty_seen": {5: T0 - 40 * M}})[1] == "r"
assert val("S3", {**base, "cache": {"prs": [{"number": 5, "state": "OPEN", "mergeable": "MERGEABLE"}]}}) == (0.0, "g")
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
p4 = pc(92, 20); assert val("I4", p4)[1] == "y"; p4["now"] = T0 + 11 * M; assert val("I4", p4)[1] == "r", "red only after 10 min"
assert val("I4", base)[1] == "n"
assert val("I5", {**base, "beat_age": {"health": 120.0}})[1] == "g" and val("I5", {**base, "beat_age": {"health": 1000.0}})[1] == "r"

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
cache_ = {"open": [{"number": 9, "body": "## Acceptance\n- x", "labels": lab("ready-for-agent", "pack", "P2"), "createdAt": iso(T0 - HR), "comments": []},
                   {"number": 8, "labels": lab("in-progress"), "createdAt": iso(T0 - HR), "comments": [{"createdAt": iso(T0 - 5 * M), "body": "x"}]}], "closed": [], "prs": []}
(sd / "watchdog.beat").write_text(str(T0 - 20), encoding="utf-8"); (sd / "pass_start.json").write_text(json.dumps({"ts": T0 - 600}), encoding="utf-8")
(sd / "usage_alarms.json").write_text(json.dumps({"active": ["UNDERUSE"]}), encoding="utf-8")
(sd / "pc.json").write_text(json.dumps({"ram_free": 60.0, "cpu": 20.0}), encoding="utf-8")
gh_calls = []
def gh_(path):
    gh_calls.append(path)
    return json.dumps({"statuses": [{"context": "voice-missing", "description": "7 of 700 kid sentences have no recording yet"}]}) if "status" in path else json.dumps({"workflow_runs": [run()]})
trk = {}
cx = H.snapshot(T0, sd, trk, cache=cache_, gh=gh_, http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: f"{T0 - 100}\tfix\n{T0 - 200}\tRevert x\n", conf={"health_site_url": "http://site/"})
assert cx["ready"] == [9] and cx["beat_age"]["watchdog"] == 20 and cx["pass_age_min"] == 10 and cx["usage_alarms"]["active"] == ["UNDERUSE"], {k: cx.get(k) for k in ("ready", "beat_age", "_errors")}
assert cx["audio_pct"] == 99.0 and cx["main_commits"] and len(cx["runs"]) == 1 and "voice" not in " ".join(gh_calls[:1]) and len(gh_calls) == 2
assert len(cx["probes"]) == 1 and cx["ready_seen"] == {9: T0}
rows_, errs_ = H.collect(cx)
assert {r["id"]: r["c"] for r in rows_}["I1"] == "g" and {r["id"]: r["c"] for r in rows_}["Q4"] == "y" and {r["id"]: r["c"] for r in rows_}["C5"] == "y"
# a second snapshot a minute later: no second read of runs or the status (10 min / 1 h limits), no second probe (5 min)
H.snapshot(T0 + 60, sd, trk, cache=cache_, gh=gh_, http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "", conf={"health_site_url": "http://site/"})
assert len(gh_calls) == 2, gh_calls
# nothing on disk at all: the snapshot still returns a ctx and the parts that failed are listed
cx0 = H.snapshot(T0, tempfile.mkdtemp(prefix="hnone-"), {}, cache={}, gh=lambda p: 1 / 0, http=lambda u: 500, allow=lambda r: (True, ""), git=lambda a: "")
assert cx0["now"] == T0 and H.collect(cx0)[0]
# config [health] thresholds are read
assert H.load_cfg({"health": {"F1": [10, 20]}}) == {"F1": [10, 20]}
print("test_health ok")

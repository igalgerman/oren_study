#!/usr/bin/env python3
"""#3402 (part of #3313) one `sample` journal event every 5 minutes: workers, allowed, can start, waits for you, blocked, open PRs, merged since the last sample, open problems,
the kind of "why no worker". Counts and short ids only; unknown is written as unknown; the console row gets a 24 h array (15-min buckets) and a 7 d array (hourly buckets).
Synthetic data only. Seams: lane_count.tick (writes), journal_events.buckets, journal_view.build/payload. Run: python3 tools/runner/test_journal_samples.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="jsamp-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factory_journal as J, journal_events as JE, lane_count as LC, journal_view as JV
fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
T = 1_800_000_000 - 1_800_000_000 % 3600 + 7200        # a round hour, so the bucket edges are easy
RUNS = Path(TMP)
def samples(**kw): return J.read(runs=RUNS, event="sample", **kw)
def reset():
    import shutil; shutil.rmtree(RUNS / "journal", ignore_errors=True)
    for f in RUNS.glob("*.json"): f.unlink()
iss = lambda n, *lb: {"number": n, "labels": list(lb)}
def tick(now, issues, gv=True, split=None, prs=3):
    if gv: (RUNS / "governor.json").write_text(json.dumps({"lanes": 4}), encoding="utf-8")
    LC.tick(now, issues, RUNS, lambda m: None, lambda *a: None, ready_split=split, open_prs=prs)

# ---- 1. one sample per 5-minute slot, all the fields, counts and short words only
reset()
issues = [iss(1, "in-progress"), iss(2, "in-progress"), iss(3, "ready-for-agent"), iss(4, "blocked"), iss(5, "blocked")]
sp = lambda iss: {"startable": [3], "owner": [8, 9], "core": []}
tick(T, issues, split=sp)
s = samples()
check(len(s) == 1 and s[0]["event"] == "sample", f"one sample event on the first tick: {s}")
d = s[0]["detail"] if s else {}
check((d.get("workers"), d.get("allowed"), d.get("can_start"), d.get("waits_you"), d.get("blocked"), d.get("prs"), d.get("problems")) == (2, 4, 1, 2, 2, 3, 0), f"fields: {d}")
check(d.get("merged") == "unknown", f"no earlier sample: merged is unknown, not 0: {d}")
check(isinstance(d.get("why"), str) and len(d["why"]) <= 20, f"why is a short word: {d}")
tick(T + 61, issues, split=sp); tick(T + 120, issues, split=sp)
check(len(samples()) == 1, "ticks inside the same 5-minute slot write no second sample")
for k in range(1, 3): J.append(runs=RUNS, source="journal_merges", event="pr_merged", task=100 + k, ts=T + 60 * k, detail={"pr": 100 + k})
tick(T + 300, issues, split=sp)
s = samples()
check(len(s) == 2 and s[-1]["detail"].get("merged") == 2, f"second slot: merged since the last sample counts the pr_merged events: {[x['detail'] for x in s]}")
check(all(not isinstance(v, (dict, list)) and (not isinstance(v, str) or len(v) <= 20) for x in s for v in x["detail"].values()), "counts and short words only")
check(all(x["ts"] % 1 == 0 or x["ts"] >= T for x in s), "samples carry the tick time")

# ---- 2. unknown is written as unknown, never the last value
reset(); tick(T, issues, split=sp)
LC.tick(T + 300, None, RUNS, lambda m: None, lambda *a: None)                       # poller down: GitHub unreadable
u = samples()[-1]["detail"]
check(u.get("workers") == "unknown" and u.get("can_start") == "unknown" and u.get("blocked") == "unknown" and u.get("prs") == "unknown" and u.get("waits_you") == "unknown", f"poller down: unknown, not the last value: {u}")
check(u.get("why") == "poller", f"poller down: why = poller: {u}")
reset(); (RUNS / "governor.json").unlink(missing_ok=True)
LC.tick(T, issues, RUNS, lambda m: None, lambda *a: None)
check(samples()[-1]["detail"].get("allowed") == "unknown", "no governor file: allowed is unknown, not 0")
LC.tick(T + 300, issues, RUNS, lambda m: None, lambda *a: None, open_prs=None)
check(samples()[-1]["detail"].get("prs") == "unknown", "open PR count not read: unknown")

# ---- 3. PC off = no samples; the buckets say "no data" and nothing is filled in backwards
reset(); tick(T, issues, split=sp); tick(T + 300, issues, split=sp); tick(T + 3 * 3600, issues, split=sp)      # three hours of nothing
b = JE.buckets(RUNS, T + 3 * 3600 + 10, 86400, 900)
check(len(b) == 96, f"24 h in 15-min buckets = 96: {len(b)}")
idx = lambda t: 95 - ((T + 3 * 3600 + 10) // 900 - t // 900)
check(b[idx(T)][0] == 2 and b[idx(T)][4] == 0 and b[idx(T)][6] == 1, f"first bucket: max workers 2; its first sample had no earlier one, so merged is unknown (flag 1, merges 0 known): {b[idx(T)]}")
gap = b[idx(T + 3600)]
check(gap == [None, None, None, None, None, None, 1], f"no samples = no data (all None, unknown flag; the short 7-value form): {gap}")
check(b[95][0] == 2, f"newest bucket holds the newest sample: {b[95]}")
# a bucket with some unknown samples
reset(); tick(T, issues, split=sp)
LC.tick(T + 300, None, RUNS, lambda m: None, lambda *a: None)
b = JE.buckets(RUNS, T + 400, 86400, 900)
check(b[95][6] == 1 and b[95][0] == 2, f"mixed bucket: known max kept, unknown flag set: {b[95]}")

# ---- 4. bucket values: most workers, allowed, can start, blocked, merges, problem flag
reset()
mk = lambda ts, **k: JE.record_sample(RUNS, ts, **{"workers": 1, "allowed": 4, "can_start": 2, "waits_you": 0, "blocked": 1, "prs": 0, "merged": 0, "problems": 0, "why": "governor", **k})
mk(T, workers=1, merged=1, waits_you=1); mk(T + 300, workers=3, can_start=0, blocked=2, merged=2, waits_you=4, why="none ready"); mk(T + 600, workers=2, problems=1, waits_you=2, why="paused")
b = JE.buckets(RUNS, T + 700, 86400, 900)[95]
check(b == [3, 4, 2, 2, 3, 1, 0, 4, "paused"], f"max workers 3, allowed 4, can start max 2, blocked max 2, merges sum 3, problem flag 1, waits for you max 4 (#3407), why of the LAST sample: {b}")
check(JE.buckets(RUNS, T + 700, 86400, 900)[94] == [None] * 6 + [1], "a bucket before it has no samples: no data")
reset(); mk(T, waits_you="unknown", why="governor")
check(JE.buckets(RUNS, T + 10, 86400, 900)[95][7] is None, "waits for you unknown in every sample of the bucket: None, never 0")
reset()
mk(T, workers=1, merged=1, waits_you=1); mk(T + 300, workers=3, can_start=0, blocked=2, merged=2, waits_you=4, why="none ready"); mk(T + 600, workers=2, problems=1, waits_you=2, why="paused")
b = JE.buckets(RUNS, T + 700, 86400, 900)[95]
w = JE.buckets(RUNS, T + 700, 7 * 86400, 3600)
check(len(w) == 168 and w[167] == b, f"7 d in hourly buckets = 168, the same numbers: {len(w)} {w[167]}")

# ---- 5. journal_view: two arrays on the one row, and they fit the size limit together with the events
reset()
for i in range(0, 7 * 24 * 12):                                                       # a week of samples, every 5 min
    mk(T - 7 * 86400 + 600 + i * 300, workers=i % 5, merged=i % 2, problems=int(i % 50 == 0))
for i in range(300): J.append(runs=RUNS, source="runner", event="work_started", task=i, ts=T - 3000 + i * 5, detail={"attempt": 1, "where": "cloud", "model": "sonnet", "effort": "medium"})
st = JV.build(RUNS, T, None, None, {})
check(len(st.get("day", [])) == 96 and len(st.get("week", [])) == 168, f"build adds day (96) and week (168): {len(st.get('day', []))} {len(st.get('week', []))}")
check(all(len(x) == 9 for x in st["day"] + st["week"] if x[0] is not None) and all(len(x) == 7 for x in st["day"] + st["week"] if x[0] is None), "a bucket with samples has the 7 values and, #3407, waits for you and why; one with no sample stays the short 7-value form")
p = JV.payload("r", st)["state"]
check(JV._size(p) <= JV.MAX_BYTES, f"the payload fits: {JV._size(p)}")
check(len(p["day"]) == 96 and len(p["week"]) == 168, "the cut keeps both arrays whole")
check(len(p["events"]) >= 10, f"events still fit beside the arrays: {len(p['events'])}")
check(JV._digest(JV.build(RUNS, T, None, None, {})) == JV._digest(JV.build(RUNS, T + 5, None, None, {})), "arrays do not change the digest by the clock alone")

# ---- 6. no play data, no names: only counts and short words in the event
check(all(set(x["detail"]) <= {"workers", "allowed", "can_start", "waits_you", "blocked", "prs", "merged", "problems", "why"} for x in samples()), "only the nine count fields")

# ---- 7. #3724 the journal push keeps EVERY source: incidents are folded per incident id, and the cut keeps each source's newest events
reset()
SRC = ["runner", "messages", "watchdog", "alerts", "review", "owner_q", "github", "lanes"]
for i, so in enumerate(SRC):                                                          # routine info events of 8 sources, older than the incidents
    for j in range(40): J.append(runs=RUNS, source=so, event="tick_done", task=j, ts=T - 40000 + j * 60 + i, detail={"n": j})
for c in range(200):                                                                  # 200 incidents of the source `alerts`, newer than the routine events
    cid = f"inc-k{c}-{c:x}"
    J.append(runs=RUNS, source="alerts", event="incident_open", severity="warn", correlation_id=cid, ts=T - 20000 + c * 10, detail={"kind": "alarm", "reason": f"reason {c}"})
    if c == 190:
        for r in range(1, 31): J.append(runs=RUNS, source="alerts", event="incident_repeated", correlation_id=cid, ts=T - 20000 + c * 10 + r, detail={"kind": "alarm", "repeats": r})
st = JV.build(RUNS, T, None, None, {})
mine = [e for e in st["events"] if e.get("c") == "inc-k190-be" and e["e"] == "incident_repeated"]
check(len(mine) == 1 and "repeats=30" in mine[0].get("d", "") and mine[0]["t"] == T - 20000 + 190 * 10 + 30, f"30 repeats of an incident are ONE event (the newest) with its repeat count: {mine}")
p = JV.payload("r", st)["state"]
by = {}
for e in p["events"]: by.setdefault(e["s"], []).append(e)
check(set(by) == set(SRC), f"every source with events in the window is in the push: {sorted(by)}")
check(all(len(by.get(so, [])) >= JV.MIN_PER_SOURCE for so in SRC), f"each source keeps at least its newest {JV.MIN_PER_SOURCE}: {({so: len(by.get(so, [])) for so in SRC})}")
newest = {so: sorted(e["k"] for e in by.get(so, []) if e["e"] == "tick_done")[-JV.MIN_PER_SOURCE:] for so in SRC if so != "alerts"}
check(all(v == list(range(40 - JV.MIN_PER_SOURCE, 40)) for v in newest.values()), f"the kept routine ones are the NEWEST of each source: {newest}")
check(p["store"]["routine_from"] is not None, "routine_from is set when routine events exist")
check(p["store"]["routine_from"] == min(e["t"] for e in p["events"] if not e["e"].startswith("incident_") and e["v"] not in JV.KEPT_SEV), "routine_from is where the routine events start")
check(JV._size(p) <= JV.MAX_BYTES <= 24576, f"size under the console limit: {JV._size(p)}")
check(len(p["day"]) == 96 and len(p["week"]) == 168, "the sample arrays are never cut")

print("FAIL" if fails else "OK", len(fails)); sys.exit(1 if fails else 0)

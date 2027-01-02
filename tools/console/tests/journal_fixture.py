#!/usr/bin/env python3
"""#2760 test helper for console.test.js: ONE real stall, end to end, from the real code. Drives the REAL sos.tick (a stall, then its resolution) into a temp journal,
adds the other recorded events, builds the REAL journal_view payload and prints it as json (the page test then pushes it through the real API and opens the tab).
Usage: journal_fixture.py <now epoch seconds>   Synthetic data only."""
import json, os, sys, tempfile
from pathlib import Path
TMP = tempfile.mkdtemp(prefix="jfix-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import factory_journal as J, journal_events as JE, journal_view as JV, journal_items as JI, pc_down as PD, sos
PD.IS_PC = True  # This fixture represents the Windows factory, including on Linux CI.
NOW = int(sys.argv[1]); MIN = 60
class IO:
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.logs, self.runs = 0, 3, [], None, 0, [], TMP
    def send(self, t): return 0
    def kill(self, pid): pass
    def restart(self, pid): pass
    def log(self, t): self.logs.append(t)
io, sf, T0 = IO(), Path(TMP) / "sos.json", NOW - 5 * 3600
sos.tick(T0, io, sf); sos.tick(T0 + 30 * MIN, io, sf)                     # the stall: no lane runs for 30 min while work waits
io.lanes = 1; io.starts = [{"at": T0 + 90 * MIN, "ok": True, "err": ""}]; sos.tick(T0 + 100 * MIN, io, sf)       # resolved
JE.on_stat(Path(TMP), 77, "pack", "start", now=NOW - 3 * 3600)             # a task starts and is held, through the real lifecycle writer
JE.on_stat(Path(TMP), 77, "pack", "waiting", extra={"why": "waits for 76"}, now=NOW - 2 * 3600)
J.append(source="watchdog", event="worker_up", worker="cloud-77", task=77, correlation_id="task-77", ts=NOW - 9000, runs=TMP)   # a running worker (the worker filter needs one)
J.append(source="runner", event="old_event", ts=NOW - 60 * 3600, runs=TMP)    # older than 48 h (#3445): must not show
JI.refresh(TMP, NOW - 3600, cache={"ts": NOW - 3630, "open": [{"number": 77, "title": "Pack task seventy seven", "state": "OPEN", "updatedAt": "2027-01-15T06:00:00Z", "labels": [{"name": "pack"}]}]})   # #2782 one cached item, refreshed an hour ago = stale
ASTRAL = len(sys.argv) > 2 and sys.argv[2] == "astral"       # #2910: text made of characters outside the BMP (2 UTF-16 units in JS, 1 code point in Python)
if ASTRAL: J.append(source="runner", event="work_held", severity="warn", worker="w1", task=88, ts=NOW - 600, runs=TMP, detail={"reason": "\U0001F512" * 60})
ODD = len(sys.argv) > 2 and sys.argv[2] == "odd"             # #2910: ids the journal accepts as bare numbers, and an incident whose texts are made of 2-unit characters
if ODD:
    J.append(source="runner", event="odd_numbers", worker=7, task=5, correlation_id=123456, ts=NOW - 500, runs=TMP)
    J.append(source="runner", event="odd_big_task", task=10**13, ts=NOW - 400, runs=TMP)
    JE.incident_open(TMP, "odd-1", "\U0001F512" * 30, "alerts", "\U0001F512" * 30, NOW - 3000)
    JE.incident_resolve(TMP, "odd-1", "\U0001F512" * 60, NOW - 1000)
FLOAT = len(sys.argv) > 2 and sys.argv[2] == "float"        # #2910: the real journal stamps float seconds (time.time()); the oldest routine event becomes store.routine_from
if FLOAT: J.append(source="runner", event="float_ts", ts=NOW - 20000.123456, runs=TMP)
if len(sys.argv) > 2 and sys.argv[2] == "tight":      # #2910 over the week's budget: the governor's n_week is negative; recorded by the real minute step
    Path(TMP, "governor.json").write_text(json.dumps({"lanes": 2, "now": NOW - 30, "n_week": -3.2, "n_hi": 2, "stop": False}), encoding="utf-8")
    JE.record_lanes(TMP, NOW - 20, [])
PCOFF = len(sys.argv) > 2 and sys.argv[2] == "pcoff"      # #3564 a PC that slept 25 times this week: more gaps than the API takes
if PCOFF:
    PD._save([(NOW - 6 * 86400 + i * 3 * 3600, NOW - 6 * 86400 + i * 3 * 3600 + 1800) for i in range(25)], TMP)
TL = "tl" in sys.argv[2:]             # #3407 the timeline: real `sample` events through the real writer, 15-min buckets counted back from B0 (k = how many buckets before the newest)
if TL:
    B0 = NOW // 900 * 900
    def smp(k, **v):
        d = {"workers": 3, "allowed": 3, "can_start": 2, "waits_you": 1, "open_blocked": 4, "prs": 2, "merged": 0, "problems": 0, "why": "governor"}; d.update(v)
        JE.record_sample(Path(TMP), B0 - k * 900 + (0 if k == 0 else 60), **d)
    smp(0)                                                                         # all 3 allowed work
    smp(1, workers=2, can_start=4, open_blocked=3, merged=2, waits_you=2)                # 2 of 3: one place free, two merges
    smp(2, workers=0, can_start=0, open_blocked=5, why="none ready"); smp(3, workers=0, can_start=0, open_blocked=5, why="none ready")      # 30 min with no worker: nothing ready
    smp(12, workers=1, problems=1, why="governor")                                  # a problem is open
    smp(13, workers=0, allowed=0, why="governor")                                   # no worker allowed at all
    PD._save([(B0 - 11 * 900, B0 - 3 * 900)], TMP)                                  # the PC was off for buckets 4..11: no samples there
KINDS = "kinds" in sys.argv[2:]                              # #3408 one real event of each filter chip, written by the real code (merge, question, restart, a failed test, a PC that was off) and one kind with no template
if KINDS:
    B1 = NOW // 900 * 900
    JE.on_stat(Path(TMP), 77, "pack", "merged", extra={"by": "runner"}, now=B1 - 900 + 300)                         # slot 1 before the newest quarter hour
    JE.on_owner_question(Path(TMP), "win-1", "q-1", now=B1 - 2 * 900 + 100)                                          # slot 2
    JE.on_restart(Path(TMP), "poller", "lanes", now=B1 - 2 * 900 + 400)                                              # slot 2
    JE.on_restart(Path(TMP), "control", "chat", 1, "closed", now=B1 - 4 * 900 + 200)                                 # slot 4: a control session whose restart FAILED (rc 1 = error)
    JE.on_stat(Path(TMP), 78, "pack", "test_fail", now=B1 - 3 * 900 + 50)                                             # slot 3: a failed test of ANOTHER task
    J.append(source="runner", event="brand_new_kind", worker="w9", task=78, ts=B1 - 3 * 900 + 100, runs=TMP)         # slot 3: no template for it
    J.append(source="watchdog", event="pc_down", severity="warn", ts=B1 - 5 * 900, runs=TMP, detail={"start": "10:00", "end": "10:21", "minutes": 21})
MERGES = "merges" in sys.argv[2:]                            # #3410 eight more merges of today (2 to 3.5 hours ago, titles cached) for the done-today screen: nine with the one of the kinds
if MERGES:
    for k in range(8): JE.on_stat(Path(TMP), 91 + k, "pack", "merged", extra={"by": "runner"}, now=NOW - 7200 - k * 1500)
    JI.refresh(TMP, NOW - 3600, cache={"ts": NOW - 3630, "open": [{"number": 77, "title": "Pack task seventy seven", "state": "OPEN", "updatedAt": "2027-01-15T06:00:00Z", "labels": [{"name": "pack"}]}] + [{"number": 91 + k, "title": "Merge task " + str(91 + k), "state": "OPEN", "updatedAt": "2027-01-15T06:00:00Z", "labels": [{"name": "pack"}]} for k in range(8)]})
rows = [{"n": 10, "title": "Running one", "state": "running", "prio": "P1", "blockers": []},
        {"n": 11, "title": "Ready one", "state": "ready", "prio": "P1", "blockers": []},
        {"n": 12, "title": "Waits for 11", "state": "waiting", "prio": "P2", "blockers": [11]},
        {"n": 14, "title": "No speed yet", "state": "ready", "prio": "P3", "blockers": []}]
if ASTRAL: rows[0]["title"] = "\U0001F512" * 80
model = {"rows": rows, "plan": {"10": [NOW + 1800, NOW + 2700], "11": [NOW + 7200, NOW + 9000], "12": [NOW + 14400, NOW + 18000], "14": "no speed measured yet"}}
s = JV.build(TMP, NOW + (0.5 if FLOAT else 0), model, NOW - 120, {"retro_hour": 23, "override": None, "frozen": False})
out = JV.payload("o/r", s)["state"]
if "panel" in sys.argv[2:]:         # #4081 what the PC panel's 24 h strip reads: the board's `history` built from the SAME journal (the test feeds it to the panel's own layout, then removes the key)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "herdr" / "factory-board")); import board as BD
    out["_panel_history"] = BD._strip(Path(TMP), {"at": NOW})["history"]
_order = {e["id"]: n for n, e in enumerate(J.read(runs=TMP))}      # the store's own order (the batch order of events appended in the same millisecond is by random id)
out["__diary"] = [{**r, "id": f"{i:05d}-{r['id']}"[:64]} for i, r in enumerate(sorted(JV.events_batch(Path(TMP), NOW, {})[0], key=lambda r: _order.get(r["id"], 0)))]      # #4264 diary rows (what events_tick sends) in write order; the test pushes them to /api/console/events and strips this key from the state; ids follow the write order: events of the SAME second are listed by id
print(json.dumps(out, ensure_ascii=False))

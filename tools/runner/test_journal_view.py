#!/usr/bin/env python3
"""#2760 (epic 2756, part 4/5) the journal VIEW in the owner console: the watchdog pushes ONE small json (project `journal`) built from the journal store
(#2757-#2759) and the scheduler data already kept (console_now's model, the nightly retro hour, the lanes override). Fake console API, no network.
Acceptance -> test: filters (the read side, see the JS suite for the page), unknown/stale shown as such, one real stall end to end, next-24-hours forecast
kept apart from the events and never written to the history, existing scheduler data only.
Run: python3 tools/runner/test_journal_view.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, time, re
from pathlib import Path
import factory_journal as J, journal_events as JE, journal_view as JV, sos

NOW = 1_800_000_000
CONF = {"url": "https://x.test", "push_key": "pk", "read_key": "rk"}

def reset():
    import shutil; shutil.rmtree(os.path.join(TMP, "journal"), ignore_errors=True)
    for f in ("journal_state.json", "journal_view.json", "backoff.json"):
        try: os.remove(os.path.join(TMP, f))
        except OSError: pass

def model():
    rows = [{"n": 10, "title": "Running one", "state": "running", "prio": "P1", "blockers": []},
            {"n": 11, "title": "Ready one", "state": "ready", "prio": "P1", "blockers": []},
            {"n": 12, "title": "Waits for 11", "state": "waiting", "prio": "P2", "blockers": [11]},
            {"n": 13, "title": "Far away", "state": "ready", "prio": "P3", "blockers": []},
            {"n": 14, "title": "No speed yet", "state": "ready", "prio": "P3", "blockers": []},
            {"n": 15, "title": "Blocked one", "state": "blocked", "prio": "P2", "blockers": []},
            {"n": 16, "title": "Needs you", "state": "needs_you", "prio": "P2", "blockers": []}]
    plan = {"10": [NOW + 1800, NOW + 2700], "11": [NOW + 7200, NOW + 9000], "12": [NOW + 14400, NOW + 18000],
            "13": [NOW + 40 * 3600, NOW + 50 * 3600], "14": "no speed measured yet", "15": "blocked", "16": "waits for you"}
    return {"rows": rows, "running": [], "lanes": "", "last_deploy": None, "plan": plan}

def ev(i, **k): return J.append(runs=TMP, **{"source": "runner", "event": "work_started", "ts": NOW - 600 + i, **k})

# ---- 1. build: the events, newest set, and their fields
reset()
ev(1, task=10, worker="cloud-10", correlation_id="task-10")
ev(2, task=11, source="watchdog", event="worker_up", severity="info", worker="cloud-11", correlation_id="task-11")
ev(3, task=12, event="work_held", severity="warn", correlation_id="task-12", detail={"reason": "waiting for 11"})
s = JV.build(TMP, NOW, model(), NOW - 120, {"retro_hour": 23, "override": None, "frozen": False})
assert s["v"] == 1 and s["at"] == NOW
assert "events" not in s and "routine_from" not in s["store"], "#4264 the snapshot carries no events: they are in the console diary"
assert s["store"]["state"] == "ok" and s["store"]["n"] == 3 and s["store"]["newest_age_s"] == 597

# ---- 2. unknown / stale are shown as such, nothing invented
reset()
s = JV.build(TMP, NOW, None, None, {})
assert s["store"]["n"] == 0 and s["store"]["state"] == "unknown" and s["store"]["newest_age_s"] is None, "an empty store is UNKNOWN, not 'all quiet'"
assert s["workers"]["state"] == "unknown" and s["lanes"]["requested"]["state"] == "unknown" and s["lanes"]["cap"]["v"] is None, "no data = unknown, never 0"
assert s["forecast"]["state"] == "unknown" and s["forecast"]["items"] == [] and s["forecast"]["updated_at"] is None, "no scheduler data: the forecast says unknown"
ev(1, task=10)                                              # one event 50 h ago
s = JV.build(TMP, NOW + 50 * 3600, None, None, {})
assert s["store"]["state"] == "stale" and s["store"]["newest_age_s"] > 49 * 3600, "a store whose newest event is over 24 h old is STALE"
assert s["store"]["n"] == 0, "only the last 48 h are counted, the old one is not repeated as if it were now"
reset(); ev(1, task=10)                                     # #3445 an event 30 h ago is inside the 48 h window: shown, and the store is stale (newest over 24 h)
s = JV.build(TMP, NOW + 30 * 3600, None, None, {})
assert s["store"]["state"] == "stale" and s["store"]["n"] == 1, "an event of the last 48 h is counted, stale still means over 24 h"

reset(); ev(1, task=10); J.append(source="runner", event="old_event", ts=NOW - 60 * 3600, runs=TMP)    # written LAST but stamped 60 h ago
s = JV.build(TMP, NOW, None, None, {})
assert s["store"]["state"] == "ok" and s["store"]["newest_age_s"] == 599, "newest = the latest event TIME, not the last line written"
assert s["store"]["n"] == 1, "the 60 h old event is not counted"
assert JV.EVENTS_S == 48 * 3600 and JV.WINDOW_S == 24 * 3600, "#3445 events: 48 h; the forecast horizon and 'stale' stay 24 h"

# ---- 3. the forecast: apart from the events, priority order, blockers, windows, ETA with source and last-updated time
reset()
ev(1, task=10)
s = JV.build(TMP, NOW, model(), NOW - 120, {"retro_hour": 23, "override": {"mode": "fast", "until": NOW + 3600}, "frozen": False})
f = s["forecast"]
assert f["state"] == "ok" and f["updated_at"] == NOW - 120 and f["source"], "ETA source and last-updated time are there"
assert [i["n"] for i in f["items"]] == [10, 11, 12, 13, 14, 15, 16], "the scheduler's own priority order"
by = {i["n"]: i for i in f["items"]}
assert by[12]["blockers"] == [11] and by[11]["blockers"] == []
assert by[10]["eta"] == {"lo": NOW + 1800, "hi": NOW + 2700} and by[10]["in24"] is True
assert by[13]["eta"] == {"lo": NOW + 40 * 3600, "hi": NOW + 50 * 3600} and by[13]["in24"] is False, "later than 24 h is marked, not hidden"
assert by[14]["eta"] is None and by[14]["why"] == "no speed measured yet", "an unknown ETA stays unknown with its reason"
assert by[15]["eta"] is None and by[16]["eta"] is None
assert by[11]["st"] == "ready" and by[10]["st"] == "running" and by[10]["p"] == "P1" and by[10]["t"] == "Running one"
kinds = {w["what"]: w for w in f["windows"]}
assert kinds["retro"]["state"] == "ok" and kinds["retro"]["at"] > NOW and kinds["retro"]["at"] - NOW <= 24 * 3600, "the next nightly retro within 24 h"
assert kinds["mode"]["until"] == NOW + 3600 and kinds["mode"]["name"] == "fast"
assert JV.build(TMP, NOW, model(), NOW, {"retro_hour": 0})["forecast"]["windows"] == [], "retro off and no override: no window is invented"
s = JV.build(TMP, NOW, model(), None, {})
assert s["forecast"]["state"] == "unknown", "a model with no build time is unknown"
s = JV.build(TMP, NOW, model(), NOW - 7200, {})
assert s["forecast"]["state"] == "stale", "a model built over 90 min ago is stale (the ETA is shown with its age, flagged)"
# #5696 the model is built once an hour: 'stale' starts later than that, else every forecast would be stale for half of each hour
aged = lambda m: JV.build(TMP, NOW, model(), NOW - m * 60, {})["forecast"]["state"]
assert (aged(70), aged(100)) == ("ok", "stale"), (aged(70), aged(100))
import console_now as CN
assert JV.FORECAST_STALE_S == 90 * 60 > CN.BUILD_EVERY_S

# ---- 3a. the console takes whole seconds: runner.override_make stores a FLOAT until (time.time() + 3 h), an empty plan reason is never sent
w = JV.build(TMP, NOW, model(), NOW, {"override": {"mode": "fast", "set": NOW, "until": NOW + 10800.5}})["forecast"]["windows"]
mw = [x for x in w if x["what"] == "mode"][0]
assert mw["until"] == NOW + 10800 and isinstance(mw["until"], int), "a float until is pushed as whole seconds"
m2 = model(); m2["plan"]["14"] = ""
assert [i for i in JV.build(TMP, NOW, m2, NOW, {})["forecast"]["items"] if i["n"] == 14][0]["why"] == "no estimate", "an empty reason becomes 'no estimate'"
import runner as R
ov = R.override_make("fast", float(NOW) + 0.5)                   # the real record the runner and the console mode command write
assert isinstance(ov["until"], float), "(the real record holds a float)"
fw = [x for x in JV.build(TMP, NOW, model(), NOW, {"override": ov})["forecast"]["windows"] if x["what"] == "mode"][0]
assert isinstance(fw["until"], int) and isinstance(fw["name"], str)

# ---- 3b. the forecast is never written into the event history
reset()
ev(1, task=10)
before = J.store_path(TMP).read_bytes()
JV.build(TMP, NOW, model(), NOW, {"retro_hour": 23})
payload = JV.payload("o/x", JV.build(TMP, NOW, model(), NOW, {"retro_hour": 23}))
assert J.store_path(TMP).read_bytes() == before, "building (and pushing) a forecast writes nothing to the journal"
assert not [e for e in J.read(runs=TMP) if "forecast" in json.dumps(e)]

# ---- 4. size: always inside the limit, the oldest events go first, the forecast list is cut last
reset()
for i in range(400): ev(i % 500, task=i, source="runner", event="work_held", severity="warn", correlation_id=f"task-{i}", worker=f"cloud-{i}",
                        detail={"reason": "x" * 100, "attempt": i})
big = model(); big["rows"] = big["rows"] * 40
p = JV.payload("o/x", JV.build(TMP, NOW, big, NOW, {"retro_hour": 23}))
n = len(json.dumps(p["state"], ensure_ascii=False).encode("utf-8"))
assert n <= JV.MAX_BYTES, n
assert p["project"] == "journal" and p["repo"] == "o/x"
assert "events" not in p["state"], "no events in the pushed row (#4264)"
assert len(p["state"]["forecast"]["items"]) <= JV.MAX_FORECAST

old_max = JV.MAX_BYTES; JV.MAX_BYTES = 900
tiny = JV.payload("o/x", JV.build(TMP, NOW, big, NOW, {"retro_hour": 23, "override": {"mode": "fast", "until": NOW + 60}}))
JV.MAX_BYTES = old_max
assert len(json.dumps(tiny["state"], ensure_ascii=False).encode("utf-8")) <= 900, "even when nothing fits, the payload ends under the limit (last resort: the forecast goes too)"

# ---- 5. no private data: scrubbed titles, no detail value that the journal would refuse
reset()
m = model(); m["rows"][0]["title"] = "Fix for Zzkidname the kid"
s = JV.build(TMP, NOW, m, NOW, {})
assert "Zzkidname" not in json.dumps(s, ensure_ascii=False), "a private name in a task title never leaves"

# ---- 6. the push: when something changed, and at least every 10 min; a failed push is retried; no key = nothing
class API:
    def __init__(s): s.calls, s.fail = [], False
    def http(s, method, url, key, body=None):
        s.calls.append((method, url.split("/api/console/")[1], key, body)); return (0, {}) if s.fail else (200, {"ok": True})
reset()
ev(1, task=10)
api = API()
assert JV.snapshot_tick(now=NOW, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW - 60, windows={}) is False
assert len(api.calls) == 1 and api.calls[0][1] == "state" and api.calls[0][2] == "pk" and api.calls[0][3]["project"] == "journal"
JV.snapshot_tick(now=NOW + 60, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW - 60, windows={})
assert len(api.calls) == 1, "unchanged and young: no push"
ev(50, task=11)
JV.snapshot_tick(now=NOW + 120, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW - 60, windows={})
assert len(api.calls) == 1, "a change inside the 5 min gap is NOT pushed yet (at most 12 row writes an hour, not one per minute)"
JV.snapshot_tick(now=NOW + JV.MIN_GAP_S + 1, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW - 60, windows={})
assert len(api.calls) == 2, "after the gap the new event is pushed"
JV.snapshot_tick(now=NOW + JV.MIN_GAP_S + 1 + JV.PUSH_EVERY_S + 1, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW - 60, windows={})
assert len(api.calls) == 3, "unchanged but 10 min old: pushed again (the page's own 'old' test needs it)"
T6 = NOW + 2000
# the write rate: a new event EVERY minute for an hour is at most 12 pushes
n0 = len(api.calls)
for m in range(60): ev(100 + m, task=500 + m); JV.snapshot_tick(now=T6 + 60 * m, c=CONF, http=api.http, runs=TMP, model=model(), model_at=T6, windows={})
assert len(api.calls) - n0 <= 12, f"{len(api.calls) - n0} writes in an hour"
api.fail = True; ev(300, task=12)
assert JV.snapshot_tick(now=T6 + 4000, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW, windows={}) is True, "a failed push reports failure"
api.fail = False
JV.snapshot_tick(now=T6 + 4060, c=CONF, http=api.http, runs=TMP, model=model(), model_at=NOW, windows={})
assert api.calls[-1][3]["state"]["store"]["n"] == 63, "retried next tick with the data it missed (the count has grown)"
assert JV.snapshot_tick(now=NOW, c=None, http=api.http, runs=TMP) is False, "no console config = nothing to do"

# ---- #2910 a refused push logs the server's reason (short error text), never the payload or the key; text of 2-unit characters is cut like the console counts
import console_mirror as CM
logged = []; _lg = CM.log; CM.log = logged.append
try:
    reset(); ev(400, task=12)
    refuse = lambda method, url, key, body=None: (400, {"error": "bad request", "echo": "SECRETPAYLOAD"})
    assert JV.snapshot_tick(now=NOW + 9000, c=CONF, http=refuse, runs=TMP, model=model(), model_at=NOW, windows={}) is True
finally: CM.log = _lg
assert any("HTTP 400: bad request" in l for l in logged) and not any("SECRETPAYLOAD" in l or "pk" == l for l in logged), logged
assert len(JV._cut("\U0001F512" * 80, 80)) == 40 and JV._cut("abc", 80) == "abc", "cut counts UTF-16 units"

# ---- #2910 a snapshot refused with HTTP 400 waits by backoff.py (2, 4 ... min), not every tick; the diary push in the same tick keeps its own pace
reset(); ev(400, task=12)
calls, code = [], [400]
def half(method, url, key, body=None):                      # the console refuses only the snapshot
    path = url.split("/api/console/")[1]; calls.append(path)
    return (code[0], {"error": "bad request"}) if path == "state" else (200, {"ok": True})
T9 = NOW + 20000
def tk(t):
    ev(int(t - NOW), task=12, now=t)                         # something new for the diary each time, appended at the tick's clock
    return JV.tick(now=t, c=CONF, http=half, runs=TMP, model=model(), model_at=NOW, windows={})
_lg = CM.log; CM.log = lambda *a: None
try:
    assert tk(T9) is True and calls == ["state", "events"], calls
    calls.clear(); assert tk(T9 + 60) is True, "still failing while it waits: no false 'recovered'"
    assert calls == ["events"], f"the refused snapshot waits 2 min, the diary goes on: {calls}"
    calls.clear(); tk(T9 + 121); assert calls == ["state", "events"], calls
    calls.clear(); tk(T9 + 121 + 180); assert calls == ["events"], f"second refusal waits 4 min: {calls}"
    calls.clear(); code[0] = 200; assert tk(T9 + 121 + 241) is False and calls == ["state", "events"], calls
    calls.clear(); code[0] = 400; tk(T9 + 1000); calls.clear(); tk(T9 + 1121)
    assert calls == ["state", "events"], f"a success resets the wait to 2 min: {calls}"
    reset(); ev(400, task=12); code[0] = 500; tk(T9 + 5000); calls.clear(); tk(T9 + 5060)
    assert "state" in calls, f"only a 400 waits; another error is retried next tick: {calls}"
finally: CM.log = _lg

# ---- 7. END TO END: one real stall (the REAL sos.tick) is in the pushed view: open, owner, action, resolution under ONE correlation id
reset()
from pathlib import Path
class IO:
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.sent, self.logs, self.rc, self.runs = 0, 3, [], None, 0, [], [], 0, TMP
    def send(self, t): self.sent.append(t); return self.rc
    def kill(self, pid): pass
    def restart(self, pid): pass
    def log(self, t): self.logs.append(t)
sf = Path(tempfile.mkdtemp()) / "sos.json"; io = IO(); T0 = NOW - 3 * 3600; MIN = 60
sos.tick(T0, io, sf); sos.tick(T0 + 30 * MIN, io, sf)                 # a stall: no lane runs for 30 min while work waits -> raised
mid = JV.build(TMP, NOW, model(), NOW, {})
assert mid["incidents_open"] == 1, "the stall is open in the view"
io.lanes = 1; io.starts = [{"at": T0 + 50 * MIN, "ok": True, "err": ""}]
sos.tick(T0 + 60 * MIN, io, sf)                                       # a lane runs and an issue started: resolved
p = JV.payload("o/x", JV.build(TMP, NOW, model(), NOW, {}))
s = p["state"]
_je = J.read(runs=TMP)
assert len({e["correlation_id"] for e in _je}) == 1, "one correlation id for the whole stall"
names = [e["event"] for e in _je]
assert names[0] == "incident_open" and "incident_owner" in names and "incident_action" in names and names[-1] == "incident_resolved", names
assert s["incidents_open"] == 0 and s["incident"] and "events" not in s
assert "no merge" not in json.dumps(s) and "workers_unknown" not in names, "only what was recorded"
sent = API(); JV.snapshot_tick(now=NOW, c=CONF, http=sent.http, runs=TMP, model=model(), model_at=NOW, windows={})
assert "events" not in sent.calls[-1][3]["state"] and sent.calls[-1][3]["state"]["incidents_open"] == 0, "the pushed body carries the stall state, not the events"

# ---- 8. the forecast uses EXISTING scheduler data only: console_now's saved model (its eta_plan), no gh, no network, no new poll
import console_now as CN
class Ctl:
    frozen = False
    def hc(self, *a, **k): return 0, ""
fake = API()
assert CN.tick(now=NOW, c=CONF, http=fake.http, model_fn=lambda: model(), gov_fn=lambda: "", repo="o/x", ctl=Ctl()) is False
m, at, w = JV.scheduler_data(TMP, NOW)
assert at == NOW and m["plan"]["10"] == [NOW + 1800, NOW + 2700] and [r["n"] for r in m["rows"]][:2] == [10, 11], "console_now keeps the plan the forecast reads"
assert w["frozen"] is False and "retro_hour" in w and w["override"] is None
open(os.path.join(TMP, "override.json"), "w").write(json.dumps({"mode": "save", "set": NOW, "until": NOW + 7200}))
assert JV.scheduler_data(TMP, NOW)[2]["override"]["mode"] == "save"
open(os.path.join(TMP, "frozen"), "w").write("1")
assert JV.scheduler_data(TMP, NOW)[2]["frozen"] is True and any(x["what"] == "frozen" for x in JV.build(TMP, NOW, m, at, JV.scheduler_data(TMP, NOW)[2])["forecast"]["windows"])
os.remove(os.path.join(TMP, "frozen")); os.remove(os.path.join(TMP, "override.json"))
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_view.py"), encoding="utf-8").read()
assert not [w for w in ("subprocess", "urllib", "requests", "gh ", "claude") if "import " + w in src or '["' + w in src], "no gh call, no network call, no model in the view builder"
default = API(); os.remove(os.path.join(TMP, "journal_view.json"))
assert JV.snapshot_tick(now=NOW, c=CONF, http=default.http, runs=TMP) is False and default.calls[-1][3]["state"]["forecast"]["state"] == "ok", "the tick finds the saved model itself"
wd = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "watchdog.py"), encoding="utf-8").read()
import re as _re
body = _re.search(r"def console_views_tick\(\):.*?\n\n", wd, _re.S).group(0)
assert 0 <= body.find("console_now_tick),") < body.find("journal_view_tick)"), "the view tick runs after console_now (it reads that tick's model)"

# ---- #2895: 90 days of history in the store; the console still gets a small row, with no events in it (#4264: the diary has them)
reset()
for d in range(90):
    for k in range(40): J.append(runs=TMP, source="runner", event="work_started", task=d * 100 + k, ts=NOW - d * 86400 - k * 600 - 60, now=NOW - d * 86400 - k * 600 - 60)
b = JV.build(TMP, NOW, None, None, {})
assert b["store"]["state"] == "ok" and "events" not in b and b["store"]["n"] == 80, "only the last 48 h are counted, whatever the store holds"
assert JV._size(JV.payload("r", b)["state"]) <= JV.MAX_BYTES, "the row stays inside the console size limit with 90 days stored"
assert len(J.read(runs=TMP)) == 90 * 40, "the store itself holds all 90 days (the row is small, the history is not)"
# #4264 the event-cut code of the snapshot is gone
for _n in ("MAX_EVENTS", "MAX_INCIDENT_EVENTS", "MAX_WARN_EVENTS", "MAX_PUSHED", "MIN_PER_SOURCE", "_fold_incidents", "_newest_per_source", "_is_warn"): assert not hasattr(JV, _n), f"{_n} only served the snapshot's event list"
B4264 = json.loads((Path(__file__).parent / "d1_budget.json").read_text(encoding="utf-8"))["journal_view"]
assert JV.MAX_BYTES == B4264["max_bytes"] == 20000, "the D1 budget entry of the journal view says the same size (lowered from 26000, #4264)"
assert B4264["console_max"] == int(re.search(r"CON_JOURNAL_MAX=(\d+)", (Path(__file__).parents[1] / "console" / "console_part.js").read_text(encoding="utf-8")).group(1)) >= JV.MAX_BYTES, "the console accepts what the PC pushes, no more"

print("ok test_journal_view")

# ---- #2910 the journal accepts bare numbers as short ids; the console wants text for s/e/c/w: the view sends text (else HTTP 400 on every push)
import factory_journal as _J2, journal_view as _JV2
_J2.append(source="runner", event="odd_numbers", worker=7, task=5, correlation_id=123456, ts=1_800_000_000 - 50, runs=os.environ["RUNNER_RUNS"])
_ev = _JV2._event([e for e in _J2.read(runs=os.environ["RUNNER_RUNS"]) if e["event"] == "odd_numbers"][0])
assert _ev["c"] == "123456" and _ev["w"] == "7" and _ev["k"] == 5 and isinstance(_ev["s"], str), _ev
print("ok #2910 numeric ids sent as text")

# ---- #2910 (third cause): the console wants WHOLE numbers for store.routine_from, newest_age_s and the event time is any finite number; the real journal stamps time.time() floats
reset()
J.append(source="runner", event="float_ts", ts=NOW - 600.123456, runs=TMP)
J.append(source="runner", event="float_ts2", ts=NOW - 100.987654, runs=TMP)
_s = JV.build(TMP, NOW + 0.5, None, None, {})
for _k in ("newest_age_s", "n"):
    assert _s["store"][_k] is None or (isinstance(_s["store"][_k], int) and not isinstance(_s["store"][_k], bool)), f"store.{_k} must be a whole number (console 'top' rule): {_s['store'][_k]!r}"
assert isinstance(_s["at"], int) and isinstance(_s["incidents_open"], int)
print("ok #2910 store numbers are whole numbers")

# ---- #3738 every stretch with no data says why (PC off / the sampler was silent while the PC was up / unknown), and the timeline has per-project bands
import pc_down as PD, journal_items as JI
PD.IS_PC = True  # simulate a Windows PC
reset()
T8 = NOW + 400; B8 = T8 // 900 * 900                     # the newest quarter starts at B8; quarter k = B8 - k * 900
def _smp(k): JE.record_sample(__import__("pathlib").Path(TMP), B8 - k * 900 + 60, why="governor", workers=1, allowed=2, can_start=1, waits_you=0, open_blocked=0, prs=0, merged=0, problems=0)
for k in (0, 5, 6): _smp(k)
J.append(runs=TMP, source="runner", event="tick_done", ts=B8 - 1 * 900 + 100)                    # k=1: the PC worked (an event), but no sample = the sampler (the watchdog) was silent
PD._save([(B8 - 4 * 900 - 60, B8 - 1 * 900 + 60)], TMP)                                          # k=2,3,4: the PC was off
_ndb = JV.build(TMP, T8, None, None, {})["nd"]
_why = lambda k: _ndb["q"][(B8 - k * 900 - _ndb["from"]) // 900]
assert (_why(1), _why(2), _why(3), _why(4)) == ("2", "1", "1", "1"), f"watchdog silent / PC off: {_ndb['q'][-6:]}"
assert _why(0) == "-" and _why(5) == "-" and _why(6) == "-", "a quarter with a sample is not a no-data quarter"
assert _why(7) == "0", "before the journal has any event nothing was tracked: unknown (never filled in with a guess)"
assert len(_ndb["q"]) == 672 and set(_ndb["q"]) <= set("-012") and _ndb["from"] == (B8 // 900 - 671) * 900, "the whole 7 days, one character per quarter, no cap"
# a quarter outside every recorded PC-off gap, after the first event, with no sample and no other event: the PC was up (the beat is tracked), the sampler was silent
J.append(runs=TMP, source="runner", event="tick_done", ts=B8 - 40 * 900)
_n2 = JV.build(TMP, T8, None, None, {})["nd"]; assert _n2["q"][(B8 - 20 * 900 - _n2["from"]) // 900] == "2" and _n2["q"][(B8 - 50 * 900 - _n2["from"]) // 900] == "0", "up outside the gaps after the first event, unknown before it"
_day = JV.build(TMP, T8, None, None, {})["day"]
assert all((b[6] == 1 and all(x is None for x in b[:6])) == (_ndb["q"][(B8 - (95 - i) * 900 - _ndb["from"]) // 900] != "-") for i, b in enumerate(_day)), "every no-data bucket of the day has a reason, and only those"
# more than 40 stretches (120 samples, every other quarter) and an OLD PC-off gap: it is still pushed (no cap) and still says PC off
reset(); PD._save([(B8 - 600 * 900, B8 - 590 * 900)], TMP)
for k in range(0, 240, 2): _smp(k)
J.append(runs=TMP, source="runner", event="tick_done", ts=B8 - 671 * 900)
_n3 = JV.build(TMP, T8, None, None, {})["nd"]
assert len(__import__("re").findall(r"-+|[^-]+", _n3["q"])) > 40, "more than 40 stretches"
assert _n3["q"][(B8 - 595 * 900 - _n3["from"]) // 900] == "1", "an old PC-off quarter is labelled even with more than 40 stretches after it"
assert JV._size(JV.payload("r", JV.build(TMP, T8, None, None, {}))["state"]) <= JV.MAX_BYTES
print("ok #3738 every no-data stretch carries a reason")
# per project: workers (worker_up / worker_gone), merges (pr_merged), problems (a warn+ event of one of its tasks), from the cached labels of the task (no cache = no project, never guessed)
reset(); PD._save([], TMP)
for k in (0, 1, 2): _smp(k)
J.append(runs=TMP, source="watchdog", event="worker_up", task=77, ts=B8 - 1 * 900 + 10); J.append(runs=TMP, source="watchdog", event="worker_gone", task=77, ts=B8 - 900 + 500)
J.append(runs=TMP, source="watchdog", event="worker_up", task=5, ts=B8 - 900 + 20); J.append(runs=TMP, source="watchdog", event="worker_up", task=999, ts=B8 - 900 + 30)     # 999: not in the cache
J.append(runs=TMP, source="github", event="pr_merged", task=77, ts=B8 - 2 * 900 + 100, detail={"pr": 1})
J.append(runs=TMP, source="runner", event="test_result", severity="warn", task=5, ts=B8 + 50, detail={"result": "fail"})
JI.refresh(TMP, T8, cache={"ts": T8 - 10, "open": [{"number": 77, "title": "Pack task", "state": "OPEN", "updatedAt": "2027-01-15T06:00:00Z", "labels": [{"name": "pack"}]}, {"number": 5, "title": "Infra task", "state": "OPEN", "updatedAt": "2027-01-15T06:00:00Z", "labels": []}]})
_pj = JV.build(TMP, T8, None, None, {})["pj"]
assert set(_pj) == {"game", "infra"} and len(_pj["game"]["day"]) == 96 and len(_pj["game"]["week"]) == 168, sorted(_pj)
_dec = lambda v: None if v is None else [v % 100, v // 100 % 100, v // 10000]        # workers, merges, problem flag
_pj = {p: {k: [_dec(v) for v in a] for k, a in d.items()} for p, d in _pj.items()}
assert _pj["game"]["day"][95 - 1][:2] == [1, 0] and _pj["game"]["day"][95 - 2][:2] == [0, 1] and _pj["game"]["day"][95][:2] == [0, 0], "game: a worker in the quarter before the newest (gone again in it), one merge two quarters back"
assert _pj["infra"]["day"][95 - 1][0] == 1 and _pj["infra"]["day"][95][0] == 1 and _pj["infra"]["day"][95][2] == 1 and _pj["game"]["day"][95][2] == 0, "infra: its worker keeps running, its failed test is the problem flag; the other project has none"
assert _pj["game"]["day"][0] is None and _pj["infra"]["week"][0] is None, "a bucket with no sample has no per-project value either"
assert _pj["game"]["day"][95 - 1][0] + _pj["infra"]["day"][95 - 1][0] == 2, "the task the cache does not know (999) is in no project"
assert JV._size(JV.payload("r", JV.build(TMP, T8, None, None, {}))["state"]) <= JV.MAX_BYTES
print("ok #3738 per-project buckets")

import re, pathlib; Path = pathlib.Path   # (the head of this file has none)
# #3862: the journal view reaches other modules only through their public helpers (no J._names / J._check_text / JI._load)
import factory_journal as _FJ, journal_items as _JI
_src = "\n".join(Path(__file__).with_name(f).read_text(encoding="utf-8") for f in ("journal_view.py", "journal_items.py"))
assert not re.search(r"\b(?:J|JI|_FJ|factory_journal|journal_items)\._\w+", _src), "a private helper of another journal module is used"
try: _FJ.check_text("t", "mail me at someone@example.com"); raise AssertionError("check_text accepted an email")
except _FJ.Refused: pass
_FJ.check_text("t", "a plain sentence", []); assert isinstance(_FJ.private_names(), list) and _JI.load(Path(tempfile.mkdtemp()))["items"] == {}
print("ok #3862 public helpers")

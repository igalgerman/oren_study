"""#1224 System health, build 3 (H13 of docs/design/1068-system-health.md): scorecard per component, weekly line, role event line. Fixtures only.
Run: python3 tools/runner/test_health_score.py"""
import json, os, re, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health as H
import health_score as S

T0 = 1_800_000_000; HR = 3600; DAY = 86400
ids = [c["id"] for c in S.COMPONENTS]

# ---------- the table as data ----------
assert [c["name"] for c in S.COMPONENTS] == ["Orchestrator", "Inspector", "Inbox", "Executor", "Runner", "Watchdog", "Governor", "Cloud workers",
                                            "Reviewers / testers", "Merge path / CI / canary / deploy", "GitHub budget", "PC"], "the 12 rows of section 8, in order"
assert len(set(ids)) == len(ids) == 12
for c in S.COMPONENTS:
    assert c["measures"], c["id"]
    keys = [m["key"] for m in c["measures"]]; assert len(set(keys)) == len(keys), c["id"]
    for m in c["measures"]:
        assert bool(m["metric"]) != bool(m["collect"]), (c["id"], m["key"])
        if m["metric"]: assert m["metric"] in H.SPECS, m["metric"]
        else: assert m["collect"] in S.COLLECT and m["source"] in S.SOURCE, (c["id"], m["key"])
assert S.BY_ID["orchestrator"]["gaps"] and S.BY_ID["inbox"]["gaps"] and not S.BY_ID["merge"]["gaps"]

# ---------- colours: worst of the measures ----------
def mk(**kw): return {k: {"c": c, "v": 1.0} for k, c in kw.items()}
mid = {"F3": "g", "F7": "g", "Q2": "g", "Q6": "g", "Q7": "g", "Q8": "g"}
sc = S.score(mk(**mid), [], T0)
assert sc["merge"]["c"] == "g" and sc["merge"]["worst"] in ("queue", "ci_time", "ci_fail", "flaky", "canary", "deploy"), sc["merge"]
sc = S.score(mk(**{**mid, "Q2": "y"}), [], T0); assert sc["merge"]["c"] == "y" and sc["merge"]["worst"] == "ci_fail", sc["merge"]
sc = S.score(mk(**{**mid, "Q2": "y", "Q8": "r", "F3": "n"}), [], T0); assert sc["merge"]["c"] == "r" and sc["merge"]["worst"] == "deploy", sc["merge"]
sc = S.score({}, [], T0)
assert all(s["c"] == "n" and s["arrow"] is None and s["worst"] is None for s in sc.values()), "no data at all: every component grey"
assert list(sc) == ids and all(set(s) == {"c", "arrow", "worst"} for s in sc.values())
# grey measures are ignored unless all are grey
sc = S.score({"I4": {"c": "g", "v": 10}}, [], T0); assert sc["pc"]["c"] == "g" and sc["orchestrator"]["c"] == "n"
# each component takes its colour from ITS metrics (one red metric per component, found by the table)
for c in S.COMPONENTS:
    mets = [m["metric"] for m in c["measures"] if m["metric"]]
    if not mets: continue
    sc = S.score({mets[0]: {"c": "r", "v": 9}, **{x: {"c": "g", "v": 1} for x in mets[1:]}}, [], T0)
    assert sc[c["id"]]["c"] == "r", c["id"]
    assert sum(1 for s in sc.values() if s["c"] == "r") == sum(1 for d in S.COMPONENTS if mets[0] in [m["metric"] for m in d["measures"]]), c["id"]
# a gap never turns a component red: components with gaps and one green metric stay green (gaps are not measures)
sc = S.score({"I4": {"c": "g", "v": 1}, "I3": {"c": "g", "v": 1}}, [], T0)
assert sc["orchestrator"]["c"] == "g" and S.BY_ID["orchestrator"]["gaps"] and sc["pc"]["c"] == "g"
assert not any(g in [m["key"] for m in S.BY_ID["orchestrator"]["measures"]] for g in ("handled", "routing"))
# a collector measure (no threshold) is grey: it alone never colours a component
ex = {"handoff": [], "events": [], "cache": {"open": [], "closed": []}}
sc = S.score({}, [], T0, ex); assert sc["inbox"]["c"] == "n", "collectors have no threshold of their own today"
sc = S.score({"I3": {"c": "y", "v": 2}}, [], T0, ex); assert sc["orchestrator"]["c"] == "y" and sc["orchestrator"]["worst"] == "context"

# ---------- arrows: this week against the 7-day baseline ----------
def roll(id, vals, now=T0):
    return [{"hour": now - (i + 1) * HR * 10, "id": id, "p50": v, "p95": v, "min": v, "max": v, "n": 12} for i, v in enumerate(vals)]
f3 = roll("F3", [40.0] * 6)                                                   # baseline 40 min, dir low (higher is worse)
a = lambda v, rows=f3, id="F3": S.score({id: {"c": "g", "v": v}}, rows, T0)["merge" if id == "F3" else "reviewers"]["arrow"]
assert a(40.0) == "same" and a(45.0) == "same", "inside max(25%, 5 min)"
assert a(60.0) == "down" and a(20.0) == "up", "worse / better by more than 25%"
assert a(50.0) == "same" and a(50.1) == "down", "the 25% edge: 40 x 1.25 = 50 (10 > the 5 min floor)"
small = roll("F3", [2.0] * 6)
assert a(4.0, small) == "same", "the absolute floor (5 min) holds a small baseline: 2 -> 4 is noise"
assert a(8.0, small) == "down"
assert a(60.0, roll("F3", [40.0] * 2)) is None, "fewer than 3 rollup hours = no baseline = no arrow"
# a metric whose HIGHER value is better: T1 merges per hour (dir high)
t1 = roll("T1", [3.0] * 6)
r = S.score({"T1": {"c": "g", "v": 1.0}}, t1, T0); assert r["merge"]["arrow"] is None   # T1 is not in the table: no component takes it
# measure level (Q1: share of passes, dir high set on the measure)
q1 = roll("Q1", [0.5] * 6)
assert S.score({"Q1": {"c": "g", "v": 0.3}}, q1, T0)["executor"]["arrow"] == "down"
assert S.score({"Q1": {"c": "g", "v": 0.8}}, q1, T0)["executor"]["arrow"] == "up"
assert S.score({"Q1": {"c": "g", "v": 0.55}}, q1, T0)["executor"]["arrow"] == "same"
# the component arrow: any worse measure wins over a better one
two = roll("F3", [40.0] * 6) + roll("Q2", [0.10] * 6)
r = S.score({"F3": {"c": "g", "v": 20.0}, "Q2": {"c": "g", "v": 0.4}}, two, T0)["merge"]; assert r["arrow"] == "down", r
r = S.score({"F3": {"c": "g", "v": 20.0}, "Q2": {"c": "g", "v": 0.10}}, two, T0)["merge"]; assert r["arrow"] == "up", r
# old rollup rows (older than 7 days) are not the baseline
old = [{"hour": T0 - 10 * DAY - i * HR, "id": "F3", "p50": 10.0} for i in range(6)]
assert a(60.0, old) is None

# ---------- collectors on fixtures ----------
tm = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
lo, hi = T0 - 7 * DAY, T0
hl = [f"{tm(T0 - DAY)} save orchestrator: ok", f"{tm(T0 - 2 * DAY)} save inspector: ok", f"{tm(T0 - 3 * DAY)} save orchestrator: cannot read state/roles",
      f"{tm(T0 - 9 * DAY)} save orchestrator: ok", f"{tm(T0 - DAY)} gh api repos [app] exit 1: x", "garbage"]
assert S.handoff_saves(hl, lo, hi, "orchestrator") == 2 and S.handoff_saves(hl, lo, hi, "inspector") == 1 and S.handoff_saves(hl, lo - 7 * DAY, lo, "orchestrator") == 1
assert S.handoff_saves(None, lo, hi, "orchestrator") is None
assert S.actions_done([f"{tm(T0 - HR)} Q3 rerun-tests ok", f"{tm(T0 - 8 * DAY)} Q3 rerun-tests ok"], lo, hi) == 1
bc = [f"{tm(T0 - HR)} health.beat is 20 min old", f"{tm(T0 - HR)} watchdog.beat is 9 min old (the watchdog loop hung); restarted it once",
      f"{tm(T0 - 2 * HR)} watchdog.beat is 9 min old (the watchdog loop hung); restart FAILED (rc 1)"]
assert S.beatcheck_restarts(bc, lo, hi) == 2
evs = [{"ts": T0 - HR, "kind": "tell", "role": "orchestrator"}, {"ts": T0 - 2 * HR, "kind": "tell", "role": "orchestrator"}, {"ts": T0 - HR, "kind": "answer", "role": "orchestrator"},
       {"ts": T0 - 20 * DAY, "kind": "tell", "role": "orchestrator"}]
assert S.events_count(evs, lo, hi, "tell", "orchestrator") == 2 and S.events_count(evs, lo, hi, "answer") == 1 and S.events_count(None, lo, hi, "tell") is None
st_ = [{"ts": T0 - HR, "event": "start"}, {"ts": T0 - HR, "event": "parked"}, {"ts": T0 - HR, "event": "blocked"}, {"ts": T0 - 9 * DAY, "event": "start"}]
assert S.stat_events(st_, lo, hi, ["start"]) == 1 and S.stat_events(st_, lo, hi, ["parked", "blocked"]) == 2
assert S.alerts_sent({"items": {"a|x": {"last": T0 - HR}, "b|y": {"last": T0 - 30 * DAY}}}, lo, hi) == 1 and S.alerts_sent(None, lo, hi) is None
rate = [f"{T0 - 3 * HR} normal 90% app=4000/5000 readers: runner=30 lanes=20 [304: runner=9]", f"{T0 - 2 * HR} normal 90% app=4000/5000 readers: runner=30 lanes=40",
        f"{T0 - 9 * DAY} normal 90% x readers: runner=999"]
assert S.gh_calls_per_hour(rate, lo, hi) == 120.0, S.gh_calls_per_hour(rate, lo, hi)     # 50 + 70 calls over the 1 h between the first and last line (the 304 group is not counted)
assert S.gh_calls_per_hour([], lo, hi) is None
cache = {"open": [{"number": 1, "title": "Owner report 12 Nov", "createdAt": "2027-01-15T07:00:00Z", "labels": [{"name": "needs-info"}]},
                  {"number": 2, "title": "x", "createdAt": "2027-01-10T07:00:00Z", "labels": []}],
         "closed": [{"number": 3, "title": "dup", "createdAt": "2027-01-14T07:00:00Z", "closedAt": "2027-01-15T01:00:00Z", "labels": [{"name": "wontfix"}]},
                    {"number": 4, "title": "ok", "createdAt": "2027-01-01T07:00:00Z", "closedAt": "2027-01-02T01:00:00Z", "labels": []}]}
tc = H.iso("2027-01-15T12:00:00Z")
assert S.issues_created(cache, tc - 7 * DAY, tc) == 3 and S.owner_report_issues(cache, tc - 7 * DAY, tc) == 1
assert S.closed_dup(cache, tc - 7 * DAY, tc) == 1 and S.needs_info_open(cache, 0, 1) == 1 and S.issues_created({}, 0, 1) is None
assert S.usage_share({"rows": [{"entity": "orchestrator", "day_pct": 7.5}, {"entity": "orchestrator/x", "day_pct": 2.5}, {"entity": "inbox", "day_pct": 9}]}, 0, 1, "orchestrator") == 10.0
assert S.usage_share(None, 0, 1, "inbox") is None

# collector measures get their arrow from this week vs the week before (restarts: dir low)
hl2 = [f"{tm(T0 - i * HR)} save orchestrator: ok" for i in range(1, 11)] + [f"{tm(T0 - 8 * DAY - i * HR)} save orchestrator: ok" for i in range(1, 3)]
r = S.details({}, [], T0, {"handoff": hl2})["orchestrator"]["restarts"]; assert r["v"] == 10 and r["arrow"] == "down" and r["c"] == "n", r
hl3 = [f"{tm(T0 - i * HR)} save orchestrator: ok" for i in range(1, 3)] + [f"{tm(T0 - 8 * DAY - i * HR)} save orchestrator: ok" for i in range(1, 3)]
assert S.details({}, [], T0, {"handoff": hl3})["orchestrator"]["restarts"]["arrow"] == "same"
assert S.score({}, [], T0, {"handoff": hl2})["orchestrator"]["arrow"] == "down" and S.score({}, [], T0, {"handoff": hl2})["orchestrator"]["c"] == "n"
# a snapshot (trend False) and a neutral count (no dir) have no arrow
r = S.details({}, [], T0, {"events": evs})["orchestrator"]["notes"]; assert r["v"] == 2 and r["arrow"] is None
assert S.details({}, [], T0, {"alerts": {"items": {"a|x": {"last": T0 - HR}}}})["watchdog"]["alarms"]["arrow"] is None
# a collector that raises is grey, never an error
assert S.score({}, [], T0, {"handoff": 5, "cache": "x", "events": [1, 2]})["orchestrator"]["c"] == "n"

# ---------- load_extra on a real (temp) runs dir ----------
rd = Path(tempfile.mkdtemp(prefix="rd-"))
assert all(v is None for v in S.load_extra(rd).values()), "nothing on disk = every source None = grey"
(rd / "health").mkdir(); (rd / "handoff.log").write_text(hl[0] + "\n", encoding="utf-8"); (rd / "alerts.json").write_text("{bad", encoding="utf-8")
(rd / "health" / "events.jsonl").write_text(json.dumps(evs[0]) + "\n", encoding="utf-8"); (rd / "stats.jsonl").write_text(json.dumps(st_[0]) + "\n", encoding="utf-8")
x = S.load_extra(rd); assert x["handoff"] == [hl[0]] and x["alerts"] is None and x["events"] == [evs[0]] and x["stats"] == [st_[0]]

# ---------- the weekly line ----------
def sc_(**kw): return {k: {"c": c, "arrow": ar, "worst": None} for k, (c, ar) in kw.items()}
prev = sc_(orchestrator=("g", "same"), runner=("y", "same"), pc=("g", "same"), github=("r", "same"))
assert S.weekly_line(sc_(orchestrator=("y", "same"), runner=("y", "same"), pc=("g", "same"), github=("r", "same")), prev) == "רכיבים שהידרדרו: Orchestrator."
assert S.weekly_line(sc_(orchestrator=("g", "same"), runner=("g", "same"), pc=("g", "same"), github=("y", "same")), prev) == "רכיבים שהשתפרו: Runner, GitHub budget."
assert S.weekly_line(sc_(orchestrator=("r", "same"), runner=("g", "same"), pc=("g", "same"), github=("r", "same")), prev) == "רכיבים שהידרדרו: Orchestrator; השתפרו: Runner."
assert S.weekly_line(prev, prev) == "רכיבי המערכת: ללא שינוי מהשבוע שעבר."
assert S.weekly_line(sc_(pc=("n", None)), sc_(pc=("n", None))) == "רכיבי המערכת: ללא שינוי מהשבוע שעבר.", "grey to grey: nothing moved"
# same colour: the arrow decides (a grey component with an arrow counts too)
assert S.weekly_line(sc_(orchestrator=("g", "down")), sc_(orchestrator=("g", "same"))) == "רכיבים שהידרדרו: Orchestrator."
assert S.weekly_line(sc_(inbox=("n", "up")), sc_(inbox=("n", "same"))) == "רכיבים שהשתפרו: Inbox."
# no scorecard from last week yet: the arrows only
assert S.weekly_line(sc_(pc=("g", "down"), runner=("g", "same")), None) == "רכיבים שהידרדרו: PC."
assert S.weekly_line({}, {}) == "רכיבי המערכת: ללא שינוי מהשבוע שעבר."
assert not re.search(r"[֑-ׇ]", S.weekly_line(prev, prev)), "no nikud needed"

# ---------- weekly_due: Sunday from 08:00 Israel time, once per Israel date ----------
import israel_time as IT
def at(y, mo, d, h, mi=0):
    """A unix time whose Israel clock reads this (found by search, no tz database needed)."""
    t = int(time.mktime((y, mo, d, 0, 0, 0, 0, 0, 0))) - 20 * HR
    while True:
        n = IT.now_il(t)
        if (n.year, n.month, n.day, n.hour, n.minute) == (y, mo, d, h, mi): return t
        t += 60
SUN = (2027, 1, 17); assert IT.now_il(at(*SUN, 12)).weekday() == 6, "2027-01-17 is a Sunday"
st = {}
assert not S.weekly_due(at(*SUN, 7, 59), st), "before 08:00"
assert S.weekly_due(at(*SUN, 8, 0), st) and S.weekly_due(at(*SUN, 23, 30), st)
assert not S.weekly_due(at(2027, 1, 18, 9), st) and not S.weekly_due(at(2027, 1, 16, 9), st), "Monday and Saturday"
assert not any(S.weekly_due(at(2027, 1, d, 9), st) for d in (11, 12, 13, 14, 15)), "no other weekday"
assert S.weekly_due(at(2027, 1, 24, 9), st), "the next Sunday"
tt = at(*SUN, 8, 5)
line = S.weekly(tt, st, {"I4": {"c": "g", "v": 10}}, [], {})
assert line == "רכיבי המערכת: ללא שינוי מהשבוע שעבר." and st["weekly_day"] == "2027-01-17" and st["week_score"]["pc"]["c"] == "g"
assert not S.weekly_due(tt + 3600, st) and S.weekly(tt + 3600, st, {}, [], {}) is None, "once per Israel date"
assert st["week_score"]["pc"]["c"] == "g", "not overwritten when not due"
nxt = at(2027, 1, 24, 9)
line = S.weekly(nxt, st, {"I4": {"c": "r", "v": 99}}, [], {})
assert line == "רכיבים שהידרדרו: PC." and st["week_score"]["pc"]["c"] == "r" and st["weekly_day"] == "2027-01-24", line
json.dumps(st)

# ---------- the event line ----------
rn = Path(tempfile.mkdtemp(prefix="ev-"))
assert S.event("tell", "orchestrator", now=T0, runs=rn) is True
assert S.event("answer", "orchestrator", now=T0 + 5, runs=rn)
rows = H.read_rows(rn / "health" / "events.jsonl")
assert rows == [{"ts": T0, "kind": "tell", "role": "orchestrator"}, {"ts": T0 + 5, "kind": "answer", "role": "orchestrator"}], rows
assert set(rows[0]) == {"ts", "kind", "role"}, "no text of the note"
S.event("tell", "orchestrator", now=T0 + 40 * DAY, runs=rn)           # the two old lines are older than 30 days now
rows = H.read_rows(rn / "health" / "events.jsonl"); assert rows == [{"ts": T0 + 40 * DAY, "kind": "tell", "role": "orchestrator"}], rows
S.event("tell", "orchestrator", now=T0 + 40 * DAY + 5 * DAY, runs=rn)
assert len(H.read_rows(rn / "health" / "events.jsonl")) == 2, "recent lines are kept"
bad = Path(tempfile.mkdtemp(prefix="bad-")) / "afile"; bad.write_text("x");
assert S.event("tell", "orchestrator", now=T0, runs=bad) is False, "a bad dir: no exception, False"          # `afile/health` cannot be created
assert S.event("tell", "orchestrator", now="not a time", runs=rn) is False
# the default dir (RUNNER_RUNS) is what the readers use
S.event("tell", "orchestrator", now=T0)
assert S.load_extra()["events"] == [{"ts": T0, "kind": "tell", "role": "orchestrator"}]

# ---------- the watchdog hook: tell() writes ONE event line, a broken counter never breaks tell ----------
src = Path(__file__).with_name("watchdog.py").read_text(encoding="utf-8")
m = re.search(r"def tell\(text\):.*?\n    return rc\n", src, re.S)
assert m and re.search(r"try: import health_score; health_score\.event\(\"tell\", \"orchestrator\"\)\n\s+except Exception: pass", m[0]), "the hook is in tell() inside try/except"
oq = Path(__file__).with_name("owner_q.py").read_text(encoding="utf-8")
assert re.search(r"try: import health_score; \[health_score\.event\(\"answer\", \"orchestrator\"\) for _ in new\][^\n]*\n\s+except Exception: pass", oq), "the owner answers hook"
os.environ["RUNNER_RUNS"] = rd2 = tempfile.mkdtemp(prefix="wd-")
import notes
import watchdog as W
H.RUNS = S.RUNS = Path(rd2)                                              # the modules read the env once at import: point them at this dir
_note, _log = notes.note, W.log
try:
    notes.note = lambda text, send: 0; W.log = lambda m: None
    assert W.tell("one note") == 0
    evl = H.read_rows(Path(rd2) / "health" / "events.jsonl")
    assert len(evl) == 1 and evl[0]["kind"] == "tell" and evl[0]["role"] == "orchestrator" and "one note" not in json.dumps(evl), evl
    notes.note = lambda text, send: 1                                   # a note that could not be sent is not counted
    assert W.tell("failed note") == 1 and len(H.read_rows(Path(rd2) / "health" / "events.jsonl")) == 1
    notes.note = lambda text, send: 0
    _ev = S.event; S.event = lambda *a, **k: 1 / 0                      # the counter breaks: tell still returns its result
    try: assert W.tell("x") == 0
    finally: S.event = _ev
finally: notes.note, W.log = _note, _log

# ---------- #1224 review: the Watchdog loop time = ONE number written by watchdog.tick(), read as a measure ----------
assert not any("loop time" in g for g in S.BY_ID["watchdog"]["gaps"]), "loop time is a measure, not a gap"
assert any(m["key"] == "loop" and m["collect"] == "tick_seconds" for m in S.BY_ID["watchdog"]["measures"])
rt = Path(tempfile.mkdtemp(prefix="tick-"))
assert S.load_extra(rt)["tick"] is None and S.details({}, [], T0, S.load_extra(rt))["watchdog"]["loop"]["v"] is None, "no file = grey"
assert S.write_tick(12.345, now=T0 - 60, runs=rt) is True
assert json.loads((rt / "health" / "tick.json").read_text()) == {"ts": T0 - 60, "s": 12.35}
lp = S.details({}, [], T0, S.load_extra(rt))["watchdog"]["loop"]
assert lp == {"v": 12.3, "c": "n", "arrow": None}, lp
S.write_tick(3.0, now=T0, runs=rt)                                       # overwritten each pass: one number
assert S.details({}, [], T0 + 1, S.load_extra(rt))["watchdog"]["loop"]["v"] == 3.0
assert S.details({}, [], T0 + 8 * DAY, S.load_extra(rt))["watchdog"]["loop"]["v"] is None, "a stale file (watchdog stopped) = grey"
assert S.write_tick("x", now=T0, runs=rt) is False and S.write_tick(1, runs=bad) is False, "never raises"
tsrc = src.split("def tick():", 1)[1].split("\ndef ", 1)[0]
assert re.search(r"t0 = time\.time\(\)", tsrc) and re.search(r"try: import health_score; health_score\.write_tick\(time\.time\(\) - t0[^\n]*\)[^\n]*\n\s+except Exception: pass", tsrc), "tick() writes its duration"
W.R.RUNS = Path(rd2)
_steps = W.step
try:
    W.step = lambda *a, **k: None                                       # every step skipped: only the frame of tick() runs
    W.tick()
    tk = json.loads((Path(rd2) / "health" / "tick.json").read_text())
    assert isinstance(tk["s"], float) and 0 <= tk["s"] < 60 and abs(tk["ts"] - time.time()) < 60, tk
finally: W.step = _steps

# ---------- --text and the unknown flag ----------
import subprocess, sys
env = {**os.environ, "RUNNER_RUNS": tempfile.mkdtemp(prefix="txt-")}
hd = Path(env["RUNNER_RUNS"]) / "health"; hd.mkdir()
(hd / "state.json").write_text(json.dumps({"metrics": {"I4": {"c": "y", "v": 80.0, "since": 1}, "F3": {"c": "g", "v": 20.0, "since": 1}}}), encoding="utf-8")
r = subprocess.run([sys.executable, str(Path(S.__file__)), "--text"], env=env, capture_output=True, text=True)
assert r.returncode == 0 and r.stdout.splitlines()[0].startswith("scorecard: yellow") and len(r.stdout.splitlines()) == 13, r.stdout + r.stderr
assert re.search(r"^PC\s+\[y\] -\s+worst: load", r.stdout, re.M) and re.search(r"^Merge path.*\[g\]", r.stdout, re.M), r.stdout
for args in (["--bogus"], [], ["--text", "x"]):
    assert subprocess.run([sys.executable, str(Path(S.__file__))] + args, env=env, capture_output=True, text=True).returncode == 2, args
print("test_health_score ok")

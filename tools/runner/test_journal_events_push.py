#!/usr/bin/env python3
"""#3736 the console diary, PC side: the watchdog tick that sends NEW journal events every minute, in batches, to the console's `events` table (journal_view.events_tick).
 (1) only new events go (a cursor on the append order, kept in journal_view.json: an old file without it still loads), at most 200 a batch, none twice, `sample` events and events older than 14 days never;
 (2) a failed push keeps the cursor (the same events go again), a backfilled event (old event time, appended now) still goes;
 (3) no play data: an event with a private name, an email or a secret is not sent, a question event goes without its detail; nothing leaves without the names list (scrub.require);
 (4) the daily purge flag goes once a day; the first run sends only the last 48 h;
 (5) the free-tier write and read budget is written in d1_budget.json (`events`) and checked here against the limits of the worker and the real arithmetic.
Run: python3 tools/runner/test_journal_events_push.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, re, shutil, sys
from pathlib import Path
import factory_journal as J, journal_view as JV

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NOW = 1_800_000_000
C = {"url": "https://c.test", "push_key": "pk", "read_key": "rk"}

def reset():
    shutil.rmtree(os.path.join(TMP, "journal"), ignore_errors=True)
    for f in ("journal_state.json", "journal_view.json"):
        try: os.remove(os.path.join(TMP, f))
        except OSError: pass

class Site:
    """a fake console: records every request, dedupes by id like the real table, can fail."""
    def __init__(self): self.reqs, self.ids, self.code = [], set(), 200
    def http(self, method, url, key, body=None):
        assert url == "https://c.test/api/console/events" and key == "pk" and method == "POST", (method, url, key)
        self.reqs.append(body)
        if self.code != 200: return self.code, {}
        new = [e for e in body["events"] if e["id"] not in self.ids]; self.ids |= {e["id"] for e in body["events"]}
        return 200, {"ok": True, "added": len(new), "dup": len(body["events"]) - len(new), "skipped": 0}

def add(n, now, **kw):
    """append one event with the append clock `now` (the id carries it) and the event time kw['ts'] (default: now)."""
    o = dict(source="runner", event="work_started", severity="info", task=100 + n, correlation_id=f"c{n}", runs=TMP, now=now)
    o.update(kw); return J.append(**o)

def tick(site, now, **kw): return JV.events_tick(now=now, c=C, http=site.http, runs=TMP, projects=kw.pop("projects", None), **kw)

# ---- 1. new events only, in batches, none twice
reset(); s = Site()
for i in range(3): add(i, NOW - 600 + i, ts=NOW - 600 + i)
add(9, NOW - 500, event="sample", task=None, correlation_id="s1", detail={"workers": 1})
assert tick(s, NOW) is False
b = s.reqs[0]["events"]
assert [e["k"] for e in b] == [100, 101, 102], f"the 3 events, no sample: {b}"
e0 = b[0]; assert set(e0) >= {"id", "t", "s", "v", "e", "c", "k"} and e0["s"] == "runner" and e0["v"] == "info" and e0["e"] == "work_started" and isinstance(e0["t"], int), e0
assert s.reqs[0].get("purge") is True, "the first run asks for the daily purge once"
n = len(s.reqs); assert tick(s, NOW + 30) is False and len(s.reqs) == n, "less than a minute later: nothing is sent"
assert tick(s, NOW + 61) is False and len(s.reqs) == n, "a minute later with no new event and no purge due: no request at all"
add(10, NOW + 70, ts=NOW + 70); assert tick(s, NOW + 125) is False
assert [e["k"] for e in s.reqs[-1]["events"]] == [110] and not s.reqs[-1].get("purge"), "only the new event goes, no purge again within the day"
assert len(s.ids) == 4

# ---- 1b. batches of at most 200 (the worker refuses more)
reset(); s = Site()
for i in range(250): add(i, NOW - 1000 + i, ts=NOW - 1000 + i, correlation_id=f"b{i}")
tick(s, NOW); tick(s, NOW + 61)
assert [len(r["events"]) for r in s.reqs] == [200, 50] and len(s.ids) == 250, [len(r["events"]) for r in s.reqs]

# ---- 2. a failed push keeps the cursor; a backfilled event (old event time, appended now) still goes; an event older than 14 days never
reset(); s = Site(); s.code = 500
add(1, NOW - 100, ts=NOW - 100)
assert tick(s, NOW) is True and len(s.reqs) == 1
s.code = 200; assert tick(s, NOW + 61) is False and [e["k"] for e in s.reqs[-1]["events"]] == [101], "the same event goes again after the failure"
add(2, NOW + 100, ts=NOW - 5 * 86400, correlation_id="old5")      # a merge found late: dated 5 days back, appended now
add(3, NOW + 101, ts=NOW - 20 * 86400, correlation_id="old20")     # older than the 14 days the console keeps
assert tick(s, NOW + 130) is False
assert [e["c"] for e in s.reqs[-1]["events"]] == ["old5"], s.reqs[-1]["events"]

# ---- 2b. #6164 one request a minute carries all the minute's events (the watchdog passes every ~20 s), and a failed or unanswered push loses none
reset(); s = Site()
assert tick(s, NOW) is False; s.reqs.clear()                                # the first run (its purge) is done
for k in range(1, 16):                                                     # 5 minutes: a pass every 20 s, 4 new events before each
    for j in range(4): add(k * 10 + j, NOW + k * 20 - 5 + j, correlation_id=f"m{k}-{j}")
    assert tick(s, NOW + k * 20) is False
    assert len(s.reqs) == k // 3, f"unexpected request count at {k * 20}s"
assert [len(r["events"]) for r in s.reqs] == [12] * 5, f"60 events in 5 minutes = 5 requests, not 60: {[len(r['events']) for r in s.reqs]}"
reset(); s = Site(); want = {add(i, NOW - 1000 + i, ts=NOW - 1000 + i, correlation_id=f"f{i}")["id"] for i in range(250)}      # more than one batch
def lost_answer(*a): Site.http(s, *a); return 0, None                       # the console stored the batch, its answer never came
def broken(*a): raise OSError("connection reset")
for k, http in enumerate([lambda *a: (503, {"error": "console"}), broken, lost_answer]):
    assert JV.events_tick(now=NOW + k * 20, c=C, http=http, runs=TMP) is True, "a failed push says so"
    assert {e["id"] for e in J.read(since=NOW - 2000, runs=TMP)} == want, "the full log stays local during failed pushes"
assert tick(s, NOW + 60) is False and tick(s, NOW + 121) is False and tick(s, NOW + 182) is False
assert s.ids == want, "every event is in the diary after the failures"
assert {e["id"] for e in J.read(since=NOW - 2000, runs=TMP)} == want, "the full log stays on this machine, sent or not"

# ---- 3. no play data, no kid name, no question text
reset(); s = Site()
add(1, NOW - 50, ts=NOW - 50)
add(2, NOW - 49, ts=NOW - 49, event="owner_question", task=9, detail={"gate": "x", "kind": "merge"})
add(3, NOW - 48, ts=NOW - 48, event="owner_answer", task=9, detail={"via": "console"})
with open(J.store_path(TMP), "a", encoding="utf-8") as f:       # lines the writer would have refused: written raw, as a damaged or hand-edited store
    for i, d in enumerate([{"note": "Zzkidname played"}, {"note": "a.b@example.com"}, {"note": "key sk-abcdefghijkl1234"}]):
        f.write(json.dumps({"id": f"{int((NOW - 40 + i) * 1000):x}-feedbee{i}", "ts": NOW - 40 + i, "source": "runner", "severity": "info", "event": "work_started", "correlation_id": f"bad{i}", "task": 500 + i, "detail": d}) + "\n")
assert tick(s, NOW) is False
sent = s.reqs[0]["events"]; txt = json.dumps(sent)
assert [e["c"] for e in sent if e["e"] == "work_started"] == ["c1"], f"the three bad events stay home: {sent}"
assert "Zzkidname" not in txt and "example.com" not in txt and "sk-abc" not in txt
assert all("d" not in e for e in sent if e["e"] in ("owner_question", "owner_answer")), "a question or answer event goes without its detail"
# nothing leaves without the names list (#876)
reset(); s = Site(); add(1, NOW - 50, ts=NOW - 50)
import scrub
orig = scrub.require
def no_names(): raise RuntimeError("no names list")
scrub.require = no_names
try: r = tick(s, NOW)
finally: scrub.require = orig
assert r is True and s.reqs == [], "no names list = nothing is sent"

# ---- 4. the first run sends the last 48 h only; the purge flag goes once a day
reset(); s = Site()
add(1, NOW - 3 * 86400, ts=NOW - 3 * 86400, correlation_id="three_days")      # appended 3 days ago, never sent: not a backfill of 14 days (the write budget)
add(2, NOW - 3600, ts=NOW - 3600, correlation_id="hour")
tick(s, NOW); assert [e["c"] for e in s.reqs[0]["events"]] == ["hour"] and s.reqs[0].get("purge") is True
tick(s, NOW + 3600); assert all(not r.get("purge") for r in s.reqs[1:]), "no second purge within the day"
r0 = len(s.reqs); tick(s, NOW + 86400 + 5); assert len(s.reqs) == r0 + 1 and s.reqs[-1] == {"events": [], "purge": True}, "a day later: the purge alone, even with no new event"

# ---- 5. the project of an event: the registry's label rule, the default for task-less events, none when the task is not known
reset(); s = Site()
add(1, NOW - 50, ts=NOW - 50, task=700, correlation_id="p-game"); add(2, NOW - 49, ts=NOW - 49, task=701, correlation_id="p-infra"); add(3, NOW - 48, ts=NOW - 48, task=None, event="pc_down", source="watchdog", correlation_id="p-none"); add(4, NOW - 47, ts=NOW - 47, task=702, correlation_id="p-unknown")
items = {"700": {"title": "Fix the map", "labels": ["pack", "P2"]}, "701": {"title": "Tune the runner", "labels": ["P1"]}}
tick(s, NOW, items=items, projects=({"game": {"kind": "game", "labels": ["pack"]}, "infra": {"kind": "infra", "labels": []}}, "infra"))
by = {e["c"]: e for e in s.reqs[0]["events"]}
assert by["p-game"]["p"] == "game" and by["p-game"]["ti"] == "Fix the map", by["p-game"]
assert by["p-infra"]["p"] == "infra" and by["p-infra"]["ti"] == "Tune the runner"
assert by["p-none"]["p"] == "infra" and "ti" not in by["p-none"], "an event with no task is a factory event: the default project"
assert "p" not in by["p-unknown"], "a task the cache does not know: the project is unknown, not guessed"

# ---- 6. the reader: appended_after finds events by append order, in rotated files too
reset()
for i in range(5): add(i, NOW - 100000 + i * 10, ts=NOW - 100000 + i * 10, correlation_id=f"r{i}", segment_bytes=300)
got = J.read(appended_after=int((NOW - 100000 + 20) * 1000), runs=TMP)
assert sorted(e["correlation_id"] for e in got) == ["r2", "r3", "r4"], [e["correlation_id"] for e in got]

# ---- 7. the old state file (no `events` key) still loads, and the snapshot keeps its own keys
reset(); (Path(TMP) / "journal_view.json").write_text(json.dumps({"digest": "x", "at": 5, "bytes": 9}), encoding="utf-8")
s = Site(); add(1, NOW - 50, ts=NOW - 50); assert tick(s, NOW) is False and len(s.reqs) == 1
st = json.loads((Path(TMP) / "journal_view.json").read_text(encoding="utf-8")); assert st["digest"] == "x" and st["events"]["ms"] > 0

# ---- 7b. #5818 the daily cap (UTC day, the day of the D1 limit): past EVENTS_DAY_INFO only problems (warn and up) go, past EVENTS_DAY nothing; a skipped event is not sent later, the next day starts anew
reset(); s = Site(); d0 = NOW - NOW % 86400 + 3600; _cap = (JV.EVENTS_DAY, JV.EVENTS_DAY_INFO); JV.EVENTS_DAY, JV.EVENTS_DAY_INFO = 5, 3
try:
    logs = []; CM_log, JV.CM.log = JV.CM.log, logs.append
    for i in range(6): add(i, d0 + i, ts=d0 + i, correlation_id=f"i{i}")
    for i in range(3): add(10 + i, d0 + 10 + i, ts=d0 + 10 + i, correlation_id=f"w{i}", severity="warn")
    assert tick(s, d0 + 60) is False and [e["c"] for e in s.reqs[-1]["events"]] == ["i0", "i1", "i2", "w0", "w1"], s.reqs[-1]
    assert sum("daily cap" in l for l in logs) == 1, logs
    add(20, d0 + 100, ts=d0 + 100, correlation_id="late", severity="warn"); n = len(s.reqs)
    assert tick(s, d0 + 130) is False and len(s.reqs) == n and sum("daily cap" in l for l in logs) == 1, "the cap is reached: no request, one log line a day"
    add(21, d0 + 86400, ts=d0 + 86400, correlation_id="next"); assert tick(s, d0 + 86460) is False
    assert [e["c"] for e in s.reqs[-1]["events"]] == ["next"], s.reqs[-1]
    reset(); s = Site(); s.code = 503; add(1, d0, ts=d0); tick(s, d0 + 60); s.code = 200; tick(s, d0 + 130)
    assert JV._load(Path(TMP))["events"]["sent"] == 1, "a failed push does not use the cap up"
finally: JV.EVENTS_DAY, JV.EVENTS_DAY_INFO = _cap; JV.CM.log = CM_log

# ---- 7c. #5998 the console enforces the cap for all pushers: rows it refuses (`capped`) are passed by the cursor, not retried, and logged once a day
reset(); s = Site(); d0 = NOW - NOW % 86400 + 3600
def full(*a): Site.http(s, *a); return 200, {"ok": True, "added": 0, "dup": 0, "skipped": 0, "capped": len(a[3]["events"])}
logs = []; CM_log, JV.CM.log = JV.CM.log, logs.append
try:
    for k, t in enumerate((d0, d0 + 100)):
        add(k, t, ts=t, correlation_id=f"full{k}")
        assert JV.events_tick(now=t + 60, c=C, http=full, runs=TMP) is False, "a refusal for the cap is not a failed push"
    assert [[e["c"] for e in r["events"]] for r in s.reqs] == [["full0"], ["full1"]], "a refused row is not sent again"
    assert sum("console refused" in l for l in logs) == 1, logs
    add(2, d0 + 86400, ts=d0 + 86400, correlation_id="full2"); assert JV.events_tick(now=d0 + 86460, c=C, http=full, runs=TMP) is False
    assert sum("console refused" in l for l in logs) == 2, ("one line a day", logs)
finally: JV.CM.log = CM_log
assert {e["correlation_id"] for e in J.read(since=d0 - 100, runs=TMP)} == {"full0", "full1", "full2"}, "a refused row stays in this machine's journal"
assert (JV.EVENTS_DAY, JV.EVENTS_DAY_INFO) == tuple(int(re.search(n + r"=(\d+)", (ROOT / "tools/console/console_part.js").read_text(encoding="utf-8"))[1]) for n in ("CON_EVT_DAY", "CON_EVT_DAY_INFO")), "#5998 the server holds the same two numbers"

# the migration really has the four indexes the budget counts (kind+ts and project+ts carry the chip and project filters: no table scan)
mig = (ROOT / "tools/console/migrations/0015_events.sql").read_text(encoding="utf-8")
assert len(re.findall(r"CREATE INDEX IF NOT EXISTS", mig)) == 5 and "events(severity,ts)" in mig and "events(kind,ts)" in mig and "events(project,ts)" in mig and "events(issue,ts)" in mig and "events(ts)" in mig, mig
# ---- 8. the D1 budget (free tier: 100 000 rows written and 5 000 000 rows read a day) is written in d1_budget.json and the limits are the worker's
B = json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))["events"]
src = (ROOT / "tools/console/console_part.js").read_text(encoding="utf-8")
cj = lambda n: int(re.search(n + r"=(\d+)", src).group(1))
assert B["batch"] == JV.EVENTS_BATCH == cj("CON_EVT_BATCH") and B["page"] == cj("CON_EVT_PAGE") and B["keep_days"] == JV.EVENTS_KEEP_DAYS == cj("CON_EVT_KEEP_DAYS") and B["cache_s"] == cj("CON_EVT_CACHE_S"), (B, JV.EVENTS_BATCH)
a, F = B["assume"], B["free_tier"]
per_event = 1 + a["index_rows_per_event"]                                  # the row and its index entries all count as rows written
assert a["events_per_day"] == JV.EVENTS_DAY and JV.EVENTS_DAY_INFO < JV.EVENTS_DAY, "#5818 the budget is the cap the push keeps, not a guess"
import sqlite3; _db = sqlite3.connect(":memory:"); _db.executescript(mig)
assert a["index_rows_per_event"] == _db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND tbl_name='events'").fetchone()[0], "#5818 every index counts, also the one SQLite makes for the TEXT key"
# #6164 the measured rows written per event: the same one by one and in a batch (each row and each index entry counts), so only fewer rows or fewer indexes lower it
M = B["measured_rows_per_event"]
assert M["one_by_one"] == M["batch"] == per_event == 7, M
assert M["proposal"]["minute_row"] < M["batch"] and M["says"].startswith("batching does not lower"), M
writes = a["events_per_day"] * per_event * 2                               # written once, deleted once by the daily purge
assert writes <= 0.7 * F["rows_written_per_day"], f"{writes} rows written a day is over 70% of the free tier (the rest of the console writes too)"
assert a["events_per_day"] <= JV.EVENTS_BATCH * (86400 // JV.EVENTS_EVERY_S), "the batches can carry that many events a day"
reads = (a["paged_reads_per_day"] + a["chip_reads_per_day"]) * B["page"] + a["text_scans_per_day"] * a["events_per_day"] * B["keep_days"]       # a word search reads the whole window: one row per kept event
assert reads <= 0.5 * F["rows_read_per_day"], f"{reads} rows read a day is over 50% of the free tier"
assert B["page"] <= 100
print("ok test_journal_events_push")

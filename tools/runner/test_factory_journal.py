#!/usr/bin/env python3
"""#2757 factory journal 1/5: one append-only event history, one writer, one reader. Synthetic data only.
Seams (public API only): append(), read(), and the store file as the size cap shows it.
Run: python3 tools/runner/test_factory_journal.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp(prefix="journal-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_journal as J

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

def refused(**kw):
    try: J.append(**kw)
    except J.Refused: return True
    return False

# --- Acceptance 1: one append-only timestamped history; each event has source, severity, event time, correlation id
t0 = time.time()
e = J.append(source="runner", event="lane_started", severity="info", worker="w1", task=9001, detail={"lane": "pack"})
check(e["source"] == "runner" and e["severity"] == "info" and e["event"] == "lane_started", "event keeps source/severity/event: %r" % e)
check(isinstance(e.get("ts"), (int, float)) and t0 - 1 <= e["ts"] <= time.time() + 1, "event time is set (now): %r" % e)
check(isinstance(e.get("correlation_id"), str) and len(e["correlation_id"]) >= 8, "a correlation id is generated: %r" % e)
e2 = J.append(source="watchdog", event="alarm", severity="error", correlation_id=e["correlation_id"], task=9001)
check(e2["correlation_id"] == e["correlation_id"], "a given correlation id is kept")
e3 = J.append(source="runner", event="lane_done", ts=t0 + 5, task=9002)
check(e3["ts"] == t0 + 5 and e3["severity"] == "info", "an explicit event time is kept; default severity info")
lines = (RUNS / "journal" / "events.jsonl").read_text(encoding="utf-8").splitlines()
check(len(lines) == 3 and json.loads(lines[0])["event"] == "lane_started" and json.loads(lines[2])["event"] == "lane_done", "append-only, in order, one JSON per line")
check(all({"source", "severity", "ts", "correlation_id", "event"} <= set(json.loads(l)) for l in lines), "every stored event has the four required fields")
check(refused(source="", event="x"), "empty source refused")
check(refused(source="runner", event=""), "empty event refused")
check(refused(source="runner", event="x", severity="loud"), "unknown severity refused")
check(len((RUNS / "journal" / "events.jsonl").read_text(encoding="utf-8").splitlines()) == 3, "a refused event is not stored")

# --- Acceptance 3: reader filters by time, source, severity, worker, task, event
ev = lambda **kw: [x["event"] for x in J.read(**kw)]
check(ev() == ["lane_started", "alarm", "lane_done"], "read() returns all, oldest first: %r" % ev())
check(ev(source="watchdog") == ["alarm"], "filter by source")
check(ev(severity="error") == ["alarm"], "filter by severity")
check(ev(min_severity="info") == ["lane_started", "alarm", "lane_done"] and ev(min_severity="warn") == ["alarm"], "min_severity")
check(ev(worker="w1") == ["lane_started"], "filter by worker")
check(ev(task=9001) == ["lane_started", "alarm"] and ev(task=9002) == ["lane_done"], "filter by task")
check(ev(event="lane_done") == ["lane_done"], "filter by event")
check(ev(since=t0 + 4) == ["lane_done"], "filter by since")
check(ev(until=t0 + 4) == ["lane_started", "alarm"], "filter by until")
check(ev(source="runner", task=9001) == ["lane_started"], "filters combine (and)")
check(ev(correlation_id=e["correlation_id"]) == ["lane_started", "alarm"], "filter by correlation id")
check(ev(limit=1) == ["lane_done"], "limit keeps the newest")
check(ev(source="nobody") == [], "no match = empty list")

# --- Acceptance 2a: refuses fields that hold prompts, credentials or personal data
for k in ("prompt", "api_key", "apiKey", "token", "access_token", "password", "Authorization", "email", "phone", "kid_answer", "transcript", "message", "text", "body", "home_address"):
    check(refused(source="runner", event="x", detail={k: "v"}), "field name refused: " + k)
for v in ("sk-abcdefghijklmnopqrstuvwx", "ghp_abcdefghijklmnopqrstuvwxyz0123456789", "github_pat_11AAAAAAA0abcdefghijkl", "Bearer abcdefghijklmnop",
          "someone@example.com", "+972 50-123-4567", "0501234567", "password=hunter2", "-----BEGIN PRIVATE KEY-----",
          "please write me a story about a dragon and then fix the code in the file and tell me what you see " * 3):
    check(refused(source="runner", event="x", detail={"note": v}), "value refused: " + v[:30])
check(refused(source="runner", event="x", worker="me@example.com"), "personal data in a top-level field refused")
check(refused(source="runner", event="x", detail={"nested": {"a": 1}}), "nested detail refused (scalars only)")
check(refused(source="runner", event="x", detail={"k%d" % i: i for i in range(30)}), "too many detail keys refused")
os.environ["PRIVATE_NAMES"] = "Zzyzx"
check(refused(source="runner", event="x", detail={"note": "hello zzyzx"}), "the configured private name is refused")
del os.environ["PRIVATE_NAMES"]
ok = J.append(source="runner", event="pr_merged", detail={"pr": 9010, "ci": "green", "ok": True, "age_s": 1.5, "none": None})
check(ok["detail"]["pr"] == 9010, "plain scalars pass: %r" % ok)
lines = (RUNS / "journal" / "events.jsonl").read_text(encoding="utf-8")
check("sk-" not in lines and "hunter2" not in lines and "example.com" not in lines, "nothing refused reached the file")

# --- review of #2767, RED 1: ordinary Factory ids are stored (uuid hex, commit SHA, cloud session id, long branch names)
import uuid
for fld, val in (("correlation_id", uuid.uuid4().hex), ("correlation_id", "a" * 40 + "0123456789abcdef"), ("worker", "session_01USAbYRr97CbpxuhrLCwe18"),
                 ("worker", "worker-" + "b" * 40)):
    try: r = J.append(source="runner", event="id_check", **{fld: val}); check(r[fld] == val, f"{fld} stored as given")
    except J.Refused as x: check(False, f"ordinary id refused as {fld}: {val[:20]} ({x})")
try: r = J.append(source="runner", event="id_check", detail={"sha": "0123456789abcdef0123456789abcdef01234567", "id": uuid.uuid4().hex}); check(r["detail"]["sha"].startswith("0123"), "a 40-char commit SHA in detail is stored")
except J.Refused as x: check(False, "commit SHA in detail refused: %s" % x)
# --- review of #2767, RED 2: ordinary telemetry keys are stored (token counts, percentages, counts), secret-looking keys still refused
for k in ("input_tokens", "output_tokens", "tokens_used", "cache_read_tokens", "context_pct", "message_count", "child_pid", "ip_address", "contextSize"):
    try: J.append(source="runner", event="key_check", detail={k: 1})
    except J.Refused as x: check(False, f"telemetry key refused: {k} ({x})")
for k in ("api_key", "prompt", "token", "auth_token", "refresh-token", "secretKey", "private_key", "password_hash", "user_email", "email_address"):
    check(refused(source="runner", event="x", detail={k: 1}), "secret-looking key still refused: " + k)

# --- Acceptance 2b: size cap (oldest dropped, newest kept, file never above the cap)
RUNS2 = Path(tempfile.mkdtemp(prefix="journal-cap-"))
cap = 4000
for i in range(200):
    J.append(source="runner", event="tick", task=i, detail={"n": i}, runs=RUNS2, max_bytes=cap)
st = RUNS2 / "journal" / "events.jsonl"
check(st.stat().st_size <= cap, "store size %d stays within cap %d" % (st.stat().st_size, cap))
got = [x["task"] for x in J.read(runs=RUNS2)]
check(got and got[-1] == 199 and got == sorted(got) and got[0] > 0, "oldest dropped, newest kept: %r" % got[:3])
check(all(isinstance(json.loads(l), dict) for l in st.read_text(encoding="utf-8").splitlines()), "no half line after trimming")
check(refused(source="runner", event="x", detail={"n": "x" * 100, "m": "y" * 100}, max_event_bytes=100), "one oversize event refused")

# --- #2895 Acceptance 3: history kept 90 days in rotated files, then trimmed by age; the size cap is a safety net that says so when it drops younger history
DAY = 86400
T = 1_800_000_000.0
RUNS4 = Path(tempfile.mkdtemp(prefix="journal-hist-"))
for d in range(100):                                   # 100 days, 5 events a day, written on their own day
    for k in range(5): J.append(source="runner", event="tick", task=d * 10 + k, ts=T + d * DAY + k * 60, runs=RUNS4, now=T + d * DAY + k * 60)
now = T + 99 * DAY + 600
fs = sorted(p.name for p in (RUNS4 / "journal").iterdir() if p.name.startswith("events") and p.name.endswith(".jsonl"))
check(len(fs) > 80 and "events.jsonl" in fs, "one file a day: the store is rotated files + the live one: %d files" % len(fs))
first = J.read(runs=RUNS4)[0]
check(now - first["ts"] >= 90 * DAY, "history older than 90 days is still kept (at least 90 days): oldest is %.1f days" % ((now - first["ts"]) / DAY))
check(now - first["ts"] <= 92 * DAY, "older history is trimmed by age: oldest is %.1f days" % ((now - first["ts"]) / DAY))
check(J.read(runs=RUNS4, since=now - 91 * DAY)[0]["ts"] >= now - 91 * DAY, "the reader reads across the rotated files, oldest first")
allr = J.read(runs=RUNS4)
check([e["ts"] for e in allr] == sorted(e["ts"] for e in allr) and len(allr) >= 90 * 5, "all rotated files are read in time order: %d events" % len(allr))
check(J.read(runs=RUNS4, task=95 * 10 + 2)[0]["ts"] == T + 95 * DAY + 120, "a filter reaches an event in a rotated file")
check(len(J.read(runs=RUNS4, limit=7)) == 7 and J.read(runs=RUNS4, limit=1)[0]["task"] == 994, "limit keeps the newest across files")
i4 = J.info(RUNS4)
check(i4["keep_days"] == 90 and i4["max_bytes"] == J.MAX_BYTES and i4["files"] == len(fs) and i4["last_trim"] and not i4["last_trim"]["early"], "info() states the keep time, the cap and a normal (by age) trim: %r" % i4)
check(J.newest_ts(RUNS4) == T + 99 * DAY + 4 * 60, "newest_ts reads only the end of the store")
check(J.newest_ts(Path(tempfile.mkdtemp())) is None and J.info(Path(tempfile.mkdtemp()))["files"] == 0, "an empty store has no newest event")

# the size cap never drops history younger than 90 days silently
RUNS5 = Path(tempfile.mkdtemp(prefix="journal-early-"))
for d in range(10):
    for k in range(20): J.append(source="runner", event="tick", task=d * 100 + k, ts=T + d * DAY + k, runs=RUNS5, now=T + d * DAY + k, max_bytes=6000)
tr = J.info(RUNS5)["last_trim"]
check(tr and tr["early"] is True, "the cap dropped files younger than 90 days and trim.json says so: %r" % tr)
check(J.info(RUNS5)["bytes"] <= 6000, "the total of all files stays within the cap: %d" % J.info(RUNS5)["bytes"])
check(J.read(runs=RUNS5)[-1]["task"] == 919, "the newest events are kept when the cap drops files")

# a day-old live file is rotated, nothing is lost by the rotation
RUNS6 = Path(tempfile.mkdtemp(prefix="journal-rot-"))
J.append(source="runner", event="a", ts=T, runs=RUNS6, now=T)
J.append(source="runner", event="b", ts=T + 2 * DAY, runs=RUNS6, now=T + 2 * DAY)
check([e["event"] for e in J.read(runs=RUNS6)] == ["a", "b"], "rotation by age keeps both events")
check(len(list((RUNS6 / "journal").glob("events.*.jsonl"))) == 1, "a day-old live file is rotated by the next append")

# review of #2902: old-dated events (a backfill) appended NOW do not rotate the live file: the age rotation counts from when the file was started, not from the event time
RUNS7 = Path(tempfile.mkdtemp(prefix="journal-old-"))
real = time.time()
for i in range(30): J.append(source="runner", event="old", task=i, ts=real - (3 + i) * DAY, runs=RUNS7)
check(len(list((RUNS7 / "journal").glob("events*.jsonl"))) == 1, "30 events dated weeks ago, written now, stay in ONE file: %r" % sorted(p.name for p in (RUNS7 / "journal").glob("events*.jsonl")))
check(len(J.read(runs=RUNS7)) == 30 and J.read(runs=RUNS7)[0]["task"] == 29, "and they are read back oldest first")
J.append(source="runner", event="late", ts=real + 2 * DAY, runs=RUNS7, now=real + 2 * DAY)
check(len(list((RUNS7 / "journal").glob("events.[0-9]*.jsonl"))) == 1, "the file started 2 days (by the clock) before is rotated by the next append")

# --- Acceptance 2c: safe with several writers (processes appending at once)
RUNS3 = Path(tempfile.mkdtemp(prefix="journal-par-"))
code = ("import sys; sys.path.insert(0, %r); import factory_journal as J, pathlib\n"
        "for i in range(60): J.append(source='w'+sys.argv[1], event='tick', task=i, runs=pathlib.Path(%r))" % (str(HERE), str(RUNS3)))
ps = [subprocess.Popen([sys.executable, "-c", code, str(n)], env=dict(os.environ)) for n in range(6)]
check(all(p.wait(timeout=60) == 0 for p in ps), "all writer processes ended cleanly")
rows = J.read(runs=RUNS3)
check(len(rows) == 360, "6 writers x 60 = 360 events, none lost or torn: %d" % len(rows))
check(len({r["id"] for r in rows}) == 360, "every event has its own id")
for n in range(6):
    t = [r["task"] for r in rows if r["source"] == "w%d" % n]
    check(t == list(range(60)), "writer %d kept its own order" % n)

# a damaged line in the store does not break the reader
n_before = len(J.read())
with open(RUNS / "journal" / "events.jsonl", "a", encoding="utf-8") as f: f.write("{broken\n")
check(len(J.read()) == n_before and n_before > 4, "reader skips a damaged line")

print("FAILED: %d" % len(fails) if fails else "ok test_factory_journal")
sys.exit(1 if fails else 0)

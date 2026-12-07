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

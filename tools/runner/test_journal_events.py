#!/usr/bin/env python3
"""#2758 factory journal 2/5: workers and the work lifecycle in the journal. Synthetic data only.
Seams: journal_events.on_stat / intake / record_workers / record_lanes / workers_view / lanes_view (public API), the journal reader, and the runner's own stat() and lane_count.tick.
Run: python3 tools/runner/test_journal_events.py"""
import json, os, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp(prefix="jev-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_journal as J
import journal_events as E

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

T = 1_800_000_000.0
def ev(task=None, event=None, **kw): return J.read(task=task, event=event, runs=RUNS, **kw)

# --- Acceptance 1: intake, start, hold with its reason, finish and merge are events with task AND attempt ids
E.intake(RUNS, 7001, request_id="req-abc", label="needs-triage", now=T)
E.on_stat(RUNS, 7001, "pack", "start", {"where": "remote", "model": "sonnet", "effort": "high"}, now=T + 10)
E.on_stat(RUNS, 7001, "pack", "waiting", {"why": "limit hit"}, now=T + 20)
E.on_stat(RUNS, 7001, "pack", "worker_done", {"where": "remote"}, now=T + 30)
E.on_stat(RUNS, 7001, "pack", "merged", {"by": "auto", "lines": 40, "files": 3}, now=T + 40)
names = [e["event"] for e in ev(task=7001)]
check(names == ["work_intake", "work_started", "work_held", "work_finished", "work_merged"], "lifecycle in order: %r" % names)
evs = ev(task=7001)
check(all(e["task"] == 7001 for e in evs), "every lifecycle event carries the task id")
check(all("attempt" in (e.get("detail") or {}) for e in evs), "every lifecycle event carries an attempt id: %r" % [e.get("detail") for e in evs])
check(evs[0]["detail"]["attempt"] == 0, "intake: no attempt yet is 0 (not started), not a guess of 1: %r" % evs[0]["detail"])
check([e["detail"]["attempt"] for e in evs[1:]] == [1, 1, 1, 1], "start opens attempt 1, the next events keep it: %r" % [e["detail"]["attempt"] for e in evs])
check(evs[2]["detail"]["reason"] == "limit hit", "hold keeps its reason: %r" % evs[2]["detail"])
check(evs[2]["severity"] in ("info", "warn"), "hold severity")
check(len({e["correlation_id"] for e in evs}) == 1, "one correlation id ties the task's chain together")
check(evs[0]["detail"].get("request") == "req-abc" and evs[0]["detail"].get("label") == "needs-triage", "intake keeps request id and label: %r" % evs[0]["detail"])
check([e["ts"] for e in evs] == [T, T + 10, T + 20, T + 30, T + 40], "event time is the time it happened (given), not the write time")
check(evs[4]["detail"].get("by") == "auto", "merge keeps who merged")
# a second start = attempt 2
E.on_stat(RUNS, 7001, "pack", "start", {"where": "remote"}, now=T + 50)
E.on_stat(RUNS, 7001, "pack", "blocked", {}, now=T + 60)
last = ev(task=7001)[-2:]
check([e["detail"]["attempt"] for e in last] == [2, 2], "a restart opens attempt 2: %r" % [e["detail"] for e in last])
check(last[1]["event"] == "work_held" and last[1]["detail"]["reason"] == "unknown", "a hold with no reason says reason unknown: %r" % last[1])
# runner events outside the lifecycle (review, deploy ...) write nothing here; deploys have no task
n0 = len(J.read(runs=RUNS))
E.on_stat(RUNS, 7001, "pack", "review_pass", {}, now=T + 70); E.on_stat(RUNS, 0, "", "deploy", {"ok": True}, now=T + 71)
check(len(J.read(runs=RUNS)) == n0, "only the lifecycle events are journalled")
# never nothing invented backwards: an event of a task whose start was never seen has attempt "unknown"
E.on_stat(RUNS, 7002, "pack", "worker_done", {"where": "remote"}, now=T + 80)
e = ev(task=7002)[0]
check(e["detail"]["attempt"] == "unknown", "no start seen = attempt unknown, never guessed as 1: %r" % e["detail"])
# a private-looking reason is withheld, never stored, never raises
E.on_stat(RUNS, 7003, "pack", "waiting", {"why": "token=abcdefgh12345678 broke"}, now=T + 90)
e = ev(task=7003)[0]
check(e["detail"]["reason"] == "withheld" and "abcdefgh" not in json.dumps(e), "a reason that looks private is withheld: %r" % e["detail"])
try: E.on_stat(RUNS, "x" * 500, "p", "start", {}, now=T); ok = True
except Exception: ok = False
check(ok, "on_stat never raises")

# --- Acceptance 2: running workers recorded: local or cloud, worker id, task and attempt ids, freshness
E.record_workers(RUNS, T + 100, [7001, 7010], {7001}, now_known=True)
wv = E.workers_view(RUNS, T + 130)
check(wv["state"] == "ok" and wv["age_s"] == 30, "fresh worker list: %r" % {k: v for k, v in wv.items() if k != "workers"})
ws = {w["task"]: w for w in wv["workers"]}
check(set(ws) == {7001, 7010}, "both running tasks listed")
check(ws[7001]["where"] == "cloud" and ws[7010]["where"] == "local", "cloud vs local: %r" % ws)
check(ws[7001]["attempt"] == 2, "attempt id from the lifecycle: %r" % ws[7001])
check(ws[7010]["attempt"] == "unknown", "a worker whose start was never seen has attempt unknown: %r" % ws[7010])
check(ws[7001]["worker"] == "cloud-7001-a2" and ws[7010]["worker"] == "local-7010", "worker ids: %r" % [w["worker"] for w in wv["workers"]])
check(ws[7001]["seen_age_s"] == 30, "freshness of each worker: %r" % ws[7001])
up = ev(event="worker_up")
check({e["task"] for e in up} == {7001, 7010} and all(e["worker"] for e in up), "a worker appearing is a journal event with worker and task")
# a quiet minute adds no event; the freshness moves
n1 = len(J.read(runs=RUNS))
E.record_workers(RUNS, T + 160, [7001, 7010], {7001}, now_known=True)
check(len(J.read(runs=RUNS)) == n1, "an unchanged worker list adds no event (no noise)")
check(E.workers_view(RUNS, T + 160)["workers"][0]["seen_age_s"] == 0, "freshness is updated by the quiet tick")
# one worker leaves
E.record_workers(RUNS, T + 220, [7010], set(), now_known=True)
gone = ev(event="worker_gone")
check(len(gone) == 1 and gone[0]["task"] == 7001 and gone[0]["worker"] == "cloud-7001-a2", "a worker leaving is an event: %r" % gone)
check({w["task"] for w in E.workers_view(RUNS, T + 220)["workers"]} == {7010}, "the list only has the live worker")
# stale: nobody refreshed the list for a long time -> marked stale, workers not claimed as running
sv = E.workers_view(RUNS, T + 220 + 3600)
check(sv["state"] == "stale" and sv["age_s"] == 3600 and all(w.get("stale") for w in sv["workers"]), "an old list is marked stale: %r" % sv)
# unknown: the poller is down
E.record_workers(RUNS, T + 300, None, set(), now_known=False)
uv = E.workers_view(RUNS, T + 301)
check(uv["state"] == "unknown" and uv["workers"] == [], "poller down = unknown, an empty list is not 'no workers': %r" % uv)
check(len(ev(event="workers_unknown")) == 1, "one event when the list becomes unknown")
E.record_workers(RUNS, T + 360, None, set(), now_known=False)
check(len(ev(event="workers_unknown")) == 1, "unknown is written once, not every minute")
# a worker that leaves while the poller is down still gets its end: up, then unknown, then back with an empty list (#2758 review RED 2)
gr = Path(tempfile.mkdtemp(prefix="jev-gap-"))
E.record_workers(gr, T, [7020], set(), now_known=True)
E.record_workers(gr, T + 60, None, set(), now_known=False)
E.record_workers(gr, T + 120, [], set(), now_known=True)
g2 = J.read(event="worker_gone", runs=gr)
check(len(g2) == 1 and g2[0]["task"] == 7020 and g2[0]["detail"].get("reason") == "gone while unknown" and g2[0]["ts"] == T + 120,
      "a worker gone during a poller outage ends with reason 'gone while unknown' (no time guessed): %r" % g2)
check(E.workers_view(gr, T + 120)["workers"] == [], "the gone worker is not shown running")
check("reason" not in gone[0]["detail"], "a worker seen leaving has no gap reason: %r" % gone[0]["detail"])
# a missing file: no data at all
empty = Path(tempfile.mkdtemp(prefix="jev-empty-"))
check(E.workers_view(empty, T)["state"] == "unknown" and E.lanes_view(empty, T)["actual"]["state"] == "unknown", "no data yet = unknown, not zero")
# a damaged file reads as unknown, never raises
(empty / "journal_state.json").write_text("{not json", encoding="utf-8")
check(E.workers_view(empty, T)["state"] == "unknown", "a damaged state file reads as unknown")

# --- Acceptance 3: requested target, allowed cap and actual count are three separate values
def gov(now, **kw):
    g = {"lanes": 3, "now": now, "n_week": 4.4, "n_hi": 6, "n_lo": 1, "stop": False, "why": "x"}; g.update(kw); return g
(RUNS / "governor.json").write_text(json.dumps(gov(T + 400)), encoding="utf-8")
E.record_lanes(RUNS, T + 410, [7010, 7011])
lv = E.lanes_view(RUNS, T + 410)
check((lv["requested"]["value"], lv["cap"]["value"], lv["actual"]["value"]) == (4, 3, 2), "three separate values: %r" % lv)
check(all(lv[k]["state"] == "ok" for k in ("requested", "cap", "actual")), "all fresh: %r" % lv)
le = ev(event="lanes_changed")
check(len(le) == 1 and le[0]["detail"]["requested"] == 4 and le[0]["detail"]["cap"] == 3 and le[0]["detail"]["actual"] == 2, "one lanes event with the three values: %r" % le)
E.record_lanes(RUNS, T + 470, [7010, 7011])
check(len(ev(event="lanes_changed")) == 1, "unchanged = no new event")
# an owner override is the request: lanes 5 asked, the cap (governor result) stays 3
(RUNS / "governor.json").write_text(json.dumps(gov(T + 500, override={"mode": "lanes", "n": 5, "until": T + 9999, "until_reset": False})), encoding="utf-8")
E.record_lanes(RUNS, T + 510, [7010])
lv = E.lanes_view(RUNS, T + 510)
check((lv["requested"]["value"], lv["cap"]["value"], lv["actual"]["value"]) == (5, 3, 1), "override is the request, cap and actual stay their own: %r" % lv)
(RUNS / "governor.json").write_text(json.dumps(gov(T + 520, stop=True, lanes=3)), encoding="utf-8")
E.record_lanes(RUNS, T + 530, [])
lv = E.lanes_view(RUNS, T + 530)
check(lv["cap"]["value"] == 0 and lv["actual"]["value"] == 0, "stop = cap 0 (the runner's own rule), actual 0: %r" % lv)
# #2910 over the week's budget n_week is negative (runner_gov.lane_plan): the request is 0, never negative; the governor's dict stays as it was
for label, kw in (("plain", {}), ("save", {"override": {"mode": "save"}})):
    g = gov(T, n_week=-3.2, **kw)
    check(E.requested_of(g) == 0 and g["n_week"] == -3.2, "%s: over budget asks 0: %r" % (label, E.requested_of(g)))
check(E.requested_of(gov(T, override={"mode": "save"}, n_week=5)) == 3, "save under budget still asks 60 percent")

# --- Acceptance 4: unknown or stale values are marked as such; nothing filled in backwards
(RUNS / "governor.json").write_text(json.dumps(gov(T + 600)), encoding="utf-8")
E.record_lanes(RUNS, T + 2000, [7010])                   # the governor decision is 1400 s old: stale
lv = E.lanes_view(RUNS, T + 2000)
check(lv["cap"]["state"] == "stale" and lv["requested"]["state"] == "stale" and lv["cap"]["age_s"] == 1400, "an old governor decision is stale: %r" % lv)
check(lv["actual"]["state"] == "ok", "the actual count is still fresh")
(RUNS / "governor.json").unlink()
E.record_lanes(RUNS, T + 2100, [7010])
lv = E.lanes_view(RUNS, T + 2100)
check(lv["cap"]["value"] is None and lv["cap"]["state"] == "unknown" and lv["requested"]["state"] == "unknown", "no governor file = cap and request unknown, not 0: %r" % lv)
(RUNS / "governor.json").write_text(json.dumps({"lanes": 2, "now": T + 2100}), encoding="utf-8")
E.record_lanes(RUNS, T + 2110, None)                       # poller down: the count is unknown
lv = E.lanes_view(RUNS, T + 2110)
check(lv["actual"]["value"] is None and lv["actual"]["state"] == "unknown", "poller down = actual unknown: %r" % lv)
check(lv["requested"]["value"] is None and lv["requested"]["state"] == "unknown" and lv["cap"]["value"] == 2, "no n_week and no override = requested unknown (not copied from cap): %r" % lv)
last = ev(event="lanes_changed")[-1]["detail"]
check(last["actual"] is None and last["actual_state"] == "unknown" and last["requested_state"] == "unknown", "the event says unknown too: %r" % last)
# a view long after the last write marks everything stale (the writer has stopped)
lv = E.lanes_view(RUNS, T + 2110 + 7200)
check(all(lv[k]["state"] in ("stale", "unknown") for k in ("requested", "cap", "actual")), "a dead writer: nothing is shown fresh: %r" % lv)

# --- the runner's own seams call the journal (stat() and lane_count.tick), and a journal failure never breaks them
sys.argv.append("--dry-run")
import fakegh; fakegh.install()
import runner as R
n_before = len(J.read(task=7100, runs=RUNS))
R.stat(7100, "pack", "start", where="remote", model="sonnet", effort="high")
R.stat(7100, "pack", "merged", by="auto")
got = J.read(task=7100, runs=RUNS)
check([e["event"] for e in got][n_before:] == ["work_started", "work_merged"], "runner.stat writes the journal: %r" % [e["event"] for e in got])
# a hold from the runner's Blocked path carries its reason (RED 1): the reason of the exception reaches the journal
try: raise R.Blocked("CI red on the head")
except R.Blocked as x: R.stat(7101, "pack", "blocked", why=str(x)[:200])
h = J.read(task=7101, event="work_held", runs=RUNS)
check(len(h) == 1 and h[0]["detail"]["reason"] == "CI red on the head" and h[0]["detail"]["step"] == "blocked", "Blocked hold keeps its reason: %r" % h)
# every hold the runner journals passes its reason: a walk over all stat(n, lane, 'blocked'|'parked'|'waiting'|...) calls in runner.py
import ast
src = (HERE / "runner.py").read_text(encoding="utf-8"); bad = []
for node in ast.walk(ast.parse(src)):
    if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "stat" and len(node.args) >= 3:
        a3 = node.args[2]
        steps = [a3.value] if isinstance(a3, ast.Constant) else [c.value for c in (a3.body, a3.orelse) if isinstance(c, ast.Constant)] if isinstance(a3, ast.IfExp) else []
        held = [x for x in steps if x in E.HOLDS]
        keys = {k.arg for k in node.keywords}
        if held and not ({E.HOLDS[x][1] for x in held} <= keys or None in keys): bad.append(f"line {node.lineno}: {held}")
check(not bad, "every runner hold passes its reason: %r" % bad)
import lane_count as L
issues = [{"number": 7200, "labels": ["in-progress", "cloud"]}, {"number": 7201, "labels": ["in-progress"]}]
(RUNS / "governor.json").write_text(json.dumps(gov(time.time())), encoding="utf-8")
(RUNS / "7200").mkdir(exist_ok=True); (RUNS / "7200" / "where").write_text("remote", encoding="utf-8")  # #2961: cloud = the run record, not a label
(RUNS / "lane_count.json").unlink() if (RUNS / "lane_count.json").exists() else None
L.tick(time.time(), issues, RUNS, lambda *a: None, lambda *a: None)
wv = E.workers_view(RUNS, time.time())
check({(w["task"], w["where"]) for w in wv["workers"]} == {(7200, "cloud"), (7201, "local")}, "lane_count.tick records the workers: %r" % wv["workers"])
check(E.lanes_view(RUNS, time.time())["actual"]["value"] == 2, "lane_count.tick records the lanes")
L.tick(time.time() + 100, None, RUNS, lambda *a: None, lambda *a: None)
check(E.workers_view(RUNS, time.time() + 100)["state"] == "unknown", "lane_count.tick with the poller down records unknown")
import intake_trace
intake_trace.record("req-xyz", "created https://github.com/o/r/issues/7300", "needs-triage", home=Path(tempfile.mkdtemp(prefix="jev-home-")), now=T)
e = ev(task=7300)
check(len(e) == 1 and e[0]["event"] == "work_intake" and e[0]["detail"]["request"] == "req-xyz", "intake_trace.record writes the intake event: %r" % e)
# --- #3449: `status` (one screen from the #3397 snapshot + journal) and `task <n>` (one task's events as plain lines); no GitHub call, no model
S = Path(tempfile.mkdtemp(prefix="jev-status-")); NOW = 1_800_100_000.0
board = {"at": int(NOW - 60), "counts": {"working": 2, "allowed": 3, "can_start": 4},
         # the shape board.py's _work writes: the five parts under work.parts; work.blocked is a plain count (#5313)
         "work": {"total": 14, "blocked": 2, "free": 4, "no_card": [], "stops": [], "parts": {"working": {"n": 2, "reasons": [], "items": []}, "can_start": {"n": 4, "reasons": [], "items": []}, "waits_for_you": {"n": 1, "reasons": [{"why": "owner-merge", "n": 1}], "items": []},
                  "blocked": {"n": 2, "reasons": [{"why": "blocked by #11", "n": 2}], "items": [{"n": 21, "title": "t", "why": "blocked by #11", "p": "P2"}]}, "parked": {"n": 5, "reasons": [], "items": []}}},
         "tiles": [{"key": "workers", "value": "2/3", "why": "WHY-WORKERS-LINE", "at": int(NOW - 60), "unknown": False}],
         "credit": {"lane": "credit lane on", "why": "reviews use credit"}}
(S / "board.json").write_text(json.dumps(board), encoding="utf-8")
E.on_restart(S, "watchdog", "watchdog", 0, "new code on main", now=NOW - 3600)
E.on_poller(S, "replaced", 77, "new code", now=NOW - 1800)
E.note(S, "github", "pr_merged", task=31, detail={"pr": 310}, ts=NOW - 600)
E.note(S, "github", "pr_merged", task=32, detail={"pr": 320}, ts=NOW - 4 * 3600)
E.incident_open(S, "stuck-lane", "lane", "watchdog", "orchestrator", NOW - 600, reason="lane stuck")
st = E.status_lines(S, NOW)
check(len(st) <= 15, "status prints at most 15 lines: %d" % len(st))
txt = "\n".join(st)
for w in ("working 2", "allowed 3", "can start 4", "blocked 2", "blocked by #11", "#21: blocked by #11", "waits for the owner 1: owner-merge x1", "WHY-WORKERS-LINE", "credit lane on", "stuck-lane", "watchdog", "poller", "merges in the last 3 h: 1"):
    check(w in txt, "status shows %r:\n%s" % (w, txt))
# the numbers come from the snapshot, not an own count: change the snapshot, the line follows
board["counts"]["working"] = 0; (S / "board.json").write_text(json.dumps(board), encoding="utf-8")
check("working 0" in "\n".join(E.status_lines(S, NOW)), "status reads the snapshot's working number")
# old or missing snapshot says so, never a number
check("unknown since" in E.status_lines(S, NOW + 20 * 60)[0], "old snapshot: unknown since <time>")
empty = Path(tempfile.mkdtemp(prefix="jev-empty-")); check("unknown" in E.status_lines(empty, NOW)[0], "no snapshot: unknown")
# task <n>: plain lines with Israel time, the reviews of its PR (by task, or by the PR the task's events name) and the last hold reason
E.on_stat(S, 9001, "pack", "start", {"where": "remote"}, now=NOW - 500)
E.on_stat(S, 9001, "pack", "waiting", {"why": "limit hit"}, now=NOW - 400)
E.note(S, "github", "pr_merged", task=9001, detail={"pr": 9100}, ts=NOW - 100)
E.on_review(S, 9100, "abc123", "opus", "medium", "review", "pass", now=NOW - 300)
E.on_review(S, 9999, "zzz", "opus", "medium", "review", "fix", now=NOW - 290)
tl = E.task_lines(S, 9001, NOW)
tt = "\n".join(tl)
check("work_started" in tt and "work_held" in tt and "review_done" in tt, "task lines hold lifecycle and its review:\n" + tt)
check("9999" not in tt, "another PR's review is not in the task view")
check(tl[0].startswith("2027-01-16 "), "Israel time on a line: " + tl[0])
check("last hold reason: limit hit" in tt, "last hold reason: " + tt)
check(E.task_lines(S, 123456, NOW)[0].startswith("unknown"), "a task with no events says unknown")
# no GitHub call, no model
src = open(E.__file__, encoding="utf-8").read().split("# ---- #3449")[1].split("def main")[0]
check("gh(" not in src and "subprocess" not in src and "urllib" not in src and "anthropic" not in src, "status/task make no GitHub call and use no model")

# a failing journal never breaks the runner
os.environ["RUNNER_RUNS"] = "/proc/forbidden/none"
try: E.on_stat(Path("/proc/forbidden/none"), 1, "p", "start", {}); E.record_workers(Path("/proc/forbidden/none"), T, [1], set(), now_known=True); E.record_lanes(Path("/proc/forbidden/none"), T, [1]); ok = True
except Exception as x: ok = False; print(x)
check(ok, "an unwritable journal never raises into the runner")

# --- privacy: the journal holds ids, counts and short reasons only
blob = (RUNS / "journal" / "events.jsonl").read_text(encoding="utf-8") + (RUNS / "journal_state.json").read_text(encoding="utf-8")
check("abcdefgh" not in blob, "no secret in the store")

# #3357 an agent's status line goes to the journal with the note command, through the same privacy filter
import io, contextlib
_old = os.environ.get("RUNNER_RUNS"); os.environ["RUNNER_RUNS"] = str(RUNS)
with contextlib.redirect_stdout(io.StringIO()) as o: rc = E.main(["note", "executor", "lane 5 freed, nothing needed"])
check(rc == 0 and any((e.get("detail") or {}).get("note") == "lane 5 freed, nothing needed" for e in J.read(event="note", runs=RUNS)), "note command stores the line")
with contextlib.redirect_stdout(io.StringIO()): rc = E.main(["note", "executor", "password=abcdefgh1234"])
check(rc != 0 or not any("abcdefgh" in str(e) for e in J.read(event="note", runs=RUNS)), "note command: a secret is not stored")
os.environ["RUNNER_RUNS"] = _old or ""


if fails: print(len(fails), "FAILED"); sys.exit(1)
print("test_journal_events OK")

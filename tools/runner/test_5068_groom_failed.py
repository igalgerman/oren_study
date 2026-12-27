#!/usr/bin/env python3
"""#5068 (b): a failed or missed groomer run is never silent. Fake run records for each case; the test FAILS WITH THE LIST of cases that stay silent
(a failed run with no re-run / no alarm, an alarm for a wait, a second alarm, an alarm that never clears). Pure: groom_health + ticket_groom only, no watchdog / alerts / runner import, temp state.
Run: python3 tools/runner/test_5068_groom_failed.py"""
import os, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="gh-runs-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom_health as GH, ticket_groom as TGR

def at(s): return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
IL = timezone(timedelta(hours=2))
def il(t): return datetime.fromtimestamp(t, IL)
def il_at(s): return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=IL).timestamp()
FAILED, OK = ("failed", "proposer failed: claude exit 1"), ("ok", "")
silent = []
def case(name, cond, info=""):
    if not cond: silent.append(f"{name} {info}".strip())

def drive(passes, rerun_to, names=("groom:intake",), gap=GH.RETRY_S):
    """passes = the state of the groomer at each watchdog pass, `gap` seconds apart (the first pass only opens the episode, the re-run comes one RETRY_S later); rerun_to = what ONE re-run leaves
    (a state, or a list per call). -> (reruns, alarms, logs, runs)."""
    runs = tempfile.mkdtemp(prefix="gh-"); reruns, alarms, logs = [], [], []
    def rerun(n): reruns.append(n); return rerun_to[len(reruns) - 1] if isinstance(rerun_to, list) else rerun_to
    for i, s in enumerate(passes):
        GH.step(1_800_000_000 + i * gap, names, lambda n, s=s: s, rerun, lambda n, t: alarms.append((n, t)), runs, logs.append, how="sonnet proposer")
    return reruns, alarms, logs, runs

# ---- the records of the real case (21 Dec 12:22: `groom intake ... proposer failed: claude exit 1`, nobody told) ----
NOW = il_at("2026-12-21 12:30")
rec = lambda stage, line, ago=600, **k: {"ts": NOW - ago, "stage": stage, "line": line, **k}
case("stage_state: the 12:22 record reads as failed with its reason", GH.stage_state(NOW, "intake", [rec("intake", "proposer failed: claude exit 1")]) == ("failed", "proposer failed: claude exit 1"))
case("stage_state: an exception run reads as failed", GH.stage_state(NOW, "nightly", [rec("nightly", "failed: ValueError('x')")])[0] == "failed")
case("stage_state: a record with the failed key reads as failed", GH.stage_state(NOW, "intake", [rec("intake", "", failed="proposer failed: cut after 10 min")])[0] == "failed")
case("stage_state: a good run is ok", GH.stage_state(NOW, "intake", [rec("intake", "")])[0] == "ok")
case("stage_state: a skipped run (budget, ladder) is waiting, never failed and never recovered", GH.stage_state(NOW, "intake", [rec("intake", "proposer failed: x", 900), rec("intake", "skipped: the week budget is tight (rule 24)", 300)])[0] == "waiting")
case("stage_state: a newer good run clears an older failure", GH.stage_state(NOW, "intake", [rec("intake", "proposer failed: x", 900), rec("intake", "", 300)])[0] == "ok")
case("stage_state: a newer failure beats an older good run", GH.stage_state(NOW, "intake", [rec("intake", "", 900), rec("intake", "proposer failed: x", 300)])[0] == "failed")
case("stage_state: other stages do not mix", GH.stage_state(NOW, "prestart", [rec("intake", "proposer failed: x")])[0] == "ok")
case("stage_state: a failure over 24 h old with no newer run is history", GH.stage_state(NOW, "intake", [rec("intake", "proposer failed: x", 90000)])[0] == "ok")
case("stage_state: budget zero / a stopped governor = waiting, never failed", GH.stage_state(NOW, "intake", [rec("intake", "proposer failed: claude exit 1")], wait="budget zero") == ("waiting", "budget zero"))

# ---- the night run missed its hour ----
lr_yday = {"nightly": il_at("2026-12-20 02:05"), "weekly": il_at("2026-12-19 02:10")}
case("night missed: nothing by 04:30 -> missed", GH.night_missed(il_at("2026-12-21 04:30"), lr_yday, il)[:2] == ("groom:nightly", "missed"))
case("night: not missed before 04:00", GH.night_missed(il_at("2026-12-21 03:30"), lr_yday, il) is None)
case("night: ran today -> not missed", GH.night_missed(il_at("2026-12-21 06:00"), {**lr_yday, "nightly": il_at("2026-12-21 02:03")}, il) is None)
case("night: a skipped run (its last_run is set) is not missed", GH.night_missed(il_at("2026-12-21 06:00"), {"nightly": il_at("2026-12-21 02:00")}, il) is None)
case("night: Saturday needs the weekly run", GH.night_missed(il_at("2026-12-26 06:00"), {"nightly": il_at("2026-12-26 02:00"), "weekly": il_at("2026-12-19 02:00")}, il)[:2] == ("groom:weekly", "missed"))
case("night: Saturday with the weekly run is fine", GH.night_missed(il_at("2026-12-26 06:00"), {"weekly": il_at("2026-12-26 02:01")}, il) is None)
case("night: weekly done counts for the nightly of that day", GH.night_missed(il_at("2026-12-21 06:00"), {"weekly": il_at("2026-12-21 02:01")}, il) is None)
case("night: missed while budget zero = waiting", GH.night_missed(il_at("2026-12-21 04:30"), lr_yday, il, wait="budget zero")[1] == "waiting")

# ---- ticket_groom (the daily, no model) ----
H = 5
tg_ok = {"day": "2026-12-21"}
case("ticket: done today = ok", GH.ticket_state(at("2026-12-21 09:00"), tg_ok, H)[0] == "ok")
case("ticket: before its hour = ok", GH.ticket_state(at("2026-12-21 04:00"), {}, H)[0] == "ok")
case("ticket: 2 h after the hour with no run = missed", GH.ticket_state(at("2026-12-21 07:10"), {"day": "2026-12-20"}, H)[0] == "missed")
case("ticket: hour + 1 is still within the wait", GH.ticket_state(at("2026-12-21 06:10"), {"day": "2026-12-20"}, H)[0] == "ok")
e = {"day": "2026-12-20", "error": {"at": at("2026-12-21 05:02"), "why": "GitHub unreadable (rc 1)"}}
case("ticket: a failed run today = failed with the reason", GH.ticket_state(at("2026-12-21 05:30"), e, H) == ("failed", "GitHub unreadable (rc 1)"))
case("ticket: yesterday's error is not today's", GH.ticket_state(at("2026-12-22 05:30"), {"day": "2026-12-21", "error": e["error"]}, H)[0] == "ok")
case("ticket: hour 0 = off", GH.ticket_state(at("2026-12-21 09:00"), {}, 0)[0] == "ok")

# ---- the ladder (step) ----
r, a, l, _ = drive([OK, OK], OK)
case("ok: no re-run, no alarm", not r and not a, (r, a))
r, a, l, _ = drive([FAILED, FAILED], FAILED)
case("claude exit 1: ONE re-run", r == ["groom:intake"], r)
case("claude exit 1: ONE alarm", len(a) == 1, a)
case("claude exit 1: the alarm names the groomer, reason, time since, the re-run and the next action",
     len(a) == 1 and all(w in a[0][1] for w in ("GROOM-FAILED", "groom:intake", "claude exit 1", "since", "sonnet proposer", "Next action", "clears this by itself")), a)
r, a, l, _ = drive([("failed", "failed: ValueError('boom')")] * 2, ("failed", "failed: ValueError('boom')"))
case("exception: one re-run and one alarm", len(r) == 1 and len(a) == 1, (r, a))
r, a, l, _ = drive([("missed", "the nightly run did not happen today (due 02:00)")] * 2, ("missed", "the nightly run did not happen today (due 02:00)"), names=("groom:nightly",))
case("missed hour: one re-run and one alarm", r == ["groom:nightly"] and len(a) == 1 and "did not happen" in a[0][1], (r, a))
r, a, l, _ = drive([("waiting", "budget zero"), ("waiting", "budget zero")], FAILED)
case("budget zero: waiting is never re-run and never alarmed", not r and not a, (r, a))
r, a, l, _ = drive([FAILED, FAILED, FAILED, FAILED], FAILED)
case("second failure: still ONE re-run and ONE alarm over many passes", len(r) == 1 and len(a) == 1, (r, a))
r, a, l, _ = drive([FAILED, FAILED], OK)
case("recovery by the re-run: no alarm, one re-run", len(r) == 1 and not a and any("-> ok" in x for x in l), (r, a, l))
r, a, l, runs = drive([FAILED, FAILED, OK], FAILED)
case("recovery on the next good run: the episode clears itself with a log line", len(a) == 1 and any("recovered" in x and "alarm clears" in x for x in l) and not GH.load(runs), (a, l, GH.load(runs)))
r, a, l, _ = drive([FAILED, FAILED, OK, FAILED, FAILED], [FAILED, FAILED])
case("a failure after a recovery is a new episode: re-run + alarm again", len(r) == 2 and len(a) == 2, (r, a))
r, a, l, runs = drive([FAILED, FAILED, ("waiting", "budget zero")], FAILED)
case("alarmed then waiting: the episode closes by itself, no second alarm", len(a) == 1 and not GH.load(runs), (a, GH.load(runs)))
r, a, l, _ = drive([FAILED, FAILED], ("waiting", "budget zero"))
case("a re-run that lands on a budget wait is not an alarm", not a, a)
r, a, l, runs = drive([FAILED, FAILED], ("waiting", "skipped: the week budget is tight (rule 24)"))
case("a re-run skipped on purpose is waiting, not recovered (no 'recovered' log, no alarm, the episode closes)", not a and len(r) == 1 and any("-> waiting" in x for x in l) and not any("recovered" in x for x in l) and not GH.load(runs), (a, l))
# #5068 review notes (PR 5074)
r, a, l, _ = drive([FAILED], FAILED)
case("one pass: the failure is only noted, no re-run and no alarm yet (a short GitHub outage must not alarm)", not r and not a and GH.RETRY_S == TGR.RETRY_S, (r, a))
r, a, l, _ = drive([FAILED, FAILED], FAILED, gap=60)
case("a second pass inside RETRY_S is no re-run either", not r and not a, (r, a))
r, a, l, _ = drive([FAILED, OK], FAILED)
case("it healed by itself inside the wait: no re-run, no alarm", not r and not a, (r, a))
runs = tempfile.mkdtemp(prefix="gh-"); r, a = [], []
for i in range(2): GH.step(1_800_000_000 + i * GH.RETRY_S, ["groom:intake", "groom:nightly"], lambda n: FAILED if n == "groom:intake" else OK, lambda n: (r.append(n), FAILED)[1], lambda n, t: a.append(n), runs, lambda s: None)
case("each groomer has its own episode: only the failed one is re-run and alarmed", r == ["groom:intake"] and a == ["groom:intake"], (r, a))
# a crash in the re-run never loops: the episode was saved BEFORE it, the next pass does not re-run
runs = tempfile.mkdtemp(prefix="gh-"); calls = []
def boom(n): calls.append(n); raise RuntimeError("rerun crashed")
for i in range(4): GH.step(1_800_000_000 + i * GH.RETRY_S, ["groom:intake"], lambda n: FAILED, boom, lambda n, t: calls.append("alarm"), runs, lambda s: None)
case("a crashing re-run is tried once, not every pass, and it still alarms ONCE (an episode that never alarms is silent)", calls == ["groom:intake", "alarm"], calls)
# another caller's episodes are never overwritten (ticket_groom steps from the watchdog loop, the stages from the groom thread)
runs = tempfile.mkdtemp(prefix="gh-")
GH.step(1_800_000_000, ["ticket_groom"], lambda n: ("missed", "no run"), lambda n: ("missed", "no run"), lambda n, t: None, runs, lambda s: None)
GH.step(1_800_000_060, ["groom:intake"], lambda n: OK, lambda n: OK, lambda n, t: None, runs, lambda s: None)
case("one caller's open episode survives the other caller's pass", "ticket_groom" in GH.load(runs), GH.load(runs))
# the mid-loop save writes only its own name: an episode another caller wrote while this pass was running survives
runs = tempfile.mkdtemp(prefix="gh-")
def other_writes(n): GH._save({"ticket_groom": {"first": 1, "tries": 1, "alarmed": 0}}, runs); return FAILED
GH.step(1_800_000_000, ["groom:intake"], other_writes, lambda n: FAILED, lambda n, t: None, runs, lambda s: None)
case("the first-sight save does not wipe another caller's episode written meanwhile", "ticket_groom" in GH.load(runs) and "groom:intake" in GH.load(runs), GH.load(runs))

# ---- status(): the table over every groomer ----
rows = GH.status(NOW, {"day": "2026-12-21"}, [rec("intake", "proposer failed: claude exit 1"), rec("prestart", "")], {"nightly": il_at("2026-12-21 02:01")}, il, 5, True)
case("status: one row per groomer, the failed intake named", sorted(rows) == sorted(GH.NAMES) and rows["groom:intake"][0] == "failed" and rows["groom:prestart"][0] == "ok" and rows["ticket_groom"][0] == "ok", rows)
rows = GH.status(il_at("2026-12-21 04:30"), {"day": "2026-12-21"}, [], lr_yday, il, 5, True)
case("status: a missed night run shows as missed", rows["groom:nightly"][0] == "missed", rows)
rows = GH.status(il_at("2026-12-21 04:30"), {}, [rec("intake", "proposer failed: x")], lr_yday, il, 5, False)
case("status: groom off = its stages are ok (nothing runs)", all(v[0] == "ok" for k, v in rows.items() if k.startswith("groom:")), rows)

# ---- ticket_groom: a failed run is written to the state (the ladder reads it), a good run clears it; force skips the retry wait ----
class GH_(object):
    def __init__(self, rc): self.rc = rc
    def __call__(self, *a): return (self.rc, "[]")
runs = tempfile.mkdtemp(prefix="tg-"); T = at("2026-12-21 09:00")
case("ticket_groom.tick: unreadable GitHub returns None", TGR.tick(T, runs, GH_(1), lambda *a: (0, ""), lambda *a: None, hour=5, events=[], log=lambda *a: None) is None)
st = TGR._load(runs)
case("ticket_groom.tick: the failure is in the state with a reason", st.get("error", {}).get("at") == T and "GitHub unreadable" in st["error"]["why"] and GH.ticket_state(T, st, 5)[0] == "failed", st)
case("ticket_groom.tick: the retry wait holds without force", TGR.tick(T + 60, runs, GH_(0), lambda *a: (0, ""), lambda *a: None, hour=5, events=[], log=lambda *a: None) is None)
res = TGR.tick(T + 60, runs, GH_(0), lambda *a: (0, ""), lambda *a: None, hour=5, events=[], log=lambda *a: None, force=True)
case("ticket_groom.tick: force re-runs now and a good run clears the error", res and res["ok"] and "error" not in TGR._load(runs) and GH.ticket_state(T + 120, TGR._load(runs), 5)[0] == "ok", TGR._load(runs))
class Boom:
    def __call__(self, *a): raise ValueError("gh exploded")
runs = tempfile.mkdtemp(prefix="tg-")
TGR.tick(T, runs, Boom(), lambda *a: (0, ""), lambda *a: None, hour=5, events=[], log=lambda *a: None)
case("ticket_groom.tick: an exception is in the state too", "gh exploded" in str(TGR._load(runs).get("error")), TGR._load(runs))

# ---- ticket_groom daily list: the blocker facts come from blocker_hygiene.review, never copied ----
def iss(n, labels=(), body="", state="OPEN"): return {"number": n, "title": f"t{n}", "state": state, "labels": list(labels), "body": body}
fake = lambda rows, closed=(): {"roots": [{"n": 7, "blocks": [8, 9], "why": "manual"}], "stale": {8: [5], 9: [5]}, "no_reason": [7], "chains": [9]}
issues = [iss(5, state="CLOSED"), iss(7, ["manual"]), iss(8, body="Blocked by: #5, #7"), iss(9, body="Blocked by: #5")]
facts = TGR.hygiene_facts(issues, review=fake)
txt = " | ".join(f"{n}:{t}" for n, t in facts)
case("daily list: a held root blocker with what it holds", "7:held root blocker (manual) holds 2: #8, #9" in txt, txt)
case("daily list: a PARTLY stale line is listed (#8), a fully stale one is not (#9: ticket_groom already comments on it)", "8:partly stale" in txt and "9:partly stale" not in txt, txt)
case("daily list: no written reason and a chain", "7:held with no written reason" in txt and "9:a blocker that is itself blocked" in txt, txt)
case("daily list: a module that cannot run gives no facts, never an error", TGR.hygiene_facts(issues, review=lambda *a, **k: 1 / 0) == [])
line = TGR.report_line({"ok": True, "fixed": {}, "filed": 0, "left": facts, "hygiene": facts})
case("daily list: the report line counts them and names their issue numbers", "1 held roots (#7), 1 partly stale lines (#8), 1 holds with no reason (#7), 1 chained (#9)" in line, line)
many = [(n, "held root blocker (manual) holds 1: #1") for n in range(30, 38)]
case("daily list: the numbers are shown even when `left` is cut at 8; more than 5 per class ends in ...", "8 held roots (#30, #31, #32, #33, #34, ...)" in TGR.report_line({"ok": True, "fixed": {}, "filed": 0, "left": many, "hygiene": many}))

# ---- wiring (text checks: the real steps need the runner and run in CI) ----
src = {n: (HERE / n).read_text(encoding="utf-8") for n in ("groom.py", "watchdog.py", "alerts.py", "alarm_names.py", "test_state_formats.py")}
import claude_call as CC, claude_fake as CF, groom as GM
CC.RUN = CF.Fake(raw="", rc=1, err="Error: the usage limit\nis reached"); got = GM.ask("p"); CC.RUN = None
case("a failed claude call keeps its reason", got == (False, "claude exit 1: Error: the usage limit is reached", 0), got)
case("wiring: a failed proposer / exception marks the record and is not 'finished'", src["groom.py"].count('rec["failed"] =') == 2 and 'not rec.get("failed")' in src["groom.py"])
case("wiring: the re-run uses the fallback model and every pass runs the ladder", "RETRY_MODEL" in src["groom.py"] and "retry=True" in src["groom.py"] and "health(now, runs, c," in src["groom.py"])
case("wiring: the watchdog raises GROOM-FAILED for both the stages and the daily", src["watchdog.py"].count('alarm("GROOM-FAILED"') == 2 and "GH.step(" in src["watchdog.py"] and 'alarm("TICKET-GROOM-MISSED"' not in src["watchdog.py"])
case("wiring: inspector only, a Hebrew name, a state-format entry", '"GROOM-FAILED")' in src["alerts.py"] and '"GROOM-FAILED"' in src["alarm_names.py"] and "groom_health.json" in src["test_state_formats.py"])

g = (HERE / "groom.py").read_text(encoding="utf-8")
case("wiring: the tight week budget is a wait (the re-run must not spend the owner's one allowance)", "week_tight(now) else" in g[g.index("def _waiting"):g.index("def health")])
case("wiring: the old missed-run alarm and its dead code are gone", "TICKET-GROOM-MISSED" not in src["alarm_names.py"] and "def missed(" not in (HERE / "ticket_groom.py").read_text(encoding="utf-8"))

assert not silent, f"{len(silent)} groomer case(s) stay silent or break the ladder:\n  - " + "\n  - ".join(silent)
print(f"ok: groom_failed ({len(GH.NAMES)} groomers; failed, missed, waiting, second failure, recovery, ticket_groom, daily list)")

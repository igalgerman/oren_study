#!/usr/bin/env python3
"""#5068: every screen of the owner's board against its source, and: a worker whose task is over never shows as running (the test fails with the LIST of rows that break it).
Pure: a temp runs folder, no watchdog, no herdr, no gh, nothing is sent."""
import copy, json, os, re, sys, tempfile, time
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-5068-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import board as B, board_check as BC, journal_events as JE, lane_count as L, owner_task as OT, alarm_names as AN, alerts

NOW = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def iss(n, title="t", body="", labels=("owner-worker", "manual", "in-progress"), state="OPEN"):
    return {"number": n, "title": title, "body": body, "labels": [{"name": x} for x in labels], "state": state, "createdAt": iso(NOW - 9000), "author": {"login": "igalgerman"}, "comments": [],
            **({"closedAt": iso(NOW - 100)} if state == "CLOSED" else {})}
pr = lambda n, issue, state="MERGED": {"number": n, "title": "p", "body": "", "state": state, "headRefName": f"lane/{issue}", "labels": [], **({"mergedAt": iso(NOW - 60), "updatedAt": iso(NOW - 60)} if state == "MERGED" else {})}

# ---- 1. the worker states: the real case of 21 Dec: 4909 (a RESUME of 4822, a RESUME of 4789) is finished, the two old issues are still open and their tabs are gone
GH = {"ts": NOW, "open_complete": True, "prs_complete": True, "closed": [iss(9010, state="CLOSED")], "prs": [pr(77, 9009), pr(78, 9012, "OPEN")],
      "open": [iss(9001, "Owner task: Issue 9000: the task"), iss(9002, "Owner task: RESUME the work of the closed worker owner-task-9001 on issue 9000"),
               iss(9009, "Owner task: RESUME issue 9000 (x). Previous worker 9002 finished its PRs", "Blocked by: #9001, #9002"),
               iss(9011, "Owner task: live one"), iss(9012, "Owner task: live, PR open"), iss(9013, "Owner task: its tab is gone"), iss(9014, "plain", labels=("P2",))]}
TABS = {"owner-task-9011": {}, "owner-task-9012": {}, "owner-task-9009": {}}
def states(tabs, before=()): return {w["issue"]: w["state"] for w in OT.mark_gone(OT.mark_resumed(OT.workers_of(GH, RUNS)), tabs, before)}
s = states(TABS)
assert s == {9001: "resumed", 9002: "resumed", 9009: "finished", 9010: "closed", 9011: "running", 9012: "running", 9013: "gone"}, s
assert OT.resumes(iss(1, "Owner task: Fix worker 9001's bug")) == [], "only a RESUME task takes a worker over"
was = [{"issue": 9013, "state": "gone"}]
assert states(None, was)[9013] == "gone" and states(None)[9013] == "running", "herdr unreadable: the last known answer stays, no guess"
assert OT.mark_gone([{"issue": 9013, "where": "local", "state": "gone"}], {"owner-task-9013": {}})[0]["state"] == "running", "the tab is back"
assert OT.mark_gone([{"issue": 5, "where": "cloud", "state": "running"}], {})[0]["state"] == "running", "a cloud worker has no tab"
ws = OT.mark_resumed(OT.workers_of(GH, RUNS)); al = OT.reconcile(ws, {k: {"status": "working", "idle_s": 0} for k in TABS}, NOW)
assert [(a["issue"], a["kind"]) for a in al] == [(9013, "stale")], ("the stale alarm stays for a lost worker, none for a resumed one", al)
assert "resumed" not in OT._OUTCOME and "gone" not in OT._OUTCOME, "neither state ever closes a tab"
assert "not running" in OT.state_line([{"issue": 9013, "state": "gone"}])

# ---- 2. the whole board: the rows, the tile and the work part are one list; the check finds nothing
def write(d, gh=GH, **more):
    ws = OT.mark_gone(OT.mark_resumed(OT.workers_of(gh, d)), TABS)
    files = {"gh_cache.json": gh, "owner_task.json": {"at": NOW, "workers": ws, "panel_rows": OT.panel_rows(ws), "alarms": al}, "governor.json": {"at": NOW - 700, "lanes": 1, "stop": False, "line": "1 lane | rule: auto lanes"},
             "working.json": {"at": NOW - 20, "n": 0, "labels": [], "ready": 0, "ready_nums": [], "held": {}}, "inspector_mod.json": {"at": NOW, "owner_q": 0, "todos": [], "console_qs": []},
             "usage.json": {"at": NOW, "checked_at": iso(NOW - 60), "buckets": [{"kind": "seven_day", "pct": 28, "reset": iso(NOW + 9e4)}]}, "main_ci.json": {"at": NOW, "state": "SUCCESS"},
             "journal_state.json": {"incidents": {"STARVE-lanes": {"kind": "alarm", "opened": NOW - 60, "last": NOW}}}, **more}
    for n, v in files.items(): (d / n).write_text(json.dumps(v), encoding="utf-8"); os.utime(d / n, (NOW - 5, NOW - 5))
write(RUNS)
b = B.build(RUNS, NOW)
over = [r["n"] for r in b["running"] if s.get(r["n"]) not in OT.WORKING]
assert not over, f"rows of finished or lost workers shown as running: {over}"
assert [r["n"] for r in b["running"]] == [9011, 9012] and all(r["own"] for r in b["running"]), b["running"]
assert b["counts"]["working"] == 0 and b["counts"]["extra"] == 2 and b["work"]["parts"]["working"]["n"] == 2, b["counts"]
t = next(x for x in b["tiles"] if x["key"] == "workers")
assert str(t["value"]).startswith("0 מתוך 1 ועוד 2"), t
assert abs(t["at"] - (NOW - 20)) < 1, ("the age is the age of the count, not of the governor's decision", t)
assert B.OWN_STATES == OT.WORKING
assert BC.mismatches(RUNS, b, NOW) == [], BC.mismatches(RUNS, b, NOW)
assert L.stale_owner(RUNS, NOW) == {9001, 9002, 9013}, "none of them holds a lane"

# ---- 3. each screen: one broken number = a line that names the screen (the walk over every screen)
def broken(fn):
    x = copy.deepcopy(b); fn(x); return BC.mismatches(RUNS, x, NOW)
tile = lambda x, k: next(t for t in x["tiles"] if t["key"] == k)
BREAK = {"workers": lambda x: x["running"].append({"n": 9013, "own": True, "title": "", "state": "running"}), "work": lambda x: x["work"].update(total=99), "needs-you": lambda x: tile(x, "needs_you").update(value=3),
         "health": lambda x: tile(x, "health").update(value=2, unknown=False), "today": lambda x: tile(x, "done_today").update(value=0), "projects": lambda x: x["projects"][0].update(issues=1),
         "budget": lambda x: tile(x, "week").update(value=5, unknown=False, stale=False), "console": lambda x: x.update(running=x["running"] + [{"title": "a row with no number", "state": "running"}])}
silent = [k for k, fn in BREAK.items() if not any(m.startswith(k + ":") for m in broken(fn))]
assert not silent, f"screens whose wrong number the check does not see: {silent}"
assert any("#9013 is shown as working, but its worker tab is gone" in m for m in broken(BREAK["workers"]))
# #5260: the count against the lane line itself (working.json), not only against the rows it was made from: an owner's worker counted as a lane one keeps the sum right
got = [m for m in broken(lambda x: (x["counts"].update(working=1, extra=1), tile(x, "workers").update(value="1 מתוך 1 ועוד 1"))) if m.startswith("workers:")]
assert got == ["workers: 1 lane workers are counted, the lane line (working.json) and the cloud records give 0 of the listed rows"], got

# A live cloud fix round accounts for a working row absent from the lane line.
fix_runs = Path(tempfile.mkdtemp(prefix="runs-5969-"))
fix_pr = dict(pr(79, 9014, "OPEN"), body="Fixes #9014", headRefOid="a" * 40)
write(fix_runs, dict(GH, prs=GH["prs"] + [fix_pr]))
fix_board = copy.deepcopy(b)
fix_board["running"].append({"n": 9014, "title": "plain", "state": "review"})
fix_board["counts"]["working"] = 1
tile(fix_board, "workers")["value"] = "1 מתוך 1 ועוד 2"

def fix_worker_mismatches():
    return [m for m in BC.workers(fix_board, BC.sources(fix_runs, fix_board, NOW)) if m.startswith("workers:")]

assert fix_worker_mismatches() == got
fixlock = fix_runs / "fixlock"
fixlock.mkdir()
(fixlock / "9014-nohead.json").write_text(json.dumps({"at": NOW - 60}), encoding="utf-8")
assert fix_worker_mismatches() == [], fix_worker_mismatches()

pv = RUNS.joinpath(*BC.PREVIEW); pv.parent.mkdir(parents=True); p = copy.deepcopy(b); tile(p, "health").update(value=1, unknown=False); tile(b, "health").update(value="תקין", unknown=False)
pv.write_text(json.dumps(p), encoding="utf-8")
assert [m for m in BC.mismatches(RUNS, b, NOW) if m.startswith("installed panel: tile health")]
p["at"] = int(NOW - 9999); pv.write_text(json.dumps(p), encoding="utf-8")
assert not [m for m in BC.mismatches(RUNS, b, NOW) if m.startswith("installed")], "a dead copy is not compared"
assert set(BREAK) | {"journal", "installed panel"} == set(BC.SCREENS), "every screen of the check has a broken case here"

# ---- 4. the journal: every missing-worker word is a reason, a refused GitHub read is its own cause, and the console has a text for each word
W = lambda bl, working=0, gv=None: JE.why_kind(L.factor(gv or {"lanes": 2, "why": "w", "rule": "r"}, 3, True, "", bl, working))
assert W("#7: GitHub read refused: REST cannot answer") == "poller" and W("pick 7 refused: run cap (log 3:4)") == "start refused" and W("2 hand-started workers hold the lanes (#1 #2)") == "hand workers"
assert W("") == "no start" and W("", 1) == "partly idle" and W("", gv={"lanes": 0, "rule": "budget zero"}) == "budget zero"
page = (HERE.parent / "console" / "console_page.html").read_text(encoding="utf-8"); words = re.search(r"const TLW=\{(.*?)\};", page)[1]
no_text = [w for w in JE.WHY_WORDS if not re.search(rf"(?:^|,)'?{re.escape(w)}'?:", words)]
assert not no_text, f"reasons with no text on the console: {no_text}"
for w, why in ((0, "governor"), (0, "no start"), (2, "governor")): JE.record_sample(RUNS, NOW - 30, why=why, workers=w, allowed=2, can_start=1)
JE.record_sample(RUNS, NOW - 20, why="poller")
got = [m for m in BC.mismatches(RUNS, b, NOW) if m.startswith("journal")]
assert got == ["journal: 1 missing-worker lines of the last hour have no reason (word: governor)"], got
JE.record_sample(RUNS, NOW - 10, why="paused")      # no count, but a word says why: not a mismatch
assert [m for m in BC.mismatches(RUNS, b, NOW) if m.startswith("journal")] == got, "a sample with a word is not flagged"
import factory_journal as FJ; read = FJ.read
def refuse(**k): raise OSError("locked")
FJ.read = refuse; m = [x for x in BC.mismatches(RUNS, b, NOW) if x.startswith("journal")]; FJ.read = read
assert m == ["journal: the store could not be read (OSError: locked), so it was not checked"], m

# ---- 5. health says whom a bad row is for; the alarm names are found by the journal's own key shape
(RUNS / "main_ci.json").write_text(json.dumps({"at": NOW, "state": "FAILURE", "run": "tests"}), encoding="utf-8")
rows = {r["key"]: r for r in B.build(RUNS, NOW)["health"]}
assert rows["main_tests"]["text"].startswith(B.FOR_AGENTS) and rows["this_pc"]["state"] == "unknown" and rows["this_pc"]["text"].startswith(B.FOR_OWNER), rows
assert AN.name_he("STARVE-lanes") == AN.RULE_HE["STARVE"] and AN.name_he("GOAL-#12").endswith("#12") and AN.name_he("OWNER-WORKER-BURN-owner_task") == AN.RULE_HE["OWNER-WORKER-BURN"]

# ---- 6. the schedule: ONE alarm to the inspector, only for what is there twice in a row (alarm = a list here, nothing is sent)
assert "BOARD-MISMATCH" in alerts.INSPECTOR_ONLY and BC.EVERY_S == 600
found = [["workers: 2 rows"], ["workers: 3 rows"], ["workers: 3 rows"], [], ["work: x"], []]; real = BC.mismatches; st, sent = {}, []
BC.mismatches = lambda runs, now=None: found.pop(0)
for i in range(6): BC.tick(RUNS, st, lambda *a: sent.append(a), NOW + 600 * i)
assert BC.tick(RUNS, st, lambda *a: sent.append(a), NOW + 3001) is None, "not due"
BC.mismatches = real
assert len(sent) == 1 and sent[0][0] == "BOARD-MISMATCH" and "workers: 3 rows" in sent[0][2] and sent[0][1] == "board workers", sent
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")      # read as text: a watchdog is never imported here
assert '("board_check_tick", board_check_tick)' in wd[wd.index("FAST_STEPS = ("):], "the check is on the watchdog's schedule"
# ---- 7. #5204: a row the board keeps through #5090 (live owner-task tab, open lane/<n>-* PR) is no mismatch, whatever owner_task.py or GitHub call it
d = Path(tempfile.mkdtemp(prefix="runs-5204-"))
gh2 = {"ts": NOW, "open_complete": True, "prs_complete": True, "closed": [iss(9022, state="CLOSED")],
       "prs": [pr(80, 9020), pr(81, 9021), {**pr(82, 9021, "OPEN"), "headRefName": "lane/9021-more"}, pr(83, 9023)],
       "open": [iss(9020, "Owner task: live tab"), iss(9021, "Owner task: suffixed PR"), iss(9023, "Owner task: owner step left\n", labels=("owner-worker", "owner-action"))]}
live = [{"name": f"owner-task-{n}", "state": "live"} for n in (9020, 9022, 9023)]
write(d, gh2)
ws = OT.workers_of(gh2, d)
(d / "owner_task.json").write_text(json.dumps({"at": NOW, "workers": ws, "panel_rows": OT.panel_rows(ws), "alarms": []}), encoding="utf-8"); os.utime(d / "owner_task.json", (NOW - 5, NOW - 5))
kb = B.build(d, NOW, windows=live)
assert {9020, 9021, 9022} <= {r["n"] for r in kb["running"]}, kb["running"]
assert {w["issue"]: w["state"] for w in ws}[9023] == "waiting-owner" and 9023 not in {r["n"] for r in kb["running"]}, "an owner step left: it waits for the owner, it is not work going on, live tab or not"
got = [m for m in BC.mismatches(d, kb, NOW) if m.startswith("workers")]
assert got == [], got
x = copy.deepcopy(kb)
for r in x["running"]: r.pop("still_on", None)
got = [m for m in BC.mismatches(d, x, NOW) if m.startswith("workers: #")]
assert {w["issue"]: w["state"] for w in ws}[9021] == "running", "#5198: an open lane/<n>-suffix PR is running in owner_task.py itself"
assert got == ["workers: #9020 is shown as working, but its worker is finished", "workers: #9022 is shown as working, but its issue is closed"], ("a row the board did not keep on purpose is still reported", got)
# ---- 8. #5090: a kept-open tab whose last report is RESULT: DONE is finished: no row, no mismatch
done_iss = {**iss(9024, "Owner task: reported done, tab kept"), "comments": [{"author": {"login": "igalgerman"}, "body": "RESULT: DONE"}]}
gh3 = {**gh2, "prs": gh2["prs"] + [pr(84, 9024)], "open": gh2["open"] + [done_iss]}
write(d, gh3)
ws = OT.workers_of(gh3, d)
(d / "owner_task.json").write_text(json.dumps({"at": NOW, "workers": ws, "panel_rows": OT.panel_rows(ws), "alarms": []}), encoding="utf-8"); os.utime(d / "owner_task.json", (NOW - 5, NOW - 5))
assert {r["issue"]: r["reported_done"] for r in OT.panel_rows(ws)}[9024] is True
kb = B.build(d, NOW, windows=live + [{"name": "owner-task-9024", "state": "live"}])
assert 9024 not in {r["n"] for r in kb["running"]} and 9020 in {r["n"] for r in kb["running"]}, kb["running"]
got = [m for m in BC.mismatches(d, kb, NOW) if m.startswith("workers")]
assert got == [], got
x = copy.deepcopy(kb); x["running"].append({"n": 9024, "own": True, "still_on": True, "state": "running"})
assert any(m.startswith("workers: #9024 ") for m in BC.mismatches(d, x, NOW)), "a reported worker shown as working is reported, not excused"
# ---- 9. #5210: both sides on a finished record: a live terminal = no mismatch; no terminal and no open PR = a row shown as working is one
def finished_row(windows):
    d = Path(tempfile.mkdtemp(prefix="runs-5210-"))
    gh3 = {"ts": NOW, "open_complete": True, "prs_complete": True, "closed": [], "prs": [pr(90, 9030)], "open": [iss(9030, "Owner task: merged")]}
    write(d, gh3)
    ws = OT.workers_of(gh3, d)
    assert [w["state"] for w in ws] == ["finished"], ws
    (d / "owner_task.json").write_text(json.dumps({"at": NOW, "workers": ws, "panel_rows": OT.panel_rows(ws), "alarms": []}), encoding="utf-8"); os.utime(d / "owner_task.json", (NOW - 5, NOW - 5))
    return d, B.build(d, NOW, windows=windows)
d, b3 = finished_row([{"name": "owner-task-9030", "state": "live"}])
assert [r["n"] for r in b3["running"] if r["n"] == 9030] == [9030] and not [m for m in BC.mismatches(d, b3, NOW) if m.startswith("workers: #")], b3["running"]
d, gone = finished_row([])
assert 9030 not in {r["n"] for r in gone["running"] or []}, gone["running"]
gone["running"] = [r for r in b3["running"] if r["n"] == 9030]; gone["running"][0].pop("still_on")      # shown as working all the same
assert "workers: #9030 is shown as working, but its worker is finished" in BC.mismatches(d, gone, NOW)
print("ok: board_check")

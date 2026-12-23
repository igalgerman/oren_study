"""#3734 the console split by project: every snapshot item (task, PR, worker, blocked row, health row) and every journal event carries `project` (a name of the registry),
and the per-project numbers add up to the numbers of "all". Made-up project names only (a private project name is never written to the repo).
Run: python3 tools/runner/test_console_project.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, time, shutil
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "herdr" / "factory-board"))
import board as BD, lane_count as LC
import console_now as CN, factory_journal as J, journal_view as JV

NOW = 1_800_000_000
REG = Path(tempfile.mkdtemp(prefix="reg-")) / "projects.toml"
REG.write_text('default = "alpha"\n[project.alpha]\nrepo = "a/b"\nkind = "infra"\npaths = ["tools/"]\n[project.beta]\nrepo = "a/c"\nkind = "game"\npaths = ["oren2/"]\n', encoding="utf-8")
os.environ["PROJECTS_TOML"] = str(REG)
NAMES = {"alpha", "beta"}

def mkruns():
    """Issues of both sides in every part; two PRs (one labelled core, one whose issue is core); one merged today."""
    d = Path(tempfile.mkdtemp(prefix="cp-runs-"))
    lab = lambda *ls: [{"name": l} for l in ls]
    op, k = [], 1
    for labels in (["in-progress", "P1"], ["in-progress", "core", "P1"], ["blocked", "P2"], ["blocked", "core", "P2"], ["ready-for-agent", "P2"], ["ready-for-agent", "core", "P2"],
                   ["ready-for-agent", "pack", "P3"], ["ready-for-human"], ["ready-for-human", "core"], ["later"], ["later", "core"], ["later", "game"]):
        op.append({"number": k, "title": f"task {k}", "body": "Blocked by: #1" if labels[0] == "blocked" else "", "labels": lab(*labels)}); k += 1
    prs = [{"number": 101, "state": "OPEN", "title": "pr infra", "labels": lab("pack"), "headRefName": "lane/7"},
           {"number": 102, "state": "OPEN", "title": "pr game", "labels": lab("core"), "headRefName": "lane/6"},
           {"number": 103, "state": "OPEN", "title": "pr by issue", "labels": [], "headRefName": "lane/6", "closingIssuesReferences": [{"number": 6}]},
           {"number": 104, "state": "MERGED", "title": "merged game today", "labels": lab("core"), "mergedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60))},
           {"number": 105, "state": "MERGED", "title": "merged infra today", "labels": lab("pack"), "mergedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 120))}]
    (d / "gh_cache.json").write_text(json.dumps({"ts": NOW, "open_complete": True, "open": op, "prs": prs, "closed": [],
        "deploys": {"o/r": [{"oid": "a" * 40, "title": "t", "ctx": {"deploy": {"state": "SUCCESS", "description": "deployed", "url": "https://x/actions/runs/1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 100))}}}]}}), encoding="utf-8")
    (d / "governor.json").write_text(json.dumps({"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes | rule: ok"}), encoding="utf-8")
    for i in (1, 2):                                            # issues 1 and 2 have a live worker: the lane line counts them as working
        (d / str(i)).mkdir(); (d / str(i) / "worker1.out").write_text("running\n", encoding="utf-8")
    LC.tick(NOW, [{"number": i["number"], "labels": [l["name"] for l in i["labels"]]} for i in op], d, [].append, lambda *a: None)      # the lane line (working.json), like the watchdog's tick
    # #3726: the owner's list is 3 console cards (one of the game's issue (#6), one of an infra issue (#7), one with no issue) + 2 open steps = 5
    qs = [{"text": "שאלה?", "window": "issue-9", "at": "2030-01-01T00:00:00Z"}, {"text": "שאלה?", "window": "#8", "at": "2030-01-01T00:00:00Z"}, {"text": "שאלה?", "window": "", "at": "2030-01-01T00:00:00Z"}]
    (d / "inspector_mod.json").write_text(json.dumps({"at": NOW, "console_qs": qs, "todos": [{"title": "step 1", "at": NOW}, {"title": "step 2", "at": NOW}]}), encoding="utf-8")
    (d / "usage.json").write_text(json.dumps({"at": NOW, "buckets": [{"kind": "seven_day", "pct": 30}]}), encoding="utf-8")
    (d / "main_ci.json").write_text(json.dumps({"state": "SUCCESS", "oid": "a", "committedDate": "2026-12-10T10:00:00Z", "at": NOW}), encoding="utf-8")
    return d

d = mkruns()
b = BD.build(d, NOW, alive=lambda pid: True)
parts = b["work"]["parts"]

# ---- the board: every item carries a registry project; the per-project counts of a part add up to the part
items = [x for p in parts.values() for x in p["items"]]
assert items and all(x["project"] in NAMES for x in items), items[:2]
assert {x["n"]: x["project"] for x in items}[6] == "beta" and {x["n"]: x["project"] for x in items}[7] == "alpha", "core / game label = the game project, the rest the default"
for k, p in parts.items(): assert set(p["by_project"]) == NAMES and sum(p["by_project"].values()) == p["n"], (k, p["n"], p["by_project"])
assert sum(p["n"] for p in parts.values()) == b["work"]["total"] == 12
assert all(x["project"] in NAMES for x in b["running"]), b["running"]
assert {x["n"]: x["project"] for x in b["prs"]} == {101: "alpha", 102: "beta", 103: "beta"}, "a PR goes by its own side label, else by its issue"
assert all("project" in r for r in b["health"]) and {r["key"]: r["project"] for r in b["health"]}["game_site"] == "beta" and {r["key"]: r["project"] for r in b["health"]}["deploy"] is None, "a health row says its project where it applies, else none"
assert b["done_by_project"] == {"alpha": 1, "beta": 1} and sum(b["done_by_project"].values()) == b["today"]["merged"][0], (b["done_by_project"], b["today"])

# ---- the console payload: the rows carry the project, and the per-project numbers sum to the numbers of "all"
s = CN.payload("o/x", b, "gov", False, "")["state"]
assert s["projects"] == ["alpha", "beta"], s["projects"]
assert s["prs"] is not None and all(x["project"] in NAMES for x in s["prs"]), "#3735: the PR rows (the Projects screen) say their project; the per-project count of PRs below is still the number that adds up"
for key in ("running", "blocked", "tasks"): assert s[key] and all(x["project"] in NAMES for x in s[key]), (key, s[key][:1])
bp, cn = s["by_project"], s["counts"]
assert set(bp) == NAMES
for k, c in (("working", "running"), ("can_start", "ready"), ("waits_for_you", "needs_you"), ("blocked", "blocked"), ("parked", "waiting")):
    assert sum(bp[p][k] for p in NAMES) == cn[c], (k, c, bp, cn)
assert sum(bp[p]["prs"] for p in NAMES) == len(b["prs"]) == 3 and bp["beta"]["prs"] == 2
# the 'needs you' tile is the inspector's number of open cards (5), NOT the work part of issues (2): its per-project numbers come from the same cards and add up to the tile
assert b["owner_q_by_project"] == {"alpha": 4, "beta": 1}, b["owner_q_by_project"]
assert cn["needs_you"] == 2 and sum(bp[p]["waits_for_you"] for p in NAMES) == 2 and {t["key"]: t["value"] for t in s["tiles"]}["needs_you"] == 5
assert sum(bp[p]["needs_you"] for p in NAMES) == 5 == {t["key"]: t["value"] for t in s["tiles"]}["needs_you"], bp
assert b["owner_q_by_project"]["beta"] == bp["beta"]["needs_you"] and bp["alpha"]["needs_you"] == 4
assert {r["key"]: r["project"] for r in s["health"]} == {"main_tests": "", "deploy": "", "this_pc": "", "game_site": "beta", "usage": ""}, s["health"]   # the game site is the game's; the rest belong to the whole system
tv = {t["key"]: t["value"] for t in s["tiles"]}
assert sum(bp[p]["done_today"] for p in NAMES) == tv["done_today"], (bp, tv)
assert sum(bp[p]["can_start"] for p in NAMES) == tv["can_start"]
assert len(json.dumps(s, ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES
# an unknown count is unknown per project too, never 0 (a stale lane line)
w = json.loads((d / "working.json").read_text(encoding="utf-8")); w["at"] = NOW - 9000; (d / "working.json").write_text(json.dumps(w), encoding="utf-8")
su = CN.payload("o/x", BD.build(d, NOW), "", False, "")["state"]
# (the worker count may still be an ESTIMATE from locks and in-progress labels (#3591) on a machine where those show running work: then it is a number for every project, and None for every project when it is not)
assert all(su["by_project"][p]["can_start"] is None for p in NAMES), su["by_project"]
assert all((su["by_project"][p]["working"] is None) == (su["counts"]["running"] is None) for p in NAMES), (su["by_project"], su["counts"])
# #3885: the per-project worker numbers are the real ones (not just "None together with the total") and add up to the total, estimate or not
assert {p: bp[p]["working"] for p in NAMES} == {"alpha": 1, "beta": 1} and sum(bp[p]["working"] for p in NAMES) == cn["running"] == 2, (bp, cn)
assert su["counts"]["running"] == 2 and {p: su["by_project"][p]["working"] for p in NAMES} == {"alpha": 1, "beta": 1}, (su["by_project"], su["counts"])
# #3885: NO running work signal at all (stale lane line, no lock, no in-progress issue): the total AND every project is unknown (None), never 0
dn = Path(tempfile.mkdtemp(prefix="cp-none-")); gn = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
for i in gn["open"]: i["labels"] = [l for l in i["labels"] if l["name"] != "in-progress"]
(dn / "gh_cache.json").write_text(json.dumps(gn), encoding="utf-8"); (dn / "governor.json").write_text((d / "governor.json").read_text(encoding="utf-8"), encoding="utf-8")
(dn / "working.json").write_text(json.dumps({**w, "at": NOW - 9000}), encoding="utf-8")
sn = CN.payload("o/x", BD.build(dn, NOW), "", False, "")["state"]
assert sn["counts"]["running"] is None and all(sn["by_project"][p]["working"] is None for p in NAMES), (sn["counts"], sn["by_project"])
assert {t["key"]: t for t in sn["tiles"]}["workers"]["unknown"] is True
# #3885: a running issue that is NOT in the cached open list (a fresh lane line names it; the cache is older) is counted in "All" of the work screen like in its project
dm = Path(tempfile.mkdtemp(prefix="cp-miss-"))
for f in ("gh_cache.json", "governor.json", "usage.json", "main_ci.json", "inspector_mod.json"): shutil.copy(d / f, dm / f)
wm = json.loads((d / "working.json").read_text(encoding="utf-8")); wm["at"] = NOW; wm["labels"] = sorted(set(wm.get("labels") or []) | {888}); (dm / "working.json").write_text(json.dumps(wm), encoding="utf-8")
sm = CN.payload("o/x", BD.build(dm, NOW), "", False, "")["state"]
assert 888 in [r["n"] for r in sm["running"]], sm["running"]
pw, bm = sm["work"]["parts"], sm["by_project"]
assert sm["work"]["total"] == sum(v["n"] for v in pw.values()) == 13, (sm["work"]["total"], {k: v["n"] for k, v in pw.items()})
assert pw["working"]["n"] == sum(bm[p]["working"] for p in NAMES) == sm["counts"]["running"] == 3, (pw["working"], bm, sm["counts"])
for k, v in (("working", "working"), ("can_start", "can_start"), ("waits_for_you", "waits_for_you"), ("blocked", "blocked"), ("parked", "parked")):
    assert pw[k]["n"] == sum(bm[p][v] for p in NAMES), (k, pw[k], bm)
# no snapshot at all: no projects, no per-project numbers
e = CN.payload("o/x", {}, "", False, "")["state"]
assert e["projects"] == [] and e["by_project"] is None and e["prs"] is None, (e["projects"], e["by_project"], e["prs"])      # #3735: no snapshot = the PR list is unknown (None)
# a big backlog still fits, and the lists are cut before the per-project numbers
big = Path(tempfile.mkdtemp(prefix="cp-big-")); g = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
g["open"] = [{"number": 1000 + i, "title": "t" * 90, "body": "", "labels": [{"name": "ready-for-agent"}] + ([{"name": "core"}] if i % 2 else [])} for i in range(300)]
(big / "gh_cache.json").write_text(json.dumps(g), encoding="utf-8")
bb = CN.payload("o/x", BD.build(big, NOW), "", False, "")["state"]
assert len(json.dumps(bb, ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES and bb["by_project"] is not None and bb["projects"] == ["alpha", "beta"]

# ---- the journal: every event carries the project of its task (a task of the game side = the game project; no task = the default project)
J.append(runs=TMP, source="runner", event="work_started", severity="info", ts=NOW - 300, task=6, worker="w6", correlation_id="task-6")
J.append(runs=TMP, source="runner", event="work_started", severity="info", ts=NOW - 200, task=7, worker="w7", correlation_id="task-7")
J.append(runs=TMP, source="watchdog", event="restarted", severity="info", ts=NOW - 100, correlation_id="r1")
J.append(runs=TMP, source="runner", event="work_started", severity="info", ts=NOW - 50, task=99999, worker="w9", correlation_id="task-99999")   # a task the cache does not know
import shutil
for f in ("gh_cache.json",): shutil.copy(d / f, Path(TMP) / f)
jb = JV.build(TMP, NOW, {"rows": [{"n": 6, "title": "six", "state": "ready", "prio": "P1", "blockers": []}, {"n": 7, "title": "seven", "state": "ready", "prio": "P1", "blockers": []}], "plan": {}}, NOW, {})
assert "events" not in jb, "#4264 no events in the snapshot: the project of an event is on its diary row (test_journal_events_push.py)"
assert {i["n"]: i["j"] for i in jb["forecast"]["items"]} == {6: "beta", 7: "alpha"}, jb["forecast"]["items"]
jp = JV.payload("o/x", jb)["state"]
assert "events" not in jp

# ---- a question carries the project of its issue (the 200 questions of 12 Dec all said the one console name); other console projects keep their own name
import console_mirror as CM, runner as R
shutil.copy(d / "gh_cache.json", R.RUNS / "gh_cache.json")
qp = lambda n, **k: CM.question_payload({"key": f"k{n}", "text": f"שאלה על משימה #{n}? 1) כן 2) לא", "window": f"issue-{n}", "at": "2030-01-01T00:00:00Z"}, "console-main", **k)
assert qp(6)["project"] == "beta" and qp(7)["project"] == "alpha", (qp(6).get("project"), qp(7).get("project"), qp(6).get("issue"))
assert CM.question_payload({"key": "free", "text": "שאלה בלי משימה? 1) כן 2) לא"}, "console-main")["project"] == "alpha", "no task: the default project"
assert qp(6, repo="other/private-repo")["project"] == "console-main", "a question of another console project keeps that project's name"
# a notice sits under its issue's registry project too (it used to carry the console's own name: it vanished under every project)
assert CM.notice_payload({"key": "n6", "text": "עדכון על משימה #6", "window": "issue-6"}, "console-main")["project"] == "beta"
assert CM.notice_payload({"key": "n0", "text": "עדכון"}, "console-main")["project"] == "alpha"
assert CM.notice_payload({"key": "n6", "text": "עדכון על משימה #6", "window": "issue-6"}, "console-main", repo="other/private-repo")["project"] == "console-main"
# ONE loader of the board and of the issue -> project map (console_mirror): the journal and the questions read it, and it reads the cache again only when the cache or the registry changes
assert CM.task_projects(TMP)[0] == "alpha" and CM.task_projects(TMP)[1][6] == "beta" and JV._project_fn(TMP)(6) == "beta" and JV._project_fn(TMP)(None) == "alpha"
print("ok: console_project")

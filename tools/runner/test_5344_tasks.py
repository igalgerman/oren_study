"""#5344: an issue is a task or not a task; every number the owner sees counts tasks only, in five plain groups that add up.
Run: python3 tools/runner/test_5344_tasks.py"""
import json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "herdr" / "factory-board")]
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: never the live .runs
import no_lane as NL, board as B, tree_check as TC, dashboard as D, parked as PK

FAILED = []
def check(name, ok, got=""):
    if not ok: FAILED.append(name); print("FAIL", name, got)

def iss(n, title="Do a thing", labels=(), body=""):
    return {"number": n, "title": title, "labels": list(labels), "body": body, "state": "OPEN", "comments": [], "createdAt": "2026-12-01T00:00:00Z"}

NOT = [iss(1, "Questions for the owner", ["standing"]), iss(2, "Polish backlog (pack)", ["rolling-list", "later"]), iss(3, "Daily retro", ["retro", "P2"]),
       iss(4, "Epic: new world"), iss(5, "Quest mapping tracker: worlds", ["tracker"]), iss(6, "Observer feed", ["ai-observer"]), iss(7, "A record", ["not-a-task", "ready-for-agent"]),
       iss(8, "Follow-up (factory)", ["later"]), iss(9, "Daily retro 2026-12-01")]
TASKS = [iss(10, "Build it", ["ready-for-agent", "pack", "model:sonnet"]), iss(11, "After it", ["ready-for-agent", "pack", "model:sonnet"], "Blocked by: #10"),
         iss(12, "Ask him", ["ready-for-human"]), iss(13, "Some day", ["later"]), iss(14, "Member"), iss(15, "Batch: pack", ["ready-for-agent", "pack"], "- #14"),
         iss(16, "Running one", ["in-progress"]), iss(17, "Polish backlog (old)", ["ready-for-agent", "P3", "pack"])]      # a list promoted to ready IS work

check("non-tasks are told apart", [i["number"] for i in NOT if NL.is_task(i)] == [], [i["number"] for i in NOT if NL.is_task(i)])
check("tasks stay tasks", all(NL.is_task(i) for i in TASKS), [i["number"] for i in TASKS if not NL.is_task(i)])
check("words in the middle of a title do not hide a task", NL.is_task(iss(20, "Fix the epic sound of the win screen")))
check("gh label objects are read", not NL.is_task({"number": 1, "title": "x", "labels": [{"name": "standing"}]}))

gh = {"open": NOT + TASKS, "open_complete": True, "prs": []}
work, part_of = B._work(gh, {16}, {10, 17}, {})
P = work["parts"]
check("total = tasks only", work["total"] == len(TASKS), work["total"])
check("the nine states add up to the task total (#6596)", len(P) == 9 and sum(p["n"] for p in P.values()) == len(TASKS), {k: p["n"] for k, p in P.items()})
check("non-tasks are in no group", not set(part_of) & {i["number"] for i in NOT}, sorted(part_of))
check("a batch member waits for another task", part_of.get(14) == "blocked", part_of.get(14))
check("the blocked task names what it waits for", any(x["n"] == 11 and "#10" in x["why"] for x in P["blocked"]["items"]), P["blocked"]["items"])
check("every waiting task has a why line", all(x["why"].strip() for k in ("blocked", "waits_for_you", "parked") for x in P[k]["items"]))
_, core = B._work({"open": [iss(30, "core one", ["ready-for-agent", "core"])], "open_complete": True, "prs": []}, set(), set(), {"core": [30]})
check("held by the core limit = ready, with the limit as the reason (#6596)", core.get(30) == "can_start", core)
q = B._queue(Path(tempfile.mkdtemp()), gh, 0)      # no queue file: unknown
check("no queue file stays unknown", q is None, q)
runs = Path(tempfile.mkdtemp()); (runs / "queue.json").write_text(json.dumps({"at": 100, "order": [10]}), encoding="utf-8")
check("the queue's open number counts tasks", B._queue(runs, gh, 100)["open"] == len(TASKS), B._queue(runs, gh, 100))

R = TC.check(gh["open"], cards=None, now=1.8e9, raises={})
check("tree: total counts tasks only", R["total"] == len(TASKS), R["total"])
check("tree: every non-task is its own class", [n for n in (i["number"] for i in NOT) if R["class_of"][n] != "system"] == [], R["class_of"])
check("tree: a non-task is never a fault", not set(R["outside"]) & {i["number"] for i in NOT}, R["outside"])
check("tree: the unmarked non-tasks are listed to be marked", TC.unmarked(gh["open"]) == [1, 2, 3, 4, 5, 6, 8, 9], TC.unmarked(gh["open"]))
calls = []
def fake(*a):
    if a[1] != "-X": return 0, json.dumps(next(i for i in gh["open"] if i["number"] == int(a[1].rsplit("/", 1)[1])))      # #5446: the live read before a mark
    calls.append(a); return 0, ""
TC.mark(gh["open"], fake, "o/r", limit=3)
check("tree: marking adds the one label, a few per pass", len(calls) == 3 and calls[0] == ("api", "-X", "POST", "repos/o/r/issues/1/labels", "-f", "labels[]=not-a-task"), calls)

m = D.model(NOT + TASKS, [], [], 1.8e9)
check("dashboard: open counts tasks only", m["open"] == len(TASKS), m["open"])
check("dashboard: the five groups add up", len(D.STATES) == 5 and sum(len(v) for v in m["by_state"].values()) == len(TASKS), {k: len(v) for k, v in m["by_state"].items()})
check("dashboard: the group names", [n for _, n in D.STATES] == ["Running", "Can start now", "Waits for another task", "Waits for you", "Later"], D.STATES)

import blocker_hygiene as BH
epic = iss(40, "Epic: big", ["not-a-task"])      # marking must not change what holds a task: the runner still waits for an open epic
check("a marked epic still blocks, a rolling list still does not", not BH.never_blocks(epic) and BH.never_blocks(NOT[1]), (BH.never_blocks(epic), BH.never_blocks(NOT[1])))

rep = PK.night_report([{**i} for i in NOT + TASKS], [], set(), 1.8e9)
check("night report lists no non-task", not any(f"#{i['number']} " in rep for i in NOT), rep)

import runner as R
both = [iss(50, "A list", ["ready-for-agent", "rolling-list"]), iss(51, "Real", ["ready-for-agent"])]
got = [i["number"] for i in R.ready_issues([{**i} for i in both])]
check("a ready rolling list is not queued (can start = the group)", got == [51], got)
w, part = B._work({"open": both, "open_complete": True, "prs": []}, set(), set(got), {})
check("can start count equals the queue", w["parts"]["can_start"]["n"] == len(got), w["parts"]["can_start"]["n"])
_, _ = w, part
w, _ = B._work({"open": [both[1]], "open_complete": True, "prs": []}, set(), set(), {"same_file": [51]})
why = w["parts"]["can_start"]["items"][0]["why"]      # #6596: a limit leaves it ready, with the limit as the reason
check("a held task names the rule", B.HOLD_HE["same_file"] in why, why)

import startup as S, pace as PC
cache = {"prs": [], "open": [{**i, "labels": [{"name": l} for l in i["labels"]]} for i in NOT + TASKS], "closed": []}
line = [l for l in S.live_state(cache, gh=lambda *a: (1, ""), runs=tempfile.mkdtemp()).splitlines() if l.startswith("open issues:")][0]
check("state line counts tasks only", line.startswith(f"open issues: {len(TASKS)} (") and "standing" not in line and "retro" not in line, line)
gh_open = lambda *a: (0, json.dumps([{"number": i["number"], "title": i["title"], "labels": [{"name": l} for l in i["labels"]]} for i in NOT + TASKS] if a[0] == "issue" else []))
S._cache = lambda: None
line = [l for l in S.live_state(gh=gh_open, runs=tempfile.mkdtemp()).splitlines() if l.startswith("open issues:")][0]
check("state line without a cache counts tasks only", line.startswith(f"open issues: {len(TASKS)} ("), line)
v = PC.verdict(cfg={}, runs=Path(tempfile.mkdtemp()), events=[], cache=cache)
check("pace backlog counts tasks only", f"Backlog: {len(TASKS)} open issues" in v, v)

import file as F
for title, want in (("Epic: big", True), ("Fix the button", False)):
    pl = F.plan("issue", "infra", title, "## Acceptance\n- x", [])
    check(f"intake marks '{title}' = {want}", ("not-a-task" in pl["labels"]) is want and (not want or "ready-for-agent" not in pl["labels"]), pl["labels"])

if FAILED: print(f"{len(FAILED)} failed"); sys.exit(1)
print("ok: test_5344_tasks")

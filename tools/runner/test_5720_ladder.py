"""#5720 (owner): ONE priority ladder for every task: 1 show stopper > 2 owner order > 3 project > 4 high > 5 nice to have (no worker starts it).
Fails with the list of broken cases. Run: python3 tools/runner/test_5720_ladder.py"""
import json, os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import prio_ladder as PL, runner as r, runner_rungs as RR, dashboard as D, startable, eta, console_state as CS, console_now as CN, board as B, file as F
r.RUNS = Path(TMP)

bad = []
def check(name, got, want):
    if got != want: bad.append(f"{name}: got {got!r}, want {want!r}")
R = "ready-for-agent"
def I(n, *labels, body=""): return {"number": n, "labels": [R, "pack", *labels], "createdAt": f"2026-12-{n:02d}T00:00:00Z", "body": body, "title": f"t{n}", "state": "OPEN"}
nums = lambda l: [i["number"] for i in l]

# every task has exactly one rung
for labels, want in (([], 4), (["P1"], 4), (["P3"], 5), (["P0"], 1), (["showstopper", "owner-order"], 1), (["main-red", "P3"], 1), (["owner-order", "P3"], 2), (["owner-now"], 2),
                     (["express"], 2), (["area:game", "P3"], 3), (["game"], 3), (["core", "P1"], 3), (["core", "infra"], 4), (["area:factory", "P2"], 4), (["area:game", "owner-order"], 2)):
    check(f"rung {labels}", PL.rung_of(labels), want)
check("plain words", [PL.RUNGS[n] for n in range(1, 6)], ["show stopper", "owner order", "project", "high", "nice to have"])

# the start order follows the ladder (game first in the list is the oldest, so age cannot fake it)
pool = [I(1, "P2"), I(2, "area:game", "P2"), I(3, "owner-order"), I(4, "P0"), I(5, "P1"), I(6, "express"), I(7, "showstopper")]
check("queue order", r.queue_order(pool), [4, 7, 3, 6, 2, 5, 1])
check("tiers are gone", r.queue_order([I(1, "P2"), I(2, "P1", "tier-2")]), [2, 1])

# rung 5 is the list no worker starts
check("nice never starts", nums(r.select([I(1, "P3")], 3, history={"game": 9, "infra": 0})), [])
check("nice not ready", r.queue_order([I(1, "P3"), I(2)]), [2])
check("nice that blocks a high task is raised", r.queue_order([I(1, "P3"), I(2, "P1", body="Blocked by: #1")]), [1])
# a rung 5 blocker of any task of rung 1-4 is raised, directly or through a chain: else neither ever starts
for waiting in (["area:game", "P3"], ["owner-order", "P3"], ["express", "P3"], ["showstopper", "P3"]):
    check(f"factory P3 blocking {waiting} starts", r.queue_order([I(1, "P3"), I(2, *waiting, body="Blocked by: #1")]), [1])
chain = [I(1, "P3"), I(2, "P3", body="Blocked by: #1"), I(3, "area:game", "P3", body="Blocked by: #2")]
check("raised through a chain", (r.queue_order(chain), RR.nice_only(chain)), ([1], set()))
check("game P3 blocker gets picked", nums(r.select([I(1, "P3"), I(2, "area:game", "P3", body="Blocked by: #1")], 3, history={"game": 9, "infra": 0})), [1])
# the pass leaves a task at its run cap or before its Due: time out of the pool; it still raises its rung 5 blocker (the raise reads the full list)
def passed(issues): return [c["number"] for c, _ in r.pass_choice([{**i, "body": i["body"] + "\n\n## Acceptance\n- [ ] works"} for i in issues], 0, 3, {"lanes": 3, "stop": False, "pace_far": False}, 0, lambda n: False, off=lambda n: False)]
old_cap = r.run_cap.refused
r.run_cap.refused = lambda n, labels=(): "at the cap" if n == 2 else None
check("P3 blocker starts while its waiter is at the run cap", passed([I(1, "P3"), I(2, "area:game", "P1", body="Blocked by: #1")]), [1])
check("a P3 that blocks nothing still never starts in a pass", passed([I(1, "P3"), I(2, "area:game", "P1")]), [])
r.run_cap.refused = old_cap
check("P3 blocker starts while its waiter waits for its Due time", passed([I(1, "P3"), I(2, "area:game", "P1", body="Blocked by: #1\nDue: 2099-01-01 10:00")]), [1])
check("blocking only a nice task raises nothing", r.queue_order([I(1, "P3"), I(2, "P3", body="Blocked by: #1")]), [])
r.write_queue([I(1, "P3"), I(2, "area:game", "P3", body="Blocked by: #1"), I(3, "P3"), I(4, "owner-order")])
check("queue file ladder", json.loads((Path(TMP) / "queue.json").read_text())["ladder"], [[4, "owner order"], [2, "project"], [1, "high"]])
RR.write_rung(8, "sonnet", "medium")
check("work already started still finishes", r.queue_order([I(8, "P3")]), [8])
check("why not started", startable.label_reason([R, "P3"]), "nice to have: no worker starts it")
check("high is startable", startable.label_reason([R, "P2"]), None)

# the factory cap never puts a show stopper behind a project
got = nums(r.select([I(1, "area:game"), I(2, "showstopper")], 1, history={"game": 0, "infra": 9}))
check("show stopper over the factory cap", got, [2])

# a new project in projects.toml ranks at rung 3 with no code change
reg = Path(TMP) / "projects.toml"
reg.write_text((HERE.parents[1] / "projects.toml").read_text(encoding="utf-8") + '\n[project.robot]\nrepo = "o/robot"\nkind = "app"\npaths = ["robot/"]\nlabels = []\n', encoding="utf-8")
os.environ["PROJECTS_TOML"] = str(reg)
check("new project rung", [PL.rung_of(["robot", "P3"]), PL.rung_of(["area:robot"])], [3, 3])
check("new project is not capped as factory", r.side_of(["robot"]), "game")
check("filing marks a new project", "robot" in F.plan("issue", "robot", "a task", "body")["labels"], True)
check("filing does not mark infra", "infra" in F.plan("issue", "infra", "a task", "body")["labels"], False)
# a task of a project added by tools/add_project.py whose only project label is `project:<name>`, written by the command's own block
import add_project as AP, argparse
with reg.open("a", encoding="utf-8") as f: f.write(AP.block("kite", argparse.Namespace(repo="o/kite", path="kite/", test="", checkout=""), True, []))
check("added project rung", [PL.rung_of(["project:kite"]), PL.rung_of(["project:kite", "P3"]), PL.rung_of(["pack", "project:kite", "P1"])], [3, 3, 3])
check("added project is not capped as factory", r.side_of(["project:kite"]), "game")
check("added project task never parked as nice", r.queue_order([I(1, "P3", "project:kite")]), [1])
check("factory and unknown project labels stay factory", [PL.rung_of(["project:infra"]), PL.rung_of(["project:nosuch", "P3"]), PL.rung_of(["project:kite", "infra"])], [4, 5, 4])
os.environ.pop("PROJECTS_TOML")
check("triage-labels names the project label", "`project:<name>`" in (HERE.parents[1] / "docs" / "agents" / "triage-labels.md").read_text(encoding="utf-8").split("## Priority ladder (#5720)")[1].split("\n## ")[0], True)

# the console and status lists show the rung in plain words
m = D.model([I(1, "P3"), I(2, "area:game"), I(3, "owner-order")], [], [], 1_800_000_000)
check("status order", [(x["n"], x["rung"], x["state"]) for x in m["rows"]], [(3, "owner order", "ready"), (2, "project", "ready"), (1, "nice to have", "later")])
check("status text", "owner order 1 · project 1 · high 0 · nice to have 1" in D.text(m), True)
check("eta order", eta.queue_rank(I(1, "owner-order")) < eta.queue_rank(I(2, "area:game", "P1")) < eta.queue_rank(I(3, "P1")), True)
titles = CS.build([I(1, "ready-for-human", "owner-order")], [], scrub=lambda t: t)["titles"]
check("console title", titles[0]["t"], "הזמנה שלך · t1")
wk, part = B._work({"open": [I(1, "P3"), I(2, "area:game")], "open_complete": True}, set(), None, None)
check("panel nice is parked", part[1], "parked")
check("panel rung words", [x["rung"] for k in ("can_start", "parked") for x in wk["parts"][k]["items"]], ["פרויקט", "נחמד שיהיה"])

# #6584: express shares a scheduling rung with owner orders.
express = [I(1, "express"), I(2, "express", "owner-order"), I(3, "express", "owner-now")]
check("express start order", r.queue_order(express), [3, 2, 1])
gh = {"open": express, "open_complete": True}
work, _ = B._work(gh, set(), None, None)
expected = {1: "נתיב מהיר", 2: "הזמנה שלך", 3: "הזמנה שלך"}
check("board express labels", {x["n"]: x["rung"] for x in work["parts"]["can_start"]["items"]}, expected)
console = CN.payload("test", {"work": work}, "", False, "", scrub=lambda t: t)["state"]
check("console express labels", {x["n"]: x["w"].split(" · ")[0] for x in console["tasks"]}, expected)
waiting = [{**i, "labels": [*i["labels"], "ready-for-human"]} for i in express]
card = CS.build(waiting, [], scrub=lambda t: t)
check("status card express labels", {x["n"]: x["t"].split(" · ")[0] for x in card["titles"]}, expected)
status = D.model(express, [], [], 1_800_000_000)
check("status owner order count", status["by_rung"]["owner order"], 2)
check("status fast lane count", status["by_rung"]["fast lane"], 1)
r.write_queue(express)
queue = B._queue(Path(TMP), gh, json.loads((Path(TMP) / "queue.json").read_text())["at"])
check("board queue express labels", {x["n"]: x["rung"] for x in queue["next"]}, expected)

stopper_express = I(4, "express", "P0")
check("stopper express status count", D.model([stopper_express], [], [], 1_800_000_000)["by_rung"]["show stopper"], 1)
r.write_queue([*express, stopper_express])
check("express queue file ladder", json.loads((Path(TMP) / "queue.json").read_text())["ladder"],
      [[4, "show stopper"], [3, "owner order"], [2, "owner order"], [1, "fast lane"]])

if bad: sys.exit("FAIL #5720:\n  " + "\n  ".join(bad))
print("OK test_5720_ladder")

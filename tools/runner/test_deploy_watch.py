"""#815: the watchdog opens `Deploy failed` and the tour bug in INFRA from the cached deploy statuses (fake cache, fake gh).
Run: python3 tools/runner/test_deploy_watch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import deploy_watch as W, ghcache

ST = Path(os.environ["RUNNER_RUNS"]) / "dw.json"
def commit(oid, deploy=None, tour=None, title="Fix the map (#9)"):
    ctx = {}
    if deploy: ctx["deploy"] = {"state": deploy, "description": "", "url": f"https://run/{oid}"}
    if tour: ctx["deploy-tour"] = {"state": tour[0], "description": tour[1], "url": f"https://run/{oid}"}
    return {"oid": oid, "title": title, "ctx": ctx}
class GH:
    def __init__(self): self.calls = []
    def __call__(self, *a):
        self.calls.append(list(a)); return (0, "https://github.com/o/i/issues/77\n") if a[:2] == ("issue", "create") else (0, "")
GAMEF = ["oren2/talents.js"]
def run(deploys, open_issues=(), files=GAMEF):
    g = GH(); W.tick({"deploys": deploys, "open": list(open_issues)}, gh=g, log=lambda *_: None, path=ST, files_of=lambda r, s: files); return [c for c in g.calls if c[0] != "label"]

# the first run only records what is already there: no old issues
assert run({"o/g": [commit("a" * 40, "FAILURE")]}) == [] and ST.exists()
# a failed run -> one issue (P0, same text as the old workflow); the same run again -> none
calls = run({"o/g": [commit("b" * 40, "FAILURE"), commit("a" * 40, "FAILURE")]})
assert len(calls) == 1 and calls[0][:4] == ["issue", "create", "--title", "Deploy failed"] and "--label" in calls[0] and "P0" in calls[0], calls
assert W.fail_body("b" * 40, "https://run/" + "b" * 40) in calls[0]
assert run({"o/g": [commit("b" * 40, "FAILURE"), commit("a" * 40, "FAILURE")]}) == []
# another failure while the issue is open -> a comment on it, never a second issue
DF = [{"number": 77, "title": "Deploy failed"}]
calls = run({"o/g": [commit("c" * 40, "FAILURE"), commit("b" * 40, "FAILURE")]}, DF)
assert "already tried" not in W.fail_body("c" * 40, "u") and "says whether" in W.fail_body("c" * 40, "u")
assert calls == [["issue", "comment", "77", "--body", W.fail_body("c" * 40, "https://run/" + "c" * 40)]], calls
# a green run -> the open issue gets its 'fixed' comment (and is closed); once
calls = run({"o/g": [commit("d" * 40, "SUCCESS"), commit("c" * 40, "FAILURE")]}, DF)
assert len(calls) == 1 and calls[0][:3] == ["issue", "close", "77"] and "fixed" in calls[0][-1] and "ddddddd" in calls[0][-1], calls
assert run({"o/g": [commit("d" * 40, "SUCCESS"), commit("c" * 40, "FAILURE")]}, DF) == []
assert run({"o/g": [commit("e" * 40, "SUCCESS")]}) == []                            # green with no open issue: nothing
# a failure then the green in the same tick (INFRA): opened, then fixed using the new number
calls = run({"o/i": [commit("g" * 40, "SUCCESS"), commit("f" * 40, "FAILURE")]})
assert [c[:2] for c in calls] == [["issue", "create"], ["issue", "close"]] and calls[1][2] == "77", calls
# the tour: a fail after a passing tour -> P0 bug + express undo (same texts as before); the same run again -> none
calls = run({"o/g": [commit("h" * 40, "SUCCESS", ("FAILURE", "prev=pass; story: open a story -> no question"))]})
assert len(calls) == 1 and "Live tour failed after deploy hhhhhhh" in calls[0], calls
lab = [calls[0][i + 1] for i, x in enumerate(calls[0]) if x == "--label"]
assert lab == ["creator:deploy", "P0", "bug", "express", "ready-for-agent", "pack"] and any("Repro: story: open a story -> no question" in x for x in calls[0]), calls
assert any("git revert --no-edit " + "h" * 40 in x for x in calls[0])
assert run({"o/g": [commit("h" * 40, "SUCCESS", ("FAILURE", "prev=pass; story: open a story -> no question"))]}) == []
calls = run({"o/g": [commit("i" * 40, "SUCCESS", ("FAILURE", "prev=fail; x"))]})
assert "express" not in calls[0] and not any("git revert" in x for x in calls[0])     # broken before: fix forward, no undo
# #1541: a tooling merge is the newest commit (its deploy job was skipped: no `deploy` status); the live build is the one before it
T = ("FAILURE", "prev=pass; map: broken")
calls = run({"o/g": [commit("t" * 40, None, T, "Tooling (#1)"), commit("l" * 40, "SUCCESS", None, "Game fix (#2)")]})
assert len(calls) == 1 and "Live tour failed after deploy lllllll" in calls[0] and any("git revert --no-edit " + "l" * 40 in x for x in calls[0]), calls
assert not any("t" * 40 in x for x in calls[0])
# two deploys in one batch: the tour failed on the OLDER one; the newer good merge is never undone
calls = run({"o/g": [commit("B" * 40, "SUCCESS", ("SUCCESS", "PASS"), "Newer good (#5)"), commit("A" * 40, "SUCCESS", T, "Older bad (#4)")]})
assert len(calls) == 1 and any("git revert --no-edit " + "A" * 40 in x for x in calls[0]) and not any("B" * 40 in x for x in calls[0]), calls
# a newer commit whose deploy FAILED never went live: the failing commit is its own live build
calls = run({"o/g": [commit("F" * 40, "FAILURE", None, "Failed deploy (#7)"), commit("E" * 40, None, T, "Tour only (#6)")]})
tour = [c for c in calls if "Live tour failed" in " ".join(c)]
assert len(tour) == 1 and not any("F" * 40 in x for x in tour[0]), calls
# the live build changed no game file: never undone, the orchestrator is told in the issue
calls = run({"o/g": [commit("u" * 40, "SUCCESS", T, "Tooling (#3)")]}, files=["tools/runner/x.py", "FLOW.md"])
assert len(calls) == 1 and "express" not in calls[0] and not any("git revert" in x for x in calls[0]) and any("Orchestrator" in x for x in calls[0]), calls
calls = run({"o/g": [commit("v" * 40, "SUCCESS", T, "x")]}, files=None)      # files unreadable: no blind undo
assert "express" not in calls[0], calls
assert W.is_game_file("oren2/arcade.js") and not W.is_game_file("oren2/tests/a.js") and not W.is_game_file("FLOW.md") and W.is_game_file("oren/x.js")
# a rerun that fails again with the issue open -> a comment, not a second issue
calls = run({"o/g": [commit("i" * 40, "SUCCESS", ("SUCCESS", "PASS"))]}); assert calls == []
calls = run({"o/g": [commit("i" * 40, "SUCCESS", ("FAILURE", "prev=fail; y"))]}, [{"number": 80, "title": "Live tour failed after deploy iiiiiii"}])
assert calls == [["issue", "comment", "80", "--body", "The tour failed again on a rerun: y"]], calls
# the cache brings the statuses of both repos from the one batched query (no extra call)
node = {"deploys": {"target": {"history": {"nodes": [{"oid": "z" * 40, "messageHeadline": "t", "status": {"contexts": [
    {"context": "deploy", "state": "FAILURE", "description": "deploy or live smoke check failed", "targetUrl": "u"}]}}, {"oid": "y" * 40, "status": None}]}}}}
assert ghcache.deploys_of(node) == [{"oid": "z" * 40, "title": "t", "ctx": {"deploy": {"state": "FAILURE", "description": "deploy or live smoke check failed", "url": "u"}}},
                                    {"oid": "y" * 40, "title": "", "ctx": {}}]
assert "deploys:defaultBranchRef" in ghcache._Q and (ghcache._Q + ghcache._GAME_Q).count("status{contexts{context state description targetUrl createdAt}}") == 2   # #3725: + createdAt
assert W.tick({"open": []}, gh=GH(), path=ST) == []                                # an old cache without deploys: nothing

# #4314: read the failing run before filing. Only a cancelled pregen / superseded run (deploy job itself green) files nothing; a known flake gets ONE re-run first.
J_CANCEL = [{"name": "deploy", "conclusion": "success", "steps": []}, {"name": "pregen", "conclusion": "cancelled", "steps": []}]
J_FLAKE = [{"name": "deploy", "conclusion": "failure", "steps": [{"name": "npm ci", "conclusion": "failure"}]}]
J_REAL = [{"name": "deploy", "conclusion": "failure", "steps": [{"name": "Live smoke check", "conclusion": "failure"}]}]
assert W.classify_run(J_CANCEL)[0] == "ignore" and W.classify_run(J_FLAKE)[0] == "flake" and W.classify_run(J_REAL)[0] == "real" and W.classify_run(None)[0] == "real"
assert W.classify_run([{"name": "deploy", "conclusion": "cancelled", "steps": []}], "cancelled")[0] == "ignore"   # superseded by a newer push
def runj(jobs, deploys, concl="failure", open_issues=()):
    g = GH(); reruns = []
    W.tick({"deploys": deploys, "open": list(open_issues)}, gh=g, log=lambda *_: None, path=ST, files_of=lambda r, s: GAMEF, jobs_of=lambda repo, url: (jobs, concl), rerun=lambda repo, url: reruns.append(url)); return g.calls, reruns
runj(J_REAL, {"o/g": [commit("0" * 40, "SUCCESS")]})                                  # record state
calls, rr = runj(J_CANCEL, {"o/g": [commit("1" * 40, "FAILURE"), commit("0" * 40, "SUCCESS")]})   # the 14 Dec case
assert calls == [] and rr == [], (calls, rr)
D = {"o/g": [commit("2" * 40, "FAILURE"), commit("0" * 40, "SUCCESS")]}
calls, rr = runj(J_FLAKE, D); assert calls == [] and rr == ["https://run/" + "2" * 40], (calls, rr)   # flake: one re-run, no issue yet
calls, rr = runj(J_FLAKE, D, "running"); assert calls == [] and rr == [], (calls, rr)     # the re-run is still running: wait (third tick)
calls, rr = runj(J_FLAKE, D, "running"); assert calls == [] and rr == [], (calls, rr)     # and again
calls, rr = runj(J_FLAKE, D); assert [c[:2] for c in calls] == [["label", "create"], ["label", "create"], ["issue", "create"]] and rr == [], (calls, rr)   # re-run concluded failed: now real; the alarm label is made first
calls, rr = runj(J_REAL, {"o/g": [commit("3" * 40, "FAILURE"), commit("2" * 40, "FAILURE")]}); assert calls[1][:3] == ["label", "create", "alarm"] and "alarm" in calls[2], calls   # alarm kind label, created first
print("PASS test_deploy_watch")

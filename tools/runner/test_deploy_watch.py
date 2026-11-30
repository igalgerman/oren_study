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
def run(deploys, open_issues=()):
    g = GH(); W.tick({"deploys": deploys, "open": list(open_issues)}, gh=g, log=lambda *_: None, path=ST); return g.calls

# the first run only records what is already there: no old issues
assert run({"o/g": [commit("a" * 40, "FAILURE")]}) == [] and ST.exists()
# a failed run -> one issue (P0, same text as the old workflow); the same run again -> none
calls = run({"o/g": [commit("b" * 40, "FAILURE"), commit("a" * 40, "FAILURE")]})
assert len(calls) == 1 and calls[0][:4] == ["issue", "create", "--title", "Deploy failed"] and "--label" in calls[0] and "P0" in calls[0], calls
assert ("Deploy of " + "b" * 40 + " failed (deploy or live smoke check). Nothing new went live. Log: https://run/" + "b" * 40) in calls[0]
assert run({"o/g": [commit("b" * 40, "FAILURE"), commit("a" * 40, "FAILURE")]}) == []
# another failure while the issue is open -> a comment on it, never a second issue
DF = [{"number": 77, "title": "Deploy failed"}]
calls = run({"o/g": [commit("c" * 40, "FAILURE"), commit("b" * 40, "FAILURE")]}, DF)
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
assert lab == ["P0", "bug", "express", "ready-for-agent", "pack"] and any("Repro: story: open a story -> no question" in x for x in calls[0]), calls
assert any("git revert --no-edit " + "h" * 40 in x for x in calls[0])
assert run({"o/g": [commit("h" * 40, "SUCCESS", ("FAILURE", "prev=pass; story: open a story -> no question"))]}) == []
calls = run({"o/g": [commit("i" * 40, "SUCCESS", ("FAILURE", "prev=fail; x"))]})
assert "express" not in calls[0] and not any("git revert" in x for x in calls[0])     # broken before: fix forward, no undo
# a rerun that fails again with the issue open -> a comment, not a second issue
calls = run({"o/g": [commit("i" * 40, "SUCCESS", ("SUCCESS", "PASS"))]}); assert calls == []
calls = run({"o/g": [commit("i" * 40, "SUCCESS", ("FAILURE", "prev=fail; y"))]}, [{"number": 80, "title": "Live tour failed after deploy iiiiiii"}])
assert calls == [["issue", "comment", "80", "--body", "The tour failed again on a rerun: y"]], calls
# the cache brings the statuses of both repos from the one batched query (no extra call)
node = {"deploys": {"target": {"history": {"nodes": [{"oid": "z" * 40, "messageHeadline": "t", "status": {"contexts": [
    {"context": "deploy", "state": "FAILURE", "description": "deploy or live smoke check failed", "targetUrl": "u"}]}}, {"oid": "y" * 40, "status": None}]}}}}
assert ghcache.deploys_of(node) == [{"oid": "z" * 40, "title": "t", "ctx": {"deploy": {"state": "FAILURE", "description": "deploy or live smoke check failed", "url": "u"}}},
                                    {"oid": "y" * 40, "title": "", "ctx": {}}]
assert "deploys:defaultBranchRef" in ghcache._Q and ghcache._Q.count("status{contexts{context state description targetUrl}}") == 2
assert W.tick({"open": []}, gh=GH(), path=ST) == []                                # an old cache without deploys: nothing
print("PASS test_deploy_watch")

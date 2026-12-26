# #2660: a red name-check starts the fresh-branch redo; green / pending / already redone / a redo itself does not. python3 tools/runner/test_name_redo.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import name_redo as N

SECRET = "SECRETKIDNAME"     # a fake name: it must never reach the comment, branch or log
def pr(num, branch="lane/7", concl="FAILURE", body="Fixes #7", checks=None):
    return {"number": num, "headRefName": branch, "body": body, "isDraft": False,
            "statusCheckRollup": checks if checks is not None else [{"name": "name-check", "conclusion": concl, "status": "COMPLETED"}, {"name": "tests", "conclusion": "SUCCESS"}]}

def run(prs, state=None, start_ok=True, live=None):
    d = Path(tempfile.mkdtemp()); p = d / "s.json"
    if state: p.write_text(json.dumps(state))
    calls, logs, started = [], [], []
    def gh(*a):
        calls.append(a)
        if a[:2] == ("pr", "view"): return (0, json.dumps({"statusCheckRollup": next(p for p in live or prs if str(p["number"]) == a[2])["statusCheckRollup"]})) if live != "refused" else (1, "refused")
        return (0, json.dumps(prs)) if a[:2] == ("pr", "list") else (0, "")
    def start(pp, br, prompt): started.append((pp["number"], br, prompt)); return start_ok
    done = N.tick(gh, start, p, now=1000.0, log=logs.append)
    return done, calls, logs, started, json.loads(p.read_text())

# (1)+(2) red -> comment + redo on a new branch, once
done, calls, logs, started, st = run([pr(5)])
assert done == [5] and started[0][1] == "lane/7-redo" and "5" in st and st["5"]["head"] == "lane/7-redo", (done, st)
cm = [c for c in calls if c[:2] == ("pr", "comment")]
assert len(cm) == 1 and cm[0][2] == "5" and "name-check" in cm[0][4]
assert "origin/main" in started[0][2] and "one commit" not in started[0][2].lower() or "ONE commit" in started[0][2]
assert "gh pr close 5" in started[0][2] and "name_guard" in started[0][2] and "lists no place" in started[0][2]     # old PR closed with a link; guard before push
# (3) green / pending / no check / already redone / is itself a redo -> nothing
for p_, s_ in [(pr(5, concl="SUCCESS"), None), (pr(5, concl=""), None), (pr(5, checks=[]), None), (pr(5), {"5": {"at": 1}}),
               (pr(6, branch="lane/7-redo"), None), (pr(6, branch="lane/8", body="Redo of #5\n\nFixes #7"), None)]:
    done, calls, logs, started, _ = run([p_], s_)
    assert done == [] and not started and not [c for c in calls if c[1] == "comment"], p_
# a failed start: no comment, no state, retried next pass
done, calls, logs, started, st = run([pr(5)], start_ok=False)
assert done == [] and st == {} and not [c for c in calls if c[1] == "comment"] and "retry" in logs[0]
# #5068: the list may be some minutes old: green by now, or not readable now = no paid redo, and nothing is written (the next pass asks again)
for live_ in ([pr(5, concl="SUCCESS")], "refused"):
    done, calls, logs, started, st = run([pr(5)], live=live_)
    assert done == [] and st == {} and not started and not [c for c in calls if c[1] == "comment"], live_
# gh failure: nothing
assert N.tick(lambda *a: (1, ""), lambda *a: True, Path(tempfile.mkdtemp()) / "s.json") == []
# (4) no name anywhere: the fake name is in no PR field the module reads, and no output carries anything but numbers/branch
done, calls, logs, started, st = run([pr(5)])
out = json.dumps([calls, logs, [s[:2] for s in started], st])
assert SECRET not in out and SECRET not in started[0][2]
# no issue in branch/body -> branch from the PR number
assert N.redo_branch(pr(9, branch="claude/x", body="")) == "lane/pr9-redo"
print("test_name_redo: ok")

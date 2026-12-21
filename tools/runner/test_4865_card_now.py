"""#4865 an owner-task PR gets its merge card / approver run at once: card_now.py <pr> (one PR, no per-pass limit) and the sweep looks at owner-worker PRs first.
Run: python3 tools/runner/test_4865_card_now.py"""
import os, tempfile, json
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, merge_ok as M, card_now as C, owner_task as OT

ME = {"login": "igalgerman"}
GREEN = [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests", "startedAt": "2030-01-01T00:00:00Z"}]

def pr(n, issue):
    sha = f"{n:040d}"
    return {"number": n, "title": f"t{n}", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": sha,
            "body": f"Closes #{issue}", "statusCheckRollup": GREEN, "commits": [{"committedDate": "2030-01-01T00:00:00Z"}],
            "comments": [{"body": "VERDICT: PASS", "createdAt": "2030-01-01T00:01:00Z", "author": ME}], "files": [{"path": "tools/runner/x.py"}], "baseRefName": "main"}

# ---- the sweep: with more candidates than the per-pass limit, the owner-worker PR goes first ----
asked = []
M.recorded = lambda pr, sha, cs=None: False
M.ensure_item = lambda pr, issues, sha, title, verdict, repo, **k: asked.append(pr) or "url"
labels = {101: [], 102: [], 103: [], 104: ["owner-worker"]}
prs = [pr(1, 101), pr(2, 102), pr(3, 103), pr(9, 104)]
got = R.merge_ok_sweep(prs, issue_labels=lambda n: labels[n], first=lambda pr, labels: "")
assert 9 in got and asked[0] == 9 and len(asked) == 3, asked
asked.clear(); R._SWEEP_LOOKED.clear()
labels[104] = []
assert 9 not in R.merge_ok_sweep(prs, issue_labels=lambda n: labels[n], first=lambda pr, labels: ""), "without the label the old order holds (lowest number first)"

# ---- #3897: the sweep keeps its 'last looked' times only for the heads of the open PRs it was given (closed PRs and old heads are dropped) ----
R._SWEEP_LOOKED.clear(); R._SWEEP_LOOKED.update({(77, "old"): 1.0, (1, "stale-head"): 2.0})
R.merge_ok_sweep(prs, issue_labels=lambda n: labels[n], first=lambda pr, labels: "")
assert set(R._SWEEP_LOOKED) <= {(p["number"], p["headRefOid"]) for p in prs} and R._SWEEP_LOOKED, R._SWEEP_LOOKED
R._SWEEP_LOOKED[(2, f"{2:040d}")] = 5.0
R.merge_ok_sweep([pr(9, 104)], limit=None, issue_labels=lambda n: labels[n], first=lambda pr, labels: "")      # card_now's one-PR call: never prunes the sweep's record of the other PRs
assert (2, f"{2:040d}") in R._SWEEP_LOOKED, R._SWEEP_LOOKED

# ---- card_now: one PR, no limit, one plain line ----
assert C.outcome(9, "ab" * 20, True, False, False) == "PR #9 head abababa: merge-OK card asked"
assert "approver" in C.outcome(9, "ab" * 20, False, True, False)
assert "already asked" in C.outcome(9, "ab" * 20, False, False, True)
assert "nothing to ask now" in C.outcome(9, "ab" * 20, False, False, False)
assert C.main([]) == 2 and C.main(["x"]) == 2
R.gh = lambda *a, **k: (1, "")
assert C.main(["9"]) == 1, "unreadable: says so, asks nothing"
seen = {}
R.gh = lambda *a, **k: (0, json.dumps(pr(9, 104)))
R.merge_ok_sweep = lambda prs, limit="x", **k: seen.update(prs=prs, limit=limit) or [9]
assert C.main(["9"]) == 0 and seen["limit"] is None and seen["prs"][0]["number"] == 9, seen

# ---- the owner-task worker is told to run it ----
line = OT.spawn_cmd("hc", 4865, "do it", "local", ".")[-1]
assert "tools/runner/card_now.py" in line and "PASS" in line, line
print("ok #4865 owner-task PR: card or approver now, owner-worker PRs first in the sweep")

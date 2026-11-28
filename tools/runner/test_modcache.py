"""#948 inspector mod cache: owner questions + PRs waiting for the owner's merge OK. Run: python3 tools/runner/test_modcache.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import modcache as M

pr = lambda n, labels, head="lane/%d", draft=False, body="", state="OPEN": {"number": n, "isDraft": draft, "headRefName": head % n if "%d" in head else head,
                                                                 "body": body, "state": state, "labels": [{"name": l} for l in labels]}
prs = [pr(1, ["owner-merge"]), pr(2, ["no-automerge"]), pr(3, ["owner-merge"]), pr(4, []), pr(5, ["owner-merge"], draft=True),
       pr(6, ["owner-merge"], head="claude/x", body="Fixes igalgerman/oren_study#60"),
       pr(7, ["owner-merge"], state="MERGED"), pr(8, ["no-automerge"], state="CLOSED")]
# only PASS-reviewed, non-draft, owner-gated PRs count; the issue comes from the lane/<n> branch or the 'Fixes #n' line
assert M.waiting_for_owner(prs, {1, 2, 5, 7, 8, 60}) == [1, 2, 6], M.waiting_for_owner(prs, {1, 2, 5, 7, 8, 60})   # merged / closed PRs (7, 8) never count
assert M.waiting_for_owner(prs, set()) == []

d = Path(tempfile.mkdtemp()); f = d / "inspector_mod.json"
M.write(f, now=1000, owner_q=2, prs_waiting=[1, 2])
assert json.loads(f.read_text()) == {"at": 1000, "owner_q": 2, "prs_waiting": 2}
M.write(f, now=1001, owner_q=None, prs_waiting=[])      # unknown owner_q stays null, never 0
assert json.loads(f.read_text())["owner_q"] is None
print("ok #948 modcache")

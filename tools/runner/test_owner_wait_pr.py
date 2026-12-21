#!/usr/bin/env python3
"""#5060 (owner add 21 Dec): `owner_todo wait` accepts a PR number; a step whose owner part is done and that only waits for a PR shows "waits for PR n (CI failed)"
and is not in "needs you". Run: python3 tools/runner/test_owner_wait_pr.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="owp-runs-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_wait as W

NOW, R = 1_800_000_000, "o/i"
pr = lambda n, ci="SUCCESS", state="OPEN": {"number": n, "state": state, "title": f"pr {n}", "statusCheckRollup": [{"state": ci}], "labels": []}
CACHE = {"open": [{"number": 7, "title": "x", "labels": [], "body": ""}], "closed": [], "open_complete": True, "prs": [pr(5059, "FAILURE"), pr(5060), pr(5061, state="MERGED")]}
todo = lambda k: {"key": k, "repo": R, "issue": None}
runs = Path(tempfile.mkdtemp(prefix="owp-"))
(runs / "gh_cache.json").write_text(json.dumps(CACHE), encoding="utf-8")

# a PR number is accepted (it is no issue), a merged / unknown one is refused (it would hide the item)
W.set_wait(runs, "t4119", issue=5059, now=NOW); W.set_wait(runs, "t1607", issue=5060, now=NOW)
assert W._read(runs / W.FILE)["t4119"]["pr"] == 5059 and "issue" not in W._read(runs / W.FILE)["t4119"]
for bad in (5061, 99999):
    try: W.set_wait(runs, "x", issue=bad); raise AssertionError(f"accepted {bad}")
    except ValueError: pass

# the row says which PR and what is wrong with it; a green one just waits
ex = W._read(runs / W.FILE)
rows = W.compute([todo("t4119"), todo("t1607"), todo("free")], [], CACHE, [], ex, NOW, R)
assert sorted(rows) == ["t1607", "t4119"], "the step that waits for a PR is not in needs you; the free one is"
assert rows["t4119"]["on"] == "PR 5059 (הבדיקות נכשלו)" and rows["t4119"]["when"], rows
assert rows["t1607"]["on"] == "PR 5060" and rows["t1607"]["when"], rows

# the wait ends when the PR merges or closes (and is deleted by update())
merged = {**CACHE, "prs": [pr(5059, state="MERGED"), pr(5060)]}
assert sorted(W.compute([todo("t4119"), todo("t1607")], [], merged, [], ex, NOW, R)) == ["t1607"]
(runs / "gh_cache.json").write_text(json.dumps(merged), encoding="utf-8")
W.update([todo("t4119"), todo("t1607")], [], R, runs, NOW)
assert sorted(W._read(runs / W.FILE)) == ["t1607"], W._read(runs / W.FILE)
print("ok")

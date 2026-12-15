"""#3874: the runner and watchdog read ALL open issues (not the newest 200): a held merge approval and a pick of an old issue work past 200 open issues;
the merge-gap wait is not longer than the canary merge deadline; a new capped read of the open-issue list in tools/runner fails here.
Run: python3 tools/runner/test_3874_open_issue_cap.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, use_it as U, mergegap as MG, canary as C

# 1) static (a title search `--search` is a lookup, not a list read): no capped read of the open-issue list (issue list --state open --limit <= 1000), in any non-test file of tools/runner
CAP = re.compile(r'"issue",\s*"list",\s*"--state",\s*"open",[^\n]*?"--limit",\s*"(\d+)"')
bad = []
for f in sorted(Path(__file__).parent.glob("*.py")):
    if f.name.startswith("test_"): continue
    for m in CAP.finditer(f.read_text(encoding="utf-8")):
        if int(m.group(1)) < 1000 and '"--label"' not in m.group(0) and '"--search"' not in m.group(0): bad.append(f"{f.name}: --limit {m.group(1)}")
assert not bad, "capped read of the open-issue list: " + ", ".join(bad)

# 2) REST launch list: 250 open issues over 3 pages -> all 250 (+ pull requests dropped)
ALL = [{"number": n, "labels": [], "created_at": "x", "updated_at": "x", "title": "t", "body": "", "user": {"login": "u"}} for n in range(1000, 750, -1)]
ALL.insert(5, {"number": 9999, "pull_request": {}, "labels": []})
def fake_run(cmd):
    page = int(re.search(r"&page=(\d+)", cmd[-1]).group(1)); return 0, json.dumps(ALL[(page - 1) * 100:page * 100])
rc, txt = U.rest_issues("x/y", fake_run); got = [i["number"] for i in json.loads(txt)]
assert rc == 0 and len(got) == 250 and 751 in got and 9999 not in got, len(got)

# 3) a held merge approval of an issue older than the newest 200 is resumed (hold released after the approval) and the old ready issue is chosen
issues = [{"number": n, "labels": ["ready-for-agent"]} for n in range(1, 251)]       # #1 is the 250th newest
H = "b" * 40
R.merge_ok_hold  # exists
R.BEHIND_BY = lambda pr, sha: 0      # #3830: a held model head asks GitHub if main moved; not in this test
f = R._resume_file(1, "merge_ok_hold"); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps({"sha": H, "pr": 7, "model": "opus", "kind": "x", "issues": [1]}), encoding="utf-8")
approved = [False]
R._approved_for = lambda pr, sha, iss: approved[0]; R.approver_first_stuck = lambda *a, **k: False
info = {"pr": 7, "sha": H}
out = R.open_pr_resumes([i for i in issues if i["number"] in (1, 2)], lambda n: info if n == 1 else None)
assert [c["number"] for c in out] == [2], "old issue held: not started, the next one is"
approved[0] = True
out = R.open_pr_resumes([i for i in issues if i["number"] in (1, 2)], lambda n: info if n == 1 else None)
assert not f.exists(), "after the approval the old issue's hold is released (it is no longer held)"

# 4) merge-gap fallback wait <= canary merge deadline
dl = dict(C.STEPS)["merge"]
assert MG.MERGE_AFTER_MIN <= dl, (MG.MERGE_AFTER_MIN, dl)
print("test_3874_open_issue_cap: ok")

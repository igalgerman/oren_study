"""#3874: the runner and watchdog read ALL open issues (not the newest 200): a held merge approval and a pick of an old issue work past 200 open issues;
the merge-gap wait is not longer than the canary merge deadline; a new capped read of the open-issue list in tools/runner fails here.
Run: python3 tools/runner/test_3874_open_issue_cap.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, use_it as U, mergegap as MG, canary as C

# 1) static: no capped read of the open-issue list (issue list --state open --limit <= 1000), in any non-test file of tools/runner
CALL = re.compile(r'"issue",\s*"list",[^\n]*')
bad = []
for f in sorted(Path(__file__).parent.glob("*.py")):
    if f.name.startswith("test_"): continue
    for m in CALL.finditer(f.read_text(encoding="utf-8")):
        line = m.group(0)      # flags in any order (--repo, --label before --state/--limit are covered too)
        lim = re.search(r'"(?:--limit|-L)",\s*"(\d+)"', line)
        if re.search(r'"(?:--state|-s)",\s*"open"', line) and not re.search(r'"(?:--label|-l)"', line) and lim and int(lim.group(1)) < 1000: bad.append(f"{f.name}: --limit {lim.group(1)}")
assert not bad, "capped read of the open-issue list: " + ", ".join(bad)

# 2) REST launch list: 250 open issues over 3 pages -> all 250 (+ pull requests dropped)
ALL = [{"number": n, "labels": [], "created_at": "x", "updated_at": "x", "title": "t", "body": "", "user": {"login": "u"}} for n in range(1000, 750, -1)]
ALL.insert(5, {"number": 9999, "pull_request": {}, "labels": []})
def fake_run(cmd):
    page = int(re.search(r"&page=(\d+)", cmd[-1]).group(1)); return 0, json.dumps(ALL[(page - 1) * 100:page * 100])
rc, txt = U.rest_issues("x/y", fake_run); got = [i["number"] for i in json.loads(txt)]
assert rc == 0 and len(got) == 250 and 751 in got and 9999 not in got, len(got)

# 2b) the REST cut at PAGES is not silent: a full last page prints a log line
import io, contextlib
full = lambda cmd: (0, json.dumps([{"number": 1, "labels": [], "created_at": "x", "updated_at": "x", "title": "t", "body": "", "user": {"login": "u"}}] * 100))
buf = io.StringIO()
import issue_rest as IR
with contextlib.redirect_stderr(buf): IR.read(["gh", "issue", "list", "--state", "open", "--limit", "5000", "--json", "number"], lambda c: full(c), "x/y")
assert "cut" in buf.getvalue(), "rest_issues cut at the page limit must log"

# 3) a held merge approval of an issue older than the newest 200 is resumed (hold released after the approval) and the old ready issue is chosen
issues = [{"number": i["number"], "labels": ["ready-for-agent"]} for i in json.loads(txt)]       # the 250 issues from rest_issues; #751 is the oldest
H = "b" * 40
R.merge_ok_hold  # exists
R.BEHIND_BY = lambda pr, sha: 0      # #3830: a held model head asks GitHub if main moved; not in this test
f = R._resume_file(751, "merge_ok_hold"); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps({"sha": H, "pr": 7, "model": "opus", "kind": "x", "issues": [751]}), encoding="utf-8")
approved = [False]
R._approved_for = lambda pr, sha, iss: approved[0]; R.approver_first_stuck = lambda *a, **k: False
info = {"pr": 7, "sha": H}
out = R.open_pr_resumes([i for i in issues if i["number"] in (751, 752)], lambda n: info if n == 751 else None)
assert [c["number"] for c in out] == [752], "old issue held: not started, the next one is"
approved[0] = True
out = R.open_pr_resumes([i for i in issues if i["number"] in (751, 752)], lambda n: info if n == 751 else None)
assert not f.exists(), "after the approval the old issue's hold is released (it is no longer held)"

# 4) merge-gap fallback wait <= canary merge deadline
dl = dict(C.STEPS)["merge"]
assert MG.MERGE_AFTER_MIN <= dl, (MG.MERGE_AFTER_MIN, dl)
print("test_3874_open_issue_cap: ok")

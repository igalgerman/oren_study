"""#2052: conflict churn. Run: python3 tools/runner/test_churn.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import churn, conflicts, file as F

# causes
prs = [{"number": 1, "files": ["oren2/talents.js", "oren2/index.html"]}, {"number": 2, "files": ["oren2/talents.js"]},
       {"number": 3, "files": ["oren2/index.html"]}, {"number": 4, "files": ["tools/x.py"]}]
assert churn.cause_of(prs[0], prs) == "overlapping issues"
assert churn.cause_of(prs[2], prs) == "same files"
assert churn.cause_of(prs[3], prs) == "stale base"

# daily line lists the top causes, most frequent first
ev = [{"cause": "same files"}] * 3 + [{"cause": "stale base"}]
assert churn.summary_line(ev) == "CONFLICTS: 4 resolve runs in 24 h (target under 10): same files 3, stale base 1 (#2052)", churn.summary_line(ev)
assert "none" in churn.summary_line([])
p = os.path.join(os.environ["RUNNER_RUNS"], "c.jsonl")
churn.record(7, "same files", now=100, path=p); churn.record(8, "stale base", now=10**9, path=p)
assert [e["pr"] for e in churn.read(p, since=1000)] == [8]
assert "stale base 1" in churn.line_now(now=10**9 + 5, path=p)

# #3496: the line also names the files other open PRs share with the conflicting PR, most frequent first
assert churn.shared_files(prs[0], prs) == ["oren2/talents.js"] and churn.shared_files(prs[3], prs) == []
ev = [{"cause": "overlapping issues", "files": ["a.py", "b.py"]}, {"cause": "overlapping issues", "files": ["a.py"]}, {"cause": "stale base"}]
assert churn.summary_line(ev).endswith("top files: a.py 2, b.py 1 (#2052, #3496)"), churn.summary_line(ev)
assert "top files" not in churn.summary_line([{"cause": "stale base"}])

# conflicts.tick records the cause when it starts a resolve run
dirty = {"number": 9, "headRefName": "lane/9", "headRefOid": "a", "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY",
         "autoMergeRequest": {}, "isDraft": False, "body": "", "comments": [], "files": [{"path": "oren2/index.html"}]}
import json
conflicts.tick([], lambda n: set(), lambda *a: (0, json.dumps([dirty])), lambda a: True, lambda t: None, os.path.join(os.environ["RUNNER_RUNS"], "conflicts.json"), now=1000)
assert [e["cause"] for e in churn.read()] == ["same files"], churn.read()
dirty2 = {**dirty, "number": 10, "headRefOid": "b", "files": [{"path": "tools/x.py"}]}
other = {"number": 11, "files": [{"path": "tools/x.py"}]}
import time as _t
conflicts.tick([], lambda n: set(), lambda *a: (0, json.dumps([dirty2, {**other, "headRefName": "lane/11", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN"}])), lambda a: True, lambda t: None, os.path.join(os.environ["RUNNER_RUNS"], "conflicts2.json"), now=1000)
assert churn.read()[-1]["files"] == ["tools/x.py"], churn.read()

# intake: overlapping open issue -> Blocked by added automatically
opens = [{"number": 5, "title": "Fix talents", "body": "edit oren2/talents.js"}, {"number": 6, "title": "other", "body": "tools/zzz.py"},
         {"number": 7, "title": "built only", "body": "oren2/index.html"}]
body, bl = churn.with_blocked_by("New", "change oren2/talents.js and oren2/index.html", opens)
assert bl == [5] and body.startswith("Blocked by: #5\n\n"), (bl, body)
assert churn.with_blocked_by("New", "no files here", opens) == ("no files here", [])
assert churn.with_blocked_by("New", "Blocked by: #6\nedit oren2/talents.js", opens)[1] == []     # already declared
# file.py intake applies it end to end
class R_:
    returncode = 0; stdout = json.dumps(opens); stderr = ""
b, bl = F.add_blocked_by("o/r", "New", "see oren2/talents.js", run=lambda *a, **k: R_)
assert bl == [5] and "Blocked by: #5" in b
class Bad:
    returncode = 1; stdout = ""; stderr = ""
assert F.add_blocked_by("o/r", "New", "see oren2/talents.js", run=lambda *a, **k: Bad)[1] == []
print("ok")

# #2916: issues that name no file are compared by their title words
t_opens = [{"number": 20, "title": "Owner task: make the rocket mission sound louder", "body": "no files"},
           {"number": 21, "title": "Fix the shop coin counter overflow", "body": ""}]
assert churn.overlap_blockers("Owner task: rocket mission sound louder", "none", t_opens) == [20]
assert churn.overlap_blockers("Add dragon sticker album page", "none", t_opens) == []
assert churn.with_blocked_by("Make rocket mission sound louder please", "x", t_opens)[1] == [20]
print("ok title overlap")

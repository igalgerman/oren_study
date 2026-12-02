"""#1667: merged PR with an owner-action marker -> one console card + one notice; no marker no card; duplicate merge event no second card.
Run: python3 tools/runner/test_owner_action.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import re
from pathlib import Path
import owner_action as A, owner_todo as T, console_mirror as CM
assert not re.search(r"igalgerman/\w", Path(A.__file__).read_text(encoding="utf-8")), "repo name hard-coded"
NOW = 1_800_000_000
rows = {}
def http(method, url, key, body=None):
    p = url.split("/api/console")[1].split("?")[0]
    if p == "/todo": rows.setdefault(body["key"], dict(body, status="open", created_at=NOW * 1000)); return 200, {}
    if p == "/todos": return 200, {"todos": list(rows.values())}
    return 404, {}
CM.http = http
C = {"url": "https://x.test", "push_key": "p", "read_key": "r"}
def gh_for(prs, issues):
    def gh(path):
        if path.startswith("search/issues"): return 0, {"items": prs}
        m = re.fullmatch(r"repos/o/g/issues/(\d+)(/comments.*)?", path)
        if m: return (0, issues[int(m.group(1))].get("comments", [])) if m.group(2) else (0, issues[int(m.group(1))])
        return 1, None
    return gh
pr = lambda n, body: {"number": n, "title": "fix", "body": body, "labels": []}
issues = {10: {"title": "credit lane", "body": "x\nOWNER-ACTION: להפעיל את נתיב הקרדיט\nOWNER-SCRIPT: tools/owner_scripts/x.py", "labels": []},
          11: {"title": "plain", "body": "nothing", "labels": []},
          12: {"title": "label one", "body": "", "labels": [{"name": "owner-action"}]},
          13: {"title": "c", "body": "", "labels": [], "comments": [{"body": "OWNER-ACTION: לאשר מפתח"}]}}
sent = []
# marker present -> one card + one notice (script linked as a step)
g = gh_for([pr(100, "Fixes #10")], issues)
assert A.scan(C, "o/g", "game", g, send=sent.append, now=NOW) == {"added": 1, "exists": 0, "none": 0}
assert len(rows) == 1 and len(sent) == 1 and "נתיב הקרדיט" in sent[0]
card = next(iter(rows.values())); assert card["steps_he"][0] == "להפעיל את נתיב הקרדיט" and "x.py" in card["steps_he"][1] and card["issue"] == 10
# duplicate merge event / re-scan / second PR for the same issue -> no second card, no second notice
assert A.scan(C, "o/g", "game", g, send=sent.append, now=NOW)["added"] == 0
g2 = gh_for([pr(100, "Fixes #10"), pr(101, "Closes #10")], issues)
assert A.scan(C, "o/g", "game", g2, send=sent.append, now=NOW)["added"] == 0 and len(rows) == 1 and len(sent) == 1
# marker absent -> no card
assert A.scan(C, "o/g", "game", gh_for([pr(102, "Fixes #11")], issues), send=sent.append, now=NOW) == {"added": 0, "exists": 0, "none": 1}
assert len(rows) == 1
# label, comment and PR-body markers
assert A.scan(C, "o/g", "game", gh_for([pr(103, "Fixes #12"), pr(104, "Fixes #13"), pr(105, "OWNER-ACTION: צעד בגוף ה-PR")], issues), send=sent.append, now=NOW)["added"] == 3
assert len(rows) == 4 and len(sent) == 4
print("ok")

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
calls = []
LIST_MISS = set()   # issue numbers the list read does not return (a fallback single read)
OWN = {"login": "igalgerman"}
def gh_for(prs, issues):
    def gh(path):
        calls.append(path)
        if path.startswith("search/issues"): return 0, {"items": prs}
        if path.startswith("repos/o/g/issues?"): return 0, [dict(v, number=k) for k, v in issues.items() if k not in LIST_MISS]   # #4724: the one list read per scan
        m = re.fullmatch(r"repos/o/g/issues/(\d+)(/comments.*)?", path)
        if m: return (0, issues[int(m.group(1))].get("comments", [])) if m.group(2) else (0, issues[int(m.group(1))])
        return 1, None
    return gh
pr = lambda n, body, user=OWN: {"number": n, "title": "fix", "body": body, "labels": [], "user": user, "updated_at": "t1"}
issues = {10: {"title": "credit lane", "body": "x\nOWNER-ACTION: להפעיל את נתיב הקרדיט\nOWNER-SCRIPT: tools/owner_scripts/x.py\nOWNER-KEEP: money", "labels": [], "user": OWN, "updated_at": "u1"},
          11: {"title": "plain", "body": "nothing", "labels": [], "user": OWN, "updated_at": "u1"},
          12: {"title": "label one", "body": "OWNER-KEEP: settings", "labels": [{"name": "owner-action"}], "user": OWN, "updated_at": "u1"},
          13: {"title": "c", "body": "", "labels": [], "user": OWN, "updated_at": "u1", "comments": [{"body": "OWNER-ACTION: לאשר מפתח\nOWNER-KEEP: secret", "user": OWN}]}}
sent = []
# #5654: with the self-managed rules on a new step is a card but no push of its own (the 09:00 text counts it)
import owner_auto as OA
OA.self_managed = lambda home=None: True
assert A.scan(C, "o/g", "game", gh_for([pr(100, "Fixes #10")], issues), send=sent.append, now=NOW) == {"added": 1, "exists": 0, "none": 0}
assert len(rows) == 1 and not sent, ("switch on: no push of its own", sent)
assert T.daily_text(list(rows.values()), NOW + 86400 * 2), "the step is in the 09:00 text"
rows.clear(); OA.self_managed = lambda home=None: False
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
assert A.scan(C, "o/g", "game", gh_for([pr(103, "Fixes #12"), pr(104, "Fixes #13"), pr(105, "OWNER-ACTION: צעד בגוף ה-PR\nOWNER-KEEP: account-click")], issues), send=sent.append, now=NOW)["added"] == 3
assert len(rows) == 4 and len(sent) == 4
# #1667 fix 2: a marker from an untrusted author (public repo) makes no card and no notice: comment, issue body, PR body
BAD = {"login": "stranger"}
bad = {20: {"title": "t", "body": "", "labels": [], "user": OWN, "updated_at": "u1", "comments": [{"body": "OWNER-ACTION: להריץ משהו\nOWNER-SCRIPT: x.sh", "user": BAD}]},
       21: {"title": "t", "body": "OWNER-ACTION: מהזר", "labels": [], "user": BAD, "updated_at": "u1"}}
rows_n, sent_n = len(rows), len(sent)
r = A.scan(C, "o/g", "game", gh_for([pr(200, "Fixes #20"), pr(201, "Fixes #21"), pr(202, "OWNER-ACTION: גוף של זר", BAD)], bad), send=sent.append, now=NOW)
assert r == {"added": 0, "exists": 0, "none": 3} and len(rows) == rows_n and len(sent) == sent_n, r
# #1667 fix 1: a scan with memory (seen) reads an unchanged PR/issue again with NO issue and NO comment call; a changed issue is read again
g = gh_for([pr(100, "Fixes #10"), pr(102, "Fixes #11")], issues); seen = {}
calls.clear(); A.scan(C, "o/g", "game", g, send=sent.append, now=NOW, seen=seen)
assert sum(c.endswith("/comments?per_page=100") for c in calls) == 2 and len(seen) == 2, calls
calls.clear(); r = A.scan(C, "o/g", "game", g, send=sent.append, now=NOW, seen=seen)
assert [c for c in calls if "comments" in c] == [] and r["exists"] == 2 and r["added"] == 0, (calls, r)
issues[11]["updated_at"] = "u2"; issues[11]["comments"] = [{"body": "OWNER-ACTION: צעד חדש\nOWNER-KEEP: account-click", "user": OWN}]   # a new comment later: noticed
calls.clear(); r = A.scan(C, "o/g", "game", g, send=sent.append, now=NOW, seen=seen)
assert len([c for c in calls if "comments" in c]) == 1 and r["added"] == 1, (calls, r)
# A later page can make a card, even when it must be retried on the next scan.
first_page = [pr(700, "OWNER-ACTION: first page step\nOWNER-KEEP: settings")]
first_page += [pr(n, "") for n in range(701, 800)]
second_page = [pr(800, "OWNER-ACTION: second page step\nOWNER-KEEP: settings")]
pages, scan_logs = [], []
def paged(path):
    if path.startswith("search/issues"):
        page = int(re.search(r"&page=(\d+)", path).group(1)) if "&page=" in path else 1
        pages.append(page)
        if page == 1: return 0, {"items": first_page, "total_count": 101}
        if page == 2 and fail_page: return 1, None
        if page == 2: return 0, {"items": second_page, "total_count": 101}
    return gh_for([], {})(path)

real_log = CM.log
CM.log = scan_logs.append
for fail_page in (False, True):
    rows.clear()
    pages.clear()
    scan_logs.clear()
    seen = {}
    r = A.scan(C, "o/g", "game", paged, now=NOW, seen=seen)
    assert pages == [1, 2], pages
    assert {row["issue"] for row in rows.values()} == ({700} if fail_page else {700, 800}), r
    if fail_page:
        assert any("o/g" in line and "page 2" in line for line in scan_logs), scan_logs
        fail_page = False
        pages.clear()
        r = A.scan(C, "o/g", "game", paged, now=NOW, seen=seen)
        assert pages == [1, 2] and r == {"added": 1, "exists": 100, "none": 0}, (pages, r)
        assert {row["issue"] for row in rows.values()} == {700, 800}, rows
    else:
        assert not scan_logs, scan_logs
CM.log = real_log

# tick: two ticks inside EVERY make ONE search; a tick after EVERY scans again
g = gh_for([pr(100, "Fixes #10")], issues); A.OT._gh = g; A.STATE = Path(os.environ["RUNNER_RUNS"]) / "owner_action_test.json"
calls.clear()
assert A.tick(C, send=sent.append, now=NOW) is False and A.tick(C, send=sent.append, now=NOW + 60) is False
assert sum(c.startswith("search/issues") for c in calls) == len(A.OT.projects()) and calls, calls
n1 = sum(c.startswith("search/issues") for c in calls)
A.tick(C, send=sent.append, now=NOW + A.EVERY + 1)
assert sum(c.startswith("search/issues") for c in calls) == 2 * n1, calls
# #4019: a merged PR whose OWNER-SCRIPT already has a seed card adds no second card; one with no seed card still adds one (above: x.py)
rows.clear(); sent.clear()
issues[30] = {"title": "dot", "body": "OWNER-ACTION: להפעיל DO\nOWNER-SCRIPT: tools/owner_scripts/3321_dot_powers.py", "labels": [], "user": OWN, "updated_at": "u1"}
assert A.scan(C, "o/g", "game", gh_for([pr(300, "Fixes #30")], issues), send=sent.append, now=NOW) == {"added": 0, "exists": 1, "none": 0} and not rows and not sent, "seed card exists: no oa- card"
assert A.scan(C, "o/g", "game", gh_for([pr(301, "Fixes #10")], issues), send=sent.append, now=NOW)["added"] == 1 and len(rows) == 1, "no seed card: still added"
# #4724: one scan reads the linked issues with ONE list read, never one read per merged PR (40-50 merged PRs a day abandoned todo_tick at 120 s)
many = {500 + k: {"title": "t", "body": "nothing", "labels": [], "user": OWN, "updated_at": "u1"} for k in range(30)}
calls.clear(); r = A.scan(C, "o/g", "game", gh_for([pr(600 + k, f"Fixes #{500 + k}") for k in range(30)], many), send=sent.append, now=NOW)
per_issue = [c for c in calls if re.fullmatch(r"repos/o/g/issues/\d+", c)]
assert per_issue == [] and r["none"] == 30, ("a read per card", per_issue[:3], len(per_issue))
assert sum(c.startswith("repos/o/g/issues?") for c in calls) == 1, calls[:5]
assert all("sort=updated&direction=desc" in c for c in calls if c.startswith("repos/o/g/issues?")), ("#4870: the page cap keeps the most recently updated", calls[:5])
# an issue the list does not return (older than the window) is still read on its own: the marker is not lost
LIST_MISS.add(10); rows.clear(); sent.clear()
calls.clear(); r = A.scan(C, "o/g", "game", gh_for([pr(100, "Fixes #10")], issues), send=sent.append, now=NOW)
assert r["added"] == 1 and "repos/o/g/issues/10" in calls, (r, calls)
LIST_MISS.clear()
# #6679: a card the console did not take is kept and tried again, also after its PR left the scan window: never dropped silently
rows.clear(); sent.clear(); A.STATE = Path(os.environ["RUNNER_RUNS"]) / "owner_action_6679.json"
down = lambda method, url, key, body=None: (400, {"error": "bad request"}) if url.endswith("/api/console/todo") else http(method, url, key, body)
CM.http = down; A.OT._gh = gh_for([pr(100, "Fixes #10")], issues); A.OT.projects = lambda cfg=None, reg=None: {"game": ["o/g"]}
A.tick(C, send=sent.append, now=NOW)
assert not rows and not sent
CM.http = http; A.OT._gh = gh_for([], issues)      # days later: the merged PR is outside the window
A.tick(C, send=sent.append, now=NOW + 3 * 86400)
assert len(rows) == 1 and len(sent) == 1, ("the refused card is saved later, with its one notice", rows, sent)
A.tick(C, send=sent.append, now=NOW + 4 * 86400)
assert len(rows) == 1 and len(sent) == 1, "once saved it is not tried again"
print("ok")

"""#5758: the governor's 'ready now' line asks GitHub nothing: a task with a Due time ahead and a stacked blocker are answered from the saved holds and the cached
open list (its live reads made `governor.py status` take 106-200 s while GitHub refused). Run: python3 tools/runner/test_5758_status_no_gh.py"""
import os, sys, json, time, tempfile
from pathlib import Path
_T = tempfile.TemporaryDirectory(); os.environ["RUNNER_RUNS"] = _T.name
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R, ready_hold as RH, ghcache, gh_http, due

R.RUNS = Path(_T.name)
asked = []
def no_gh(*a, **k): asked.append(a); raise AssertionError(f"asked GitHub: {a}")
R.gh = R.run = ghcache.call = gh_http._ask = no_gh

when = time.strftime("%Y-%m-%d 12:00", time.localtime(time.time() + 3 * 86400))
assert due.due_of(f"Due: {when}")[1] > time.time()
def it(n, body="", *labels): return {"number": n, "title": f"t{n}", "body": body, "labels": [{"name": l} for l in ("ready-for-agent", "pack", *labels)]}
for n, up in ((30, 29), (31, 28)):      # two tasks wait for the owner's merge-OK, stacked on 29 (still open) and on 28 (closed)
    (R.RUNS / str(n)).mkdir(); (R.RUNS / str(n) / "merge_ok_hold").write_text(json.dumps({"pr": 900 + n, "sha": "a" * 40}), encoding="utf-8")
    (R.RUNS / str(n) / "stacked_on").write_text(json.dumps({str(up): {"pr": 900 + up, "sha": "b" * 40}}), encoding="utf-8")
cache = {"prs": [], "open": [it(1), it(2, f"Due: {when}"), it(3, f"Due: {when}"), it(29, "", "in-progress"), it(30, "", "in-progress"), it(31, "", "in-progress"),
                             it(4, "Blocked by: #30"), it(5, "Blocked by: #31")]}
(R.RUNS / "due_skip.json").write_text(json.dumps({"2": f"waits for its live check: PR merged, Due: {when} (#5455)"}), encoding="utf-8")

real = RH.split; got = {}
def spy(*a, **k): got.clear(); got.update(real(*a, **k)); return got
RH.split = spy
line = RH.owner_line_cached(cache=cache)
assert not asked, asked
assert got.get("due") == [2], got                       # the last pass held it; 3 has a Due time but no merged PR: startable
assert got["startable"] == [1, 3, 5], got               # 4 waits (30 stands on the open 29), 5 may start
assert line.startswith("3 issues can run now of"), line

# outside the status line the start checks still ask GitHub, and a broken file holds nothing
assert R.due_hold(3, f"Due: {when}").startswith("waits: its Due time") and asked, "a real start check asks, and an unreadable answer is not started"
asked.clear(); (R.RUNS / "due_skip.json").write_text("not json", encoding="utf-8")
assert RH.owner_line_cached(cache=cache).startswith("4 issues can run now of") and not asked, asked
assert getattr(R._OPEN_LIST, "v", None) is None
# #5562: a saved after-merge hold (no Due) is answered from the cache too; a saved Due hold whose time passed holds nothing
(R.RUNS / "due_skip.json").write_text(json.dumps({"1": "waits for the after-merge step: its reviewed PR #88 is merged (#5562)", "2": "waits for its live check (#5455)"}), encoding="utf-8")
with R.answers_from_cache(cache["open"]):
    assert R.due_hold(1, "").endswith("(#5562)") and R.due_hold(2, "") == "" and not asked, asked

# #5857: a ready task whose own PR is stacked, and one over its token ceiling, are answered from the cached PR list too
def pr(num, n): return {"number": num, "state": "OPEN", "headRefName": f"lane/{n}", "headRefOid": "c" * 40, "body": "", "labels": []}
R.pr_resume_info = lambda p: {"pr": p["number"], "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": p["headRefOid"], "review": "", "test": "TEST: PASS"}      # only the merge is left
for n, up_pr in ((6, 929), (7, 950)):      # 6: its parent's PR 929 is still open; 7: its parent's PR 950 is no longer open, the parent task is
    (R.RUNS / str(n)).mkdir(); (R.RUNS / str(n) / "stacked_on").write_text(json.dumps({"29": {"pr": up_pr, "sha": "b" * 40}}), encoding="utf-8")
(R.RUNS / "10").mkdir(); (R.RUNS / "10" / "stacked_on").write_text(json.dumps({"29": {"pr": 929, "sha": "b" * 40, "free": {"910": "c" * 40}}}), encoding="utf-8")      # 10: #5425: rebuilt from main, the merge guard released this head
for n in (8, 9): (R.RUNS / str(n)).mkdir(); (R.RUNS / str(n) / "model_starts.json").write_text(json.dumps({"count": 1, "ext_on": True, "ceiling_warned": True}), encoding="utf-8")
R.run_cap.token_block = lambda n, d=None, runs=None: "token ceiling reached" if n in (8, 9) else ""
c2 = {"open": [it(6), it(7), it(8), it(9), it(10), it(29, "", "in-progress")], "prs": [pr(906, 6), pr(907, 7), pr(929, 29), pr(908, 8), pr(910, 10)]}
asked.clear(); RH.owner_line_cached(cache=c2)
assert not asked, asked
assert got.get("stacked") == [6], got
assert got.get("run_cap") == [9], got                   # 8 is over the ceiling too, but its PR is open: that never stops its run
assert got["startable"] == [7, 8, 10], got
assert R.cached_prs() is None and not R._STACK_CACHE, "a status answer must not be kept for the pass"
R.run_cap.refused(9, []); assert asked, "outside the status line the run cap asks GitHub"
print("ok #5758 #5857 status line without GitHub")

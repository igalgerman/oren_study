"""#4172 (round 4): sos_tick still ran 125-240 s. Cause: the stall alarm's refusal (stall_refuse_bulk -> pr_waits -> held_refuse -> held_merge_ok) ran the full
merge-OK hold check for every ready issue with a merge_ok_hold file: the owner gate read (owner_q.gate_read: 3 tries with long timeouts, 5 s + 15 s backoff,
rate-limit waits), approver reads, a main-behind compare and even an owner card post, on every tick. The stall alarm only counts work: a held issue whose
PR is open simply waits (the runner pass does the real check and release). Now: read-only, no gate read, no post, no wait.
Run: python3 tools/runner/test_4172_held_reads.py"""
import os, sys, json, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R

touched = []
def no(name):
    def f(*a, **k): touched.append(name); raise AssertionError(f"{name} called by the stall alarm")
    return f
R.MERGE_OK = no("MERGE_OK"); R.MERGE_OK_POST = no("MERGE_OK_POST"); R.APPROVER_STUCK = no("APPROVER_STUCK")
R.REVIEW_OK = no("REVIEW_OK"); R.HELD_MAIN_ONLY = no("HELD_MAIN_ONLY"); R.BEHIND_BY = no("BEHIND_BY")
R.run = lambda cmd, *a, **k: (touched.append(" ".join(map(str, cmd[:3]))), (1, "refused"))[1]

iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def pr(num, head, sha):
    t = iso(time.time() - 3600)
    return {"number": num, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "autoMergeRequest": None,
            "statusCheckRollup": [], "updatedAt": t, "createdAt": t, "headRefName": head, "headRefOid": sha, "body": "", "commits": [{"oid": sha, "committedDate": t}], "comments": [], "files": []}
issues = [{"number": n, "labels": [{"name": "ready-for-agent"}], "body": "", "comments": []} for n in (1, 2, 3, 4)]
prs = {R.remote.REPO: [pr(101, "lane/1", "a" * 40), pr(102, "lane/2", "b" * 40), pr(103, "lane/3", "c" * 40)]}
holds = {1: {"pr": 101, "sha": "a" * 40}, 2: {"pr": 102, "sha": "9" * 40}, 3: {"pr": 103, "sha": "c" * 40, "model": True}, 4: {"pr": 104, "sha": "d" * 40}}
for n, h in holds.items():
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True); (R.RUNS / str(n) / "merge_ok_hold").write_text(json.dumps(h))

refuse = R.stall_refuse_bulk(issues, prs, [], None, now=time.time())
t0 = time.time()
got = {n: refuse(n) for n in (1, 2, 3, 4)}
assert touched == [], ("the stall alarm made gate/approver/GitHub reads or posts for held issues", touched)
assert time.time() - t0 < 2, "no waits"
assert got[1] and got[2] and got[3], ("a held issue with an open PR waits (no ready work)", got)
assert not got[4], ("a hold whose PR is gone is no wait", got)
for n in (1, 2, 3): assert (R.RUNS / str(n) / "merge_ok_hold").exists(), "the stall alarm never drops a hold (the runner pass does)"
print("ok #4172: held issues counted from the hold file + snapshot, no gate read, no post, no wait")

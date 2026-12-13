"""#3264: an issue stacked on a parent whose own PR is stacked on an UNMERGED grandparent is not started (the worker would block at once);
it waits like a plain open blocker, takes no model start, and is released when the grandparent merges. Run: python3 tools/runner/test_stack_chain.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, ready_hold as RH, starts; R.FACTORY_MAX = 100   # #3766

def iss(n, body=""): return {"number": n, "labels": ["ready-for-agent", "pack"], "body": body, "createdAt": "2026-12-01T00:00:00Z", "title": f"t{n}"}
def hold(n, pr):
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "merge_ok_hold").write_text(json.dumps({"pr": pr, "sha": "a" * 40, "issues": [n]}))

logs, labels = [], []
open_issues = {3047, 3187}                      # 3047 = grandparent (its PR is open), 3187 = parent (PR waits for the owner)
R.blocker_open = lambda m: m in open_issues
R.find_pr = lambda n: None
R.set_labels = lambda n, remove=(), add=(): labels.append((n, tuple(remove)))
R.log_line = lambda t: logs.append(t)
hold(3187, 3215)
R._resume_file(3187, "stacked_on").write_text(json.dumps({"3047": {"pr": 3201, "sha": "b" * 40}}))   # the parent was itself started stacked
child = iss(3198, "Blocked by: #3187")
backlog = [iss(3187, "Blocked by: #3047"), child]
backlog[0]["labels"].append("in-progress")

# the chain is unmerged: the child is not startable, the guard refuses it, no stacked_on is written, no start is counted
assert [c["number"] for c in R.select(backlog, 2, open_nums=R.pending_nums(backlog))] == [], "stacked chain must not start"
assert RH.split(backlog, [], 1, runner=R)["startable"] == []
r = R.start_waits(child)
assert r.startswith("WAITING") and "#3187" in r, r
assert R.stacked_on(3198) == {}, "nothing stacked on a refused start"
assert starts.count(3198) == 0, "a refused start is not counted"
n_logs = len(logs)
# the refusal is remembered: no repeat start/refuse loop in the pass
assert R.guard_refused(3198)

# the grandparent merges: the parent is a plain stack parent again, the child is released and stacks on it
open_issues.discard(3047)
assert [c["number"] for c in R.select(backlog, 2, open_nums=R.pending_nums(backlog))] == [3198]
assert R.start_waits(child) == ""
assert R.stacked_on(3198) == {3187: {"pr": 3215, "sha": "a" * 40}}, R.stacked_on(3198)
print("ok stack_chain")

"""#4587 (read of 23 Dec): (1) every pass writes its time to watchdog.log, so "under 120 s in most passes" can be measured;
(2) issues_stuck_tick reads only OPEN issues (the all-states read of 1000 issues was never answered by the gh cache: a live, paged read every 10 min);
(3) sos_tick asks git about all branch heads in ONE call (it was one `git cat-file` per head, then one `git show` per head) and keeps the dates over a module reload.
Run: python3 tools/runner/test_4587_pass_cost.py"""
import importlib, json, os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, stuck as S, watchdog as W

# 1. every pass is logged; only a slow one alarms
logs, alarms = [], []
W.log, W.alarm = logs.append, lambda *a, **k: alarms.append(a)
W._main_times.clear(); W._times.clear()
W.loop_alarm(45)
assert [m for m in logs if m.startswith("loop took 45 s (limit 120 s)")] and not alarms, (logs, alarms)
logs.clear(); W.loop_alarm(200)
assert len([m for m in logs if m.startswith("loop took 200 s")]) == 1 and len(alarms) == 1, (logs, alarms)
print("ok every pass time is logged, one line each")

# 2. stuck.tick: no read of closed issues
asked = []
def gh(*a):
    asked.append(a)
    if a[:2] == ("issue", "list"): return 0, "[]"
    return 0, "[]"
S.tick(gh=gh, now=1e9, questions=lambda: [], st={"at": 0}, owner=lambda *a, **k: True, log=lambda m: None, tell=lambda m: None)
lists = [a for a in asked if a[:2] == ("issue", "list")]
assert len(lists) == 1 and lists[0][lists[0].index("--state") + 1] == "open", lists
print("ok issues_stuck_tick reads only open issues")

# 3. sos_tick: one git call answers for all heads; a missing commit = one fetch; dates survive a reload
def iss(n): return {"number": n, "labels": ["ready-for-agent"], "body": "", "comments": []}
heads = {f"lane/{n}": "%040x" % n for n in range(1, 41)}
have = set(heads.values()) - {heads["lane/40"]}        # one head is not in the local repo yet
gits = []
def fake_git(args, timeout=60):
    gits.append(list(args))
    if args[0] == "ls-remote": return 0, "".join(f"{s}\trefs/heads/{h}\n" for h, s in heads.items())
    if args[0] == "fetch": have.update(heads.values()); return 0, ""
    if args[0] == "log": return 0, "".join(f"{s}\t2020-01-01T00:00:00+00:00\n" for s in args if s in have)
    return 1, ""
def bulk():
    W._pr_snap_reset(); W._sos_git.update(at=0.0, heads=None)
    W._snap_recent = lambda rp: []
    return W._bulk_refuse([iss(n) for n in range(1, 41)])
R.remote.git_run = fake_git
refuse = bulk()
for n in range(1, 41): refuse(n)
kinds = [g[0] for g in gits]
assert kinds.count("fetch") == 1, kinds
assert kinds.count("cat-file") == 0 and kinds.count("show") == 0 and kinds.count("log") <= 2, f"git calls for 40 heads: {kinds}"
print("ok sos_tick: 40 heads ->", len(gits), "git calls")

kept = dict(W._sos_dates)
assert len(kept) == 40, len(kept)
W = importlib.reload(W)
assert W._sos_dates == kept, "the commit dates are lost at every watchdog reload"
print("ok sos_tick: commit dates survive a reload")

"""#5036: net_due_tick and conflicts_tick each took 40-75 s and up to 95 gh calls: both asked for every field of every open PR (check names and all comments, which the
cache does not hold), so each pass re-read the PRs one by one. Now both answer from ONE per-pass snapshot of the cache ghcache_tick keeps (open PRs + open issues);
only a field the cache does not hold (comments cut off before the verdict, a PR written after the refresh) is read, and the snapshot is dropped at the end of the pass.
Run: python3 tools/runner/test_5036_pass_snapshot.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, sys, json, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W, ghcache, remote, conflicts as C

iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
reads = []                     # every gh command either step runs
LIVE = {}                      # PR number -> what a live `gh pr view` answers
def fake_run(cmd, *a, **k):
    c = [str(x) for x in cmd]
    if c[:1] != ["gh"]: return 0, ""
    reads.append(" ".join(c[1:]))
    if c[1:3] == ["pr", "view"] and int(c[3]) in LIVE: return 0, json.dumps(LIVE[int(c[3])])
    if c[1] == "api":
        for n, p in LIVE.items():
            if c[2].split("?")[0].endswith(f"/issues/{n}/comments"): return 0, json.dumps([{"user": {"login": x["author"]["login"]}, "body": x["body"], "created_at": x["createdAt"]} for x in p["comments"]])
            if c[2].split("?")[0].endswith(f"/pulls/{n}"): return 0, json.dumps({"number": n, "state": p.get("state", "OPEN").lower(), "head": {"sha": p["headRefOid"], "ref": p["headRefName"]}, "mergeable": p["mergeable"] == "MERGEABLE", "body": p["body"]})
            if c[2].split("?")[0].endswith((f"/pulls/{n}/commits", f"/pulls/{n}/files")): return 0, "[]"
    return 1, "refused (test: no live read expected)"
R.run = fake_run
R.gh = lambda *a, **k: fake_run(["gh", *a])
W._gh_read = lambda *a: fake_run(["gh", *a])
R.repos.GAME = None
started = []
W.mech_first = lambda a: False   # #5281: no real git here
W.resolve_start = lambda a: started.append(a["pr"]) or True
W.tell = lambda *a, **k: None

def comment(body, t): return {"body": body, "createdAt": iso(t), "author": {"login": "igalgerman"}, "url": "u"}
def pr(n, head=None, dirty=False, comments=(), cut=True, auto=False, quiet_min=60, body=None):
    t = NOW - quiet_min * 60
    p = {"number": n, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING" if dirty else "MERGEABLE",
         "mergeStateStatus": "DIRTY" if dirty else "CLEAN", "autoMergeRequest": {"enabledAt": iso(t)} if auto else None, "updatedAt": iso(t), "createdAt": iso(t),
         "headRefName": head or f"lane/{n}", "headRefOid": f"sha{n}", "body": f"Fixes #{n}" if body is None else body,
         "commits": [{"committedDate": iso(t)}], "statusCheckRollup": [{"state": "SUCCESS", "conclusion": "SUCCESS"}], "files": [{"path": "tools/a.py"}], "comments": list(comments)}
    if cut: p["comments_cut"] = True
    return p

def cache(prs, age=0, issues=()):
    ghcache._save({"ts": NOW - age, "open": list(issues), "open_complete": True, "closed": [], "closed_total": 0, "prs": prs, "prs_complete": True, "open_prs": len(prs)})

def gh_reads(): return [r for r in reads if r.split()[:2] not in (["issue", "edit"], ["issue", "comment"])]      # the writes of an action are not reads
def one_pass():
    """one watchdog pass: the two steps, in the loop's order"""
    reads.clear(); started.clear(); W._netq["at"] = 0.0; (R.RUNS / "601" / "net_head").unlink(missing_ok=True); W._pr_snap_reset(); W._in_tick["on"] = True
    for f in ("conflicts.json", "conflict_skips.json", "conflict_refused.json"): (R.RUNS / f).unlink(missing_ok=True)
    try: net = W.net_due_tick(TS, now=NOW); after_net = gh_reads(); reads.clear(); W.conflicts_tick([]); return net, after_net, gh_reads()
    finally: W._in_tick["on"] = False; W._pass_drop()

NOW = time.time()
TS = [{"name": "run-601", "state": "live", "virtual": True}]
import stats
(R.RUNS / "601").mkdir(parents=True, exist_ok=True)
(R.RUNS / "stats.jsonl").write_text(json.dumps({"issue": 601, "event": "start", "ts": 1}) + "\n", encoding="utf-8")
PASS = comment("VERDICT: PASS", NOW - 3000)
many = [pr(n, comments=[comment("note", NOW - 3600)]) for n in range(700, 730)]                 # 30 busy PRs with cut-off comments, clean
prs = many + [pr(601, comments=[comment("note", NOW - 3600)], cut=False),                       # the quiet PR of run-601
              pr(602, dirty=True, comments=[PASS]),                                             # conflicting, the verdict is among the newest comments
              pr(603, dirty=True, auto=True),                                                   # conflicting, auto-merge set
              pr(604, head="lane/604-word", dirty=True, comments=[PASS], body="Refs #604")]     # #3808: the head names no issue: looked up in the snapshot
issues = [{"number": 604, "title": "t", "labels": [], "state": "OPEN", "comments": [comment("RESULT: DONE https://github.com/%s/pull/604" % remote.REPO, NOW - 3000)]}]

# ---- 1. no gh call at all for data the snapshot holds, in either step ----
cache(prs, issues=issues)
loads = []; real_load = ghcache.load; ghcache.load = lambda *a: loads.append(1) or real_load()
ghcache._SHARED["key"] = None
net, net_reads, conf_reads = one_pass()
assert net_reads == [], ("net_due_tick: gh calls for data the snapshot has", net_reads)
assert conf_reads == [], ("conflicts_tick: gh calls for data the snapshot has", conf_reads)
assert net == [601], net
assert sorted(started) == [602, 603, 604], started
print("ok both steps: 0 gh calls with 34 open PRs")
ghcache.load = real_load

# ---- 2. one shared read per pass, dropped at its end: the next pass sees the new data ----
W._pr_snap_reset(); W._in_tick["on"] = True
first = W._pass_snap(); assert W._pass_snap() is first, "both steps share the pass's one snapshot"
W._in_tick["on"] = False; W._pass_drop()
assert W._pass_box == {}, "dropped at the end of the pass"
assert "_pass_drop()" in open(W.__file__, encoding="utf-8").read().split("\ndef tick():")[1].split("\n# ----------")[0], "tick() drops it at the end of each pass"
cache(prs[:-2], issues=issues); one_pass()
assert started == [602], ("the next pass reads again", started)
print("ok one read per pass, none kept across passes")

# ---- 3. comments cut off before any verdict: that ONE field of that ONE PR is read ----
LIVE[605] = {**pr(605, dirty=True), "comments": [comment("VERDICT: PASS", NOW - 9000), comment("note", NOW - 100)]}
cache([pr(602, dirty=True, comments=[PASS]), pr(605, dirty=True, comments=[comment("note", NOW - 100)])])
_, _, conf_reads = one_pass()
assert sorted(started) == [602, 605], (started, conf_reads)
assert conf_reads and all("605" in r for r in conf_reads) and not any("files" in r or "commits" in r for r in conf_reads), conf_reads
print("ok cut comments: one comments read, only for the PR that needs it")

# ---- 4. a PR written after the refresh is read again; merged since = gone ----
cache([pr(602, dirty=True, comments=[PASS]), pr(606, dirty=True, auto=True)], age=30)
ghcache.mark_dirty("606", kind="pr")
LIVE[606] = {**pr(606, dirty=False), "state": "MERGED", "comments": []}
_, net_reads, conf_reads = one_pass()
assert started == [602] and all("606" in r for r in net_reads + conf_reads), (started, net_reads, conf_reads)
ghcache.DIRTY.unlink()
print("ok a PR written since the refresh is re-read")

# ---- 5. no usable cache (stale / not every open PR in it): the old live read, never 'no PR' ----
for make in (lambda: cache(prs, age=ghcache.MAX_AGE + 5), lambda: ghcache._save({"ts": NOW, "open": [], "prs": prs[:2], "prs_complete": False, "open_prs": 9})):
    make()
    W._pr_snap_reset(); W._in_tick["on"] = True
    assert W._pass_snap() is None
    reads.clear(); W.conflicts_tick([]); W._in_tick["on"] = False; W._pass_drop()
    assert any(r.startswith("pr list") for r in reads), reads
print("ok no usable cache: the live read as before")
print("ok #5036 pass snapshot")

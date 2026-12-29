"""#4172: sos_tick, net_due_tick and orphan_tick ran far over budget (sos 125-240 s, net 36-61 s, orphan 46-66 s). Cause: net_tick and orphan_tick found each issue's PR with
its own reads (find_pr: two head lists, two full lists, an issue view, retried with sleeps on a refusal) and then one `gh pr view`, per issue and every run; sos_tick (a tail
thread) read the whole open-PR list with every heavy field itself (one `gh pr view` per open PR) whenever the next loop had already reset the shared snapshot.
Now: all three answer from the loop's ONE open-PR snapshot (net/orphan: no PR read per issue; sos: the last good snapshot, a few minutes old at most).
Run: python3 tools/runner/test_4172_snap_reads.py"""
import os, sys, json, tempfile, time, threading
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W, ghcache, remote, repos

NOW = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
gh_reads = []
def fake_run(cmd, *a, **k):
    c = [str(x) for x in cmd]
    if c and c[0] == "gh": gh_reads.append(" ".join(c[:4]))
    return 1, "refused (test: no live read expected)"
R.run = fake_run

def pr(num, head, body="", quiet_min=60):
    t = iso(NOW - quiet_min * 60)
    return {"number": num, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "autoMergeRequest": None,
            "statusCheckRollup": [], "updatedAt": t, "createdAt": t, "headRefName": head, "headRefOid": f"sha{num}", "body": body,
            "commits": [{"oid": f"sha{num}", "committedDate": t}], "comments": [], "files": []}
SNAP = [pr(501, "lane/354"), pr(502, "claude/github-issue-210-x", body="Fixes #210"), pr(503, "lane/999")]

def fill_snapshot():
    """The loop's shared snapshot, as conflicts_tick (main loop) leaves it: every repo read once."""
    W._pr_snap_reset()
    for rp in repos.both(remote.REPO):
        ev = threading.Event(); ev.set()
        W._pr_snap_box["" if rp == remote.REPO else rp] = {"ev": ev, "prs": SNAP if rp == remote.REPO else [], "at": NOW}

def pr_reads(): return [c for c in gh_reads if c.split()[1:2] == ["pr"] or "/pulls" in c]

# ---- net_due_tick: a run waiting on its worker with a quiet PR -> resumed at review, its PR from the snapshot (no PR read) ----
W._in_tick["on"] = True
fill_snapshot()
ts = [{"name": "run-354", "state": "live", "virtual": True}, {"name": "run-355", "state": "live", "virtual": True}]   # 355 has no PR yet (the common case)
events = [{"issue": 354, "event": "start", "ts": 1}, {"issue": 355, "event": "start", "ts": 1}]
said = []
done = W.net_tick(ts, now=NOW, hc=lambda *a, **k: (0, ""), say=said.append, events=events)
assert done == [354], done
assert pr_reads() == [], ("net_tick read PRs live", pr_reads())
print("ok net_tick: PRs from the loop snapshot, no live PR read")

# ---- orphan_tick: an in-progress cloud issue with no live run and an open claude/* PR -> resumed, its PR from the snapshot ----
gh_reads.clear()
issues = [{"number": n, "labels": [{"name": "in-progress"}], "title": "t", "createdAt": iso(NOW - 86400), "comments": [], "body": ""} for n in (210, 211, 212)]
ghcache.load = ghcache.view = lambda *a, **k: {"open": issues, "open_complete": True}
for n in (210, 211, 212): (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True); (R.RUNS / str(n) / "where").write_text("remote")
(R.RUNS / "orphans_seen.json").write_text(json.dumps({str(n): NOW - 3600 for n in (210, 211, 212)}))
W._orphan["last"] = 0
queued = []
import lanes; lanes.queue = lambda runs, i: queued.append(i["number"])
R.hc_json = lambda *a, **k: {}
W.orphan_tick([])
assert queued == [210], queued                                    # 211, 212: no PR -> nothing to resume
assert pr_reads() == [], ("orphan_tick read PRs live", pr_reads())
print("ok orphan_tick: PRs from the loop snapshot, no live PR read")

# ---- unreadable snapshot: the old live lookup still runs (unknown is never 'no PR') ----
gh_reads.clear()
W._pr_snap_reset(); W._pr_snap_last.clear()
orig = W._pr_snap; W._pr_snap = lambda *a, **k: None
assert W._snap_pr(354) is W._SNAP_UNKNOWN
W._pr_snap = orig
print("ok unreadable snapshot -> unknown (live lookup kept)")

# ---- sos_tick (tail thread): the next loop reset the box / no tick runs -> the last good snapshot, no new heavy read ----
gh_reads.clear()
fill_snapshot()
for rp in repos.both(remote.REPO): W._snap_repo(rp)     # a reader this loop (conflicts_tick) takes the snapshot
W._pr_snap_reset(); W._in_tick["on"] = False            # the next loop reset the box before the tail's stall alarm ran
W._pr_snap_last.update({k: (NOW, v) for k, v in [("" , SNAP)] + [(rp, []) for rp in repos.both(remote.REPO)[1:]]})   # what that loop's good read kept
for rp in repos.both(remote.REPO): assert W._snap_recent(rp) is not None, rp
assert [p["number"] for p in W._snap_recent(remote.REPO)] == [501, 502, 503]
assert pr_reads() == [], ("sos_tick read the PR list again", pr_reads())
W._pr_snap_last.update({k: (v[0] - W.SNAP_KEEP_S - 1, v[1]) for k, v in W._pr_snap_last.items()})    # too old: read again
assert W._snap_recent(remote.REPO) is None and pr_reads(), "an old snapshot is not used"
assert "_snap_recent(rp)" in open(W.__file__, encoding="utf-8").read().split("def _bulk_refuse")[1].split("def ghcache_load")[0], "the stall alarm uses the kept snapshot"
W._pr_snap_last.clear()
assert W._pr_snap("k", lambda *a: (0, json.dumps(SNAP))) is not None and W._pr_snap_last["k"][1][0]["number"] == 501, "a good read is kept"
assert W._pr_snap("j", lambda *a: (1, "refused")) is None and "j" not in W._pr_snap_last, "a failed read is never kept"
print("ok sos_tick: the last good snapshot (<= SNAP_KEEP_S old), no own heavy read")
print("ok #4172 snapshot reads")

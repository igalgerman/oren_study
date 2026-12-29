"""#4587: the watchdog loop took 120-260 s because the same GitHub reads repeated inside one pass. Each changed step reads once:
  - qwin_tick (chat_tick): every open question re-read its issues' comments every loop; now one read per issue per CHAT_READ_TTL_S, shared by the questions that name it
  - answers_tick (retire_merge_ok): two `gh pr view` per open merge-OK card (pr_live, then approver_working); now one
  - conflicts_tick: the GAME repo's PR list was read again (and, after a refused list, one `gh pr view` per PR); now the loop's one snapshot, shared with the stall alarm
Run: python3 tools/runner/test_4587_shared_reads.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import json, sys
from pathlib import Path
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, owner_q as OQ, merge_ok as M, qwin as QW, conflicts as C, watchdog as W
OQ.GATE_BACKOFF = ()   # #5547: no real retry waits in the test (they made the CI job slow)

tmp = Path(tempfile.mkdtemp())

# ---- 1. qwin chat_tick: one read per issue, kept across loops AND across the watchdog's per-pass `importlib.reload(qwin)` (owner_q's one on-disk cache) ----
import importlib, time, trust
OQ.CACHE = tmp / "oq_cache.json"; real = []; answer_nodes = {}
def fake_read(call, args, tries=None):
    n = int([a for a in args if a.startswith("n=")][0][2:]); real.append(n)
    return 0, json.dumps({"data": {"repository": {"issue": {"comments": {"nodes": answer_nodes.get(n, []), "pageInfo": {"hasNextPage": False}}}}, "rateLimit": {"cost": 1}}})
OQ._read_retry = fake_read
R.ghcache._dirty_since = lambda ts: set()
def setup_qwin():                                              # what a reload of qwin.py starts from
    QW.CHAT_STATE = tmp / "chat.json"; QW.log = lambda m: None; QW.finalize = lambda k, e, c, now: fin.append(k)
fin = []
def age(secs):                                                 # the cache entries were read `secs` s ago
    c = json.loads(OQ.CACHE.read_text(encoding="utf-8"))
    for v in c.values(): v["ts"] -= secs
    OQ.CACHE.write_text(json.dumps(c), encoding="utf-8")
qs = [{"key": f"{i:012x}", "window": f"#{10 + i % 2}", "source": "", "text": f"q{i}", "gates": [50]} for i in range(6)]    # 6 open questions on issues 10 / 11, all gated by 50
setup_qwin(); st = {}
QW.chat_tick(st, qs, 1000.0)
assert sorted(real) == [10, 11, 50], ("one read per distinct issue, not per question", real)
real.clear(); age(120); importlib.reload(QW); setup_qwin()    # the next loop: the watchdog reloads qwin first (watchdog.qwin_tick)
QW.chat_tick(st, qs, 1000.0 + 120)
assert real == [], ("no read inside CHAT_READ_TTL_S, also after the reload of qwin", real)
age(QW.CHAT_READ_TTL_S); importlib.reload(QW); setup_qwin()
QW.chat_tick(st, qs, 1000.0 + QW.CHAT_READ_TTL_S + 120)       # after the TTL the chat records are looked at again (a stuck chat answer is still finished)
assert sorted(real) == [10, 11, 50], real
# a write of ours to the issue (dirty log) makes the kept read fresh at once
real.clear(); time.sleep(0.01); wrote_at = time.time(); R.ghcache._dirty_since = lambda ts: {"50"} if ts < wrote_at else set()      # the log only lists writes AFTER the read's time
time.sleep(0.01); QW.chat_tick(st, qs, wrote_at + 1); assert real == [50], real      # read again once; its new read time is after the write
R.ghcache._dirty_since = lambda ts: set()
# a failed read is not kept: asked again next loop, and nothing is invented
OQ.CACHE.unlink(); real.clear(); OQ._read_retry = lambda call, args, tries=None: (real.append(int([a for a in args if a.startswith("n=")][0][2:])), (1, "boom"))[1]
QW.chat_tick({}, qs[:1], 5000.0); QW.chat_tick({}, qs[:1], 5001.0)
assert real.count(10) == 2 and not OQ.CACHE.exists(), real
# a recorded chat answer is still found and finished (the step is not silent): the record for key K on issue 10
key = qs[0]["key"]; OQ._read_retry = fake_read; OQ.CACHE.unlink(missing_ok=True)
answer_nodes[10] = [{"body": OQ.chat_answer_body(key, "כן", "quote"), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z", "url": "u"}]
_login = trust.login; trust.login = lambda c: "oren-study-bot"
fin.clear(); QW.chat_tick({}, qs[:1], 9000.0)
assert fin == [key], ("a recorded chat answer is finished by the tick", fin)
trust.login = _login

# ---- 2. retire_merge_ok: one `gh pr view` per open card (pr_live brings body + labels for approver_working) ----
calls = []; R.ISSUE_LABELS = lambda n, log=None: []      # #6529: the task has no merge gate
def gh(*a, **kw):
    calls.append(a)
    if a[:2] == ("pr", "view"): return 0, json.dumps({"state": "OPEN", "headRefOid": "a" * 40, "body": "Fixes #9", "labels": [{"name": "x"}]})
    return 0, "[]"
R.gh = gh; R.APPROVER_FIRST = lambda pr, labels: True; R.approver_first_stuck = lambda pr, head, issues: "working"
got = M.pr_live(7); assert got == ("OPEN", "a" * 40) and [c[4] for c in calls] == ["state,headRefOid"], ("outside a pass: the read is the old one", got, calls)
calls.clear()
with M.pass_reads():
    assert M.pr_live(7) == ("OPEN", "a" * 40)
    assert M.approver_working(7, "a" * 40, [9]) is False
views = [c for c in calls if c[:2] == ("pr", "view")]      # #4745: the pass also reads the open-PR list once (PR 7 is not in this fake's list)
assert len(views) == 1 and "body,labels" in views[0][4], ("pr_live + approver_working = ONE pr view", calls)
calls.clear()
assert M.approver_working(7, "a" * 40, [9]) is False and len(calls) == 1, "outside a pass approver_working reads on its own"
assert getattr(M._PASS, "on", None) is None, "the pass dict is gone after the block"
# two cards with the SAME number in two repos in one pass: each reads its own PR's labels and body (the key is (repo, pr))
orig_run0 = R.run
def two_repos(cmd, *a, **k):
    infra = cmd[2].startswith("repos/o/infra/")
    return 0, json.dumps({"state": "open", "merged": False, "head": {"sha": "a" * 40}, "body": "Fixes #9", "labels": [{"name": "plain" if infra else "appr"}]})
R.run = two_repos; R.APPROVER_FIRST = lambda pr, labels: any(l["name"] == "appr" for l in labels); R.approver_first_stuck = lambda pr, head, issues: ""
calls.clear()
with M.pass_reads():
    assert M.pr_live(7, "o/infra") and M.pr_live(7, "o/game")
    assert M.approver_working(7, "a" * 40, [9], repo="o/infra") is False, "the INFRA card must not read the GAME PR's labels"
    assert M.approver_working(7, "a" * 40, [9], repo="o/game") is True, "the GAME card reads its own PR"
assert not calls, ("no `gh pr view` inside the pass when both cards were read", calls)
R.run = orig_run0; R.approver_first_stuck = lambda pr, head, issues: "working"; R.APPROVER_FIRST = lambda pr, labels: True
# end to end: the card names its repo (REST read in pr_live); 3 open merge-OK cards -> 3 reads, not 6
rest = []
def fake_run(cmd, *a, **k):
    rest.append(cmd)
    if cmd[:3] == ["gh", "api", "repos/o/r/pulls/7"] or cmd[:2] == ["gh", "api"]: return 0, json.dumps({"state": "open", "merged": False, "head": {"sha": "a" * 40}, "body": "Fixes #9", "labels": [{"name": "x"}]})
    return 0, "[]"
orig_run = R.run; R.run = fake_run
orig = (OQ.open_list, OQ.mark_answered)
mk = lambda pr: {"key": OQ.key_of("#5", M.question(pr, "a" * 40, "t", "PASS", "o/r")), "text": M.question(pr, "a" * 40, "t", "PASS", "o/r"), "gates": [5], "window": "#5"}
OQ.open_list = lambda gh_=None: [mk(7), mk(8), mk(9)]; OQ.mark_answered = lambda *a, **k: True
OQ.all_repos = lambda: [R.REPO]
calls.clear(); rest.clear(); OQ.retire_merge_ok()
reads_ = [c for c in rest if c[:2] == ["gh", "api"]] + [c for c in calls if c[:2] == ("pr", "view")]
assert len(reads_) == 3 and not [c for c in calls if c[:2] == ("pr", "view")], ("one read per card, no second pr view", rest, calls)
R.run = orig_run; OQ.open_list, OQ.mark_answered = orig

# ---- 3. conflicts_tick: the GAME PRs come from the loop's one snapshot, shared with the stall alarm in the tail ----
def pr(n, dirty=True): return {"number": n, "headRefName": f"lane/{n}", "headRefOid": "c" * 40, "mergeable": "CONFLICTING" if dirty else "MERGEABLE", "mergeStateStatus": "DIRTY",
                                  "autoMergeRequest": {"x": 1}, "isDraft": False, "body": f"Fixes #{n}", "comments": [], "labels": []}
acts = []
def boom(*a, **k): raise AssertionError("conflicts.tick listed the GAME PRs itself")
orig_list = C.list_prs; C.list_prs = boom
C.tick(set(), lambda ns: set(), lambda *a: (0, ""), lambda a: acts.append(a) or True, lambda t: None, tmp / "c.json", now=1000, game="g/game", read_prs=lambda: [], read_game=lambda: [pr(31)])
assert [(a["pr"], a["repo"]) for a in acts] == [(31, "g/game")], acts
C.list_prs = lambda gh: [pr(32)]; ctx = []; import contextlib
@contextlib.contextmanager
def in_repo(r): ctx.append(r); yield
acts.clear()
C.tick(set(), lambda ns: set(), lambda *a: (0, ""), lambda a: acts.append(a) or True, lambda t: None, tmp / "c2.json", now=1000, game="g/game", in_repo=in_repo, read_prs=lambda: [])
assert [(a["pr"], a["repo"]) for a in acts] == [(32, "g/game")] and ctx == ["g/game"], ("a caller without a snapshot still lists in the repo context", acts, ctx)
C.list_prs = orig_list

# the watchdog: conflicts_tick (main loop, inside the tick) reads the GAME repo; sos_tick (a tail thread, after `_in_tick` is off) takes that read
import pr_list
n_reads = []; orig_read = pr_list.read; orig_tick = C.tick; orig_game = R.repos.GAME; seen = {}
pr_list.read = lambda g, fields, limit=100, now=None, repo="", reuse_s=0: (n_reads.append(repo), [pr(31)])[1]
C.tick = lambda *a, **k: seen.update(k) or []
R.repos.GAME = "g/game"
W._in_tick["on"] = True; W._pr_snap_reset()
W.conflicts_tick([])
assert "in_repo" not in seen and seen["read_game"]() == [pr(31)] and n_reads == ["g/game"], ("conflicts_tick: one way to the list, the loop snapshot", seen.keys(), n_reads)
W._in_tick["on"] = False                                               # the tail threads run after the main loop's `with _between_steps()` ended
assert W._snap_repo("g/game") == [pr(31)] and n_reads == ["g/game"], ("sos_tick in the tail: the same GAME read, no second one", n_reads)
W._pr_snap_reset(); W._snap_repo("g/game"); assert n_reads == ["g/game", "g/game"], "a new loop reads again"
W._pr_snap_reset(); pr_list.read = lambda g, fields, limit=100, now=None, repo="", reuse_s=0: (n_reads.append(repo), None)[1]; n_reads.clear()
W._in_tick["on"] = True; assert W._snap_repo("g/game") is None; W._in_tick["on"] = False
assert W._snap_repo("g/game") is None and n_reads == ["g/game", "g/game"], "an unreadable list is never kept"
pr_list.read = orig_read; C.tick = orig_tick; R.repos.GAME = orig_game; W._pr_snap_reset()
print("ok #4587 shared reads: chat tick, merge-OK retire, conflicts GAME list")

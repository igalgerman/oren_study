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

tmp = Path(tempfile.mkdtemp())

# ---- 1. qwin chat_tick: one read per issue, not one per open question per loop ----
QW.CHAT_STATE = tmp / "chat.json"; QW.log = lambda m: None
reads = []
OQ.comments = lambda n, gh=None: (reads.append(n), [])[1]            # no chat answer anywhere: the common case
R.ghcache._dirty_since = lambda ts: set()
QW._chat_read.clear()
qs = [{"key": f"{i:012x}", "window": f"#{10 + i % 2}", "source": "", "text": f"q{i}", "gates": [50]} for i in range(6)]    # 6 open questions on issues 10 / 11, all gated by 50
st = {}
QW.chat_tick(st, qs, 1000.0)
assert sorted(reads) == [10, 11, 50], ("one read per distinct issue, not per question", reads)
reads.clear(); QW.chat_tick(st, qs, 1000.0 + 120)                    # the next loop
assert reads == [], ("no read inside CHAT_READ_TTL_S", reads)
QW.chat_tick(st, qs, 1000.0 + QW.CHAT_READ_TTL_S + 1)                # after the TTL the chat records are looked at again (a stuck chat answer is still finished)
assert sorted(reads) == [10, 11, 50], reads
# a write of ours to the issue (dirty log) drops the kept read at once
reads.clear(); import time as _t
QW._chat_read.clear(); QW.chat_tick(st, qs, _t.time()); reads.clear()
wrote_at = _t.time() + 1; R.ghcache._dirty_since = lambda ts: {"50"} if ts < wrote_at else set()      # the log only lists writes AFTER the read's time
QW.chat_tick(st, qs, wrote_at + 1); assert reads == [50], reads
R.ghcache._dirty_since = lambda ts: set()
# a failed read is not kept: asked again next loop, and nothing is invented
QW._chat_read.clear(); OQ.comments = lambda n, gh=None: (reads.append(n), None)[1]; reads.clear()
QW.chat_tick({}, qs[:1], 5000.0); QW.chat_tick({}, qs[:1], 5001.0)
assert reads.count(10) == 2 and not QW._chat_read, reads
# a recorded chat answer is still found and finished (the step is not silent): records for key K on issue 10
key = qs[0]["key"]
rec = {"body": OQ.chat_answer_body(key, "כן", "quote"), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
import trust; _login = trust.login; trust.login = lambda c: "oren-study-bot" if c is rec else _login(c)
OQ.comments = lambda n, gh=None: [rec] if n == 10 else []
QW._chat_read.clear(); fin = []; QW.finalize = lambda k, e, c, now: fin.append(k)
QW.chat_tick({}, qs[:1], 9000.0)
assert fin == [key], ("a recorded chat answer is finished by the tick", fin)
trust.login = _login

# ---- 2. retire_merge_ok: one `gh pr view` per open card (pr_live brings body + labels for approver_working) ----
calls = []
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
assert len(calls) == 1 and "body,labels" in calls[0][4], ("pr_live + approver_working = ONE pr view", calls)
calls.clear()
assert M.approver_working(7, "a" * 40, [9]) is False and len(calls) == 1, "outside a pass approver_working reads on its own"
assert getattr(M._PASS, "on", None) is None, "the pass dict is gone after the block"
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

# ---- 3. conflicts_tick: the GAME PRs come from the loop's one snapshot ----
def pr(n, dirty=True): return {"number": n, "headRefName": f"lane/{n}", "headRefOid": "c" * 40, "mergeable": "CONFLICTING" if dirty else "MERGEABLE", "mergeStateStatus": "DIRTY",
                                  "autoMergeRequest": {"x": 1}, "isDraft": False, "body": f"Fixes #{n}", "comments": [], "labels": []}
acts = []
def boom(*a, **k): raise AssertionError("conflicts.tick listed the GAME PRs itself")
orig_list = C.list_prs; C.list_prs = boom
C.tick(set(), lambda ns: set(), lambda *a: (0, ""), lambda a: acts.append(a) or True, lambda t: None, tmp / "c.json", now=1000, game="g/game", in_repo=lambda r: (_ for _ in ()).throw(AssertionError("no repo context")),
       read_prs=lambda: [], read_game=lambda: [pr(31)])
assert [(a["pr"], a["repo"]) for a in acts] == [(31, "g/game")], acts
C.list_prs = orig_list

# the watchdog's snapshot: the stall alarm and the conflict check share ONE read of the GAME repo per loop
import pr_list
n_reads = []; orig_read = pr_list.read
pr_list.read = lambda g, fields, limit=100, now=None, repo="", reuse_s=0: (n_reads.append(repo), [pr(31)])[1]
W._in_tick["on"] = True; W._pr_snap_reset()
a = W._snap_repo("g/game"); b = W._snap_repo("g/game")
assert a == b == [pr(31)] and n_reads == ["g/game"], ("sos_tick and conflicts_tick: one GAME read per loop", n_reads)
W._pr_snap_reset(); W._snap_repo("g/game"); assert n_reads == ["g/game", "g/game"], "a new loop reads again"
W._in_tick["on"] = False; pr_list.read = orig_read
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "watchdog.py"), encoding="utf-8").read()
assert "read_game=lambda: _snap_repo(R.repos.GAME)" in src.split("def conflicts_tick")[1].split("def name_redo_tick")[0], "conflicts_tick passes the shared snapshot"
assert "_snap_repo(rp)" in src.split("def _bulk_refuse")[1].split("def pool_wait_tick")[0], "sos_tick uses the same snapshot"
print("ok #4587 shared reads: chat tick, merge-OK retire, conflicts GAME list")

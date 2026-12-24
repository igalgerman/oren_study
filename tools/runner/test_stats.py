"""#717 stats.py --models audit on a fixed event list. Run: python3 tools/runner/test_stats.py"""
import sys, os, tempfile; from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stats as S

D = 86400; NOW = 10 * D
def ev(n, event, ts, lane="pack", **x): return {"ts": ts, "issue": n, "lane": lane, "event": event, **x}
E = [
    ev(1, "start", 100, model="sonnet", effort="medium"), ev(1, "worker_done", 700), ev(1, "merged", 900, lines=40, files=2),   # clean
    ev(2, "start", 100, model="sonnet"), ev(2, "fix_done", 300), ev(2, "fix_done", 400), ev(2, "merged", 900),               # no effort -> medium; 2 FIX = UNDER
    ev(3, "start", 100, model="sonnet"), ev(3, "start", 200, model="opus", effort="high"), ev(3, "merged", 500),             # upgraded = UNDER
    ev(4, "start", 100, model="opus", effort="high"), ev(4, "worker_done", 160), ev(4, "merged", 300, lines=30, files=1),    # OVER
    ev(5, "start", 100, model="opus", effort="high"), ev(5, "merged", 300, lines=30, files=1),                              # OVER unless labelled
    ev(6, "start", 100, model="opus", effort="high"), ev(6, "merged", 300, lines=500, files=9),                             # big: not OVER
    ev(7, "start", 100, model="opus", effort="high"), ev(7, "fix_done", 150), ev(7, "merged", 300, lines=30, files=1),       # needed a fix: not OVER
]
d = {p["issue"]: p for p in S.models_data(E, {5: ["P2", "design"]}, NOW)}
assert d[2]["effort"] == "medium" and d[2]["under"] and not d[2]["first"]
assert d[3]["up"] and d[3]["under"]
assert not d[1]["under"] and not d[1]["over"] and d[1]["first"]
assert d[4]["over"] and not d[5]["over"] and not d[6]["over"] and not d[7]["over"]
assert d[1]["work"] == 600
u, o = S.models_lists(list(d.values()))
assert sorted(p["issue"] for p in u) == [2, 3] and [p["issue"] for p in o] == [4]
t = S.models_table(list(d.values()))
assert "sonnet/medium/pack" in t and "opus/high/pack" in t and "first-time" in t
assert "UNDER 2, OVER 1" in S.models_line(list(d.values()), D) and "no row to change" in S.models_line(list(d.values()), D)
assert "0 issues" in S.models_line(list(d.values()), NOW)   # counts cover only the finding's 7 days
# #3068: 3+ hits in one (model, effort) in the week -> an actual row of docs/agents/models.md is named, with counts; the inbox acts
E2 = E + [ev(8, "start", 100, model="sonnet"), ev(8, "fix_done", 150), ev(8, "fix_done", 160), ev(8, "merged", 300)]
l = S.models_line(S.models_data(E2, {}, NOW), 3 * D)
assert "pack" not in l and "Tricky bug" in l and "opus/high" in l and "inbox" in l and "3 hits" in l, l
assert "UNDER 3, OVER 2 in the last 7 days" in l, l      # same period as the finding
assert "no row to change" in S.models_line(S.models_data(E2, {}, NOW), NOW)
# once: the same finding is not repeated the next night
seen = set()
assert "inbox" in S.models_line(S.models_data(E2, {}, NOW), 3 * D, seen)
assert "already sent to inbox: opus/high" in S.models_line(S.models_data(E2, {}, NOW), 3 * D, seen)
E3 = E2 + [ev(9, "start", 100, model="opus", effort="high"), ev(9, "fix_done", 150), ev(9, "fix_done", 160), ev(9, "merged", 300)]
assert "sent to inbox" in S.models_line(S.models_data(E3, {}, NOW), 3 * D, seen) and "inbox: change" not in S.models_line(S.models_data(E3, {}, NOW), 3 * D, seen)   # growing count: not re-sent
assert "no row to change" in S.models_line(S.models_data(E2, {}, NOW), 30 * D, seen) and not seen                                  # cooled down: key removed
assert "inbox: change" in S.models_line(S.models_data(E2, {}, NOW), 3 * D, seen)                                                  # returns: reported again
assert S.models_report([]).startswith("no runs yet")
print("test_stats ok")

# fix round: the runner records the PR size on merge, and the audit reads it (OVER must fire on that path)
import json
sys.argv.append("--dry-run")
import runner as R
files = [{"path": "tools/runner/a.py", "additions": 20, "deletions": 5}, {"path": "oren2/index.html", "additions": 900, "deletions": 3},
         {"path": "oren2/cf/public/index.html", "additions": 900, "deletions": 3}, {"path": "x.md", "additions": 1, "deletions": 0}]
assert R.pr_size(json.dumps({"files": files})) == {"lines": 26, "files": 2}      # built index.html copies left out
assert R.pr_size("garbage") == {} and R.pr_size("") == {"lines": 0, "files": 0}
R.stat(9, "pack", "start", model="opus", effort="high"); R.stat(9, "pack", "merged", **R.pr_size(json.dumps({"files": files})))
real = S.models_data(S.read_events(Path(os.environ["RUNNER_RUNS"]) / "stats.jsonl"), {})
assert real[0]["lines"] == 26 and real[0]["files"] == 2 and real[0]["over"]      # written by the runner, read back: OVER fires
# whole label names only: 'build' must not exempt an issue, 'ui' / 'security' do
E3 = [ev(1, "start", 1, model="opus", effort="high"), ev(1, "merged", 2, lines=5, files=1)]
assert S.models_data(E3, {1: ["build"]}, NOW)[0]["over"]
assert not S.models_data(E3, {1: ["ui"]}, NOW)[0]["over"] and not S.models_data(E3, {1: ["security"]}, NOW)[0]["over"]
print("test_stats fix round ok")

# #851: every merged PR gets one `merged` event (auto-merge / by hand), never twice; the runner-finished rate is unchanged
import time as _t
NOW2 = 1_800_000_000
def iso(t): return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))
def pr(n, at, body="", head="", auto=None): return {"number": n, "title": "x", "body": body, "headRefName": head, "mergedAt": iso(at) if at else None, "autoMergeRequest": auto}
assert S.pr_issue(pr(1, 1, body="Fixes #851")) == 851 and S.pr_issue(pr(1, 1, head="lane/77")) == 77 and S.pr_issue(pr(1, 1, head="claude/github-issue-5-ab")) == 5
prs = [pr(10, NOW2 - 3600, body="Fixes #100", auto={"enabledAt": "x"}), pr(11, NOW2 - 7200, head="lane/101"), pr(12, NOW2 - 20 * D, body="Closes #102"), pr(13, None, body="Closes #103")]
EV = [ev(101, "start", NOW2 - 9000), ev(101, "merged", NOW2 - 7000, lines=1, files=1)]      # the runner already recorded #101 (PR 11)
new = S.merge_events(prs, EV, NOW2)
assert [(e["pr"], e["issue"], e["by"]) for e in new] == [(10, 100, "auto")], new          # auto-merged -> one event; runner-recorded, too old, unmerged -> none
assert new[0]["merged_at"] == iso(NOW2 - 3600) and new[0]["ts"] == NOW2 - 3600
assert S.merge_events(prs, EV + new, NOW2) == []                                         # already recorded -> none
assert [e["by"] for e in S.merge_events([pr(14, NOW2 - 60, body="Closes #104")], [], NOW2)] == ["hand"]
assert len(S.merge_events([pr(15, NOW2 - 60, body="Closes #105")] * 2, [], NOW2)) == 1     # the same PR twice in one list: once
f = Path(os.environ["RUNNER_RUNS"]) / "m.jsonl"
assert len(S.record_merges(prs, NOW2, path=f)) == 2 and len(S.record_merges(prs, NOW2, path=f)) == 0 and len(S.read_events(f)) == 2   # file: never twice
assert S.backfill(apply=False, run=lambda: "[]").startswith("backfill 7 days: 0")
base = S.finish_rate(EV, NOW2)
assert base == (1, 1) and S.finish_rate(EV + new, NOW2) == base                          # #2829: a merge by auto adds no start: same
assert S.finish_rate(EV + [ev(100, "start", NOW2 - 5000), dict(new[0])], NOW2) == (2, 2)   # #2829: auto/hand merges count as finished
assert S.finish_rate(EV + [ev(100, "start", NOW2 - 5000), dict(new[0])], NOW2, alone=True) == (1, 2)   # runner alone: second number
assert S.finish_rate(EV + [ev(300, "start", NOW2 - 5000)], NOW2, gated={300}) == (1, 1)   # waiting only on an owner gate: not a miss
assert S.finish_rate(EV + [ev(300, "start", NOW2 - 5000), ev(300, "merged", NOW2 - 10)], NOW2, gated={300}) == (2, 2)   # gated but merged: counted
assert S.merged_by(EV + new, NOW2) == {"runner": 1, "auto": 1}
assert S.report(EV + new, NOW2)
print("test_stats #851 ok")
# #3557: a runner line with its PR number covers that PR only: the next PR of the same task, an hour later, gets its own event (was dropped for 6 h)
two = [pr(20, NOW2 - 7200, head="lane/200"), pr(21, NOW2 - 3600, head="lane/200-b")]
RV = [ev(200, "merged", NOW2 - 7100, pr=20, by="auto")]
assert [e["pr"] for e in S.merge_events(two, RV, NOW2)] == [21]
assert S.merged_count(RV + S.merge_events(two, RV, NOW2), NOW2 - D, NOW2) == 2
assert S.merged_count([ev(200, "merged", NOW2 - 7100), ev(201, "merged", NOW2 - 2 * D), ev(202, "start", NOW2)], NOW2 - D, NOW2) == 1    # old line: once; outside the window / other events: not counted
print("test_stats #3557 ok")
# #2829: the watchdog alarm and the dashboard use the same stats.finish_rate; a PR waiting only on the owner leaves the denominator
# the dashboard model and the watchdog alarm give the same (finished, started) for the same events and owner-wait PRs, and the waits are shown apart
import dashboard as _D, watchdog as _W
_ev = EV + [ev(300, "start", NOW2 - 5000), ev(301, "start", NOW2 - 4000), ev(301, "merged", NOW2 - 100)]
_prs = [{"number": 5, "headRefName": "lane/300", "title": "x", "state": "OPEN", "headRefOid": "abc"}]
_st = {"5": {"owner": "abc"}}
assert _W.owner_wait_prs(_prs, _st) == {5}
_fn = S.finish_numbers(_ev, NOW2, _prs, _st)
assert (_fn["finished"], _fn["started"], _fn["waiting_owner"]) == (2, 2, 1), _fn      # 300 waits on the owner: out of started, shown apart
assert S.finish_numbers(_ev, NOW2, _prs, {})["started"] == 3                           # head changed / no mark: it counts again
_m = _D.model([], _prs, _ev, NOW2, owner_state=_st)["truth"]
assert (_m["finished"], _m["started"], _m["waiting_owner"]) == (_fn["finished"], _fn["started"], _fn["waiting_owner"]), _m   # dashboard = alarm
print("test_stats #2829 ok")
# #3451: a PR whose head got 'not now' is not "waiting for the owner" (owner_wait_prs, waiting_owner), and not a miss either (out of started)
_stD = {"5": {"declined": "abc"}}
assert _W.owner_wait_prs(_prs, _stD) == set() and S.declined_prs(_prs, _stD) == {5} and S.declined_prs(_prs, {"5": {"declined": "old"}}) == set()
_fD = S.finish_numbers(_ev, NOW2, _prs, _stD)
assert (_fD["finished"], _fD["started"], _fD["waiting_owner"]) == (2, 2, 0), _fD      # 300 is held by his 'not now': out of started, not in waiting_owner
print("test_stats #3451 ok")

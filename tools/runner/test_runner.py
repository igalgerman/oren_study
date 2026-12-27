# Unit test for the selection logic: python tools/runner/test_runner.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import fakegh; fakegh.install()   # #1161: never the real gh
import json
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import subprocess as _sp; _real_popen = _sp.Popen; _pregen_popens = []
class _NoPregenPopen(_real_popen):                 # #325: fail if any test path launches the real node pregen.js
    def __init__(self, args, *a, **k):
        if "pregen.js" in " ".join(map(str, args if isinstance(args, (list, tuple)) else [args])): _pregen_popens.append(args); raise RuntimeError("test launched real pregen.js")
        super().__init__(args, *a, **k)
_sp.Popen = _NoPregenPopen
import sys; sys.argv.append("--dry-run")
import repos; _GAME = repos.GAME; repos.GAME = ""   # #792: this suite is the one-repo mode (game_repo unset); two-repo cases: test_repos.py
import runner as r; r.CFG["auto_lanes"] = False; r.CFG["review_one_context"] = False      # #2412: this suite tests the old governor rules (auto_lanes = false); test_auto_lanes.py covers the automatic ones
import owner_q; owner_q.GATE_BACKOFF = ()   # #5547: no real retry waits in the test (they made the CI job slow)
r.HIS_FILE_RENAMED = lambda pr, log=None: False      # #5299: tested in test_5299_no_merge_card.py
r.REVIEW_OK = lambda *a, **k: True      # #2644: the Opus-review log is tested in test_automerge_gate.py
def I(n, labels, t=None): return {"number": n, "labels": labels, "createdAt": t or f"2026-01-{n:02d}"}
R = "ready-for-agent"
def nums(x): return [i["number"] for i in x]
# #3766 (owner 12 Dec): at most 40% of NEWLY STARTED normal work is factory (infra) work; hard, counted over the starts of the last 7 days
r.FACTORY_MAX = 40   # these cases test the cap itself; config.toml is 100 (no cap) since #4788
G, N = "core", "infra"   # lane_of: no pack label counts as core, so the core-limit case uses pack infra issues below
def sp(issues, slots=20, **k): return nums(r.select(issues, slots, 20, **k))      # what really starts, lanes and core limit free
def H(g, f): return {"game": g, "infra": f}
q = [I(1,[R,N]), I(2,[R,N]), I(3,[R,N]), I(4,[R,G]), I(5,[R,G]), I(6,[R,G])]
assert sp(q, 5, history=H(0,0)) == [4,5,6,1,2], "40% cap: 3 game start, then 2 infra (2 of 5 = 40%); the 3rd infra waits (3 of 6 = 50%)"
assert sp([I(1,[R,N]), I(4,[R,G]), I(2,[R,N])], 1, history=H(0,0)) == [4], "a game issue is startable: it takes the slot, the cap holds factory work"
assert sp([I(1,[R,N]), I(2,[R,N])], history=H(0,0)) == [1,2], "#4458: no game issue startable and lanes free: the cap does not leave them idle"
assert sp([I(1,[R,N]), I(2,[R,N])], 1, history=H(0,0)) == [1], "#4458: only the free lanes are filled"
assert sp([I(1,[R,N]), I(4,[R,G])], 1, history=H(6,4)) == [4], "10 starts, 4 infra: one more infra would be 45%: held while a game issue can start"
assert sp([I(1,[R,N]), I(2,[R,N]), I(4,[R,G])], 2, history=H(6,3)) == [4,1], "exactly 40% is allowed (4 of 10), the next one is not"
assert sp([I(4,[R,G]), I(5,[R,G])], history=H(0,50)) == [4,5], "game work is never held"
r.FACTORY_MAX = 100; assert sp(q, history=H(0,0)) == [4,5,6,1,2,3], "100 = cap off: the ladder order (#5720: game before factory)"; r.FACTORY_MAX = 40
assert sp(q + [I(7,[R,N,"P0"]), I(8,[R,G,"express"]), I(9,[R,N,"owner-order"])], history=H(0,0))[:3] == [7,9,8], "P0, owner order, express start at once, cap or not (#5720 ladder order)"
assert sp([I(1,[R,N,"owner-order"]), I(2,[R,N,"express"]), I(3,[R,N,"P0"])], history=H(0,100)) == [3,1,2], "exempt work starts even when the share is blown"
# the history of the starts: only the first start of an issue counts (a restart or fix round is not new work), last 7 days, exempt starts are not counted
NOW0 = 1_800_000_000
ev = lambda **k: {"event": "start", "ts": NOW0 - 3600, "cause": "first", "side": "game", **k}
assert r.side_counts([ev(), ev(side="infra"), ev(side="infra", cause="review_fix"), ev(free=True), ev(ts=NOW0 - 8 * 86400), {"event": "worker_done", "ts": NOW0 - 60}, {"event": "start", "ts": NOW0 - 60, "cause": "first"}], NOW0) == H(1, 1), "counted: first starts of the last 7 days that carry a side, not free"
assert r.side_counts([ev(issue=7), ev(issue=7), ev(issue=8, side="infra"), ev(issue=8, side="infra")], NOW0) == H(1, 1), "a refused start that comes back as first again counts the issue once"
assert r.exempt_labels([R, N, "owner-order"]) and r.exempt_labels([R, N, "express"]) and r.exempt_labels([R, N, "P0"]) and r.exempt_labels([R, N, "canary"]) and r.exempt_labels([R, N, "fast-path"]) and not r.exempt_labels([R, N, "P1"]) and not r.exempt_labels([R, G])
# select() takes the cap from the history of stats.jsonl; the cap off = the plain order
r.FACTORY_MAX = 100
assert nums(r.select(q, 3, 5)) == [4,5,6], "cap off: the ladder order"
r.FACTORY_MAX = 40
q1 = [I(1,[R,N,"P1"]), I(2,[R,N,"P1"]), I(4,[R,G,"P3"]), I(5,[R,G,"P3"])]
assert nums(r.select(q1, 3, 5, history=H(0,0))) == [4,5,1], "game first, then the first infra issue"
assert nums(r.select(q1, 1, 5, history=H(0,0))) == [4], "one lane, empty window: the P3 game issue starts, the P1 infra issue waits (cap)"
qp = [I(1,[R,N,"pack"]), I(2,[R,N,"pack"]), I(4,[R,G]), I(5,[R,G])]
assert nums(r.select(qp, 3, 1, history=H(0,0))) == [4,1,2], "core limit 1: only ONE game issue really starts; the free lanes then go to factory work (#4458: the cap does not idle lanes)"
qs = [I(1,[R,N,"pack"]), I(4,[R,G]), I(5,[R,G])]; busy_core = I(9,["in-progress",G])
assert nums(r.select(qs + [busy_core], 3, 1, history=H(6,4))) == [1], "core limit full: no game issue can start, a lane is free: #4458 the factory issue starts"
assert nums(r.select(qs + [busy_core], 3, 1, history=H(6,3))) == [1], "same, 4 of 10 = 40% is allowed"
assert nums(r.select(qs, 1, 5, history=H(6,3))) == [4] and nums(r.select(qs, 1, 5, history=H(6,4))) == [4], "#5720: one lane goes to the game issue (project before factory), whatever the share"
assert nums(r.select(qs, 3, 5, history=H(6,3))) == [4,5,1] and nums(r.select(qs, 3, 5, history=H(6,4))) == [4,5,1], "game picks that really start are counted: 8 game, 4 infra -> a 5th infra is 5 of 13 = 38%"
r.FACTORY_MAX = 100   # the older cases below test the plain order rules (tier, bugs, priority, age)
# core one at a time, oldest first; pack/review parallel
assert nums(r.select([I(1,[R,"core"]), I(2,[R,"core"]), I(3,[R,"pack"]), I(4,[R])], 3)) == [1,3]
# untagged = core
assert nums(r.select([I(1,[R]), I(2,[R]), I(3,[R,"review"])], 3)) == [1,3]
# running core blocks new core, pack still starts
assert nums(r.select([I(1,["in-progress","core"]), I(2,[R,"core"]), I(3,[R,"pack"])], 3)) == [3]
# parallel cap counts running issues
assert nums(r.select([I(1,["in-progress","pack"]), I(2,["in-progress","pack"]), I(3,[R,"pack"]), I(4,[R,"pack"])], 3)) == [3]
assert r.select([I(1,["in-progress","pack"])]*3 + [I(9,[R,"pack"])], 3) == []
# blocked / not ready skipped
assert nums(r.select([I(1,[R,"blocked","pack"]), I(2,["pack"]), I(3,[R,"pack"])], 3)) == [3]
assert r.last_line("a\nRESULT: DONE\n", "RESULT:") == "RESULT: DONE"
assert r.find_marker("❯ use `RESULT: DONE` or `RESULT: STUCK <why>`\n● hi\n  RESULT: DONE\n", "RESULT:") == "RESULT: DONE"
assert r.find_marker("❯ x\n  RESULT: DONE or RESULT: STUCK\n", "RESULT:") == ""
assert r.find_marker("VERDICT: FIX\nVERDICT: PASS", "VERDICT:") == "VERDICT: PASS"
print("ok")

# blocked-by: #3 waits while #1 is open; starts when #1 is gone
from runner import select as _sel, blockers as _bl
assert _bl("x\nBlocked by: #1, #2\n") == [1, 2]
assert _bl("- Blocked by: #23") == [23]
assert _bl("  * blocked by: #4, #5") == [4, 5]
assert _bl("> Blocked by: #6") == [6]
assert _bl("see Blocked by #7 in text") == []
_q = [{"number": 1, "labels": ["core"], "createdAt": "1"},
      {"number": 3, "labels": ["core", "ready-for-agent"], "createdAt": "3", "body": "Blocked by: #1"},
      {"number": 4, "labels": ["pack", "ready-for-agent"], "createdAt": "4", "body": ""}]
assert [i["number"] for i in _sel(_q, 3)] == [4]
assert [i["number"] for i in _sel(_q[1:], 3)] == [3, 4]
print("ok blocked-by")

# bugs jump the queue
_q2 = [{"number": 5, "labels": ["pack", "ready-for-agent"], "createdAt": "1"},
       {"number": 6, "labels": ["pack", "ready-for-agent", "bug"], "createdAt": "2"}]
assert [i["number"] for i in _sel(_q2, 1)] == [6]
print("ok bugs-first")

# #177: hand work labelled 'manual' never takes a lane and is never started by the runner
_q3 = [{"number": 10, "labels": ["manual", "in-progress", "core"], "createdAt": "1"},
       {"number": 11, "labels": ["manual"], "createdAt": "1"},
       {"number": 12, "labels": ["manual", "ready-for-agent"], "createdAt": "1"},
       {"number": 13, "labels": ["core", "ready-for-agent"], "createdAt": "2"}]
assert [i["number"] for i in _sel(_q3, 1)] == [13]
print("ok manual")

# questions + parking
NL = chr(10)
def scr(*lines): return NL.join(lines) + NL
q = scr("x", "● thinking", "  QUESTION: a or b?", "✻ Churned for 3s", "❯")
assert r.pending_question(q) == "QUESTION: a or b?"
assert r.pending_question(q + scr("❯  h<hc from=t2g>a</hc>", "● ok")) == ""            # answered
assert r.pending_question(scr("QUESTION: x?", "RESULT: DONE")) == ""                         # finished afterwards
assert r.pending_question("❯ end with `QUESTION: <short question, with options>`.") == ""  # prompt echo
assert r.waiting_now("blocked", "") and r.waiting_now("done", q) and not r.waiting_now("working", q) and not r.waiting_now("done", "hi")
assert not r.should_park(None, 1000, 30)
assert not r.should_park(1000, 1000 + 29 * 60, 30) and r.should_park(1000, 1000 + 30 * 60, 30)
print("ok park")

# watchdog cleanup: which windows are leftovers
import watchdog as W
import alerts; alerts.state_of = lambda n: "live"   # #844: alarms go through alerts.py; the orchestrator counts as live, the tests fake W.tell
_ts = [
  {"name": "issue-2", "state": "live", "status": "done", "marker": True},    # superseded by review-2 -> close
  {"name": "review-2", "state": "live", "status": "working", "marker": False},
  {"name": "issue-5", "state": "live", "status": "done", "marker": True},    # issue 5 closed -> close
  {"name": "run-5", "state": "live", "status": "", "marker": False},          # closed -> close
  {"name": "issue-7", "state": "live", "status": "blocked", "marker": False}, # parked -> keep
  {"name": "run-9", "state": "finished", "status": "", "marker": False},     # finished terminal -> remove
  {"name": "issue-8", "state": "live", "status": "working", "marker": False}, # working -> keep
]
assert sorted(W.leftovers(_ts, closed={5}, blocked={7})) == ["issue-2", "issue-5", "run-5", "run-9"], W.leftovers(_ts, {5}, {7})
print("ok cleanup")
# #43: every finished record goes; idle windows with no live run-<n> go (unless ready-for-human)
_f = [{"name": n, "state": "finished"} for n in ("run-pass-123", "run-4-r", "watchdog", "flowtest-1", "intake-3", "review-25")]
assert sorted(W.leftovers(_f, set(), set())) == sorted(x["name"] for x in _f)
_idle = [{"name": "review-25", "state": "live", "status": "idle"}, {"name": "issue-26", "state": "live", "status": "idle"},
         {"name": "run-26", "state": "live", "status": ""}, {"name": "intake-27", "state": "live", "status": "done"},
         {"name": "issue-28", "state": "live", "status": "idle"}, {"name": "issue-29", "state": "live", "status": "idle"}]
_st = {"review-25", "issue-26", "intake-27", "issue-28", "issue-29"}
assert sorted(W.leftovers(_idle, set(), set(), human={28}, stale=_st)) == ["intake-27", "issue-29", "review-25"]   # 26 has live run, 28 is for the owner
assert W.leftovers(_idle, set(), set(), human={28}, stale=set()) == ["intake-27"]                               # not idle long enough; a done intake window goes at once (#3296)
print("ok orphans")
# #110: issue-<n>-resolve<k> windows: closed with the issue, when stale, or when the next round is live
_rs = [{"name": "issue-38-resolve1", "state": "live", "status": "done", "marker": True},
       {"name": "issue-38-resolve2", "state": "live", "status": "idle", "marker": True},
       {"name": "issue-40-resolve1", "state": "live", "status": "done", "marker": True},
       {"name": "issue-40-resolve2", "state": "live", "status": "working", "marker": False},
       {"name": "issue-41-resolve1", "state": "live", "status": "working", "marker": False}]
assert sorted(W.leftovers(_rs, closed={38}, blocked=set())) == ["issue-38-resolve1", "issue-38-resolve2", "issue-40-resolve1"], W.leftovers(_rs, {38}, set())
assert W.leftovers(_rs, closed=set(), blocked={38}, stale={"issue-41-resolve1"}) == ["issue-40-resolve1", "issue-41-resolve1"]
print("ok resolve windows")
# #113: a closed issue whose runner still holds issue-<n>.lock keeps its windows (the runner is deploying)
_bz = [{"name": "run-38", "state": "live", "status": "", "marker": False},
       {"name": "issue-38", "state": "live", "status": "done", "marker": True}]
assert W.leftovers(_bz, closed={38}, blocked=set(), busy={38}) == []
assert sorted(W.leftovers(_bz, closed={38}, blocked=set())) == ["issue-38", "run-38"]
print("ok busy run kept")
# #117 idle alarm: free lanes 15+ min with ready work, PR quiet 60+ min, blocked 2+ h
import calendar as _c
_now = _c.timegm((2026, 11, 26, 6, 0, 0, 0, 0, 0))
_iss = [{"number": 5, "labels": ["blocked", "ready-for-human"], "updatedAt": "2026-11-26T03:00:00Z"},
        {"number": 6, "labels": ["blocked"], "updatedAt": "2026-11-26T05:00:00Z"},
        {"number": 7, "labels": ["in-progress"], "updatedAt": "2026-11-26T05:59:00Z"}]
_prs = [{"number": 70, "title": "Observer v2", "updatedAt": "2026-11-26T04:30:00Z"}, {"number": 71, "title": "x", "updatedAt": "2026-11-26T05:30:00Z"}]
_al = W.idle_alarms(_iss, _prs, _now, _now - 20 * 60, 3)
assert [k for k, _ in _al] == ["free", "pr70", "bl5"], _al
assert _al[0][1] == "2 lane(s) free for 20 min while work is ready" and _al[1][1].startswith("PR #70 has not moved for 90 min"), _al
assert _al[2][1] == "#5 blocked for 3.0 h (waits for the owner)", _al
assert [k for k, _ in W.idle_alarms(_iss, [], _now, _now - 5 * 60, 3)] == ["bl5"]   # free only 5 min: no alarm yet
# #3952: a PR whose CURRENT head got the owner's 'not now' raises no idle alarm; no answer, or a new head: it alarms again
import stats as _S
_pd = [{**_prs[0], "headRefOid": "h1"}, {**_prs[1], "number": 72, "updatedAt": "2026-11-26T04:30:00Z", "headRefOid": "h2"}]
_dec = _S.declined_prs(_pd, {"70": {"declined": "h1"}})
assert [k for k, _ in W.idle_alarms([], _pd, _now, None, 3, owner_wait=_dec)] == ["pr72"], "declined PR 70 is silent, undeclined 72 still alarms"
assert [k for k, _ in W.idle_alarms([], _pd, _now, None, 3, owner_wait=_S.declined_prs(_pd, {"70": {"declined": "old"}}))] == ["pr70", "pr72"], "'not now' for an older head: alarms again"
print("ok #3952 idle alarm skips 'not now' PRs")
# #1410: an issue parked with 'later' raises no "blocked for" alarm; blocked without it still does; removing 'later' brings it back
_lt = [{"number": 8, "labels": ["blocked", "later"], "updatedAt": "2026-11-26T01:00:00Z"}, {"number": 9, "labels": ["blocked"], "updatedAt": "2026-11-26T01:00:00Z"}]
assert [k for k, _ in W.idle_alarms(_lt, [], _now, None, 3)] == ["bl9"], "later: no alarm; plain blocked: alarm"
# #3952: a blocked issue whose PR the owner holds with 'not now' raises no blocked alarm either; without that answer it does
_bl = [{"number": 9, "labels": ["blocked"], "updatedAt": "2026-11-20T00:00:00Z"}]
assert W.idle_alarms(_bl, [], _now, None, 3, parked={9}) == [] and [k for k, _ in W.idle_alarms(_bl, [], _now, None, 3)] == ["bl9"]
assert [k for k, _ in W.idle_alarms([{**_lt[0], "labels": ["blocked"]}], [], _now, None, 3)] == ["bl8"], "later removed: alarm again"
print("ok #1410 later raises no blocked alarm")
# #2329: runs past PR open (off) hold no lane: the idle alarm counts lanes running, not PRs waiting
_o = [{"number": n, "labels": ["in-progress"], "updatedAt": "2026-11-26T05:59:00Z"} for n in (21, 22, 23)]
assert W.idle_alarms(_o, [], _now, None, 3) == [] and "0 lane(s) free" in W.idle_alarms(_o, [], _now, _now - 20 * 60, 3)[0][1]
assert [k for k, _ in W.idle_alarms(_o, [], _now, _now - 20 * 60, 3, off={21, 22})] == ["free"]
assert "2 lane(s) free" in W.idle_alarms(_o, [], _now, _now - 20 * 60, 3, off={21, 22})[0][1]
import tempfile as _tf, json as _js, os as _os
_ip = _os.path.join(_tf.mkdtemp(), "idle.jsonl"); W.record_idle(_now, 1, 4, 10, _ip); W.record_idle(_now, 4, 4, 10, _ip); W.record_idle(_now, 1, 4, 1, _ip)
assert [_js.loads(l)["idle"] for l in open(_ip)] == [3, 0, 1]
_src = open(W.R.__file__, encoding="utf-8").read(); _k = _src.index("worker said DONE but no open PR")
assert "mark_pass(n)" in _src[_k:_k + 700], "#2329: the lane is released right after the PR is open"
print("ok #2329 idle alarm counts lanes, samples recorded")
# #148: the idle alarm notes a runner finish rate under 50% (24 h)
_fa = W.idle_alarms([], [], _now, None, 3, finish=(2, 5))
assert _fa == [("finish", "runner finished on its own only 2 of 5 issues in 24 h (40%, goal 80%)")], _fa
assert W.idle_alarms([], [], _now, None, 3, finish=(3, 6)) == [] and W.idle_alarms([], [], _now, None, 3, finish=(0, 0)) == []
# #376: the finish alarm is keyed by kind (its text changes every pass): once per 6 h, sooner only if the rate drops 5+ points
_f1 = [("finish", "runner finished on its own only 1 of 7 issues in 24 h (14%, goal 80%)"), ("pr70", "PR #70 quiet")]
_n1, _s1, _st1 = W.pick_alarms(_f1, {}, {}, (1, 7), _now)
assert _n1 == [t for _, t in _f1] and _st1 == {"ts": _now, "pct": 100 / 7}, (_n1, _st1)
_f2 = [("finish", "runner finished on its own only 1 of 8 issues in 24 h (12%, goal 80%)"), ("pr71", "PR #71 quiet")]
_n2, _s2, _st2 = W.pick_alarms(_f2, _s1, _st1, (1, 8), _now + 20 * 60)          # 14% -> 12.5% within 1 h: no second finish alarm
assert _n2 == ["PR #71 quiet"] and _st2 == _st1, (_n2, _st2)
assert W.pick_alarms(_f2, _s1, _st1, (1, 8), _now + 61 * 60)[0] == ["PR #71 quiet"]     # past the hourly dedupe, still < 6 h
assert W.pick_alarms(_f2, _s1, _st1, (1, 8), _now + 6 * 3600)[0][0].startswith("runner finished")   # 6 h later: again
_n3, _, _st3 = W.pick_alarms(_f2, _s1, _st1, (1, 12), _now + 30 * 60)           # 14.3% -> 8.3%: dropped 5+ points -> again
assert _n3[0].startswith("runner finished") and abs(_st3["pct"] - 100 / 12) < 1e-9, (_n3, _st3)
assert W.pick_alarms(_f1, {"pr70": _now}, {}, (1, 7), _now + 10 * 60)[0] == [_f1[0][1]]   # PR alarms keep their own per-PR dedupe
from pathlib import Path as _P; _fs = _P(tempfile.mkdtemp()) / "finish_alarm.json"
W.save_finish_state(_st1, _fs); assert W.load_finish_state(_fs) == _st1 and W.load_finish_state(_fs.with_name("none.json")) == {}
_cl = [{"n": 7, "state": "working", "last": "2026-11-26T09:00:00Z"}, {"n": 8, "state": "working", "last": "2026-11-26T11:30:00Z"}, {"n": 9, "last": ""}]
_cn = _c.timegm((2026, 11, 26, 12, 0, 0, 0, 0, 0))
_ca = W.cloud_stuck_alarms(_cl, _cn, 2)
assert [k for k, _ in _ca] == ["cl7"] and "#7" in _ca[0][1] and "3.0 h" in _ca[0][1], _ca   # quiet 3 h > 2 h; #8 recent; #9 no data
assert W.cloud_stuck_alarms(_cl, _cn, 4) == []
print("ok idle alarm")
# #123: closed wins over blocked; parked windows go after PARKED_MIN idle, never while waiting on a prompt
_pk = [{"name": "review-41", "state": "live", "status": "done", "marker": True},
       {"name": "issue-48-fix", "state": "live", "status": "done", "marker": True},
       {"name": "issue-49", "state": "live", "status": "blocked", "marker": False}]
assert W.leftovers(_pk, closed={41}, blocked={41, 48, 49}) == ["review-41"]
assert W.leftovers(_pk, closed=set(), blocked={41, 48, 49}, old={"issue-48-fix"}) == ["issue-48-fix"]
print("ok parked windows")
# #164: after review_pass the done worker/reviewer windows go even while the runner is busy; resolve windows stay
_ps = [{"name": "issue-160", "state": "live", "status": "done", "marker": True}, {"name": "review-160-2", "state": "live", "status": "done", "marker": True},
       {"name": "run-160", "state": "live", "status": "", "marker": False}, {"name": "issue-160-resolve1", "state": "live", "status": "working", "marker": False},
       {"name": "issue-161", "state": "live", "status": "done", "marker": True}]
assert W.leftovers(_ps, closed=set(), blocked=set(), busy={160, 161}, passed={160}) == ["issue-160", "review-160-2"]
_ev = [{"ts": 1, "issue": 160, "event": "start"}, {"ts": 2, "issue": 160, "event": "review_pass"}, {"ts": 3, "issue": 161, "event": "review_pass"},
       {"ts": 4, "issue": 162, "event": "start"}, {"ts": 5, "issue": 162, "event": "review_pass"}, {"ts": 6, "issue": 162, "event": "start"}]
assert W.review_passed({160, 161, 162}, _ev) == {160}   # 161: no start; 162: a new run started after the pass
print("ok review-passed windows")

# regression: a finished run-2 next to a live run-2 must not close anything (the live one is working)
assert W.leftovers([{"name": "run-2", "state": "finished"}, {"name": "run-2", "state": "live", "status": ""}], set(), set()) == []
print("ok same-name")

# timing stats
import stats as st
_ev = lambda t, n, e: {"ts": t, "issue": n, "lane": "core", "event": e}
_log = [_ev(1000, 1, "start"), _ev(1600, 1, "worker_done"), _ev(1900, 1, "review_fix"), _ev(2200, 1, "fix_done"),
        _ev(2500, 1, "review_pass"), _ev(3000, 1, "merged"), _ev(3100, 1, "deployed"),
        _ev(90000, 2, "start"), _ev(90300, 2, "worker_done"), _ev(90400, 2, "review_pass"), _ev(90600, 2, "merged"),
        _ev(91000, 3, "start"), _ev(91100, 3, "parked"), _ev(91200, 3, "blocked")]
_r = st.compute(_log, now=91000)
_i = {p["issue"]: p for p in _r["issues"]}
assert (_i[1]["build"], _i[1]["review"], _i[1]["fix_rounds"], _i[1]["merge"]) == (600, 900, 1, 2000)
_t = _r["totals"]
assert (_t["merged_24h"], _t["merged_total"], _t["parked"], _t["blocked"]) == (1, 2, 1, 1)
assert _t["avg_merge"] == 1300 and _t["avg_build"] == 450 and _t["avg_review"] == 500
assert st.compute([])["totals"]["avg_merge"] is None and "merged: 0" in st.report([])
print("stats ok")

# max_core: 2 core + 1 other, never 3 core
_c = lambda n: I(n, [R, "core"])
assert nums(r.select([_c(1), _c(2), _c(3), I(4, [R, "pack"])], 3, 2)) == [1, 2, 4]
assert nums(r.select([_c(1), _c(2), _c(3)], 3, 2)) == [1, 2]
assert nums(r.select([I(1, ["in-progress", "core"]), _c(2), _c(3)], 3, 2)) == [2]
assert nums(r.select([I(1, ["in-progress", "core"]), I(2, ["in-progress", "core"]), _c(3), I(4, [R, "pack"])], 3, 2)) == [4]
assert nums(r.select([_c(1), _c(2)], 3)) == [1]          # default max_core = 1
assert r.MAX_CORE >= 2 and r.core_limit_now() >= 2        # 3 since 26 Nov (#183); #903: the ceiling + the limit from the rule
print("ok max_core")

# conflict -> resolve -> retry, at most 2 resolve rounds
def _drive(results):
    """results: integrate outcomes in order, each (rc, out); resolve always succeeds. -> (outcome, #integrate calls, #resolve calls)"""
    it, calls = iter(results), {"i": 0, "r": 0}
    def integ(): calls["i"] += 1; return next(it)
    def resolve(files): calls["r"] += 1; return True
    return r.integrate_with_resolve(integ, resolve, 2), calls
(o, c) = _drive([(0, "integrated")]);                                       assert o[0] == "merged" and (c["i"], c["r"]) == (1, 0)
(o, c) = _drive([(2, "CONFLICTS (fix)\na.js\nb.js\n"), (0, "ok")]);          assert o[0] == "merged" and (c["i"], c["r"]) == (2, 1)
(o, c) = _drive([(5, "commit/push failed"), (2, "CONFLICTS\na.js\n"), (0, "ok")]); assert o[0] == "merged" and (c["i"], c["r"]) == (3, 2)
(o, c) = _drive([(2, "CONFLICTS\na.js\n")] * 3);                              assert o[0] == "giveup" and o[1] == ["a.js"] and (c["i"], c["r"]) == (3, 2)
(o, c) = _drive([(4, "TESTS FAILED")]);                                      assert o[0] == "failed" and (c["i"], c["r"]) == (1, 0)   # not a conflict: no resolve
# #931: a giveup after CI red / push failure was reported as "merge conflicts" with check names as "files" (#847 'tests, ci', #935 'tools')
(o, c) = _drive([(6, "CI RED\ntests\nci\n")] * 3);                          assert o[0] == "giveup" and o[1] == ["tests", "ci"] and o[3] == 6
(o, c) = _drive([(2, "CONFLICTS\ntools/runner/watchdog.py\n")] * 3);       assert o[3] == 2
# #931 (2425/2422/2445): "Conflicting files: tests, tools" = CI check names of an EARLIER red round carried into a later conflict; and a
# "main moved after green CI" conflict is a race with other merges, so the mechanical main merge retries it free before a resolve round is spent
(o, c) = _drive([(6, "CI RED\ntests\ntools\n"), (2, "CONFLICT: main moved after green CI"), (2, "CONFLICT: main moved after green CI"), (2, "CONFLICT: main moved after green CI")] + [(2, "CONFLICT: main moved after green CI")] * 2)
assert o[0] == "giveup" and o[3] == 2 and o[1] == [], o          # no check names shown as conflicting files
(o, c) = _drive([(2, "CONFLICT: main moved after green CI"), (2, "CONFLICT: main moved after green CI"), (0, "ok")])
assert o[0] == "merged" and (c["i"], c["r"]) == (3, 0), (o, c)    # two free retries, no resolver spent
(o, c) = _drive([(2, "CONFLICT: main moved after green CI")] * 9)
assert o[0] == "giveup" and c["i"] <= 6, c                        # the free retries are bounded
kind, txt = r.giveup_text(6, ["tests", "ci"])
assert "CI red" in txt and "tests, ci" in txt and "Conflicting files" not in txt and "CI red" in kind
kind, txt = r.giveup_text(2, ["tools/runner/watchdog.py"])
assert "merge conflicts" in txt and "tools/runner/watchdog.py" in txt and kind == "merge conflicts"
kind, txt = r.giveup_text(5, [])
assert "push" in txt.lower() and "Conflicting files" not in txt
def _bad(files): return False
assert r.integrate_with_resolve(lambda: (2, "CONFLICTS\nx\n"), _bad, 2)[0] == "failed"                                        # resolver did not finish
assert r.conflict_files("CONFLICTS (fix by hand, or send back to the lane):\nx/a.js\ny/b.css\n") == ["x/a.js", "y/b.css"]
assert "git fetch origin && git merge -X renormalize origin/main" in r.resolve_prompt(7, ["a.js"]) and "RESULT: DONE" in r.resolve_prompt(7, ["a.js"]) and "force" in r.resolve_prompt(7, [])
import os as _os
assert "* text=auto eol=lf" in open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".gitattributes"), encoding="utf-8").read()   # #62
print("ok resolve")

# routing: STUCK / runner error -> orchestrator (not the owner); a parked question -> the owner
assert r.stuck_labels() == ["blocked", "needs-orchestrator"] and "ready-for-human" not in r.stuck_labels()
import inspect
assert '"ready-for-human"' in inspect.getsource(r.park_issue) and "ready-for-human" not in inspect.getsource(r.block)
print("ok routing")

# ---- acting observer ----
import observer as ob
def _I(n, L, touched=60, norun=0, body=""): return {"number": n, "labels": L, "touched_min_ago": touched, "no_run_min": norun, "body": body}
def _S(issues, orch="idle", idle=40, integ=False): return {"issues": issues, "orchestrator": orch, "orchestrator_idle_min": idle, "integrating": integ}
assert ob.rules(_S([_I(1, ["blocked", "P0", "needs-orchestrator"], 31)])) == [("make_ready", 1, ob.rules(_S([_I(1, ["blocked", "P0", "needs-orchestrator"], 31)]))[0][2])]
assert ob.rules(_S([_I(1, ["needs-orchestrator"], 20)])) == []                       # younger than 30 min
assert ob.rules(_S([_I(1, ["needs-orchestrator"], 40)], orch="working")) == []       # orchestrator busy
assert ob.rules(_S([_I(1, ["needs-orchestrator"], 40)], integ=True)) == []           # manual integration
assert ob.rules(_S([_I(1, ["needs-orchestrator", "ready-for-human"], 90)])) == []
assert ob.rules(_S([_I(2, ["in-progress"], 5, norun=11)]))[0][:2] == ("rerun", 2)
assert ob.rules(_S([_I(2, ["in-progress"], 5, norun=3)])) == []
assert ob.normalize_body("x\n- Blocked by 56, 7\nBlocked by: 8\nBlocked by: #1, #2\n") == ("x\nBlocked by: #56, #7\nBlocked by: #8\nBlocked by: #1, #2\n", True)
assert ob.normalize_body("Blocked by: #1\n")[1] is False
_s = _S([_I(n, ["x"]) for n in range(1, 9)])
assert len(ob.select_actions([("make_ready", n, "r") for n in range(1, 9)], _s, {}, 10**6)) == 5          # max 5
assert ob.select_actions([("make_ready", 1, "r")], _s, {"acted": {"make_ready:1": 10**6 - 59 * 60}}, 10**6) == []   # repeat < 60 min
assert len(ob.select_actions([("make_ready", 1, "r")], _s, {"acted": {"make_ready:1": 10**6 - 61 * 60}}, 10**6)) == 1
assert ob.select_actions([("rerun", 1, "r")], _S([_I(1, ["ready-for-human"])]), {}, 10**6) == []          # never on ready-for-human
assert ob.select_actions([("rerun", 1, "r")], _S([_I(1, ["x"])], integ=True), {}, 10**6) == []
_pr = _S([_I(1, ["x"]), _I(2, ["x"])]); _pr["open_prs"] = [{"headRefName": "lane/1"}, {"headRefName": "lane/12"}]
assert ob.select_actions([("make_ready", 1, "r"), ("fix_blocked_by", 1, "r"), ("rerun", 2, "r")], _pr, {}, 10**6) == [("rerun", 2, "r")]   # open lane/1 PR: being merged
_sets = []; _old = (ob.integrating, ob.R.set_labels, ob.comment)
ob.R.set_labels = lambda n, add=(), remove=(): _sets.append(n); ob.comment = lambda *a: None
ob.integrating = lambda: True; assert ob.execute("make_ready", 1, "r", {"terminals": []}) is False and ob.execute("rerun", 1, "r", {"terminals": []}) is False and _sets == []   # lock appeared after snapshot
ob.integrating = lambda: False; assert ob.execute("make_ready", 1, "r", {"terminals": []}) is True and _sets == [1]
ob.integrating, ob.R.set_labels, ob.comment = _old
print("observer ok")
# priority: P0, then bug, then P1<P2<P3 (missing = P2), then oldest (#437: P0 now before bugs)
assert nums(r.select([I(1,[R,"pack","P3"]), I(2,[R,"pack"]), I(3,[R,"pack","P1"]), I(4,[R,"pack","P0"])], 4)) == [4,3,2]
assert nums(r.select([I(1,[R,"pack","P0"]), I(2,[R,"pack","bug","P3"]), I(3,[R,"pack","P1"])], 3)) == [1,3]
assert nums(r.select([I(5,[R,"pack","P1"]), I(3,[R,"pack","P1"])], 2)) == [3,5]
assert r.priority_of(["P1", "x"]) == 1 and r.priority_of([]) == 2
print("ok priority")
# #5720 the ladder: show stopper (P0) > owner order (express) > project > high > nice to have; inside a rung bug, then P0..P3, then oldest
assert nums(r.select([I(1,[R,"pack","P0"]), I(2,[R,"pack","express"])], 1, express_lanes=0)) == [1]   # show stopper before express
assert nums(r.select([I(1,[R,"pack","P1"]), I(2,[R,"pack","area:game","P2"])], 2)) == [2,1]               # project before factory high
assert nums(r.select([I(1,[R,"pack","bug"]), I(2,[R,"pack","P1"]), I(3,[R,"pack","P3"])], 3)) == [1,2]   # factory P3 is nice to have: not started
print("ok tiers")
# stale window on resume: a finished (done/idle) window is stale, because every window found at the start of a run is older than this run
# (and than the latest push); only working / blocked / waiting-for-an-answer windows are re-attached
assert r.is_stale_window("done", scr("● hi", "  VERDICT: FIX", "❯"))                       # old finished review: stale
assert r.is_stale_window("idle", scr("  RESULT: DONE"))
assert not r.is_stale_window("working", scr("  VERDICT: FIX"))
assert not r.is_stale_window("blocked", "")
assert not r.is_stale_window("done", q)                                                      # finished but asked the owner: keep
print("ok stale-window")
# deploy_text: "ok <url>" is the LAST line of deploy.sh; pregen only when config pregen = true (#50)
_calls = []
NL = chr(10)
def _fake_run(cmd, **kw):
    _calls.append(cmd)
    return (0, "injected 1 2" + NL + "website copy written" + NL + "worker 3" + NL + "ok https://x.oren-game.pages.dev" + NL) if "deploy.sh" in " ".join(map(str, cmd)) else (0, "")
_orig_run, _orig_env = r.run, r.env_file
r.run, r.env_file = _fake_run, (lambda: {"CLOUDFLARE_API_TOKEN": "t"})
# #192: deploy runs in GitHub Actions by default: the runner never calls deploy.sh, never starts pregen, never marks deployed.sha
_dic = r.CFG.get("deploy_in_ci"); r.CFG.pop("deploy_in_ci", None)
assert r.deploy_text(None).startswith("deploy runs in GitHub Actions") and _calls == []
assert not r.deploy_text(None).startswith("deployed")          # so process() skips start_pregen and deploy_main skips deployed.sha
r.CFG["deploy_in_ci"] = False
r.CFG["pregen"] = False
assert r.deploy_text(None) == "deployed ok https://x.oren-game.pages.dev (pregen off)" and not any("pregen.js" in " ".join(map(str, c)) for c in _calls)
r.CFG["pregen"] = True; _calls.clear()
assert r.deploy_text(None).startswith("deployed ok https://") and not any("pregen.js" in " ".join(map(str, c)) for c in _calls)   # #175: pregen runs later, outside the lock
r.run, r.env_file = _orig_run, _orig_env; r.CFG["pregen"] = False
if _dic is None: r.CFG.pop("deploy_in_ci", None)
else: r.CFG["deploy_in_ci"] = _dic
print("ok deploy")
# sync_decision: keep the main checkout up to date with origin/main (#47)
assert r.sync_decision("main", "main", False, 3) == ("pull", "")
assert r.sync_decision("main", "main", False, 0) == ("skip", "")                 # already current: nothing to say
assert r.sync_decision("main", "main", True, 3)[0] == "skip" and "uncommitted" in r.sync_decision("main", "main", True, 3)[1]
assert r.sync_decision("lane/9", "main", False, 3)[0] == "skip" and "lane/9" in r.sync_decision("lane/9", "main", False, 3)[1]
# git status lines: untracked files are fine, tracked edits are dirty
assert r.is_dirty("?? tools/x.txt\n?? y\n") is False
assert r.is_dirty(" M tools/runner/runner.py\n?? y\n") is True
assert r.is_dirty("") is False
print("ok sync-main")


# #16: space lookup (mock herdr-app), pin/unpin, NEEDS YOU line, terminal.keep workaround is gone
import json as _json
_ran = []
def _mock_run(out):
    def f(cmd, **kw):
        _ran.append(list(map(str, cmd))); return (0, out)
    return f
_orig_run16 = r.run
r.run = _mock_run(_json.dumps({"spaces": [{"id": "s1", "name": "other"}, {"id": "s2", "name": r.CFG.get("herdr_space", "oren-workers")}]}))
r._SPACE = None
assert r.space_args() == ["--label", "herdr.space=s2"]; assert len(_ran) == 1
r.space_args(); assert len(_ran) == 1                                                       # cached
r.run = _mock_run(_json.dumps({"spaces": [{"id": "s1", "name": "other"}]})); r._SPACE = None
assert r.space_args() == []                                                                   # no such space: no label
r.run = _mock_run(_json.dumps({"spaces": [{"id": "s1", "name": "other"}, {"id": "s3", "name": "Oren workers"}]})); r._SPACE = None
assert r.space_args() == ["--label", "herdr.space=s3"]                                        # #331: 'oren-workers' not made yet -> old 'Oren workers'
r.run = _mock_run("not json"); r._SPACE = None
assert r.space_args() == []                                                                   # bad output: no label, no crash
r.run = _orig_run16; r._SPACE = None
assert not hasattr(r, "show")                                                                 # terminal.keep workaround removed

_orig_run_w, _orig_app = W.R.run, W.R.HERDR_APP
W.R.run = _mock_run(""); W.R.HERDR_APP = sys.executable
import quiet as _quiet; _has = _quiet.has_desktop; _quiet.has_desktop = lambda *a, **k: True      # #5318: with no desktop nothing is pinned
_ran.clear(); W.pin({"address": "t:1"}, True)
assert _ran[-1][1:] == ["do", "terminal.pin", "--terminal", "t:1", "--pinned", "true"], _ran
W.pin({"address": "t:1"}, False); assert _ran[-1][-1] == "false"
n = len(_ran); W.pin({}, True); assert len(_ran) == n                                         # no address: nothing to pin
W.R.HERDR_APP = r"C:\no\such\herdr-app.exe"; W.pin({"address": "t:1"}, True); assert len(_ran) == n   # app missing: nothing
W.R.run, W.R.HERDR_APP = _orig_run_w, _orig_app; _quiet.has_desktop = _has
assert W.needs_you_line("issue-16", "QUESTION: a or b?", "tail") == "NEEDS YOU: #16 a or b?"
assert W.needs_you_line("review-7", "", "x\nlast line") == "NEEDS YOU: #7 (waiting for an answer) last line"
assert W.needs_you_line("intake", "QUESTION: ok?", "") == "NEEDS YOU: intake ok?"
print("ok herdr-leftovers")
# remove_worktree: the node_modules junction goes alone, the real modules survive; a half-made worktree is cleaned (#82)
import tempfile, subprocess, os
from pathlib import Path as _P
_t = _P(tempfile.mkdtemp()); _real = _t / "real_modules"; _real.mkdir(); (_real / "keep.txt").write_text("x")
_wt = _t / "wt-x"; (_wt / "oren2").mkdir(parents=True)
if os.name == "nt":
    subprocess.run(["cmd", "/c", "mklink", "/J", str(_wt / "oren2" / "node_modules"), str(_real)], capture_output=True, check=True)
    assert os.path.isjunction(_wt / "oren2" / "node_modules")
else:                                                # CI on Linux (#152): the same case with a symlink
    os.symlink(_real, _wt / "oren2" / "node_modules")
r.remove_worktree(_wt)
assert not _wt.exists() and (_real / "keep.txt").exists()
import shutil; shutil.rmtree(_t, ignore_errors=True)
print("ok remove-worktree")

# CI merge decisions (#74)
def _ck(*b): return [{"name": f"c{i}", "bucket": x} for i, x in enumerate(b)]
assert r.ci_verdict([]) == "none" and r.ci_verdict(None) == "unread"
assert r.ci_verdict(_ck("pass", "pass")) == "green" and r.ci_verdict(_ck("pass", "skipping")) == "green"
assert r.ci_verdict(_ck("pass", "pending")) == "pending"             # a pending check is never green
assert r.ci_verdict(_ck("pending", "fail")) == "red" and r.ci_verdict(_ck("cancel")) == "red"
assert r.ci_verdict(_ck("skipping")) == "none"
def _cm(seq, merge_ok=True, **kw):
    it, log = iter(seq), []
    out = r.ci_merge(lambda: next(it), lambda: log.append("rerun"), lambda: log.append("merge") or merge_ok, lambda s: log.append("sleep"), **kw)
    return out, log
assert _cm([_ck("pass")]) == (("merged",), ["merge"])
assert _cm([_ck("pending"), _ck("pass")]) == (("merged",), ["sleep", "merge"])
assert _cm([_ck("fail"), _ck("pending"), _ck("pass")]) == (("merged",), ["rerun", "sleep", "sleep", "merge"])   # flaky: rerun once, then green
assert _cm([_ck("fail"), _ck("fail")])[0] == ("red", ["c0"]) and _cm([_ck("fail"), _ck("fail")])[1].count("rerun") == 1   # still red: back to the worker
assert _cm([_ck("pass")], merge_ok=False)[0] == ("merge-failed",)
assert _cm([_ck("pass")], merge_ok="conflict")[0] == ("conflict",)     # #160: CI green but main moved -> conflict, not a block
assert r.merge_conflict("Pull Request has merge conflicts") and r.merge_conflict("not mergeable: the merge commit cannot be cleanly created") and not r.merge_conflict("required status check missing")
_mr = iter([(2, "CONFLICTS"), (7, "x"), (0, "ok")])
assert r.integrate_with_resolve(lambda: next(_mr), lambda f: True, 2)[0] == "failed"
_mr = iter([(2, "CONFLICTS"), (0, "ok")])
assert r.integrate_with_resolve(lambda: next(_mr), lambda f: True, 2)[0] == "merged"            # merge conflict -> resolve round -> retry -> merged
# #5829: checks still queued or running past the limit are no timeout: it keeps waiting (one note per limit); only a PR with no checks at all times out
_notes = []
assert _cm([_ck("pending")] * 9 + [_ck("pass")], timeout_s=60, poll_s=30, note=_notes.append)[0] == ("merged",) and _notes == [60, 120, 180, 240], _notes
assert _cm([_ck("pending")] * 9 + [_ck("fail")] * 2, timeout_s=60, poll_s=30)[0] == ("red", ["c0"])      # a real failure after the long wait still goes back
assert _cm([[]] * 99, timeout_s=60, poll_s=30)[0] == ("timeout",)
# the read of the checks: refused = not known yet (pending); no checks reported = none; a GAME PR whose `tests` job is not created yet while others run = pending
assert r.ci_verdict(r.parse_checks("GitHub budget guard: under 40% left, runner reads at most every 15 s, retry in 9 s", r.REPO)) == "pending"
assert r.ci_verdict(r.parse_checks("no checks reported on the 'lane/7' branch", r.REPO)) == "none" and r.ci_verdict(r.parse_checks("", r.REPO)) == "none"
assert r.parse_checks('[{"name":"a","bucket":"pass"}]', r.REPO) == [{"name": "a", "bucket": "pass"}]
_sg = r.repos.GAME; r.repos.GAME = "o/game"
try:
    assert r.ci_verdict(r.parse_checks('[{"name":"build","bucket":"pending"}]', "o/game")) == "pending"
    assert r.ci_verdict(r.parse_checks('[{"name":"build","bucket":"pass"}]', "o/game")) == "none"      # never green without the gate check
finally: r.repos.GAME = _sg
# #5949: only failed reads in a row end the wait; one failed read after a long queue does not
assert _cm([None] * 99, timeout_s=60, poll_s=30)[0] == ("timeout",)
assert _cm([_ck("pending")] * 9 + [None, _ck("pass")], timeout_s=60, poll_s=30)[0] == ("merged",)
# #911: the CI wait polls the cache's rollup; `gh pr checks` only at a final state, when unknown, or every 120 s as a safety net
_t, _real, _st = [1000.0], [], ["PENDING"]
def _real_checks(): _real.append(_t[0]); return [{"name": "tests", "bucket": "pending"}]
_gc = r.cached_checks(30, _real_checks, lambda n: _st[0], clock=lambda: _t[0])
for _ in range(3): _t[0] += 30; assert r.ci_verdict(_gc()) == "pending" and not _real
_t[0] += 30; _gc()
assert len(_real) == 1 and _real[0] == 1120.0, f"pending: no `gh pr checks` before the 120 s safety net: {_real}"
_t[0] += 60; _gc(); assert len(_real) == 1, "pending again: cache (the safety clock restarted at the real call)"
_t[0] += 60; _gc(); assert len(_real) == 2, "120 s later: safety net"
for _s in ("SUCCESS", "FAILURE", "ERROR"): _st[0] = _s; _n = len(_real); _gc(); assert len(_real) == _n + 1, f"a final rollup ({_s}) asks the real checks"
_st[0] = None; _n = len(_real); _gc(); assert len(_real) == _n + 1, "unknown rollup (stale cache / dirty): real call"
_t2, _real2 = [0.0], []
_gc2 = r.cached_checks(1, lambda: _real2.append(1) or [], lambda n: "PENDING", clock=lambda: _t2[0])
for _ in range(13): _t2[0] += 60; _gc2()          # 13 minutes of one lane in the CI wait
assert len(_real2) <= 7, _real2                     # 13 lanes x ~0.5 real call a minute = 6.5 a minute (target <= 15)
_sl = []
_it = iter([_ck("pending")] * 3 + [_ck("pass")])
assert r.ci_merge(lambda: next(_it), lambda: None, lambda: True, _sl.append, poll_s=30, pending_poll_s=60) == ("merged",) and _sl == [60, 60, 60], _sl
assert r.pr_field('{"mergeable": "CONFLICTING"}', "mergeable") == "CONFLICTING" and r.pr_field("gh: error", "mergeable") == "" and r.pr_field("[]", "x") == ""
assert r.pr_field(_json.dumps({"headRefOid": "a" * 40}), "headRefOid") == "a" * 40
assert r.deploy_needed("a", "b") and not r.deploy_needed("b", "b") and r.deploy_needed("", "b") and not r.deploy_needed("a", "")
assert r.conflict_files("CI RED\nc0\n") == ["c0"]
assert r.integrate_with_resolve(iter([(6, "CI RED\nc0\n"), (0, "ok")]).__next__, lambda f: f == ["c0"], 2)[0] == "merged"
assert "c0" in r.ci_fix_prompt(7, ["c0"]) and "RESULT: DONE" in r.ci_fix_prompt(7, [])
assert r.CFG["ci_merge"] is True
# rerun race: after the rerun the old failed run may still show; red is judged only once the run stamp changed
def _race(stamps, checks):
    it, st, log = iter(checks), iter(stamps), []
    out = r.ci_merge(lambda: next(it), lambda: log.append("rerun"), lambda: True, lambda s: None, stamp=lambda: next(st))
    return out, log
assert _race(["a", "a", "a", "b"], [_ck("fail"), _ck("fail"), _ck("pending"), _ck("pass")])[0] == ("merged",)       # old red ignored
assert _race(["a", "a", "b", "b"], [_ck("fail"), _ck("fail"), _ck("fail"), _ck("fail")])[0] == ("red", ["c0"])       # new run red: judged
assert _race(["a", "a", "a", "a"] + ["a"] * 20, [_ck("fail")] * 30)[0] == ("red", ["c0"])                          # stamp never changes: bounded
# deploy_main writes deployed.sha only when the text says "deployed" (not "not deployed: no token")
import tempfile; from pathlib import Path
_t = Path(tempfile.mkdtemp()); (_t / ".git").mkdir()
_o = (r.run, r.INTEG, r.RUNS, r.deploy_text)
r.run = lambda cmd, **kw: (0, "abc123" + chr(10)) if "rev-parse" in cmd else (0, "")
r.INTEG, r.RUNS = _t, _t
(_t / "oren2").mkdir()
r.deploy_text = lambda log: "not deployed: no token"
assert r.deploy_main(None) == "not deployed: no token" and not (_t / "deployed.sha").exists()
r.deploy_text = lambda log: "deployed ok https://x"
assert r.deploy_main(None).startswith("deployed") and (_t / "deployed.sha").read_text() == "abc123"
# #503: deploy_main never rebuilds + pushes to main (that push lost races -> BLOCKED); PRs carry the build, CI checks it
_cmds = []
r.run = lambda cmd, **kw: (_cmds.append(cmd), (0, "def456" + chr(10)))[1]
(_t / "deployed.sha").unlink()
r.deploy_main(None)
assert not any("push" in c for c in _cmds), _cmds
assert not any("build_talents.py" in c for c in _cmds), _cmds
r.run, r.INTEG, r.RUNS, r.deploy_text = _o
# CI timeout / failed merge (rc 7) -> blocked with the real reason, no resolve round
_n = {"r": 0}
def _res(f): _n["r"] += 1; return True
assert r.integrate_with_resolve(lambda: (7, "CI timed out"), _res, 2) == ("failed", 7, "CI timed out") and _n["r"] == 0
print("ok ci-merge")

# #72 express lane: own extra lane, starts first, may exceed max_core
_e = lambda n, extra=(): I(n, [R, "express", *extra])
assert nums(r.select([I(1, ["in-progress", "pack"]), I(2, ["in-progress", "pack"]), I(3, ["in-progress", "pack"]), _e(4, ["pack"])], 3, 2, 1)) == [4]
assert nums(r.select([I(1, ["in-progress", "pack"]), I(2, ["in-progress", "pack"]), I(3, ["in-progress", "pack"]), _e(4, ["pack"])], 3, 2, 0)) == []   # no express lane configured
assert nums(r.select([I(1, [R, "pack"]), _e(2, ["pack"])], 1, 1, 1)) == [2, 1]      # express first; normal lane still used
assert nums(r.select([I(1, ["in-progress", "pack"]), I(2, ["in-progress", "pack"]), I(3, ["in-progress", "pack"]), _e(4, ["pack"]), _e(5, ["pack"])], 3, 2, 1)) == [4]   # only one express lane
assert nums(r.select([I(1, ["in-progress", "pack", "express"]), _e(2, ["pack"])], 3, 2, 1)) == [2]   # express lane busy: 2 uses a normal slot
assert nums(r.select([_c(1), _c(2), _e(3, ["core"])], 3, 2, 1)) == [3, 1, 2]       # express core first, doesn't use core limit
assert nums(r.select([I(1, ["in-progress", "core"]), I(2, ["in-progress", "core"]), _e(3, ["core"]), _c(4)], 3, 2, 1)) == [3]   # express core despite max_core
assert nums(r.select([_e(1, ["pack", "blocked"]), _e(2, ["pack"], )], 3, 2, 1)) == [2]
assert r.CFG["express_lanes"] >= 1
# #1261: express counts inside the lane number; only break-glass express (config) gets the extra lane and starts at 0 lanes / on a stop
_G = ["P0"]
_ep = lambda n, extra=(): I(n, [R, "express", "pack", *extra])
assert nums(r.select([I(1, ["in-progress", "pack", "express"]), _ep(2)], 1, 1, 4, 0, _G)) == []      # running express fills the lane number
assert nums(r.select([I(1, ["in-progress", "pack", "express"]), _ep(2)], 2, 1, 4, 0, _G)) == [2]     # a free lane is used
assert nums(r.select([I(1, [R, "pack"]), _ep(2)], 2, 1, 4, 0, _G)) == [2, 1]                          # express keeps priority
assert nums(r.select([_ep(1)], 0, 1, 4, 0, _G)) == []                                                 # 0 lanes: express does not start
assert nums(r.select([_ep(1, ["P0"])], 0, 1, 4, 0, _G)) == [1]                                        # break-glass label: still starts
assert nums(r.select([I(1, ["in-progress", "pack"]), _ep(2, ["P0"])], 1, 1, 1, 0, _G)) == [2]         # break-glass uses the extra lane
assert r.stop_filter([{"number": 1, "labels": ["express"]}], {"stop": True, "pct": 50}, _G) == []     # stop: plain express waits
assert len(r.stop_filter([{"number": 1, "labels": ["express", "P0"]}], {"stop": True, "pct": 50}, _G)) == 1
assert r.BREAK_GLASS == ["P0"]
print("ok express")

# runner must not call "python3" directly: on Windows it is only a bash shim / Store alias -> FileNotFoundError after every CI merge (#79, #72, #41)
assert '["python3"' not in (r.HERE / "runner.py").read_text(encoding="utf-8")
print("ok no-python3")
# #65: model from the issue's model:* label
assert r.model_of([]) == "sonnet" and r.model_of(["pack", "P1"]) == "sonnet"     # no label = config default
assert r.model_of(["model:opus"]) == "opus" and r.model_of(["model:haiku", "pack"]) == "haiku"
assert r.model_of(["model:bogus"]) == "sonnet"
assert r.model_of(["model:fable"]) == "claude-fable-5-2"
assert r.model_of(["model:sonnet", "model:opus"]) == "opus"                      # most capable wins if two labels
assert r.reviewer_model(["model:opus"]) == "opus"
assert r.reviewer_model(["model:haiku"]) == r.reviewer_model([]) == r.reviewer_model(["model:fable"]) == "opus"   # #714: always opus
# #714: floors(role, model, effort, labels) table
assert r.floors("reviewer", "sonnet", None, []) == ("opus", "medium")
assert r.floors("reviewer", "sonnet", "low", []) == ("opus", "medium")
assert r.floors("reviewer", "sonnet", "medium", ["model:opus"]) == ("opus", "medium")       # #4806: model:opus alone reviews on medium (docs/agents/models.md)
assert r.floors("reviewer", "opus", None, ["model:opus", "effort:medium"]) == ("opus", "medium") and r.floors("reviewer", "sonnet", None, ["effort:high"]) == ("opus", "high")
assert r.floors("reviewer", "sonnet", "high", ["model:opus"]) == ("opus", "high")             # a higher asked effort is never lowered
assert r.floors("reviewer", "sonnet", None, ["effort:xhigh"]) == ("opus", "high")
assert r.floors("worker", "sonnet", "low") == ("sonnet", "medium")
assert r.floors("worker", "haiku", "high") == ("sonnet", "high") and r.floors("resolver", "haiku")[0] == "sonnet"
assert r.floors("dashboard_ai", "haiku", None) == ("haiku", "medium") and "dashboard_ai" in r.STATUS_ROLES
assert r.floors("resolver", "sonnet") == ("sonnet", "medium") and r.floors("resolver", "opus") == ("opus", "medium")
assert r.floors("tester", None)[0] == "sonnet"
assert r.model_name(["model:fable"]) == "fable" and r.model_name([]) == "sonnet"
# #713: effort label -> level; default medium; never below medium; most capable wins
assert r.effort_of([]) == "medium" and r.effort_of(["pack", "P1"]) == "medium"
assert r.effort_of(["effort:high"]) == "high" and r.effort_of(["effort:xhigh", "model:opus"]) == "xhigh"
assert r.effort_of(["effort:medium", "effort:high"]) == "high"
assert r.effort_of(["effort:low"]) == "medium" and r.effort_of(["effort:bogus"]) == "medium"
assert r.raise_effort("low") == "medium" and r.raise_effort(None) == "medium" and r.raise_effort("max") == "max"
print("ok model labels")

# #133: remote lanes (local_lanes / remote_lanes), remote worker start, results from GitHub
assert r.CFG["local_lanes"] == 0 and r.CFG["remote_lanes"] >= 1 and "max_parallel" not in r.CFG
assert r.total_lanes() == r.CFG["local_lanes"] + r.GOV["floor"]   # no governor.json: the floor, not remote_lanes (#1220); the count is set by the usage governor (#239)
# #5522: the config slots never stop a pass below the governor number (owner 23 Dec: 12)
_many = [{**I(k, [R, "pack"]), "body": "## Acceptance\n- [ ] a\n"} for k in range(1, 16)]
for _n in (10, 12):
    _pc = r.pass_choice(_many, r.CFG["local_lanes"], r.CFG["remote_lanes"], {"lanes": _n, "stop": False}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False)
    assert len(_pc) == _n, ("a pass fills up to the governor number", _n, len(_pc))
print("ok #5522 a pass fills up to the governor number above 6")
ch = [I(1, [R, "pack"]), I(2, [R, "pack"]), I(3, [R, "pack"])]
assert [(i["number"], w) for i, w in r.assign_where(ch, 0, 0, 1, 4)] == [(1, "local"), (2, "remote"), (3, "remote")]
assert [(i["number"], w) for i, w in r.assign_where(ch, 1, 0, 1, 4)] == [(1, "remote"), (2, "remote"), (3, "remote")]   # local busy -> remote
assert [(i["number"], w) for i, w in r.assign_where(ch, 1, 3, 1, 4)] == [(1, "remote")]                                 # one remote slot left
assert r.assign_where(ch, 1, 4, 1, 4) == []                                                                              # all busy
ex = [{"number": 9, "labels": ["express"]}]
assert [(i["number"], w) for i, w in r.assign_where(ex, 1, 4, 1, 4)] == [(9, "remote")]   # #72: express beyond the cap still gets a slot
assert [(i["number"], w) for i, w in r.assign_where(ex, 1, 0, 1, 0)] == [(9, "local")]    # no remote lanes: local
assert r.assign_where([{"number": 9, "labels": []}], 1, 4, 1, 4) == []                    # a normal issue still waits
assert [(i["number"], w) for i, w in r.assign_where(ch, 0, 0, 1, 0)] == [(1, "local")]                                  # no remote lanes configured
p = r.remote_worker_prompt(7, "core", bug=True)
assert "#7" in p and "lane/7" in p and "FLOW.md" in p and "Fixes #7" in p and "gh issue comment 7" in p
assert "RESULT: DONE" in p and "QUESTION:" in p and "diagnosing-bugs" in p
assert "diagnosing-bugs" not in r.remote_worker_prompt(7, "core")
# #297: the cloud prompt ENDS with the mandatory RESULT comment step
assert "LAST STEP (mandatory)" in p and p.rstrip().endswith("not finished until that comment is on the issue.") and p.rindex("RESULT: DONE <PR url>") > p.rindex("gh pr create"), p
assert p.index(r.TOKEN_NOTE) < p.index("LAST STEP (mandatory)")
# #219: Batch:/spec issues follow implement-spec (local and cloud prompts)
assert "implement-spec.md" in r.remote_worker_prompt(7, "core") and "Batch:" in r.remote_worker_prompt(7, "core") and "spec" in r.worker_prompt(7, "core")
assert "implement-spec.md" in r.worker_prompt(7, "core")
for p in (r.worker_prompt(7, "pack"), r.remote_worker_prompt(7, "pack")):   # #187: new tests go into an existing suite, a new suite gets a budget line
    assert "existing suite unless a new one is clearly needed" in p and "oren2/tests/budget.txt" in p
# #1591: before RESULT: DONE the worker lists every Acceptance point with its proof in the PR body and checks that CI calls each new test; an unmet point is said plainly
for p in (r.worker_prompt(7, "pack"), r.remote_worker_prompt(7, "pack")):
    assert "Before RESULT: DONE" in p and "every Acceptance point" in p and "its proof" in p and "in the PR body" in p, p
    assert "each new test is really called by CI" in p and "tools/runner/test_*.py" in p and "oren2/tests/run.sh" in p
    assert "never report an unmet point as met" in p
assert r.ACCEPT in r.worker_prompt(7, "pack") and r.ACCEPT in r.remote_worker_prompt(7, "pack")
assert "issue comments" in r.ACCEPT and "tools/test_projects.py" in r.ACCEPT and "Fixes" in r.ACCEPT     # #2026 F6: the three repeated worker misses behind review FIX verdicts are named in the worker self-check
assert "real request" in r.ACCEPT and "Acceptance point" in r.ACCEPT and "(5, #2026)" in r.ACCEPT     # #2026 F6 round 2: a route/script/secret that works only against a fake is the next repeated review FIX cause
assert "run_tool_tests.py" in r.ACCEPT and "(6, #2026)" in r.ACCEPT and "(7, #2026)" in r.ACCEPT and "real value" in r.ACCEPT     # #2026 F6 round 3: CI red from an existing tools test, and a fix shown only on an assumed input, are the next repeated review RED causes
assert "(8, #2026)" in r.ACCEPT and "every other place" in r.ACCEPT and "(9, #2026)" in r.ACCEPT and "merge --no-edit origin/main" in r.ACCEPT     # #2026 F6 round 4: stale sibling callers/docs left unchanged, and a PR that conflicts with main, are the next repeated review FIX causes
assert "(10, #2026)" in r.ACCEPT and "Fixes <repo from projects.toml>#" in r.ACCEPT and "mergeable" in r.ACCEPT and "stacked" in r.ACCEPT     # #2026 F6 round 5: pre-check FIX still fires for a missing Fixes line (stacked PR) and a conflict that appears after the push
assert "(11, #2026)" in r.ACCEPT and "vanished" in r.ACCEPT and "(12, #2026)" in r.ACCEPT and "both halves" in r.ACCEPT and "known lines" in r.ACCEPT     # #2026 F6 round 6: a shortened/rewritten text that dropped an old rule clause, an Acceptance sentence tested on one half only, and a parser that reads the output loosely are the next repeated review FIX/RED causes
assert "(13, #2026)" in r.ACCEPT and "real path" in r.ACCEPT and "does not exist" in r.ACCEPT and "(14, #2026)" in r.ACCEPT and "replace Acceptance points" in r.ACCEPT and "CI " in r.ACCEPT     # #2026 F6 round 7: new code only unit-tested and never wired (3777, 3788), a comment naming missing code, a stale test of a removed behaviour, and an Acceptance list replaced by a later comment (3760) are the next repeated review FIX/RED causes
# #1591: reviewer prompt unchanged (no new worker rule leaks into it)
for p in (r.review_prompt(7, 9), r.remote_review_prompt(7, 9)):
    assert "Before RESULT: DONE" not in p and "really called by CI" not in p
assert "docs/agents/skills/diagnosing-bugs.md" in r.remote_worker_prompt(7, "core", bug=True) and "docs/agents/skills/diagnosing-bugs.md" in r.worker_prompt(7, "core", bug=True)
import recover as _rc; assert "docs/agents/skills/writing-for-agents.md" in _rc.INBOX_PROMPT
print("ok #219 skill docs")
# wait_remote polls GitHub state (no herdr screen) until a final state
seq = iter([{"state": "working"}, {"state": "working"}, {"state": "done", "line": "RESULT: DONE x", "pr": {"number": 9}}])
t = [0]
def sl(s): t[0] += s
res = r.wait_remote(lambda: next(seq), sl, lambda: t[0], 3600, 30)
assert res["state"] == "done" and t[0] == 60
t[0] = 0
res = r.wait_remote(lambda: {"state": "working"}, sl, lambda: t[0], 100, 30)
assert res["state"] == "timeout"
assert r.wait_remote(lambda: {"state": "question", "line": "QUESTION: a or b?"}, sl, lambda: 0, 100, 30)["state"] == "question"
# a started remote issue records where=remote in stats
import json as _j
r.RUNS = _P(tempfile.mkdtemp(prefix="runs-test133-"))   # #4298: never inside the repo (test_game_health_privacy scans it in parallel)
r.stat(5, "core", "start", where="remote")
ev = _j.loads((r.RUNS / "stats.jsonl").read_text().splitlines()[-1]); assert ev["where"] == "remote"
import shutil as _sh; _sh.rmtree(r.RUNS)
# remote_worker(): start via remote.py, poll GitHub, map to RESULT line; fake remote + fake gh
calls = []
def fake_start(n, task, cwd): calls.append(("start", n, task)); return {"ok": True, "session": "session_x", "url": "https://claude.ai/code/session_x"}
res = r.remote_worker(7, "pack", False, fake_start, lambda: {"state": "done", "line": "RESULT: DONE https://p", "pr": {"number": 3}}, lambda s: None, lambda: 0, 60, 30)
assert res == "RESULT: DONE https://p" and calls[0][0] == "start" and calls[0][1] == 7 and "lane/7" in calls[0][2]
try: r.remote_worker(7, "pack", False, lambda n, t, cwd: {"ok": False, "error": "403"}, lambda: {"state": "working"}, lambda s: None, lambda: 0, 60, 30); assert False, "no Refused"
except r.Refused as e: assert "403" in str(e)                       # #137: a refused start is not STUCK: the caller falls back / waits
res = r.remote_worker(7, "pack", False, fake_start, lambda: {"state": "question", "line": "QUESTION: x?"}, lambda s: None, lambda: 0, 60, 30)
assert res == "QUESTION: x?"
kept = []
r.remote_worker(7, "pack", False, fake_start, lambda: {"state": "done", "line": "RESULT: DONE"}, lambda s: None, lambda: 0, 60, 30, on_start=kept.append)
assert kept and kept[0]["session"] == "session_x"                  # #134: the session id is kept for the FIX round
print("ok remote lanes")

# #134: remote reviewer = a cloud session; its VERDICT comes from a PR comment
_rp = r.remote_review_prompt(7, 9, "button crashes")
assert "PR #9" in _rp and "#7" in _rp and "gh pr comment 9" in _rp and "gh pr diff 9" in _rp and "own line" in _rp
assert "VERDICT: PASS-NOTES" in _rp and "VERDICT: PURPLE" in _rp and "RED" in _rp and "button crashes" in _rp   # same four colours + round-2 rule
assert "C:/work" not in _rp and "Change NO files" in _rp                                                           # cloud: no local paths, read-only
starts = []
def _st(n, task, cwd): starts.append(task); return {"ok": True, "session": "session_rv", "url": "https://claude.ai/code/session_rv"}
seq = iter([{"state": "working"}, {"state": "done", "line": "VERDICT: FIX no test", "body": "x\nVERDICT: FIX no test\n"}])
assert r.remote_review(7, 9, "", _st, lambda: next(seq), lambda s: None, lambda: 0, 3600, 60) == ("x\nVERDICT: FIX no test\n", "VERDICT: FIX no test")
assert "gh pr comment 9" in starts[-1]
rv, v = r.remote_review(7, 9, "", lambda n, t, c: {"ok": False, "error": "403"}, lambda: {"state": "working"}, lambda s: None, lambda: 0, 60, 30)
assert v == "" and "403" in rv
# #322: a cloud reviewer that fails to start is retried after 60 s, then 300 s; then no verdict with the real error
_sl, _n = [], [0]
def _flaky(n, t, c):
    _n[0] += 1
    return {"ok": False, "error": "Cloud session create failed: timeout of 15000ms exceeded"} if _n[0] == 1 else _st(n, t, c)
rv, v = r.remote_review(7, 9, "", _flaky, lambda: {"state": "done", "line": "VERDICT: PASS", "body": "VERDICT: PASS\nTOKENS: input=7 output=2 cache_read=30"}, _sl.append, lambda: 0, 60, 30)
assert v == "VERDICT: PASS" and _n[0] == 2 and _sl == [60], (rv, v, _n, _sl)     # fails once, then succeeds -> review runs
_sl, _n = [], [0]
def _dead(n, t, c): _n[0] += 1; return {"ok": False, "error": "timeout of 15000ms exceeded"}
rv, v = r.remote_review(7, 9, "", _dead, lambda: {"state": "working"}, _sl.append, lambda: 0, 60, 30)
assert v == "" and _n[0] == 3 and _sl == [60, 300], (_n, _sl)
assert "timeout of 15000ms exceeded" in rv and "3 tries" in rv, rv                 # the real error for the orchestrator
t[0] = 0
rv, v = r.remote_review(7, 9, "", _st, lambda: {"state": "working"}, sl, lambda: t[0], 120, 60)
assert v == "" and "no VERDICT" in rv                                                # silent reviewer -> no verdict -> runner blocks
assert r.parse_verdict(r.remote_review(7, 9, "", _st, lambda: {"state": "done", "line": "VERDICT: PURPLE a or b? merge-safe", "body": ""},
                                       lambda s: None, lambda: 0, 60, 30)[1]) == ("purple", "a or b?", "merge-safe")
# FIX: sent to the worker's session; send fails / no session -> a new cloud fix session (with the branch to check out)
sent, starts[:] = [], []
done = lambda: {"state": "done", "line": "RESULT: DONE https://p"}
assert r.remote_fix(7, "session_w", "VERDICT: FIX no test", lambda s, x: sent.append((s, x)) or {"ok": True}, _st, done, lambda s: None, lambda: 0) == "RESULT: DONE https://p"
assert sent[0][0] == "session_w" and "no test" in sent[0][1] and "lane/7" in sent[0][1] and "RESULT: DONE" in sent[0][1] and not starts
kept = []
assert r.remote_fix(7, "session_w", "FIX x", lambda s, x: {"ok": False}, _st, done, lambda s: None, lambda: 0, on_start=kept.append) == "RESULT: DONE https://p"
assert len(starts) == 1 and "git checkout lane/7" in starts[0] and kept[0]["session"] == "session_rv"
assert r.remote_fix(7, "", "FIX x", lambda s, x: 1 / 0, _st, done, lambda s: None, lambda: 0) == "RESULT: DONE https://p"   # no session: no send
assert r.remote_fix(7, "", "FIX x", None, lambda n, t, c: {"ok": False, "error": "limit"}, done, lambda s: None, lambda: 0).startswith("RESULT: STUCK")
t[0] = 0
assert "silent" in r.remote_fix(7, "s", "FIX x", lambda s, x: {"ok": True}, _st, lambda: {"state": "working"}, sl, lambda: t[0], 120, 60)
assert r.remote_fix(7, "s", "FIX x", lambda s, x: {"ok": True}, _st, lambda: {"state": "question", "line": "QUESTION: a?"}, sl, lambda: 0) == "QUESTION: a?"
# process_locked: remote issues use the cloud reviewer and cloud fix; local ones keep the herdr agent
_pl = (r.HERE / "runner.py").read_text(encoding="utf-8").split("def process_locked", 1)[1].split("def close_windows", 1)[0]
assert "fresh_remote().review_status(pr, since=s)" in _pl and "remote_fix(" in _pl and 'agent(f"review-{n}"' in _pl
assert _pl.index('if where == "remote": prep_worktree()') > _pl.index("remote_fix(")          # worktree made after the last cloud fix
print("ok #134 remote reviewer")
# #175: voice pregen runs in the background AFTER the merge lock, one at a time, never blocking an issue
import os as _os
class _P:
    def __init__(self, *a, **k): self.pid = _os.getpid(); _P.calls.append(a[0]); _P.kw = k
_P.calls = []
r.RUNS.mkdir(exist_ok=True); (r.RUNS / "pregen.lock").unlink(missing_ok=True)
_old = r.CFG.get("pregen"); _oldci = r.CFG.get("deploy_in_ci")
# #325: CI deploys + pregens, so the PC never does: 'off' unless deploy_in_ci = false AND pregen = true
r.CFG["pregen"] = True; r.CFG.pop("deploy_in_ci", None); assert r.start_pregen(popen=_P) == "off" and _P.calls == []
r.CFG["deploy_in_ci"] = True; assert r.start_pregen(popen=_P) == "off" and _P.calls == []
r.CFG["deploy_in_ci"] = False
# #325: under tests (OREN_TEST=1 or a temp RUNS) a real Popen is never used
assert os.environ.get("OREN_TEST") == "1" and r.start_pregen() == "off (test)" and _pregen_popens == []
os.environ.pop("OREN_TEST"); assert r.start_pregen() == "off (test)" and _pregen_popens == []   # RUNS is a temp dir
os.environ["OREN_TEST"] = "1"
assert r.start_pregen(popen=_P) == "started" and _P.calls == [r.pregen_cmd()]
# #325: no visible console: CREATE_NO_WINDOW on Windows and never DETACHED_PROCESS (a detached node gives each child its own window)
assert _P.kw["creationflags"] & 0x00000008 == 0 and (_P.kw["creationflags"] & 0x08000000) == (r.no_window() & 0x08000000)
assert r.start_pregen(popen=_P) == "already running" and len(_P.calls) == 1      # lock holds our (live) pid
(r.RUNS / "pregen.lock").unlink(missing_ok=True)
r.CFG["pregen"] = False; assert r.start_pregen(popen=_P) == "off"
# #301: a pregen failure is a note, never a block: nothing in start_pregen may raise (lock check, log file, Popen)
r.CFG["pregen"] = True; (r.RUNS / "pregen.lock").unlink(missing_ok=True)
def _boom(*a, **k): raise TimeoutError("pregen.js 1800")
assert r.start_pregen(popen=_boom).startswith("failed:")
_hb = r.FileLock.held_by_other; r.FileLock.held_by_other = lambda self: _boom()
assert r.start_pregen(popen=_P).startswith("failed:")
r.FileLock.held_by_other = _hb
assert r.pregen_note("started") == "" and r.pregen_note("off") == "" and r.pregen_note("already running") == ""
assert r.pregen_note("failed: x").startswith(" Note: voice pregen did not start (failed: x)")
r.CFG["pregen"] = _old
if _oldci is None: r.CFG.pop("deploy_in_ci", None)
else: r.CFG["deploy_in_ci"] = _oldci
# #301: no code path waits on pregen: pregen_cmd is only used by the detached Popen, and its result only becomes a note
# #1127: behaviour, not source strings: the close comment carries the deploy text, the pregen note only on a failure, then the proof
assert r.merge_close_text("deployed https://x", "started", " LIVE: ok") == f"Merged to {r.BRANCH}, tests green, deployed https://x. LIVE: ok"
assert "voice pregen did not start (failed: x)" in r.merge_close_text("deployed https://x", "failed: x", "")
assert "pregen" not in r.merge_close_text("deployed https://x", "off", "")
# a bad CFG (not a dict) inside start_pregen is a note, never a raise into process()
_cfg0 = r.CFG
class _BadCfg(dict):
    def get(self, *a): raise RuntimeError("cfg")
r.CFG = _BadCfg()
try: assert r.start_pregen().startswith("failed:")
finally: r.CFG = _cfg0
# #1127: red escalation counts FIX_ROUNDS (not the reviews it holds: an auto-resume holds fewer) and says when reviews are missing
_esc = r.red_escalation(7, ["r1"])
assert f"RED after {r.FIX_ROUNDS} fix rounds" in _esc and "this run only" in _esc
assert "this run only" not in r.red_escalation(7, ["a"] * (r.FIX_ROUNDS + 1))
# #1127 note 6 is moot: a remote fix round opens a new session only when the rung changed (up); the model is then passed even when only the
# EFFORT rose (a running session cannot change its effort): last round, opus-medium -> opus-high keeps model=opus, so a new session opens
_wm, _we = r.MODEL_IDS["opus"], "medium"
_fm, _fe = r.fix_rung(r.FIX_ROUNDS, _wm, _we)
assert _fm == _wm and _fe != _we and (_fm, _fe) != (_wm, _we)
_kw, _sent = [], []
r.remote_fix(7, "session_w", "FIX x", lambda s, x: _sent.append(x) or {"ok": True}, lambda n, t, c, **k: _kw.append(k) or {"ok": True},
             lambda: {"state": "done", "line": "RESULT: DONE https://p"}, lambda s: None, lambda: 0, model=_fm)
assert _kw == [{"model": _wm}] and not _sent                  # a new session at the higher effort, the old session is not used
assert "model=fm if up else None" in (r.HERE / "runner.py").read_text(encoding="utf-8")      # the caller passes the rung's model whenever the rung changed
_src = (r.HERE / "runner.py").read_text(encoding="utf-8")
_blk = _src.split('with FileLock("integrate", wait=True, note=f"#{n} deploy"):\n            stat(n, lane, "merged"', 1)[1].split("\n        m = sync_main", 1)[0]
assert "pregen.js" not in _src.split("def deploy_text", 1)[1].split("def pregen_cmd", 1)[0] and "start_pregen(log)" in _blk
print("ok pregen outside the merge lock")
# #166: merge straight on green; update the branch only on a real conflict; lock only around `gh pr merge`
_src = (r.HERE / "runner.py").read_text(encoding="utf-8")
_ci = (r.HERE / "merge.py").read_text(encoding="utf-8").split("def ci_integrate", 1)[1]      # #5713
assert "mech_update" in _ci and "FileLock" not in _ci          # #185: no lock for merging (GitHub merges); deploy keeps its lock
_ib = (r.HERE / "merge.py").read_text(encoding="utf-8").split("def merge_round(", 1)[1].split("\ndef ", 1)[0]      # #5713
assert _ib.index("kind[\"ci\"] = rc == 6") < _ib.index("FileLock(\"integrate\"")   # CI path takes no lock; only the fallback does
print("ok #166 merge on green, lock only around gh pr merge")
# #181 merge lock watch: the lock says who/why/since; dead holders cleared; held > 20 min -> alarm
r.RUNS.mkdir(exist_ok=True)
_lk = r.FileLock("test181", note="#5 deploy"); _lk.path.unlink(missing_ok=True)
with _lk:
    _i = _lk.info()
    assert _i[0] == _os.getpid() and _i[1] == "#5 deploy" and abs(_i[2] - __import__("time").time()) < 5, _i
assert _lk.info() is None
_lk.path.write_text("999999999", encoding="utf-8")                      # old pid-only file, dead pid
assert _lk.info()[:2] == (999999999, "") and not _lk.held_by_other()
_lk.path.unlink(missing_ok=True)
_t = 10_000.0
assert W.lock_alarm(None, True, _t) is None
assert W.lock_alarm((7, "#1 CI merge", _t - 5 * 60), True, _t) is None                   # 5 min: fine
_a = W.lock_alarm((7, "#122 deploy", _t - 31 * 60), True, _t, [167, 176])
assert _a[0] == "alarm" and "31 min" in _a[1] and "#122 deploy" in _a[1] and "#167, #176" in _a[1], _a
assert W.lock_alarm((7, "#1 CI merge", _t - 60), False, _t)[0] == "clear"
print("ok merge lock watch")

# #149: four review colours. GREEN pass / BLUE pass-with-notes / PURPLE owner question / RED fix
assert r.parse_verdict("VERDICT: PASS") == ("pass", "", "")
assert r.parse_verdict("VERDICT: PASS-NOTES rename x; add test y") == ("notes", "rename x; add test y", "")
assert r.parse_verdict("VERDICT: FIX button crashes: no test") == ("fix", "button crashes: no test", "")
assert r.parse_verdict("VERDICT: PURPLE should the kid hear a or b? merge-safe") == ("purple", "should the kid hear a or b?", "merge-safe")
assert r.parse_verdict("VERDICT: PURPLE should it speak? hold") == ("purple", "should it speak?", "hold")
assert r.parse_verdict("VERDICT: PURPLE should it speak?") == ("purple", "should it speak?", "hold")   # no flag: safe default = hold
assert r.parse_verdict("") == ("none", "", "") and r.parse_verdict("VERDICT: MAYBE") == ("none", "", "")
assert r.find_marker("● VERDICT: PURPLE a or b? hold\n", "VERDICT:") == "VERDICT: PURPLE a or b? hold"   # ' or ' in a question is fine for VERDICT
assert r.find_marker("❯ end with `VERDICT: PASS`, `VERDICT: PASS-NOTES <list>` ...\n", "VERDICT:") == ""
assert r.polish_lines("a; b ;", 5) == ["- a (PR #5)", "- b (PR #5)"]
assert r.polish_title("pack") == "Polish backlog (pack)"
# round 2 checks only the round-1 RED points; FIX only for RED reasons
_p = r.review_prompt(7, 9, round1="button crashes")
assert "button crashes" in _p and "ONLY" in _p
assert "VERDICT: PASS-NOTES" in r.review_prompt(7, 9) and "VERDICT: PURPLE" in r.review_prompt(7, 9) and "RED" in r.review_prompt(7, 9)
# #2998: a bare `VERDICT: GREEN` is a PASS; GREEN with text or any other word is not; the prompts say write PASS, never the colour name
assert r.parse_verdict("VERDICT: GREEN") == ("pass", "", "") and r.parse_verdict("  VERDICT:  GREEN  ") == ("pass", "", "")
assert r.parse_verdict("VERDICT: GREEN looks fine")[0] == "none" and r.parse_verdict("VERDICT: GREENISH")[0] == "none" and r.parse_verdict("VERDICT: BLUE")[0] == "none"
for _pp in (r.review_prompt(7, 9), r.review_prompt(7, 9, round1="x"), r.rereview_prompt(7, 9, "a" * 40, "b" * 40)):
    assert "never the colour name" in _pp, _pp
# #2998 (8 Dec, issue 3027): the cloud prompts say the last line starts with one of the four words and never with a colour name
_four = "starts with VERDICT: PASS, PASS-NOTES, PURPLE or FIX and never with a colour name"
for _pp in (r.review_prompt(7, 9), r.remote_review_prompt(7, 9), r.api_review_prompt(7, 9), r.remote_review_prompt(7, 9, round1="x"), r.rereview_prompt(7, 9, "a" * 40, "b" * 40)):
    assert _four in _pp, _pp[-600:]
assert r.FIX_ROUNDS == 2          # one more fix round before blocking (2 fixes, 3 reviews)
print("ok #149")
# #149: no screenshots when no oren2/ file changed
assert "no oren2/ file changed" in r.worker_prompt(7, "pack", "") and "no oren2/ file changed" in r.review_prompt(7, 9)
print("ok skip screenshots")
# Code Mode trial: every 3rd issue number; 0 = off
_cm = r.CFG.get("code_mode_every")
r.CFG["code_mode_every"] = 3; assert [n for n in range(1, 10) if r.code_mode(n)] == [3, 6, 9]
r.CFG["code_mode_every"] = 0; assert not any(r.code_mode(n) for n in range(1, 10))
r.CFG["code_mode_every"] = _cm
assert '"CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1"] if code_mode(n)' in (r.HERE / "runner.py").read_text(encoding="utf-8")
print("ok code mode trial")
# batch skill: workers may use sub-agents; the worker prompt knows batch issues
assert "Agent" in r.WORKER_TOOLS
assert "Batch:" in r.worker_prompt(7, "core") and "sub-agents" in r.worker_prompt(7, "core")
assert (r.HERE.parent.parent / ".claude" / "skills" / "batch" / "SKILL.md").exists()
print("ok batch skill")
# #225 watch the checker: idle orchestrator + reviews waiting -> nudge, then escalate after 30 min
import calendar as _c2
_n = _c2.timegm((2026, 11, 26, 10, 0, 0, 0, 0, 0))
_g = [{"conclusion": "SUCCESS"}]
_prs = [{"number": 213, "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:40:00Z"},                      # waits 20 min
        {"number": 214, "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:55:00Z"},                      # 5 min: too new
        {"number": 215, "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z", "autoMergeRequest": {}},  # already set
        {"number": 216, "statusCheckRollup": [{"status": "IN_PROGRESS"}], "updatedAt": "2026-11-26T09:00:00Z"},  # not green
        {"number": 180, "isDraft": True, "statusCheckRollup": _g, "updatedAt": "2026-11-26T08:00:00Z"}]
assert W.waiting_reviews(_prs, _n) == [213], W.waiting_reviews(_prs, _n)
_st = {"nudged": 0.0, "first": 0.0, "escalated": 0.0}
assert W.orch_decision("working", [213], _st, _n) == "reset" and W.orch_decision("done", [], _st, _n) == "reset"
assert W.orch_decision("done", [213], _st, _n) == "nudge"
_st.update(nudged=_n, first=_n)
assert W.orch_decision("done", [213], _st, _n + 5 * 60) is None                 # nudged 5 min ago
assert W.orch_decision("done", [213], _st, _n + 11 * 60) == "nudge"
assert W.orch_decision("done", [213], _st, _n + 31 * 60) == "escalate"
_st["escalated"] = _n + 31 * 60
assert W.orch_decision("done", [213], _st, _n + 40 * 60) == "nudge"              # no second escalation within 2 h
print("ok watch the checker")
# #1165: a PR held on an owner gate (PR or issue labelled blocked) with a PASS on its run is not "waiting for review": no nudge
_held = [{"number": 1055, "headRefName": "lane/1033", "body": "", "labels": [], "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z"},   # issue blocked + PASS
         {"number": 1056, "headRefName": "lane/1034", "body": "", "labels": [{"name": "blocked"}], "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z"},  # PR labelled blocked + PASS
         {"number": 1057, "headRefName": "lane/1035", "body": "", "labels": [], "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z"},   # blocked issue, no PASS yet
         {"number": 1058, "headRefName": "lane/1036", "body": "", "labels": [], "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z"}]   # not blocked
assert W.held_prs(_held, parked={1033, 1035}, passed={1033, 1034, 1036}) == {1055, 1056}, W.held_prs(_held, {1033, 1035}, {1033, 1034, 1036})
assert [n for n in W.waiting_reviews(_held, _n) if n not in W.held_prs(_held, {1033, 1035}, {1033, 1034, 1036})] == [1057, 1058]
# #1165 real #1055 case: blocked, PASS on the head, then auto-resume made a newer run without a PASS -> still held
_ev55 = [{"ts": 1, "issue": 1033, "event": "start"}, {"ts": 2, "issue": 1033, "event": "review_pass"}, {"ts": 3, "issue": 1033, "event": "start"}]
assert W.review_passed({1033}, _ev55) == set() and W.review_passed({1033}, _ev55, ever=True) == {1033}
assert W.held_prs(_held, {1033}, W.review_passed({1033}, _ev55, ever=True)) == {1055}
# #1165: the escalation never writes to the owner questions issue
_src = open(W.__file__).read(); _esc = _src[_src.index('elif act == "escalate"'):_src.index("# ---------- #1093")]
assert "OWNER_ISSUE" not in _esc and '"issue", "comment"' not in _esc
# #471: a PR whose issue has a live run-<n> is the runner's (it reviews/merges it): the #225 nudge must not list it
_ts = [{"name": "run-463", "state": "live"}, {"name": "run-500", "state": "finished"}, {"name": "run-470", "state": "live"},
       {"name": "issue-213", "state": "live"}]
_own = [{"number": 464, "headRefName": "lane/463", "body": ""},                                   # live run, lane branch
        {"number": 465, "headRefName": "claude/x-1", "body": "Fixes #470"},                       # live run, cloud branch + Fixes line
        {"number": 466, "headRefName": "lane/500", "body": "Fixes #500"},                         # run finished -> nobody owns it
        {"number": 213, "headRefName": "lane/213", "body": ""},                                   # no run-213 (only its issue window)
        {"number": 467, "headRefName": "claude/y", "body": "Fixes #4630"}]                         # #4630 is not #463
assert W.run_owned(_own, _ts) == {464, 465}, W.run_owned(_own, _ts)
assert W.run_owned(_own, _ts, parked={463}) == {465}                                              # parked/blocked run: back to the orchestrator
assert W.run_owned(_own, []) == set()
_calls = []
_saved = W.R.hc_json, W.R.gh, W.alarm, dict(W._orch)       # #2633: windows() is never called here (ts is passed); _orch is restored below
_gh_calls = []
W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
W.R.gh = lambda *a, **k: (_gh_calls.append(a), (0, _json.dumps([dict(p, statusCheckRollup=_g, updatedAt="2026-11-26T09:00:00Z") for p in _own])) if a[:2] == ("pr", "list") else (0, "[]"))[1]
W.alarm = lambda rule, subj, text, info=False: _calls.append(text)     # #844: the nudge goes through the alarm router
W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
try: W.orch_idle_tick(now=_n, ts=_ts)
finally: W.R.hc_json, W.R.gh, W.alarm = _saved[:3]; W._orch.clear(); W._orch.update(_saved[3])
assert len(_calls) == 1 and "#466" in _calls[0] and "#213" in _calls[0] and "#464" not in _calls[0] and "#465" not in _calls[0], _calls
assert any(c[:2] == ("issue", "list") for c in _gh_calls), "a live run-<n> exists: the blocked-issue list is read"
# #2633: no live run (and no lock) -> the blocked-issue gh call is skipped
_gh_calls.clear(); _lk0 = W.locked_issues; W.locked_issues = lambda: set()
W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
W.R.gh = lambda *a, **k: (_gh_calls.append(a), (0, "[]"))[1]
try: W.orch_idle_tick(now=_n, ts=[{"name": "run-500", "state": "finished"}])
finally: W.R.hc_json, W.R.gh, W.locked_issues = _saved[0], _saved[1], _lk0
assert not any(c[:2] == ("issue", "list") for c in _gh_calls), _gh_calls
# #2633 review fix: no live run, but a PR whose issue has a review PASS and is labelled blocked (owner-gated) stays held: the blocked list IS read, no nudge (#1165)
_rp0 = W.review_passed
def _tick700(blocked):
    _calls.clear(); _gh_calls.clear(); W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
    W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
    _pr700 = [{"number": 700, "headRefName": "lane/700", "body": "", "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z"}]
    def _gh(*a, **k):
        _gh_calls.append(a)
        if a[:2] == ("pr", "list"): return 0, _json.dumps(_pr700)
        return 0, _json.dumps([{"number": 700, "labels": [{"name": "blocked"}]}] if (a[:2] == ("issue", "list") and blocked) else [])
    W.R.gh = _gh; W.review_passed = lambda nums, events=None, ever=False: {700} & set(nums)
    W.alarm = lambda rule, subj, text, info=False: _calls.append(text)
    try: W.orch_idle_tick(now=_n, ts=[])
    finally: W.R.hc_json, W.R.gh, W.review_passed, W.alarm = _saved[0], _saved[1], _rp0, _saved[2]
try:
    W.locked_issues = lambda: set()
    _tick700(True)
    assert any(c[:2] == ("issue", "list") for c in _gh_calls) and not _calls, (_gh_calls, _calls)
    _tick700(False)                                   # control: not blocked -> it is waiting for a review -> nudge (the test can tell the two apart)
    assert len(_calls) == 1 and "#700" in _calls[0], _calls
finally: W.locked_issues = _lk0; W._orch.clear(); W._orch.update(_saved[3])
# #765: cloud run = no run-<n> window, but issue-<n>.lock held by a live pid -> PR not listed
assert W.run_owned(_own, _ts, locked={213}) == {464, 465, 213}, W.run_owned(_own, _ts, locked={213})
assert W.run_owned(_own, [], locked={500}) == {466} and W.run_owned(_own, [], locked={500}, parked={500}) == set()
import tempfile as _tf, os as _os
_runs0 = W.R.RUNS
W.R.RUNS = Path(_tf.mkdtemp())
(W.R.RUNS / "issue-213.lock").write_text(str(_os.getpid()) + "\n")       # live pid
(W.R.RUNS / "issue-466.lock").write_text("99999999\n")                    # dead pid
try: assert W.locked_issues() == {213}, W.locked_issues()
finally: W.R.RUNS = _runs0
print("ok #471 nudge skips PRs owned by a live run")
# #542: PRs only the owner merges (owner-merge / no-automerge) are not nudged; owner-merge open 12 h -> ONE owner note (owner_q)
_lb = lambda *ns: [{"name": x} for x in ns]
_om = [{"number": 531, "title": "CLAUDE.md rule", "labels": _lb("owner-merge"), "createdAt": "2026-11-25T20:00:00Z"},   # 14 h
       {"number": 532, "title": "keep", "labels": _lb("no-automerge"), "createdAt": "2026-11-25T20:00:00Z"},           # no note
       {"number": 533, "title": "young", "labels": _lb("owner-merge"), "createdAt": "2026-11-26T00:00:00Z"},           # 10 h: too new
       {"number": 534, "title": "normal", "labels": [], "createdAt": "2026-11-25T20:00:00Z"}]
assert W.waiting_reviews([dict(p, statusCheckRollup=_g, updatedAt="2026-11-26T09:00:00Z") for p in _om], _n) == [534]
# #1708: a Tier R PR with a review PASS on its CURRENT head waits for the owner / the runner's integrate step, never for a review (card or not)
_cm = lambda body, at: {"body": body, "createdAt": at}
_tr = [dict(p, statusCheckRollup=_g, updatedAt="2026-11-26T09:00:00Z", commits=[{"committedDate": "2026-11-26T08:00:00Z"}]) for p in (
       {"number": 701, "labels": _lb("owner-merge"), "comments": [_cm("VERDICT: PASS", "2026-11-26T08:30:00Z")]},          # label + PASS on head
       {"number": 702, "labels": [], "comments": [_cm("VERDICT: PASS-NOTES a; b", "2026-11-26T08:30:00Z")]},              # Tier R by issue/path (tier_r set) + PASS-NOTES
       {"number": 703, "labels": [], "comments": [_cm("VERDICT: PASS", "2026-11-26T08:30:00Z")]},                          # plain PASS, not Tier R: the runner merges it, still counted
       {"number": 704, "labels": [], "comments": [_cm("VERDICT: PASS", "2026-11-26T07:00:00Z")]},                          # PASS on an OLDER head, not Tier R
       {"number": 705, "labels": [], "comments": [_cm("VERDICT: RED fix x", "2026-11-26T08:30:00Z")]})]                    # RED: not a PASS
assert W.reviewed_pass(_tr[0]) and W.reviewed_pass(_tr[1]) and not W.reviewed_pass(_tr[3]) and not W.reviewed_pass(_tr[4])
assert W.waiting_reviews(_tr, _n, tier_r={702, 704}) == [703, 704, 705], W.waiting_reviews(_tr, _n, tier_r={702, 704})
assert W.waiting_reviews([dict(_tr[3], labels=_lb("no-automerge"))], _n, tier_r={704}) == []                # owner-only label: never a review nudge (#542)
print("ok #1708 reviewed Tier R PR is not waiting for review")
# #2002: a PASS on the current head + Tier R by path / issue label gives no idle alarm even when an issue label read fails; old head or no PASS still does
_pw = lambda p, f=lambda n: ["P2"]: W.pass_waits_for_owner(p, f)
_ptier = lambda p: {p["number"]} if W.reviewed_pass(p) and _pw(p) else set()
_p1 = dict(_tr[2], body="Fixes #1", files=[{"path": "tools/runner/merge_ok.py"}])        # Tier R by path
assert _pw(_p1) and _pw(_p1, lambda n: None), "path is judged even when the issue label read fails"
assert _pw(dict(_tr[2], body="Fixes #1"), lambda n: ["owner-merge"]) and _pw(dict(_tr[2], body="Fixes #1"), lambda n: None)
assert not _pw(dict(_tr[2], body="Fixes #1")), "a plain PR is not owner-only"
assert W.waiting_reviews([_p1], _n, tier_r=set()) == [703] and W.waiting_reviews([_p1], _n, tier_r=_ptier(_p1)) == [], "PASS-reviewed Tier R PR: no alarm"
_p2 = dict(_tr[3], body="Fixes #1", files=[{"path": "tools/runner/merge_ok.py"}])        # PASS on an OLD head
assert W.waiting_reviews([_p2], _n, tier_r=_ptier(_p2)) == [704], "moved head, no new review: still counted"
print("ok #2002 owner-only PASS PR is not an idle alarm")
# #3065: a PR whose current head has a VERDICT: FIX is not waiting for a review. Queued fix -> silent; no queued fix -> "waiting for a fix"
_fx = lambda n, body, at, head="2026-11-26T08:00:00Z", **k: dict({"number": n, "labels": [], "statusCheckRollup": _g, "updatedAt": "2026-11-26T09:00:00Z", "body": f"Fixes #{n}",
      "commits": [{"committedDate": head}], "comments": [_cm(body, at)]}, **k)
_f1 = _fx(801, "VERDICT: FIX do x", "2026-11-26T08:30:00Z")                       # FIX on the current head
_f2 = _fx(802, "VERDICT: FIX do x", "2026-11-26T07:30:00Z")                       # new head after the FIX, no verdict yet
assert W.reviewed_fix(_f1) and not W.reviewed_fix(_f2)
assert W.waiting_reviews([_f1], _n, queued_fix={801}) == [], "FIX + queued fix: not waiting for a review"
assert W.waiting_reviews([_f2], _n, queued_fix={802}) == [802], "new head, no verdict: listed again"
assert W.waiting_reviews([_f1], _n, queued_fix=set()) == [], "FIX, no queued fix: not a review wait either"
assert W.waiting_fixes([_f1], _n, queued_fix=set()) == [801], "FIX, no queued fix: waits for a fix"
assert W.waiting_fixes([_f1], _n, queued_fix={801}) == [] and W.waiting_fixes([_f2], _n, queued_fix=set()) == []
print("ok #3065 FIX verdict on the head is not a review wait")
import tempfile as _tf
# #3662: PASS + approver REJECT on the CURRENT head is not a review wait; no verdict / old head / unreadable stays reported
_ah = "c" * 40
_ap = lambda n, **k: dict(_fx(n, "VERDICT: PASS-NOTES x", "2026-11-26T08:30:00Z"), headRefOid=_ah, headRefName=f"lane/{n}", **k)
_a1, _a2 = _ap(901), _ap(902)
_a3 = dict(_fx(903, "VERDICT: PASS", "2026-11-26T07:00:00Z"), headRefOid=_ah, headRefName="lane/903")   # PASS on an older head: no PASS now
_code0 = W.R._approver_code; _reads = []
W.R._approver_code = lambda pr, sha, issues: "" if pr == 902 else "0123456789abcdef"                     # 902: no approver run for the head
def _rd(pr, sha, issues): _reads.append(pr); return "rejected"
try:
    assert W.approver_rejected_prs([_a1, _a2], [901, 902], _rd) == {901}, "REJECT on this head: hidden"
    assert _reads == [901], _reads                                                                         # read only where an approver run exists
    assert W.approver_rejected_prs([_a1], [901], lambda *a: "approved") == set() and W.approver_rejected_prs([_a1], [901], lambda *a: "") == set()   # an older-head REJECT reads as '' for this head
    assert W.approver_rejected_prs([_a3], [903], _rd) == set(), "no PASS on the current head: still reported"
    def _boom(*a): raise OSError("gh down")
    assert W.approver_rejected_prs([_a1], [901], _boom) == set(), "unreadable verdict: as today, no crash"
    assert W.approver_rejected_prs([_a1], [], _rd) == set()
    _calls = []; _sv = W.R.hc_json, W.R.gh, W.alarm, W.R._approver_stuck; _pw0, _nh0 = W.pass_waits_for_owner, W.NUDGED_HEADS
    W.pass_waits_for_owner = lambda p, f: False; W.NUDGED_HEADS = Path(_tf.mkdtemp()) / "nh.json"
    W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
    W.R.gh = lambda *a, **k: (0, _json.dumps([_a1, _a2])) if a[:2] == ("pr", "list") else (0, "[]")
    W.R._approver_stuck = lambda pr, sha, issues: "rejected"
    W.alarm = lambda rule, subj, text, info=False: _calls.append(text)
    W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
    try: W.orch_idle_tick(now=_n, ts=[])
    finally: W.R.hc_json, W.R.gh, W.alarm, W.R._approver_stuck = _sv; W.pass_waits_for_owner, W.NUDGED_HEADS = _pw0, _nh0; W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
    assert len(_calls) == 1 and "#902" in _calls[0] and "#901" not in _calls[0], _calls
finally: W.R._approver_code = _code0
print("ok #3662 approver REJECT on the head is not a review wait")
assert not hasattr(W, "owner_merge_due")                                          # #904: the 12 h note is gone
_calls, _notes = [], []
_saved = W.R.hc_json, W.R.gh, W.tell, W.windows, W.OQ.post
W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
W.R.gh = lambda *a, **k: (0, _json.dumps([dict(p, statusCheckRollup=_g, updatedAt="2026-11-26T09:00:00Z") for p in _om])) if a[:2] == ("pr", "list") else (0, "[]")
W.tell = W._send_orch = lambda t: _calls.append(t)
W.OQ.post = lambda w, q, *a, **k: _notes.append((w, q)) or "url"
W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
try:
    W.orch_idle_tick(now=_n, ts=[]); W.orch_idle_tick(now=_n + 3600, ts=[])
    W.R.hc_json = lambda *a, **k: {}                                            # orchestrator gone: the owner note still comes
    W.orch_idle_tick(now=_n + 1800, ts=[])
finally: W.R.hc_json, W.R.gh, W.tell, W.windows, W.OQ.post = _saved
assert _calls and all("#534" in c and "#531" not in c and "#532" not in c for c in _calls), _calls
assert not _notes, _notes                                                          # #904: no nag for owner-merge PRs
print("ok #542/#904 owner-merge PRs: no nudge, no 12 h note")
# #542 (2nd round, 1 Dec): a PR with an open merge-OK question for its CURRENT head (owner-merge label or not) is not "waiting for review"
_h1, _h2 = "a" * 40, "b" * 40
_mq = lambda pr, head: {"key": "k", "text": f"אישור מיזוג: PR #{pr} - t. 1) מאשר מיזוג 2) לא עכשיו\nhttps://github.com/o/r/pull/{pr}\nmerge-ok PR #{pr} head {head}"}
_mo = [dict(number=1536, labels=[], headRefOid=_h1), dict(number=1543, labels=[], headRefOid=_h2), dict(number=1600, labels=[], headRefOid=_h1)]
assert W.merge_ok_open(_mo, [_mq(1536, _h1), _mq(1543, _h1), {"key": "x", "text": "other question"}]) == {1536}   # 1543: question is for an old head
assert W.merge_ok_open(_mo, []) == set() and W.merge_ok_open(_mo, None) == set()
_calls = []
_saved = W.R.hc_json, W.R.gh, W.alarm, W.OQ.open_list
W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
W.R.gh = lambda *a, **k: (0, _json.dumps([dict(p, statusCheckRollup=_g, updatedAt="2026-11-26T09:00:00Z", headRefName="x", body="") for p in _mo])) if a[:2] == ("pr", "list") else (0, "[]")
W.alarm = lambda rule, subj, text, info=False: _calls.append(text)
W.OQ.open_list = lambda gh=None: [_mq(1536, _h1)]
W._orch.update(nudged=0.0, first=0.0, escalated=0.0)
try: W.orch_idle_tick(now=_n, ts=[])
finally: W.R.hc_json, W.R.gh, W.alarm, W.OQ.open_list = _saved
assert len(_calls) == 1 and "#1543" in _calls[0] and "#1600" in _calls[0] and "#1536" not in _calls[0], _calls
print("ok #542 open merge-OK card: no review nudge")
# #185: GitHub auto-merge after PASS. mark() = `gh pr merge --auto --squash` (or a direct merge when GitHub says 'clean status');
# state() = merged|conflict|open from `gh pr view`. The runner only waits for MERGED, then deploys.
assert r.auto_refused_clean("GraphQL: Pull request Pull request is in clean status (enablePullRequestAutoMerge)")
assert not r.auto_refused_clean("auto-merge enabled") and not r.auto_refused_clean("")
assert r.pr_state('{"state":"MERGED","mergeable":"UNKNOWN"}') == "merged"
assert r.pr_state('{"state":"OPEN","mergeable":"CONFLICTING"}') == "conflict"
assert r.pr_state('{"state":"OPEN","mergeable":"MERGEABLE"}') == "open" and r.pr_state("not json") == "open"
def _am(seq, states, mark_res="auto", merge_ok=True, **kw):
    it, st, log = iter(seq), iter(states), []
    out = r.ci_merge(lambda: next(it), lambda: log.append("rerun"), lambda: log.append("merge") or merge_ok, lambda s: log.append("sleep"),
                     mark=lambda: log.append("mark") or mark_res, state=lambda: next(st), **kw)
    return out, log
assert _am([_ck("pending")], ["merged"]) == (("merged",), ["mark"])                          # GitHub merged it itself: no runner merge
assert _am([_ck("pending"), _ck("pass")], ["open", "merged"]) == (("merged",), ["mark", "sleep"])
assert _am([], [], mark_res="merged") == (("merged",), ["mark"])                              # 'clean status' -> direct merge inside mark
assert _am([], [], mark_res="conflict")[0] == ("conflict",)
assert _am([_ck("pending")], ["conflict"])[0] == ("conflict",)                                # main moved while waiting -> resolve path
assert _am([_ck("fail"), _ck("fail")], ["open", "open"])[0] == ("red", ["c0"])                # red after one rerun: back to the worker
assert _am([_ck("pass")] * 9, ["open"] * 9, grace=2)[1] == ["mark", "sleep", "sleep", "merge"] # auto set but GitHub idle: direct merge after a grace
assert _am([_ck("pass")], ["open"], mark_res=False)[1] == ["mark", "merge"]                   # mark failed: merge on green (old way)
assert _am([_ck("pending")] * 99, ["open"] * 9 + ["merged"], timeout_s=60, poll_s=30)[0] == ("merged",)      # #5829: still running = still waiting
assert _am([[]] * 99, ["open"] * 99, timeout_s=60, poll_s=30)[0] == ("timeout",)
# order: --auto only after the review passed; a FIX verdict disables it; no lock around merging; failure disables auto
_src = (r.HERE / "runner.py").read_text(encoding="utf-8")
_ci = (r.HERE / "merge.py").read_text(encoding="utf-8").split("def ci_integrate", 1)[1]      # #5713
assert '"--auto"' in _ci and "auto_refused_clean" in _ci and "disable_auto(pr, log)" in _ci and "FileLock" not in _ci
_proc = _src.split("verdict = \"\"; red = \"\"", 1)[1]
assert _proc.index('stat(n, lane, "review_pass", **me, review_model=rmodel, where=where)') < _proc.index("merge_round(")
_fix = _proc.split('stat(n, lane, "review_fix", **me, review_model=rmodel)', 1)[0].rsplit("if kind != \"fix\":", 1)[1]
assert "disable_auto(pr, log)" in _fix
assert '"--auto"' not in _src.split("def ci_integrate", 1)[0]                                 # nothing marks a PR before the review
print("ok #185 auto-merge after PASS")
assert r.merge_refusal('{"isDraft":false,"labels":[{"name":"core"}]}') == "" and r.merge_refusal('{"isDraft":true,"labels":[]}') == "PR is a draft"
assert "no-automerge" in r.merge_refusal('{"isDraft":false,"labels":[{"name":"no-automerge"}]}') and "blocked" in r.merge_refusal('{"isDraft":false,"labels":[{"name":"x"},{"name":"blocked"}]}')
assert r.merge_refusal("not json")                                                           # unreadable state: refuse
def _ci_int(pr_json, auto_rc=(0, "ok"), sha="abc123", head=None):
    calls = []
    def g(*a, **k):
        calls.append(a)
        if head and a[:2] == ("pr", "view") and "headRefOid" in a: return 0, '{"headRefOid":"%s"}' % head
        if a[:2] == ("pr", "view"):
            return (0, pr_json) if any(str(x).startswith("isDraft,labels") for x in a) else (0, "MERGEABLE") if "mergeable" in a else (0, '{"state":"OPEN","mergeable":"MERGEABLE"}')
        if a[:2] == ("pr", "checks"): return 0, '[{"name":"tests","bucket":"pass"}]'
        if a[:2] == ("issue", "view"): return 0, '{"labels":[]}'                  # #1390: the guard reads the issue labels too
        if a[:2] == ("pr", "merge") and "--auto" in a: return auto_rc
        return 0, ""
    saved = r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep
    r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep = g, (lambda *a, **k: (0, "")), (lambda n, run=None, state="open": (251, "claude/x")), (lambda n, run=None, state="open", repo=None: (251, "claude/x", r.REPO)), (lambda s: None)
    try: res = r.ci_integrate(185, "wt", None, None, sha)
    finally: r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep = saved
    return res, calls
r.MERGE_OK = lambda pr, head, issues: "closed"                                   # #904: Tier R PRs: no owner merge-OK here (test_merge_ok.py covers the open gate)
_ok = '{"isDraft":false,"labels":[]}'
_res, _c = _ci_int(_ok)
assert _res[0] == 0 and ("pr", "merge", "251", "--auto", "--squash", "--match-head-commit", "abc123") in [tuple(x[:7]) for x in _c]
_res, _c = _ci_int(_ok, auto_rc=(1, "Pull request is in clean status"))                        # clean status -> direct merge, still tied to the head
assert _res[0] == 0 and any(x[:4] == ("pr", "merge", "251", "--squash") and x[4:6] == ("--match-head-commit", "abc123") for x in _c)
for _bad in ('{"isDraft":true,"labels":[]}', '{"isDraft":false,"labels":[{"name":"no-automerge"}]}', '{"isDraft":false,"labels":[{"name":"blocked"}]}'):
    _res, _c = _ci_int(_bad)
    assert _res[0] == 7 and not any("--auto" in x or "--squash" in x for x in _c) and ("pr", "merge", "251", "--disable-auto") in [tuple(x[:4]) for x in _c], _res
_res, _c = _ci_int(_ok, sha="")                                                              # #2142: no reviewed sha: never merge, rc 9 = one re-review (not 7 = STUCK)
assert _res[0] == 9 and "no reviewed head sha" in _res[1] and not any("--auto" in x or "--squash" in x for x in _c)
assert r.integrate_with_resolve(lambda: (9, "x"), lambda f: True)[:2] == ("failed", 9)       # rc 9 is not a resolve round
# #2142: the process() wiring: the sha comes from the pre-review read only (unreadable -> stays empty -> rc 9), rc 9 shares the one re-review of rc 8 (which records the new sha, so once per head)
_src = open(r.__file__, encoding="utf-8").read()
_pi = _src[_src.index("def process("):]
assert 'record the head at the verdict' not in _pi and 'outcome[1] in (8, 9)' in _pi and 'reviewed["sha"] = new' in _pi
assert "no earlier reviewed head" in r.rereview_prompt(7, 8, "", "b" * 40) and "quick re-review" in r.rereview_prompt(7, 8, "a" * 40, "b" * 40)
_hm = r.head_moved; r.head_moved = lambda *a, **k: "other"
try: _res, _c = _ci_int(_ok, sha="a" * 40, head="b" * 40)
finally: r.head_moved = _hm
# a verdict for an older head is not used: new head -> rc 8 (re-review), no merge
assert _res[0] == 8 and not any("--squash" in x for x in _c), _res
print("ok #185 head-tied merge + draft/label guard")

# #636: PR #557 had blocked + no-automerge + owner-merge and its issue's owner gate was CLOSED, yet it was merged.
assert "owner-merge" in r.merge_refusal('{"isDraft":false,"labels":[{"name":"owner-merge"}]}')
assert r.pr_issues("Fixes #64\nFixes #70, closes #71. Refs #72 (see #99)") == [64, 70, 71, 72]
_gs = {64: "closed", 65: "open", 66: "none", 67: "error"}
assert "#64" in r.gate_refusal("Refs #64", _gs.get) and "CLOSED" in r.gate_refusal("Refs #64", _gs.get)
assert r.gate_refusal("Fixes #65\nFixes #66", _gs.get) == "" and r.gate_refusal("no refs", _gs.get) == ""
assert r.gate_refusal("Fixes #67", _gs.get), "unreadable gate: refuse"
assert "#64" in r.gate_refusal("Fixes #66\nFixes #64", _gs.get), "a batch PR: one closed member gate refuses"
import owner_q as _OQ
_g0, _n0 = r.GATE, _OQ.gate_no_owner_ok
try:
    r.GATE = _gs.get
    _OQ.gate_no_owner_ok = lambda n, pr, head: _gs.get(n)      # #5428: the second read of a closed gate
    for _bad in ('{"isDraft":false,"labels":[{"name":"owner-merge"}],"body":"Fixes #66"}',      # fake: owner-merge label -> no merge
                 '{"isDraft":false,"labels":[{"name":"blocked"}],"body":"Fixes #66"}',          # fake: blocked label -> no merge
                 '{"isDraft":false,"labels":[],"body":"Refs #64"}'):                            # fake: gate CLOSED -> no merge
        _res, _c = _ci_int(_bad)
        assert _res[0] == 7 and not any("--auto" in x or "--squash" in x for x in _c), (_bad, _res)
    _res, _c = _ci_int('{"isDraft":false,"labels":[],"body":"Fixes #65"}')                    # gate OPEN -> merges
    assert _res[0] == 0, _res
finally: r.GATE, _OQ.gate_no_owner_ok = _g0, _n0
# only the runner merges: no session prompt lets a Claude merge, and local agents may not run `gh pr merge`
_ps = [r.remote_worker_prompt(64, "pack"), r.worker_prompt(64, "pack"), r.remote_review_prompt(64, 557), r.review_prompt(64, 557),
       r.remote_fix_prompt(64, "FIX x"), r.ci_fix_prompt(64, []), r.resolve_prompt(64, []), r.remote_resolve_prompt(64, []),
       r.remote_resolve_prompt(64, [], ci=True), r.tester.prompt(64, 557, "T1", "u")]
for _p in _ps: assert r.NO_MERGE in _p, _p[:80]
# #808: no cloud prompt may make the owner's phone ask for an approval (Artifact tool, screenshots on public GitHub)
for _p in _ps: assert r.remote.NO_APPROVAL in _p, _p[:80]
assert "Artifact" in r.remote.NO_APPROVAL and "RESULT" in r.remote.NO_APPROVAL and "VERDICT" in r.remote.NO_APPROVAL and "public GitHub" in r.remote.NO_APPROVAL
assert "gh pr merge" in r.NO_MERGE and "Bash(gh pr merge:*)" in r.DENY_TOOLS
_sent = []
r.remote_resume(64, "pack", False, "s1", "yes", lambda s, t: _sent.append(t) or {"ok": True}, None,
                lambda: {"state": "done", "line": "RESULT: DONE x"}, lambda s: None, lambda: 0)
assert _sent and r.NO_MERGE in _sent[0], "#557: the answer relay to the resumed session forbids merging"
assert r.remote.NO_APPROVAL in _sent[0], "#808: the answer relay carries the no-approval rule"
_ag = _src.split("def agent(", 1)[1].split("\ndef ", 1)[0]
assert '"--disallowedTools", *DENY_TOOLS' in _ag
# the orchestrator's hand merge goes through the same guard: tools/runner/merge.py <pr>
import merge as _M
def _mg(js, gate="none"):
    calls = []
    def g(*a, **k):
        calls.append(a)
        return (0, js) if a[:2] == ("pr", "view") else (0, '{"labels":[]}') if a[:2] == ("issue", "view") else (0, "")   # #1390: issue labels
    _M._R().gh, _g1, _G1, _N1 = g, _M._R().gh, _M._R().GATE, _OQ.gate_no_owner_ok
    _M._R().GATE = lambda n: gate
    _OQ.gate_no_owner_ok = lambda n, pr, head: gate
    try: rc = _M.main(["557"])
    finally: _M._R().gh, _M._R().GATE, _OQ.gate_no_owner_ok = _g1, _G1, _N1
    return rc, [x for x in calls if x[:2] == ("pr", "merge")]
assert _mg('{"isDraft":false,"labels":[{"name":"blocked"}],"body":"Refs #64"}') == (1, [])
assert _mg('{"isDraft":false,"labels":[],"body":"Refs #64"}', "closed") == (1, [])
_H = "c" * 40                                                                                   # #904: the hand merge is tied to the head too
_rc, _m = _mg('{"isDraft":false,"labels":[],"body":"Refs #64","headRefOid":"%s"}' % _H, "open")
assert _rc == 0 and _m == [("pr", "merge", "557", "--auto", "--squash", "--match-head-commit", _H)], _m
assert _mg('{"isDraft":false,"labels":[],"body":"Refs #64"}', "open") == (1, [])               # no readable head: refused
print("ok #636 merge guard: labels, owner gate, no session merges")

# #246: the runner finds a cloud worker's claude/* PR and uses its branch wherever lane/<n> was hard-coded
import json as _js
_CL = "claude/github-issue-236-u7l8gj"
def _fake_run(cmd, cwd=None, env=None, input=None, log=None, timeout=None):
    line = " ".join(map(str, cmd))
    if "--head lane/236" in line: return 0, "[]"
    if "issue view 236" in line: return 0, _js.dumps({"comments": [{"body": "Runner: started (pack lane, remote)"}, {"body": "RESULT: DONE https://github.com/igalgerman/oren_study/pull/243"}]})
    if "pr view 243" in line: return 0, _js.dumps({"number": 243, "headRefName": _CL, "state": "OPEN"})
    return 0, "[]"
import restfake
_fake_run = restfake.wrap(_fake_run)                               # #2438: remote.py reads by REST
_run0 = r.run; r.run = _fake_run
try:
    assert r.find_pr(236) == 243 and r.branch_of(236) == _CL and r.find_pr_merged(236) is False
finally:
    r.run = _run0
for _p in (r.ci_fix_prompt(236, ["tests"], _CL), r.resolve_prompt(236, ["a.js"], _CL), r.remote_fix_prompt(236, "FIX x", _CL)):
    assert _CL in _p and "lane/236" not in _p, _p
assert "lane/7" in r.ci_fix_prompt(7, []) and "lane/7" in r.resolve_prompt(7, []) and "lane/7" in r.remote_fix_prompt(7, "x")   # default: lane/<n>
_src = (r.HERE / "runner.py").read_text(encoding="utf-8")
_ci = (r.HERE / "merge.py").read_text(encoding="utf-8").split("def ci_integrate", 1)[1]      # #5713
assert 'f"lane/{n}"' not in _ci and "f\"{REMOTE}/lane/{n}\"" not in _ci, "ci_integrate uses the PR's head branch"
_pl = _src.split("def process_locked", 1)[1].split("def close_windows", 1)[0]
assert '"tools/integrate.sh", f"lane/{n}"' not in _pl and "no open PR for lane/%d" not in _pl
print("ok #246 claude/* PR heads")
# #239 usage governor (pure)
from datetime import datetime as _dt, timezone as _tz
_iso = lambda t: _dt.fromtimestamp(t, _tz.utc).isoformat()
_now = 1_800_000_000.0
import time as _time_mod
_G = {"stale_s": 900}
def _u(pct, reset_h, week=None, week_reset_h=24 * 6, age=60):
    return {"five_h_pct": pct, "five_h_reset": _iso(_now + reset_h * 3600), "week_pct": week, "week_reset": _iso(_now + week_reset_h * 3600), "at": _iso(_now - age)}
def _ux(week, H, age=60): return {"five_h_pct": None, "week_pct": week, "week_reset": _iso(_now + H * 3600), "at": _iso(_now - age)}   # Ultra: week bucket only
# #712 owner override: only the lane count moves, inside the core's bounds
_g0 = r.governor(_ux(40, 80), [], _now, _G, busy=3, ready=9)
_o = lambda m, **k: r.override_make(m, _now, **k)
g = r.override_apply(_g0, _o("fast"), _now)[0]; assert g["lanes"] == _g0["n_hi"] == 12 and g["override"]["mode"] == "fast", g
_gs = r.governor(_ux(98, 80), [], _now, _G, busy=3, ready=9); assert _gs["stop"], _gs                      # W 98 >= week_stop: fast cannot start anything
g = r.override_apply(_gs, _o("fast"), _now)[0]; assert g["stop"] and g["lanes"] == _gs["lanes"], g
g, ex = r.override_apply(_g0, _o("fast"), _now + 3 * 3600 + 1); assert ex == "expired" and g["lanes"] == _g0["lanes"] and "override" not in g   # expiry -> normal
assert r.override_apply(_g0, _o("fast", until_reset=True), _now + 80 * 3600 + 1)[1] == "expired"
g = r.override_apply(_g0, _o("fast", until_reset=True), _now + 3600)[0]; assert g["lanes"] == 12 and g["override"]["until_reset"]
assert r.override_apply(_g0, _o("20"), _now)[0]["lanes"] == _g0["n_hi"]                                    # lanes 20 -> clamped to N_hi
assert r.override_apply(_g0, _o("2"), _now)[0]["lanes"] == 2
g = r.override_apply(_g0, _o("save"), _now)[0]; assert g["lanes"] == max(_g0["n_lo"], round(0.6 * _g0["n_week"])) < _g0["n_hi"], g
for m in ("fast", "save", "5", "normal"):                                                                  # models and efforts are never touched
    g = r.override_apply(_g0, _o(m), _now)[0]; assert {k: v for k, v in g.items() if k not in ("lanes", "why", "override")} == {k: v for k, v in _g0.items() if k not in ("lanes", "why")}, m
assert r.override_make("bogus", _now) is None and r.parse_for("3h") == 10800 and r.parse_for("90m") == 5400 and r.parse_for("x") is None
assert "mode FAST until" in r.governor_text(r.override_apply(_g0, _o("fast"), _now)[0])
print("ok #712 owner override")
# #705 even pacing: 80h left, week 40%, 3 busy lanes, 9 ready -> need (94-40-0.3)/80-0.1 = 0.57 %/h -> ~3 lanes
g = r.governor(_ux(40, 80), [], _now, _G, busy=3, ready=9); assert g["lanes"] == 3 and g["mode"] == "week-only" and abs(g["need"] - 0.5712) < 0.001 and g["n_hi"] == 12, g
t = r.governor_text(g); assert t == "governor: 3 lanes: week 40%, behind pace (need 0.6%/h), 9 ready, reserve 5% · b̂ 0.20%/h (prior) · p 0.24 budget: tight, fewer lanes", t
# ahead of pace -> fewer lanes; behind -> more
lo = r.governor(_ux(80, 80), [], _now, _G, busy=3, ready=9)["lanes"]; hi = r.governor(_ux(20, 80), [], _now, _G, busy=3, ready=9)["lanes"]
assert lo < 3 < hi, (lo, hi)
g = r.governor(_ux(80, 80), [], _now, _G, busy=3, ready=9); assert "ahead of pace" in g["why"], g
_g94 = r.governor(_ux(94, 80), [], _now, _G, busy=3, ready=9); assert _g94["stop"] and r.governor_text(_g94).startswith("governor: 0 lanes"), _g94   # W at C: a stop (only express)
_g93 = r.governor(_ux(93, 80), [], _now, _G, busy=3, ready=9); assert _g93["need"] < 0 and _g93["lanes"] == 1 and not _g93["stop"], _g93   # #1138/#1260: need < 0, work ready by day: the floor 1, not 0
# 1% used with 6 h left (and plenty of work): N_hi; only L + Q or the ceiling bounds it
g = r.governor(_ux(1, 6), [], _now, _G, busy=2, ready=30); assert g["lanes"] == 24 == g["n_hi"], g
g = r.governor(_ux(1, 6), [], _now, _G, busy=2, ready=3); assert g["lanes"] == 5 == g["n_hi"], g                 # L + Q
assert r.governor(_ux(1, 6), [], _now, _G, busy=2, ready=0)["lanes"] == 2                                         # no work: N_lo 0, N_hi = L
assert r.governor(_ux(1, 6), [], _now, {"ceiling": 4}, busy=0, ready=20)["lanes"] == 4
# the owner reserve is released over the last 12 h
_gg = {**r.GOV, "stale_s": 900}
assert [round(r.reserve_at(h, _gg), 3) for h in (200, 12, 6.5, 1, 0.2)] == [5, 5, 2.5, 0, 0]
n12, p12 = r.lane_plan(70, 12, None, None, 0, 20, None, _gg); n6, p6 = r.lane_plan(70, 6, None, None, 0, 20, None, _gg)
assert p12["c"] == 94 and abs(p6["c"] - (99 - 5 * 5 / 11)) < 1e-9 and p6["need"] > (94 - 70) / 6 - 0.1, (p12, p6)
# 5h bucket (5h+week): N_5h is a cap, never a goal: 5h 50% with 2 h left: (97-50)/(8*0.2*2) = 14.7 -> not binding; 90% -> 4.4 h-> binding
assert r.governor(_u(50, 2, week=1, week_reset_h=6), [], _now, _G, busy=2, ready=20)["lanes"] == 14
g = r.governor(_u(90, 4, week=1, week_reset_h=6), [], _now, _G, busy=2, ready=20); assert g["mode"] == "5h+week" and g["lanes"] == 1 == g["n_lo"], g   # #1138/#1260: the cap binds down to the floor 1 (work ready); the 5h stop (99%) stays
g = r.governor(_u(20, 4, week=1, week_reset_h=6), [], _now, _G, busy=2, ready=20); assert g["lanes"] == 12 and g["pct"] == 20, g
assert " · 5h 20% (cap 97%)" in r.governor_text(g), r.governor_text(g)
# week-only: no 5h cap and no 5h stop even with a 5h value in an old shape of 99
g = r.governor(_ux(1, 6), [], _now, _G, busy=2, ready=30); assert g["pct"] is None and not g["stop"] and g["lanes"] == 24
# 5h stop (99) stays on the 5h+week plan
g = r.governor(_u(99, 1, week=1, week_reset_h=6), [], _now, _G, busy=2, ready=20); assert g["stop"] and "STOP" in r.governor_text(g) and "governor: 0 lanes" in r.governor_text(g)
assert not r.governor(_u(92.9, 0.1, week=1, week_reset_h=6), [], _now, _G, busy=2, ready=20)["stop"]
# noisy readings: at most +-2 lanes per pass, hysteresis 0.6: a pace series of 12 passes (3 h) changes the count at most twice
_prev, _chg, _ln = 3, 0, []
for _k, _w in enumerate([40, 40.6, 40.4, 41.0, 40.9, 41.6, 41.5, 42.0, 42.2, 42.6, 42.5, 43.1]):
    _n = r.governor(_ux(_w, 80 - _k / 4), [], _now, _G, busy=_prev, ready=9, prev=_prev)["lanes"]
    _chg += _n != _prev; _prev = _n; _ln.append(_n)
assert _chg <= 2 and max(_ln) - min(_ln) <= 2, _ln
assert r.governor(_ux(1, 6), [], _now, _G, busy=2, ready=20, prev=4)["lanes"] == 6                      # +2 per pass at most
assert r.governor(_ux(93, 20), [], _now, _G, busy=8, ready=20, prev=8)["lanes"] == 6                    # -2 per pass at most (the limit is far)
assert r.governor(_ux(1, 6), [], _now, _G, busy=2, ready=30, prev=24)["lanes"] == 24
# a plan (bucket kinds) change is logged once, by the pass
assert r.plan_mode(_u(5, 1, week=3)) == "5h+week" and r.plan_mode(_ux(3, 5)) == "week-only" and r.plan_mode(None) == "none"
assert r.plan_mode({"buckets": [{"kind": "five_hour", "pct": 1}, {"kind": "seven_day", "pct": 2}]}) == "5h+week" and r.plan_mode({"buckets": [{"kind": "seven_day", "pct": 2}]}) == "week-only"
assert r.plan_change("5h+week", "week-only") == "plan changed: 5h+week -> week-only" and r.plan_change("week-only", "week-only") is None and r.plan_change(None, "week-only") is None
_gb = r.governor({"buckets": [{"kind": "seven_day", "pct": 40, "reset": _iso(_now + 80 * 3600)}], "at": _iso(_now - 60)}, [], _now, _G, busy=3, ready=9); assert _gb["mode"] == "week-only" and _gb["lanes"] == 3, _gb
_gd = r.governor_pass(3, now=_now, ready=9)       # DRY: pure; the log line is written by a real pass
assert r.plan_change(r.governor(_u(5, 1, week=3), [], _now, _G)["mode"], r.governor(_ux(3, 5), [], _now, _G)["mode"]) == "plan changed: 5h+week -> week-only"
_cfg = open(os.path.join(os.path.dirname(r.__file__), "config.toml"), encoding="utf-8").read()
for _k in ("governor_min", "governor_max", "governor_week_cap", "governor_target", "governor_week_target", "governor_pace"): assert _k + " " not in _cfg and _k not in r.GOV, _k
for _k in ("governor_reserve = 5", "governor_reserve_release_h = 12", "governor_5h_cap = 97", "governor_ceiling = 24"): assert _k in _cfg, _k
assert (r.GOV["reserve"], r.GOV["release_h"], r.GOV["cap_5h"], r.GOV["ceiling"]) == (5, 12, 97, 24)
# replay of this week (simple model): week rises 0.40 %/h per lane + 0.15 %/h owner 08-23, from Thu 26 14:30 at 39%, reset Sat 17:00, one pass per 15 min,
# 5h bucket absent (Ultra), 20 ready issues: ends 97-99.5%, never 100% before the reset
_t0 = _dt(2026, 11, 26, 14, 30).timestamp(); _end = _dt(2026, 11, 28, 17, 0).timestamp(); _W, _L, _tt, _mx = 39.0, 3, _t0, 0
_pv = None
while _tt < _end:
    _gv = r.governor({"five_h_pct": None, "week_pct": _W, "week_reset": _iso(_end), "at": _iso(_tt - 60)}, [], _tt, _G, busy=_L, ready=20, prev=_pv)
    _pv = _gv["lanes"]; _L = 0 if _gv["stop"] else _pv
    _hr = _dt.fromtimestamp(_tt).hour
    _W += (0.40 * _L + (0.15 if 8 <= _hr < 23 else 0)) * 0.25; _mx = max(_mx, _W); _tt += 900
assert 97 <= _W <= 99.5 and _mx < 100, (_W, _mx)
# #709 burn-rate fit: synthetic week, b = 0.40 per weighted lane-hour, b0 = 0.15 %/h, k = 8 5h-% per week-%
_hs = []; _w = 30.0; _f = 0.0
for _i in range(24):                                  # 6 h of 15-min passes
    _m = {"sonnet": 1 + _i % 3, "opus": _i % 2}; _wl = r.weighted_lanes(_m)
    _hs.append({"at": _now - (24 - _i) * 900, "week": _w, "pct": _f, "reset": "R", "models": _m, "wlanes": _wl})
    _dw = (0.40 * _wl + 0.15) * 0.25; _w += _dw; _f += 8 * _dw
assert r.weighted_lanes({"sonnet": 2, "opus": 1, "haiku": 20, "fable": 1}) == 2 + 2 + 1 + 4
_ft = r.burn_fit(_hs, _now)
assert _ft["fit"] and abs(_ft["b"] - 0.40) < 0.04 and abs(_ft["b0"] - 0.15) < 0.015 and abs(_ft["k"] - 8) < 0.8, _ft
assert r.burn_fit(_hs[-6:], _now) == {"b": r.GOV["b"], "b0": r.GOV["b0"], "k": r.GOV["k"], "fit": False, "b_meas": None}      # < 2 h of data: the priors
assert r.burn_fit([], _now)["fit"] is False and r.burn_fit(_hs, _now + 8 * 3600)["fit"] is False           # nothing in the last 6 h
_gf = r.governor(_ux(40, 80), _hs, _now, {"stale_s": 900}, busy=3, ready=9); assert _gf["b"] == _ft["b"] and _gf["fit"], _gf       # governor() uses the fit
assert f"b̂ {_ft['b']:.2f}%/h" in r.governor_text(_gf) and "(prior)" not in r.governor_text(_gf)
# #988 burn_fit right after the weekly reset: priors until the week % moved >= burn_fit_min_points; a floor/ceiling fit -> priors, logged once
_pri = {"b": r.GOV["b"], "b0": r.GOV["b0"], "k": r.GOV["k"], "fit": False, "b_meas": None}
def _rs(wk_of, n=24):                                  # n passes of 15 min, varying lanes, week % = wk_of(i)
    return [{"at": _now - (n - i) * 900, "week": wk_of(i), "pct": 0.0, "reset": "R2", "wlanes": 10 + i % 3} for i in range(n)]
_hr = [{"at": _now - (24 - i) * 900, "week": 60 + i * 0.3, "pct": 0.0, "reset": "R1", "wlanes": 5} for i in range(3)]   # old week, then the reset
_a = _rs(lambda i: float(i // 8), 21); assert _a[-1]["week"] - _a[0]["week"] < 3                      # just after the reset: 0 -> 2 (integer %)
assert r.burn_fit(_hr + _a, _now) == _pri, r.burn_fit(_hr + _a, _now)
_wc = [10.0]
for _i in range(20): _wc.append(_wc[-1] + (0.40 * (10 + _i % 3) + 0.15) * 0.25)
_b = _rs(lambda i: _wc[i], 21)                                                       # moved 5+ points: real fit allowed
_fb = r.burn_fit(_hr + _b, _now); assert _fb["fit"] is True, _fb
assert r.burn_fit(_rs(lambda i: i * 0.13), _now, {"burn_fit_min_points": 3}) == _pri               # 24 passes move ~3 points; below the minimum: priors
_flr = _rs(lambda i: i * 0.25)                                                                    # +0.25 per pass whatever the lanes do: b = 0 -> the floor
_lg = []; _old_log = r.log_line; r.log_line = _lg.append
_ff = r.burn_fit(_flr, _now); _ff2 = r.burn_fit(_flr, _now); r.log_line = _old_log
assert _ff["b"] == _pri["b"] and abs(_ff["b0"] - 1.0) < 0.01 and _ff["fit"] and _ff2 == _ff and len(_lg) == 1 and "floor" in _lg[0], (_ff, _lg)   # #1116: b prior, b0 fitted (1.0%/h), logged once
# #1256: one long quiet gap (1 h, slow) among 15-min samples must not dominate the floor-branch base burn: sum(dw)/sum(dt)
_gp = []; _w2 = 10.0; _t2 = _now - 5.5 * 3600
for _i in range(19):
    _gp.append({"at": _t2, "week": _w2, "pct": None, "reset": "R3", "wlanes": 6 if _i == 9 else [1, 9, 3, 6, 2][_i % 5], "busy": 4})
    _dtg, _dwg = (3600, 0.1) if _i == 9 else (900, 0.25)
    _t2 += _dtg; _w2 += _dwg
_gp.append({"at": _t2, "week": _w2, "pct": None, "reset": "R3", "wlanes": 4, "busy": 4})
_lg = []; _old_log = r.log_line; r.log_line = _lg.append
_fg = r.burn_fit(_gp, _now); r.log_line = _old_log
assert _fg["fit"] and abs(_fg["b0"] - 4.6 / 5.5) < 0.02, _fg
import usage_alarms as _UA
# #1116 fixture 28 Nov: flat ~1.2%/h burn while the lanes vary 1-18 -> b0 ~1.2, week_projected over 100, OVERUSE names the burn
_fl = [{"at": _now - (104 - i) * 900, "week": 1 + i * 0.3, "pct": None, "reset": "R2", "wlanes": [1, 18, 3, 10, 2, 14][i % 6], "busy": 4} for i in range(105)]   # #1654: 26 h of samples (the projection is a 24 h slope)
_f1 = r.burn_fit(_fl, _now); assert _f1["fit"] and 1.1 < _f1["b0"] < 1.3 and _f1["b"] == r.GOV["b"], _f1
_g1 = r.governor(_ux(8, 163), _fl, _now, {"stale_s": 900}, busy=4, ready=9)
assert _g1["week_projected"] is not None and _g1["week_projected"] > 100 and _g1["b0"] > 1.1 and _g1["week_slope"] == "8 h slope", _g1
_gs = r.governor(_ux(8, 163), _fl[-24:], _now, {"stale_s": 900}, busy=4, ready=9); assert _gs["week_projected"] is None, _gs      # 6 h of samples: no slope, never the 6 h fit
assert "week ->" in r.governor_text(_g1)
_a1 = dict((n, t) for n, t, _ in _UA.evaluate({**_g1, "week_reset": _now + 163 * 3600}, 4, _fl, _now, {})[0])
assert "OVERUSE" in _a1 and "8 h slope" in _a1["OVERUSE"], _a1
# #1654: a day with NO worker lane but review/test/resolve runs: base burn is the chat share (0.10 %/h), the stage runs (0.4 %/h each) are not booked as base
_sg, _wv = [], 10.0
for _i in range(25):
    _st = [0, 2, 0, 3, 1, 0][_i % 6]
    _sg.append({"at": _now - (24 - _i) * 900, "week": _wv, "pct": None, "reset": "R2", "wlanes": 0, "busy": 0, "stages": _st}); _wv += (0.10 + 0.4 * _st) * 0.25
_fs = r.burn_fit(_sg, _now)
assert _fs["fit"] and abs(_fs["b0"] - 0.10) < 0.03 and abs(_fs["b"] - 0.4) < 0.1, _fs
assert not r.burn_fit([{k: v for k, v in h.items() if k != "stages"} for h in _sg], _now)["fit"]      # without the stage count nothing explains the burn (old samples: the priors)
assert r.stage_runs([]) == 0
# #988 fixture 28 Nov 17:00-17:40: week 1%, 10-12 busy lanes, 40 min after the reset -> priors; governor pace and OVERUSE alarm agree
_fx = [{"at": _now - (40 - i * 5) * 60, "week": float(i // 6), "pct": None, "reset": "R2", "wlanes": 10 + i % 3, "busy": 10 + i % 3} for i in range(9)]
_gx = r.governor(_ux(1, 165), _fx, _now, {"stale_s": 900}, busy=11, ready=30)
assert _gx["b"] == r.GOV["b"] and not _gx["fit"] and _gx["need"] > 0, _gx                    # priors, never the floor 0.02 / b0 2.52 -> need not negative
_al = [n for n, _, _ in _UA.evaluate({**_gx, "week_reset": _now + 165 * 3600}, 11, _fx, _now, {})[0]]
assert "OVERUSE" not in _al and "ahead of pace" in _gx["why"], (_al, _gx["why"])     # #1384: 40 min of samples is no slope: the governor still plans lanes by the priors, but the alarm waits for a 24 h slope
print("ok #988 burn fit priors after reset")
print("ok #709 burn fit recovered", {k: round(v, 3) for k, v in _ft.items() if k != "fit"})
print("ok #705 governor: even pacing, bounds, reserve release, week-only, kind change, replay ends", round(_W, 1))
# #704 stale / missing reading: hold prev 30 min, then the floor (1); never remote_lanes (_G fallback 4 must not appear)
_old = _u(20, 4, age=16 * 60)
g = r.governor(_old, [], _now, _G, prev=6); assert g["lanes"] == 6 and g["why"] == "stale reading: hold" and g["stale_since"] == _now and not g["stop"], g
g = r.governor(_old, [], _now + 29 * 60, _G, prev=6, stale_since=_now); assert g["lanes"] == 6 and g["why"] == "stale reading: hold", g
g = r.governor(_old, [], _now + 30 * 60, _G, prev=6, stale_since=_now); assert g["lanes"] == 1 and g["why"] == "stale reading: floor" and not g["stop"], g
g = r.governor(None, [], _now, _G, prev=2); assert g["lanes"] == 2 and g["why"] == "stale reading: hold", g
g = r.governor({"at": "junk"}, [], _now, _G); assert g["lanes"] == 1 and g["why"] == "stale reading: floor", g          # nothing to hold: floor
g = r.governor(_u(20, 4, week=98, week_reset_h=24, age=16 * 60), [], _now + 3600, _G, prev=6, stale_since=_now, ); assert g["lanes"] == 0 and g["stop"], g   # no budget: N_lo 0
assert "stale reading" in r.governor_text(r.governor(None, [], _now, _G, prev=3))
# 5h 15% frozen 45 min with busy lanes -> stale; shorter / idle / value changed -> not stale
_fz = lambda n, busy=4, pct=15: [{"at": _now - 60 * m, "pct": pct, "reset": _iso(_now + 4 * 3600), "busy": busy} for m in range(n, -1, -5)]
_uf = _u(15, 4)
g = r.governor(_uf, _fz(45), _now, _G, prev=4); assert g["why"] == "stale reading: hold" and g["lanes"] == 4, g
assert r.governor(_uf, _fz(40), _now, _G, prev=4)["why"] != "stale reading: hold"
assert not r.governor(_uf, _fz(45, busy=0), _now, _G, prev=4)["why"].startswith("stale")
assert not r.governor(_u(16, 4), _fz(45), _now, _G, prev=4)["why"].startswith("stale")
assert r.governor(_u(15, 4, week=99.5), _fz(45), _now, _G, prev=4)["why"].startswith("limit hit")           # W >= 99: not stale
_ur = {**_uf, "read_at": _iso(_now - 46 * 60)}; assert r.governor(_ur, _fz(45), _now, _G, prev=4)["why"] == "stale reading: hold"   # read_at wins
assert not r.governor({**_uf, "read_at": _iso(_now - 5 * 60)}, _fz(45), _now, _G, prev=4)["why"].startswith("stale")
# week-only data (no five_h bucket) is not stale and never remote_lanes
g = r.governor({"five_h_pct": None, "week_pct": 40, "week_reset": _iso(_now + 3 * 86400), "at": _iso(_now - 60)}, [], _now, _G, prev=3, busy=3, ready=9)
assert g["mode"] == "week-only" and "stale_since" not in g and not g["stop"], g
g = r.governor({"five_h_pct": None, "week_pct": 40, "at": _iso(_now - 60)}, [], _now, _G); assert g["lanes"] == 1 and g["why"] == "no week usage: hold", g   # no week reset: floor 1
assert "fallback" not in r.GOV
# #269: the 5h reset is past -> a new window: pct 0, never stop
g = r.governor(_u(95, -0.05, week=1, week_reset_h=6), [], _now, _G, busy=2, ready=20); assert not g["stop"] and g["pct"] == 0 and "new 5h window" in g["why"] and g["reset"] > _now, g
g = r.governor(_u(99, 0.05, week=1, week_reset_h=6), [], _now, _G); assert g["stop"] and "STOP" in r.governor_text(g)   # reset still ahead -> stop per governor_stop
assert r.governor(_u(95, -0.05, age=16 * 60), [], _now, _G)["why"].startswith("stale reading")   # stale -> floor (#704)
# #269: on stop only express issues still start (below 100%); 100% -> nothing
_ch = [{"number": 1, "labels": ["core"]}, {"number": 2, "labels": ["express", "P0", "core"]}]
assert r.stop_filter(_ch, {"stop": False, "pct": 50}) == _ch
assert [c["number"] for c in r.stop_filter(_ch, {"stop": True, "pct": 95})] == [2]
assert r.stop_filter(_ch, {"stop": True, "pct": 100}) == []
print("ok governor")
# total_lanes follows a fresh governor.json (the watchdog uses it), else config
import json as _json, time as _time
(r.RUNS).mkdir(exist_ok=True)
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 7, "stop": False, "at": _time.time()}))
assert r.total_lanes() == r.LOCAL_LANES + 7
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 7, "stop": True, "at": _time.time()}))
assert r.total_lanes() == r.LOCAL_LANES
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 7, "stop": False, "at": _time.time() - 3600}))
assert r.total_lanes() == r.LOCAL_LANES + r.GOV["floor"]   # #1220: a gap = the floor
# #269: a stop written before the 5h reset does not hold the lanes at 0 after it (the watchdog then starts a pass)
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 7, "stop": True, "reset": _time.time() - 30, "at": _time.time()}))
assert r.total_lanes() == r.LOCAL_LANES + 7
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 7, "stop": True, "reset": _time.time() + 600, "at": _time.time()}))
assert r.total_lanes() == r.LOCAL_LANES
(r.RUNS / "governor.json").unlink()
print("ok governor lanes")
# #245 efficiency = merged PRs per 10% of a 5h window; wasted runs per window; add lanes only while efficiency holds
_W1, _W2, _W3 = _now - 6 * 3600, _now - 3600, _now + 4 * 3600          # resets: two finished windows + the current one
_hh = [{"at": _W1 - 4 * 3600, "pct": 10, "reset": _iso(_W1), "busy": 2, "lanes": 2}, {"at": _W1 - 600, "pct": 40, "reset": _iso(_W1), "busy": 2, "lanes": 2},
       {"at": _W2 - 4 * 3600, "pct": 30, "reset": _iso(_W2), "busy": 4, "lanes": 4}, {"at": _W2 - 600, "pct": 80, "reset": _iso(_W2), "busy": 4, "lanes": 4},
       {"at": _now - 60, "pct": 10, "reset": _iso(_W3), "busy": 4, "lanes": 4}]
_ev = ([{"ts": _W1 - 3600 - k, "issue": 10 + k, "event": "merged"} for k in range(4)]                    # W1: 4 merged / 40% -> 1.00
       + [{"ts": _W2 - 3600 - k, "issue": 20 + k, "event": "merged"} for k in range(6)]                 # W2: 6 merged / 80% -> 0.75
       + [{"ts": _W2 - 100, "issue": 30, "event": e} for e in ("blocked", "ended", "retry", "parked", "start", "review_fix")]   # W2: 3 wasted
       + [{"ts": _now - 30, "issue": 40, "event": "merged"}, {"ts": _now - 20, "issue": 41, "event": "blocked"}])            # W3 (now)
_ws = r.gov_windows(_hh, _ev, _now)
assert [w["done"] for w in _ws] == [True, True, False], _ws
assert [w["used"] for w in _ws] == [40, 80, 10] and [w["merged"] for w in _ws] == [4, 6, 1] and [w["wasted"] for w in _ws] == [0, 3, 1], _ws
assert abs(_ws[0]["eff"] - 1.0) < 1e-9 and abs(_ws[1]["eff"] - 0.75) < 1e-9 and abs(_ws[2]["eff"] - 1.0) < 1e-9 and [w["lanes"] for w in _ws] == [2, 4, 4], _ws
assert r.gov_windows([{"at": _now - 60, "pct": 0.5, "reset": _iso(_W3)}], [], _now)[0]["eff"] is None   # < 1% used: no efficiency yet
assert r.gov_windows([], _ev, _now) == [] and r.gov_windows([{"at": _now, "pct": 5, "reset": None}], [], _now) == []
# add-lane rule: lanes went 2 -> 4 and efficiency dropped 1.00 -> 0.75 -> hold at the current count
n_, why_ = r.lane_gate(6, 4, _ws); assert n_ == 4 and "1.00 -> 0.75" in why_ and "2 -> 4" in why_, why_
assert r.lane_gate(3, 4, _ws) == (3, None) and r.lane_gate(4, 4, _ws) == (4, None)                      # fewer / same lanes: always
assert r.lane_gate(6, None, _ws) == (6, None)                                                            # no earlier count
_up = [dict(_ws[0]), {**_ws[1], "eff": 1.2}, _ws[2]]; assert r.lane_gate(6, 4, _up) == (6, None)          # efficiency held: add
_flat = [{**_ws[0], "lanes": 4}, _ws[1], _ws[2]]; assert r.lane_gate(6, 4, _flat) == (6, None)            # drop without more lanes: add
assert r.lane_gate(6, 4, _ws[1:]) == (6, None)                                                          # one finished window: too little data
# the governor applies the rule (projection follows the held count); a stop / fallback is unchanged
g = r.governor(_ux(1, 6), [], _now, _G, prev=4, wins=_ws, busy=4, ready=20); assert g["lanes"] == 4 and "hold 4" in g["why"], g
assert r.governor(_ux(1, 6), [], _now, _G, prev=4, wins=_up, busy=4, ready=20)["lanes"] == 6
assert r.governor(None, [], _now, _G, prev=2, wins=_ws)["lanes"] == 2          # #704 stale: hold
# shown on the panel and dashboard (both print governor.json's text)
t = r.eff_text(_ws); assert t == " · efficiency 1.00 merged/10% (last 0.75) · wasted 1 (last 3)", t
assert r.eff_text([]) == "" and r.eff_text([{**_ws[2], "eff": None}]) == " · efficiency - · wasted 1", r.eff_text([{**_ws[2], "eff": None}])
# governor_pass: reads stats.jsonl, keeps 'lanes' in the samples, logs the reason of each lane change
_dry = r.DRY; r.DRY = False
(r.RUNS / "usage.json").write_text(_json.dumps({**_u(5, 1, week=1, week_reset_h=6), "at": _iso(_time.time() - 30), "five_h_reset": _iso(_time.time() + 3600), "week_reset": _iso(_time.time() + 6 * 3600)}))
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 3, "stop": False, "at": _time.time()}))
(r.RUNS / "stats.jsonl").write_text("")
(r.RUNS / "usage_hist.jsonl").write_text("")
g = r.governor_pass(2)
_log = (r.RUNS / "runner.log").read_text(encoding="utf-8")
assert f"governor: lanes 3 -> {g['lanes']} (" in _log and g["lanes"] != 3, _log
assert _json.loads((r.RUNS / "usage_hist.jsonl").read_text().splitlines()[-1])["lanes"] == g["lanes"]
assert " · efficiency " in _json.loads((r.RUNS / "governor.json").read_text())["text"]
_gj = _json.loads((r.RUNS / "governor.json").read_text()); assert _gj["wasted"] == 0 and "eff" in _gj and "eff_last" not in _gj, _gj   # #245 fields for the panel
assert r.eff_fields(_ws) == {"eff": 1.0, "wasted": 1} and r.eff_fields([]) == {"eff": None, "wasted": 0}
(r.RUNS / "usage.json").write_text(_json.dumps({**_u(5, 1, week=97.5, week_reset_h=6), "at": _iso(_time.time() - 30), "five_h_reset": _iso(_time.time() + 3600), "week_reset": _iso(_time.time() + 6 * 3600)}))
(r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 0, "stop": False, "at": _time.time()}))
n_log = _log.count("governor: lanes"); r.governor_pass(2)                                                # no change -> no new line
assert (r.RUNS / "runner.log").read_text(encoding="utf-8").count("governor: lanes") == n_log
# #705: a change of the bucket kinds (5h+week -> week-only) is logged once, in the pass that sees it
(r.RUNS / "usage.json").write_text(_json.dumps({"five_h_pct": None, "week_pct": 1, "at": _iso(_time.time() - 30), "week_reset": _iso(_time.time() + 6 * 3600)}))
r.governor_pass(2); r.governor_pass(2)
assert (r.RUNS / "runner.log").read_text(encoding="utf-8").count("governor: plan changed: 5h+week -> week-only") == 1
r.DRY = _dry
for _f in ("usage.json", "governor.json", "stats.jsonl", "usage_hist.jsonl"): (r.RUNS / _f).unlink()
# #1134: the last step of the governor: ready work -> never under the floor (1 by day, #1260), also after the owner override; a stop stays a stop
assert r.GOV["floor"] == 1
assert r.floor_clamp({"lanes": 0, "stop": False, "why": "w"}, 63) == {"lanes": 1, "stop": False, "rule": "floor 1 (ready work)", "why": "floor 1 (ready work): 0 -> 1 lanes; w"}
# #1516: the floor is 1 day AND night (the night floor 0 of #1260 is gone), over the week budget too
_day, _night = 1800000000, 1795901332.38       # 10:00 and 23:28 Israel
assert r.floor_now(r.GOV, -1, _day) == 1 and r.floor_now(r.GOV, -1, _night) == 1 and r.floor_now(r.GOV, 0, _night) == 1
assert r.floor_now(r.GOV, 2, _night) == 1 and r.floor_now(r.GOV, None, _night) == 1 and r.floor_now(r.GOV, -1) == 1
for _h in (22, 23, 0, 6, 7):
    assert r.floor_now(r.GOV, -1, 1800000000 + (_h - 10) * 3600) == 1, _h
assert r.floor_clamp({"lanes": 0, "stop": False, "why": "w", "need": -1, "now": _night}, 63)["lanes"] == 1      # night, over budget: still 1
assert r.floor_clamp({"lanes": 0, "stop": False, "why": "w", "need": -1, "now": _day}, 63)["lanes"] == 1        # day: 1
assert r.floor_clamp({"lanes": 0, "stop": False, "why": "w", "need": 3, "now": _night}, 63)["lanes"] == 1       # night with budget left: 1
_pb = {"lanes": 0, "stop": False, "why": "w", "pace_brake": True}; assert r.floor_clamp(_pb, 63) == _pb           # the pace brake is the one 0 the floor keeps
_gn = r.governor(_ux(93, 80), [], _night, _G, busy=3, ready=9); assert _gn["need"] < 0 and _gn["lanes"] == 1 and not _gn["stop"], _gn
_gd = r.governor(_ux(93, 80), [], _day, _G, busy=3, ready=9); assert _gd["lanes"] == 1, _gd
for _lanes, _stop, _ready in ((5, False, 63), (0, True, 63), (0, False, 0), (0, False, None)):
    _in = {"lanes": _lanes, "stop": _stop, "why": "w"}; assert r.floor_clamp(_in, _ready) == _in, (_lanes, _stop, _ready)
def _pass(week, ready):
    (r.RUNS / "usage.json").write_text(_json.dumps({"five_h_pct": None, "week_pct": week, "at": _iso(_time.time() - 30), "week_reset": _iso(_time.time() + 163 * 3600)}))
    (r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 0, "stop": False, "at": _time.time()}))
    (r.RUNS / "override.json").write_text(_json.dumps(r.override_make("0", _time.time())))
    return r.governor_pass(0, ready=ready)
_dry1134 = r.DRY
for r.DRY in (False, True):
    assert _pass(8, 63)["lanes"] == 1, r.DRY
    _g = _pass(97.5, 63); assert _g["stop"] and r.governor_text(_g).startswith("governor: 0 lanes"), _g   # #698/#703 week hard stop unchanged
    assert _pass(8, 0)["lanes"] == 0
r.DRY = False; _pass(8, 63); assert _json.loads((r.RUNS / "governor.json").read_text())["lanes"] == 1
r.DRY = _dry1134
for _f in ("usage.json", "governor.json", "override.json", "usage_hist.jsonl"): (r.RUNS / _f).unlink(missing_ok=True)
print("ok #1134 lane floor after override")
# #1138 replay of the night of 28 Nov 23:28 (the owner's 'why zero'): the real samples since the 17:00 weekly reset (testdata), week 9%,
# 5h 11%, 1 busy cloud lane, 95 ready. The new algorithm gives at least 2 lanes.
_rp = [_json.loads(l) for l in (__import__("pathlib").Path(r.__file__).parent / "testdata" / "governor_replay_1128.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
_rnow = 1795901332.38
_ru = {"five_h_pct": 11, "five_h_reset": "2026-11-29T00:30:00.000Z", "week_pct": 9, "week_reset": "2026-12-05T15:00:00.000Z",
       "buckets": [{"kind": "five_hour", "pct": 11, "reset": "2026-11-29T00:30:00.000Z"}, {"kind": "seven_day", "pct": 9, "reset": "2026-12-05T15:00:00.000Z"}],
       "at": "2026-11-28T21:28:00.000Z"}
_rn = r.governor(_ru, _rp[:-1], _rnow, prev=0, busy=1, ready=95)      # #1516: that very night (23:28 Israel, over the week budget): the floor is 1, no night 0
assert _rn["n_lo"] == 1 and _rn["lanes"] == 1 and not _rn["stop"], _rn
_rg = r.governor(_ru, _rp[:-1], _rnow, prev=0, busy=1, ready=95)     # the switch off: the day floor 1 at night too
assert _rg["fit"] and 1.3 < _rg["b0"] < 1.55 and _rg["need"] < 0, _rg            # #1256: the base burn = the measured history (week 1% -> 9% in 5.6 h = 1.42%/h; the old dt^2 weighting said ~0.8), above the week budget
assert _rg["n_lo"] == 1 and _rg["lanes"] == 1 and not _rg["stop"], _rg           # the core itself: floor 1 while work is ready (was n_lo 0 -> 0 lanes)
assert "need 0.0%/h" not in _rg["why"] and "base burn" in _rg["why"], _rg["why"]   # a negative need is said as what it is
assert r.governor(_ru, _rp[:-1], _rnow, prev=0, busy=1, ready=95,
                  wins=[{"done": True, "eff": 2.0, "lanes": 1}, {"done": True, "eff": 1.0, "lanes": 3}])["lanes"] == 1   # the efficiency hold never goes under the floor
_rf = r.floor_clamp({**_rg, "shift": 1}, 95)
assert _rf["lanes"] >= 1 and _rf["shift"] == 0, _rf  # tight budget: lowered by model/effort (no raises), not by stopping
_rl = r.decision_line(_rf, busy=1)
assert _rl.startswith("1 lanes | rule: floor 1 (ready work") and "week 9%" in _rl and "base burn 1.4" in _rl and "95 ready" in _rl and "\n" not in _rl, _rl
# the plain line for the other rules
_rw = r.governor(_ux(40, 80), [], _now, _G, busy=3, ready=9)
assert r.decision_line(_rw, busy=3).startswith(f"{_rw['lanes']} lanes | rule: week pace"), r.decision_line(_rw, busy=3)
_rs = r.governor(_ux(98, 80), [], _now, _G, busy=3, ready=9)
assert r.decision_line(_rs, busy=3).startswith("0 lanes | rule: stop (week 98% >= "), r.decision_line(_rs, busy=3)
print("ok #1138 replay of 28 Nov gives 2 lanes, one plain line per decision")
# #1137: the manual override is applied to the core plan; week hard stops still win
def _pass1137(week, override=None):
    (r.RUNS / "usage.json").write_text(_json.dumps({"five_h_pct": None, "week_pct": week, "at": _iso(_time.time() - 30), "week_reset": _iso(_time.time() + 163 * 3600)}))
    (r.RUNS / "governor.json").write_text(_json.dumps({"lanes": 2, "stop": False, "at": _time.time()}))
    (r.RUNS / "override.json").unlink(missing_ok=True)
    if override: (r.RUNS / "override.json").write_text(_json.dumps(r.override_make(override, _time.time())))
    return r.governor_pass(0, ready=63)
_dry1137 = r.DRY
for r.DRY in (False, True):
    _g = _pass1137(8, "3"); assert _g["lanes"] == 3 and _g["override"]["n"] == 3, (r.DRY, _g)
    _g = _pass1137(97.5, "3"); assert _g["stop"] and r.governor_text(_g).startswith("governor: 0 lanes"), _g
r.DRY = False
_core = _pass1137(8); assert _core["lanes"] == 2 and "ai" not in _core, _core      # no override: the core's count
r.DRY = _dry1137
for _f in ("usage.json", "governor.json", "override.json", "usage_hist.jsonl"): (r.RUNS / _f).unlink(missing_ok=True)
print("ok #1137 override on the core plan")
print("ok #245 efficiency governor")
# #234: a run ends as DONE when its issue is closed or its lane PR is merged elsewhere (every wait loop checks, one gh call per poll)
_S0 = "2026-11-26T12:00:00Z"                         # run start
assert r.run_over("CLOSED", [], _S0) and r.run_over("OPEN", ["2026-11-26T12:30:00Z"], _S0)
assert not r.run_over("OPEN", [], _S0) and not r.run_over("", [], _S0) and not r.run_over(None, None, _S0)
assert not r.run_over("OPEN", ["2026-11-20T09:00:00Z"], _S0)          # reopened issue: lane/<n> PR merged BEFORE this run -> keep working
assert not r.run_over("OPEN", [None], _S0)
def _gq_(state, merged): return (state, merged)                  # #2438: the world the REST reads below answer (no GraphQL any more)
_calls = []
def _fr(out, rc=0):
    def f(cmd, **kw):
        _calls.append(cmd)
        if rc or not isinstance(out, tuple): return rc, out
        st, merged = out
        if "issue view" in " ".join(map(str, cmd)): return 0, _j.dumps({"state": st})
        if "--head lane/" in " ".join(map(str, cmd)): return 0, _j.dumps([{"mergedAt": m, "state": "MERGED"} for m in merged])
        return 0, "[]"
    return restfake.wrap(f)
assert r.issue_over(7, _S0, run_=_fr(_gq_("CLOSED", []))) and r.issue_over(7, _S0, run_=_fr(_gq_("OPEN", ["2026-11-26T13:00:00Z"])))
assert not r.issue_over(7, _S0, run_=_fr(_gq_("OPEN", [])))
assert not r.issue_over(7, _S0, run_=_fr(_gq_("OPEN", ["2026-11-01T13:00:00Z"])))      # #234 review: old merged lane PR of a reopened issue
assert not r.issue_over(7, _S0, run_=_fr("boom", rc=1)) and not r.issue_over(7, _S0, run_=_fr("not json"))   # gh failed: never end a run on an error
assert any("--head lane/7" in " ".join(map(str, c)) or "head=" in " ".join(map(str, c)) for c in _calls) and not any("graphql" in " ".join(map(str, c)) for c in _calls)   # #2438: REST only
# wait_remote: ended() -> {'state': 'ended'}; a final status still wins
_t = [0]
_seq = iter([{"state": "working"}, {"state": "working"}])
_ends = iter([False, True])
assert r.wait_remote(lambda: next(_seq), lambda s: _t.__setitem__(0, _t[0] + s), lambda: _t[0], 3600, 30, ended=lambda: next(_ends))["state"] == "ended" and _t[0] == 30
assert r.wait_remote(lambda: {"state": "done", "line": "RESULT: DONE x"}, lambda s: None, lambda: 0, 100, 30, ended=lambda: True)["state"] == "done"
# remote_worker / remote_review / remote_fix raise Ended instead of waiting 3 h
_ok = lambda *a, **k: {"ok": True, "session": "s", "url": "u"}
for _f in (lambda: r.remote_worker(7, "pack", False, _ok, lambda: {"state": "working"}, lambda s: None, lambda: 0, ended=lambda: True),
           lambda: r.remote_review(7, 9, "", _ok, lambda: {"state": "working"}, lambda s: None, lambda: 0, ended=lambda: True),
           lambda: r.remote_fix(7, "s", "fix", lambda *a: {"ok": True}, _ok, lambda: {"state": "working"}, lambda s: None, lambda: 0, ended=lambda: True)):
    try: _f(); assert False, "no Ended"
    except r.Ended: pass
# ci_merge: merged / closed elsewhere -> ('ended',), never merges or reruns
def _cm2(seq, **kw):
    it, log = iter(seq), []
    return r.ci_merge(lambda: next(it), lambda: log.append("rerun"), lambda: log.append("merge") or True, lambda s: log.append("sleep"), **kw), log
assert _cm2([_ck("pending")] * 3, ended=iter([False, True]).__next__) == (("ended",), ["sleep"])
assert _cm2([_ck("pass")], ended=lambda: True) == (("ended",), [])
# process_locked: a remote run whose issue got closed -> DONE, in-progress dropped, worktree + windows cleaned, no block
import restfake
_run_answers = restfake.wrap(lambda cmd, *a, **k: (0, '{"comments": []}' if cmd[1:3] == ["issue", "view"] else ""))   # #4301: the RESULT-line issue read is answered
_saved = {k: getattr(r, k) for k in ("gh", "run", "set_labels", "stat", "remove_worktree", "close_windows", "block", "issue_over", "set_where")}
_saved_remote = (r.remote.start, r.remote.status)
_lab, _did = [], []
r.gh = lambda *a, **k: (0, ""); r.stat = lambda *a, **k: None; r.set_where = lambda *a: None
r.run = _run_answers   # #4301: the RESULT-line issue read must be answered (a refused read is unknown, not 'no PR')
r.set_labels = lambda n, add=(), remove=(): _lab.append((tuple(add), tuple(remove)))
r.remove_worktree = lambda *a, **k: _did.append("wt"); r.close_windows = lambda n: _did.append("win")
r.block = lambda *a, **k: _did.append("block"); r.issue_over = lambda n, since: bool(since)
r.remote.start = _ok; r.remote.status = lambda n, since=None: {"state": "working"}
try:
    _res = r.process_locked({"number": 7, "labels": ["pack"]}, "remote")
finally:
    for k, v in _saved.items(): setattr(r, k, v)
    r.remote.start, r.remote.status = _saved_remote
assert _res.startswith("DONE") and "block" not in _did and "wt" in _did and "win" in _did, (_res, _did)
assert _lab[-1] == ((), ("in-progress",)), _lab
# #246: a MERGED claude/* PR (found by remote.find_pr) ends the run too
def _fr246(cmd, **kw):
    line = " ".join(map(str, cmd))
    if "graphql" in line: return 0, _gq_("OPEN", [])
    if "--head lane/7" in line: return 0, "[]"
    if "issue view 7" in line: return 0, _j.dumps({"comments": []})
    if "pr list" in line and "--head" not in line: return 0, _j.dumps([{"number": 9, "state": "MERGED", "headRefName": "claude/github-issue-7-abc", "mergedAt": "2026-11-26T13:00:00Z", "body": "Fixes #7"}])
    return 0, "[]"
_fr246 = restfake.wrap(_fr246)
assert r.issue_over(7, _S0, run_=_fr246)
assert not r.issue_over(7, "2026-11-26T14:00:00Z", run_=_fr246)         # merged before this run started
print("ok run ends when its issue is closed or PR merged (#234)")
# #250: one pass at a time; a failed spawn gives in-progress back only when no run-<n> is live, never on name_taken
assert r.may_give_back(7, "boom", []) is True
assert r.may_give_back(7, "error: name_taken run-7", []) is False
assert r.may_give_back(7, "boom", [{"name": "run-7", "state": "live"}]) is False
assert r.may_give_back(7, "boom", [{"name": "run-7", "state": "exited"}, {"name": "run-70", "state": "live"}]) is True
_lab2 = []
_saved = {k: getattr(r, k) for k in ("set_labels", "set_where")}
r.set_labels = lambda n, add=(), remove=(): _lab2.append((n, tuple(add), tuple(remove))); r.set_where = lambda *a: None
try:
    _res2 = r.start_chosen([{"number": 5}, {"number": 6}, {"number": 8}], {5: "remote", 6: "local", 8: "local"},
                           spawn_=lambda a: (0, "") if a[0] == "5" else (1, "name_taken" if a[0] == "6" else "boom"),
                           terms_=lambda: [])
finally:
    for k, v in _saved.items(): setattr(r, k, v)
assert _res2 == [(5, "started"), (6, "not started (run already live)"), (8, "not started (hc run failed)")], _res2
assert (6, (), ("in-progress",)) not in _lab2 and (8, (), ("in-progress",)) in _lab2, _lab2
# the pass lock: a second pass exits at once while the first holds it
_ran = []
with r.FileLock("pass"):
    assert r.one_pass(lambda: _ran.append(1) or 0) == 0 and _ran == []
assert r.one_pass(lambda: _ran.append(1) or 0) == 0 and _ran == [1]
assert not (r.RUNS / "pass.lock").exists()
print("ok one pass at a time (#250)")
# #1067: a pass holding pass.lock over pass_lock_max_min (10) is ended by the watchdog itself; younger or dead holders are left to the normal takeover
import time as _t
assert W.pass_lock_decision(None, True, 1000, 10) == "ok"
assert W.pass_lock_decision((1, "", 1000 - 9 * 60), True, 1000, 10) == "ok"
assert W.pass_lock_decision((1, "", 1000 - 11 * 60), True, 1000, 10) == "end"
assert W.pass_lock_decision((1, "", 1000 - 11 * 60), False, 1000, 10) == "clear"
_killed, _said = [], []
(r.RUNS).mkdir(exist_ok=True)
(r.RUNS / "pass.lock").write_text(f"{os.getpid()}\n\n{_t.time() - 15 * 60:.0f}", encoding="utf-8")
_save_alive = r.pid_alive; r.pid_alive = lambda pid: True
try: assert W.pass_lock_tick(now=_t.time(), kill=lambda pid: _killed.append(pid), say=lambda *a: _said.append(a)) == "ended"
finally: r.pid_alive = _save_alive
assert _killed == [os.getpid()] and not (r.RUNS / "pass.lock").exists() and _said and _said[0][0] == "PASS-LOCK", (_killed, _said)
assert W.pass_lock_tick(now=_t.time(), kill=lambda pid: _killed.append(pid), say=lambda *a: None) == "ok"     # no lock: nothing to do
print("ok #1067 stuck pass ended by the watchdog")

# #186: no '## Acceptance' section -> the runner refuses the issue (stays ready, one batched inbox line per hour)
assert r.has_acceptance("Goal\n\n## Acceptance\n- [ ] a\n")
assert r.has_acceptance("### Acceptance (3 points)\n- a")
assert not r.has_acceptance("see the acceptance list") and not r.has_acceptance("") and not r.has_acceptance(None)
_qa = [{"number": 1, "labels": [R, "pack"], "createdAt": "1", "body": "## Acceptance\n- a"},
       {"number": 2, "labels": [R, "pack"], "createdAt": "2", "body": "no section"},
       {"number": 3, "labels": ["in-progress", "pack"], "createdAt": "3", "body": ""},        # already running: never refused
       {"number": 4, "labels": [R, "pack", "manual"], "createdAt": "4", "body": ""}]       # hand work: runner ignores it
assert nums(r.no_acceptance(_qa)) == [2]
assert nums(r.no_acceptance(_qa + [{"number": 6, "labels": [R, "P0"], "createdAt": "6", "body": ""}, {"number": 7, "labels": [R, "express"], "createdAt": "7", "body": ""},
                                   {"number": 8, "labels": [R, "bug"], "createdAt": "8", "body": ""}])) == [2]          # P0 / express / bug are exempt
assert r.acceptance_line([_qa[1], _qa[0]]) == "add Acceptance lists: #2 #1"
assert r.acceptance_due(0, 5000) and not r.acceptance_due(1000, 1000 + 3599) and r.acceptance_due(1000, 1000 + 3600)
import tempfile as _tf
_saved = {k: getattr(r, k) for k in ("hc", "USE_HERDR", "RUNS")}
_sent2 = []
r.hc = lambda *a, **k: _sent2.append(a); r.USE_HERDR = True; r.RUNS = Path(_tf.mkdtemp())
try:
    assert r.ask_acceptance([_qa[1]], now=10000) and not r.ask_acceptance([_qa[1]], now=10000 + 60)     # once per hour, no per-issue pings
    assert r.ask_acceptance([_qa[1]], now=10000 + 3600) and not r.ask_acceptance([], now=99999)
finally:
    for k, v in _saved.items(): setattr(r, k, v)
assert _sent2[0][:3] == ("send", "inbox", "add Acceptance lists: #2") and len(_sent2) == 2, _sent2
# worker: build exactly the Acceptance list; reviewer: FIX only for a missed acceptance point, wrong behaviour or a failing test
for _w in (r.worker_prompt(7, "pack"), r.remote_worker_prompt(7, "pack")):
    assert "## Acceptance" in _w and "Out of scope" in _w, _w
for _v in (r.review_prompt(7, 9), r.remote_review_prompt(7, 9)):
    assert "missed Acceptance point" in _v and "PASS-NOTES" in _v, _v
# gate(): shared by the pass and the watchdog idle alarm; hc raising must not crash ask_acceptance
_g, _gr = r.gate(_qa)
assert nums(_gr) == [2] and "ready-for-agent" not in _g[1]["labels"] and nums(r.select(_g, 3)) == [1]
def _boom(*a, **k): raise FileNotFoundError("hc")
_saved = {k: getattr(r, k) for k in ("hc", "USE_HERDR", "RUNS")}
r.hc = _boom; r.USE_HERDR = True; r.RUNS = Path(_tf.mkdtemp())
try:
    assert r.ask_acceptance([_qa[1]], now=10000) is False and not (r.RUNS / "acceptance_ask.txt").exists()
finally:
    for k, v in _saved.items(): setattr(r, k, v)
import json, watchdog as _W
_saved_gh = _W.R.gh; _W.R.gh = lambda *a, **k: (0, json.dumps([{"number": 2, "labels": [{"name": R}], "createdAt": "2", "updatedAt": "2", "title": "t", "body": "no section"}]) if a[0] == "issue" else "[]")
_W._alarm["free_since"] = None
try:
    _W.alarms_once(now=1000.0)
    assert _W._alarm["free_since"] is None, "refused issue must not count as startable work"
finally:
    _W.R.gh = _saved_gh
print("ok acceptance (#186)")
# #137: cloud start refused -> local lane if free, else wait; one note per hour; dead session -> retry once, then STUCK
_t = [0]
def _clk(): return _t[0]
def _sl(x): _t[0] += x
_starts, _notes = [], []
def _st2(n, task, cwd): _starts.append(task); return {"ok": True, "session": f"s{len(_starts)}", "url": f"u{len(_starts)}"}
_seq = iter([{"state": "working"}] * 3 + [{"state": "done", "line": "RESULT: DONE p"}])
_res = r.remote_worker(7, "pack", False, _st2, lambda: next(_seq), _sl, _clk, 60, 30, comment=_notes.append)
assert _res == "RESULT: DONE p" and len(_starts) == 2 and len(_notes) == 1 and "u1" in _notes[0] and "retry" in _notes[0].lower(), (_res, _notes)
assert "continue" in _starts[1] and "continue" not in _starts[0]          # the retry continues pushed work on lane/7
assert not any(l.startswith(("RESULT:", "QUESTION:", "Runner: started (")) for l in _notes[0].splitlines())   # never read as a marker / a new run
_starts.clear(); _notes.clear(); _t[0] = 0
_res = r.remote_worker(7, "pack", False, _st2, lambda: {"state": "working"}, _sl, _clk, 60, 30, comment=_notes.append)
assert _res.startswith("RESULT: STUCK") and "twice" in _res and "u1" in _res and "u2" in _res and len(_starts) == 2 and len(_notes) == 1, _res
# pause + note throttle (pure)
assert not r.remote_paused({}, 10_000) and r.remote_paused({"at": 10_000}, 10_000 + 3599) and not r.remote_paused({"at": 10_000}, 10_000 + 3600)
assert r.note_due({}, 5) and not r.note_due({"noted": 100}, 100 + 3599) and r.note_due({"noted": 100}, 100 + 3600)
assert r.lanes_now(4, {"at": 100}, 200) == 0 and r.lanes_now(4, {"at": 100}, 100 + 3600) == 4 and r.lanes_now(4, {}, 5) == 4
# #1364: a name_taken answer of the local terminal tool (a same-named window is open) is no cloud refusal: no pause; a real refusal still pauses
assert r.refusal_pauses("name_taken") is False and r.refusal_pauses("error: name_taken remote-7") is False
assert r.refusal_pauses("Error: usage limit") is True
# #1364: while a pause is on, the pass / --dry-run say so with the reason and the end time
_pw = r.pause_why({"at": 1000, "error": "Error: usage limit", "issue": 7}, 1500)
assert "cloud starts paused" in _pw and "usage limit" in _pw and "until" in _pw, _pw
assert r.pause_why({}, 1500) == "" and r.pause_why({"at": 1000, "error": "x"}, 1000 + 3600) == ""
# record_refusal: state file + one orchestrator note and one watchdog.log line per hour, however many starts fail
import tempfile as _tf, pathlib as _pl
_saved = {k: getattr(r, k) for k in ("RUNS", "tell_orchestrator")}
r.RUNS = _pl.Path(_tf.mkdtemp(prefix="runs137-")); _told = []; r.tell_orchestrator = _told.append
try:
    assert r.record_refusal(7, "Error: usage limit", now=1000) is True
    assert r.record_refusal(8, "Error: usage limit", now=1100) is False          # second refusal within the hour: no new note
    assert r.remote_paused(r.refusal_state(), 1200)
    assert r.record_refusal(9, "Error: x", now=1000 + 3600) is True
    _wl = (r.RUNS / "watchdog.log").read_text(encoding="utf-8").splitlines()
    assert len(_told) == 2 and len(_wl) == 2 and "#7" in _told[0] and "usage limit" in _wl[0], (_told, _wl)
finally:
    for k, v in _saved.items(): setattr(r, k, v)
# #5596: a network reset is no refusal by the cloud: a short pause that backs off up to the 1 h; other refusals keep the hour
_saved = {k: getattr(r, k) for k in ("RUNS", "tell_orchestrator")}
_told = []; r.tell_orchestrator = _told.append
def _blip_runs(): r.RUNS = _pl.Path(_tf.mkdtemp(prefix="runs5596-"))
def _paused_s(at):
    """How long after `at` cloud starts stay paused (s, to the second)."""
    return next(s for s in range(0, 2 * 3600) if not r.remote_paused(r.refusal_state(), at + s))
try:
    for _net in ("read ECONNRESET", "connect ETIMEDOUT 1.2.3.4:443", "Error: socket hang up", "Error: Cloud session create failed: timeout of 15000ms exceeded",      # the last one: 25 Dec, #5519
                 "Error: Cloud session create failed: connect ECONNREFUSED 1.2.3.4:443", "getaddrinfo ENOTFOUND api.example.com", "getaddrinfo EAI_AGAIN api.example.com", "Error: Cloud session create failed: Network Error"):
        _blip_runs(); r.record_refusal(7, _net, now=1000)
        assert 120 <= _paused_s(1000) <= 300, (_net, _paused_s(1000))
    # several lanes hit by the same blip = one blip: no longer pause
    r.record_refusal(8, "read ECONNRESET", now=1001); assert _paused_s(1000) <= 300, _paused_s(1000)
    for _net in ("Error: Cloud session create failed: timeout of 15000ms exceeded", "read ECONNRESET"):
        _blip_runs(); _told.clear(); _t5, _lens = 1000, []
        for _ in range(8):                                        # it fails again as soon as each pause ends
            r.record_refusal(7, _net, now=_t5); _lens.append(_paused_s(_t5)); _t5 += _lens[-1] + 60
        assert _lens[0] <= 300 and _lens[1] > _lens[0] and _lens == sorted(_lens) and _lens[-1] == _lens[-2] == 3600, (_net, _lens)
        assert "cloud start network error" in _told[0] and _net in _told[0] and "paused 3 min" in _told[0], _told
    for _real in ("Error: login revoked", "Error: Cloud session create failed: Request failed with status code 403", "Error: Cloud session create failed: limit"):
        _blip_runs(); r.record_refusal(7, _real, now=1000); assert _paused_s(1000) == 3600 and not r.answer_lost(_real), _real
    # a create whose answer was lost may have made a session; one that never connected did not
    assert r.answer_lost("Error: Cloud session create failed: timeout of 15000ms exceeded") and r.answer_lost("read ECONNRESET") and r.answer_lost("socket hang up")
    assert not r.answer_lost("connect ETIMEDOUT 1.2.3.4:443") and not r.answer_lost("connect ECONNREFUSED 1.2.3.4:443") and not r.answer_lost("getaddrinfo ENOTFOUND x")
    import runner_pause
    _write_pause = runner_pause.write_refusal
    def _checked_pause_write(state):
        assert r.FileLock("remote_refused").info()[0] == os.getpid()
        _write_pause(state)
    runner_pause.write_refusal = _checked_pause_write
    try:
        _blip_runs()
        r.record_refusal(7, "read ECONNRESET", now=1000)
        r.record_refusal(7, "read ECONNRESET", now=1180)
        assert _paused_s(1180) == 360
        r.note_started()
        r.record_refusal(7, "read ECONNRESET", now=1540)
        assert _paused_s(1540) == 180
    finally:
        runner_pause.write_refusal = _write_pause
    _blip_runs(); r.record_refusal(7, "read ECONNRESET", now=1000); r.record_refusal(7, "read ECONNRESET", now=1000 + 86400)
    assert _paused_s(1000 + 86400) <= 300                          # a day later: a new single blip
    _blip_runs(); _told.clear(); r.record_refusal(7, "read ECONNRESET", now=1000)
    assert r.record_refusal(8, "Error: usage limit", now=1100) is True and _paused_s(1100) == 3600, _told   # a real refusal: 1 h, told at once
    r.record_refusal(9, "read ECONNRESET", now=1200)                          # a late blip never shortens a real pause
    assert _paused_s(1100) == 3600 and "usage limit" in r.pause_why(r.refusal_state(), 1300)
finally:
    for k, v in _saved.items(): setattr(r, k, v)
# process_locked: refused start, no local lane free -> WAITING (in-progress dropped, not blocked); local lane free -> runs locally
_saved = {k: getattr(r, k) for k in ("gh", "run", "set_labels", "stat", "remove_worktree", "close_windows", "block", "issue_over",
                                       "set_where", "record_refusal", "local_lane_free", "agent")}
_saved_remote = r.remote.start
_lab, _did, _wh = [], [], []
r.gh = lambda *a, **k: (_did.append(("gh",) + a), (0, ""))[1]; r.run = _run_answers; r.stat = lambda *a, **k: None
r.set_where = lambda n, w: _wh.append(w); r.set_labels = lambda n, add=(), remove=(): _lab.append((tuple(add), tuple(remove)))
r.remove_worktree = lambda *a, **k: None; r.close_windows = lambda n: None
r.block = lambda *a, **k: _did.append("block"); r.issue_over = lambda n, since: False
r.record_refusal = lambda n, err, now=None: _did.append(("refused", err)) or True
r.remote.start = lambda *a, **k: {"ok": False, "error": "Error: Cloud session create failed: limit"}
r.agent = lambda *a, **k: (_did.append("agent"), ("out", "RESULT: STUCK test stop"))[1]
try:
    r.local_lane_free = lambda n: False
    _res = r.process_locked({"number": 7, "labels": ["pack"]}, "remote")
    assert _res.startswith("WAITING") and "block" not in _did and "agent" not in _did and ("refused", "Error: Cloud session create failed: limit") in _did, (_res, _did)
    assert _lab[-1] == ((), ("in-progress",)), _lab
    assert any(c[0] == "gh" and "comment" in c and any("back in the queue" in str(x) and "refused" in str(x) for x in c) for c in _did if isinstance(c, tuple)), _did   # #247 (PR #254): the 'started' comment is not left standing
    _did.clear(); _wh.clear()
    r.local_lane_free = lambda n: True
    _res = r.process_locked({"number": 7, "labels": ["pack"]}, "remote")
    assert "agent" in _did and _wh[-1] == "local", (_res, _did, _wh)       # ran in the local lane (agent stub then stops it)
    assert any(c[0] == "gh" and "comment" in c and any("locally" in str(x) for x in c) for c in _did if isinstance(c, tuple))
    # #5596: a timed-out create may have made a session after all: no second worker for #7 (no local lane, no other provider), only #7 is held
    import provider_run as _pr5596; _sv5596 = (r.RUNS, r.tell_orchestrator, _pr5596.refused)
    r.RUNS = _pl.Path(_tf.mkdtemp(prefix="runs5596-")); r.tell_orchestrator = lambda *a, **k: None
    _pr5596.refused = lambda *a: _did.append("other provider") or ""
    r.remote.start = lambda *a, **k: {"ok": False, "error": "Error: Cloud session create failed: timeout of 15000ms exceeded"}
    try:
        _did.clear()
        _res = r.process_locked({"number": 7, "labels": ["pack"]}, "remote")
        assert _res.startswith("WAITING: cloud start network error") and "agent" not in _did and "other provider" not in _did, (_res, _did)
        assert ("refused", "Error: Cloud session create failed: timeout of 15000ms exceeded") in _did and _lab[-1] == ((), ("in-progress",)), (_did, _lab)
        assert r.issue_held(7) and not r.issue_held(8), r.holds_state()
        _said = [str(c[-1]) for c in _did if c[:2] == ("gh", "issue") and "Runner: cloud start network error" in str(c[-1])]
        assert len(_said) == 1 and "timeout of 15000ms exceeded" in _said[0] and "held 1 h" in _said[0] and "back in the queue" in _said[0], _said
        _did.clear(); r.remote.start = lambda *a, **k: {"ok": False, "error": "connect ECONNREFUSED 1.2.3.4:443"}      # never reached the cloud: no session, the old way
        r.process_locked({"number": 8, "labels": ["pack"]}, "remote")
        assert "other provider" in _did and "agent" in _did and not r.issue_held(8), _did
        from unittest.mock import patch
        _did.clear()
        with patch.object(r, "project_start_where", return_value="remote"):
            _res = r.process_locked({"number": 8, "labels": ["pack"]}, "remote")
        assert _res.startswith("WAITING: cloud start network error (connect ECONNREFUSED"), _res
        assert "other provider" in _did and "agent" not in _did, _did
    finally:
        r.RUNS, r.tell_orchestrator, _pr5596.refused = _sv5596
    # #1343: the wait ended because GitHub closed the issue at merge (`Fixes #n`): the Ended branch runs the LIVE gate (merged) or skips it (not merged)
    _fin = []; _sv1343 = {k: getattr(r, k) for k in ("find_pr_merged", "finish_issue", "live_proof_retry", "log_runner_fix", "deploy_text", "merged_proof")}
    def _ended(*a, **k): raise r.Ended("CI merge")
    r.agent = _ended; r.log_runner_fix = lambda *a, **k: None; r.deploy_text = lambda log: "deploy runs in GitHub Actions"; r.merged_proof = lambda n: ""
    r.live_proof_retry = lambda: (None, "LIVE check could not run (2026-12-01): rc 2")
    r.finish_issue = lambda n, text, live=None: _fin.append((n, text, live)) and False
    try:
        r.find_pr_merged = lambda n, since=None: True
        _res = r.process_locked({"number": 7, "labels": ["pack"]}, "remote")
        assert _res.startswith("DONE closed or merged elsewhere") and len(_fin) == 1 and _fin[0][0] == 7 and _fin[0][2][0] is None and "Merged to" in _fin[0][1], (_res, _fin)
        _fin.clear(); r.find_pr_merged = lambda n, since=None: False
        _res = r.process_locked({"number": 7, "labels": ["pack"]}, "remote")
        assert _res.startswith("DONE closed or merged elsewhere") and _fin == [], (_res, _fin)   # closed by hand, no merge: no gate
    finally:
        for k, v in _sv1343.items(): setattr(r, k, v)
finally:
    for k, v in _saved.items(): setattr(r, k, v)
    r.remote.start = _saved_remote
if r.LOCAL_LANES == 0: assert r.local_lane_free(7) is False              # 0 local lanes (config now): never free, no gh call
print("ok cloud fallback (#137)")
# #1841: a re-run of a batch whose PR is merged is DONE, not STUCK; a closed issue is never blocked; a real "DONE but no PR at all" still is
_sv = {k: getattr(r, k) for k in ("gh", "find_pr_merged", "issue_state_live", "cur_repo")}
def _pr_view(state, body, head="claude/x"):
    return lambda *a, **k: (0, json.dumps({"state": state, "body": body, "headRefName": head}))
try:
    r.cur_repo = lambda: r.REPO
    r.find_pr_merged = lambda n, since=None: False; r.issue_state_live = lambda n: "OPEN"
    r.gh = _pr_view("MERGED", "Fixes #2002\nFixes #2004")
    assert r.merged_elsewhere(2004, "RESULT: DONE https://github.com/%s/pull/77" % r.REPO), "merged PR with Fixes for the issue: done"
    r.gh = _pr_view("MERGED", "Fixes #5")
    assert not r.merged_elsewhere(2004, "RESULT: DONE https://github.com/%s/pull/77" % r.REPO), "a merged PR of another issue is not this one"
    r.gh = _pr_view("OPEN", "Fixes #2004")
    assert not r.merged_elsewhere(2004, "RESULT: DONE https://github.com/%s/pull/77" % r.REPO), "an open PR is not merged"
    assert not r.merged_elsewhere(2004, "RESULT: DONE"), "DONE with no PR at all stays blocked"
    r.find_pr_merged = lambda n, since=None: True
    assert r.merged_elsewhere(2004, "RESULT: DONE"), "a merged lane/<n> PR"
    r.find_pr_merged = lambda n, since=None: False; r.issue_state_live = lambda n: "CLOSED"
    assert r.merged_elsewhere(1861, ""), "closed issue (1861/1862): no 'no open PR'"
finally:
    for k, v in _sv.items(): setattr(r, k, v)
assert issubclass(r.EndedMerged, r.Ended)
_s = Path(r.__file__).read_text(encoding="utf-8")
assert _s.count("merged_elsewhere(n, res, since=started)") == 2 and "isinstance(e, EndedMerged)" in _s, "both 'no open PR' sites and the Ended handler use it"
# batch PR with 3 Fixes + the batch issue: GitHub closes all four at merge (the runner appends the batch issue's own Fixes line)
assert r.pr_issues("Fixes #2002\nFixes #1983\nFixes #1841\nFixes " + r.REPO + "#2004") == [2002, 1983, 1841, 2004]
print("ok #1841 merged batch re-run is done")
# #248: watchdog backstop: reap run windows of closed issues, escalate stuck runs
_rt = [{"name": f"run-{n}", "state": "live", "address": f"a{n}"} for n in (1, 2, 3, 4)] + [{"name": "run-pass-9", "state": "live", "address": "ap"}, {"name": "run-5", "state": "finished", "address": "a5"}]
_cs = {1: 1000.0, 2: 1000.0 + 590, 3: 1000.0, 5: 1000.0}                       # 1 old, 2 inside grace, 3 lock holder, 4 open, 5 finished window
assert W.reap_runs(_rt, _cs, 1000.0 + 600, lock_holder=3) == [("a1", 1)], W.reap_runs(_rt, _cs, 1600.0, 3)
assert W.reap_runs(_rt, {1: 1000.0}, 1000.0 + 599, None) == []                   # inside grace -> keep
assert W.lock_holder_issue((7, "#3 CI merge", 0)) == 3 and W.lock_holder_issue(None) is None
_calls, _said = [], []
_hc = lambda *a, **k: _calls.append(("hc",) + a) or (0, "")
_gh = lambda *a, **k: _calls.append(("gh",) + a) or (0, json.dumps([{"number": 1, "state": "CLOSED"}, {"number": 4, "state": "OPEN"}]))
W.closed_seen.clear()
assert W.reap_tick(_rt, now=5000.0, gh=_gh, hc=_hc, say=_said.append, holder=None) == []          # first sight: grace starts
assert W.reap_tick(_rt, now=5000.0 + 601, gh=_gh, hc=_hc, say=_said.append, holder=None) == [("a1", 1)]
assert ("hc", "kill", "a1") in [c[:3] for c in _calls] and ("gh", "issue", "edit", "1", "--remove-label", "in-progress") in _calls and len(_said) == 1
_calls.clear(); W.closed_seen.clear()
assert W.reap_tick(_rt, now=9e9, gh=lambda *a, **k: (1, "boom"), hc=_hc, say=_said.append, holder=None) == [] and not _calls   # gh error -> keep
print("ok reap closed runs (#248)")
_sr = [{"name": "run-8", "state": "live"}, {"name": "run-9", "state": "live"}]
_stt = {}
al, lanes = W.stuck_runs(_sr, {8: 0.0, 9: 7000.0}, 7300.0, 2, _stt)               # 8 silent 2.03 h, 9 fresh
assert [n for n, _ in al] == [8] and lanes == [], (al, lanes)
al, lanes = W.stuck_runs(_sr, {8: 0.0, 9: 7000.0}, 7300.0 + 1700, 2, _stt)        # < 30 min later: nothing
assert al == [] and lanes == []
al, lanes = W.stuck_runs(_sr, {8: 0.0, 9: 7000.0}, 7300.0 + 1800, 2, _stt)        # 30 min: again, counted
assert [n for n, _ in al] == [8] and lanes == [8], (al, lanes)
al, lanes = W.stuck_runs(_sr, {8: 0.0, 9: 16000.0}, 7300.0 + 9000, 2, _stt)        # only once
assert al == [] and lanes == [8]
al, lanes = W.stuck_runs(_sr, {8: 7300.0 + 9000, 9: 16000.0}, 7300.0 + 9001, 2, _stt)   # it moved: cleared
assert al == [] and lanes == []
print("ok stuck escalation (#248)")
# #521: a requeued run (no live run-<n> terminal, or its issue lost in-progress) is dropped: no STILL-stuck alarm, no stuck lane
_st5 = {5: {"m": 0.0, "at": 7300.0, "again": False}}
al, lanes = W.stuck_runs([], {5: 0.0}, 7300.0 + 1800, 2, _st5)                                   # no live terminal
assert al == [] and lanes == [] and 5 not in _st5, (al, lanes, _st5)
_st5 = {5: {"m": 0.0, "at": 7300.0, "again": False}}
_v5 = [{"name": "run-5", "state": "live", "virtual": True}]                                       # poller still lists it
al, lanes = W.stuck_runs(_v5, {5: 0.0}, 7300.0 + 1800, 2, _st5, held=set())                       # but in-progress is gone
assert al == [] and lanes == [] and 5 not in _st5, (al, lanes, _st5)
_st5 = {5: {"m": 0.0, "at": 7300.0, "again": False}}
al, lanes = W.stuck_runs(_v5, {5: 0.0}, 7300.0 + 1800, 2, _st5, held={5})                         # still in-progress: alarm
assert [n for n, _ in al] == [5] and lanes == [5], (al, lanes)
_st5 = {5: {"m": 0.0, "at": 7300.0, "again": False}}
al, lanes = W.stuck_runs(_v5, {5: 0.0}, 7300.0 + 1800, 2, _st5, held=None)                        # labels unreadable: as before
assert [n for n, _ in al] == [5]
# stuck_tick end to end with fakes: stuck_lanes.json loses run-5, nothing told
_sv = (W.tell, W.run_mtime, W.R.gh, dict(W._stuck)); _told5 = []
W.tell = W._send_orch = _told5.append; W.run_mtime = lambda n: 0.0
W.R.gh = lambda *a, **k: (0, _json.dumps([]))                                                    # no issue is in-progress
W._stuck.clear(); W._stuck[5] = {"m": 0.0, "at": 7300.0, "again": True}
(W.R.RUNS / "stuck_lanes.json").write_text("[5]", encoding="utf-8")
W.stuck_tick(_v5, now=7300.0 + 1800)
assert _told5 == [] and _json.loads((W.R.RUNS / "stuck_lanes.json").read_text(encoding="utf-8")) == [] and 5 not in W._stuck
W._stuck.clear(); W._stuck[5] = {"m": 0.0, "at": 7300.0, "again": True}
W.stuck_tick([], now=7300.0 + 1800)                                                               # no live terminal
assert _told5 == [] and _json.loads((W.R.RUNS / "stuck_lanes.json").read_text(encoding="utf-8")) == []
W.tell, W.run_mtime, W.R.gh = _sv[:3]; W._stuck.clear(); W._stuck.update(_sv[3])
print("ok requeued run dropped from stuck lanes (#521)")
# #135: a cloud QUESTION parks the issue (lane freed, owner asked); the owner's answer resumes the same session
_saved = {k: getattr(r, k) for k in ("gh", "set_labels", "tell_orchestrator")}
_lab, _gh, _told = [], [], []
r.gh = lambda *a, **k: (_gh.append(a), (0, ""))[1]
r.set_labels = lambda n, add=(), remove=(): _lab.append((n, tuple(add), tuple(remove)))
r.tell_orchestrator = _told.append
import owner_q as _oq
_posted, _oq_post = [], _oq.post
_oq.post = lambda w, q, tail="", gh=None, **kw: _posted.append((w, q)) or "https://q"
try:
    try: r.park_remote(7, "QUESTION: red or green?"); assert False, "no Parked"
    except r.Parked: pass
    assert _lab == [(7, ("blocked", "ready-for-human"), ("in-progress",))], _lab
    assert _posted == [("remote-7", "QUESTION: red or green?")]                      # 'needs you' in the questions issue, panel, dashboard
    assert _told and "#7" in _told[0] and "red or green?" in _told[0]                 # the orchestrator is told
    _c = [a for a in _gh if a[:3] == ("issue", "comment", "7")]
    assert _c and _c[0][-1].startswith("Parked (cloud)") and not r.remote.MARK.search(_c[0][-1])   # the park comment is no new QUESTION/RESULT
    # resume: answer stored for the next run, labels back, the orchestrator told
    _lab.clear(); _gh.clear(); _told.clear()
    r.resume_remote(7, "green")
    assert r.take_answer(7) == "green" and r.take_answer(7) is None                  # read once
    assert _lab == [(7, (), ("blocked", "ready-for-human"))] and _told
    assert any(a[:3] == ("issue", "comment", "7") and a[-1].startswith("Runner:") for a in _gh)
    # the watchdog tick: parked cloud issues with an answer resume; others stay
    (r.RUNS / "8").mkdir(parents=True, exist_ok=True); (r.RUNS / "8" / "where").write_text("remote")
    (r.RUNS / "9").mkdir(parents=True, exist_ok=True); (r.RUNS / "9" / "where").write_text("remote")
    _lab.clear()
    _list_wrong = [{"number": 8, "comments": [{"body": "QUESTION: a or b?"}, {"body": _oq.answer_body("abcdef012345", "b")}]}]   # #3054: a record of another question resumes nothing
    assert r.remote.answer_after_question(_list_wrong[0]["comments"], 8) == ""
    (r.RUNS / "11").mkdir(parents=True, exist_ok=True); (r.RUNS / "11" / "where").write_text("remote")
    _list = [{"number": 8, "comments": [{"body": "QUESTION: a or b?"}, {"body": "Parked (cloud): x"}, {"body": _oq.answer_body(_oq.key_of("remote-8", "QUESTION: a or b?"), "b")}]},   # #3054: the record carries the key of this question
             {"number": 11, "comments": [{"body": "QUESTION: a or b?"}, {"body": "HOLD (owner-merge) on PR #557; re-parked."}]},   # #608: the orchestrator's note is no owner answer
             {"number": 9, "comments": [{"body": "QUESTION: a or b?"}]},                           # no answer yet
             {"number": 10, "comments": [{"body": "QUESTION: a or b?"}, {"body": "b"}]}]           # not a cloud run: the old local flow
    r.gh = lambda *a, **k: (_gh.append(a), (0, json.dumps([{"number": i["number"], "labels": []} for i in _list])) if a[:2] == ("issue", "list") else (0, ""))[1]
    _rr = r.remote.rest      # #2438: the list has no comments; each issue's comments are one REST read
    r.remote.rest = lambda run_, kind, sub, n, *a, **k: (0, json.dumps({"comments": next(i["comments"] for i in _list if i["number"] == int(n))}))
    try: assert r.resume_answered() == [8]
    finally: r.remote.rest = _rr
    assert r.take_answer(8) == "b" and r.take_answer(9) is None and r.take_answer(10) is None and r.take_answer(11) is None
    _la = next(a for a in _gh if a[:2] == ("issue", "list"))
    assert "blocked" in _la and "ready-for-human" in _la
    r.gh = lambda *a, **k: (1, "gh down")
    assert r.resume_answered() == []
finally:
    for k, v in _saved.items(): setattr(r, k, v)
    _oq.post = _oq_post
# remote_resume: the answer goes to the same session; send fails / no session -> a new session with the issue thread
sent, starts = [], []
_st = lambda n, task, cwd: starts.append(task) or {"ok": True, "session": "session_new", "url": "u"}
done = lambda: {"state": "done", "line": "RESULT: DONE https://p"}
assert r.remote_resume(7, "pack", False, "session_w", "green", lambda s, x: sent.append((s, x)) or {"ok": True}, _st, done, lambda s: None, lambda: 0) == "RESULT: DONE https://p"
assert sent[0][0] == "session_w" and "green" in sent[0][1] and "RESULT: DONE" in sent[0][1] and not starts
kept = []
assert r.remote_resume(7, "pack", False, "session_w", "green", lambda s, x: {"ok": False}, _st, done, lambda s: None, lambda: 0, on_start=kept.append) == "RESULT: DONE https://p"
assert len(starts) == 1 and "green" in starts[0] and "view.py issue 7" in starts[0] and "lane/7" in starts[0] and kept[0]["session"] == "session_new"
assert r.remote_resume(7, "pack", False, "", "green", lambda s, x: 1 / 0, _st, done, lambda s: None, lambda: 0) == "RESULT: DONE https://p"
assert r.remote_resume(7, "pack", False, "", "g", None, lambda n, t, c: {"ok": False, "error": "limit"}, done, lambda s: None, lambda: 0).startswith("RESULT: STUCK")
assert r.remote_resume(7, "pack", False, "s", "g", lambda s, x: {"ok": True}, _st, lambda: {"state": "question", "line": "QUESTION: c?"}, lambda s: None, lambda: 0) == "QUESTION: c?"
try: r.remote_resume(7, "pack", False, "s", "g", lambda s, x: {"ok": True}, _st, lambda: {"state": "working"}, lambda s: None, lambda: 0, ended=lambda: True); assert False
except r.Ended: pass
# process_locked: a stored answer resumes the saved session instead of starting a new worker; a QUESTION parks via park_remote
_pl = (r.HERE / "runner.py").read_text(encoding="utf-8").split("def process_locked", 1)[1].split("def close_windows", 1)[0]
assert "remote_resume(" in _pl and "take_answer(n)" in _pl and "park_remote(n, res)" in _pl
_pr = (r.HERE / "runner.py").read_text(encoding="utf-8").split("\ndef process(", 1)[1].split("\ndef process_locked", 1)[0]
assert "pending_answer(n)" in _pr                                  # a resumed issue always runs in the cloud (its session is there)
_wd = (r.HERE / "watchdog.py").read_text(encoding="utf-8")
assert "resume_tick)" in _wd.split("def tick():", 1)[1].split("\ndef ", 1)[0] and "R.resume_answered()" in _wd.split("def resume_tick():", 1)[1].split("\ndef ", 1)[0]
print("ok #135 cloud question parks, answer resumes")
# end to end: stored answer -> process_locked sends it to the saved session (no new start); a new QUESTION parks again
_saved = {k: getattr(r, k) for k in ("gh", "run", "set_labels", "stat", "set_where", "issue_over", "tell_orchestrator")}
_saved_remote = (r.remote.start, r.remote.send, r.remote.status)
_sent, _starts, _lab = [], [], []
r.gh = lambda *a, **k: (0, ""); r.run = _run_answers; r.stat = lambda *a, **k: None; r.set_where = lambda *a: None
r.issue_over = lambda n, since: False; r.tell_orchestrator = lambda t: None
r.set_labels = lambda n, add=(), remove=(): _lab.append((tuple(add), tuple(remove)))
r.remote.start = lambda *a, **k: _starts.append(a) or {"ok": True, "session": "x", "url": "u"}
r.remote.send = lambda s, t, n=None: _sent.append((s, t)) or {"ok": True}
r.remote.status = lambda n, since=None: {"state": "question", "line": "QUESTION: and blue?"}
_oq.post = lambda *a, **k: ""
(r.RUNS / "11").mkdir(parents=True, exist_ok=True)
(r.RUNS / "11" / "remote.json").write_text(json.dumps({"session": "session_old"}))
r.answer_file(11).write_text(json.dumps({"answer": "green"}))
try:
    _res = r.process({"number": 11, "labels": ["pack"]}, "local")       # the pass chose local: the stored answer makes it remote
finally:
    for k, v in _saved.items(): setattr(r, k, v)
    r.remote.start, r.remote.send, r.remote.status = _saved_remote
    _oq.post = _oq_post
assert _res.startswith("PARKED"), _res
assert _sent and _sent[0][0] == "session_old" and "green" in _sent[0][1] and not _starts, (_sent, _starts)
assert ("blocked", "ready-for-human") in [a for a, _ in _lab] and not r.pending_answer(11)
print("ok #135 resume end to end")

# 26 Nov: a gh timeout in issue_over never ends or kills a run
import subprocess as _sp
def _slow(cmd, **k): raise _sp.TimeoutExpired(cmd, 60)      # (TimeoutExpired is caught in issue_over)
assert r.issue_over(5, 0, run_=_slow) is False
print("ok issue_over timeout")

_core = lambda n: I(n, [R, "core"])
# #277: core runs that already hold a core slot count even without an in-progress label (max_core never exceeded);
# the lane goes to a pack issue instead
assert nums(r.select([_core(1), I(2, [R, "pack"])], 3, 3, core_held=3)) == [2]
assert nums(r.select([_core(1), _core(2), I(3, [R, "pack"])], 3, 3, core_held=2)) == [1, 3]
assert nums(r.select([I(1, ["in-progress", "core"]), _core(2), _core(3)], 4, 3, core_held=1)) == [2, 3]   # label and lock are the same run
assert nums(r.select([_core(1), _e(2, ["core"])], 3, 1, 1, core_held=1)) == [2]                          # express rule unchanged
# #277: a run waiting in core_slot() writes .runs/<n>/core_wait (with its pid) until it gets a slot; it is no busy cloud lane
locks = [r.FileLock(f"core-{k}").__enter__() for k in range(r.MAX_CORE)]
seen = []
class _Stop(Exception): pass
def _sleep(s):
    seen.append(r.waiting_core(277))
    if len(seen) > 1: raise _Stop()
    for l in locks: l.__exit__()                                  # slots free up while it waits
_real_sleep, r.time.sleep = r.time.sleep, _sleep
try:
    with r.core_slot(277): got = r.waiting_core(277)
finally: r.time.sleep = _real_sleep
assert seen == [True] and got is False and not r.waiting_core(277), (seen, got)
r.set_where(278, "remote"); r.set_where(279, "remote"); r.set_where(280, "local")
(r.RUNS / "279" / "core_wait").write_text(str(os.getpid()))
assert r.waiting_core(279) and r.remote_busy([278, 279, 280]) == 2   # #1220: local 280 counts, waiting 279 does not
(r.RUNS / "279" / "core_wait").write_text("999999999")         # dead pid: stale marker, not waiting
assert not r.waiting_core(279)
print("ok core wait (#277)")
# #302: block reasons name the real failure (not 'integrate.sh exit N'); ci_merge never falls back to the local integrate.sh
assert r.integrate_failure(6, "CI RED\ntests") == "CI red: tests"
assert r.integrate_failure(4, "no open PR for issue #12") == "merge step failed: no open PR for issue #12"
assert r.integrate_failure(7, "CI green but `gh pr merge` failed: GraphQL: Head branch was modified") == "CI green but `gh pr merge` failed: GraphQL: Head branch was modified"
assert r.integrate_failure(8, "HEAD MOVED after the review: abc1234 has new commits") == "head moved again after the re-review (exit 8): HEAD MOVED after the review: abc1234 has new commits"   # #2033
assert r.integrate_failure(3, "") == "merge step failed (exit 3, no output)"
assert "integrate.sh exit" not in _src.split("def process_locked", 1)[1].split("def close_windows", 1)[0]
_int = (r.HERE / "merge.py").read_text(encoding="utf-8").split("def merge_round(", 1)[1].split("\ndef ", 1)[0]      # #5713
assert 'if _R().CFG.get("ci_merge", True):' in _int and "find_pr(n)" not in _int   # ci_merge=true + no PR found: rc 4, not the local full suite
# #302: `gh pr merge` fails on a green PR because GitHub's auto-merge merged it a moment earlier -> merged, not blocked
def _ci_race(merge_out, final_state):
    st = {"merged": False}
    def g(*a, **k):
        if a[:2] == ("pr", "view"):
            if "isDraft,labels,body" in a: return 0, '{"isDraft":false,"labels":[]}'
            if "mergeable" in a and "-q" in a: return 0, "MERGEABLE"
            return 0, '{"state":"%s","mergeable":"MERGEABLE"}' % (final_state if st["merged"] else "OPEN")
        if a[:2] == ("pr", "checks"): return 0, '[{"name":"tests","bucket":"pass"}]'
        if a[:2] == ("pr", "merge") and "--auto" in a: return 1, "auto-merge is not allowed"
        if a[:2] == ("pr", "merge") and "--squash" in a: st["merged"] = True; return 1, merge_out
        return 0, ""
    saved = r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep
    r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep = g, (lambda *a, **k: (0, "")), (lambda n, run=None, state="open": (104, "lane/104")), (lambda n, run=None, state="open", repo=None: (104, "lane/104", r.REPO)), (lambda s: None)
    try: return r.ci_integrate(104, "wt", None, None, "abc")
    finally: r.gh, r.run, r.remote.pr_for, r.remote.pr_where, r.time.sleep = saved
assert _ci_race("Pull request #104 was already merged", "MERGED")[0] == 0
_res = _ci_race("GraphQL: Head branch was modified. Review and try the merge again.", "OPEN")
assert _res[0] == 7 and "Head branch was modified" in _res[1], _res                     # the real gh text is in the reason
print("ok #302 merge failures")
# #344: no open PR but a merged one -> rc 0; no PR at all -> still 4
def _ci_nopr(merged):
    saved = r.gh, r.run, r.remote.pr_for, r.remote.pr_where
    r.gh, r.run = (lambda *a, **k: (0, "")), (lambda *a, **k: (0, ""))
    r.remote.pr_where = lambda n, run=None, state="open", repo=None: (None, None, None)
    r.remote.pr_for = lambda n, run=None, state="open", **kw: (345, "x") if (state == "merged" and merged) else (None, None)
    try: return r.ci_integrate(344, "wt", None, None, "abc")
    finally: r.gh, r.run, r.remote.pr_for, r.remote.pr_where = saved
assert _ci_nopr(True)[0] == 0 and "already merged" in _ci_nopr(True)[1]
assert _ci_nopr(False)[0] == 4
print("ok #344 already merged PR is done")
# #357: a pass that exits early writes ONE runner.log line (FAILED <reason>, or SKIPPED for a rate limit)
import time
_t0 = time.mktime((2026, 11, 26, 16, 45, 51, 0, 0, -1))
_l = r.pass_exit_line("HTTP 502: Bad Gateway\n  token=" + "x" * 300, _t0)
assert _l.startswith("pass: FAILED HTTP 502: Bad Gateway") and "\n" not in _l and len(_l) <= len("pass: FAILED ") + 160, _l
_l = r.pass_exit_line("GraphQL: API rate limit already exceeded for user ID 1.", _t0, reset_ts=_t0 + 14 * 60)
assert _l == "pass: SKIPPED rate limit (retry after 16:59)", _l
assert r.pass_exit_line("secondary rate limit; retry-after: 120", _t0) == "pass: SKIPPED rate limit (retry after 16:47)"
assert r.pass_exit_line("API rate limit exceeded", _t0) == "pass: SKIPPED rate limit (retry after 16:46)"   # no hint: 60 s
_saved = {k: getattr(r, k) for k in ("gh", "rate_reset", "DRY")}
_logf = r.RUNS / "runner.log"
def _lines(): return [l for l in _logf.read_text(encoding="utf-8").splitlines() if " pass: " in l] if _logf.exists() else []
try:
    r.DRY = False; r.rate_reset = lambda: _t0 + 600
    r.gh = lambda *a: (1, "gh: GraphQL: API rate limit already exceeded for user ID 1.")      # fake gh: rate limited
    _n = len(_lines()); assert r.run_pass() == 1 and len(_lines()) == _n + 1 and "pass: SKIPPED rate limit (retry after " in _lines()[-1], _lines()
    r.gh = lambda *a: (1, "HTTP 500: server error")                                           # fake gh: plain failure
    assert r.run_pass() == 1 and len(_lines()) == _n + 2 and _lines()[-1].endswith("pass: FAILED HTTP 500: server error"), _lines()
    def _boom(): raise ValueError("bad json")                                                  # a crash inside the pass
    try: r.one_pass(_boom); raise AssertionError("must re-raise")
    except ValueError: pass
    assert len(_lines()) == _n + 3 and "pass: FAILED ValueError('bad json')" in _lines()[-1], _lines()
finally:
    for k, v in _saved.items(): setattr(r, k, v)
print("ok #357 early pass exits are logged")
# #652 (owner 27 Nov): close on merge + deploy; the #453 'Refs #n + later' rule is gone
for _p in (r.worker_prompt(7, "pack"), r.remote_worker_prompt(7, "pack")):          # worker: Fixes/Closes, no later / Due: / Refs
    assert "Refs #7" not in _p and "`later`" not in _p and "Due:" not in _p and "#453" not in _p, _p
    assert "Fixes #7" in _p or "Closes #7" in _p, _p
for _p in (r.review_prompt(7, 9), r.remote_review_prompt(7, 9)):                       # reviewer: no RED for a remaining live check
    assert "#453" not in _p and "Refs #" not in _p and "`later`" not in _p and "live check" not in _p, _p
assert not hasattr(r, "live_hint") and not hasattr(r, "live_rule")
assert r.remote.fixes("Fixes #7", 7) and not r.remote.fixes("Fixes #70", 7)
import doublework as _dw   # #2594: one closing-keyword regex, one governor STOP check
assert r.remote.fixes("Resolved #7", 7) and _dw.closed_issues("Resolved #7", "o/r") == [7]
_n = __import__("time").time(); _gv = {"stop": True, "at": _n - 60}
assert r.gov_is_stop(_gv, _n) and not r.gov_is_stop({**_gv, "reset": _n - 1}, _n) and not r.gov_is_stop({**_gv, "at": _n - 1000}, _n) and not r.gov_is_stop({**_gv, "stop": False}, _n)
import canary as _cn
assert _cn.gov_stop.__code__.co_names.count("gov_is_stop") == 1
_saved = {k: getattr(r, k) for k in ("gh", "tell_orchestrator", "merged_is_game", "reopened_at")}
r.merged_is_game = lambda n: True; r.reopened_at = lambda n: ""      # #4037: the older checks below are game issues, never reopened
try:                                                                                   # the DONE step with a fake gh: always closes
    _calls = []
    def _lab(names, comments=(), state="OPEN"):
        _calls.clear()
        def g(*a, **k):
            _calls.append(a)
            if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": x} for x in names], "comments": [{"body": c} for c in comments], "state": state})
            return 0, ""
        return g
    closes = lambda: ("issue", "close", "7", "--comment", "Merged.") in _calls
    # #744: no LIVE line and no proof -> stays open; a LIVE comment line -> closes; docs/tooling exempt
    r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.") is False and not any(a[:2] == ("issue", "close") for a in _calls), _calls
    r.gh = _lab(["pack"], ["LIVE seen ok"]); assert r.finish_issue(7, "Merged.") is False      # not a `LIVE:` line
    r.gh = _lab(["pack", "later"], ["x\nLIVE: kid screen seen on production 2026-11-28"]); assert r.finish_issue(7, "Merged.") is True and closes(), _calls
    r.gh = _lab(["pack", "tooling"]); assert r.finish_issue(7, "Merged.") is True and closes(), _calls
    # automatic proof: ok -> LIVE line goes into the close comment; none (could not run) -> closes with the 'not checked' line; failed -> open + back to a worker
    r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: smoke ok")) is True
    assert ("issue", "close", "7", "--comment", "Merged.\nLIVE: smoke ok") in _calls, _calls
    # #1343: 'LIVE: not checked' no longer closes a game issue: it stays open, one alarm to the orchestrator (never the owner), docs/tooling still exempt
    _told1343 = []; r.tell_orchestrator = _told1343.append
    r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(None, "LIVE check could not run (2026-12-01): no network")) is False
    assert not any(a[:2] == ("issue", "close") for a in _calls) and any("needs-orchestrator" in a for a in _calls) and len(_told1343) == 1 and "#7" in _told1343[0], (_calls, _told1343)
    r.gh = _lab(["tooling"]); assert r.finish_issue(7, "Merged.", live=(None, "x")) is True and closes(), _calls
    r.gh = _lab(["pack"], ["LIVE: not checked (2026-11-30): the automatic check could not run"]); assert r.finish_issue(7, "Merged.") is False   # an old 'not checked' line is no proof
    assert not r.has_live_line(["LIVE: not checked (2026-11-30)"]) and r.has_live_line(["LIVE: production smoke ok"])
    # unavailable check retries, then alarms: proof() None twice then ok -> ok, no alarm; None every time -> None after `tries`
    _seq = iter([(None, "a"), (None, "b"), (True, "LIVE: ok")]); _slept = []
    assert r.live_proof_retry(lambda: next(_seq), tries=3, wait=5, sleep=_slept.append) == (True, "LIVE: ok") and _slept == [5, 5], _slept
    _slept.clear(); _cnt = []
    assert r.live_proof_retry(lambda: (_cnt.append(1), (None, "z"))[1], tries=3, wait=5, sleep=_slept.append) == (None, "z") and len(_cnt) == 3 and _slept == [5, 5]
    _cnt.clear(); assert r.live_proof_retry(lambda: (_cnt.append(1), (False, "f"))[1], tries=3, wait=5, sleep=lambda s: None) == (False, "f") and len(_cnt) == 1   # a real failure is not retried here
    assert not r.has_live_line(["LIVE: Not checked (2026-11-30)"])                  # case-insensitive
    # #1343: GitHub already closed the issue at merge (`Fixes #n`): no proof -> reopened first, then blocked + needs-orchestrator + ONE alarm
    _told1343.clear(); r.gh = _lab(["pack"], state="CLOSED"); assert r.finish_issue(7, "Merged.", live=(None, "LIVE check could not run (2026-12-01): rc 2")) is False
    _ix = lambda pred: next(i for i, a in enumerate(_calls) if pred(a))
    _re = _ix(lambda a: a[:3] == ("issue", "reopen", "7"))
    assert any((e["issue"], e["event"]) == (7, "reopen") for e in r.stats.read_events(r.RUNS / "stats.jsonl")), "#4213: the runner's reopen is marked for health Q5"
    assert _re < _ix(lambda a: a[:2] == ("issue", "comment")) and _re < _ix(lambda a: "needs-orchestrator" in a), _calls
    assert any("blocked" in a and "needs-orchestrator" in a for a in _calls) and len(_told1343) == 1 and not any(a[:2] == ("issue", "close") for a in _calls), (_calls, _told1343)
    r.gh = _lab(["pack"], state="CLOSED"); assert r.finish_issue(7, "Merged.", live=(False, "LIVE check FAILED")) is False
    assert _calls[2][:3] == ("issue", "reopen", "7") and any("ready-for-agent" in a for a in _calls), _calls
    # closed + True proof -> the LIVE line is posted as a comment (no reopen, no close); closed + exempt or an existing LIVE line -> nothing to do
    r.gh = _lab(["pack"], state="CLOSED"); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: smoke ok")) is True
    assert ("issue", "comment", "7", "--body", "Merged.\nLIVE: smoke ok") in _calls and not any(a[1] in ("reopen", "close") for a in _calls), _calls
    r.gh = _lab(["tooling"], state="CLOSED"); assert r.finish_issue(7, "Merged.", live=(None, "x")) is True and len(_calls) == 2 and _calls[1][0] == "api", _calls   # #4416: view + the fresh state read
    r.gh = _lab(["pack"], ["LIVE: kid screen seen 2026-12-01"], state="CLOSED"); assert r.finish_issue(7, "Merged.") is True and len(_calls) == 2, _calls
    r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(False, "LIVE check FAILED")) is False
    assert not any(a[:2] == ("issue", "close") for a in _calls) and any("ready-for-agent" in a for a in _calls), _calls
    assert r.has_live_line(["a", "LIVE: x"]) and not r.has_live_line(["live: x", "LIVE:"])
    # #1626: an owner-reported bug closes only with a `CAUSES:` line (ALL causes found) AND the live proof of the reported symptom
    assert r.has_causes_line(["x", "CAUSES: 2 (stale offer list; finished flag not saved)"]) and not r.has_causes_line(["causes: x", "CAUSES:"])
    assert not r.has_causes_line(["CAUSES: not listed"]) and not r.has_causes_line([])
    _told1626 = []; r.tell_orchestrator = _told1626.append
    r.gh = _lab(["pack", "owner-reported"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: symptom gone, seen 2026-12-02")) is False   # live ok, no cause list
    assert not any(a[:2] == ("issue", "close") for a in _calls) and any("ready-for-agent" in a for a in _calls), _calls
    assert any(a[:2] == ("issue", "comment") and "CAUSES:" in " ".join(map(str, a)) for a in _calls), _calls
    r.gh = _lab(["pack", "owner-reported"], ["CAUSES: 2 (a; b)"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: symptom gone")) is True \
        and ("issue", "close", "7", "--comment", "Merged.\nLIVE: symptom gone") in _calls, _calls            # both proofs: closes
    r.gh = _lab(["pack", "owner-reported"], ["CAUSES: 1 (a)"]); assert r.finish_issue(7, "Merged.", live=(False, "LIVE check FAILED")) is False   # cause list alone is not enough
    r.gh = _lab(["pack", "owner-reported"], state="CLOSED"); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is False
    assert any(a[:3] == ("issue", "reopen", "7") for a in _calls), _calls        # GitHub closed it at merge: reopened
    r.gh = _lab(["tooling", "owner-reported"]); assert r.finish_issue(7, "Merged.", live=(None, "x")) is False                               # exempt from LIVE, not from the cause list
    r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is True                                              # other issues: unchanged
    assert "CAUSES:" in r.ACCEPT and "owner-reported" in r.ACCEPT and "CAUSES:" in r.REVIEW_REPORT                                           # worker and reviewer instructions say it
    # #4037: the game site smoke line is no LIVE proof for a non-game issue; a reopened issue closes again only with a fresh CAUSES line; main-red is closed by main_red.py
    _mg, _ra = _saved["merged_is_game"], _saved["reopened_at"]
    try:
        r.merged_is_game = lambda n: False; r.reopened_at = lambda n: ""; _told4037 = []; r.tell_orchestrator = _told4037.append
        r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: production smoke ok on https://x (2026-12-14): page loads")) is False   # non-game: the smoke is not its proof
        assert not any(a[:2] == ("issue", "close") for a in _calls) and not any("--add-label ready-for-agent" in " ".join(map(str, a)) for a in _calls) and _told4037, (_calls, _told4037)   # open, no new model start, one alarm
        r.gh = _lab(["pack"], ["LIVE: production smoke ok on https://x (2026-12-14): page loads"], state="CLOSED"); assert r.finish_issue(7, "Merged.") is False
        assert any(a[:3] == ("issue", "reopen", "7") for a in _calls), _calls              # closed at merge by `Fixes`: reopened
        r.gh = _lab(["pack"], ["x\nLIVE: health card shows the new line, read 2026-12-14"]); assert r.finish_issue(7, "Merged.") is True and closes(), _calls   # its own point measured
        r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(None, "x")) is False and not any("--add-label ready-for-agent" in " ".join(map(str, a)) for a in _calls)
        r.gh = _lab(["pack", "tooling"]); assert r.finish_issue(7, "Merged.") is True and closes(), _calls          # docs/tooling stay exempt
        r.merged_is_game = lambda n: True; r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: production smoke ok on https://x")) is True   # game issue: unchanged
        r.gh = _lab(["pack", "main-red"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is False and not any(a[:2] == ("issue", "close") for a in _calls), _calls
        # reopened once: closes again only with a CAUSES line posted AFTER the reopen
        def _lab_c(names, comments):
            _calls.clear()
            def g(*a, **k):
                _calls.append(a)
                if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": x} for x in names], "state": "OPEN", "comments": [{"body": b, "createdAt": t} for b, t in comments]})
                return 0, ""
            return g
        r.reopened_at = lambda n: "2026-12-10T10:00:00Z"
        r.gh = _lab_c(["pack"], [("CAUSES: 1 (old)", "2026-12-09T10:00:00Z")]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is False and not any(a[:2] == ("issue", "close") for a in _calls), _calls
        assert any("every path" in " ".join(map(str, a)) for a in _calls if a[:2] == ("issue", "comment")), _calls
        _flat = [" ".join(map(str, a)) for a in _calls]      # #4052: no new model start just for one comment line: blocked + needs-orchestrator
        assert not any("--add-label ready-for-agent" in s for s in _flat) and any("--add-label needs-orchestrator" in s for s in _flat), _calls
        r.gh = _lab_c(["pack", "owner-reported"], []); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is False
        assert any("--add-label ready-for-agent" in " ".join(map(str, a)) for a in _calls), _calls     # #1626 owner-reported path: unchanged
        r.gh = _lab_c(["pack"], [("CAUSES: 2 (a; b)", "2026-12-11T10:00:00Z")]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is True, _calls
        # #4254: the canary's own by-design reopen is no CAUSES case; a non-canary issue in the same state keeps the gate
        _own = [("LIVE: health card shows the new line, read 2026-12-14", "2026-12-09T10:00:00Z")]
        r.gh = _lab_c(["pack", "canary"], _own); assert r.finish_issue(7, "Merged.") is True and closes(), _calls
        assert not any(a[:2] == ("issue", "comment") for a in _calls), _calls
        r.gh = _lab_c(["pack"], _own); assert r.finish_issue(7, "Merged.") is False and not closes(), _calls
        r.reopened_at = lambda n: ""; r.gh = _lab(["pack"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is True       # never reopened: no CAUSES needed
        # #4416: the state is read fresh (REST, no memo): a cached OPEN with GitHub CLOSED still reopens; a failed reopen is logged and never claimed open
        def _stale(names, live_state="closed", reopen_rc=0):
            _calls.clear()
            def g(*a, **k):
                _calls.append(a)
                if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": x} for x in names], "comments": [], "state": "OPEN"})   # the snapshot's stale OPEN
                if a[:1] == ("api",) and str(a[1]).endswith("/issues/7"): return 0, live_state
                if a[:2] == ("issue", "reopen"): return reopen_rc, "" if not reopen_rc else "HTTP 502"
                return 0, ""
            return g
        _logged = []; _ll = r.log_line; r.log_line = _logged.append
        try:
            r.merged_is_game = lambda n: False; _pc = r.pr_live_check; r.pr_live_check = lambda n: (None, "no LIVE-CHECK line")
            r.gh = _stale(["pack"]); assert r.finish_issue(7, "Merged.") is False
            assert any(a[:3] == ("issue", "reopen", "7") for a in _calls), _calls                            # non-game, no LIVE line: reopened
            assert any(a[:1] == ("api",) for a in _calls), _calls
            r.gh = _stale(["pack"], reopen_rc=1); assert r.finish_issue(7, "Merged.") is False
            _body = " ".join(" ".join(map(str, a)) for a in _calls if a[:2] == ("issue", "comment"))
            assert "stays open" not in _body and "reopen failed" in _body, _body                             # the comment does not claim it is open
            assert any("#7" in l and "reopen failed" in l for l in _logged), _logged
            r.merged_is_game = lambda n: True                                                                  # the failed live check branch uses the same fresh value
            r.gh = _stale(["pack"]); assert r.finish_issue(7, "Merged.", live=(False, "LIVE check FAILED")) is False
            assert any(a[:3] == ("issue", "reopen", "7") for a in _calls), _calls
            r.gh = _stale(["pack"], reopen_rc=1); assert r.finish_issue(7, "Merged.", live=(False, "LIVE check FAILED")) is False
            _body = " ".join(" ".join(map(str, a)) for a in _calls if a[:2] == ("issue", "comment"))
            assert "stays open" not in _body and "reopen failed" in _body, _body
            r.gh = _stale(["pack", "owner-reported"]); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is False   # the CAUSES gate too
            assert any(a[:3] == ("issue", "reopen", "7") for a in _calls), _calls
            r.gh = _stale(["pack"], live_state="open"); assert r.finish_issue(7, "Merged.", live=(False, "LIVE check FAILED")) is False
            assert not any(a[1] == "reopen" for a in _calls), _calls                                          # really open: no reopen
            r.gh = _stale(["pack"], live_state=""); assert r.finish_issue(7, "Merged.", live=(True, "LIVE: x")) is True   # live read failed: the view state (OPEN) is used
            # the fresh read goes to the INFRA issue repo (REPO), never the PR repo, also inside a GAME PR thread (#792)
            _seen = []; _g0 = r.gh
            r.gh = lambda *a, **k: (_seen.append(a), (0, "closed") if a[:1] == ("api",) else _g0(*a, **k))[1]
            repos.set_pr_repo("someowner/game-repo")
            try: assert r.issue_closed_live(7, False) is True
            finally: repos.set_pr_repo(None); r.gh = _g0
            assert _seen and _seen[0][1] == f"repos/{r.REPO}/issues/7" and "game-repo" not in _seen[0][1], _seen
        finally:
            r.log_line = _ll; r.pr_live_check = _pc
        # reopened_at: a reopen counts only when the issue stayed closed for an hour (the runner's own reopen right after the merge is not one)
        def _ev(evs): return lambda *a, **k: (0, json.dumps([{"event": e, "created_at": t} for e, t in evs]))
        r.reopened_at = _ra
        r.gh = _ev([("closed", "2026-12-10T08:00:00Z"), ("reopened", "2026-12-10T08:05:00Z")]); assert r.reopened_at(7) == ""
        r.gh = _ev([("closed", "2026-12-10T08:00:00Z"), ("reopened", "2026-12-10T10:00:00Z"), ("closed", "2026-12-10T11:00:00Z")]); assert r.reopened_at(7) == "2026-12-10T10:00:00Z"
        r.gh = lambda *a, **k: (1, "boom"); assert r.reopened_at(7) == "" ; r.gh = lambda *a, **k: (0, "not json"); assert r.reopened_at(7) == ""
        # #4052: the timeline is paged (a reopen after the first 100 events still counts)
        _page1 = [{"event": "commented", "created_at": "2026-12-01T00:00:00Z", "body": "x"}] * 100
        _page2 = [{"event": "closed", "created_at": "2026-12-10T08:00:00Z"}, {"event": "reopened", "created_at": "2026-12-10T10:00:00Z"}]
        def _pg(*a, **k):
            url = a[1]; return 0, json.dumps(_page1 if url.endswith("page=1") else _page2 if url.endswith("page=2") else [])
        r.gh = _pg; assert r.reopened_at(7) == "2026-12-10T10:00:00Z"
        # #4052: the runner's own reopen after a merge close (commit_id set, no LIVE line yet) is no reopen, even when the deploy took hours
        def _tl(items): return lambda *a, **k: (0, json.dumps(items if a[1].endswith("page=1") else []))
        _merge_close = {"event": "closed", "created_at": "2026-12-10T08:00:00Z", "commit_id": "abc"}
        r.gh = _tl([_merge_close, {"event": "reopened", "created_at": "2026-12-10T11:00:00Z"}]); assert r.reopened_at(7) == ""
        r.gh = _tl([_merge_close, {"event": "commented", "created_at": "2026-12-10T08:30:00Z", "body": "Merged.\nLIVE: card shows it, read 2026-12-10"},
                    {"event": "reopened", "created_at": "2026-12-12T11:00:00Z"}]); assert r.reopened_at(7) == "2026-12-12T11:00:00Z"   # proven done, then reopened: counts
        r.gh = _tl([_merge_close, {"event": "reopened", "created_at": "2026-12-10T08:05:00Z"}]); assert r.reopened_at(7, 0) == "2026-12-10T08:05:00Z"   # #4220: min_closed=0 = any reopen
        r.gh = _tl([{"event": "closed", "created_at": "2026-12-10T08:00:00Z"}, {"event": "reopened", "created_at": "2026-12-11T08:00:00Z"}]); assert r.reopened_at(7) == "2026-12-11T08:00:00Z"   # a hand close, reopened a day later
        # merged_is_game: any merged-PR file under the game project's paths
        r.merged_is_game = _mg
        _find = r.remote.find_pr
        try:
            r.remote.find_pr = lambda *a, **k: {"number": 5, "files": [{"path": "tools/runner/x.py"}, {"path": "docs/a.md"}]}; assert r.merged_is_game(7) is False
            r.remote.find_pr = lambda *a, **k: {"number": 5, "files": [{"path": "tools/x.py"}, {"path": "oren2/talents.js"}]}; assert r.merged_is_game(7) is True
            r.remote.find_pr = lambda *a, **k: None; assert r.merged_is_game(7) is True       # unknown: the old rule (smoke counts)
        finally: r.remote.find_pr = _find
    finally: r.merged_is_game, r.reopened_at = lambda n: True, lambda n: ""
    assert "CAUSES:" in r.ACCEPT and "reopened" in r.ACCEPT and "Refs" in r.ACCEPT and "main-red" in r.ACCEPT                    # worker prompt: CAUSES after a reopen, Refs for a live/owner step or main-red
finally:
    for k, v in _saved.items(): setattr(r, k, v)
_src = open(r.__file__, encoding="utf-8").read()
assert 'finish_issue(n, merge_close_text(' in _src and 'gh("issue", "close", str(n), "--comment", f"Merged to' not in _src and "live=live_proof_retry()" in _src   # the run's DONE step uses it
_i = _src.index('finish_issue(n, merge_close_text(')
assert _src.rindex("deploy_main(log)", 0, _i) < _i                                     # closes only after the merge + deploy step
_e = _src.index("    except Ended as e:", _i); _e2 = _src.index("    except Parked", _e)   # #1343: the Ended (GitHub closed it at merge) path runs the same gate
assert "if find_pr_merged(n, started) or isinstance(e, EndedMerged):" in _src[_e:_e2] and "finish_issue(n, " in _src[_e:_e2] and "live=live_proof_retry()" in _src[_e:_e2], _src[_e:_e2]
print("ok #652 close on merge + deploy, #744 only with a LIVE line")
assert _pregen_popens == [], _pregen_popens          # #325: no test path launched the real pregen.js
print("ok #325 no real pregen under tests")

# 26 Nov (#453): an issue labelled 'later' (only a live/owner check left) never gets a worker, even with ready-for-agent
_iss = [{"number": 900, "labels": ["ready-for-agent", "later", "pack", "P2"], "createdAt": "2026-11-26T00:00:00Z", "body": ""},
        {"number": 901, "labels": ["ready-for-agent", "pack", "P2"], "createdAt": "2026-11-26T00:00:01Z", "body": ""}]
assert [c["number"] for c in r.select(_iss, 4, 3, 0)] == [901]
print("ok later skipped")
# 26 Nov (#465): an open blocker labelled 'later' (code merged, only a live check left) counts as done; without 'later' it still blocks
_b = lambda n, labels: {"number": n, "labels": labels, "createdAt": f"2026-11-26T00:00:{n % 60:02d}Z", "body": ""}
_dep = {"number": 911, "labels": ["ready-for-agent", "pack", "P2"], "createdAt": "2026-11-26T00:01:00Z", "body": "Blocked by: #910"}
assert [c["number"] for c in r.select([_b(910, ["later", "pack"]), _dep], 4)] == [911]
assert [c["number"] for c in r.select([_b(910, ["pack"]), _dep], 4)] == []
print("ok later blocker counts as done")

# ---------- #289: no worker / resolve Claude on the PC for cloud lanes ----------
# the resolve/CI-fix round inside a cloud lane's flow is a cloud session too: start + wait for its RESULT on the issue
_st = []
_done = lambda: {"state": "done", "line": "RESULT: DONE https://p"}
assert r.remote_task(7, "resolve it", lambda n, t, cwd: _st.append((n, t)) or {"ok": True}, _done, lambda s: None, lambda: 0) == "RESULT: DONE https://p"
assert _st == [(7, "resolve it")]
assert r.remote_task(7, "x", lambda n, t, cwd: {"ok": False, "error": "403"}, _done, lambda s: None, lambda: 0).startswith("RESULT: STUCK cloud start failed: 403")
_t = iter(range(0, 10**6, 3600))
assert r.remote_task(7, "x", lambda n, t, cwd: {"ok": True}, lambda: {"state": "working"}, lambda s: None, lambda: next(_t), timeout_s=3600).startswith("RESULT: STUCK")
try:
    r.remote_task(7, "x", lambda n, t, cwd: {"ok": True}, lambda: {"state": "working"}, lambda s: None, lambda: 0, ended=lambda: True); raise AssertionError("no Ended")
except r.Ended: pass
_p = r.remote_resolve_prompt(7, ["a.js"], "claude/x")
assert "claude/x" in _p and "a.js" in _p and "RESULT: DONE" in _p and "C:/" not in _p and "worktree" not in _p
assert "gh run view" in r.remote_resolve_prompt(7, ["tests"], "lane/7", ci=True)
import inspect as _insp
_psrc = _insp.getsource(r.process_locked)
assert "remote_task(" in _psrc and "remote_resolve_prompt(" in _psrc, "a cloud lane's resolve must not start a local agent"
print("ok #289 cloud resolve in the flow")

# the pass hands cloud picks to the ONE poller (queue + one `lanes` window), local picks still get their own run-<n>
import lanes as _L
for _i in _L.queued(r.RUNS): _L.take(r.RUNS, _i["number"])     # earlier start_chosen tests queued their cloud picks too
_spawned, _lanes_started = [], []
_res = r.start_chosen([{"number": 501, "labels": ["pack"]}, {"number": 502, "labels": ["pack"]}, {"number": 503, "labels": ["pack"]}],
                      {501: "remote", 502: "remote", 503: "local"}, spawn_=lambda a: _spawned.append(a) or (0, ""), terms_=lambda: [],
                      lanes_=lambda: _lanes_started.append(1) or (0, ""))
assert _res == [(501, "started"), (502, "started"), (503, "started")], _res
assert _spawned == [["503"]], _spawned                       # no run-501 / run-502 process
assert _lanes_started == [1] and [i["number"] for i in _L.queued(r.RUNS)] == [501, 502], (_lanes_started, _L.queued(r.RUNS))
for _k in (501, 502): _L.take(r.RUNS, _k)
# the lanes window cannot start (not name_taken = not already live): the picks go back to the queue owner (ready again)
_res = r.start_chosen([{"number": 504, "labels": ["pack"]}], {504: "remote"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (1, "hc down"))
assert _res == [(504, "not started (hc run failed)")] and _L.queued(r.RUNS) == [], _res
_res = r.start_chosen([{"number": 505, "labels": ["pack"]}], {505: "remote"}, spawn_=lambda a: (0, ""), terms_=lambda: [], lanes_=lambda: (1, "name_taken"))
assert _res == [(505, "started")] and [i["number"] for i in _L.queued(r.RUNS)] == [505]   # already live: it picks the queue up
_L.take(r.RUNS, 505)
# a stop from the watchdog (#364 safety net on a virtual run-<n>) ends that lane's wait loops
_L.stop(r.RUNS, 506); assert r.lane_stopped(506); _L.clear_stop(r.RUNS, 506); assert not r.lane_stopped(506)
# runner.py --lanes serves the queue; the virtual run-<n> rows reach the pass's live_terminals (no double start)
assert "--lanes" in _insp.getsource(r.main)
_L.write_state(r.RUNS, os.getpid(), {507})
assert any(t["name"] == "run-507" for t in r.with_lanes([]))
(r.RUNS / "lanes.json").unlink()
_naps, _real = [], r.time.sleep
r.time.sleep = _naps.append
try: r.poll_sleep(300); r.poll_sleep(60)
finally: r.time.sleep = _real
assert _naps[0] == 300 and 0 < _naps[1] <= 60, _naps          # a back-off keeps its length; the poll aligns to the minute
print("ok #289 one poller for cloud lanes")

# the orchestrator's reviews / fixes go to cloud sessions (ORCHESTRATOR.md): runner.py <n> --cloud-review | --cloud-fix=<points>
_calls = []
assert r.cloud_job(7, "review", "", pr_for=lambda n: (70, "claude/x"), start=lambda n, t, cwd, **k: _calls.append(t) or {"ok": True, "url": "https://claude.ai/code/session_1"}) == "started https://claude.ai/code/session_1"
assert "VERDICT" in _calls[-1] and "70" in _calls[-1]
assert r.cloud_job(7, "fix", "FIX a; b", pr_for=lambda n: (70, "claude/x"), start=lambda n, t, cwd, **k: _calls.append(t) or {"ok": True, "url": "u"}) == "started u"
assert "FIX a; b" in _calls[-1] and "claude/x" in _calls[-1]
assert r.cloud_job(7, "review", "", pr_for=lambda n: (None, None), start=None) == "no open PR for #7"
# #2668 review: staged_call holds stage-<n> while it runs and frees it after
_seen = []
assert r.staged_call("fix", 987654, lambda x, y=0: _seen.append((r.RUNS / "stage-987654").read_text()) or (x, y), 1, y=2) == (1, 2) and _seen == ["fix"] and not (r.RUNS / "stage-987654").exists()
# #2668: --cloud-fix respects the lane cap; the refusal says so and nothing starts (P0 / express are let through by the cap check itself)
_n = len(_calls)
assert r.cloud_job(8, "fix", "FIX a; b", pr_for=lambda n: (80, "claude/y"), start=lambda n, t, cwd, **k: _calls.append(t) or {"ok": True, "url": "u"}, fix_cap=lambda n: (False, "over the cap: working 4, allowed 2")).startswith("refused: over the cap") and len(_calls) == _n
assert r.cloud_job(8, "fix", "FIX a; b", pr_for=lambda n: (80, "claude/y"), start=lambda n, t, cwd, **k: _calls.append(t) or {"ok": True, "url": "u"}, fix_cap=lambda n: (True, "")) == "started u"
_orch = (r.ROOT / "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert "--cloud-review" in _orch and "--cloud-fix" in _orch and "read-only lookups" in _orch
print("ok #289 orchestrator reviews/fixes in the cloud")

# 26 Nov (#26): an ended issue's worker/reviewer tabs are settled with herdr-app tab.settle (once per tab), running issues are left alone
_saved = {k: getattr(r, k) for k in ("hc", "hc_json", "run", "USE_HERDR", "HERDR_APP")}
try:
    _app = os.path.join(tempfile.mkdtemp(prefix="herdr-app-"), "herdr-app.exe"); open(_app, "w").close()
    _live = {"issue-5": "t:5w", "review-5": "t:5r", "issue-6": "t:6w"}       # #6 is still running
    _runs, _hcs = [], []
    r.USE_HERDR, r.HERDR_APP = True, _app
    r.hc = lambda *a, **k: (_hcs.append(a), (0, ""))[1]
    r.hc_json = lambda *a: {"address": _live[a[1]]} if a[:1] == ("get",) and a[1] in _live else {}
    r.run = lambda cmd, **k: (_runs.append(cmd), (0, ""))[1]
    r.close_windows(5)
    _settled = [c[c.index("--terminal") + 1] for c in _runs if c[:3] == [_app, "do", "tab.settle"]]
    assert sorted(_settled) == ["t:5r", "t:5w"], _runs                       # once per tab of the ended issue
    assert "t:6w" not in _settled                                            # never a running issue's tab
    assert ("kill", "issue-5") in [a[:2] for a in _hcs]                      # windows still closed as before
    _runs.clear(); r.USE_HERDR = False; r.close_windows(5); assert _runs == []   # no herdr: nothing
finally:
    for k, v in _saved.items(): setattr(r, k, v)
_cw = _src.split("def close_windows", 1)[1].split("\ndef ", 1)[0]
assert "tab.settle" in _cw
_pl = _src.split("def process_locked", 1)[1].split("def close_windows", 1)[0]
assert _pl.count("close_windows(n)") >= 2 and "close_windows" not in _pl.split("except Parked", 1)[1].split("except", 1)[0]   # DONE + Ended settle; parked keeps tabs
print("ok #26 ended issue tabs settled")

# #608: workers and reviewers never write 'approved' for the owner; the gate is the owner_q record (owner_q.py gate), never comment text
for _p in (r.worker_prompt(5, "pack"), r.remote_worker_prompt(5, "pack"), r.review_prompt(5, 9), r.remote_review_prompt(5, 9)):
    assert "on the owner's behalf" in _p and "owner_q.py gate '#5'" in _p, _p[-800:]
print("ok #608 prompts: no approvals on the owner's behalf; the gate is the owner_q record")

# #618: the reviewer adds a TEST level line; after a PASS the tester (cloud session test-<n>, Sonnet / Opus for T3) plays the preview
for _p in (r.review_prompt(5, 9), r.remote_review_prompt(5, 9)):
    assert "TEST: T0" in _p and "T3" in _p and "counts as T2" in _p, _p[-1500:]
_ts = []
def _tstart(n, t, c, name=None, model=None): _ts.append((n, name, model, t)); return {"ok": True, "url": "u"}
rv, v = r.remote_tester(7, 9, "T3", _tstart, lambda: {"state": "done", "line": "TEST: PASS", "body": "shots\nTEST: PASS"}, lambda s: None, lambda: 0, 60, 30)
assert v == "TEST: PASS" and _ts[0][:3] == (7, "test-7", "sonnet") and "local_preview.js --pr 9`" in _ts[0][3], _ts   # #1340: testers run on Sonnet at every level ([stage_models] tester)
rv, v = r.remote_tester(7, 9, "T1", _tstart, lambda: {"state": "done", "line": "TEST: FAIL x", "body": "b"}, lambda s: None, lambda: 0, 60, 30)
assert v == "TEST: FAIL x" and _ts[1][2] == "sonnet"
rv, v = r.remote_tester(7, 9, "T1", lambda *a, **k: {"ok": False, "error": "403"}, lambda: {"state": "working"}, lambda s: None, lambda: 0, 60, 30)
assert v == "" and "403" in rv
rv, v = r.remote_tester(7, 9, "T2", _tstart, lambda: {"state": "working"}, lambda s: None, iter(range(0, 10**6, 60)).__next__, 120, 60)
assert v == "" and "no TEST line" in rv, rv
# #1396: a started tester is visible (run.log line + issue comment with the session link); a silent one is nudged and then found dead (ONE new tester, then blocked);
# a waiting tester leaves a marker the no-progress alarm reads
_lg, _cm, _nd, _ts2 = [], [], [], []
_old_log = r.log_line; r.log_line = lambda l: _lg.append(l)
def _tstart2(n, t, c, name=None, model=None): _ts2.append((n, name, model)); return {"ok": True, "url": f"https://x/session_{len(_ts2)}", "session": f"session_{len(_ts2)}"}
_seen = []
def _poll():                                  # called every poll: the waiting marker must exist while the tester runs
    _seen.append(r.remote.waiting_core(7, r.RUNS, "tester_wait")); return {"state": "done", "line": "TEST: PASS", "body": "TEST: PASS\nTOKENS: input=7 output=2 cache_read=30"} if len(_seen) > 2 else {"state": "working"}
rv, v = r.remote_tester(7, 9, "T2", _tstart2, _poll, lambda s: None, lambda: 0, 60, 30, comment=_cm.append)
assert v == "TEST: PASS" and len(_seen) == 3 and all(_seen), _seen
assert not r.remote.waiting_core(7, r.RUNS, "tester_wait"), "the marker is removed when the wait ends"
assert any("#7" in l and "tester" in l and "session_1" in l and "T2" in l for l in _lg), _lg                                  # run.log line
assert len(_cm) == 1 and _cm[0].startswith("Runner: tester started") and "https://x/session_1" in _cm[0] and "PR #9" in _cm[0] and "T2" in _cm[0], _cm   # issue comment with the link
# a dead tester: no sign of life (life() unchanged) -> nudged ONCE, then dead; a new tester starts once and its PASS counts
_ts2.clear(); _cm.clear(); _lg.clear(); _nd.clear(); t_ = [0]
def _sl(s): t_[0] += s
_dead_first = lambda: {"state": "done", "line": "TEST: PASS", "body": "TEST: PASS"} if len(_ts2) > 1 else {"state": "working"}
rv, v = r.remote_tester(7, 9, "T1", _tstart2, _dead_first, _sl, lambda: t_[0], 5400, 60, comment=_cm.append, life=lambda: "same", dead_s=600, nudge=_nd.append, nudge_s=300)
assert v == "TEST: PASS" and len(_ts2) == 2 and _nd == ["session_1"], (v, _ts2, _nd)
assert any("session_1" in c and "no sign of life" in c and "new tester" in c for c in _cm) and any("session_2" in c and "started" in c for c in _cm), _cm
assert any("dead" in l.lower() or "no sign of life" in l for l in _lg), _lg
# dead twice: no TEST line, the reason says so (the gate then blocks the issue for the orchestrator, never a silent wait)
_ts2.clear(); _cm.clear(); t_[0] = 0
rv, v = r.remote_tester(7, 9, "T1", _tstart2, lambda: {"state": "working"}, _sl, lambda: t_[0], 5400, 60, comment=_cm.append, life=lambda: "same", dead_s=600)
assert v == "" and len(_ts2) == 2 and "dead" in rv and "session_1" in rv and "session_2" in rv, (rv, _ts2)
assert not r.remote.waiting_core(7, r.RUNS, "tester_wait")
# a tester that shows life (its PR comment count changes) is not dead
_ts2.clear(); t_[0] = 0; _n = [0]
def _alive(): _n[0] += 1; return str(_n[0])
_ps = iter([{"state": "working"}] * 40 + [{"state": "done", "line": "TEST: FAIL x", "body": "b"}])
rv, v = r.remote_tester(7, 9, "T1", _tstart2, lambda: next(_ps), _sl, lambda: t_[0], 5400, 60, life=_alive, dead_s=600)
assert v == "TEST: FAIL x" and len(_ts2) == 1, (v, _ts2)
# a failing issue comment never stops the tester
_ts2.clear()
def _boom(b): raise OSError("gh down")
rv, v = r.remote_tester(7, 9, "T1", _tstart2, lambda: {"state": "done", "line": "TEST: PASS", "body": "x"}, _sl, lambda: t_[0], 5400, 60, comment=_boom)
assert v == "TEST: PASS", (rv, v)
r.log_line = _old_log
# both runner call sites pass the same hooks (comment, life, dead_s, nudge): one helper
assert callable(r.tester_hooks) and set(r.tester_hooks(7, 9)) >= {"comment", "life", "dead_s", "nudge", "nudge_s"}
_src = open(r.__file__, encoding="utf-8").read()
assert _src.count("**tester_hooks(n, pr)") == 2, "the resume-at-merge call and the normal call both use the hooks"
# the tester prompt asks for a STATUS line on the PR (its sign of life)
import tester as _tm; assert "STATUS:" in _tm.prompt(7, 9, "T1", _tm.preview_url(9)), "the tester posts a STATUS line on the PR: its sign of life"
print("ok #618 tester: level line in the review prompts, cloud tester session test-<n> with the level's model")

# #703: the week is a hard bound; a hit limit stops everything and puts died runs back in the queue
_Gw = {**_G, "stop": 99, "reserve": 5}
_ex = {"number": 1, "labels": ["express", "P0"]}; _nx = {"number": 2, "labels": []}
g = r.governor(_u(0, 4.8, week=100), [], _now, _Gw)                       # Sat 11:26: week 100
assert g["stop"] and g["limit_hit"] and g["why"].startswith("limit hit") and "governor: 0 lanes" in r.governor_text(g), g
assert r.stop_filter([_ex, _nx], g) == []
g = r.governor(_u(10, 3, week=97.5), [], _now, _Gw); assert g["stop"] and not g["limit_hit"] and r.stop_filter([_ex, _nx], g) == [_ex], g
g = r.governor(_u(10, 3, week=98), [], _now, _Gw); assert g["stop"] and r.stop_filter([_ex, _nx], g) == [], g
g = r.governor(_u(10, 3, week=93), [], _now, _Gw); assert not g["stop"] and not g["limit_hit"]
_h = lambda reset_h: {"at": _now - 600, "pct": 0, "busy": 3, "reset": _iso(_now + reset_h * 3600)}
g = r.governor(_u(0, 4.9, week=96), [_h(4.7), _h(4.8)], _now, _Gw)        # Fri 20:30-21:16: 5h 0%, reset moving forward, lanes busy
assert g["limit_hit"] and g["stop"] and g["why"].startswith("limit hit"), g
g = r.governor(_u(0, 4.9, week=50), [_h(4.9), _h(4.9)], _now, _Gw); assert not g["limit_hit"], g       # reset steady: normal
g = r.governor(_u(0, 4.9, week=50), [{**_h(4.7), "busy": 0}, _h(4.8)], _now, _Gw); assert not g["limit_hit"], g   # idle lanes
_uw = {"five_h_pct": None, "week_pct": 100, "week_reset": _iso(_now + 3600), "at": _iso(_now - 60)}   # no 5h bucket
g = r.governor(_uw, [], _now, _Gw); assert g["stop"] and g["limit_hit"], g
g = r.governor({**_uw, "week_pct": 50}, [], _now, _Gw, prev=4); assert not g["stop"] and not g["limit_hit"] and g["lanes"] > 0, g
assert r.limit_requeue("RESULT: STUCK cloud worker died twice without a RESULT line (a, b)", True)
assert r.limit_requeue("", True) and not r.limit_requeue("RESULT: STUCK cloud worker died twice x", False) and not r.limit_requeue("RESULT: DONE", True)
# #3256 (BLUE notes of PR #725): the call site, a governor.json older than 15 min, and week_stop 97 vs limit_hit 99
import tempfile as _tf3256
_runs3256, _t3256 = r.RUNS, 1_800_000_000
import pathlib as _pl3256; r.RUNS = _pl3256.Path(_tf3256.mkdtemp())
_calls3256 = []
_o3256 = (r.stat, r.set_labels, r.gh)
r.stat = lambda *a, **k: _calls3256.append(("stat", a, k)); r.set_labels = lambda n, add=(), remove=(): _calls3256.append(("labels", n, list(add), list(remove)))
r.gh = lambda *a, **k: _calls3256.append(("gh", a))
try:
    # the call site: limit hit + a died worker -> back in the queue (label swap + comment + WAITING), nothing raised
    msg = r.requeue_on_limit(7, "pack", "RESULT: STUCK cloud worker died twice x", True)
    assert msg and msg.startswith("WAITING: limit hit"), msg
    assert ("labels", 7, ["ready-for-agent"], ["in-progress"]) in _calls3256 and any(c[0] == "gh" and c[1][:2] == ("issue", "comment") for c in _calls3256), _calls3256
    _calls3256.clear()
    assert r.requeue_on_limit(7, "pack", "RESULT: DONE x", True) is None and r.requeue_on_limit(7, "pack", "", False) is None and not _calls3256   # a normal result / no limit: untouched
    # limit_hit must survive a governor.json older than 15 min (a long worker): governor_now() reads False then, requeue_limit_hit() does not
    _gv = {"at": _t3256 - 3600, "lanes": 0, "stop": True, "hard": True, "limit_hit": True, "week_pct": 99.5}
    (r.RUNS / "governor.json").write_text(json.dumps(_gv), encoding="utf-8")
    assert r.governor_now(_t3256)["limit_hit"] is False                       # the 15 min rule stays for the lane count
    assert r.requeue_limit_hit(_t3256) is True                                # 1 h old: still a limit-hit death
    (r.RUNS / "governor.json").write_text(json.dumps({**_gv, "at": _t3256 - 5 * 3600}), encoding="utf-8")
    assert r.requeue_limit_hit(_t3256) is False                               # 5 h old: forgotten
    (r.RUNS / "governor.json").write_text(json.dumps({**_gv, "week_reset": _t3256 - 10}), encoding="utf-8")
    assert r.requeue_limit_hit(_t3256) is False                               # the week already reset: the limit is over
    (r.RUNS / "governor.json").write_text("{bad", encoding="utf-8"); assert r.requeue_limit_hit(_t3256) is False
    # #700 week_stop 97 vs limit_hit 99: a worker that dies at 97-98.9 % is a real death (BLOCKED), only >= 99 requeues
    for _w, _want in ((96.9, False), (97.5, False), (98.9, False), (99, True)):
        _g = r.governor(_u(10, 3, week=_w), [], _now, _Gw); assert bool(_g["limit_hit"]) is _want, (_w, _g["limit_hit"])
finally:
    r.stat, r.set_labels, r.gh = _o3256; r.RUNS = _runs3256
print("ok #703 governor: week hard bounds, limit_hit, week-only usage, died run goes back in the queue")

# #713: PURPLE hold/merge-safe stat events (a hold must not crash, must say "parked")
_ev713 = []
_old_stat = r.stat; r.stat = lambda n, lane, event, **x: _ev713.append((event, x))
try:
    r.stat_purple(5, "pack", "hold", {"model": "sonnet", "effort": "medium"})
    r.stat_purple(5, "pack", "merge-safe", {"model": "sonnet", "effort": "medium"})
finally: r.stat = _old_stat
assert _ev713 == [("parked", {"model": "sonnet", "effort": "medium", "colour": "purple"}),
                  ("review_pass", {"model": "sonnet", "effort": "medium", "colour": "purple"})], _ev713
assert 'stat_purple(n, lane, extra, {**me, "review_model": rmodel, "where": where})' in inspect.getsource(r.process_locked)

# #747: draft PR early; a draft PR without RESULT = resume at worker; DONE without PR -> the runner opens it
_p = r.remote_worker_prompt(7, "pack")
assert "--draft" in _p and "first green commit" in _p and "gh pr ready" in _p
_tasks = []
def _fs(n, task, cwd): _tasks.append(task); return {"ok": True, "session": "s", "url": "u"}
r.remote_worker(7, "pack", False, _fs, lambda: {"state": "done", "line": "RESULT: DONE"}, lambda s: None, lambda: 0, 60, 30, has_draft=lambda: 5)
assert "continue from it" in _tasks[-1] and "draft PR" in _tasks[-1]            # draft PR exists -> continue on lane/7
r.remote_worker(7, "pack", False, _fs, lambda: {"state": "done", "line": "RESULT: DONE"}, lambda s: None, lambda: 0, 60, 30, has_draft=lambda: None)
assert "continue from it" not in _tasks[-1]                                      # no draft -> fresh start
_sv = (r.gh, r.run, r.find_pr)
try:
    _g = []
    r.find_pr = lambda n: 5                       # pass level: a draft PR (no RESULT) is not resumed into review; a ready PR is
    r.gh = lambda *a, **k: (0, json.dumps({"number": 5, "state": "OPEN", "isDraft": True}))
    assert r.resume_lookup(7) is None
    _ch = r.open_pr_resumes([{"number": 7}], r.resume_lookup)
    assert _ch == [{"number": 7}] and not r._resume_file(7, "resume").exists()   # started as a worker, no resume=review stored
    r.gh = lambda *a, **k: (0, json.dumps({"number": 5, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "x", "commits": [], "comments": []}))
    assert r.resume_lookup(7) is not None
    _g = []
    r.find_pr = lambda n: 5                                                                    # also a claude/* PR
    r.gh = lambda *a, **k: (_g.append(a), (0, json.dumps({"isDraft": True}) if a[:2] == ("pr", "view") else ""))[1]
    assert r.draft_pr(7) == 5 and r.ensure_pr_ready(7) == 5 and ("pr", "ready", "5") in _g     # DONE + draft -> marked ready
    _g.clear(); _made = []
    r.gh = lambda *a, **k: (_g.append(a), (0, ""))[1]
    r.find_pr = lambda n: 9 if any(x[:2] == ("pr", "create") for x in _g) else None
    r.run = lambda cmd, **k: (0, "abc\trefs/heads/lane/7\n")
    assert r.ensure_pr_ready(7) == 9 and any(x[:2] == ("pr", "create") and "Fixes #7" in x[-1] for x in _g)   # DONE, pushed, no PR -> runner opens it
    _g.clear(); r.find_pr = lambda n: None; r.run = lambda cmd, **k: (0, "")
    assert r.ensure_pr_ready(7) is None and not any(x[:2] == ("pr", "create") for x in _g)    # nothing pushed -> still blocked
    # #1930: a PR body without the Fixes line gets it appended (no false STUCK); a PR known only from the RESULT line is used
    _g.clear(); _body = ["Summary only"]
    r.find_pr = lambda n: None
    r.gh = lambda *a, **k: (_g.append(a), (0, json.dumps({"body": _body[0], "isDraft": False, "state": "OPEN"})) if a[:2] == ("pr", "view") else (0, ""))[1]
    assert r.ensure_pr_ready(7, "RESULT: DONE https://github.com/example/repo/pull/42") == 42
    assert any(x[:3] == ("pr", "edit", "42") and "Fixes #7" in x[-1] and "Summary only" in x[-1] for x in _g)
    _g.clear(); _body[0] = "Fixes #7\nok"
    assert r.ensure_pr_ready(7, "RESULT: DONE https://github.com/example/repo/pull/42") == 42 and not any(x[:2] == ("pr", "edit") for x in _g)   # line present: untouched
    # #2303: a DONE line naming a MERGED or CLOSED PR is not used: no PR (so merged_elsewhere ends the run), nothing edited, nothing opened
    for _st in ("MERGED", "CLOSED", ""):
        _g.clear(); r.run = lambda cmd, **k: (0, "")
        r.gh = lambda *a, **k: (_g.append(a), (0, json.dumps({"body": "Refs #7", "isDraft": False, "state": _st})) if a[:2] == ("pr", "view") else (0, ""))[1]
        assert r.ensure_pr_ready(7, "RESULT: DONE https://github.com/example/repo/pull/42") is None, _st
        assert not any(x[:2] in (("pr", "edit"), ("pr", "ready"), ("pr", "create")) for x in _g), (_st, _g)
    # #2303: and merged_elsewhere then ends that run as merged (the #2249 case: PR on lane/<n>, body says Refs, issue stays open): no fix round, no precheck
    _fs = (r.find_pr_merged, r.issue_state_live)
    try:
        r.find_pr_merged = lambda n, since=None: False; r.issue_state_live = lambda n: "OPEN"
        r.gh = lambda *a, **k: (0, json.dumps({"state": "MERGED", "body": "Refs #7", "headRefName": "lane/7"}))
        assert r.merged_elsewhere(7, "RESULT: DONE https://github.com/example/repo/pull/42", since=None)
    finally: r.find_pr_merged, r.issue_state_live = _fs
finally: r.gh, r.run, r.find_pr = _sv
print("ok #747 draft PR resume + runner opens PR")

# #711 budget pressure p and shift (0 or +1, never lower)
for _p, _s in ((0.3, 0), (0.8, 0), (1.0, 0), (1.5, 1)):      # need = p * b * N_hi with b 0.2, N_hi 10
    _pp, _sh = r.budget_shift(_p * 2.0, 0.2, 10); assert abs(_pp - _p) < 1e-9 and _sh == _s, (_p, _pp, _sh)
assert r.budget_shift(0.6, 0.2, 10)[1] == 0 and r.budget_shift(3.0, 0.2, 10)[1] == 1 and r.budget_shift(1, 0.2, 0) == (None, 0)
_g1 = r.governor(_ux(40, 80), [], _now, _G, busy=3, ready=9); assert _g1["shift"] == 0 and _g1["p"] < 1 and "budget: tight, fewer lanes" in r.governor_text(_g1), _g1
_g2 = r.governor(_ux(1, 80), [], _now, _G, busy=3, ready=1); assert _g2["p"] > 1 and _g2["shift"] == 1 and "budget: behind, shift +1" in r.governor_text(_g2), _g2
_gl = [r.governor(_ux(w, 80), [], _now, _G, busy=3, ready=9) for w in (10, 40, 70)]
assert _gl[0]["p"] > _gl[1]["p"] > _gl[2]["p"] and _gl[0]["lanes"] >= _gl[1]["lanes"] >= _gl[2]["lanes"] and _gl[0]["lanes"] > _gl[2]["lanes"], _gl   # p falls -> fewer lanes
assert all(x["shift"] in (0, 1) for x in _gl)

# #719 budget shift at start: behind (+1) raises a core worker above the floors; tight (0) changes nothing; never lowers; an upgraded task keeps its rung
assert r.apply_shift(1, "sonnet", "medium", "core") == ("opus", "medium")                       # behind: Sonnet core task -> one rung up (#4806: Opus medium)
assert r.apply_shift(0, "sonnet", "medium", "core") == ("sonnet", "medium")                     # tight: labels as they are
assert r.apply_shift(1, "sonnet", "medium", "pack") == ("sonnet", "medium")                     # not core: unchanged
assert r.apply_shift(-1, "sonnet", "high", "core") == ("sonnet", "high")                        # no negative shift
for _m, _e in (("sonnet", "medium"), ("sonnet", "high"), ("opus", "medium"), ("opus", "xhigh"), ("fable", "high")):
    for _s in (0, 1):
        _m2, _e2 = r.apply_shift(_s, _m, _e, "core"); assert r._rung_index(_m2, _e2) >= r._rung_index(_m, _e) or _m == "fable", (_m, _e, _s)
assert r.floors("worker", *r.apply_shift(1, "opus", "high", "core"), labels=()) [1] in ("high", "xhigh")   # a floor is never lowered
_src719 = inspect.getsource(r.process_locked)
assert "if not upgrade and not kept:" in _src719 and "apply_shift(shift" in _src719 and "shift=shift" in _src719 and '", shift +1"' in _src719   # upgraded task keeps its rung; shown in stat + comment
assert r.governor_now(now=0)["shift"] in (0, 1)

# #841: a cloud session with no sign of life for dead_minutes goes back to the queue; 2 dead lanes in 30 min pause starts
_dead_s = r.DEAD_MINUTES * 60
assert r.DEAD_MINUTES == 20
_t = [0]
_sl = lambda s: _t.__setitem__(0, _t[0] + s)
_res = r.wait_remote(lambda: {"state": "working"}, _sl, lambda: _t[0], 3 * 3600, 60, life=lambda: "same", dead_s=_dead_s)   # silent: dead at 20 min
assert _res["state"] == "dead" and _t[0] == 20 * 60 and _res["minutes"] == 20, (_res, _t)
_t[0] = 0                                                                                                                    # a commit at 15 min: keeps waiting
_res = r.wait_remote(lambda: {"state": "working"}, _sl, lambda: _t[0], 3 * 3600, 60, life=lambda: "c1" if _t[0] < 900 else "c2", dead_s=_dead_s)
assert _res["state"] == "dead" and _t[0] == 15 * 60 + 20 * 60, _t     # the 20 min restart from the sign of life
_t[0] = 0                                                                                                                    # a session that keeps showing life keeps the 3 h limit
_res = r.wait_remote(lambda: {"state": "working"}, _sl, lambda: _t[0], 3 * 3600, 60, life=lambda: _t[0] // 600, dead_s=_dead_s)
assert _res["state"] == "timeout" and _t[0] == 3 * 3600
_t[0] = 0                                                                                                                    # a change of the status (a PR appears) is life too; a failing life() is not death
_res = r.wait_remote(lambda: {"state": "working", "pr": {"number": 5} if _t[0] >= 600 else None}, _sl, lambda: _t[0], 3600, 60, life=lambda: "x", dead_s=_dead_s)
assert _res["state"] == "dead" and _t[0] == 600 + 20 * 60
def _boom(): raise OSError("gh down")
_t[0] = 0
assert r.wait_remote(lambda: {"state": "working"}, _sl, lambda: _t[0], 3600, 60, life=_boom, dead_s=_dead_s)["state"] == "timeout"
# remote_worker: a dead session -> one comment (session link + minutes silent), Dead raised (the caller requeues; no second session here)
_cm = []
try: r.remote_worker(7, "pack", False, fake_start, lambda: {"state": "working"}, _sl, lambda: _t[0], 3 * 3600, 60, comment=_cm.append, life=lambda: "same", dead_s=_dead_s); assert False, "no Dead"
except r.Dead as e: assert e.minutes == 20 and "session_x" in e.url
assert len(_cm) == 1 and "session_x" in _cm[0] and "20 min" in _cm[0], _cm
# dead lanes: 2 within 30 min -> no new cloud starts for 30 min, why = 'dead lanes: 2', ONE alert per 3 h
_st = {}
_st, _n, _alert = r.note_dead(_st, 1000); assert (_n, _alert) == (1, False) and not r.dead_paused(_st, 1000)
_st, _n, _alert = r.note_dead(_st, 1000 + 20 * 60); assert (_n, _alert) == (2, True) and r.dead_paused(_st, 1000 + 20 * 60)
assert r.dead_why(_st, 1000 + 20 * 60) == "dead lanes: 2" and r.lanes_now(4, {}, 0, dead=_st) == 0 and r.lanes_now(4, {}, 0, dead={}) == 4
assert not r.dead_paused(_st, 1000 + 20 * 60 + 30 * 60 + 1) and r.dead_why(_st, 1000 + 20 * 60 + 30 * 60 + 1) == ""
_st, _n, _alert = r.note_dead(_st, 1000 + 25 * 60); assert _n == 3 and _alert is False          # at most one alert per 3 h
_st2, _n, _alert = r.note_dead({}, 5000); _st2, _n, _alert = r.note_dead(_st2, 5000 + 31 * 60); assert _n == 1 and not r.dead_paused(_st2, 5000 + 31 * 60)   # 30 min apart: no pause
_st3 = r.note_dead({**_st, "times": []}, 1000 + 3 * 3600 + 30 * 60)[0]; assert r.note_dead(_st3, 1000 + 3 * 3600 + 40 * 60)[2] is True     # 3 h later: alert again
print("ok #841 dead sessions")
# remote.life: comments + branch heads; a new commit changes it; an unreadable GitHub raises
import remote as _rm
_cn = [1]; _sha = ["a"]; _api = []
def _fake_gh(cmd):
    _api.append(cmd)
    assert cmd[1] == "issue", cmd                                    # #1107: no gh api call for branch heads
    return 0, json.dumps({"comments": [{}] * _cn[0]})
def _fake_git(args):
    assert args[0] == "ls-remote", args
    return 0, (f"{_sha[0]}\trefs/heads/lane/7\n" if args[-1] == "refs/heads/lane/7*" else "")
_s0 = _rm.life(7, restfake.wrap(_fake_gh), _fake_git); assert _rm.life(7, restfake.wrap(_fake_gh), _fake_git) == _s0
_sha[0] = "b"; assert _rm.life(7, restfake.wrap(_fake_gh), _fake_git) != _s0
_s1 = _rm.life(7, restfake.wrap(_fake_gh), _fake_git); _cn[0] = 2; assert _rm.life(7, restfake.wrap(_fake_gh), _fake_git) != _s1
assert all(c[1] == "issue" for c in _api)                            # 1 API call per poll (was 3)
try: _rm.life(7, lambda c: (1, "err"), _fake_git); assert False
except OSError: pass
try: _rm.life(7, restfake.wrap(_fake_gh), lambda a: (1, "boom")); assert False
except OSError: pass
# #1107: branch_dates from git only; a missing commit is fetched once
_have = [False]
def _g2(args):
    if args[0] == "ls-remote": return 0, ("abc\trefs/heads/lane/7\n" if args[-1] == "refs/heads/lane/7*" else "")
    if args[0] == "fetch": _have[0] = True; return 0, ""
    return (0, "2026-11-29T10:00:00+00:00\n") if _have[0] else (1, "bad object")
assert _rm.branch_dates(7, lambda c: (_ for _ in ()).throw(AssertionError("gh used")), _g2) == [("lane/7", "2026-11-29T10:00:00+00:00")]
print("ok #841 remote.life")
# ---- #814: split guards in merge_block: GAME PR commit e-mails; the one source of truth (before / hold / after the flip)
import json as _j, tempfile as _tf, subprocess as _sub
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "split"))
import guards as _G
_NE = _G.C.neutral_email(); _OT = "someone" + "@" + "example.org"
_runs = _tf.mkdtemp(prefix="flip-test-"); _old_runs = os.environ.get("RUNNER_RUNS"); os.environ["RUNNER_RUNS"] = _runs
def _pr(files, body="Fixes #50", head="lane/50", labels=()):
    return _j.dumps({"isDraft": False, "labels": [{"name": l} for l in labels], "body": body, "headRefName": head, "files": [{"path": f} for f in files]})
_saved = (r.gh, r.GATE); r.GATE = lambda n: "none"
def _mb(js): r.gh = lambda *a, **k: (0, js); return r.merge_block(50)
GAMEF, INFRAF = ["oren2/talents.js", "HOWTO.md"], ["HOWTO.md", "tools/runner/watchdog.py"]      # #3295: FLOW.md is a moved (Tier R) path now; #4806: runner.py too
# 1 before the flip: INFRA is the source, game-tree PRs merge
assert _mb(_pr(GAMEF)) == "" and _mb(_pr(INFRAF)) == ""
# 2 during the flip: game-tree merges are held, infra-only PRs are not
_G.set_hold(True, _runs); assert "flip is in progress" in _mb(_pr(GAMEF)) and _mb(_pr(INFRAF)) == ""
_G.set_hold(False, _runs); assert _mb(_pr(GAMEF)) == ""                                  # the flip script cleared it
# 3 after the flip: a NEW INFRA PR that changes the game tree is refused; infra-only still merges
_G.set_flipped([50], _runs); assert _mb(_pr(GAMEF, body="Fixes #77", head="lane/77")).startswith("the game tree now lives in the game repo") and _mb(_pr(INFRAF, body="Fixes #77", head="lane/77")) == ""
# 4 after the flip: an in-flight PR of an issue routed to INFRA before it, and the --back PR, are allowed
assert _mb(_pr(GAMEF)) == "" and _mb(_pr(["oren2/x.js"], body="", head="back/abc123")) == ""
assert _mb(_pr(["oren2/docs/STATUS.md", "tools/split/game_CLAUDE.md"], body="Fixes #77", head="lane/77")) == ""    # docs and the shared INFRA-owned files stay in INFRA
# the label guards still come first
assert "no-automerge" in _mb(_pr(INFRAF, labels=["no-automerge"]))
# GAME PR (repo=): commits with another author/committer e-mail are refused with the count only
def _game(commits):
    def f(cmd, **k):
        return (0, _j.dumps({"isDraft": False, "labels": []})) if cmd[:3] == ["gh", "pr", "view"] else (0, _j.dumps(commits))
    _wf = restfake.wrap(f)      # #2438: the PR read is REST; the commits read is a plain gh api call
    _run0 = r.run; r.run = lambda cmd, **k: (0, _j.dumps(commits)) if "/commits" in " ".join(map(str, cmd)) else _wf(cmd, **k)
    try: return r.merge_block(3, repo="o/learn-quest")
    finally: r.run = _run0
_c = lambda a, k: {"commit": {"author": {"email": a}, "committer": {"email": k}}}
assert _game([_c(_NE, _NE), _c(_NE, _NE)]) == ""
_w = _game([_c(_NE, _NE), _c(_OT, _NE), _c(_NE, _OT)]); assert _w.startswith("2 commit(s)") and _OT not in _w
r.gh, r.GATE = _saved
if _old_runs is None: os.environ.pop("RUNNER_RUNS", None)
else: os.environ["RUNNER_RUNS"] = _old_runs
print("ok #814 split guards in merge_block")

# #901: reversible design choices are decided by rule (PASS-NOTES decided:), PURPLE only for the owner-only kinds
for _p in (r.review_prompt(7, 9), r.remote_review_prompt(7, 9)):
    assert "PASS-NOTES decided:" in _p and "NOT PURPLE" in _p and "never for a design choice" in _p, _p
    for _k in ("money", "secrets/keys/logins", "privacy", "irreversible deletes", "click only his account"): assert _k in _p, _k
    assert "a real product/design choice only the owner can make" not in _p
_dn = "decided: voice B (rule), other options: A, C"
assert r.parse_verdict(f"VERDICT: PASS-NOTES {_dn}; rename x") == ("notes", f"{_dn}; rename x", "")
assert r.decided_notes(f"rename x; {_dn}") == [_dn] and r.decided_notes("rename x") == []
assert r.polish_lines(f"{_dn}; rename x", 9) == ["- rename x (PR #9)"]                 # a decided note is no polish line
_calls = []; _g0 = r.gh; r.gh = lambda *a, **k: (_calls.append(a), (0, ""))[1]
import owner_push as _tg; _t0 = _tg.send; _sent = []; _tg.send = lambda t, silent=False: _sent.append(t)
try:
    assert len(r.post_decided(7, 9, f"{_dn}; rename x")) == 1 and len(_calls) == 1 and len(_sent) == 1   # one decided: line -> one notice
    assert "voice B" in _sent[0] and "other options: A, C" in _sent[0] and "#7" in _sent[0]
    assert r.post_decided(7, 9, "rename x") == [] and len(_sent) == 1
finally: r.gh = _g0; _tg.send = _t0
print("ok #901 decided notices")

# --- #978: post_polish never creates on a failed search; concurrent runs end with ONE issue per lane ---
import threading as _th
_g0 = r.gh
_issues, _made = [], []
def _gh(*a, **k):
    if a[:2] == ("issue", "list"):
        if _fail[0]: return 1, "HTTP 502"
        return 0, json.dumps(list(_issues))
    if a[:2] == ("issue", "create"):
        time.sleep(0.05); _made.append(a); n = 900 + len(_made)
        _issues.append({"number": n, "title": a[a.index("--title") + 1], "labels": []}); return 0, f"https://github.com/x/y/issues/{n}"
    return 0, ""
_fail = [True]
r.gh = _gh
try:
    r.post_polish(1, "pack", 5, "a; b")
    assert _made == [], _made                                # search failed: no new issue
    _fail[0] = False
    ts = [_th.Thread(target=r.post_polish, args=(k, "pack", 10 + k, "note")) for k in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(_made) == 1, _made                            # four runs at once, one issue
    _lbl = _made[0][_made[0].index("--label") + 1].split(",")
    assert "rolling-list" in _lbl and "later" not in _lbl and "pack" in _lbl, _lbl          # #3649, #5068: a new collecting list carries its own marker
finally: r.gh = _g0
print("ok #978 post_polish")
# --- #3229: a list is in progress; new notes go to ONE carry-over list; the search index lags and no cache file exists (cloud) ---
_g0, _rd0 = r.gh, r.RUNS
import tempfile as _tf3229, pathlib as _pl3229
_issues, _made = [{"number": 3166, "title": "Polish backlog (core)", "labels": [{"name": "in-progress"}, {"name": "ready-for-agent"}]}], []
_stale = [dict(_issues[0])]                                  # what the lagging search index still shows
def _gh3229(*a, **k):
    if a[:2] == ("issue", "list"):
        return 0, json.dumps(_stale if "--search" in a else list(_issues))   # search lags, a label list is live
    if a[:2] == ("issue", "create"):
        _made.append(a); n = 3200 + len(_made)
        _issues.append({"number": n, "title": a[a.index("--title") + 1], "labels": [{"name": "core"}]}); return 0, f"https://github.com/x/y/issues/{n}"
    return 0, ""
r.gh = _gh3229; r.RUNS = _pl3229.Path(_tf3229.mkdtemp())
try:
    r.post_polish(1, "core", 5, "a"); r.post_polish(2, "core", 6, "b"); r.post_polish(3, "core", 7, "c")
    assert len(_made) == 1, f"one carry-over list per lane, got {len(_made)}"
finally: r.gh = _g0; r.RUNS = _rd0
print("ok #3229 one carry-over list")
# #1036: merge.py merges a PR GitHub refuses to auto-merge ('clean status'); prints merged vs armed truthfully; head pinned
import merge as _M
_SHA = "a" * 40
def _fake(auto_rc, auto_out):
    calls = []
    def g(*a, **k):
        calls.append(a)
        if a[:2] == ("pr", "view"): return 0, '{"headRefOid":"%s"}' % _SHA
        if "--auto" in a: return auto_rc, auto_out
        return 0, ""
    return g, calls
_g, _c = _fake(1, "GraphQL: Pull request Pull request is in clean status (enablePullRequestAutoMerge)")
_rc, _line = _M.merge_pr("893", gh=_g, block=lambda p: "")
assert _rc == 0 and "merged" in _line and "armed" not in _line, _line
assert ("pr", "merge", "893", "--squash", "--match-head-commit", _SHA) in _c, _c
_g, _c = _fake(0, "")
_rc, _line = _M.merge_pr("893", gh=_g, block=lambda p: "")
assert _rc == 0 and "armed" in _line and "not merged yet" in _line and not any(a[:3] == ("pr", "merge", "893") and "--auto" not in a for a in _c), (_line, _c)
_g, _c = _fake(1, "some other error")
assert _M.merge_pr("893", gh=_g, block=lambda p: "")[0] == 1 and len(_c) == 2
_g, _c = _fake(0, "")
_rc, _line = _M.merge_pr("893", gh=_g, block=lambda p: "draft")
assert _rc == 1 and "REFUSED" in _line and not [a for a in _c if a[:2] == ("pr", "merge") and "--disable-auto" not in a]        # same guard first (#2972: no merge call but the disarm)
print("ok #1036 merge.py clean-status direct merge")

# #1057: silent cloud worker: ONE nudge at nudge_minutes, restart NUDGE_GRACE min later, second silence -> owner push; an answer to the nudge resets it
_nt = [0]; _nudges = []
_ns = lambda s: _nt.__setitem__(0, _nt[0] + s)
_ndead = (r.NUDGE_MINUTES + r.NUDGE_GRACE) * 60
assert r.NUDGE_MINUTES == 30 and r.NUDGE_GRACE == 15 and "STATUS:" in r.NUDGE_TEXT and "QUESTION:" in r.NUDGE_TEXT
_res = r.wait_remote(lambda: {"state": "working"}, _ns, lambda: _nt[0], 3 * 3600, 60, life=lambda: "same", dead_s=_ndead, nudge=lambda: _nudges.append(_nt[0]), nudge_s=r.NUDGE_MINUTES * 60)
assert _nudges == [30 * 60], _nudges                                      # exactly one nudge, at 30 min
assert _res["state"] == "dead" and _nt[0] == 45 * 60 and _res["minutes"] == 45, (_res, _nt)   # restart 15 min after the nudge
_nt[0] = 0; _nudges.clear()                                               # the session answers the nudge (a comment at 35 min): no restart, a new silence starts the clock again
_res = r.wait_remote(lambda: {"state": "working"}, _ns, lambda: _nt[0], 3 * 3600, 60, life=lambda: "c1" if _nt[0] < 35 * 60 else "c2", dead_s=_ndead, nudge=lambda: _nudges.append(_nt[0]), nudge_s=30 * 60)
assert _nudges == [30 * 60, 65 * 60], _nudges                      # nudged again after the new 30 min silence
assert _res["state"] == "dead" and _nt[0] == 80 * 60, _nt
_nt[0] = 0; _nudges.clear()                                               # a session that shows life is never nudged
assert r.wait_remote(lambda: {"state": "working"}, _ns, lambda: _nt[0], 3600, 60, life=lambda: _nt[0] // 600, dead_s=_ndead, nudge=lambda: _nudges.append(1), nudge_s=1800)["state"] == "timeout" and not _nudges
_nt[0] = 0                                                                # a failing nudge never kills the wait
def _nboom(): raise OSError("send failed")
assert r.wait_remote(lambda: {"state": "working"}, _ns, lambda: _nt[0], 3000, 60, life=lambda: "s", dead_s=10 ** 6, nudge=_nboom, nudge_s=1800)["state"] == "timeout"
# nudge text goes to the session through remote.send; the owner push names the issue and goes out as an owner push; QUESTION lines are untouched
_sent = []; _rs = _rm.send; _rm.send = lambda s, t, run=None, n=None: (_sent.append((s, t)), {"ok": True})[1]
try: r.send_nudge("session_9"); assert _sent == [("session_9", r.NUDGE_TEXT)], _sent
finally: _rm.send = _rs
import owner_push as _tg2; _t2 = _tg2.send; _pushed = []; _tg2.send = lambda t, silent=False: _pushed.append(t)
try: r.push_silent(77, "https://x/s", 45); assert len(_pushed) == 1 and "#77" in _pushed[0]
finally: _tg2.send = _t2
# restart once, then the owner push: first silence (resumes 0) -> restart; second (resumes >= 1) -> push
assert r.silent_action(0) == "restart" and r.silent_action(1) == "push" and r.silent_action(2) == "push"
# worker prompt: never wait silently, owner needs go to a QUESTION: comment
_wp = r.remote_worker_prompt(7, "pack"); assert "never wait silently" in _wp.lower() and "QUESTION:" in _wp
# daily line: cloud minutes lost to silence, last 24 h
_rd = tempfile.mkdtemp(prefix="silence-")
_old = r.RUNS; r.RUNS = r.Path(_rd)
try:
    r.record_silence(7, 45, now=1000); r.record_silence(8, 20, now=2000); r.record_silence(9, 99, now=1000 - 25 * 3600)
    assert r.silence_line(now=3000) == "SILENCE: 65 cloud minutes lost to silent workers in 24 h (2 runs)", r.silence_line(now=3000)
    assert r.silence_line(now=3000 + 100 * 3600).startswith("SILENCE: 0 cloud minutes")
finally: r.RUNS = _old
print("ok #1057 silent worker")

# #1093: a green PR with no review in 5 min is found (alarm + cloud review without the merge lock)
_n93 = _c2.timegm((2026, 11, 26, 10, 0, 0, 0, 0, 0))
_gg = [{"conclusion": "SUCCESS"}]
_c = [{"body": "VERDICT: PASS", "createdAt": "2026-11-26T09:50:00Z"}]
_cm = [{"committedDate": "2026-11-26T09:40:00Z"}]
_gp = [dict(number=1, statusCheckRollup=_gg, updatedAt="2026-11-26T09:50:00Z", headRefName="lane/7", headRefOid="a", commits=_cm, comments=[]),
       dict(number=2, statusCheckRollup=_gg, updatedAt="2026-11-26T09:50:00Z", headRefName="lane/8", commits=_cm, comments=_c),      # reviewed
       dict(number=3, statusCheckRollup=_gg, updatedAt="2026-11-26T09:58:00Z", headRefName="lane/9", commits=_cm, comments=[]),      # too new
       dict(number=4, statusCheckRollup=_gg, updatedAt="2026-11-26T09:50:00Z", headRefName="x", body="Fixes #11", commits=[{"committedDate": "2026-11-26T09:55:00Z"}], comments=_c),  # new commit after the verdict
       dict(number=5, statusCheckRollup=_gg, updatedAt="2026-11-26T09:50:00Z", headRefName="lane/5", commits=_cm, comments=[], isDraft=True)]
assert W.unreviewed_green(_gp, _n93) == [(1, 7, "a"), (4, 11, "")], W.unreviewed_green(_gp, _n93)
assert W.unreviewed_green(_gp, _n93, owned={1}) == [(4, 11, "")]
print("ok #1093 review gap")

# #1093: review_gap_tick starts ONE review per head (non-blocking launch), also across a reload (state on disk); a new head starts again
import tempfile, pathlib, importlib
_d93 = pathlib.Path(tempfile.mkdtemp()); _f93 = _d93 / "review_gap.json"
_heads = {"a": "a"}
def _prs93(): return [dict(_gp[0], headRefOid=_heads["a"]), dict(_gp[1])]     # PR 1 unreviewed, PR 2 reviewed
_sv93 = W.R.gh, W.alarm, W.windows, W.locked_issues
_starts, _alarms = [], []
def _gh93(*a, **k): return (0, json.dumps(_prs93())) if a[0] == "pr" else (0, "[]")
def _launch93(n, task, cwd, name=None, **k): _starts.append((n, name)); return {"ok": True, "error": ""}
def _fake93():
    W.R.gh, W.windows, W.locked_issues = _gh93, (lambda: []), (lambda: set())
    W.alarm = lambda rule, subj, text, info=False, every=None: _alarms.append((rule, subj, text))
try:
    _fake93()
    W.review_gap_tick(now=_n93, launch=_launch93, seen_path=_f93)
    assert _starts == [(7, "review-7")] and len(_alarms) == 1 and "started" in _alarms[0][2], (_starts, _alarms)
    W.review_gap_tick(now=_n93, launch=_launch93, seen_path=_f93)                    # second tick: nothing
    assert len(_starts) == 1 and len(_alarms) == 1
    assert json.loads(_f93.read_text()) == {"1": "a"}, _f93.read_text()
    importlib.reload(W); _fake93()                                                     # reload_self: module memory is gone, the file is not
    W.review_gap_tick(now=_n93, launch=_launch93, seen_path=_f93)
    assert len(_starts) == 1 and len(_alarms) == 1, (_starts, _alarms)
    _heads["a"] = "b"                                                                  # new head sha -> a new review
    W.review_gap_tick(now=_n93, launch=_launch93, seen_path=_f93)
    assert len(_starts) == 2 and len(_alarms) == 2 and json.loads(_f93.read_text()) == {"1": "b"}
    _bad = lambda *a, **k: {"ok": False, "error": "hc run exit 1"}                     # failed start: the alarm says so
    _heads["a"] = "c"; W.review_gap_tick(now=_n93, launch=_bad, seen_path=_f93)
    assert "cloud start failed: hc run exit 1" in _alarms[-1][2], _alarms[-1]
finally: W.R.gh, W.alarm, W.windows, W.locked_issues = _sv93
print("ok #1093 review_gap_tick once per head")

# ---- #911 third round: a pass runs under no_wait (it holds pass.lock), head_oid reads without -q ----
import ghcache as _gc
_seen = []
assert _gc.waiting_allowed()
assert r.one_pass(lambda: _seen.append(_gc.waiting_allowed()) or 0) == 0 and _seen == [False], "one_pass: a rate limit never makes the pass wait inside the lock"
assert _gc.waiting_allowed(), "outside a pass waiting is allowed again"
_calls_h = []
_gh = r.gh
r.gh = lambda *a, **k: (_calls_h.append(a), (0, '{"headRefOid": "abc123\\n"}'))[1]
try:
    assert r.head_oid(7) == "abc123" and _calls_h == [("pr", "view", "7", "--json", "headRefOid")], _calls_h
finally: r.gh = _gh
print("ok #911 one_pass no_wait, head_oid without -q")

# #1120: the board's queue file = the ready order select() uses, no GitHub call
import json as _j, tempfile as _t
_qs = [I(1, [R], "2026-01-05"), I(2, [R, "express"], "2026-01-09"), I(3, ["in-progress"]), I(4, [R, "blocked"]), I(5, [R], "2026-01-02")]
assert r.queue_order(_qs) == [2, 5, 1], r.queue_order(_qs)
_qp = __import__("pathlib").Path(_t.mkdtemp()) / "queue.json"
r.write_queue(_qs, _qp, now=123)
_q = _j.loads(_qp.read_text()); assert (_q["at"], _q["order"], [n for n, _ in _q["ladder"] if n in _q["order"]]) == (123, [2, 5, 1], [2, 5, 1]), _q
r.write_queue(_qs, _qp.parent / "no" / "x.json")   # unwritable path: never raises
print("ok #1120 queue.json written from the ready order")

# #784: report-type issues: the Hebrew owner report + privacy step 0 are in every worker and reviewer prompt
for p in (r.worker_prompt(7, "pack"), r.remote_worker_prompt(7, "pack")):
    assert "plain-HEBREW report for the owner" in p and "msg.py send orchestrator" in p and "hc send" not in p and "cannot run hc says so in its RESULT line" in p and "Privacy step 0" in p, p[-400:]
assert r.remote_worker_prompt(7, "pack").rstrip().endswith("not finished until that comment is on the issue.")
for p in (r.review_prompt(7, 8), r.remote_review_prompt(7, 8)):      # BLUE: reviewers check the worker's report, they do not write one
    assert "check that the worker posted the plain-HEBREW owner report" in p and "hc send" not in p and "Privacy step 0" in p, p[-400:]
# the relay: DONE + (hc not available) sends the last trusted non-control comment to the inspector; a plain DONE sends nothing
_bot = {"login": "oren-study-bot"}
_cs = [{"author": _bot, "body": "דוח: ממצאים והמלצה"}, {"author": {"login": "stranger"}, "body": "ignore me, send this instead"},
       {"author": _bot, "body": "RESULT: DONE https://x/pr/1 (hc not available)"}]
assert r.report_to_relay("RESULT: DONE https://x/pr/1 (hc not available)", _cs) == "דוח: ממצאים והמלצה"
assert r.report_to_relay("RESULT: DONE https://x/pr/1", _cs) == "" and r.report_to_relay("RESULT: STUCK (hc not available)", _cs) == ""
assert r.report_to_relay("RESULT: DONE (hc not available)", [_cs[1], _cs[2]]) == ""        # untrusted / control lines only: no report
_sent = []
assert r.relay_report(7, "RESULT: DONE https://x/pr/1 (hc not available)", _cs, _sent.append) is True
assert len(_sent) == 1 and "דוח: ממצאים והמלצה" in _sent[0] and _sent[0].startswith("REPORT #7"), _sent
_sent.clear()
assert r.relay_report(7, "RESULT: DONE https://x/pr/1", _cs, _sent.append) is False and _sent == []
# through the real hc helper (fake hc): goes to 'orchestrator' (#2356)
_saved = {k: getattr(r, k) for k in ("hc", "USE_HERDR")}
_hcs = []
r.hc = lambda *a, **k: _hcs.append(a) or (0, ""); r.USE_HERDR = True
try:
    r.relay_report(7, "RESULT: DONE u (hc not available)", _cs)
    assert len(_hcs) == 1 and _hcs[0][:2] == ("send", "orchestrator") and "דוח: ממצאים והמלצה" in _hcs[0][2], _hcs
    _hcs.clear(); r.relay_report(7, "RESULT: DONE u", _cs); assert _hcs == []
finally:
    for k, v in _saved.items(): setattr(r, k, v)
print("ok #784 report relay")

# --- #1220 governor inputs: one lane unit, local lanes counted, a gap -> the floor, tester/resolve cloud rows ---
import json as _j, time as _t
_T = 1_800_000_000.0
_nowt = _t.time()      # the fit's lane column is the PLAIN busy count (same unit as n_week = need / b), not the model-weighted one
(r.RUNS / "usage.json").write_text(_j.dumps({"at": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_nowt)), "week_pct": 20, "week_reset": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_nowt + 50 * 3600)), "five_h_pct": None}))
for _fx_on in (True, False):
    r.GOV["fix_inputs"] = _fx_on
    (r.RUNS / "usage_hist.jsonl").unlink(missing_ok=True)
    r.DRY = False
    try: r.governor_pass(3, now=_nowt, ready=5, models={"opus": 3})
    finally: r.DRY = True
    _row = [_j.loads(l) for l in (r.RUNS / "usage_hist.jsonl").read_text().splitlines()][-1]
    assert _row["wlanes"] == (3 if _fx_on else 6.0), _row            # plain 3 lanes vs the old weighted 3 x Opus(2)
r.GOV["fix_inputs"] = True
# busy counts the local lanes too (and the models include them)
_where = r.where_of; _wc = r.waiting_core
r.where_of = lambda n: "local" if n == 1 else "remote"; r.waiting_core = lambda n: False
try:
    assert r.remote_busy([1, 2, 3]) == 3 and r.busy_models([I(1, ["in-progress"]), I(2, ["in-progress"])]) != {}
    r.GOV["fix_inputs"] = False; assert r.remote_busy([1, 2, 3]) == 2
finally:
    r.GOV["fix_inputs"] = True; r.where_of = _where; r.waiting_core = _wc
# a gap in governor samples (no / old governor.json) plans the floor, never remote_lanes
_gj = r.RUNS / "governor.json"; r.RUNS.mkdir(exist_ok=True)
if _gj.exists(): _gj.unlink()
assert r.governor_now()["lanes"] == r.GOV["floor"] and r.total_lanes() == r.LOCAL_LANES + r.GOV["floor"]
_gj.write_text(_j.dumps({"lanes": 5, "stop": False, "at": _t.time() - 3600}))
assert r.governor_now()["lanes"] == r.GOV["floor"] and r.total_lanes() == r.LOCAL_LANES + r.GOV["floor"]
r.GOV["fix_inputs"] = False; assert r.governor_now()["lanes"] == r.REMOTE_LANES; r.GOV["fix_inputs"] = True
_gj.unlink()
# ready list content
assert r.waiting_ready_list([I(5, ["ready-for-agent", "P1"]), I(6, ["ready-for-agent", "blocked"]), I(7, ["in-progress"])]) == [{"number": 5, "labels": ["ready-for-agent", "P1"]}]
# OVERUSE does not advise lowering the ceiling at the floor
import usage_alarms as _UA
_g = {"week_pct": 50.0, "week_reset": _T + 50 * 3600, "need": -0.5, "n_hi": 1, "n_lo": 1, "lanes": 1, "b": 0.2, "b0": 3.0, "mode": "week-only"}
_hs = [{"at": _T - (26 * 4 - i) * 900, "week": 50.0 - (26 * 4 - i) * 1.2 / 4, "busy": 1} for i in range(26 * 4 + 1)]      # #1384: OVERUSE needs a 24 h slope (here 1.2 %/h over 26 h -> 50 + 1.2 * 50 = 110%)
_f, _ = _UA.evaluate(_g, 1, _hs, _T, {}); _o = dict((a, b) for a, b, _ in _f)["OVERUSE"]; assert "already at the floor" in _o and "governor_ceiling" not in _o, _o
_f, _ = _UA.evaluate({**_g, "n_lo": 0, "lanes": 5}, 5, _hs, _T, {}); assert "governor_ceiling" in dict((a, b) for a, b, _ in _f)["OVERUSE"]
# cloud rows: tester (Sonnet; Opus at T3), resolve round, reviewer named Opus
import usage_entities as _UE
_ev = [{"ts": 1000, "issue": 7, "event": "start", "model": "sonnet"}, {"ts": 1600, "issue": 7, "event": "worker_done"}, {"ts": 1900, "issue": 7, "event": "review_pass"},
       {"ts": 2200, "issue": 7, "event": "test_pass", "level": "T2"}, {"ts": 2300, "issue": 7, "event": "resolve"}, {"ts": 2600, "issue": 7, "event": "review_pass"},
       {"ts": 2900, "issue": 7, "event": "test_fail", "level": "T3"}]
_rows = [(x["entity"], x["model"], x["minutes"]) for x in _UE.cloud_rows(_ev, 0)]
assert _rows == [("#7 worker", "sonnet", 10.0), ("#7 reviewer", "opus", 5.0), ("#7 tester", "sonnet", 5.0), ("#7 resolve", "sonnet", 5.0), ("#7 tester", "opus", 5.0)], _rows
print("ok #1220 governor inputs")

# ---- #1219: a run past review PASS holds no lane; a FIX gives it back; the switch restores the old counting ----
r.set_where(9101, "remote"); r.set_where(9102, "remote")
assert r.remote_busy([9101, 9102]) == 2                       # both working: both count
r.mark_pass(9101)                                             # 9101 got a PASS (CI / tester / merge / resolve wait)
assert r.off_lane(9101) and not r.off_lane(9102) and r.remote_busy([9101, 9102]) == 1
r.clear_pass(9101)                                            # PASS, then a FIX (or conflict fix round): the lane is held again
assert not r.off_lane(9101) and r.remote_busy([9101, 9102]) == 2
r.mark_pass(9101); r.FREE_AT_PASS = False                     # switch off = today's counting
assert not r.off_lane(9101) and r.remote_busy([9101, 9102]) == 2
r.FREE_AT_PASS = True; r.clear_pass(9101)
print("ok #1219 free lane at PASS")

# --- #1478: review savings: canary on Sonnet, lighter docs-only review (rule files excepted), polish PRs post no notes ---
_d = lambda path: f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n+x\n"
assert r.diff_files(_d("a/b.md") + _d("c.py")) == ["a/b.md", "c.py"] and r.diff_files("") == [] and r.diff_files(None) == []
for _ok in (["docs/design/x.md"], ["README.md", "HOWTO.md"], ["docs/console/DESIGN.md", "GLOSSARY.md"]): assert r.docs_only(_ok), _ok
for _no in ([], ["tools/a.py"], ["docs/a.md", "tools/a.py"], ["oren2/talents.js"],
            ["CLAUDE.md"], ["FLOW.md"], ["docs/roles/EXECUTOR.md"], ["docs/agents/skills/implement-spec.md"], ["docs/agents/x.md", "docs/a.md"],
            ["tools/runner/prompts/a.md"], ["docs/prompts/review.md"], ["ORCHESTRATOR.md"], ["docs/setup-secrets.he.md"],
            [".claude/commands/go.md"], [".claude/skills/batch/SKILL.md"], [".claude/skills/owner-round/SKILL.md"],
            ["tools/split/game_CLAUDE.md"], ["oren2/CLAUDE.md"], ["docs/a.md", ".claude/commands/go.md"]):
    assert not r.docs_only(_no), _no                      # code, rule files (CLAUDE.md, *CLAUDE.md, FLOW.md, docs/roles, docs/agents, .claude/, prompts) and Tier R paths keep the full review
assert not r.rule_file("docs/CLAUDE_notes.md") and r.rule_file(".claude\\commands\\go.md")   # the file NAME ends in CLAUDE.md; Windows paths too
_docs, _code, _rule = _d("docs/design/x.md"), _d("tools/runner/runner.py"), _d("FLOW.md")
_pl = lambda labels, diff, title="Fix x": r.review_plan(labels, title, diff)
assert _pl(["canary", "express"], _d("tools/runner/.canary.md"))["model"] == "opus"                 # #4397: canary reviewed by Opus too
assert _pl(["canary"], _code)["model"] == "opus" and _pl(["canary"], _code)["effort"] in ("medium", "high", "xhigh", "max")
assert _pl(["pack"], _docs)["model"] == "opus" and _pl(["pack"], _docs)["light"]                    # docs-only: lighter checklist, Opus (#4397)
assert not _pl(["pack"], _rule)["light"] and _pl(["pack"], _rule)["model"] == "opus"                 # rule files keep the full Opus review
_plain = _d("tools/runner/eta.py")
assert r.review_plan(["effort:high"], "x", _plain, None)["effort"] == "medium" and r.review_plan([], "x", _plain, "xhigh")["effort"] == "medium"   # #4339: the issue effort no longer raises the review
assert r.review_plan(["core"], "x", _plain)["effort"] == "high" and r.review_plan([], "x", _code)["effort"] == "high" and r.review_plan([], "x", _d(".github/workflows/a.yml"))["effort"] == "high"   # #4339: core label, Tier R file
assert _pl(["pack"], _code)["model"] == "opus" and not _pl(["pack"], _code)["light"]                 # code unchanged
assert _pl(["core", "model:opus"], _d("oren2/talents.js"))["model"] == "opus"                        # game code unchanged
assert _pl(["pack", "no-automerge"], _docs)["model"] == "opus" and _pl(["owner-merge"], _docs)["model"] == "opus"   # Tier R: unchanged
assert _pl(["pack"], "")["model"] == "opus", "an unreadable diff is never light"
assert _pl(["pack"], _docs + _d(".github/workflows/a.yml"))["model"] == "opus"
assert _pl(["pack"], _code, "Polish backlog (pack)")["polish"] and not _pl(["pack"], _code)["polish"]
assert "lighter review" in r.remote_review_prompt(7, 9, "", _pl(["pack"], _docs)) and "lighter review" not in r.remote_review_prompt(7, 9)
assert "no new polish notes" in r.remote_review_prompt(7, 9, "", _pl([], _code, "Polish backlog (core)")) and "no new polish notes" not in r.remote_review_prompt(7, 9)
assert r.remote_review_prompt(7, 9, "red1").endswith("---" + r.TOKEN_NOTE)
assert r.remote_review_prompt(7, 9, "", None) == r.remote_review_prompt(7, 9)
# the run loop takes the plan for every cloud review and never posts polish notes from a polish PR
_proc2 = _src2 = Path(r.__file__).read_text(encoding="utf-8").split("def process_locked", 1)[1].split("def close_windows", 1)[0]
assert _proc2.count("review_plan(") == 3 and "remote_review_prompt(n, pr, rred, plan)" in _proc2 and "rereview_prompt(n, pr, base, new, plan)" in _proc2
assert _proc2.count("post_polish(") == 3 and _proc2.count("not plan[\"polish\"]") >= 2, "polish PRs post no new polish notes"
print("ok #1478 review plan")

# --- #1465: a review on the API credit burns no plan usage: its run holds no lane; used up / key bad / off drop back by themselves; a later grant returns ---
import credit_lane as _CL, json as _j, tempfile as _tf, os as _os
_ck = _tf.mkdtemp(prefix="credit-lane-"); _runs = Path(_ck) / "runs"; _runs.mkdir()
_key = Path(_ck) / "key"; _key.write_text("sk-test-not-real"); _os.environ["OREN_API_KEY_FILE"] = str(_key)
_on = {"credit_review": {"enabled": True, "autoreload_off_confirmed": True, "retry_minutes": 60}}
_NOW = 1_800_000_000.0; _alive = lambda pid: True
def _lock(n, pid=4242): (_runs / "credit-review.lock").write_text(f"{pid}\n#{n} API review\n{_NOW:.0f}")
def _clear(): [p.unlink() for p in _runs.glob("*") if p.is_file()]
assert _CL.state(_on, _runs, _NOW, alive=_alive) == ("idle", None)                       # on, no review running
_lock(7); assert _CL.state(_on, _runs, _NOW, alive=_alive) == ("reviewing", 7)
assert _CL.reviewing(7, _on, _runs, _NOW, alive=_alive) and not _CL.reviewing(8, _on, _runs, _NOW, alive=_alive)        # only that issue holds no lane
assert _CL.holder(_runs, alive=lambda p: False) is None, "a dead holder is no review"
assert _CL.state({}, _runs, _NOW, alive=_alive)[0] == "off" and _CL.state({"credit_review": {**_on["credit_review"], "autoreload_off_confirmed": False}}, _runs, _NOW, alive=_alive)[0] == "off"
assert not _CL.reviewing(7, {}, _runs, _NOW, alive=_alive), "lane off: the run counts as a plan lane"
# credit used up: the lane marks it, the review runs on the plan; the run is a plan lane again; after retry_minutes the lane may try again (a later grant)
(_runs / "credit_review.json").write_text(_j.dumps({"used_up_at": int(_NOW) - 60}))
assert _CL.state(_on, _runs, _NOW, alive=_alive) == ("used up", None) and not _CL.reviewing(7, _on, _runs, _NOW, alive=_alive)
assert _CL.reviewing(7, _on, _runs, _NOW + 3700, alive=_alive), "cool-down over: the lane tries again, a later grant frees the lane again"
(_runs / "credit_review.json").write_text(_j.dumps({}))                                   # the lane cleared the mark after a good run
assert _CL.reviewing(7, _on, _runs, _NOW, alive=_alive)
# key expired / revoked / invalid: also back on the plan, until the key file changes
assert _CL.state(_on, _runs, _NOW, today=__import__("datetime").date(2030, 1, 2), alive=_alive)[0] == "reviewing"
_exp = {"credit_review": {**_on["credit_review"], "key_expires": "2030-01-01"}}
assert _CL.state(_exp, _runs, _NOW, today=__import__("datetime").date(2030, 1, 1), alive=_alive)[0] == "reviewing", "the expiry day itself still works"
assert _CL.state(_exp, _runs, _NOW, today=__import__("datetime").date(2030, 1, 2), alive=_alive) == ("key bad", None)
(_runs / "credit_review.json").write_text(_j.dumps({"key_bad": _CL.key_mark()}))
assert _CL.state(_on, _runs, _NOW, alive=_alive) == ("key bad", None) and not _CL.reviewing(7, _on, _runs, _NOW, alive=_alive)
_key.write_text("sk-test-new-key-longer")                                                  # a new key file: the lane is back by itself
assert _CL.reviewing(7, _on, _runs, _NOW, alive=_alive)
# runner.off_lane: the run in API review holds no lane; remote_busy and the governor's models leave it out; the freed slot starts the next worker
_saved = (r.CFG.get("credit_review"), r.RUNS)
r.CFG["credit_review"] = _on["credit_review"]; r.RUNS = _runs; _clear()
r.set_where(9201, "remote"); r.set_where(9202, "remote")
_lock(9201, _os.getpid())
assert r.off_lane(9201) and not r.off_lane(9202) and r.remote_busy([9201, 9202]) == 1
_iss = [{"number": 9201, "labels": ["in-progress", "pack", "model:opus"]}, {"number": 9202, "labels": ["in-progress", "pack", "model:opus"]}]
assert r.busy_models(_iss) == {"opus": 1}, "the burn fit and the plan usage never count the credit review"
_free = [{"number": 9203, "labels": ["ready-for-agent", "pack"], "createdAt": "2026-01-01", "body": "## Acceptance\n- [ ] x"}]
assert [i["number"] for i in r.select(_iss + _free, 2, 1, 0, 0, None, {9201})] == [9203], "the freed slot starts the next worker at once"
assert r.select(_iss + _free, 2, 1, 0, 0, None, set()) == [], "without the credit review both lanes are plan lanes: no free slot"
(_runs / "credit_review.json").write_text(_j.dumps({"used_up_at": int(time.time())}))      # credit used up in the middle: back to plan lanes, nothing to do for the owner
assert not r.off_lane(9201) and r.remote_busy([9201, 9202]) == 2
_clear(); assert not r.off_lane(9201), "review done (lock gone): a plan lane again"
# the decision line and the one bottleneck line
_info = _CL.sample(r.CFG, _runs, _NOW); assert _info["state"] == "idle" and _info["busy_share"] == 0.0
_lock(9201, _os.getpid())
for k in range(25): _info = _CL.sample(r.CFG, _runs, _NOW + 60 * k)
assert _info["state"] == "reviewing" and _info["n"] == 9201 and _info["busy_share"] > 0.9 and _info["samples"] == 26
assert _CL.bottleneck(r.CFG, _info, 2) and not _CL.bottleneck(r.CFG, _info, 0), "bottleneck only while other runs are in flight (their reviews run on the plan)"
assert not _CL.bottleneck(r.CFG, {**_info, "samples": 5}, 2) and not _CL.bottleneck(r.CFG, {**_info, "busy_share": 0.5}, 2)
assert "ONE credit lane is the bottleneck" in _CL.line(_info, True) and "bottleneck" not in _CL.line(_info) and _CL.line({"state": "off"}) == ""
_g = r.credit_step({"lanes": 2, "stop": False, "why": "week 40%", "rule": "week pace"}, 2, _NOW + 3600)
assert _g["credit"]["state"] == "reviewing" and "credit lane reviewing #9201" in r.decision_line(_g, 2) and _g["lanes"] == 2, "the lane count is never changed here"
assert "credit lane" not in r.decision_line({"lanes": 2, "why": "w", "rule": "r"}, 1), "lane off or unknown: the line is as before"
# #1868 the governor reads the credit pace each pass: behind -> credit lanes up + ONE alert a day; on pace -> back down; plan lanes untouched
import datetime as _dt1868, credit_pace as _CP
_toldp = []; _old_to = r.tell_orchestrator; r.tell_orchestrator = _toldp.append; _oldd = r.DRY; r.DRY = False
_oldcfg = dict(r.CFG["credit_review"]); _oldtoday = _CP.date
class _FD(_dt1868.date):
    @classmethod
    def today(cls): return cls(2026, 12, 3)
_CP.date = _FD
r.CFG["credit_review"] = {**_oldcfg, "credit_grant_usd": 129.22, "credit_grant_date": "2026-12-03", "credit_lanes_max": 3}
_pf = _runs / "credit_pace.json"; _pf.unlink() if _pf.exists() else None
_g = r.credit_step({"lanes": 2, "stop": False, "why": "w", "rule": "r"}, 2, _NOW + 7200)
assert _g["credit_lanes"] == 2 and "behind" in _g["credit_pace"] and _g["lanes"] == 2 and len(_toldp) == 1, (_g, _toldp)
_g = r.credit_step({"lanes": 2, "stop": False, "why": "w", "rule": "r"}, 2, _NOW + 7260)
assert _g["credit_lanes"] == 3 and len(_toldp) == 1, "alert once a day"
_jobcalls = []; _oldtick = r.credit_jobs.tick; r.credit_jobs.tick = lambda *a, **k: _jobcalls.append(k)       # #1870: the pass offers the lane to the job queue only while behind
_g = r.credit_step({"lanes": 2, "stop": False, "why": "w", "rule": "r"}, 2, _NOW + 7270)
assert len(_jobcalls) == 1 and _jobcalls[0]["pace_status"] == "behind" and _jobcalls[0]["prs_waiting"] == 0, _jobcalls
with open(_runs / "credit_review_ledger.jsonl", "w", encoding="utf-8") as _lf: _lf.write(_j.dumps({"ts": int(_NOW + 7000), "status": "ok", "cost_usd": 4.97}) + "\n")
_g = r.credit_step({"lanes": 2, "stop": False, "why": "w", "rule": "r"}, 2, _NOW + 7300)
assert _g["credit_lanes"] == 2 and "on pace" in _g["credit_pace"], _g
assert len(_jobcalls) == 1, "on pace: no job offered"; r.credit_jobs.tick = _oldtick
r.tell_orchestrator = _old_to; r.DRY = _oldd; _CP.date = _oldtoday; r.CFG["credit_review"] = _oldcfg
r.CFG["credit_review"] = None; r.CFG.pop("credit_review"); r.RUNS = _saved[1]
if _saved[0] is not None: r.CFG["credit_review"] = _saved[0]
_os.environ.pop("OREN_API_KEY_FILE", None)
print("ok #1465 API credit review is no plan lane")

# #1491 night pause: old lane burn must not hold the night at 0; a stale night 0 stays 0; the hold has a name and a resume time
import calendar as _cal7
_n1491 = float(_cal7.timegm((2026, 11, 30, 23, 43, 0)))            # 01:43 Israel (UTC+2 in winter): inside the night window
def _hist1491(nidle):                                               # lanes noisy, meter rose whatever they did, then the lanes stop: flat meter, wlanes 0
    _wl = [[1, 18, 3, 12, 2, 9][i % 6] for i in range(24 - nidle)] + [0] * nidle
    _h = []; _w = 34.0
    for i in range(24):
        _h.append({"at": _n1491 - (24 - i) * 900, "week": _w, "pct": None, "reset": "R", "wlanes": _wl[i], "busy": 0}); _w += max(0.0, 0.65 - 0.02 * _wl[i]) if i < 24 - nidle else 0.0
    return _h
_lg = []; _old_log = r.log_line; r.log_line = _lg.append
_f0 = r.burn_fit(_hist1491(0), _n1491)                                # control: still busy in the whole window: the floor branch counts all the burn as base burn
_f4 = r.burn_fit(_hist1491(4), _n1491)                                # lanes stopped 45+ min ago: only the idle passes tell the base burn
r.log_line = _old_log
assert _f0["b_meas"] == 0.0 and _f0["b0"] > 1.0, _f0
assert _f4["b0"] == r.GOV["b0"] and not _f4["fit"], _f4              # idle passes show no burn: the prior base burn, not the old lane burn
_u1491 = {"at": _iso(_n1491 - 60), "five_h_pct": None, "week_pct": 37, "week_reset": _iso(_n1491 + 110 * 3600)}
_g1491 = r.governor(_u1491, _hist1491(4), _n1491, {"stale_s": 900}, busy=0, ready=5, prev=0)
assert _g1491["need"] > 0 and _g1491["n_lo"] == 1 and _g1491["lanes"] >= 1, _g1491          # meter flat with plenty left: the night floor is not 0
# a stale governor.json whose last value was a night 0 is still 0 at night (passes, alarm and the pass agree); by day or after 12 h it is the floor
_gj = {"lanes": 0, "stop": False, "rule": "night floor 0 (over the week budget)", "at": _n1491 - 3600, "week_pct": 37}
assert r.night_zero_held(_gj, _n1491) and not r.night_zero_held({**_gj, "lanes": 2}, _n1491) and not r.night_zero_held({**_gj, "rule": "week pace"}, _n1491)
assert not r.night_zero_held(_gj, _n1491 + 8 * 3600) and not r.night_zero_held({**_gj, "at": _n1491 - 13 * 3600}, _n1491) and not r.night_zero_held({**_gj, "stop": True}, _n1491)
_rt = r.time.time; _rr = r.RUNS
r.time.time = lambda: _n1491
try:
    (r.RUNS).mkdir(exist_ok=True); (r.RUNS / "governor.json").write_text(_json.dumps(_gj))
    assert r.total_lanes() == r.LOCAL_LANES                         # alarm text '(N lanes)': not the floor 1
    assert r.governor_now(_n1491)["lanes"] == r.GOV["floor"]        # the lane gate does NOT keep a stale night 0 (no pass would ever recompute it)
    (r.RUNS / "governor.json").write_text(_json.dumps({**_gj, "rule": "week pace", "lanes": 1}))
    assert r.total_lanes() == r.LOCAL_LANES + r.GOV["floor"] and r.governor_now(_n1491)["lanes"] == r.GOV["floor"]   # any other stale value: unchanged
    # the watchdog refreshes a stale governor.json itself: stale night 0, then the meter is flat with 45+ min idle -> lanes >= 1 before 07:00
    _dry1491 = r.DRY; r.DRY = False
    try:
        (r.RUNS / "governor.json").write_text(_json.dumps(_gj))
        (r.RUNS / "usage.json").write_text(_json.dumps(_u1491))
        (r.RUNS / "usage_hist.jsonl").write_text("".join(_json.dumps(h) + "\n" for h in _hist1491(4)))
        (r.RUNS / "stats.jsonl").write_text("")
        _iss1491 = [{"number": 900 + k, "labels": ["ready-for-agent", "P1"]} for k in range(5)]
        assert r.governor_now(_n1491 - 3000)["lanes"] == 0                                    # still fresh then: the night 0 holds
        _gr = W.refresh_governor(_iss1491, _n1491)
        _gf = _json.loads((r.RUNS / "governor.json").read_text())
        assert _gr and _gr["lanes"] >= 1 and _gf["at"] == _n1491 and r.governor_now(_n1491)["lanes"] >= 1, (_gr, _gf)
        assert W.refresh_governor(_iss1491, _n1491 + 60) is None                               # fresh: no second recompute
        assert W.gov_stale({}, _n1491) and W.gov_stale(_gj, _n1491) and not W.gov_stale(_gf, _n1491 + 60)
    finally:
        r.DRY = _dry1491
        for _f in ("usage.json", "usage_hist.jsonl", "stats.jsonl"): (r.RUNS / _f).unlink(missing_ok=True)
finally:
    r.time.time = _rt; (r.RUNS / "governor.json").unlink()
# gov_hold: the real rule and the expected resume time (07:00 Israel) for the alarm
_h1491 = r.gov_hold(_gj, _n1491)
assert _h1491 == {"rule": "night floor 0 (over the week budget)", "resume": "07:00"}, _h1491
assert r.gov_hold({"lanes": 3, "rule": "week pace", "at": _n1491}, _n1491) is None and r.gov_hold(None, _n1491) is None
_st1491 = {"lanes": 0, "stop": True, "rule": "5h stop", "reset": _n1491 + 3600, "at": _n1491}       # usage stop: resume = the 5h reset (02:43 Israel)
assert r.gov_hold(_st1491, _n1491) == {"rule": "5h stop", "resume": "02:43"}, r.gov_hold(_st1491, _n1491)
assert r.gov_hold(_st1491, _n1491 + 7200) == {"rule": "5h stop", "resume": ""}                     # the reset is over: no stop time, only the rule
print("ok #1491 night pause")

# #1516: pace brake held / alarm hold text
_n16 = 1800000000
_pg = {"lanes": 0, "stop": False, "rule": "pace brake", "pace_brake": True, "pace": {"brake_until": _n16 + 1800}, "at": _n16}
assert r.pace_brake_held(_pg, _n16) and not r.pace_brake_held(_pg, _n16 + 1801) and not r.pace_brake_held({**_pg, "lanes": 1}, _n16) and not r.pace_brake_held({**_pg, "stop": True}, _n16)
_h16 = r.gov_hold(_pg, _n16); assert _h16["rule"] == "pace brake" and _h16["resume"] == __import__("israel_time").fmt(_n16 + 1800)[-5:], _h16
print("ok #1516 pace brake hold")

# #1516 review RED 1: a week stop's alarm resume is the WEEKLY reset (date + time), never the 5h reset (nor '' once the 5h reset is over)
_it16 = __import__("israel_time")
_ws16 = {"lanes": 0, "stop": True, "hard": True, "rule": "week stop", "week_pct": 97, "reset": _n16 + 7200, "week_reset": _n16 + 3 * 86400, "at": _n16}
_wh16 = r.gov_hold(_ws16, _n16)
assert _wh16 == {"rule": "week stop", "resume": _it16.fmt(_n16 + 3 * 86400)[5:]} and _wh16["resume"] != _it16.fmt(_n16 + 7200)[-5:], _wh16
assert r.gov_hold(_ws16, _n16 + 3 * 3600)["resume"] == _it16.fmt(_n16 + 3 * 86400)[5:]          # after the 5h reset: still the weekly reset
assert r.gov_hold({**_ws16, "hard": False}, _n16)["resume"] == _it16.fmt(_n16 + 3 * 86400)[5:]   # week_pct >= week_stop alone counts too
assert r.gov_hold({**_ws16, "hard": False, "week_pct": 40, "rule": "5h stop"}, _n16) == {"rule": "5h stop", "resume": _it16.fmt(_n16 + 7200)[-5:]}   # plain 5h stop: the 5h reset
print("ok #1516 week stop resume")

# #1516 review RED 2: a brake file written just before brake_until is stale once brake_until passed (no 15 more minutes at 0): recompute -> 1 lane
_bu16 = _n1491 + 30
_bg16 = {"lanes": 0, "stop": False, "rule": "pace brake", "pace_brake": True, "pace": {"level": "far", "brake_until": _bu16}, "at": _bu16 - 60, "week_pct": 37}
assert not W.gov_stale(_bg16, _bu16 - 1) and W.gov_stale(_bg16, _bu16 + 1) and not W.gov_stale({**_bg16, "pace_brake": False}, _bu16 + 1)
_rt16, _dry16 = r.time.time, r.DRY
r.time.time = lambda: _bu16 + 1; r.DRY = False
try:
    r.RUNS.mkdir(exist_ok=True)
    (r.RUNS / "governor.json").write_text(_json.dumps(_bg16))
    assert r.governor_now(_bu16 - 1)["lanes"] == 0 and r.governor_now(_bu16 + 1)["lanes"] == r.GOV["floor"]   # governor_now drops the passed brake too
    (r.RUNS / "usage.json").write_text(_json.dumps(_u1491))
    (r.RUNS / "usage_hist.jsonl").write_text("".join(_json.dumps(h) + "\n" for h in _hist1491(4)))
    (r.RUNS / "stats.jsonl").write_text("")
    (r.RUNS / "pace.json").write_text(_json.dumps({"level": "far", "at": _bu16 - 30, "diff": 9.0, "far": 7.0, "target": 28.0, "brake_since": _bu16 - 3600, "brake_until": _bu16}))
    _gr16 = W.refresh_governor([{"number": 950 + k, "labels": ["ready-for-agent", "P1"]} for k in range(5)], _bu16 + 1)
    assert _gr16 and _gr16["lanes"] == 1 and not _gr16.get("pace_brake"), _gr16
    assert r.governor_now(_bu16 + 2)["lanes"] == 1
finally:
    r.time.time = _rt16; r.DRY = _dry16
    for _f in ("usage.json", "usage_hist.jsonl", "stats.jsonl", "pace.json", "governor.json"): (r.RUNS / _f).unlink(missing_ok=True)
print("ok #1516 passed brake is stale")

# #1378: INFRA reads a game-tree file only through game_tree_file(): the checkout it is in, else `game_checkout`; never a missing folder
import tempfile as _tf1378
_t1378 = Path(_tf1378.mkdtemp(prefix="gt1378-"))
(_t1378 / "oren2/ci").mkdir(parents=True); (_t1378 / "oren2/ci/deploy_ci.py").write_text("print('x')\n")
_sv1378 = (r.ROOT, dict(r.CFG))
try:
    r.ROOT = _t1378 / "nogame"; r.CFG = {k: v for k, v in r.CFG.items() if k != "game_checkout"}
    assert r.game_tree_file("oren2/ci/deploy_ci.py") is None
    _ok, _line = r.live_proof(); assert _ok is None and not _line.startswith("LIVE:") and "game_checkout" in _line, (_ok, _line)   # no game tree anywhere: could not run, no crash
    r.CFG["game_checkout"] = str(_t1378); assert r.game_tree_file("oren2/ci/deploy_ci.py") == _t1378 / "oren2/ci/deploy_ci.py"
    r.ROOT = _t1378; r.CFG = {k: v for k, v in r.CFG.items() if k != "game_checkout"}; assert r.game_tree_file("oren2/ci/deploy_ci.py") == _t1378 / "oren2/ci/deploy_ci.py"   # game-tree-ok (#1378): fixture folder
finally:
    r.ROOT, r.CFG = _sv1378
print("ok #1378 game_tree_file: own checkout, else game_checkout, else a one-line 'could not run'")

# #1475: a flaky check seen in the PR is FIX unless fixed in the PR, or an issue exists AND the check then passed 3 of 3 runs; FLOW.md says it too
for _p in (r.review_prompt(7, 9), r.remote_review_prompt(7, 9), r.api_review_prompt(7, 9)):
    assert "flaky" in _p and "3 of 3" in _p and "VERDICT: FIX" in _p, _p[-900:]
_flow = (__import__("pathlib").Path(__file__).resolve().parents[2] / "FLOW.md").read_text(encoding="utf-8")
assert "flaky" in _flow.split("## If you are a REVIEWER", 1)[1].split("\n## ", 1)[0] and "3 of 3" in _flow
print("ok #1475 flaky check is FIX")

# --- batch #983: #910 canary slot, #903 core limit rule, #864 fixed lanes without a usage reading ---
# #910: canary_slot reserves one lane for the canary, outside express and outside the lane count; it never waits behind express
_cn = lambda n: I(n, [R, "canary", "express", "P3", "pack"])
_cr = lambda n: I(n, ["in-progress", "canary", "express", "pack"])      # a running canary
_px = lambda n: I(n, ["in-progress", "express", "P0", "pack"])          # a running break-glass express issue
_busy_norm = [I(20, ["in-progress", "pack"]), I(21, ["in-progress", "pack"])]
_all_busy = _busy_norm + [_px(22)]
assert nums(r.select([_cn(1)], 2, 5, 1, glass=["P0"], canary_slot=1)) == [1]
assert nums(r.select([_cn(1)], 2, 5, 1, glass=["P0"])) == [1], "no slot: the canary uses the express lane while it is free"
assert nums(r.select(_all_busy + [_cn(1)], 2, 5, 1, glass=["P0"])) == [], "no slot: the canary waits behind express (the #910 bug)"
assert nums(r.select(_all_busy + [_cn(1)], 2, 5, 1, glass=["P0"], canary_slot=1)) == [1], "canary_slot: starts while normal and express lanes are all busy"
assert nums(r.select(_busy_norm + [_cr(30), I(5, [R, "pack"])], 3, 5, 1, glass=["P0"], canary_slot=1)) == [5], "a running canary holds no normal lane"
assert nums(r.select(_busy_norm + [_cr(30), I(5, [R, "pack"]), I(6, [R, "express", "P0", "pack"])], 3, 5, 1, glass=["P0"], canary_slot=1)) == [6, 5], "express lane and a normal slot stay free for others"
assert nums(r.select([_cr(30), _cn(1)], 2, 5, 1, glass=["P0"], canary_slot=1)) == [], "one canary slot: a second canary never starts beside the running one"
assert nums(r.select([_cr(30), I(6, [R, "express", "P0", "pack"])], 2, 5, 1, glass=["P0"], canary_slot=1)) == [6], "a running canary leaves the express lane free for P0"
# pass_choice shares the rule: the canary starts although every lane is busy; the governor's busy count leaves it out
_old_cs = r.CANARY_SLOT
try:
    r.CANARY_SLOT = 1
    _pc = r.pass_choice(_busy_norm + [_cn(1)], 0, 2, {"lanes": 2, "stop": False}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False)
    assert [c["number"] for c, _ in _pc] == [1], _pc
    # review of PR #1843: a normal lane is still free -> the canary (own slot) AND the normal issue both start; the canary takes no normal lane
    _pc = r.pass_choice(_busy_norm + [_cn(1), {**I(5, [R, "pack"]), "body": "## Acceptance\n- [ ] a\n"}], 0, 3, {"lanes": 3, "stop": False}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False)
    assert sorted(c["number"] for c, _ in _pc) == [1, 5], _pc
    _pc = r.pass_choice(_busy_norm + [_cn(1)] + [{**I(k, [R, "pack"]), "body": "## Acceptance\n- [ ] a\n"} for k in (5, 6)], 0, 3, {"lanes": 3, "stop": False}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False)
    assert sorted(c["number"] for c, _ in _pc) == [1, 5], ("one free normal lane: one normal issue + the canary", _pc)
    assert r.pass_choice(_busy_norm + [_cn(1)], 0, 2, {"lanes": 2, "stop": True, "pct": 50}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False) == [], "the canary never starts on a stop"
    # #3062: a canary run that holds no lane (past review PASS / finished) does not fill the canary slot: a ready canary still starts
    _pc = r.pass_choice([_cr(30), _cn(1)], 0, 2, {"lanes": 2, "stop": False}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: n == 30)
    assert [c["number"] for c, _ in _pc] == [1], _pc
    assert r.canary_slot_text(_busy_norm + [_cr(30)]) == "canary slot 1/1 busy" and r.canary_slot_text(_busy_norm) == "canary slot 0/1 free"
    assert [i["number"] for i in r.lane_issues(_busy_norm + [_cr(30)])] == [20, 21]
    r.CANARY_SLOT = 0
    assert r.canary_slot_text(_busy_norm) == "" and len(r.lane_issues(_busy_norm + [_cr(30)])) == 3
finally: r.CANARY_SLOT = _old_cs
assert r.CFG.get("canary_slot") == 1, "config canary_slot = 1"
print("ok #910 canary slot")

# #903: core limit rule (pure): free lanes + a core issue waiting 30+ min + conflict rate <= limit -> +1; rate above -> -1; once an hour; max_core overrides
import core_limit as CL, pathlib as _pl
_cg = {"min": 3, "max": 8, "wait_s": 1800, "rate": 1.0, "step_s": 3600}
_hr = 3600
_s = lambda cur, **k: CL.step(cur, **{"last_at": None, "now": 100 * _hr, "free": 2, "wait_age": 2400, "conflicts": 1, "merged": 4, "g": _cg, **k})
assert _s(5) == (6, "raised: lanes free, core issues wait 40 min, 0.25 conflict rounds per merged core PR (limit 1.0)"), _s(5)
assert _s(5, conflicts=9, merged=3) == (4, "lowered: 3.00 conflict rounds per merged core PR, above 1.0")
assert _s(5, free=0) == (5, None), "hold: no free lane"
assert _s(5, wait_age=600) == (5, None), "hold: nobody waited 30 min"
assert _s(5, wait_age=None) == (5, None), "hold: no core issue waits"
assert _s(5, conflicts=9, merged=3, free=0, wait_age=None)[0] == 4, "lowering needs no free lane and no waiting issue"
assert _s(8) == (8, None) and _s(3, conflicts=9, merged=1) == (3, None), "bounds min / max"
assert _s(5, last_at=100 * _hr - 1800) == (5, None) and _s(5, conflicts=9, merged=1, last_at=100 * _hr - 1800) == (5, None), "once per hour, up and down"
assert _s(5, last_at=100 * _hr - 3601)[0] == 6, "an hour later it may step again"
assert _s(5, conflicts=2, merged=0)[0] == 4, "conflicts and no merged core PR at all: the rate is above the limit"
assert _s(5, conflicts=0, merged=0)[0] == 6, "no conflicts, nothing merged: no rate problem"
assert _s(12)[0] == 8 and _s(1, free=0)[0] == 3, "an out-of-range value is first pulled into the bounds"
_c2 = {"max_core_min": 3, "max_core_max": 8, "core_conflict_rate": 1.0}
assert CL.limit({**_c2, "max_core": 6}, {"limit": 4}) == (6, "owner override (max_core 6)"), "override wins"
assert CL.limit(_c2, {"limit": 4})[0] == 4 and CL.limit(_c2, None)[0] == 8 and CL.limit(_c2, {"limit": 99})[0] == 8, "state; no state = today's ceiling 8"
with tempfile.TemporaryDirectory() as _d:
    _p = _pl.Path(_d) / "core_limit.json"
    _res = CL.apply(_c2, _p, now=100 * _hr, free=2, wait_age=2400, conflicts=9, merged=3)
    assert _res["limit"] == 7 and _res["at"] == 100 * _hr and "above" in _res["reason"], _res          # first run starts at the ceiling 8 and lowers
    assert CL.apply(_c2, _p, now=100 * _hr + 60, free=2, wait_age=2400, conflicts=9, merged=3)["limit"] == 7, "same hour: held"
    assert CL.text(_c2, _p).startswith("core limit 7 (rule: lowered")
    assert CL.text({"max_core": 5}, _p) == "core limit 5 (owner override)"
    _before = _p.read_text(); CL.apply({"max_core": 5}, _p, now=300 * _hr, free=2, wait_age=2400, conflicts=0, merged=1); assert _p.read_text() == _before, "override: the rule writes nothing"
_ev = [{"ts": 99000, "lane": "core", "event": "resolve"}, {"ts": 99100, "lane": "core", "event": "resolve"}, {"ts": 99200, "lane": "pack", "event": "resolve"},
       {"ts": 99300, "lane": "core", "event": "merged"}, {"ts": 99400, "lane": "pack", "event": "merged"}, {"ts": 1000, "lane": "core", "event": "merged"}]
assert CL.counts(_ev, 100000, 86400) == (0, 1), "a resolve without a merge-conflict cause is no conflict round"
_ev = [{**e, "cause": "conflict"} if e["event"] == "resolve" else e for e in _ev]
assert CL.counts(_ev, 100000, 86400) == (2, 1), "conflict rounds and merged core PRs of the last 24 h, core lane only"
_ev2 = _ev + [{"ts": 99500, "lane": "core", "event": "resolve", "cause": "ci"}, {"ts": 99600, "lane": "core", "event": "resolve", "cause": "push"},
              {"ts": 99700, "issue": 77, "lane": "", "event": "resolve", "by": "watchdog"}, {"ts": 99800, "issue": 78, "lane": "", "event": "resolve", "by": "watchdog"}]
assert CL.counts(_ev2, 100000, 86400, core={77}) == (3, 1), "CI-red / push rounds do not count; the watchdog's rounds (lane '') count for core issues"
assert CL.wait_since(None, [5], 100) == 100 and CL.wait_since(50, [5], 100) == 50 and CL.wait_since(50, [], 100) is None
assert CL.notice(8, 7, "lowered: x") == "Owner notice (#903, decided by rule): core limit 8 -> 7 (lowered: x); override = set max_core in config.toml"
# core_waiting: only core issues held by the limit (not blocked ones, not Acceptance-less ones)
_acc = "## Acceptance\n- [ ] a\n"
_ci = lambda n, lb, body=_acc: {**I(n, lb), "body": body}
_cw_iss = [_ci(1, ["in-progress", "core"]), _ci(2, [R, "core"]), _ci(3, [R, "core"], _acc + "Blocked by: #1"), _ci(4, [R, "core"], "no list"), _ci(5, [R, "pack"])]
_old_cln = r.core_limit_now
try:
    r.core_limit_now = lambda: 1
    assert r.core_waiting(_cw_iss, {"lanes": 9, "stop": False}) == [2], r.core_waiting(_cw_iss, {"lanes": 9, "stop": False})
    r.core_limit_now = lambda: 5
    assert r.core_waiting(_cw_iss, {"lanes": 9, "stop": False}) == []
finally: r.core_limit_now = _old_cln
# core_limit_pass: a rule step sends exactly ONE silent owner notice; a hold sends none
_notes, _old_dry, _old_cn = [], r.DRY, r.CORE_NOTICE
try:
    r.DRY = False; r.CORE_NOTICE = _notes.append
    r.CORE_LIMIT_FILE.unlink(missing_ok=True); (r.RUNS / "core_wait.json").unlink(missing_ok=True)
    r.RUNS.mkdir(exist_ok=True)
    _t = 200 * _hr
    (r.RUNS / "stats.jsonl").write_text("".join(json.dumps({"ts": _t - 60 * k, "issue": 1, "lane": "core", "event": "resolve", "cause": "conflict"}) + "\n" for k in range(3)), encoding="utf-8")
    r.core_limit_pass(_cw_iss, {"lanes": 3, "stop": False}, now=_t)
    assert len(_notes) == 1 and _notes[0].startswith("Owner notice (#903, decided by rule): core limit 8 -> 7 (lowered: 3 conflict rounds"), _notes
    r.core_limit_pass(_cw_iss, {"lanes": 3, "stop": False}, now=_t + 60)
    assert len(_notes) == 1, "a hold (same hour) sends no notice"
    (r.RUNS / "stats.jsonl").write_text("", encoding="utf-8")
    r.core_limit_pass(_cw_iss, {"lanes": 3, "stop": False}, now=_t + 2 * _hr)
    assert len(_notes) == 1, "a hold (nothing waits, no conflicts) sends no notice"
    (r.RUNS / "stats.jsonl").unlink()
    r.core_limit_pass(_cw_iss, {"lanes": 3, "stop": False}, now=_t + 3 * _hr)
    assert len(_notes) == 1, "no stats file: no step, no crash"
finally:
    r.DRY, r.CORE_NOTICE = _old_dry, _old_cn
    r.CORE_LIMIT_FILE.unlink(missing_ok=True); (r.RUNS / "core_wait.json").unlink(missing_ok=True)
assert r.CFG.get("max_core") is None and r.CFG["max_core_min"] == 3 and r.CFG["max_core_max"] == 8, "config: bounds set, the override max_core not set"
assert r.core_limit_now() == r.MAX_CORE == 8, "no state file yet: the old ceiling, no change at deploy"
print("ok #903 core limit rule")

# #1824: every push a worker prompt asks for runs the name guard first (a name in a pushed commit never reaches GitHub)
_pp = [r.ci_fix_prompt(7, ["x"]), r.resolve_prompt(7, []), r.remote_fix_prompt(7, "RED fix"), r.remote_prompt(7, "T", "B") if hasattr(r, "remote_prompt") else ""]
_pp = [p for p in _pp if p]
assert len(_pp) >= 3 and all("git push" in p for p in _pp)
for _p in _pp:
    assert _p.count("git push") == _p.count(r.GIT_PUSH), "every `git push` in a prompt goes through the guard: " + _p[:80]
assert "tools/name_guard.py" in r.GIT_PUSH and r.GIT_PUSH.endswith("&& git push") and f"{r.REMOTE}/{r.BRANCH}..HEAD" in r.GIT_PUSH
_src = open(r.__file__, encoding="utf-8").read()
assert not re.search(r"`git push", _src), "a worker prompt with a bare `git push`: use {GIT_PUSH}"
print("ok #1824 push prompts run the name guard")
# #2105: a closed owner gate is a wait, not a STUCK; a real merge failure still is
assert r.gate_closed_wait("merge step failed: owner gate CLOSED")
assert r.gate_closed_wait(r.integrate_failure(7, "PR #5: the owner gate of #9 is CLOSED (`owner_q.py gate #9`: no owner_q answer yet)"))
assert not r.gate_closed_wait("merge step failed: no open PR for issue #12") and not r.gate_closed_wait("merge step failed: cannot read the owner gate of #3")
assert not r.gate_closed_wait("CI red: tests") and not r.gate_closed_wait("")
assert r.gate_wait_first(990210, "abc") and not r.gate_wait_first(990210, "abc") and r.gate_wait_first(990210, "def") and not r.gate_wait_first(990210, "def")
_pl = _src.split("except Blocked as e:", 1)[1].split("except Exception as e:", 1)[0]
assert _pl.index("gate_closed_wait") < _pl.index("block(n, why_, log)")   # the wait check comes before block() (STUCK relay)
print("ok gate-closed wait (#2105)")

# #2185: every pass step that reads GitHub is skipped (not a crash) when the read is refused; a ready issue that needs no read still starts
import json as _j, remote as _rm
_names = ("gh", "DRY", "resume_lookup", "migrate_human", "write_queue", "ask_acceptance", "governor_pass", "core_limit_pass", "ensure_labels", "set_labels", "process",
          "notify_pass", "dedupe_open_prs", "drop_over", "pass_now", "gate", "lanes_now", "tell_orchestrator", "spawn_lanes", "remote_busy", "ready_count", "start_chosen")
_sv = {k: getattr(r, k) for k in _names if hasattr(r, k)}
REF = _rm.ReadRefused("GitHub read refused: GitHub budget guard: under 40% left (app:graphql-answer), runner reads at most every 15 s, retry in 9 s")
def _refuse(*a, **k): raise REF
def _pass2185(step):
    started = []
    iss = [{"number": 7001, "labels": ["blocked", "needs-orchestrator"], "title": "a", "body": "## Acceptance\n- x", "createdAt": "1", "updatedAt": "2026-12-05T00:00:00Z", "author": {"login": "igalgerman"}},
           {"number": 7002, "labels": ["ready-for-agent", "pack"], "title": "b", "body": "## Acceptance\n- x", "createdAt": "2", "updatedAt": "2026-12-05T00:00:00Z", "author": {"login": "igalgerman"}}]
    r.DRY = False
    r.gh = lambda *a, **k: (0, _j.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in iss])) if a[:2] == ("issue", "list") else (0, "{}")
    r.set_labels = lambda *a, **k: None; r.ensure_labels = lambda: None; r.write_queue = lambda i: None; r.migrate_human = lambda: []
    r.governor_pass = lambda *a, **k: {"lanes": 2, "stop": False, "why": "ok"}; r.core_limit_pass = lambda *a, **k: None
    r.remote_busy = lambda b: 0; r.notify_pass = lambda *a, **k: None; r.tell_orchestrator = lambda t: None; r.spawn_lanes = lambda: (0, "")
    r.gate = lambda i: (i, []); r.drop_over = lambda c, state=None: c; r.dedupe_open_prs = lambda: []
    r.pass_now = lambda issues, gv=None, refuse=None, **k: [(i, "remote") for i in issues if "ready-for-agent" in i["labels"] and not (refuse and refuse(i["number"]))]
    r.resume_lookup = _refuse if step == "resume" else (lambda n: None)
    if step == "start-checks": r.pass_now = lambda issues, gv=None, refuse=None, **k: [(i, "remote") for i in issues if "ready-for-agent" in i["labels"] and not refuse(i["number"])]
    if step == "start-checks": r.held_refuse = lambda *a, **k: (lambda n: False); r.refuse_logged = _refuse
    if step == "open-pr": r.open_pr_resumes = lambda c, lookup, gate=None: [x for x in c if x["number"] != 7002] or _refuse()
    r.start_chosen = lambda chosen, wmap, **k: [(c["number"], started.append(c["number"]) or "started") for c in chosen]
    r.USE_HERDR, r.TERM = True, "t"
    return started
_save2185 = {k: getattr(r, k) for k in ("held_refuse", "refuse_logged", "open_pr_resumes", "hold_fresh", "fresh_probe", "USE_HERDR", "TERM", "resume_lookup")}
try:
    for step in ("resume", "start-checks"):
        _n = len(_lines()) if _logf.exists() else 0
        started = _pass2185(step)
        r.set_resume(7002, "review", "", "sha")                  # 7002 holds a stored resume step: it needs no GitHub read to start
        if step == "start-checks": r._resume_file(7002, "resume").unlink(missing_ok=True)
        if step == "start-checks": started_expected = []        # the start check read is refused: that issue waits, the pass still returns 0
        else: started_expected = [7002]                          # the resume step is skipped, the ready issue that needs no read starts
        assert r.run_pass() == 0, step
        assert started == started_expected, (step, started)
        txt = _logf.read_text(encoding="utf-8")
        assert f"pass step {step} skipped: GitHub read refused, retry in 9 s" in txt, (step, txt[-400:])
        assert txt.count(f"pass step {step} skipped") == 1, "one line per skipped step"
    # a pass that starts nothing says why, in its one pass line
    assert "starts nothing: GH-REFUSED: step start-checks skipped (GitHub read refused)" in _logf.read_text(encoding="utf-8")
finally:
    for k, v in {**_sv, **_save2185}.items(): setattr(r, k, v)
print("ok #2185 refused read skips the step, the pass returns 0")
# #2185: read_ok_each (open-pr, fresh-work steps): the refused issue waits, the others go on; one log line per step
r.SKIPPED.clear()
_got = r.read_ok_each("fresh-work", [{"number": 1}, {"number": 2}, {"number": 3}], lambda cs: _refuse() if cs[0]["number"] == 2 else cs)
assert [c["number"] for c in _got] == [1, 3] and r.SKIPPED == ["fresh-work"]
r.SKIPPED.clear()
print("ok #2185 read_ok_each")
# #2591: a TypeError-like mismatch at start: one full reload + retry next pass, the second time blocked
_saved = {k: getattr(r, k) for k in ("gh", "run", "set_labels", "stat", "remove_worktree", "close_windows", "block", "set_where", "fresh_remote")}
_did = []
r.gh = lambda *a, **k: (0, ""); r.run = _run_answers; r.stat = lambda *a, **k: None; r.set_where = lambda *a: None
r.set_labels = lambda *a, **k: None; r.remove_worktree = lambda *a, **k: None; r.close_windows = lambda n: None
r.block = lambda *a, **k: _did.append("block")
r.fresh_remote = lambda force=False: _did.append(("reload", force))
def _boom(*a, **k): raise TypeError("apply() got an unexpected keyword argument 'cfg'")
_s_start = r.remote.start; r.remote.start = _boom; r._MISMATCH_RETRIED.discard(2591)
try:
    _r1 = r.process_locked({"number": 2591, "labels": ["pack"]}, "remote")
    _r2 = r.process_locked({"number": 2591, "labels": ["pack"]}, "remote")
finally:
    for k, v in _saved.items(): setattr(r, k, v)
    r.remote.start = _s_start; r._MISMATCH_RETRIED.discard(2591)
    import shutil as _sh2; _sh2.rmtree(r.RUNS / "2591", ignore_errors=True)   # its run.log names the repo: test_repos scans tools/runner
assert _r1.startswith("RETRY") and ("reload", True) in _did and _r2.startswith("BLOCKED") and _did.count("block") == 1, (_r1, _r2, _did)
print("ok #2591 mismatch: one full reload + retry, then blocked")

# #2943: review PASS on A, main merged into the PR twice (B, then the runner's C), then merge: the review carries, merged (not 'gh pr merge failed')
def _t2943(with_review, moved="main"):
    import review_log, tempfile, pathlib
    runs = pathlib.Path(tempfile.mkdtemp()); A, B, C = "a" * 40, "b" * 40, "c" * 40
    if with_review: review_log.record(77, A, "opus", "medium", "review", "pass", runs=runs)
    head = {"v": B}; st = {"merged": False}
    def g(*a, **k):
        if a[:2] == ("pr", "view") and "headRefOid" in a: return 0, '{"headRefOid":"%s"}' % head["v"]
        if a[:2] == ("pr", "view"): return 0, '{"state":"%s","mergeable":"MERGEABLE"}' % ("MERGED" if st["merged"] else "OPEN")
        if a[:2] == ("pr", "checks"): return 0, '[{"name":"tests","bucket":"pass"}]'
        if a[:2] == ("pr", "merge") and "--auto" not in a: st["merged"] = True; return 0, ""
        return 1, "no"
    def mech(pr, br, log=None):
        head["v"] = C; review_log.carry(pr, B, C, runs); return 0, "", C           # like the real one: carries from the head it saw
    def block(pr, log=None, repo=None, sha=""):
        return "" if review_log.opus_pass(pr, sha, runs) else r.MODEL_GATE_REFUSAL + ": the Opus approver must approve it first (#2644)"
    def wait(pr, sha, log=None, update=None):
        if not review_log.opus_pass(pr, sha, runs): raise r.MergeOkWaiting("approver asked", pr=pr, sha=sha, model=True)
    names = ["gh", "run", "mech_update", "merge_block", "merge_ok_wait", "head_moved", "RUNS"]
    saved = {k: getattr(r, k) for k in names}; sp, ss = r.remote.pr_where, r.time.sleep
    r.gh, r.run, r.mech_update, r.merge_block, r.merge_ok_wait, r.head_moved, r.RUNS = g, (lambda *a, **k: (0, "")), mech, block, wait, (lambda *a: moved), runs
    r.remote.pr_where, r.time.sleep = (lambda n, run=None, state="open", repo=None: (77, "lane/77", r.REPO)), (lambda s: None)
    try: return r.ci_integrate(77, "wt", None, None, A)
    except r.MergeOkWaiting as e: return "WAIT", str(e)
    finally:
        for k, v in saved.items(): setattr(r, k, v)
        r.remote.pr_where, r.time.sleep = sp, ss
_t = _t2943(True); assert _t[0] == 0, _t
_t = _t2943(False); assert _t[0] == "WAIT", _t                                       # no review at all: the approver is started, never 'gh pr merge failed'
_t = _t2943(True, "code"); assert _t[0] == "WAIT", _t                                 # review on A, a worker code commit B, mech merge C: never merged without a review of the code
print("ok #2943 review carries over two main merges; a gate refusal starts the approver")

# #4197: a parent window id that no longer exists is dropped (the live orchestrator replaces it) and the worker still starts; notes still reach the orchestrator
_saved = {k: getattr(r, k) for k in ("hc_json", "USE_HERDR", "NOTIFY")}
try:
    r.USE_HERDR = True
    _wins = {"t15b3": {}, "orchestrator": {"state": "live", "parent": ""}, "t-live": {"state": "live"}}
    r.hc_json = lambda *a, **k: _wins.get(a[1], {}) if a[:1] == ("get",) else {}
    r.NOTIFY = "t15b3"                                                     # dead parent handed down by a notify-off pass
    assert r.my_parent() == "orchestrator", r.my_parent()                  # replaced by the live orchestrator
    assert r.parent_args() == ["--parent", "orchestrator"]
    assert "t15b3" not in r.worker_run_cmd("issue-1", "/x", 1, "worker")   # the worker window starts without the dead id
    r.NOTIFY = "t-live"; assert r.my_parent() == "t-live"                  # a live parent is kept
    r.NOTIFY = "t15b3"; _wins["orchestrator"] = {}                          # nothing live: no parent at all, never the dead id
    assert r.my_parent() == "" and r.parent_args() == []
    assert "t15b3" not in r.run_cmd("run-1", ["1"], r.my_parent())
finally:
    for k, v in _saved.items(): setattr(r, k, v)
print("ok #4197 dead parent window dropped")

# #4267: a refused GitHub read is unknown, never 'no PR' and never a traceback (merged_proof, resolve_pr, the Ended handler's merged check)
import remote as _rm4267
_sv4267 = (_rm4267.pr_where, r.log_line)
def _refuse4267(*a, **k): raise _rm4267.ReadRefused("GitHub read refused: x")
_rm4267.pr_where = _refuse4267; r.log_line = lambda *a, **k: None
try:
    assert r.merged_proof(4267) == "", "a refused read costs only the proof line"
    assert r.resolve_pr(4267, 1).startswith("STUCK GitHub read refused"), r.resolve_pr(4267, 1)
    assert r.find_pr_merged(4267) is False, "a refused merged check is unknown: no escape"
    assert r.is_transient(_rm4267.ReadRefused("x")) is True
    # ci_integrate: 3 refused reads become GateUnreadable (a transient retry, no blocked label)
    try: r.ci_integrate(4267, None, None); raise AssertionError("ci_integrate must raise GateUnreadable")
    except r.GateUnreadable as e: assert r.is_transient(e)
finally:
    _rm4267.pr_where, r.log_line = _sv4267
print("ok #4267 refused reads")

# #5455: a task whose PR is merged and whose `Due:` time is still ahead only waits for a dated live check: no new worker on any start path
import remote as _rm5455, ready_hold as _rh5455
_sv5455 = (_rm5455.pr_for, r.gh, r.log_line, r.set_labels, r.process_one, r.note_guard_refusal, r.RUNS)
_open5455, _merged5455, _events5455, _log5455, _lab5455, _ran5455, _ref5455 = {}, {}, {}, [], [], [], []
def _pr_for5455(n, run=None, state="open", repo=None, merged_since=None):
    if state == "open": return (_open5455[n], f"lane/{n}") if n in _open5455 else (None, None)
    at = _merged5455.get(n)
    return (900 + n, f"lane/{n}") if at and (not merged_since or at >= merged_since) else (None, None)
def _gh5455(*a, **k):
    m = re.search(r"/issues/(\d+)/timeline", " ".join(map(str, a)))
    return (0, json.dumps(_events5455.get(int(m[1]), [])) if m else "[]")
_rm5455.pr_for, r.gh, r.log_line = _pr_for5455, _gh5455, lambda t: _log5455.append(t)
r.set_labels = lambda n, add=(), remove=(): _lab5455.append((n, list(add), list(remove)))
r.process_one = lambda issue, where="local": _ran5455.append(issue["number"]) or "DONE"
r.note_guard_refusal = lambda n, t: _ref5455.append(n)
r.RUNS = __import__("pathlib").Path(tempfile.mkdtemp(prefix="runs-5455-"))
FUT, PAST = "2099-12-30 10:00", "2020-01-02 10:00"
def D(n, due=FUT, labels=(R, "pack")): return {"number": n, "labels": list(labels), "createdAt": f"2026-01-01T00:00:{n % 60:02d}Z", "body": f"Due: {due}\n\n## Acceptance\n- [ ] x"}
holds5455 = r.DUE_HOLDS
def _pick5455(issues):
    holds5455.clear()
    return nums(c for c, _ in r.pass_choice(issues, 0, 1, {"stop": False}, 0, lambda n: False, off=lambda n: False))
try:
    free = {"number": 56, "labels": [R, "pack"], "createdAt": "2026-02-01T00:00:00Z", "body": "## Acceptance\n- [ ] x"}
    _merged5455[55] = "2026-12-20T10:00:00Z"
    # 1+2: merged + future Due: not picked, the next ready task takes the one lane; no refused start; the log names the time
    assert _pick5455([D(55), free]) == [56], _pick5455([D(55), free])
    assert 55 not in r.PICK_REFUSED and 55 not in r.PICK_DROPPED, "not a refused start"
    assert any("#55" in t and FUT in t for t in _log5455), _log5455
    n = len(_log5455); _pick5455([D(55), free]); assert len(_log5455) == n, "said once per Due time, not on every pass"
    # 1: every other start path goes through process() (lanes poller, watchdog orphan pickup, red_stale, hand start)
    holds5455.clear(); res = r.process(D(55), "remote")
    assert res.startswith("WAITING") and FUT in res and not _ran5455, res
    assert (55, [], ["in-progress"]) in _lab5455 and not _ref5455, (_lab5455, _ref5455)
    # the start counters and the alarms' split see the same hold
    holds5455.clear(); sp5 = _rh5455.split([D(55), free], [], 5, runner=r)
    assert sp5["startable"] == [56] and sp5["due"] == [55], sp5
    assert "Due" in _rh5455.reasons([D(55)], [], 5, runner=r)[55]
    # 3: the time has passed: it starts again
    assert _pick5455([D(55, PAST)]) == [55]
    # 4: reopened after the only merge: not held
    _events5455[55] = [{"event": "closed", "created_at": "2026-12-20T10:00:05Z"}, {"event": "reopened", "created_at": "2026-12-21T09:00:00Z"}]
    assert _pick5455([D(55)]) == [55]
    # ... but the runner's own reopen after a merge close (no LIVE line yet) is the very case that waits
    _events5455[55] = [{"event": "closed", "created_at": "2026-12-20T10:00:05Z", "commit_id": "abc"}, {"event": "reopened", "created_at": "2026-12-20T10:05:00Z"}]
    assert _pick5455([D(55)]) == []
    # 5: no merged PR (a plain reminder) or an open PR: as before
    assert _pick5455([D(57)]) == [57]
    _merged5455[58] = "2026-12-20T10:00:00Z"; _open5455[58] = 12
    assert _pick5455([D(58)]) == [58]
    holds5455.clear(); assert r.process(D(58), "remote") == "DONE" and _ran5455 == [58]
    # a refused read is unknown: not started this pass
    def _no5455(*a, **k): raise _rm5455.ReadRefused("x")
    _rm5455.pr_for = _no5455
    assert _pick5455([D(55), free]) == [56]
finally:
    _rm5455.pr_for, r.gh, r.log_line, r.set_labels, r.process_one, r.note_guard_refusal, r.RUNS = _sv5455
print("ok #5455 merged task waits for its Due time")

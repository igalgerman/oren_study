"""#2472: a cause code on every start and fix event, the daily CAUSES line, and the start-limit park that first checks 'already merged'.
Run: python3 tools/runner/test_causes.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-causes-"); os.environ["OREN_TEST"] = "1"
import causes as C

# start cause: from the issue's earlier events (independent literals, not recomputed)
ev = lambda *names: [{"issue": 7, "event": e} for e in names]
assert C.start_cause(0, [], None) == "first"
assert C.start_cause(2, ev("start", "worker_done"), None) == "restart"
assert C.start_cause(2, ev("start", "review_fix", "fix_done"), None) == "review_fix"
assert C.start_cause(2, ev("start", "resolve"), None) == "review_fix"
assert C.start_cause(3, ev("start", "parked"), None) == "limit_park"
assert C.start_cause(3, ev("start", "blocked"), None) == "blocked"
assert C.start_cause(3, ev("start", "waiting"), None) == "retry"
assert C.start_cause(3, ev("start", "retry"), None) == "retry"
assert C.start_cause(3, ev("start", "merged"), None) == "already_merged"
assert C.start_cause(1, ev("start"), "blocked restart") == "blocked", "an upgrade after a blocked run"
assert C.start_cause(None, [], None) == "first"

# every fix event carries a cause
assert C.fix_cause(tfail=True, ci_rule=False) == "test"
assert C.fix_cause(tfail=False, ci_rule=True) == "ci_rule"
assert C.fix_cause(tfail=False, ci_rule=False) == "review"

# the daily line: top causes of starts and of fix events, % of fix events with a cause
E = [{"ts": 5, "issue": 1, "event": "start", "cause": "first"}, {"ts": 5, "issue": 2, "event": "start", "cause": "first"},
     {"ts": 5, "issue": 3, "event": "start", "cause": "retry"}, {"ts": 5, "issue": 3, "event": "start"},
     {"ts": 5, "issue": 1, "event": "review_fix", "cause": "review"}, {"ts": 5, "issue": 1, "event": "resolve", "cause": "conflict"},
     {"ts": 5, "issue": 2, "event": "fix_done"}, {"ts": 0, "issue": 9, "event": "start", "cause": "first"}]
got = C.line(E, since=1)
assert got.startswith("CAUSES: starts 4 (first 2, none 1, retry 1); fix events 3 (conflict 1, none 1, review 1), recorded 67%"), got
assert C.line([], 0).startswith("CAUSES: none"), C.line([], 0)

# the park after the start limit checks 'already merged' first: no label, no alarm, an 'ended' event
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as r
seen = []
r.remote.pr_for = lambda n, **k: (55, "lane/%d" % n) if k.get("state") == "merged" else (None, None)
r.set_labels = lambda *a, **k: seen.append(("labels", a))
r.tell_orchestrator = lambda *a, **k: seen.append(("tell", a))   # #2885: the start-limit line goes to the orchestrator only
r.stat = lambda n, lane, event, **x: seen.append((event, x))
r.limit_park(77, 10, "worker")
assert not [s for s in seen if s[0] in ("labels", "tell")], seen
assert ("ended", {"cause": "already_merged"}) in seen, seen
seen.clear()
r.remote.pr_for = lambda n, **k: (None, None)
r.limit_park(78, 10, "worker")
assert [s for s in seen if s[0] == "labels"] and [s for s in seen if s[0] == "tell"], "not merged: parked as before"

# #2526: every sent-back review under ONE cause (fixture of 10 reviews, all four causes)
fx = [("CI check failed: tools", ["tools"]), ("CI check failed: tools, tests", ["tools"]),          # main red (same check red on main): 1st only
      ("CI check failed: tests", []), ("CI check failed: tools", []),                              # own CI
      ("VERDICT: FIX the loop is wrong", []), ("VERDICT: FIX missing test", []), ("VERDICT: FIX points 1-3", []),
      ("VERDICT: FIX merge conflict with main", []), ("VERDICT: FIX PR has merge conflicts", []), ("CI check failed: tools", ["tools"])]
got = [C.sent_cause(v, m) for v, m in fx]
assert got == ["main_red", "own_ci", "own_ci", "own_ci", "reviewer", "reviewer", "reviewer", "conflict", "conflict", "main_red"], got
ev10 = [{"event": "review_fix", "sent": s} for s in got] + [{"event": "review_pass"}] * 3 + [{"event": "review_fix"}]   # last: old event, no field -> reviewer
sp = C.sent_split(ev10)
assert sp == {"main_red": 2, "own_ci": 3, "reviewer": 4, "conflict": 2}, sp
assert C.sent_text(2, 8, sp) is not None
assert C.sent_text(11, 14, sp) == "sent back 11 of 14 (main red 2, own CI 3, reviewer points 4, conflict 2)", C.sent_text(11, 14, sp)
# #2582: a short reason tag per reviewer point, and the top 3 in the CAUSES line
assert C.point_tags("VERDICT: FIX the Acceptance point 2 is not implemented; no test for the empty case; the regex is too loose") == ["spec_miss", "test_missing", "loose_regex"]
assert C.point_tags("VERDICT: FIX violates the CLAUDE.md rule: nikud missing") == ["style_rule"]
assert C.point_tags("VERDICT: FIX something odd") == ["other"]
assert C.point_tags("CI check failed: tools") == []
for _v in ("VERDICT: FIX", "VERDICT: FIX\n", "VERDICT: FIX\n\n  \n", ""):   # #4739: nothing after the words must not raise
    assert C.point_tags(_v) == [], _v
assert C.sent_cause("CI check failed:") == "own_ci" and C.sent_cause("CI check failed:\n") == "own_ci"
T = [{"ts": 5, "issue": 1, "event": "review_fix", "tags": ["spec_miss", "test_missing"]}, {"ts": 5, "issue": 2, "event": "review_fix", "tags": ["spec_miss"]},
     {"ts": 5, "issue": 3, "event": "review_fix", "tags": ["loose_regex", "style_rule", "spec_miss"]}, {"ts": 5, "issue": 4, "event": "review_fix", "tags": ["test_missing"]}, {"ts": 5, "issue": 5, "event": "review_fix"}]
assert C.top_tags(T, 1) == "spec_miss 3, test_missing 2, loose_regex 1", C.top_tags(T, 1)
assert "; top send-back reasons: spec_miss 3, test_missing 2, loose_regex 1" in C.line(T, 1), C.line(T, 1)
# #2671: spec_miss share before/after the cut
K = 1000000
SE = [{"ts": K - 100, "event": "review_fix", "tags": ["spec_miss"]}, {"ts": K - 200, "event": "review_fix", "tags": ["other"]}, {"ts": K - 300, "event": "review_fix", "tags": ["spec_miss", "test_missing"]},
      {"ts": K - 400, "event": "review_fix", "tags": ["style_rule"]}, {"ts": K - 9 * 86400, "event": "review_fix", "tags": ["other"]},   # too old: outside the 7 d window
      {"ts": K + 10, "event": "review_fix", "tags": ["other"]}, {"ts": K + 20, "event": "review_fix", "tags": ["other"]}, {"ts": K + 30, "event": "review_fix", "tags": ["spec_miss"]},
      {"ts": K + 40, "event": "review_fix", "tags": ["other"]}, {"ts": K + 50, "event": "review_pass"}]
assert C.spec_miss_share(SE, K, now=K + 100) == "spec_miss share 50% (7 d before #2671) -> 25% (since)", C.spec_miss_share(SE, K, now=K + 100)
assert C.spec_miss_share([], K, now=K + 1) == "spec_miss share n/a (7 d before #2671) -> n/a (since)"
assert "spec_miss share" in C.line(T, 1)
# review fix: only the VERDICT FIX line is tagged, never the boilerplate of a full comment; "rule" alone is not a style tag
BOIL = "Standards = CLAUDE.md + FLOW.md, Spec = the Acceptance list. a rule check.\n- the button is off-screen at 360px\nVERDICT: FIX the button is off-screen at 360px"
assert C.point_tags(BOIL) == ["other"], C.point_tags(BOIL)
assert C.point_tags("VERDICT: FIX the CI rule check is red") == ["other"]
print("test_causes OK")
# the watchdog's conflict resolves carry a cause too (100% of fix events)
import inspect, watchdog
assert 'by="watchdog", cause="conflict"' in inspect.getsource(watchdog) and 'by="watchdog", cause="conflict"' in inspect.getsource(r), "watchdog resolve cause"

# #3348: a blocked restart climbs a rung only after a model failure (fixture reasons, independent literals)
for why in ("worker gave no RESULT line", "cloud worker silent 40 min (u); already auto-resumed 2 times", "reviewer gave no VERDICT line",
            "reviewer still RED after 2 fix rounds; to the orchestrator", "worker said DONE but no open PR for #5 (lane/5)"):
    assert C.block_kind(why) == "model", why
for why in ("lane.sh failed twice (see run.log)", "busy", "deploy failed", "runner error: OSError(1)", "cannot check out lane/5",
            "CI check failed: lint", "waiting for the owner merge-OK", "cannot start terminal x: lock held", ""):
    assert C.block_kind(why) == "wait", why
assert C.restart_rung("wait") == "wait" and C.restart_rung("model") == "model" and C.restart_rung("1") == "model" and C.restart_rung("") == "model"
assert C.start_cause(2, ev("start", "blocked"), "blocked restart (model failure)") == "blocked"
assert C.start_cause(2, ev("start", "blocked"), "blocked restart (kept rung: wait or infra)") == "blocked"
print("ok block kind")

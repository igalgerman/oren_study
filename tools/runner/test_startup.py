"""#1322 tests for startup.py (caps, over-cap alarm, closed-issue archive, live state). Run: python3 tools/runner/test_startup.py"""
import os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: never the live .runs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import startup as S

tmp = Path(tempfile.mkdtemp(prefix="startup-test-")); root, runs = tmp / "repo", tmp / "runs"
(runs / "roles").mkdir(parents=True)
for role, files in S.CAPS.items():
    for f, cap in files:
        (root / f).parent.mkdir(parents=True, exist_ok=True); (root / f).write_text("x" * 10, encoding="utf-8")

# every control role has start-up files, each with a cap, defined in this one table
assert set(S.CAPS) == {"orchestrator", "inbox", "inspector", "executor"}
assert all(cap > 0 for files in S.CAPS.values() for _, cap in files)
assert S.over(root, runs) == []
# a file over its cap and a state file over its cap are both reported
(root / "FLOW.md").write_text("x" * 30000, encoding="utf-8"); S.state_path("inspector", runs).write_text("y" * 5000, encoding="utf-8")
o = S.over(root, runs); assert any("FLOW.md" in l for l in o) and any("inspector: inspector-state.md" in l for l in o), o
alarms = []; log = []
oo, _ = S.tick(lambda *a: alarms.append(a), log.append, is_closed=lambda n: False, root=root, runs=runs)
assert len(alarms) == len(o) and all(a[0] == "startup-over-cap" for a in alarms), alarms
rep = S.report(root, runs)
assert "FLOW.md" in rep, rep

# the inspector's LIVE start-up file (config inspector_handoff, outside the repo) is capped and measured; missing = skipped (as in CI)
live = tmp / "INSPECTOR_HANDOFF.md"; cfg = {"inspector_handoff": str(live)}
assert not any("INSPECTOR_HANDOFF.md" in l for l in S.over(root, runs, cfg))
live.write_text("z" * 40000, encoding="utf-8")
o2 = S.over(root, runs, cfg); assert any(l.startswith("inspector: INSPECTOR_HANDOFF.md is 40000 chars") for l in o2), o2
assert "INSPECTOR_HANDOFF.md 40000/" in S.report(root, runs, cfg)
al = []; S.tick(lambda *a: al.append(a), log.append, is_closed=lambda n: False, root=root, runs=runs, cfg=cfg)
assert any("INSPECTOR_HANDOFF.md" in a[2] for a in al), al
live.write_text("z" * 100, encoding="utf-8"); assert not any("INSPECTOR_HANDOFF.md" in l for l in S.over(root, runs, cfg))

# closing an issue archives its note, no model: entries naming only closed issues move, the rest (and issue-less notes) stay
S.state_path("orchestrator", runs).write_text("# state\n- rule: owner decided X\n- #5 old thing\n  detail of 5\n- #6 open thing\n- #5 and #7 mixed\n- #8 closed too\n", encoding="utf-8")
closed = {5, 8}
n = S.archive_role("orchestrator", lambda i: i in closed, runs)
kept = S.state_path("orchestrator", runs).read_text(encoding="utf-8"); arch = S.archive_path("orchestrator", runs).read_text(encoding="utf-8")
assert n == 3 and "#6 open thing" in kept and "rule: owner decided X" in kept and "#5 and #7 mixed" in kept and "#5 old thing" not in kept, kept
assert "#5 old thing" in arch and "detail of 5" in arch and "#8 closed too" in arch and "# state" not in arch, arch
closed.add(7); assert S.archive_role("orchestrator", lambda i: i in closed, runs) == 1   # the mixed one goes once #7 closes
assert S.archive_role("orchestrator", lambda i: True, runs) == 1 and S.archive_role("nobody", lambda i: True, runs) == 0

# live state: a script, no model, from the shared cache (#329); a gap is read through R.gh; a failing source says unknown
import json
cache = {"prs": [{"number": 9, "title": "A PR", "isDraft": True, "state": "OPEN"}, {"number": 8, "title": "merged", "state": "MERGED"}],
         "open": [{"number": 1, "labels": [{"name": "pack"}]}], "closed": [{"number": 5}]}
(runs / "frozen").write_text("1")
t = S.live_state(cache, runs=runs); assert "FROZEN" in t and "open PRs: 1" in t and "#9 draft A PR" in t and "open issues: 1 (pack 1)" in t, t
def gh(*a):
    return (0, json.dumps([{"number": 9, "title": "A PR", "isDraft": False}])) if a[0] == "pr" else (0, json.dumps([{"number": 1, "labels": [{"name": "pack"}]}]))
S._cache = lambda: None                                   # no usable cache -> R.gh
t = S.live_state(gh=gh, runs=runs); assert "open PRs: 1" in t and "open issues: 1 (pack 1)" in t, t
t = S.live_state(gh=lambda *a: (1, ""), runs=runs); assert "open PRs: unknown" in t and "open issues: unknown" in t and "governor: unknown" in t, t
# #2395: no five_hour bucket (week-only plan) -> "no 5h limit on this plan", never pct=None; with a 5h bucket the number stays
(runs / "governor.json").write_text(json.dumps({"lanes": 2, "stop": False, "pct": None, "mode": "week-only", "rule": "x"}), encoding="utf-8")
t = S.live_state(cache, runs=runs); assert "no 5h limit on this plan" in t and "pct=None" not in t, t
(runs / "governor.json").write_text(json.dumps({"lanes": 2, "stop": False, "pct": 41.0, "mode": "5h+week", "rule": "x"}), encoding="utf-8")
t = S.live_state(cache, runs=runs); assert "pct=41.0" in t and "no 5h limit" not in t, t
print("ok #2395 startup: no 5h limit on this plan")
# #4607: an active 0-lane pause shows with its end time; none after it ended
import time, gov_rules as _GR
_now = time.time(); _st, _r, _ = _GR.add_rule(_GR.load(runs / "none"), "pause", 0, 6, "week at 81%", _GR.OWNER, _now, quote="allow 0 lanes"); _GR.save(_st, runs)
t = S.live_state(cache, runs=runs); assert "lane pause: 0 lanes until" in t and "week at 81%" in t, t
_GR.save(_GR.load(runs / "none"), runs)
t = S.live_state(cache, runs=runs); assert "lane pause" not in t, t
print("ok #4607 startup: pause window shown")
# closed issues: the cache answers; only an issue it does not know costs one R.gh read
seen = []
def gh2(*a): seen.append(a); return 0, json.dumps({"state": "CLOSED"} if a[2] == "77" else {"state": "OPEN"})
ic = S.closed_checker(cache, gh2); assert ic(5) and not ic(1) and ic(77) and not ic(78) and ic(77) and len(seen) == 2, seen

# #2270: the state reads an up-to-55-min-old cache and makes no live gh call; `state` runs in cli_mode (no waits, bounded)
import time, ghcache, importlib; importlib.reload(S)   # line 55 stubbed S._cache
old = {"ts": time.time() - 3000, "prs": [{"number": 7, "state": "OPEN", "title": "t", "isDraft": False}], "open": [{"number": 9, "labels": [{"name": "pack"}]}], "closed": []}
ghcache._save(old)
assert S._cache() is not None, "a 50 min old cache still serves the state"
old["ts"] = time.time() - 4000; ghcache._save(old); assert S._cache() is None, "older than an hour: not used"
old["ts"] = time.time() - 3000; ghcache._save(old)
def nogh_(*a): raise AssertionError("live gh call in state")
t0 = time.time(); txt = S.live_state(gh=nogh_, runs=runs)
assert "open PRs: 1" in txt and "open issues: 1" in txt and time.time() - t0 < 30
ghcache.mark_limited("app", "GraphQL: API rate limit already exceeded", res="graphql")      # the limit marker is set: still instant
t0 = time.time(); S.live_state(gh=nogh_, runs=runs); assert time.time() - t0 < 30
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): assert S.main(["state"]) == 0
assert "open PRs" in buf.getvalue()
ghcache.LIMITED.unlink(missing_ok=True)
print("ok #2270 startup state from the cache, bounded")

# the real repo is within its caps right now
assert S.over(cfg={}) == [], S.over(cfg={})
print("ok #1322 start-up caps, alarm, archive, live state")

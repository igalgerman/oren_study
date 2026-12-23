"""#2875 time-limited rules and runtime parameters (gov_rules.py), the governor.py commands, and #2873 (a lane limit that would be ignored is refused).
python3 tools/runner/test_gov_rules.py"""
import io, json, os, sys, tempfile, contextlib
from pathlib import Path

os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(RUNS)
import gov_rules as G

H = 3600
T = 1_800_000_000.0
fresh = lambda: G.load(RUNS / "none")

# a rule has a start, an end, a reason and an author; bounds are refused
st, rule, text = G.add_rule(fresh(), "cap", 1, 3, "slow down tonight", G.GOVERNOR, T)
assert rule and rule["start"] == T and rule["end"] == T + 3 * H and rule["reason"] and rule["by"] == "governor", text
for args, why in ((("stop", 1, 3, "r"), "kind"), (("cap", 0, 3, "r"), "floor"), (("cap", 99, 3, "r"), "ceiling"), (("cap", 2, 25, "r"), "hours"),
                  (("cap", 2, 3, " "), "reason"), (("cap", "x", 3, "r"), "numbers")):
    s2, r2, t2 = G.add_rule(fresh(), *args, G.GOVERNOR, T)
    assert r2 is None and t2.startswith("refused") and why in t2, (args, t2)
assert G.add_rule(fresh(), "cap", 2, 3, "r", G.OWNER, T)[1] is None            # an owner rule needs the owner's words
# a governor rule ends at the weekly reset at the latest; an owner rule is theirs
assert G.add_rule(fresh(), "boost", 8, 20, "r", G.GOVERNOR, T, week_reset=T + 5 * H)[1]["end"] == T + 5 * H
assert G.add_rule(fresh(), "boost", 8, 20, "r", G.OWNER, T, week_reset=T + 5 * H, quote="go")[1]["end"] == T + 20 * H

# obeyed: cap lowers, boost raises, both end by themselves
gv = {"lanes": 6, "n_hi": 10, "why": "w"}
out = G.apply(gv, st, T + H)
assert out["lanes"] == 1 and out["rule"] == "governor rule" and "slow down tonight" in out["why"], out
assert G.apply(gv, st, T + 3 * H) == gv
boost = G.add_rule(fresh(), "boost", 9, 3, "week ends, much left", G.GOVERNOR, T)[0]
assert G.apply(gv, boost, T)["lanes"] == 9
# a boost never lifts a stop, the pace brake, the ready-work limit or the owner's own cap
assert G.apply({**gv, "stop": True}, boost, T)["lanes"] == 6
assert G.apply({**gv, "lanes": 0, "pace_brake": True}, boost, T)["lanes"] == 0
assert G.apply({**gv, "n_hi": 7}, boost, T)["lanes"] == 7
assert G.apply({**gv, "override": {"mode": "lanes"}}, boost, T)["lanes"] == 6
# the owner's rule beats the governor's opposite one
both = G.add_rule(G.add_rule(fresh(), "cap", 2, 3, "r", G.GOVERNOR, T)[0], "boost", 9, 3, "r", G.OWNER, T, quote="faster")[0]
assert G.apply(gv, both, T)["lanes"] == 9

# removing: the owner removes anything (and the agent cannot set it again until its old end); the agent only its own
mine = G.add_rule(fresh(), "cap", 2, 3, "r", G.OWNER, T, quote="slow")[0]
assert G.remove_rule(mine, 1, G.GOVERNOR, T)[1] is False
st2, ok, _ = G.remove_rule(st, 1, G.OWNER, T, "remove it")
assert ok and not st2["rules"] and st2["vetoes"] == {"cap": T + 3 * H}
assert G.add_rule(st2, "cap", 1, 1, "r", G.GOVERNOR, T + H)[1] is None
assert G.add_rule(st2, "cap", 1, 1, "r", G.GOVERNOR, T + 4 * H)[1] is not None

# parameters: inside their range, time limited, back to the default by themselves; the owner's value is not overwritten
p, ok, _ = G.set_param(fresh(), "day_max", 22, 10, "catch up", G.GOVERNOR, T)
assert ok and G.param("day_max", 18.0, T + H, st=p) == 22 and G.param("day_max", 18.0, T + 11 * H, st=p) == 18.0
for name, value, hours in (("day_max", 99, 5), ("model", 1, 5), ("reserve", 3, 100), ("step", "x", 1)):
    assert G.set_param(fresh(), name, value, hours, "r", G.GOVERNOR, T)[1] is False, (name, value, hours)
o = G.set_param(fresh(), "reserve", 5, 10, "r", G.OWNER, T, quote="keep 5")[0]
assert G.set_param(o, "reserve", 1, 10, "r", G.GOVERNOR, T)[1] is False and G.reset_param(o, "reserve", G.GOVERNOR, T)[1] is False
assert not any("model" in k or "effort" in k for k in G.PARAMS)              # quality first: no parameter changes a model or an effort

# --- the commands (governor.py) ---
import governor as GL
def cmd(*argv, now=T):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = GL.main(list(argv), now)
    return rc, buf.getvalue()
(RUNS / "governor.json").write_text(json.dumps({"week_pct": 40, "week_reset": T + 80 * H, "lanes": 6}), encoding="utf-8")
rc, out = cmd("rule", "cap", "2", "--for", "3", "--reason", "owner away", "--quote", "slow down")
assert rc == 0 and "rule 1 cap 2" in out, out
assert G.load(RUNS)["rules"][0]["by"] == "owner"
rc, out = cmd("rule", "list"); assert rc == 0 and "owner away" in out, out
rc, out = cmd("status"); assert "rule 1: cap 2" in out and "forecast" in out and "governor agent" in out, out
assert any(x.get("cmd") == "rule" and "applied" in x["answer"] for x in GL.read(RUNS))               # audited
assert cmd("rule", "remove", "1")[0] == 1                                    # without the owner's words an owner rule stays
assert cmd("rule", "remove", "1", "--quote", "remove it")[0] == 0 and not G.load(RUNS)["rules"]
assert cmd("param", "set", "step", "3", "--for", "2", "--reason", "ramp")[0] == 0 and G.param("step", 2, T + H, RUNS) == 3
assert cmd("param", "reset", "step")[0] == 0 and G.param("step", 2, T + H, RUNS) == 2
assert cmd("rule", "cap", "2", "--bogus")[0] == 2 and cmd("rule", "nonsense")[0] == 2

# --- #2873: under automatic lanes a manual mode that would be ignored is refused and nothing is written ---
import runner as R
assert R.auto_on()
old = sys.argv
try:
    buf = io.StringIO()
    sys.argv = ["runner.py", "--lanes-mode", "2"]
    with contextlib.redirect_stdout(buf): rc = R.do_override()
    assert rc == 2 and "refused" in buf.getvalue() and "governor.py rule" in buf.getvalue() and not (R.RUNS / "override.json").exists(), buf.getvalue()
finally: sys.argv = old
assert GL.obeyed({"mode": "lanes", "n": 8}, {"auto_lanes": True}) is False
assert GL.obeyed({"mode": "lanes", "n": 8, "by": "governor_ask"}, {"auto_lanes": True}) and GL.obeyed({"mode": "lanes", "n": 8}, {"auto_lanes": False})
(RUNS / "override.json").write_text(json.dumps({"mode": "lanes", "n": 8, "until": T + 9 * H}), encoding="utf-8")
GL.write(GL.entry({"week_pct": 40, "week_reset": T + 80 * H, "lanes": 6, "why": "w"}, T), RUNS)
rc, out = cmd("status"); assert "ignored" in out, out
(RUNS / "override.json").unlink()

assert G.add_rule(fresh(), "cap", 2.9, 3, "r", G.GOVERNOR, T)[1] is None            # never silently cut to 2
# an override the pass did apply (fallback from the automatic count) is never called ignored
assert GL.obeyed({"mode": "lanes", "n": 8}, {"auto_lanes": True}, {"override": {"mode": "lanes"}})

# --- a whole governor pass: the rule comes after the owner cap and the floor ---
now = __import__("time").time()
iso = lambda t: __import__("datetime").datetime.fromtimestamp(t, __import__("datetime").timezone.utc).isoformat()
R.credit_step = lambda gv, *a, **k: gv                       # no credit lane, no message, in a test
R.tell_orchestrator = R.log_line = lambda *a, **k: None
(R.RUNS / "usage.json").write_text(json.dumps({"at": iso(now), "buckets": [{"kind": "seven_day", "pct": 20, "reset": iso(now + 100 * H)}]}), encoding="utf-8")
(R.RUNS / "override.json").write_text(json.dumps({"mode": "lanes", "n": 5, "until": now + H, "by": "governor_ask"}), encoding="utf-8")
G.save(G.add_rule(fresh(), "cap", 1, 3, "whole pass", G.GOVERNOR, now)[0], R.RUNS)
for p in ("governor.json", "usage_hist.jsonl"):
    if (R.RUNS / p).exists(): (R.RUNS / p).unlink()
free = R.governor_pass(0, now=now, ready=30)
assert free["lanes"] == 1, free
G.save(G.add_rule(fresh(), "boost", 7, 3, "whole pass", G.GOVERNOR, now)[0], R.RUNS)
(R.RUNS / "override.json").unlink()
up = R.governor_pass(0, now=now + 60, ready=30)
assert up["lanes"] == 7 and up["rule"] == "governor rule" and "whole pass" in up["lane_rule"], up
(R.RUNS / "governor.json").unlink()

# --- the rules are the last step of the pass and really move the count ---
G.save(G.add_rule(fresh(), "cap", 1, 3, "test", G.GOVERNOR, T)[0], R.RUNS)
assert R.rules_step({"lanes": 6, "why": "w"}, T + H)["lanes"] == 1 and R.rules_step({"lanes": 6, "why": "w"}, T + 4 * H)["lanes"] == 6

# --- the phone console's mode tap is an obeyed owner rule ---
import console_now as CN
G.save(fresh(), R.RUNS)
(R.RUNS / "governor.json").write_text(json.dumps({"lanes": 10}), encoding="utf-8")
CN.console_rule("save", T)
rs = G.load(R.RUNS)["rules"]; assert [(x["kind"], x["lanes"], x["by"]) for x in rs] == [("cap", 6, "owner")], rs
CN.console_rule("fast", T + 60)
rs = G.load(R.RUNS)["rules"]; assert [x["kind"] for x in rs] == ["boost"], rs
CN.console_rule("normal", T + 120); assert not G.load(R.RUNS)["rules"]

# --- the governor may batch the orchestrator's notes longer ---
import notes
G.save(G.set_param(fresh(), "orch_notes_minutes", 60, 2, "long session burns much", G.GOVERNOR, __import__("time").time())[0], R.RUNS)
assert notes._cfg(None, None)[1] == 60
print("test_gov_rules: ok")

# #3118: a boost never makes lanes for empty work (n_hi = running + startable queue): with 1 running and nothing startable, boost 8 stays at 1
_st, _r, _ = G.add_rule(fresh(), "boost", 8, 3, "use the week", G.GOVERNOR, T)
assert G.apply({"lanes": 1, "n_hi": 1, "stop": False}, _st, T + 60)["lanes"] == 1
assert G.apply({"lanes": 1, "n_hi": 4, "stop": False}, _st, T + 60)["lanes"] == 4      # with 3 startable issues behind it the boost works
print("ok #3118")

# #3206 Acceptance 1: an owner boost of 3 beats the pace-based count (1, "ahead of pace") in the same pass, but not the ready-work / 5h limit (n_hi)
_st, _r, _ = G.add_rule(fresh(), "boost", 3, 3, "owner wants 3", G.OWNER, T, quote="3 lanes")
assert _r and _r["by"] == G.OWNER, _
assert G.apply({"lanes": 1, "n_hi": 5, "why": "ahead of pace", "stop": False}, _st, T + 60)["lanes"] == 3
assert G.apply({"lanes": 1, "n_hi": 1, "why": "ahead of pace", "stop": False}, _st, T + 60)["lanes"] == 1
print("ok #3206 owner boost beats pace, not n_hi")

# #3543: two dials for the part-time worker (start share, stop share): range, stop below start, defaults, expiry, no power over the stops
assert G.PARAMS["on_share"][:2] == (0.05, 0.70) and G.PARAMS["off_share"][:2] == (0.03, 0.50)      # #3994: wide enough for the 14 Dec case (0.10 / 0.09)
assert G.shares(0.45, 0.30, T, st=fresh()) == (0.45, 0.30)                                  # no dial: the defaults
p, ok, _ = G.set_param(fresh(), "on_share", 0.55, 10, "r", G.GOVERNOR, T); assert ok
assert G.shares(0.45, 0.30, T + H, st=p) == (0.55, 0.30) and G.shares(0.45, 0.30, T + 11 * H, st=p) == (0.45, 0.30)      # expired: defaults
for name, v in (("on_share", 0.04), ("on_share", 0.71), ("off_share", 0.02), ("off_share", 0.51), ("on_share", "x"), ("off_share", float("nan"))):
    assert G.set_param(fresh(), name, v, 10, "r", G.GOVERNOR, T)[1] is False, (name, v)      # out of range is refused (the text is logged by the agent)
assert G.set_param(p, "off_share", 0.50, 10, "r", G.GOVERNOR, T)[1] is True               # 0.50 < 0.55
assert G.set_param(fresh(), "off_share", 0.50, 10, "r", G.GOVERNOR, T)[1] is False       # 0.50 >= default start 0.45: stop must stay below start
q = G.set_param(fresh(), "off_share", 0.40, 10, "r", G.GOVERNOR, T)[0]
assert G.set_param(q, "on_share", 0.35, 10, "r", G.GOVERNOR, T)[1] is False             # start 0.35 <= stop 0.40
# a pair that would end up crossed (a bad file) never reaches the rule: both fall back
bad = {**fresh(), "params": {"on_share": {"value": 0.36, "start": T, "end": T + H, "by": "governor", "reason": "x"}, "off_share": {"value": 0.50, "start": T, "end": T + H, "by": "governor", "reason": "x"}}}
assert G.shares(0.45, 0.30, T + 1, st=bad) == (0.45, 0.30)
# the agent cannot lift the budget 0, the weekly target or the safety stops, nor change a model or effort: none of these is a dial
assert not any(k for k in G.PARAMS if any(w in k for w in ("zero", "target", "goal", "stop", "model", "effort")))
print("ok #3543 dials")

# #3994 Acceptance 2: the pacing dials reach the values the 14 Dec case needed (start 0.10, stop 0.09), in either order, and stay a pair (stop below start)
p1, ok1, _ = G.set_param(fresh(), "off_share", 0.09, 24, "workers off for days", G.GOVERNOR, T); assert ok1
p2, ok2, _ = G.set_param(p1, "on_share", 0.10, 24, "workers off for days", G.GOVERNOR, T); assert ok2
assert G.shares(0.45, 0.30, T + H, st=p2) == (0.10, 0.09) and G.shares(0.45, 0.30, T + 25 * H, st=p2) == (0.45, 0.30)      # ends by itself
assert G.set_param(p2, "on_share", 0.09, 24, "r", G.GOVERNOR, T)[1] is False            # start must stay above stop
# every change has a reason and an end (max PARAM_MAX_H)
assert G.set_param(fresh(), "on_share", 0.10, 24, " ", G.GOVERNOR, T)[1] is False and G.set_param(fresh(), "on_share", 0.10, 49, "r", G.GOVERNOR, T)[1] is False
# an owner undo vetoes the manager until the old end
vp = G.reset_param(p2, "on_share", G.OWNER, T + H, quote="no")[0]
assert G.set_param(vp, "on_share", 0.50, 24, "again", G.GOVERNOR, T + 2 * H)[1] is False
assert G.set_param(vp, "on_share", 0.50, 24, "again", G.GOVERNOR, T + 25 * H)[1] is True        # veto over (0.50 is above the default stop 0.30)
# Acceptance 4: the guardrails are no dial and no author can set them: the week stop, the share kept for the owner, the end-of-week target, paid spend
for nm in ("week_stop", "governor_week_stop", "owner_share", "owner_kept", "week_goal", "auto_week_goal", "target", "paid_cap", "credit_cap", "max_budget_usd", "budget_zero"):
    assert nm not in G.PARAMS, nm
    for by, qt in ((G.GOVERNOR, ""), (G.OWNER, "x")):
        r = G.set_param(fresh(), nm, 1, 10, "r", by, T, quote=qt)
        assert r[1] is False and "unknown parameter" in r[2], (nm, r)
# the orchestrator's own command (governor.py param set) goes through the same check
import governor as GV
GV.RUNS = RUNS
for nm in ("week_stop", "owner_share", "target"):
    rc, out = GV.rules_cmd(["param", "set", nm, "1", "--for", "10", "--reason", "r"], T, RUNS)
    assert rc == 1 and out.startswith("refused"), (nm, rc, out)
assert GV.rules_cmd(["param", "set", "off_share", "0.09", "--for", "10", "--reason", "r"], T, RUNS)[0] == 0      # the stop first, then the start
rc, out = GV.rules_cmd(["param", "set", "on_share", "0.10", "--for", "10", "--reason", "workers off for days"], T, RUNS)
assert rc == 0 and out.startswith("applied"), out
# #4607 pause: owner-only, 0 lanes for N hours, ends by itself (floor 1 back), shown, alarm when overrun
assert G.add_rule(fresh(), "pause", 0, 6, "week at 81%", G.GOVERNOR, T)[1] is None             # only the owner
assert G.add_rule(fresh(), "pause", 2, 6, "r", G.OWNER, T, quote="B")[1] is None               # a pause is 0 lanes
pst, pr, ptext = G.add_rule(fresh(), "pause", 0, 6, "week at 81%", G.OWNER, T, quote="allow 0 lanes", floor=1)
assert pr and pr["lanes"] == 0 and pr["end"] == T + 6 * H, ptext
pg = G.apply({"lanes": 3, "n_hi": 5, "why": "w"}, pst, T + H)
assert pg["lanes"] == 0 and pg["pause_until"] == T + 6 * H, pg                                    # start
assert G.apply({"lanes": 3}, pst, T + 6 * H + 1)["lanes"] == 3                                     # expiry: back to the normal count (floor 1)
assert any("pause 0 lanes" in l for l in G.lines(pst, T + H, str))                                 # shown with its end
assert G.pause_line(pst, T + H, str) == "lane pause: 0 lanes until %s (week at 81%%)" % (T + 6 * H) and G.pause_line(pst, T + 7 * H, str) is None
# the alarm: past its end, lanes still 0 -> text; in time or lanes back -> none
assert G.overrun({"lanes": 0}, pst, T + 6 * H + 60) and "overran" in G.overrun({"lanes": 0}, pst, T + 6 * H + 60)
assert G.overrun({"lanes": 0}, pst, T + H) is None and G.overrun({"lanes": 2}, pst, T + 6 * H + 60) is None
assert G.overrun({"lanes": 0}, pst, T + 8 * H) is None                                            # old news after the grace hour
assert G.prune(pst, T + 6 * H + 60)["rules"]                                                        # kept for the alarm
print("pause ok")

print("ok #3994 wider dials, guardrails")

# #4014: reserve and margin_scale ARE movable by the governor/orchestrator, in their ranges only (docs/governor.md says so); the week stop, owner share and target are no dial
for _n, _ok, _bad in (("reserve", 5, 11), ("margin_scale", 1.5, 2.5)):
    assert G.set_param(fresh(), _n, _ok, 10, "r", G.GOVERNOR, T)[1] is True, _n
    assert G.set_param(fresh(), _n, _bad, 10, "r", G.GOVERNOR, T)[1] is False, _n
assert not any(w in k for k in G.PARAMS for w in ("week_stop", "owner_share", "target", "goal"))
_doc = next(l for l in (Path(__file__).resolve().parent.parent.parent / "docs" / "governor.md").read_text(encoding="utf-8").splitlines() if "GOV-WORKERS-OFF" in l and "no dial" in l)
assert "`reserve`" in _doc and "`margin_scale`" in _doc and "narrow" in _doc, "docs/governor.md names reserve and margin_scale as movable in their ranges"

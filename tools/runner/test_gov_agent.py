"""#2875 the governor agent (gov_agent.py): hooks, brakes, the one page, bounded actions, recorded and checked expectations. No model is called.
python3 tools/runner/test_gov_agent.py"""
import json, os, tempfile
from pathlib import Path

os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(RUNS)
import gov_agent as A
import gov_rules as G
import forecast as F

H = 3600
T = 1_800_000_000.0
c = A.settings({})

# quality first: never a weaker model or effort than Opus medium
assert A.settings({"governor_agent": {"model": "sonnet", "effort": "low"}})["model"] == "opus"
assert A.settings({"governor_agent": {"effort": "low"}})["effort"] == "medium"
assert A.settings({"governor_agent": {"model": "claude-opus-5-5", "effort": "high"}})["effort"] == "high"
import claude_call as CC, claude_fake as CF
CC.RUN = CF.Fake(); os.environ.pop("OREN_TEST"); os.environ["ANTHROPIC_API_KEY"] = "x"
try: assert A.ask("x", c) == (True, "ok")
finally: os.environ["OREN_TEST"] = "1"; os.environ.pop("ANTHROPIC_API_KEY")
cmd, kw = CC.RUN.calls[0]; CC.RUN = None
assert "ANTHROPIC_API_KEY" not in kw["env"] and "PATH" in kw["env"] and kw["timeout"] == 600, kw      # plan usage only
assert cmd[cmd.index("--model") + 1] == "opus" and cmd[cmd.index("--effort") + 1] == "medium" and cmd[cmd.index("--tools") + 1] == "", cmd
assert "--strict-mcp-config" in cmd, cmd                      # #2966: no MCP server of the machine reaches the headless agent
assert A.ask("x", c) == (False, "no model call in a test")

rates = {"at": T, "total_h": 0.5, "base_h": 0.25, "lane_h": 0.25, "cost": 0.125, "busy": 2.0, "by_cause": {"control": 0.2, "review": 0.15, "work": 0.1}, "source": "measured"}
def snap(now=T, week=40.0, reset=T + 80 * H, alarms=(), stalled=False, r=rates):
    return {"now": now, "gv": {"lanes": 4, "ready": 20, "week_pct": week, "auto": {"limit": 15.0, "used": 5.0, "hours_left": 10.0}}, "hist": [{"at": now - H, "week": week}],
            "rates": r, "view": F.view(week, reset, now, r, 96.0), "week": week, "reset": reset, "target": 96.0, "alarms": list(alarms), "rules": G.load(RUNS / "none"),
            "credit": {"reviews": 20, "credit": 1 if stalled else 15, "share": 0.05 if stalled else 0.75, "balance_left": True, "skip": "daily credit cap reached", "stalled": stalled},
            "rows": [{"entity": "orchestrator", "week_pct": 4.0}, {"entity": "#1 reviewer", "week_pct": 3.0}]}

# hooks: each named event, once per occurrence
names = lambda s, mem: [n for n, _, _ in A.fired(s, mem, c)]
assert [n for n, _ in A.HOOKS] == ["schedule", "behind_goal", "owner_day", "week_started", "week_ending", "usage_alarm", "forecast_change", "credit_stalled", "budget_zero"]
mem = {"last_run": T - H, "reset": T + 80 * H, "forecast": 80.0, "alarms": []}
assert names(snap(), mem) == [], names(snap(), mem)
assert names(snap(), {**mem, "last_run": T - 7 * H}) == ["schedule"]
assert names(snap(reset=T + 168 * H, week=1.0), {**mem, "forecast": None}) == ["week_started"]
assert "week_ending" in names(snap(reset=T + 20 * H), {**mem, "reset": T + 20 * H})
assert names(snap(alarms=["OVERUSE"]), mem) == ["usage_alarm"]
assert names(snap(week=55.0), mem) == ["forecast_change"]
assert names(snap(stalled=True), mem) == ["credit_stalled"]
hits = A.fired(snap(alarms=["OVERUSE"], stalled=True), mem, c)
after = A.remember(mem, snap(alarms=["OVERUSE"], stalled=True), hits, T)
assert names(snap(alarms=["OVERUSE"], stalled=True), after) == [], "the same occurrence does not wake it again"
# #5700: an alarm that only flickers is not new: new = not active in the last 24 h, also across the runs between
ALARM = ["PACE"]
assert names(snap(alarms=ALARM), mem) == ["usage_alarm"]
m1 = A.remember(mem, snap(alarms=ALARM), A.fired(snap(alarms=ALARM), mem, c), T)
m2 = A.remember(m1, snap(now=T + H), [], T + H)                                 # it went off; a run for something else
assert "usage_alarm" not in names(snap(now=T + 2 * H, alarms=ALARM), m2), "back within 24 h: not new"
assert "usage_alarm" in names(snap(now=T + 26 * H, alarms=ALARM), {**m2, "last_run": T + 25 * H, "reset": T + 80 * H}), "quiet for over 24 h: new again"
# an owner rule that overrides the pace: the agent cannot act on PACE / PROJECTION, the hook skips them (and only them)
own, _, _ = G.add_rule(G.load(RUNS / "none"), "boost", 6, 12, "r", G.OWNER, T, quote="go")
gov = {**own, "rules": [{**own["rules"][0], "by": G.GOVERNOR}]}      # #6592 not addable any more; an old record still overrides nothing
pp = ["PACE", "PROJECTION"]
assert names({**snap(alarms=pp), "rules": own}, mem) == []
assert names({**snap(alarms=pp), "gv": {**snap()["gv"], "override": {"mode": "lanes", "n": 6}}}, mem) == []
assert names({**snap(alarms=pp), "rules": gov}, mem) == ["usage_alarm"], "the governor's own rule overrides nothing"
assert [r for n, _, r in A.fired({**snap(alarms=pp + ["STOPPED"]), "rules": own}, mem, c)] == ["new usage alarm: STOPPED"]
# a skipped alarm was never looked at: it is new when the owner rule ends
m3 = A.remember(mem, {**snap(alarms=pp), "rules": own}, [], T)
assert names(snap(now=T + H, alarms=pp), m3) == ["usage_alarm"]
# the watchdog tick keeps the 24 h clock of a known alarm running between runs, and a flicker starts nothing
runs5 = Path(tempfile.mkdtemp()); (runs5 / A.STATE).write_text(json.dumps({**m1, "last_run": T + 29 * H, "first_seen": T}), encoding="utf-8")
started = []
def tk(t, alarms):
    return A.tick(t, runs5, {"governor_agent": {"every_h": 1000, "silent_h": 1000}}, spawn=started.append, snap=snap(now=t, reset=T + 80 * H, alarms=alarms))
for h in (20, 40):                                                               # on at 20 h and 40 h: never a gap of 24 h
    tk(T + h * H, ALARM); tk(T + (h + 1) * H, [])
assert "usage_alarm" not in tk(T + 60 * H, ALARM) and not any("PACE" in w for w in started), started
# an alarm that woke the agent and went off before the run read the page was still handled
runs6 = Path(tempfile.mkdtemp()); (runs6 / A.STATE).write_text(json.dumps({"last_run": T - 2 * H, "reset": T + 80 * H, "first_seen": T}), encoding="utf-8")
assert "usage_alarm" in A.tick(T, runs6, {}, spawn=lambda w: None, snap=snap(alarms=ALARM))
A.run("t", runs6, {}, T, asker=lambda t, c: (True, json.dumps({"actions": [], "expect": {}})), tell=lambda t: None, snap=snap())
assert "usage_alarm" not in names(snap(now=T + 2 * H, alarms=ALARM), A._json(runs6 / A.STATE))
# the owner's busy day wakes it once, and again when they use more than expected
day = {"today": "2026-12-11", "busy_today": True, "more": False, "history": "fri 04: 9.0"}
assert names({**snap(), "owner": day}, mem) == ["owner_day"]
done = {**mem, "seen": {"owner_day": "2026-12-11"}}
assert names({**snap(), "owner": day}, done) == [] and names({**snap(), "owner": {**day, "more": True}}, done) == ["owner_day"]
assert "fri 04: 9.0" in A.brief({**snap(), "owner": day}, "t", [])

# behind the goal near the reset wakes it to speed up (once per 6 h); on course does not
near = snap(reset=T + 20 * H, week=40.0)
assert "behind_goal" in names(near, {**mem, "reset": near["reset"]}) and "behind_goal" not in names(snap(reset=T + 20 * H, week=90.0), mem)
assert "behind_goal" not in names(snap(), mem)

# adding a hook is one function and one line
A.HOOKS += (("mine", lambda s, m, c: ("k", "my event")),)
assert "mine" in names(snap(), mem)
A.HOOKS = A.HOOKS[:-1]

# brakes
assert A.may_run({}, T, c) == ""
assert "too soon" in A.may_run({"last_run": T - 600}, T, c)
assert "daily" in A.may_run({"last_run": T - 2 * H, "runs": [T - k * H for k in range(2, 10)]}, T, c)
assert "going on" in A.may_run({"running_since": T - 60}, T, c)

# credit watch: stalled only while credit is left and enough reviews were seen
ev = [{"event": "review_pass", "ts": T - 60 - k} for k in range(8)] + [{"event": "review_pass", "ts": T - 30, "via": "credit"}, {"event": "review_fix", "ts": T - 20, "via": "script"}]
skips = [{"ts": T - 5, "why": "daily credit cap reached (4.50)"}, {"ts": T - 6, "why": "daily credit cap reached (4.61)"}, {"ts": T - 7, "why": "plan first"}]
k = A.credit_state(ev, skips, 60.0, 3.0, T, 0.3)
assert k["reviews"] == 9 and k["credit"] == 1 and k["stalled"] and k["skip"].startswith("daily credit cap reached"), k
assert A.credit_state(ev, skips, 1.0, 3.0, T, 0.3)["stalled"] is False and A.credit_state(ev, [], None, 3.0, T, 0.3)["stalled"] is False
# #3024: the daily cap simply reached (money really spent that day) is the design, not a stall
spent = [(T - 3 * H, 1.2)]                                                           # a credit run earlier the same day
k = A.credit_state(ev, skips, 60.0, 3.0, T, 0.3, ledger=spent)
assert not k["stalled"] and k["cap_reached"] and k["skip"].startswith("daily credit cap reached"), k
# just after the cap's day rolled over: the window still holds skips of the old day, which had spent money; the new day has spent nothing yet
import time as _t
day0 = _t.mktime(_t.localtime(T)[:3] + (0, 0, 0, 0, 0, -1))                          # local midnight of T's day
now2 = day0 + 90 * 60                                                                # 01:30, the window reaches back before midnight
ev2 = [{"event": "review_pass", "ts": now2 - 600 - k} for k in range(8)]
sk2 = [{"ts": day0 - 600 - k, "why": "daily credit cap reached (4.50)"} for k in range(3)]
k = A.credit_state(ev2, sk2, 60.0, 3.0, now2, 0.3, ledger=[(day0 - 2 * H, 1.2)])
assert not k["stalled"] and k["cap_reached"], k
# held for another reason, or for no recorded reason, while credit is left: still a stall
k = A.credit_state(ev, [{"ts": T - 5, "why": "paused after repeated errors"}] * 3, 60.0, 3.0, T, 0.3, ledger=spent)
assert k["stalled"] and not k["cap_reached"], k
k = A.credit_state(ev, [], 60.0, 3.0, T, 0.3, ledger=spent)
assert k["stalled"] and not k["cap_reached"], k
# "cap reached" with nothing spent that day (a cap too small for one run): still a stall
k = A.credit_state(ev, skips, 60.0, 3.0, T, 0.3, ledger=[])
assert k["stalled"] and not k["cap_reached"], k
k = A.credit_state(ev, skips, 60.0, 3.0, T, 0.3, ledger=[(T - 3 * H, 0.0)])
assert k["stalled"], k
# the hook stays quiet for the used-up cap and fires for the rest; the governor page says the cap is reached, not STALLED
ok_s = {**snap(), "credit": A.credit_state(ev, skips, 60.0, 3.0, T, 0.3, ledger=spent)}
bad_s = {**snap(), "credit": A.credit_state(ev, skips, 60.0, 3.0, T, 0.3, ledger=[])}
assert names(ok_s, mem) == [] and names(bad_s, mem) == ["credit_stalled"]
pg = A.brief(ok_s, "test", [])
assert "daily cap reached" in pg and "STALLED" not in pg, pg
assert "STALLED" in A.brief(bad_s, "test", [])

# #6711: a credit lane paused on the API usage limit is paused by design: "paused until <time>", no stall
PR = Path(tempfile.mkdtemp())
(PR / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev), encoding="utf-8")
(PR / "credit_review.json").write_text(json.dumps({"limit_until": T + 30 * H}), encoding="utf-8")
import credit_pace as CP
keep = CP.compute; CP.compute = lambda cfg, runs, now: {"status": "ok", "balance": 60.0}
try:
    on = {"credit_review": {"enabled": True, "max_budget_usd": 3.0}}
    s_ = A.snapshot(PR, on, T)
    want = "paused until " + A._il(T + 30 * H)
    assert s_["credit"]["paused"] == want and not s_["credit"]["stalled"] and A.h_credit_stalled(s_, {}, c) is None, s_["credit"]
    pg = A.brief({**snap(), "credit": s_["credit"]}, "t", [])
    assert want in pg and "STALLED" not in pg, pg
    after = A.snapshot(PR, on, T + 30 * H + 1)["credit"]                  # the pause is over: no "paused"
    assert not after["paused"], after
    (PR / "credit_review.json").unlink()
    free = A.snapshot(PR, on, T)["credit"]                                # no pause: the stall is still flagged
    assert free["stalled"] and not free["paused"], free
finally: CP.compute = keep

# the one page: forecast, options, causes with reviews and control sessions, credit, rules, parameters
page = A.brief(snap(stalled=True), "test", [])
for want in ("Woken by: test", "target 96%", "TODAY allowance 15.0%", "control 0.20", "review 0.15", "orchestrator 4.00", "STALLED", "OPTIONS", "lanes ->", "orch_notes_minutes"):
    assert want in page, (want, page)
assert len(page.splitlines()) <= 45, len(page.splitlines())
opts = dict(A.options(snap()))
assert opts[0] < opts[2] < opts[8] and abs(opts[2] - F.project(40, 80, 0.25, 0.125, 2)) < 1e-9, opts
assert A.options(snap(r=None)) == []

# #4949: the page tells the agent the longest time of an action (its 20 Dec change was refused: "hours must be above 0 and at most 48")
pg = A.brief(snap(), "t", [])
assert "hours above 0 and at most 48" in pg, pg

# Budget parameters are bounded. Direct lane orders and model changes are refused.
cfg = {"governor_floor": 1, "governor_ceiling": 24}
acts = [{"type": "rule", "kind": "cap", "lanes": 2, "hours": 6, "reason": "over pace"}, {"type": "set_model", "model": "haiku"}, {"type": "note", "text": "control sessions burn most"},
        {"type": "param", "name": "day_max", "value": 99, "hours": 5, "reason": "r"}]
st, results, notes = A.apply_actions(acts, G.load(RUNS / "none"), T, T + 80 * H, cfg, c)
assert all(x.startswith("refused") for x in results), results
assert notes == ["control sessions burn most"] and not st["rules"] and not st["params"]
st, results, _ = A.apply_actions([{"type": "note", "text": "n"}] * 4 + [{"type": "rule", "kind": "cap", "lanes": 1, "hours": 1, "reason": "r"}], G.load(RUNS / "none"), T, None, cfg, c)
assert not st["rules"] and "more than 4" in results[-1], results
assert A.parse("here: " + json.dumps({"actions": []})) == {"actions": []} and A.parse("no json") is None and A.parse('{"x": 1}') is None

# a whole run: page written, action applied, decision recorded with its expectation, orchestrator told
told = []
answer = {"assessment": "burn is over the budget", "actions": [{"type": "param", "name": "day_max", "value": 12, "hours": 6, "reason": "over pace"}],
          "expect": {"metric": "week_pct", "op": "<=", "value": 43, "in_hours": 6}}
seen = []
def asker(text, c): seen.append(text); return True, json.dumps(answer)
rec = A.run("usage_alarm", RUNS, cfg, T, asker=asker, tell=told.append, snap=snap(alarms=["OVERUSE"]))
assert rec and rec["results"][0].startswith("applied") and rec["check_at"] == T + 6 * H and (RUNS / A.BRIEF).is_file(), rec
assert "Never park or stop work" in seen[0] and "GOVERNOR PAGE" in seen[0]
assert G.load(RUNS)["params"]["day_max"]["value"] == 12 and told and "day_max" in told[0], told
assert A.load_decisions(RUNS)[-1]["outcome"] is None
# next time the script checks it
later = snap(now=T + 7 * H, week=47.0)
later["hist"] = [{"at": T + 6 * H - 60, "week": 46.0}]
answer = {"assessment": "calibrate", "actions": [], "expect": {"metric": "lanes", "op": ">=", "value": 1}}
told.clear()
A.run("schedule", RUNS, cfg, T + 7 * H, asker=asker, tell=told.append, snap=later)
rows = A.load_decisions(RUNS)
assert rows[0]["outcome"].startswith("MISSED") and "actual 46" in rows[0]["outcome"], rows[0]
assert "MISSED" in seen[-1] and told and "missed expectation" in told[0], told
# a reset in between makes an expectation void, never a false miss
r2 = [{"at": T, "expect": {"metric": "week_pct", "op": "<=", "value": 50}, "check_at": T + H, "reset": T + 2 * H, "outcome": None}]
assert A.check(r2, snap(now=T + 5 * H, reset=T + 170 * H), T + 5 * H)[0][0]["outcome"].startswith("void")
# a useless answer changes nothing and is remembered as a problem
before = (RUNS / G.NAME).read_text(encoding="utf-8")
assert A.run("schedule", RUNS, cfg, T + 9 * H, asker=lambda t, c: (True, "I think"), tell=told.append, snap=snap(now=T + 9 * H)) is None
assert (RUNS / G.NAME).read_text(encoding="utf-8") == before and "JSON" in json.loads((RUNS / A.STATE).read_text(encoding="utf-8"))["last_error"]

# a failed run counts for the brakes and keeps the event for the next try
m = json.loads((RUNS / A.STATE).read_text(encoding="utf-8"))
assert m["last_run"] == T + 9 * H and m["running_since"] is None
assert "too soon" in A.may_run({"last_start": T - 60}, T, c)

# the watchdog tick: starts a run when a hook fired, respects the brakes, off switch, ONE alarm when silent
for f in (A.STATE,): (RUNS / f).unlink()
started, alarms = [], []
alarm = lambda *a: alarms.append(a)
assert A.tick(T, RUNS, {}, alarm, spawn=started.append, snap=snap(alarms=["OVERUSE"])) == ["schedule", "usage_alarm"] and started
assert A.tick(T + 60, RUNS, {}, alarm, spawn=started.append, snap=snap(alarms=["OVERUSE"])) == [] and len(started) == 1
assert A.tick(T, RUNS, {"governor_agent": {"enabled": False}}, alarm, spawn=started.append, snap=snap()) == []
assert not alarms
A.tick(T + 25 * H, RUNS, {}, alarm, spawn=started.append, snap=snap(now=T + 25 * H))
assert alarms and alarms[0][0] == "GOVERNOR-AGENT-SILENT", alarms
n = len(alarms)
assert A.tick(T + 60 * H, RUNS, {}, alarm, spawn=started.append, snap={**snap(), "week": None}) == [] and len(alarms) == n        # no usage reading: no silent alarm
A.tick(T + 61 * H, RUNS, {}, alarm, spawn=started.append, snap=snap(now=T + 61 * H))
assert len(alarms) == n, "the silence clock started again when the reading came back"
A._spawn("x")                                                     # under a test nothing is started

# #4014: an error in snapshot() inside the tick does not hide the GOVERNOR-AGENT-SILENT alarm
import tempfile as _tf
with _tf.TemporaryDirectory() as _d:
    _r = Path(_d); (_r / "governor.json").write_text(json.dumps({"week_pct": 40.0}), encoding="utf-8")
    (_r / A.STATE).write_text(json.dumps({"first_seen": T}), encoding="utf-8")
    _real = A.snapshot; A.snapshot = lambda *a, **k: 1 / 0
    try:
        _al = []; A.tick(T + 25 * H, _r, {}, lambda *a: _al.append(a), spawn=started.append)
    finally: A.snapshot = _real
    assert _al and _al[0][0] == "GOVERNOR-AGENT-SILENT", _al

# the owner wakes it to talk: their words are needed; an Opus session with the page
ran = []
assert A.talk("", RUNS, cfg, run_cmd=ran.append)[0] is False and not ran
ok, line = A.talk("let us talk about the week", RUNS, cfg, run_cmd=lambda cmd: (ran.append(cmd), (0, ""))[1], page="PAGE")
assert ok and ran and "governor" in ran[0] and "opus" in ran[0] and "let us talk about the week" in ran[0][-1] and "never stop running work" in ran[0][-1], ran

# the watchdog really calls it, and not while frozen
src = (Path(__file__).resolve().parent / "watchdog.py").read_text(encoding="utf-8")
assert '("gov_agent_tick", gov_agent_tick)' in src and '"gov_agent_tick", "owner_run_tick"' in src

# the snapshot reads local files only and works on an empty folder
s = A.snapshot(Path(tempfile.mkdtemp()), {}, T)
assert s["week"] is None and s["view"] is None and A.brief(s, "empty", [])
print("test_gov_agent: ok")

# #2966: the talk tab starts with a deny list (launch flag): no edit of .claude, any CLAUDE.md, or the runner config files
import shutil, subprocess
tcmd = ran[0]
deny = [x for x in tcmd if x.startswith("--disallowedTools=")]
assert len(deny) == 1 and tcmd.index(deny[0]) < len(tcmd) - 1, tcmd      # one flag, in one word with its list, before the prompt (a variadic flag would swallow it)
rules = deny[0].split("=", 1)[1].split(",")
for tool in ("Edit", "Write", "NotebookEdit"):
    for pat in ("**/.claude/**", "**/CLAUDE.md", "**/CLAUDE.local.md", "**/tools/runner/config.*"):
        assert f"{tool}({pat})" in rules, (tool, pat, rules)
assert all(r.split("(")[0] in ("Edit", "Write", "NotebookEdit") for r in rules), rules      # reading the page and running governor.py stay allowed
assert A.TALK_DENY == rules and not any(r.startswith(("Read", "Bash", "Grep")) for r in rules)
# the flag names are the real CLI's (where claude is installed; the names are fixed otherwise)
helptext = ""
if shutil.which("claude"):
    try: helptext = subprocess.run(["claude", "--help"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError): helptext = ""
for flag in ("--disallowedTools", "--strict-mcp-config"):
    assert not helptext or flag in helptext, f"claude --help has no {flag}"

# #3543: wake-up when a budget 0 starts or the worker has been off more than 3 h; the caps are the same
A.HOOKS = tuple(h for h in A.HOOKS if h[0] != "mine")
assert [n for n, _ in A.HOOKS][-1] == "budget_zero"
zs = lambda **k: {**snap(), "gv": {**snap()["gv"], "budget_zero": {"until": T + 9 * H}}, **k}
base = {"last_run": T - H, "reset": T + 80 * H, "forecast": 80.0, "alarms": []}
assert "budget_zero" not in names(snap(), base)                                              # worker on: no wake
assert "budget_zero" in names(zs(), base)                                                    # a budget 0 started
hz = A.fired(zs(), base, c); aft = A.remember(base, zs(), hz, T)
assert aft["zero_since"] == T and "budget_zero" not in names(zs(), aft)                       # once
assert "budget_zero" not in names(zs(now=T + 2 * H), {**aft, "last_run": T}), "off 2 h: no wake"
assert "budget_zero" in names(zs(now=T + 3 * H + 60), {**aft, "last_run": T})                # off more than 3 h
assert A.remember(aft, snap(), [], T + 5 * H)["zero_since"] is None                          # worker back on
assert A.may_run({"last_run": T}, T + 60, c) and len(c) and c["max_per_day"] == 8 and c["min_gap_min"] == 60.0     # caps unchanged
# the page: planned blocks under three dial settings, computed by the script
gvz = {"lanes": 0}
pg = A.brief(snap(), "t", [])
assert "WORK BLOCKS" in pg and pg.count("start share") == 3, pg
bl = lambda at, src: "\n".join(A.blocks({"view": {"kept": 0.0}, "now": T, "reset": T + 160 * H, "week": 1.0, "target": 100.0, "rates": {"base_h": 0.9, "cost": 0.7, "at": at, "source": src}}))
assert "not held on the estimate" in bl(T - 20 * H, "estimate") and "no block until the reset" not in bl(T - 20 * H, "estimate"), bl(T - 20 * H, "estimate")      # #3993
assert bl(T, "measured").count("no spare, no block until the reset") == 3
assert "on_share" in pg and "off_share" in pg                                            # listed as dials
# the agent cannot touch the budget 0, the target, the stops, the model or the effort
for nm in ("budget_zero", "week_goal", "governor_week_stop", "model", "effort"):
    assert A.apply_actions([{"type": "param", "name": nm, "value": 1, "hours": 1, "reason": "r"}], G.load(RUNS / "none"), T, None, {}, c)[1][0].startswith("refused"), nm
r_ = A.apply_actions([{"type": "param", "name": "on_share", "value": 0.9, "hours": 1, "reason": "r"}], G.load(RUNS / "none"), T, None, {}, c)[1]
assert r_[0].startswith("refused") and "between" in r_[0], r_
print("ok #3543")

# #3994 Acceptance 1: workers off for more than a day while the week budget remains -> ONE alarm to the orchestrator (GOV-WORKERS-OFF), again only after a day
assert c["off_alarm_h"] == 24.0
off = lambda now, week=40.0, **g: {**snap(now=now, week=week), "gv": {**snap()["gv"], "lanes": 0, "budget_zero": {"until": now + 9 * H}, **g}}
assert A.off_since({}, off(T)) == T and A.off_since({"off_since": T - 5 * H}, off(T)) == T - 5 * H      # the clock starts once and keeps running
assert A.off_since({"off_since": T - 5 * H}, snap(now=T)) is None                                     # workers on again: clock cleared
assert A.off_since({"off_since": T - 5 * H}, off(T, week=97.0)) is None                               # week budget used up (target 96): off is right
assert A.off_since({}, off(T, override={"mode": "lanes"})) is None                                    # the owner's own cap: not this alarm
assert A.off_alarm({"off_since": T - 23 * H}, T, c) == "" and "more than a day" in A.off_alarm({"off_since": T - 25 * H}, T, c)
assert "param set on_share" in A.off_alarm({"off_since": T - 25 * H}, T, c)                         # says what the orchestrator may do
assert A.off_alarm({"off_since": T - 49 * H, "off_alarmed": T - 3 * H}, T, c) == ""                  # not again within a day
assert A.off_alarm({"off_since": T - 49 * H, "off_alarmed": T - 25 * H}, T, c) != ""
for f in (A.STATE,):
    try: (RUNS / f).unlink()
    except OSError: pass
al = []; alarm3 = lambda *a: al.append(a)
mid = lambda now: {**off(now), "reset": T + 200 * H}      # #5529: earlier than the last 3 days of the week (there a few hours are enough)
A.tick(T, RUNS, {}, alarm3, spawn=lambda w: None, snap=mid(T))
A.tick(T + 20 * H, RUNS, {}, alarm3, spawn=lambda w: None, snap=mid(T + 20 * H))
assert not [x for x in al if x[0] == "GOV-WORKERS-OFF"], al                                      # 20 h: no alarm yet
A.tick(T + 25 * H, RUNS, {}, alarm3, spawn=lambda w: None, snap=mid(T + 25 * H))
got = [x for x in al if x[0] == "GOV-WORKERS-OFF"]
assert len(got) == 1 and "on_share" in got[0][2], al
A.tick(T + 26 * H, RUNS, {}, alarm3, spawn=lambda w: None, snap=mid(T + 26 * H))
assert len([x for x in al if x[0] == "GOV-WORKERS-OFF"]) == 1                                    # once a day
# Acceptance 4 (agent side): the agent's param action cannot reach the guardrails
for nm in ("week_stop", "owner_share", "target", "paid_cap"):
    assert A.apply_actions([{"type": "param", "name": nm, "value": 1, "hours": 1, "reason": "r"}], G.load(RUNS / "none"), T, None, {}, c)[1][0].startswith("refused"), nm
r_ = A.apply_actions([{"type": "param", "name": "off_share", "value": 0.09, "hours": 24, "reason": "workers off for days"},
                      {"type": "param", "name": "on_share", "value": 0.10, "hours": 24, "reason": "workers off for days"}], G.load(RUNS / "none"), T, None, {}, c)[1]
assert all(x.startswith("applied") for x in r_), r_
assert "workers off" in A.PROMPT.lower()                                                         # the page tells the agent about the long-off case
print("ok #3994 off alarm")
# #3994 Acceptance 3: the rule is written in the orchestrator's instructions
_o = (Path(__file__).resolve().parent.parent.parent / "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert "Budget pacing" in _o and "GOV-WORKERS-OFF" in _o and "on_share" in _o and "off_share" in _o and "Never changeable by you" in _o
print("ok #3994 rule written")

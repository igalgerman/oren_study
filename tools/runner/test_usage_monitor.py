"""#1227 usage hooks + monitor: the hook writes one numeric line and never text, fails open, has a switch; unknown < 5% check, red
alarm names one fix, daily report, one screen. Run: python3 tools/runner/test_usage_monitor.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, subprocess, sys
from pathlib import Path
import usage_monitor as M

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "usage_record.py"
def run_hook(ev, raw=None, **env):
    e = {**os.environ, **env}
    return subprocess.run([sys.executable, str(HOOK)], input=raw if raw is not None else json.dumps(ev), capture_output=True, text=True, env=e)
lines = lambda: [json.loads(l) for l in (Path(RUNS) / "usage_sessions.jsonl").read_text().splitlines()] if (Path(RUNS) / "usage_sessions.jsonl").exists() else []

# hook: numbers and labels only, no stdout, a secret in the transcript never reaches the record
tr = Path(RUNS) / "t.jsonl"
tr.write_text("\n".join(json.dumps(d) for d in [
    {"type": "user", "message": {"content": "SECRET-PROMPT-TEXT"}, "cwd": "/x/wt-7"},
    {"type": "assistant", "timestamp": "2026-11-29T10:00:00Z", "message": {"id": "m1", "model": "claude-sonnet-5-5", "content": [{"text": "SECRET-REPLY"}],
     "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 1000}}}]))
r = run_hook({"hook_event_name": "Stop", "session_id": "s1", "transcript_path": str(tr), "cwd": "/x/wt-7"})
assert r.returncode == 0 and r.stdout == "", r
(l,) = lines(); assert l["event"] == "Stop" and l["role"] == "#7 local" and l["model"] == "claude-sonnet-5-5" and l["context"] == 1010 and l["tokens"] > 0, l
assert "SECRET" not in (Path(RUNS) / "usage_sessions.jsonl").read_text()
# fails open on junk, and the two switches stop it
assert run_hook(None, raw="not json{").returncode == 0
assert run_hook({"session_id": "s2"}, OREN_USAGE_HOOKS="0").returncode == 0 and len(lines()) == 1
(Path(RUNS) / "usage_hooks.off").write_text(""); run_hook({"session_id": "s3"}); assert len(lines()) == 1
(Path(RUNS) / "usage_hooks.off").unlink()
# settings: the three events are registered
st = json.loads((HOOK.parents[1] / "settings.json").read_text())["hooks"]
assert all("usage_record.py" in json.dumps(st[e]) for e in ("SessionStart", "Stop", "SubagentStop")) and "PreToolUse" in st

# worktree: the hook writes to the MAIN checkout's tools/runner/.runs
import importlib.util, shutil
main = Path(RUNS) / "main"; wt = Path(RUNS) / "wt"; (main / ".git" / "worktrees" / "lane-9").mkdir(parents=True); wt.mkdir()
(wt / ".git").write_text(f"gitdir: {main}/.git/worktrees/lane-9\n")
spec = importlib.util.spec_from_file_location("ur", HOOK); ur = importlib.util.module_from_spec(spec); spec.loader.exec_module(ur)
assert ur.main_root(wt) == main and ur.main_root(main) == main
e = {k: v for k, v in os.environ.items() if k != "RUNNER_RUNS"}; hk = wt / ".claude" / "hooks"; hk.mkdir(parents=True)
shutil.copy(HOOK, hk / "usage_record.py"); (wt / "tools" / "runner").mkdir(parents=True)
shutil.copy(HOOK.parents[2] / "tools" / "runner" / "usage_entities.py", wt / "tools" / "runner")
subprocess.run([sys.executable, str(hk / "usage_record.py")], input=json.dumps({"hook_event_name": "Stop", "session_id": "w1"}), text=True, env=e)
assert (main / "tools" / "runner" / ".runs" / "usage_sessions.jsonl").exists() and not (wt / "tools" / "runner" / ".runs").exists()

# unknown share and the meter check
t = {"orchestrator": 600, "#5 local": 380, "other": 20}
assert M.unknown_pct(t) == 2.0 and M.meter_check(t, 4.0)[0]
ok, why = M.meter_check({"orchestrator": 90, "other": 10}, 4.0); assert not ok and "Fix:" in why
ok, why = M.meter_check({}, 3.0); assert not ok and "0 tokens" in why
assert M.meter_check({}, None)[0]

# totals use the highest reading per session
assert M.totals([{"session": "a", "role": "inbox", "tokens": 5}, {"session": "a", "role": "inbox", "tokens": 9}, {"session": "b", "role": "inbox", "tokens": 1}]) == {"inbox": 10}

# red alarm: one consumer over its limit (orchestrator 15%), else week pace; always one fix; none when fine
assert M.red_alarm({"orchestrator": 40, "#1 local": 60}) is None      # #1513: PC-hook tokens only: no per-role share alarm here (usage_entities.alarms has it)
a = M.red_alarm({"#1 local": 100}, {"week_projected": 120}); assert "week" in a and a.count("Fix:") == 1
assert M.red_alarm({"orchestrator": 10, "#1 local": 90}, {"week_projected": 90}) is None

# daily report: top 5, change since yesterday, last cut kept/not kept
now = 1_800_000_000
L = [{"ts": now - 2 * 86400 + 60 * i, "session": f"y{i}", "role": "orchestrator", "tokens": 50} for i in range(2)] + \
    [{"ts": now - 90000, "session": "p", "role": "orchestrator", "tokens": 50}, {"ts": now - 90000, "session": "q", "role": "#1 local", "tokens": 50}] + \
    [{"ts": now - 100, "session": "n", "role": "orchestrator", "tokens": 10}, {"ts": now - 100, "session": "m", "role": "#1 local", "tokens": 90}]
txt = M.report(L, [{"ts": now - 50000, "entity": "orchestrator", "promised_pct": 30}], now)
assert "orchestrator: 10%" in txt and "-" in txt and "Last cut (orchestrator)" in txt and txt.count("\n  ") <= 5, txt
assert "none recorded" in M.report(L, [], now) and "no records" in M.report([], [], now)

# the one screen: the six items, no model call (pure text from numbers)
hist = [{"at": now - 3600 * (3 - i), "week": 40 + i} for i in range(4)]
s = M.screen({"week_pct": 43, "week_reset": now + 40 * 3600}, hist, ["#1", "#2"], 3, (2, 5), now)
for k in ("Week used: 43.0%", "Use per hour: 1.0%/h (the week allows 1.4%/h)", "Runs out: after the reset", "#1, #2", "Waiting for the owner: 3", "Plan step: 2/5"): assert k in s, (k, s)
ro = [l for l in M.screen({"week_pct": 43, "week_reset": now + 90 * 3600}, [{"at": now - 3600 * (3 - i), "week": 40 + 5 * i} for i in range(4)], [], 0, None, now).splitlines() if l.startswith("Runs out:")][0]
assert ro not in ("Runs out: -", "Runs out: after the reset"), ro
assert "Plan step: -" in M.screen({}, [], [], 0, None, now)

# tick: writes the daily page once and sends the alarm once per 3 h; never raises
out = []
(Path(RUNS) / "usage_sessions.jsonl").write_text("".join(json.dumps({"ts": now - 10, "session": f"s{i}", "role": r, "tokens": 100}) + "\n" for i, r in enumerate(["orchestrator", "#1 local"])))
M.tick(tell=out.append, now=now); M.tick(tell=out.append, now=now + 60)
assert out == [], out      # #1513: no per-role share alarm from PC-hook tokens
gv = RUNS + "/governor.json"; Path(gv).write_text(json.dumps({"week_projected": 120})); M.tick(tell=out.append, now=now + 4 * 3600)
assert len(out) == 1 and "week is projected" in out[0], out; Path(gv).unlink()
assert (Path(RUNS) / "usage_daily.txt").exists()
# RED hooks: the week meter moved 4 points in 24 h and the hooks wrote no lines -> one alarm from tick()
H = [{"at": now - 3600 * (20 - 5 * i), "week": 10 + i} for i in range(5)]
assert abs(M.week_burn(H, now) - 4) < 1e-9 and M.week_burn(H[:1], now) is None and M.week_burn([{"at": now - 100, "week": 50}, {"at": now - 50, "week": 2}], now) == 0
(Path(RUNS) / "usage_sessions.jsonl").write_text(""); (Path(RUNS) / "usage_monitor.json").unlink()
(Path(RUNS) / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in H))
out = []; M.tick(tell=out.append, now=now)
assert len(out) == 1 and "RED hooks" in out[0] and "0 tokens" in out[0], out
# #1306 the one usage screen carries the split line (no model call); nothing extra when there is no split yet
_sp = "Split of the last 24 h (10.0 week points): system 6.0 (60%), owner's other sessions on this PC 2.0 (20%), outside this PC or not recorded 2.0 (20%, at least)"
_g = {"week_pct": 40.0, "week_reset": now + 3 * 86400}
assert M.screen(_g, [], [], 0, None, now, split=_sp).splitlines()[-1] == _sp and _sp not in M.screen(_g, [], [], 0, None, now)
import usage_split as _S
(Path(RUNS) / "usage_by_entity.json").write_text(json.dumps({"split": _S.compute([("orchestrator", 600, False), ("other", 200, False)], 8.0, 100.0, 4)}))
assert "system 6.0 (75%)" in M.live_screen(now).splitlines()[-1] and "owner's other sessions on this PC 2.0" in M.live_screen(now), M.live_screen(now)
print("ok")

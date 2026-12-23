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
# #3331: first_ctx = the FIRST assistant turn of the session itself (a sub-agent's sidechain turn and later turns never count); a SessionStart of a resumed
# session sees the old transcript (context = its last turn) but first_ctx stays the start-up size; a new session has no turn yet = 0
assert l["first_ctx"] == 1010, l
tr2 = Path(RUNS) / "t2.jsonl"
tr2.write_text("\n".join(json.dumps(d) for d in [
    {"type": "assistant", "isSidechain": True, "message": {"id": "s", "usage": {"input_tokens": 7}}},
    {"type": "assistant", "message": {"id": "a", "usage": {"input_tokens": 5, "cache_creation_input_tokens": 40000, "cache_read_input_tokens": 12000}}},
    {"type": "assistant", "message": {"id": "b", "usage": {"input_tokens": 5, "cache_read_input_tokens": 320000}}}]))
run_hook({"hook_event_name": "SessionStart", "session_id": "s9", "transcript_path": str(tr2), "source": "resume"})
run_hook({"hook_event_name": "SessionStart", "session_id": "s10", "transcript_path": str(Path(RUNS) / "none.jsonl"), "source": "startup"})
r9, r10 = [x for x in lines() if x["session"] in ("s9", "s10")]
assert r9["context"] == 320005 and r9["first_ctx"] == 52005 and r10["context"] == 0 and r10["first_ctx"] == 0, (r9, r10)
(Path(RUNS) / "usage_sessions.jsonl").write_text("\n".join(json.dumps(x) for x in lines() if x["session"] == "s1") + "\n")   # leave only the first record for the tests below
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

# #1812: a fake hook log through the REAL path (the hook -> classify_session with control_session_map -> totals -> unknown_pct).
# A hand-started inbox whose first prompt the hook does not know (an older prompt text) is 'unknown' until the watchdog's handoff adopt hook
# records it (recover.record_session, the same call watchdog.py wires); a local worker (wt-1614) is attributed by its worktree cwd (#955).
import re, handoff as HO, recover as RC
assert re.search(r"adopt=lambda role, sid, cwd: recover\.record_session\(R\.RUNS, role, sid, cwd\)", Path(__file__).with_name("watchdog.py").read_text(encoding="utf-8"))
r12 = Path(tempfile.mkdtemp(prefix="runs-1812-")); proj = r12 / "projects"
def sess(cwd, sid, first, tok, t=now - 300):
    p = HO.transcript_path(proj, cwd, sid); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(d) for d in [{"type": "user", "message": {"content": first}, "cwd": cwd},
        {"type": "assistant", "timestamp": "2026-12-03T10:00:00Z", "message": {"id": f"m-{sid}", "model": "claude-sonnet-5-5", "usage": {"input_tokens": tok}}}]))
    os.utime(p, (t, t)); return p
OLD = "INBOX-PROMPT-AS-IT-WAS-AT-THE-START"         # the role's prompt when the session was hand-started; the hook's known_prompts() no longer has it
s_in = sess("/w/main", "hand-inbox", OLD, 100_000)
s_or = sess("/w/main", "orch-sid", "ORCH-PROMPT-OLD", 80_000); RC.record_session(r12, "orchestrator", "orch-sid", "/w/main", model=("sonnet", "medium"))  # a normal start
s_wk = sess("C:/work/Oren_study/wt-1614", "worker-1614", "work on the issue", 50_000)
s_ow = sess("/home/owner/notes", "owner-own", "something else", 2_000)                                  # the owner's own session: really 'other'
def hook_share():
    (r12 / "usage_sessions.jsonl").unlink(missing_ok=True)
    for sid, p in (("hand-inbox", s_in), ("orch-sid", s_or), ("worker-1614", s_wk), ("owner-own", s_ow)):
        assert run_hook({"hook_event_name": "Stop", "session_id": sid, "transcript_path": str(p)}, RUNNER_RUNS=str(r12)).returncode == 0
    L12 = [json.loads(l) for l in (r12 / "usage_sessions.jsonl").read_text().splitlines()]
    return M.unknown_pct(M.totals(L12)), {l["session"]: l["role"] for l in L12}
u0, roles0 = hook_share()
assert roles0["hand-inbox"] == "other" and u0 > 5, ("before adopt the hand-started inbox is unknown", u0, roles0)
hit = HO.find_transcript("inbox", {}, proj, "/w/main", now, {"inbox": OLD}, __import__("usage_entities").classify)
assert hit == s_in, hit
RC.record_session(r12, "inbox", hit.stem, "/w/main")                                                    # the adopt call, as watchdog.handoff_tick passes it
u1, roles1 = hook_share()
assert roles1 == {"hand-inbox": "inbox", "orch-sid": "orchestrator", "worker-1614": "#1614 local", "owner-own": "other"}, roles1
assert u1 < 5, ("#1812: the unknown share must fall under 5%", u1)
# adopting keeps the stored model/effort of the role's last start (no false 'model not recorded -> ...' line at the next start)
RC.record_session(r12, "orchestrator", "orch-hand", "/w/main")
o = json.loads((r12 / "control_sessions.json").read_text())["orchestrator"]
assert (o["model"], o["effort"]) == ("sonnet", "medium") and o["session"] == "orch-hand" and "orch-sid" in o["history"], o
assert RC.record_session(r12, "orchestrator", "orch-new", "/w/main", model=("sonnet", "medium")) == "", "same model as before: no change line"

# #1285 cloud runs as proxy records: mapped from stats events, no model call
ev = lambda n, e, t, **k: {"ts": t, "issue": n, "event": e, **k}
T0 = now - 7200
ST = [ev(5, "start", T0), ev(5, "worker_done", T0 + 600), ev(5, "review_pass", T0 + 900, review_model="opus"), ev(5, "test_pass", T0 + 1080),
      ev(6, "start", T0), ev(6, "worker_done", T0 + 300), ev(6, "review_fix", T0 + 420), ev(6, "worker_done", T0 + 600)]
C = M.cloud_records(ST, T0 - 1)
assert C and all(r["proxy"] and r["origin"] == "cloud" and r["tokens"] > 0 and r["session"] and r["model"] and r["ts"] for r in C), C
assert {r["role"] for r in C} == {"#5 worker", "#5 reviewer", "#5 tester", "#6 worker", "#6 reviewer", "#6 fix"}, {r["role"] for r in C}   # never 'other'
assert {r["role"]: r["tokens"] for r in C}["#5 worker"] == 10 * 20000, C            # raw tokens (hook unit: no model weight)
assert M.unknown_pct(M.totals(C)) == 0
# totals, meter_check, the daily page count them
assert sum(M.totals(C).values()) == sum(r["tokens"] for r in C)
assert "Fix:" not in M.meter_check(M.totals(C), 4.0)[1] and M.meter_check(M.totals(C), None)[0]
assert "#5 worker" in M.report([dict(r, ts=now - 10) for r in C], [], now)
# no double count: a run with a hook record (#5 local) is not counted again; reading twice = same totals
H5 = [{"ts": T0 + 100, "session": "h5", "role": "#5 local", "tokens": 777, "event": "Stop"}]
D = M.merge_cloud(H5, ST, T0 - 1)
assert not any(r["role"].startswith("#5 ") and r.get("proxy") for r in D) and sum(1 for r in D if r.get("proxy")) == 3, D
assert M.totals(M.merge_cloud(H5, ST, T0 - 1)) == M.totals(D) and M.totals(M.merge_cloud(D, ST, T0 - 1)) == M.totals(D)
# meter_check says the estimated share, same token unit
hook_t, tot_t = {"#1 local": 750}, {"#1 local": 750, "#5 worker": 250}
okp, txt = M.meter_check(tot_t, 4.0, proxy=250); assert okp and "25% estimated (proxy" in txt and "raw tokens" in txt, txt
assert "estimated" not in M.meter_check(hook_t, 4.0)[1]
# a missing or broken stats file changes nothing and raises nothing
assert M.cloud_records([], 0) == [] and M.cloud_records([{"ts": "x", "issue": 1, "event": "start"}, {"junk": 1}, "str", None], 0) == []
assert M.merge_cloud(H5, None, 0) == H5
rb = Path(tempfile.mkdtemp(prefix="runs-1285-")); (rb / "stats.jsonl").write_text("not json\n{broken")
assert M.records_with_cloud(0, runs=rb) == [] and M.records_with_cloud(0, runs=rb / "nope") == []
# tick uses them: only cloud runs, the meter moved -> no 'hooks recorded 0 tokens' alarm
(Path(RUNS) / "usage_sessions.jsonl").write_text(""); (Path(RUNS) / "usage_monitor.json").unlink()
(Path(RUNS) / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ST))
out = []; M.tick(tell=out.append, now=now); assert all("hooks recorded 0 tokens" not in o for o in out) and all("ZERO-TOKEN-RUNS" in o for o in out), out      # #4337: these fixture runs carry no tokens: only the named zero-token alarm may speak
# #2051 real tokens per cloud run: parse, stat() writes the fields, the daily page shows them, a run line without them fails
import runner as R, run_tokens as RT
assert M.parse_tokens(["x", "TOKENS: input=10 output=5 cache_read=900\nRESULT: DONE"]) == {"input": 10, "output": 5, "cache_read": 900} and M.parse_tokens(["nothing"]) is None
R.RUNS = Path(tempfile.mkdtemp(prefix="runs-2051-"))
R.stat(7, "pack", "start"); R.note_tokens(7, "worker", ["TOKENS: input=100 output=50 cache_read=850"])
R.stat(7, "pack", "worker_done", where="remote"); R.stat(7, "pack", "review_pass"); R.stat(7, "pack", "merged")
E = [json.loads(l) for l in (R.RUNS / "stats.jsonl").read_text().splitlines()]
import run_facts as RF; assert not RF.missing_facts(E), RF.missing_facts(E)      # #4086: replaces missing_token_lines (role, tokens, harness, model, effort)
wd = next(e for e in E if e["event"] == "worker_done"); assert (wd["role"], wd["input"], wd["output"], wd["cache_read"]) == ("worker", 100, 50, 850), wd
rp = next(e for e in E if e["event"] == "review_pass"); assert rp["role"] == "reviewer" and rp["cache_read"] == 0   # unreported = 0, still present
assert "role" not in E[0] and "role" not in E[-1]
assert RF.missing_facts([{"event": "worker_done", "issue": 1, "ts": 1}]) and RF.missing_facts([{"event": "test_fail", "role": "tester", "input": 1, "output": 1}])
rep = M.report([], [], now=__import__("time").time(), events=E)
assert "Tokens per merged issue: 1k avg over 1 issues" in rep and "worker: 1 runs, cache-read 85%, avg context 1k" in rep, rep
tt = Path(RUNS) / "tr.jsonl"
tt.write_text("\n".join(json.dumps(d) for d in [{"type": "assistant", "message": {"id": "a", "usage": {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 3}}},
    {"type": "assistant", "message": {"id": "a", "usage": {"input_tokens": 1, "output_tokens": 4, "cache_read_input_tokens": 3}}},
    {"type": "assistant", "message": {"id": "b", "usage": {"input_tokens": 5, "output_tokens": 6, "cache_read_input_tokens": 7, "cache_creation_input_tokens": 10}}}]))
assert RT.line(tt) == "TOKENS: input=16 output=10 cache_read=10", RT.line(tt)
# #2051 fix: the tester and fix runs report too; a new start drops stale numbers
R.note_tokens(8, "tester", ["TOKENS: input=1 output=2 cache_read=3"]); R.note_tokens(8, "fix", ["TOKENS: input=4 output=5 cache_read=6"])
R.stat(8, "pack", "fix_done"); R.stat(8, "pack", "test_pass")
E2 = [json.loads(l) for l in (R.RUNS / "stats.jsonl").read_text().splitlines() if '"issue": 8' in l]
assert (E2[0]["role"], E2[0]["input"], E2[0]["output"], E2[0]["cache_read"]) == ("fix", 4, 5, 6), E2
assert (E2[1]["role"], E2[1]["input"], E2[1]["output"], E2[1]["cache_read"]) == ("tester", 1, 2, 3), E2
R.note_tokens(8, "worker", ["TOKENS: input=9 output=9 cache_read=9"]); R.stat(8, "pack", "start"); R.stat(8, "pack", "worker_done")
assert json.loads((R.RUNS / "stats.jsonl").read_text().splitlines()[-1])["input"] == 0
assert "TOKENS:" in R.remote_fix_prompt(8, "x") and "TOKENS:" in R.TOKEN_NOTE
# #2051 reopened (only 166 of 790 runs had tokens): the line is found whatever the model wrapped it in; the session's own transcript is read
# (by CLAUDE_CODE_SESSION_ID, with its sub-agents); a coverage line says how many runs reported
for body in ["TOKENS: input=1,200 output=5 cache_read=900", "`TOKENS: input=1200 output=5 cache_read=900`", "- **TOKENS**: input=1200, output=5, cache_read=900", "TOKENS: cache_read=900 input=1200 output=5", "x\nTOKENS: input=1_200 output=5 cache-read=900 (RESULT: DONE)"]:
    assert M.parse_tokens([body]) == {"input": 1200, "output": 5, "cache_read": 900}, body
assert M.parse_tokens(["TOKENS: input=1 output=2"]) is None and M.parse_tokens(["tokens used: 5"]) is None
import os
proj = Path(tempfile.mkdtemp(prefix="proj-2051-")); (proj / "-w").mkdir(); (proj / "-w" / "sess1" / "subagents").mkdir(parents=True)
u = lambda i, o, c: json.dumps({"type": "assistant", "message": {"id": f"m{i}{o}", "usage": {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": c}}})
(proj / "-w" / "sess1.jsonl").write_text(u(1, 2, 3)); (proj / "-w" / "sess1" / "subagents" / "agent-a.jsonl").write_text(u(10, 20, 30))
(proj / "-w" / "other.jsonl").write_text(u(500, 500, 500))        # newer, another session: must not be read when the id is known
os.utime(proj / "-w" / "sess1.jsonl", (1, 1))
assert RT.session_files(proj, "sess1") == [proj / "-w" / "sess1.jsonl", proj / "-w" / "sess1" / "subagents" / "agent-a.jsonl"], RT.session_files(proj, "sess1")
assert RT.line(None, root=proj, sid="sess1") == "TOKENS: input=11 output=22 cache_read=33", RT.line(None, root=proj, sid="sess1")
assert RT.line(None, root=proj, sid="").startswith("TOKENS: input=500"), "no id: the newest main transcript (a sub-agent file is never the 'newest')"
(proj / "-w" / "sess1" / "subagents" / "agent-b.jsonl").write_text(u(1, 1, 1)); os.utime(proj / "-w" / "sess1" / "subagents" / "agent-b.jsonl", (2e9, 2e9))
assert RT.newest(proj) == proj / "-w" / "other.jsonl" or RT.newest(proj).name != "agent-b.jsonl"
# coverage: reported runs of the total, per role; a run line that reported nothing is counted as a gap
cov = M.token_coverage([{"event": "worker_done", "role": "worker", "input": 5, "output": 1, "cache_read": 0, "ts": 5, "issue": 1, "where": "remote"},
                        {"event": "worker_done", "role": "worker", "input": 0, "output": 0, "cache_read": 0, "ts": 6, "issue": 2},
                        {"event": "review_pass", "role": "reviewer", "input": 0, "output": 0, "cache_read": 0, "ts": 7, "issue": 2},
                        {"event": "merged", "ts": 8, "issue": 2}])
assert cov == "Token coverage: 1 of 3 runs reported (33%); worker 1/2, reviewer 0/1", cov
assert "Token coverage: 1 of 3 runs reported" in M.report([], [], now=__import__("time").time(), events=[{"event": "worker_done", "role": "worker", "input": 5, "output": 1, "cache_read": 0, "ts": __import__("time").time(), "issue": 1}, {"event": "worker_done", "role": "worker", "input": 0, "output": 0, "cache_read": 0, "ts": __import__("time").time(), "issue": 2}, {"event": "review_pass", "role": "reviewer", "input": 0, "output": 0, "cache_read": 0, "ts": __import__("time").time(), "issue": 2}])
# the reviewer's TOKENS line may sit in its own comment beside the VERDICT (review_status hands over the round's comments, test_remote.py)
R.RUNS = Path(tempfile.mkdtemp(prefix="runs-2051b-")); R.note_tokens(9, "reviewer", ["TOKENS: input=7 output=8 cache_read=9", "VERDICT: PASS"]); R.stat(9, "pack", "review_pass")
assert json.loads((R.RUNS / "stats.jsonl").read_text().splitlines()[-1])["input"] == 7
# #2051: the 90% target for 2 days in a row, per role, cloud runs only; a role below it says why (a local run carries a total only)
T0 = 1_800_000_000
def rl(ts, role, ok, where="remote"): return {"event": {"worker": "worker_done", "reviewer": "review_pass"}[role], "role": role, "ts": ts, "issue": 1, "where": where,
                                                 "input": 5 if ok else 0, "output": 1 if ok else 0, "cache_read": 0}
good = [rl(T0 - 3600 * h, "worker", True) for h in (2, 30)] + [rl(T0 - 3600 * h, "reviewer", True) for h in (3, 31)]
t = M.coverage_target(good, T0); assert "worker 100%/100% met" in t and "reviewer 100%/100% met" in t and "2 days in a row" in t, t
bad = good + [rl(T0 - 3600 * 5, "reviewer", False)] + [rl(T0 - 3600 * 6, "worker", False, "local")]       # today: reviewer 1 of 2; the local worker run is left out of the cloud count
t = M.coverage_target(bad, T0); assert "reviewer 50%/100% NOT met" in t and "worker 100%/100% met" in t and "local runs carry a total only" in t, t
assert "no runs" in M.coverage_target([], T0)
assert "Token coverage target" in M.report([], [], now=T0, events=bad)
# #2051: a run that made no model call (`via`) is not a miss
t = M.coverage_target(good + [dict(rl(T0 - 3600 * 5, "reviewer", False), via=v) for v in ("credit", "script", "none")], T0); assert "reviewer 100%/100% met" in t, t
# #2051: a role under target says why in the same line; a met role gives no reason
t = M.coverage_target(good + [dict(rl(T0 - 3600 * 5, "reviewer", False), issue=12)], T0)
assert "reviewer 50%/100% NOT met (1 run without tokens: #12 review_pass)" in t and "worker 100%/100% met," in t and "\n" not in t, t
t = M.coverage_target(good + [dict(rl(T0 - 3600 * h, "reviewer", False), issue=20 + h) for h in (5, 6, 7, 32, 33)], T0)
assert "NOT met (5 runs without tokens: #" in t and t.count(" review_pass") == 3, t
t = M.coverage_target([rl(T0 - 3600, "worker", True, "local")], T0); assert "worker -/- NOT met (no cloud runs)" in t, t

# #4829: a 0-token short resume (zero row) is no cloud record; parent-folder sessions become inspector / owner-session records
Z = [ev(8, "start", T0), dict(ev(8, "worker_done", T0 + 30), input=0, output=0, cache_read=0)]
import usage_entities as UE4829
assert [r for r in UE4829.cloud_rows(Z, T0 - 1) if r.get("zero")], "fixture must produce a zero row"
assert M.cloud_records(Z, T0 - 1) == [], M.cloud_records(Z, T0 - 1)
UE4829.PARENT_NAME = "oren_study"; rt = __import__("time").time(); pf = Path(tempfile.mkdtemp(prefix="parent-4829-"))
def asst(t, mid, out): return json.dumps({"type": "assistant", "timestamp": t, "cwd": "C:/work/Oren_study", "message": {"id": mid, "model": "opus", "usage": {"input_tokens": 10, "output_tokens": out}}}) + "\n"
def user(txt): return json.dumps({"type": "user", "cwd": "C:/work/Oren_study", "message": {"content": txt}}) + "\n"
(pf / "insp.jsonl").write_text(user("hand typed restart text") + asst(rt - 60, "a", 100) + asst(rt - 30, "b", 200), encoding="utf-8")
(pf / "control_sessions.json").write_text(json.dumps({"inspector": {"session": "insp", "history": []}}), encoding="utf-8")
(pf / "chat.jsonl").write_text(user("hello, a hand typed chat") + asst(rt - 20, "c", 50), encoding="utf-8")
PR = {r["session"]: r for r in M.parent_records(rt - 86400, pf, runs=pf)}
assert PR["insp"]["role"] == "inspector" and PR["insp"]["tokens"] == 320 and PR["chat"]["role"] == "owner-session" and PR["chat"]["tokens"] == 60, PR
assert M.parent_records(0, pf / "nope") == [] and M.totals(PR.values()) == {"inspector": 320, "owner-session": 60}
print("usage_monitor 4829 ok")
print("ok")

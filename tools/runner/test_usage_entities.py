"""#708 usage per entity: transcript parsing (numeric fields only), cloud proxy rows, week-share math, alarms, no content leak.
Run: python3 tools/runner/test_usage_entities.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, sys, re
from pathlib import Path
import usage_entities as U

SECRET = "TOP-SECRET-MESSAGE-CONTENT"
T0 = 1_800_000_000
import time
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
KNOWN = {"orchestrator": "Read ORCHESTRATOR.md and continue as the orchestrator.", "inbox": "You are the INBOX of the Oren"}

def asst(t, mid, model, inp, out, cr=0, cc=0, effort="high"):
    return {"type": "assistant", "timestamp": iso(t), "effort": effort,
            "message": {"id": mid, "model": model, "content": [{"type": "text", "text": SECRET}],
                        "usage": {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cc}}}
def user(text): return {"type": "user", "message": {"role": "user", "content": text}}
def write(p, lines): Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text("\n".join(json.dumps(l) for l in lines) + "\n", encoding="utf-8")

# --- (1) fixture: orchestrator session (two lines share one message.id) + one sub-agent file ---
root = Path(tempfile.mkdtemp(prefix="proj-")); sess = root / "C--work-x" / "s1.jsonl"
write(sess, [user("Read ORCHESTRATOR.md and continue as the orchestrator. Open /lanes " + SECRET),
             asst(T0, "m1", "claude-opus-5-5", 100, 50, cr=1000), asst(T0, "m1", "claude-opus-5-5", 100, 50, cr=1000),   # same id: once
             asst(T0 + 5, "m2", "claude-sonnet-5-5", 10, 20)])
write(root / "C--work-x" / "s1" / "subagents" / "agent-a.jsonl", [asst(T0 + 6, "s1", "", 40, 10)])
(root / "C--work-x" / "s1" / "subagents" / "agent-a.meta.json").write_text(json.dumps({"model": "claude-haiku-5-5", "agentType": "Explore"}))
first, rows = U.parse_transcript(sess)
assert len(rows) == 2 and rows[0]["tokens"] == 100 + 50 + 0.1 * 1000 and rows[0]["effort"] == "high", rows
assert U.classify(first, KNOWN) == "orchestrator" and U.classify("hello", KNOWN) == "other" and U.classify(KNOWN["inbox"] + " more", KNOWN) == "inbox"
raw = U.transcript_rows(root, 0, KNOWN)
assert sorted({r["entity"] for r in raw}) == ["orchestrator", "orchestrator/sub:Explore"], raw
assert [r["model"] for r in raw if "sub" in r["entity"]] == ["claude-haiku-5-5"]    # model from the .meta.json

# --- (2) table + week math on fixed numbers ---
fix = [{"entity": "orchestrator", "model": "sonnet", "effort": "", "tokens": 600, "ts": 1},
       {"entity": "inbox", "model": "opus", "effort": "", "tokens": 200, "ts": 1},          # 400 units
       {"entity": "governor", "model": "haiku", "effort": "", "tokens": 400, "ts": 1}]      # 20 units
tab = U.build(fix, 10.0)            # total 1020 units; the week burned 10% in the period
by = {r["entity"]: r for r in tab}
assert abs(by["orchestrator"]["day_pct"] - 58.82) < 0.01 and abs(by["orchestrator"]["week_pct"] - 5.882) < 0.001, by
assert U.build(fix, None)[0]["week_pct"] is None
assert U.week_burn([{"at": 100, "week": 20}, {"at": 200, "week": 26}], 300) == 6 and U.week_burn([{"at": 100, "week": 90}, {"at": 200, "week": 3}], 300) == 3
assert U.week_burn([{"at": 100, "pct": 5}], 300) is None
assert U.usage_line(tab, 2).startswith("USAGE: orchestrator 59% · inbox 39%")

# --- (3) cloud run -> proxy rows by run-minutes, per issue and model ---
ev = [{"ts": 1000, "issue": 7, "lane": "pack", "event": "start", "model": "opus"}, {"ts": 1000 + 600, "issue": 7, "lane": "pack", "event": "worker_done"},
      {"ts": 1000 + 900, "issue": 7, "lane": "pack", "event": "review_pass"}, {"ts": 1000 + 960, "issue": 7, "lane": "pack", "event": "merged"}]
cr = U.cloud_rows(ev, 0)
assert [(r["entity"], r["minutes"], r["proxy"]) for r in cr if not r.get("merged")] == [("#7 worker", 10.0, True), ("#7 reviewer", 5.0, True)], cr
assert cr[0]["tokens"] == 10 * U.PROXY_TOK_PER_MIN * 2 and cr[0]["model"] == "opus" and cr[0]["issue"] == 7
ct = U.build(cr, 10.0); assert all(r.get("proxy") for r in ct) and ct[0]["minutes"] == 10.0
assert any(r["entity"] == "#7 merged" and r["merged_per_week_pct"] for r in ct)

# #1654: a resolve run ends at its own resolve_done (not at the next event hours later) and never counts more than the resolve wait; the
# tester row carries the tester's own model (tester_model), never the worker's (an Opus worker with a T2 tester is a Sonnet tester row)
ev2 = [{"ts": 1000, "issue": 8, "event": "start", "model": "opus"}, {"ts": 1600, "issue": 8, "event": "worker_done"}, {"ts": 1900, "issue": 8, "event": "review_pass"},
       {"ts": 2500, "issue": 8, "event": "test_pass", "level": "T2", "model": "opus", "tester_model": "sonnet"},
       {"ts": 3000, "issue": 8, "event": "resolve", "model": "opus"}, {"ts": 3000 + 12 * 60, "issue": 8, "event": "resolve_done"},
       {"ts": 3000 + 5 * 3600, "issue": 8, "event": "merged"}]
rr = {r["entity"]: r for r in U.cloud_rows(ev2, 0) if not r.get("merged")}
assert rr["#8 resolve"]["minutes"] == 12.0, rr["#8 resolve"]                       # the real run, not 5 h to the merge
assert rr["#8 tester"]["model"] == "sonnet", rr["#8 tester"]                       # not the worker's opus
ev3 = [{"ts": 3000, "issue": 9, "event": "resolve", "model": "sonnet"}, {"ts": 3000 + 5 * 3600, "issue": 9, "event": "merged"}]   # a watchdog round: no end event
assert [r["minutes"] for r in U.cloud_rows(ev3, 0) if r["entity"] == "#9 resolve"] == [U.RESOLVE_CAP_MIN], "capped at the resolve wait"
assert U.RESOLVE_CAP_MIN == __import__("conflicts").RESOLVE_WAIT_MIN
# #1340: the reviewer row carries the reviewer's real model (review_model); old rows without it stay Opus
ev4 = [{"ts": 1000, "issue": 10, "event": "start", "model": "sonnet"}, {"ts": 1600, "issue": 10, "event": "worker_done"},
       {"ts": 1900, "issue": 10, "event": "review_pass", "review_model": "sonnet"}, {"ts": 2500, "issue": 10, "event": "test_pass", "level": "T3", "tester_model": "sonnet"},
       {"ts": 3000, "issue": 11, "event": "start", "model": "sonnet"}, {"ts": 3600, "issue": 11, "event": "worker_done"}, {"ts": 3900, "issue": 11, "event": "review_pass"}]
r4 = {r["entity"]: r for r in U.cloud_rows(ev4, 0)}
assert r4["#10 reviewer"]["model"] == "sonnet" and r4["#10 tester"]["model"] == "sonnet" and r4["#11 reviewer"]["model"] == "opus", r4
import inspect, runner as _R
_src = inspect.getsource(_R.process_locked); assert ".test_fields(n, tester_model(level))" in _src and '"resolve_done"' in _src

# #2875: measured cloud burn. Real tokens count (not run-minutes); a fix round is a fix, not review time; a credit or script review used no plan;
# a run without numbers counts the median of its role's measured runs
T = lambda ts, n, ev, **k: {"ts": ts, "issue": n, "event": ev, **k}
ev5 = [T(1000, 12, "start"), T(1600, 12, "worker_done", input=1000, output=100, cache_read=10000),
       T(9000, 12, "review_fix", input=200, output=100, cache_read=0, review_model="opus"),
       T(9600, 12, "fix_done", input=500, output=0, cache_read=0), T(9900, 12, "review_pass", via="credit"),
       T(1000, 13, "start"), T(1600, 13, "worker_done"), T(1900, 13, "review_fix", via="script"),
       T(1000, 14, "start"), T(1600, 14, "worker_done"), T(5000, 14, "review_pass")]
r5 = [r for r in U.cloud_rows(ev5, 0) if not r.get("merged")]
by5 = {r["entity"]: r for r in r5}
assert by5["#12 worker"]["tokens"] == 2100 and by5["#12 worker"]["measured"], by5["#12 worker"]
assert by5["#12 reviewer"]["tokens"] == 300 * 2 and by5["#12 fix"]["tokens"] == 500 and "#13 reviewer" not in by5, by5
assert [r["entity"] for r in r5].count("#12 reviewer") == 1                                    # the credit review added nothing
assert by5["#14 reviewer"]["tokens"] == 600 and not by5["#14 reviewer"]["measured"]            # the role's median, not 57 minutes of waiting
assert by5["#13 worker"]["tokens"] == 2100

# #4804: a resume start of 1 minute or less that reported 0 tokens is booked 0 and is not a median sample; a long run with no token keys keeps the median;
# an approver run (review_log, no TOKENS line) is booked at the reviewer median as an estimate
ev6 = [T(1000, 21, "start"), T(1600, 21, "worker_done", input=1000, output=100, cache_read=10000),
       T(1000, 22, "start"), T(1040, 22, "worker_done", input=0, output=0, cache_read=0),
       T(1000, 23, "start"), T(1600, 23, "worker_done"),
       T(1000, 24, "start"), T(1040, 24, "worker_done"),
       T(1700, 21, "review_pass", input=200, output=100, cache_read=0, review_model="opus")]
r6 = {r["entity"]: r for r in U.cloud_rows(ev6 + [T(1800, 21, "merged")], 0, [{"ts": 1500, "pr": 5, "kind": "approver"}, {"ts": 1500, "pr": 5, "kind": "review"}]) if not r.get("merged")}
assert r6["#22 worker"]["tokens"] == 0 and r6["#22 worker"]["zero"], r6["#22 worker"]          # phantom resume: 0, not the median
assert r6["#23 worker"]["tokens"] == 2100 and not r6["#23 worker"]["measured"], r6["#23 worker"]   # 10 min, no TOKENS line: median of measured
assert r6["#24 worker"]["tokens"] == 2100                                                       # no token keys at all: today's rule
assert r6["#21 worker"]["tokens"] == 2100                                                       # the measured run is the only sample (zero run did not lower it)
assert r6["PR5 approver"]["tokens"] == r6["#21 reviewer"]["tokens"] == 600 and r6["PR5 approver"]["estimate"] and len([k for k in r6 if "approver" in k]) == 1
assert not [r for r in U.cloud_rows(ev6, 0) if r["role"] == "approver"]                         # no approver lines given: none
# #4840: an approver run whose approver_done row (same PR + head) carries its TOKENS line is booked with those real tokens (measured, no estimate)
H = "a" * 40
apv = [{"ts": 1500, "pr": 5, "head": H, "kind": "approver"}, {"ts": 1600, "pr": 5, "head": H, "kind": "approver_done", "verdict": "approve", "tokens": {"input": 10, "output": 20, "cache_read": 1000}},
       {"ts": 1500, "pr": 6, "head": "b" * 40, "kind": "approver"}, {"ts": 1650, "pr": 6, "head": "b" * 40, "kind": "approver_done", "verdict": "reject"}]
r7 = {r["entity"]: r for r in U.cloud_rows(ev6, 0, apv)}
assert r7["PR5 approver"]["tokens"] == U.run_units({"input": 10, "output": 20, "cache_read": 1000}, "opus") and r7["PR5 approver"]["measured"] and not r7["PR5 approver"]["estimate"], r7["PR5 approver"]
assert r7["PR6 approver"]["tokens"] == 600 and r7["PR6 approver"]["estimate"], r7["PR6 approver"]          # done row without tokens: the median estimate as before
assert len([k for k in r7 if "approver" in k]) == 2                                                       # an approver_done row is no second run
r8 = [r for r in U.cloud_rows([], 0, apv[:2]) if r["role"] == "approver"]
assert len(r8) == 1 and r8[0]["measured"], r8                                                             # real tokens need no reviewer median

# --- (4) alarms: thresholds, 3 h repeat ---
rows_a = [{"entity": "orchestrator", "day_pct": 16.0, "week_pct": 1, "issue": None}, {"entity": "inbox", "day_pct": 10.5, "week_pct": 1, "issue": None},
          {"entity": "inspector", "day_pct": 9.0, "week_pct": 1, "issue": None}, {"entity": "governor", "day_pct": 3.5, "week_pct": 0.3, "issue": None},
          {"entity": "#9 worker", "day_pct": 30, "week_pct": 5.5, "issue": 9}, {"entity": "#9 fix", "day_pct": 1, "week_pct": 0.2, "issue": 9},
          {"entity": "#10 worker", "day_pct": 5, "week_pct": 4.0, "issue": 10}]
t, sent = U.alarms(rows_a, {}, T0)
keys = set(sent); assert keys == {"orchestrator", "inbox", "governor", "#9"}, keys
assert all("ENTITY" in x and "Fix:" in x and "%" in x for x in t) and len(t) == 4
t2, sent2 = U.alarms(rows_a, sent, T0 + 3 * 3600 - 1); assert t2 == [] and sent2 == sent
t3, _ = U.alarms(rows_a, sent, T0 + 3 * 3600); assert len(t3) == 4
assert U.alarms([{"entity": "orchestrator", "day_pct": 15.0, "week_pct": None, "issue": None}], {}, T0)[0] == []     # not above the limit

# --- #1353: the alarm is soft: it asks for a handoff + restart at a quiet moment, never to stop serving the owner
for x in U.alarms(rows_a, {}, T0)[0]:
    if x.startswith(("ENTITY orchestrator", "ENTITY inbox")):
        assert "quiet moment" in x and "serving the owner" in x and "automatic" in x, x
        assert not re.search(r"\b(stop|idle|no extra)\b", x, re.I), x
# --- (5) tick: writes the file, tells + owner push once, and no message content anywhere in the output ---
tolds, tgs = [], []
for f in root.rglob('*.jsonl'): os.utime(f, (T0, T0))
(U.RUNS).mkdir(exist_ok=True)
(U.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in [{"at": T0 - 3600, "week": 10}, {"at": T0, "week": 30}]))
tb = U.tick(tell=tolds.append, log=print, now=T0 + 10, send=tgs.append, root=root, known=KNOWN)
assert tolds and tolds == tgs and "orchestrator" in tolds[0], tolds           # 100% of the day is the orchestrator (> 15%)
n_told = len(tolds); U.tick(tell=tolds.append, log=print, now=T0 + 20, send=tgs.append, root=root, known=KNOWN); assert len(tolds) == n_told   # not again within 3 h
out = (U.RUNS / U.OUT_NAME).read_text(encoding="utf-8"); d = json.loads(out)
assert set(d) == {"day", "rows", "roles", "sessions", "split", "attention", "at"} and d["rows"] and d["attention"]
assert SECRET not in out and "ORCHESTRATOR.md" not in out and SECRET not in "".join(tolds) and "content" not in out
U.record_headless("governor", "haiku", {"input_tokens": 5, "output_tokens": 1}, 0.01, now=T0)
assert SECRET not in (U.RUNS / "usage_headless.jsonl").read_text() and U.headless_rows(0)[0]["entity"] == "governor"
assert "Usage per entity" in U.text(d) and "NEEDS-ATTENTION" in U.text(d)
# --- (6) headless claude -p calls: --output-format json -> one row per call, reply text returned, plain output untouched ---
import subprocess, ai_observer as AO, nightly as NG
(U.RUNS / "usage_headless.jsonl").unlink()
reply = json.dumps({"type": "result", "result": "OBSERVER: " + SECRET, "total_cost_usd": 0.02, "usage": {"input_tokens": 100, "output_tokens": 20}})
class P:  returncode, stderr, stdout = 0, "", reply
AO.RUN = lambda *a, **k: P
assert "--output-format" in AO.command() and "--output-format" in NG.command()
ok, txt = AO.ask_claude("x"); assert ok and txt == "OBSERVER: " + SECRET
hr = U.headless_rows(0); assert len(hr) == 1 and hr[0]["entity"] == "observer" and hr[0]["tokens"] == 120 and SECRET not in (U.RUNS / "usage_headless.jsonl").read_text()
NG.RUN = AO.RUN; assert NG.ask_claude("x")[0] and {r["entity"] for r in U.headless_rows(0)} == {"observer", "retro"}
assert U.unwrap("plain text", "observer") == "plain text" and len(U.headless_rows(0)) == 2
g = U.build(U.headless_rows(0) + [{"entity": "governor", "model": "haiku", "effort": "", "tokens": 5000, "ts": T0}], None)   # a governor row appears in the table
assert any(r["entity"] == "governor" for r in g)
# prefix match needs a real length
assert U.classify("Read", KNOWN) == "other" and U.classify("Read ORCHESTRATOR.md and continue", KNOWN) == "orchestrator"
# --- #850 by_session: shares, week None, subagent rows count for the parent, tiny sessions dropped, compute() has sessions ---
assert all(r["session"] == "s1" for r in raw), raw    # the subagent file counts for its parent session
bs_rows = [{"entity": "inspector", "model": "sonnet", "tokens": 600, "session": "a"}, {"entity": "inspector/sub:Explore", "model": "sonnet", "tokens": 300, "session": "a"},
           {"entity": "inbox", "model": "opus", "tokens": 50, "session": "b"}, {"entity": "other", "model": "sonnet", "tokens": 0.05, "session": "c"},
           {"entity": "governor", "model": "sonnet", "tokens": 50}]
bs = U.by_session(bs_rows, 10.0)
assert sorted(bs) == ["a", "b"] and bs["a"]["entity"] == "inspector" and abs(bs["a"]["day_pct"] - 900 / 1050.05 * 100) < 0.01, bs
assert abs(bs["a"]["week_pct"] - bs["a"]["day_pct"] * 0.1) < 0.001 and abs(bs["b"]["day_pct"] - 100 * 100 / 1050.05) < 0.01
assert all(v["week_pct"] is None for v in U.by_session(bs_rows, None).values())
assert "sessions" in U.compute(now=T0 + 10, root=root, known=KNOWN) and "s1" in U.compute(now=T0 + 10, root=root, known=KNOWN)["sessions"]
# --- #955: a hand-started inspector (no known prompt, no --name) is attributed by its live tab / cwd; sub-agents follow the parent ---
terms = [{"name": "", "state": "live", "where": "Oren control / inspector", "cwd": "C:\\work\\Oren_study\\"},
         {"name": "x", "state": "live", "where": "Oren control / executor", "cwd": "/home/x/exec"},
         {"name": "", "state": "live", "where": "Oren control / inbox", "cwd": "/shared"}, {"name": "", "state": "live", "where": "Oren control / executor", "cwd": "/shared"}]
hints = U.terminal_hints(terms)
assert hints == {"c:/work/oren_study": "inspector", "/home/x/exec": "executor"}, hints      # '/shared' is two roles: left out
assert U.classify_session("some hand typed prompt", KNOWN, cwd="C:/work/Oren_study", hints=hints) == "inspector"
assert U.classify_session("hi", KNOWN, title="oren-executor") == "executor" and U.classify_session("hi", KNOWN, cwd="/shared", hints=hints) == "other"
U.PARENT_NAME = "oren_study"      # #4829: the checkout folder name differs per machine (CI, worktrees)
root2 = Path(tempfile.mkdtemp(prefix="proj2-")); s2 = root2 / "p" / "h1.jsonl"
write(s2, [{"type": "agent-name", "agentName": "x"}, {**user("hand typed " + SECRET), "cwd": "C:/work/Oren_study"}, asst(T0, "n1", "claude-opus-5-5", 1000, 0)])
write(root2 / "p" / "h2.jsonl", [{**user("something else"), "cwd": "/elsewhere"}, asst(T0, "n2", "claude-sonnet-5-5", 10, 0)])
write(root2 / "p" / "h1" / "subagents" / "agent-a.jsonl", [asst(T0 + 1, "n3", "claude-fable-5-2", 500, 0)])
(root2 / "p" / "h1" / "subagents" / "agent-a.meta.json").write_text(json.dumps({"agentType": "Explore"}))
r2 = U.transcript_rows(root2, 0, KNOWN, hints)
assert sorted({r["entity"] for r in r2}) == ["inspector", "inspector/sub:Explore", "other"], r2
assert sorted({r["entity"] for r in U.transcript_rows(root2, 0, KNOWN)}) == ["other", "owner-session", "owner-session/sub:Explore"]   # no tab list: #4829 the parent folder is owner-session
t2b = U.build(r2, None); assert U.other_share(t2b) < 5 and U.usage_line(t2b).endswith("other total %.1f%%" % U.other_share(t2b))
assert U.other_share(U.build(U.transcript_rows(root2, 0, KNOWN), None)) < 5      # #4829: owner-session is attributed, not unknown
# --- #955 reopen: the REAL current control argv (handoff line first) classifies all four roles; local wt-<n> windows are their own class, once ---
import recover as RC
real = U.known_prompts()
for r, pr in (("orchestrator", RC.ORCH_PROMPT), ("inbox", RC.INBOX_PROMPT), ("inspector", RC.INSPECTOR_PROMPT), ("executor", RC.EXECUTOR_PROMPT)):
    _, argv = RC.control_argv(r, "/m/oren", "/m/plug", model_dir="/m/mod")
    assert U.classify(argv[-1], real) == r, (r, argv[-1][:80])
    assert U.classify(RC.HANDOFF_LINE.format(role=r, handoff="/x/handoff.py") + " something unrelated", real) == r
assert U.classify_session("do the issue", real, cwd="C:\\work\\wt-955") == "#955 local" and U.local_issue("/a/wt-12/oren2") == 12 and U.local_issue("/a/wt-x") is None
root3 = Path(tempfile.mkdtemp(prefix="proj3-")); write(root3 / "p" / "w1.jsonl", [{**user("Fix #955"), "cwd": "/w/wt-955"}, asst(T0, "w1", "claude-sonnet-5-5", 1000, 0)])
r3 = U.transcript_rows(root3, 0, real); assert [(r["entity"], r["issue"]) for r in r3] == [("#955 local", 955)], r3
for f in root3.rglob("*.jsonl"): os.utime(f, (T0, T0))
(U.RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in [{"ts": T0 - 600, "issue": 955, "event": "start"}, {"ts": T0 - 60, "issue": 955, "event": "worker_done"},
    {"ts": T0 - 600, "issue": 956, "event": "start"}, {"ts": T0 - 60, "issue": 956, "event": "worker_done"}]))
c3 = U.compute(now=T0 + 10, root=root3, known=real)
ents = [r["entity"] for r in c3["rows"]]; assert "#955 local" in ents and "#955 worker" not in ents and "#956 worker" in ents, ents
# --- #955 reopen 2: real-run misses. control_sessions.json (with history) maps a transcript by its session id; a meta/wrapper line or a
#     reminder block before the prompt does not hide it; the switch usage_attribution = false turns the new attribution off ---
runs4 = Path(tempfile.mkdtemp(prefix="runs4-"))
for sid, role in (("sid-old", "inspector"), ("sid-new", "inspector"), ("sid-ex", "executor")):
    RC.record_session(runs4, role, sid, "/m", now=T0)
assert U.control_session_map(runs4) == {"sid-old": "inspector", "sid-new": "inspector", "sid-ex": "executor"}, U.control_session_map(runs4)
assert U.control_session_map(Path(tempfile.mkdtemp())) == {}
assert U.classify_session("unknown text", real, sid="sid-ex", sessions={"sid-ex": "executor"}) == "executor"
hl = RC.HANDOFF_LINE.format(role="orchestrator", handoff="/x/handoff.py")
assert U.classify("<system-reminder>ctx</system-reminder>\n" + hl + " x", real) == "orchestrator"
root4 = Path(tempfile.mkdtemp(prefix="proj4-"))
write(root4 / "p" / "sid-old.jsonl", [{**user("<command-name>/x</command-name>"), "isMeta": True}, {**user("hand typed"), "cwd": "/z"}, asst(T0, "q1", "claude-opus-5-5", 1000, 0)])
write(root4 / "p" / "o1.jsonl", [{**user("<system-reminder>ctx</system-reminder>"), "isMeta": True}, {**user(hl + " go"), "cwd": "/z"}, asst(T0, "q2", "claude-opus-5-5", 1000, 0)])
write(root4 / "p" / "sid-old" / "subagents" / "agent-a.jsonl", [asst(T0 + 1, "q3", "claude-opus-5-5", 500, 0)])
c4 = U.transcript_rows(root4, 0, real, sessions={"sid-old": "inspector"})
assert sorted({r["entity"] for r in c4}) == ["inspector", "inspector/sub:agent", "orchestrator"], c4
c4off = U.transcript_rows(root4, 0, real, sessions={"sid-old": "inspector"}, attribution=False)
assert "inspector" not in {r["entity"] for r in c4off}, c4off
# --- #1306 the week meter split: system / owner's other sessions on this PC / unexplained (lower bound), calibrated, with its coverage ---
import usage_split as SP
clean = {f"2026-11-{20 + i}": [1000.0, 5.0] for i in range(4)}                 # four days with no outside use: 200 units per week point
assert SP.units_per_pct(clean) == (200.0, 4) and SP.units_per_pct({"a": [1000, 1.0]}) == (None, 0)          # a day under MIN_BURN teaches nothing
assert SP.units_per_pct({"a": [1000, 5.0], "b": [500, 5.0]}) == (150.0, 2)                                 # #2579: the MEDIAN of the days, not the max
assert SP.units_per_pct({}, override=123) == (123.0, None) and SP.units_per_pct({"a": [1000, 5.0]}, override=0) == (200.0, 1)
parts = [("orchestrator", 1000, False), ("orchestrator/sub:Explore", 200, False), ("#7 local", 100, False), ("#9 worker", 200, True), ("other", 400, False), ("other/sub:agent", 100, False)]
sp = SP.compute(parts, 15.0, 200.0, 4, {"orchestrator", "inspector"})
assert sp["calibrated"] and (sp["system"], sp["owner_pc"], sp["unexplained"]) == (7.5, 2.5, 5.0), sp           # 1500 / 200, 500 / 200, 15 - 10
assert sp["system_share"] == 75.0 and sp["owner_pc_share"] == 25.0 and sp["burn"] == 15.0
assert sp["coverage"] == {"control_missing": ["inspector"], "subagents": True, "cloud": True, "local": True}, sp["coverage"]    # the inspector has no use recorded
sent = SP.sentence(sp)
assert "system 7.5 (50%)" in sent and "owner's other sessions on this PC 2.5 (17%)" in sent and "outside this PC or not recorded 5.0 (33%, at least)" in sent and "NOT RECORDED: inspector" in sent, sent
cal = SP.compute(parts, 15.0, 200.0, 2); assert cal["calibrated"] is False and "calibrating (2/3 days)" in SP.sentence(cal) and "system 75%" in SP.sentence(cal) and "outside use not known yet" in SP.sentence(cal)
# too few points for the tokens (K too low today): both parts are scaled to the meter, the unexplained part is never negative
low = SP.compute(parts, 5.0, 200.0, 4); assert low["system"] + low["owner_pc"] == 5.0 and low["unexplained"] == 0.0, low
unk = SP.compute(parts, None, None, 0); assert unk["burn"] is None and unk["system"] is None and "week meter unknown" in SP.sentence(unk)
assert SP.sentence(None) == "" and SP.suffix(Path(tempfile.mkdtemp())) == ""
sm = {}
for i in range(30): sm = SP.add_sample(sm, f"2026-10-{i + 1:02d}", 100.0, 2.0)
assert len(sm) == SP.KEEP_DAYS and "2026-10-01" not in sm and SP.add_sample(sm, "2026-10-30", 7.0, 3.0)["2026-10-30"] == [7.0, 3.0]      # same day: the newest sample
assert SP.add_sample(sm, "2026-11-01", 100.0, None) == sm                                                  # no meter reading = no sample
# real-run shape: a day when the account was also used outside the system (the meter moved 12 points, the recorded use explains 6)
runs5 = Path(tempfile.mkdtemp(prefix="runs5-")); (runs5 / "usage_calib.json").write_text(json.dumps(clean))
raw5 = [{"entity": "orchestrator", "model": "sonnet", "tokens": 800, "ts": T0}, {"entity": "other", "model": "sonnet", "tokens": 400, "ts": T0}]
s5 = U.split_of(raw5, 12.0, "2026-11-25", runs5)
assert s5["calibrated"] and (s5["system"], s5["owner_pc"], s5["unexplained"]) == (4.0, 2.0, 6.0) and s5["units_today"] == 1200, s5   # 800/200, 400/200, 12 - 6
assert SECRET not in json.dumps(s5)
assert U.split_of(raw5, None, "2026-11-25", runs5)["system"] is None                                       # unknown meter: shares only
# the table, the screen text and the calibration file
c5 = U.compute(now=T0 + 10, root=root, known=KNOWN); assert c5["split"]["burn"] == 20.0 and "coverage" in c5["split"]
(U.RUNS / "usage_calib.json").unlink() if (U.RUNS / "usage_calib.json").exists() else None
U.tick(tell=lambda *_: None, log=print, now=T0 + 30, send=lambda *_: None, root=root, known=KNOWN)
saved = json.loads((U.RUNS / "usage_calib.json").read_text()); assert len(saved) == 1 and list(saved.values())[0][1] == 20.0, saved
assert "Split of the last 24 h" in U.text(json.loads((U.RUNS / U.OUT_NAME).read_text())) and SP.load(U.RUNS)["burn"] == 20.0 and SP.suffix(U.RUNS).startswith(" [Split")
# --- #1837: usage_attribution = false switches attribution off, in config.toml or in config.local.toml over it ---
_here, _cfgd = U.HERE, Path(tempfile.mkdtemp(prefix="cfg-"))
# --- #2082 every session of a role in its history gets the role, not 'unknown' ---
runs5 = Path(tempfile.mkdtemp(prefix="runs5-"))
RC.record_session(runs5, "inspector", "sid-cur", "/m", now=T0)
RC.record_session(runs5, "inspector", "sid-wait", "/m", now=T0 + 1)                                           # promotion
assert U.control_session_map(runs5) == {"sid-cur": "inspector", "sid-wait": "inspector"}
assert U.control_session_map(runs5) == {"sid-cur": "inspector", "sid-wait": "inspector"}
root5 = Path(tempfile.mkdtemp(prefix="proj5-"))
write(root5 / "p" / "sid-wait.jsonl", [{**user("Read your handoff, reply READY"), "cwd": "/z"}, asst(T0, "w1", "claude-opus-5-5", 1000, 0)])
c5 = U.transcript_rows(root5, 0, real, sessions=U.control_session_map(runs5))
assert [r["entity"] for r in c5] == ["inspector"], c5
try:
    U.HERE = _cfgd; (_cfgd / "config.toml").write_text("usage_attribution = false\n", encoding="utf-8")
    assert U.attribution_on() is False
    (_cfgd / "config.toml").write_text("usage_attribution = true\n", encoding="utf-8"); assert U.attribution_on() is True
    (_cfgd / "config.local.toml").write_text("usage_attribution = false\n", encoding="utf-8"); assert U.attribution_on() is False
finally: U.HERE = _here
# --- #4018: a long owner-task text (marker after >400 chars) and an intake window ---
import owner_task as OT
_long = OT.spawn_cmd("hc", 4001, "do a thing " * 80, "local", "/x")[-1]
assert len(_long) > 400 and _long.index("(issue #4001") > 400
assert U.classify(_long, real) == "owner-task-4001", U.classify(_long, real)
assert U.classify_session(_long, real, cwd="/z") == "owner-task-4001"
assert U.classify("/grill-me issue #77 (python3 tools/runner/view.py issue 77: trusted authors only), then /to-tickets", real) == "intake-77"
assert U.classify("Owner task: x", real) == "other" and U.classify("/grill-me something", real) == "other"
# #4116: the real stored form of a slash command (command tags, plugin prefix, args)
_stored = "<command-message>mattpocock-skills:grill-me</command-message>\n<command-name>/mattpocock-skills:grill-me</command-name>\n<command-args>issue #88 (python3 tools/runner/view.py issue 88), then /to-tickets</command-args>"
assert U.classify(_stored, real) == "intake-88"
assert U.classify("/mattpocock-skills:grill-me issue #89 (x)", real) == "intake-89"
assert U.classify("<command-name>/mattpocock-skills:grill-me</command-name>\n<command-args>something</command-args>", real) == "other"
print("test_usage_entities: ok")

U.PARENT_NAME = "oren_study"      # the checkout folder name differs per machine
# #4829: the owner's own chat from the parent folder is 'owner-session' (not 'other'); a recorded control session or live hint keeps its role; one approver line
assert U.classify_session("hi", KNOWN, cwd="C:\\work\\Oren_study") == "owner-session" and U.classify_session("hi", KNOWN, cwd="C:\\work\\Oren_study\\a") == "other"
assert U.classify_session("hi", KNOWN, sid="s1", sessions={"s1": "inspector"}, cwd="C:/work/Oren_study") == "inspector"
assert U.rollup("PR12 approver") == "approver" and U.rollup("#5 reviewer") == "#5 reviewer" and U.rollup(None) is None
tb = U.build([{"entity": "PR1 approver", "model": "opus", "tokens": 100, "proxy": True}, {"entity": "PR2 approver", "model": "opus", "tokens": 50, "proxy": True}], None)
assert [(r["entity"], r["tokens"], r["runs"]) for r in tb] == [("approver", 150, 2)], tb
print("usage_entities 4829 ok")

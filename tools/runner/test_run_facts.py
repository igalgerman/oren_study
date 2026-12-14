#!/usr/bin/env python3
"""#4086 every task's runs show usage, harness, model and effort (per run, summed per task); Codex usage is read from the rate_limits entries of the rollout files.
Seams: run_facts (pure readers and the per-task fold), runner.stat (the run lines), journal_events.on_stat / task_lines (the journal), journal_view._event (what the console gets).
Synthetic data only. Run: python3 tools/runner/test_run_facts.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp(prefix="rf-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_facts as F, journal_events as E, journal_view as V, factory_journal as J

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

# --- harness: claude or codex from the model name; a model we cannot place is unknown, never a guess
check(F.harness_of("claude-sonnet-5-5") == "claude" and F.harness_of("opus") == "claude", "claude models")
check(F.harness_of("gpt-5-codex") == "codex" and F.harness_of("gpt-5.1") == "codex", "codex models")
check(F.harness_of("") == "unknown" and F.harness_of(None) == "unknown" and F.harness_of("mystery-1") == "unknown", "unplaceable model is unknown")

# --- Acceptance 3: Codex usage is read from a rollout file (token_count events with rate_limits, turn_context for model + effort)
CODEX = Path(tempfile.mkdtemp(prefix="rf-codex-")) / "2026" / "12" / "14"; CODEX.mkdir(parents=True)
def line(t, p): return json.dumps({"timestamp": "2026-12-14T10:00:%02dZ" % t, "type": "event_msg", "payload": p})
roll = CODEX / "rollout-2026-12-14T10-00-00-abc.jsonl"
roll.write_text("\n".join([
    json.dumps({"timestamp": "2026-12-14T10:00:00Z", "type": "turn_context", "payload": {"model": "gpt-5-codex", "effort": "high", "cwd": "/x"}}),
    line(1, {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 1000, "cached_input_tokens": 400, "output_tokens": 50, "total_tokens": 1050}},
             "rate_limits": {"primary": {"used_percent": 10.0, "window_minutes": 300}, "secondary": {"used_percent": 2.5, "window_minutes": 10080}}}),
    line(2, {"type": "agent_message", "message": "SECRET-TEXT"}),
    line(3, {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 3000, "cached_input_tokens": 2000, "output_tokens": 120, "total_tokens": 3120}},
             "rate_limits": {"primary": {"used_percent": 14.0, "window_minutes": 300}, "secondary": {"used_percent": 3.0, "window_minutes": 10080}}}),
]), encoding="utf-8")
r = F.codex_run(roll)
check(r["harness"] == "codex" and r["model"] == "gpt-5-codex" and r["effort"] == "high", "codex run: harness, model, effort: %r" % r)
check((r["input"], r["output"], r["cache_read"]) == (1000, 120, 2000), "codex usage = the LAST token_count (fresh input = input - cached): %r" % r)
check(r["five_h_pct"] == 14.0 and r["week_pct"] == 3.0, "rate_limits: the last reading of the 5 h and the week window: %r" % r)
check("SECRET" not in json.dumps(r), "no message text is read")
check([x["file"] for x in F.codex_runs(CODEX.parents[2])] == [roll.name], "codex_runs finds rollouts under a sessions root")
check(F.codex_runs(Path("/nonexistent-codex-root")) == [], "no ~/.codex = no runs, no error")
# --- Acceptance 4: a missing field is unknown, never guessed or 0
bare = CODEX / "rollout-bare.jsonl"; bare.write_text(line(1, {"type": "token_count", "info": None}) + "\nnot json\n", encoding="utf-8")
b = F.codex_run(bare)
check(b["model"] == "unknown" and b["effort"] == "unknown" and b["input"] is None and b["five_h_pct"] is None, "a rollout with nothing known: all unknown: %r" % b)
check(F.usage_text(b) == "unknown" and F.fmt_run({"harness": "codex"}) == "harness=codex model=unknown effort=unknown usage=unknown", "unknown is shown as unknown: %r" % F.fmt_run({"harness": "codex"}))

# --- the run line of the runner carries harness, model, effort; usage comes with the TOKENS line
import runner as R
R.RUNS = Path(tempfile.mkdtemp(prefix="rf-stats-"))
R.stat(5001, "pack", "start", model="sonnet", effort="high", where="remote")
R.note_tokens(5001, "worker", ["TOKENS: input=100 output=50 cache_read=850"])
R.stat(5001, "pack", "worker_done", where="remote")
R.stat(5001, "pack", "review_pass", model="opus", effort="medium")
R.stat(5001, "pack", "fix_done", where="remote")          # no tokens line: usage unknown
R.stat(5002, "pack", "worker_done", where="remote")       # its start was never seen: model and effort unknown
ev = [json.loads(l) for l in (R.RUNS / "stats.jsonl").read_text().splitlines()]
st = next(e for e in ev if e["event"] == "start"); wd = next(e for e in ev if e["event"] == "worker_done" and e["issue"] == 5001)
check(st["harness"] == "claude", "the start line names the harness: %r" % st)
check((wd["harness"], wd["model"], wd["effort"], wd["input"]) == ("claude", "sonnet", "high", 100), "the worker run line carries harness, model, effort and tokens: %r" % wd)
rp = next(e for e in ev if e["event"] == "review_pass"); check((rp["harness"], rp["model"], rp["effort"]) == ("claude", "opus", "medium"), "a review keeps its own model: %r" % rp)
w2 = next(e for e in ev if e["issue"] == 5002); check((w2["harness"], w2["model"], w2["effort"]) == ("unknown", "unknown", "unknown"), "a run whose start was not seen: unknown, not the last run's: %r" % w2)
check(not F.missing_facts(ev), "every run line has role, harness, model, effort and numeric tokens: %r" % F.missing_facts(ev))
check(F.missing_facts([{"event": "worker_done", "role": "worker", "input": 1, "output": 1, "cache_read": 1}]), "a run line without harness/model/effort is caught")

# --- per run and summed per task
runs = F.task_runs(ev, 5001)
check([x["role"] for x in runs] == ["worker", "reviewer", "fix"], "runs in order: %r" % [x["role"] for x in runs])
tot = F.task_total(runs)
check((tot["input"], tot["output"], tot["cache_read"], tot["runs"], tot["unknown_runs"]) == (100, 50, 850, 3, 2), "task total sums the known runs and counts the unknown ones: %r" % tot)
check(F.task_total([])["input"] is None, "no runs = total unknown")

# --- the journal: R.stat already journals; one run_usage event per run line, the task view lists them and the sum
ru = J.read(task=5001, event="run_usage", runs=R.RUNS)
check(len(ru) == 3, "one run_usage journal event per run line: %d" % len(ru))
d0 = ru[0]["detail"]; check((d0["role"], d0["harness"], d0["model"], d0["effort"], d0["input"], d0["output"], d0["cache_read"]) == ("worker", "claude", "sonnet", "high", 100, 50, 850), "run_usage detail: %r" % d0)
check(ru[2]["detail"]["input"] == "unknown", "a run with no TOKENS line: usage unknown in the journal: %r" % ru[2]["detail"])
check(J.read(task=5001, event="work_started", runs=R.RUNS)[0]["detail"].get("harness") == "claude", "work_started names the harness")
lines = E.task_lines(R.RUNS, 5001)
check(any("run_usage" in l and "harness=claude" in l and "model=sonnet" in l and "effort=high" in l and "input=100" in l for l in lines), "task view shows a run: %r" % lines)
check(any(l.startswith("usage total:") and "input=100" in l and "output=50" in l and "unknown_runs=2" in l for l in lines), "task view shows the sum: %r" % lines)
# --- the console gets the four fields in its one short line (100 units), unknown included
o = V._event(ru[0]); check(o["d"] == "tool=claude model=sonnet effort=high in=100 out=50 cache=850", "console line: %r" % o["d"])
o = V._event(ru[2]); check(o["d"] == "tool=claude model=sonnet effort=high in=unknown out=unknown cache=unknown" and len(o["d"]) <= 100, "console line, usage unknown: %r" % o["d"])
long = {**ru[0], "detail": {**ru[0]["detail"], "model": "claude-sonnet-5-5-long-model-name-x", "input": 123456789, "output": 12345678, "cache_read": 1234567890}}
check(len(V._event(long)["d"]) <= 100 and "tool=claude" in V._event(long)["d"], "a long line keeps the four fields within 100 units: %r" % V._event(long)["d"])

if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_run_facts")

"""#4337 every run reports tokens, one KPI: a fake run of each type writes a row with tokens; a zero-token run raises a named check;
the hook logs weighted units and labels an inspector session; the KPI line has week points per merged PR and per merged game PR.
Run: python3 tools/runner/test_token_kpi.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-4337-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, subprocess, sys
from pathlib import Path
import usage_monitor as M
import runner as R
R.RUNS = Path(RUNS)

# 1. a fake run of each type produces a row with tokens (worker, review, fix, tester, resolve)
T = {"input": 11, "output": 22, "cache_read": 33}
for n, (role, event) in enumerate([("worker", "worker_done"), ("reviewer", "review_pass"), ("fix", "fix_done"), ("tester", "test_pass"), ("resolver", "resolve_done")], 1):
    R.note_tokens(n, role, [f"TOKENS: input=11 output=22 cache_read=33"])
    R.stat(n, "pack", event)
rows = [json.loads(l) for l in (Path(RUNS) / "stats.jsonl").read_text().splitlines()]
assert [r["event"] for r in rows] == ["worker_done", "review_pass", "fix_done", "test_pass", "resolve_done"], rows
for r in rows: assert (r["input"], r["output"], r["cache_read"]) == (11, 22, 33) and r["role"], r
assert rows[-1]["role"] == "resolver", rows[-1]

# 2. the coverage line counts the resolver; a run with a real model call and zero tokens raises a named check
ev = [{"event": "resolve_done", "role": "resolver", "input": 0, "output": 0, "cache_read": 0, "ts": 10, "issue": 5},
      {"event": "worker_done", "role": "worker", "input": 5, "output": 1, "cache_read": 0, "ts": 11, "issue": 5}]
assert "resolver 0/1" in M.token_coverage(ev), M.token_coverage(ev)
ok, why = M.zero_token_check(ev, 0)
assert not ok and why.startswith("ZERO-TOKEN-RUNS") and "#5 resolve_done" in why, why
ok, why = M.zero_token_check([e for e in ev if e["issue"] == 5 and e["event"] == "worker_done"] + [{**ev[0], "via": "script"}], 0)      # a script pre-check made no model call
assert ok, why
ok, why = M.zero_token_check(ev + [{**ev[1], "issue": i, "ts": 12} for i in range(100, 160)], 0)      # 1 zero of 62 = under 2 percent
assert ok and "2%" in why, why

# 3. the hook logs units (tokens x model weight) and an inspector session is labelled inspector (OREN_ROLE) instead of other
HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "usage_record.py"
tr = Path(RUNS) / "t.jsonl"
tr.write_text(json.dumps({"type": "assistant", "timestamp": "2026-12-15T10:00:00Z", "message": {"id": "m1", "model": "claude-opus-5-5", "usage": {"input_tokens": 100, "output_tokens": 0}}}))
subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"hook_event_name": "Stop", "session_id": "i1", "transcript_path": str(tr), "cwd": "/somewhere"}), text=True,
               env={**os.environ, "OREN_ROLE": "inspector"})
subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"hook_event_name": "Stop", "session_id": "i2", "transcript_path": str(tr), "cwd": "/somewhere"}), text=True,
               env={k: v for k, v in os.environ.items() if k != "OREN_ROLE"})
a, b = [json.loads(l) for l in (Path(RUNS) / "usage_sessions.jsonl").read_text().splitlines()]
assert a["role"] == "inspector" and b["role"] == "other", (a, b)
assert a["units"] == a["tokens"] * 2.0 > 0, a      # Opus weighs 2

# 4. the KPI line: week points per merged PR and per merged game PR
now = 1_000_000
hist = [{"at": now - 6 * 86400, "week": 10.0}, {"at": now - 3 * 86400, "week": 40.0}, {"at": now, "week": 70.0}]
merged = [{"event": "merged", "ts": now - 86400 * k, "issue": k, "area": "game" if k % 2 else "runner"} for k in range(1, 7)] + [{"event": "merged", "ts": now - 9 * 86400, "issue": 99, "area": "game"}]
k = M.kpi(merged, hist, now)
assert (k["points"], k["merged"], k["game"]) == (60.0, 6, 3) and k["per_merge"] == 10.0 and k["per_game"] == 20.0, k
assert M.kpi_line(k) == "Week points per merged PR: 10.0 (60.0 points, 6 PRs); per merged game PR: 20.0 (3 game PRs)", M.kpi_line(k)
assert "no data" in M.kpi_line(M.kpi([], [], now))
import dashboard as D
assert "Week points per merged PR" in D.text(D.model([], [], merged, now, usage_hist=hist)), "the daily dashboard text carries the KPI line"
print("ok")

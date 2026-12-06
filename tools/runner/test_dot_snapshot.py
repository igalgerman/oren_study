#!/usr/bin/env python3
"""#2276 dot op `snapshot`: ONE neutral text from the local cached files (board.json, usage.json, main_ci.json, health/card.json), never gh, never network.
Synthetic data only (fake numbers, ids 9001-9003). Run: python3 tools/runner/test_dot_snapshot.py"""
import json, os, re, socket, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp(prefix="snap-runs-")); os.environ["RUNNER_RUNS"] = str(RUNS)
H = Path(tempfile.mkdtemp(prefix="snap-home-")); os.environ["OREN_HOME"] = str(H)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import dot_ops as D, dot_snapshot as S, tiers as TI, board as BD

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

now = time.time()
def put(name, d):
    p = RUNS / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")
def board(**kw):
    put("board.json", {"at": int(now) - 20, "lanes": {"issues": [9001]}, "plan": {"allowed": 2, "busy": 1, "stop": False, "reason": "governor: 2 lanes"},
                       "pass": {"at": int(now) - 30, "ready": 3, "idle_cause": "waiting for a core slot"},
                       "prs": [{"n": 9002, "why": "owner"}, {"n": 9003, "why": "ci-red"}], **kw})
board()
put("usage.json", {"at": now - 60, "buckets": [{"kind": "five_hour", "pct": 41, "reset": None}, {"kind": "seven_day", "pct": 63, "reset": None}]})
put("main_ci.json", {"state": "SUCCESS", "at": now - 90})
put("health/card.json", {"word": "ok", "at": now - 120})

# a real subprocess of the op, before gh/network are patched to raise
r = subprocess.run([sys.executable, str(HERE / "dot_reads.py"), "snapshot"], capture_output=True, text=True, timeout=5, env=dict(os.environ))
check(r.returncode == 0 and "ready: 3" in r.stdout, "dot_reads.py snapshot runs as a program: " + r.stdout + r.stderr)

def boom(*a, **k): raise AssertionError("gh/network used")
subprocess.run = subprocess.Popen = socket.socket.connect = boom

t0 = time.time(); t = S.snapshot(now=now); dt = time.time() - t0
check(dt < 5, "answers within 5 s")
for w in ("lanes: busy 1, idle 1", "waiting for a core slot", "ready: 3", "#9002", "owner merge-OK", "#9003", "CI red", "main CI: pass", "week 63%", "5h 41%", "observed_at"):
    check(w in t, f"snapshot holds '{w}': {t}")
check(t.count("age_s=") >= 6, "each part says its age_s: " + t)
check("$" not in t and "@" not in t, "no dollars, no handles")

# #2305 per-run usage: from .runs/usage_by_entity.json, top runs by week share; run (issue, role), no dollars, no text; stale/missing said plainly
put("usage_by_entity.json", {"at": now - 60, "rows": [
    {"entity": "#9001 worker", "issue": 9001, "model": "sonnet", "week_pct": 1.234, "day_pct": 20.0, "runs": 1},
    {"entity": "#9002 reviewer", "issue": 9002, "model": "opus", "week_pct": 2.5, "day_pct": 30.0, "runs": 1},
    {"entity": "#9001 fix", "issue": 9001, "model": "sonnet", "week_pct": 0.4, "day_pct": 5.0, "runs": 1},
    {"entity": "orchestrator", "issue": None, "model": "opus", "week_pct": 9.0, "day_pct": 40.0, "runs": 3},
    {"entity": "#9003 merged", "issue": 9003, "model": "", "week_pct": None, "day_pct": 0, "runs": 1, "merged": 1}]})
t = S.snapshot(now=now)
check("usage per run:" in t and "#9002 reviewer 2.5% of week" in t and "#9001 worker 1.2% of week" in t and "#9001 fix 0.4% of week" in t, "per-run usage lines: " + t)
check(t.index("#9002 reviewer") < t.index("#9001 worker") < t.index("#9001 fix"), "ordered by week share")
check("orchestrator" not in t.split("usage per run:")[1].split("\n")[0] and "#9003" not in t.split("usage per run:")[1].split("\n")[0], "only issue runs with a share are listed")
check("$" not in t, "no dollars in the per-run usage")
put("usage_by_entity.json", {"at": now - 99999, "rows": [{"entity": "#9001 worker", "issue": 9001, "week_pct": 1.0}]})
check("usage per run: stale" in S.snapshot(now=now), "stale per-run usage says stale")
(RUNS / "usage_by_entity.json").unlink(); check("usage per run: no data" in S.snapshot(now=now), "missing per-run usage: no data")
put("usage_by_entity.json", {"at": now, "rows": [{"entity": "#9001 worker $5 token", "issue": 9001, "week_pct": 1.0}]})
t = S.snapshot(now=now); check("$" not in t and "token" not in t.lower() and "withheld" in t, "scrub on the run label: " + t)
put("usage.json", {"at": now - 60, "buckets": [{"kind": "five_hour", "pct": 41, "reset": None}, {"kind": "seven_day", "pct": 63, "reset": None}]})
put("main_ci.json", {"state": "SUCCESS", "at": now - 90})

# #2395: a usage reading with ONLY a seven_day bucket: the 5h part says "no 5h limit on this plan" (not 'no data'); no alarm text
put("usage.json", {"at": now - 60, "buckets": [{"kind": "seven_day", "pct": 63, "reset": None}]})
t = S.snapshot(now=now); check("week 63%" in t and "5h no 5h limit on this plan" in t and "5h no data" not in t, "week-only meters line: " + t)
put("usage.json", {"at": now - 60, "buckets": [{"kind": "five_hour", "pct": 41, "reset": None}, {"kind": "seven_day", "pct": 63, "reset": None}]})
check("5h 41%" in S.snapshot(now=now) and "no 5h limit" not in S.snapshot(now=now), "with a 5h bucket the number shows")
# a part older than its limit says stale (age) and still answers; a missing part says no data
put("main_ci.json", {"state": "FAILURE", "at": now - 99999}); (RUNS / "usage.json").unlink()
t = S.snapshot(now=now)
check("main CI: stale" in t and "fail" in t, "stale CI still answers: " + t)
check("meters: no data" in t, "missing usage says no data: " + t)
(RUNS / "board.json").unlink(); t = S.snapshot(now=now)
check("ready: no data" in t and "lanes: no data" in t, "missing board: no data: " + t)

# scrub: a dollar, a secret or a key word in a cached text never leaves
board(plan={"allowed": 1, "busy": 0, "reason": "paid $5 token sk-ant-api03-abcdefghijklmnopqrstuvwxyz"}, **{"pass": {"at": int(now), "ready": 0, "idle_cause": "cost $12.50 api key"}})
t = S.snapshot(now=now)
check("$" not in t and "sk-ant" not in t and "token" not in t.lower() and "api key" not in t.lower(), "scrub: " + t)

# the dot_exec path: T0, no args, one audit line (op, args hash, result), the text is not in it
spec = TI.rules()["dot_ops"].get("snapshot") or {}
check(spec.get("tier") == "T0" and spec.get("args") == {}, "snapshot is a T0 op with no args")
board()
seen = []
def run(cmd): seen.append(cmd); return 0, S.snapshot(now=now)
res = D.call("snapshot", {}, home=str(H), run=run, alarm=lambda m: None, repo="o/r")
check(res["ok"] and "ready: 3" in res["out"] and seen and seen[0][-1] == "snapshot" and seen[0][1].endswith("dot_reads.py"), "dot_ops snapshot runs dot_reads.py snapshot: " + str(res))
lines = (H / "audit" / "dot_ops.jsonl").read_text(encoding="utf-8").splitlines()
check(len(lines) == 1 and json.loads(lines[0])["op"] == "snapshot" and "ready" not in lines[0] and set(json.loads(lines[0])) == {"at", "op", "args", "result", "why"}, "one audit line, no text: " + str(lines))

# the runner pass writes the ready count and the idle cause; board.json carries them (the test reads board.json, not the log)
S.write_pass(RUNS, ready=4, started=0, why="2 lanes busy", now=now)
b = BD.build(RUNS, now)
check((b.get("pass") or {}).get("ready") == 4 and (b["pass"] or {}).get("idle_cause") == "2 lanes busy", "board.json pass fields: " + str(b.get("pass")))
S.write_pass(RUNS, ready=4, started=1, why="x", now=now)
check(BD.build(RUNS, now)["pass"]["idle_cause"] == "", "a pass that started work has no idle cause")
check(BD.build(Path(tempfile.mkdtemp()), now)["pass"] is None, "no pass file = None (unknown)")

# 2413: PRs line names first, number after; no title says so
board(prs=[{"n": 9002, "why": "owner", "title": "Calm the board"}, {"n": 9003, "why": "ci-red"}])
t = S.snapshot(now=now); line = next(l for l in t.split("\n") if l.startswith("PRs:"))
check("Calm the board (#9002) owner merge-OK" in line and "name not cached (#9003)" in line and not re.search(r"(^|; |: )#\d", line), "snapshot PRs: name first: " + line)

print("FAIL" if fails else "OK dot_snapshot", len(fails)); sys.exit(1 if fails else 0)

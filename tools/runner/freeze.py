"""Freeze (#139): `tools/freeze.cmd` = `runner.py --freeze`. Stops new work, brings every running local run to a safe point,
saves where each issue is, and says "safe to restart". `runner.py --unfreeze` removes the flag (watchdog and runner start work again).
.runs/frozen     flag: runner passes and the watchdog start nothing new while it exists
.runs/moved_away.json  #5326: the factory is on another machine (tools/move/switch.py): no start point of this one starts anything until `switch.py back`
.runs/freeze.json  issue -> {step, branch, pr, window, remote, state: pushed|open}"""
import json, re, time
import atomic_io
from pathlib import Path

WIN = re.compile(r"^(issue-(\d+)(-fix|-resolve\d+)?|review-(\d+)(-2)?)$")

def is_frozen(runs): return (Path(runs) / "frozen").exists() or bool(moved(runs))

MOVED = "moved_away.json"

def moved_mark(runs):
    """#5326: {to: machine name, phase: 'leaving' (the other side was not started yet) | 'away'}, or {} = the factory is here. A mark that cannot be read counts as away."""
    p = Path(runs) / MOVED
    try: d = json.loads(p.read_text(encoding="utf-8")); return d if isinstance(d, dict) and d.get("to") else {"to": "another machine", "phase": "away"}
    except FileNotFoundError: return {}
    except (OSError, ValueError): return {"to": "another machine", "phase": "away"}

def moved(runs): return moved_mark(runs).get("to", "")

def set_moved(runs, to, phase="away"):
    Path(runs).mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(Path(runs) / MOVED, json.dumps({"to": to, "phase": phase, "at": int(time.time())}), retries=3)

def clear_moved(runs): (Path(runs) / MOVED).unlink(missing_ok=True)

def why_off(runs):
    """'' = work may start here, else the line to print."""
    to = moved(runs)
    if to: return f"the factory is on {to}: nothing starts here (python3 tools/move/switch.py back brings it back)"
    return "frozen: nothing new starts (tools/runner/runner.py --unfreeze to continue)" if is_frozen(runs) else ""

SPANS = "freeze_spans.json"

def _spans(runs):
    try: return [(float(a), float(b)) for a, b in json.loads((Path(runs) / SPANS).read_text(encoding="utf-8"))]
    except Exception: return []

def unfreeze(runs):
    """Removes the flag. #1288: the frozen span (flag time .. now) is kept (last 50) so timers can leave frozen time out (frozen_seconds)."""
    p = Path(runs) / "frozen"
    if p.exists():
        try:
            sp = _spans(runs) + [(p.stat().st_mtime, time.time())]
            (Path(runs) / SPANS).write_text(json.dumps(sp[-50:]), encoding="utf-8")
        except OSError: pass
        p.unlink()

def frozen_seconds(runs, t0, t1):
    """#1288: seconds of [t0, t1] the runner was frozen (finished spans + the current freeze, if any). A timer that waits for work
    must not count them: move its start forward by this."""
    sp, p = _spans(runs), Path(runs) / "frozen"
    if p.exists():
        try: sp.append((p.stat().st_mtime, max(t1, p.stat().st_mtime)))
        except OSError: pass
    return sum(max(0.0, min(b, t1) - max(a, t0)) for a, b in sp)

SAMPLE_EVERY_S = 600

def sample_usage(runs, now, enabled=True, every_s=SAMPLE_EVERY_S):
    """#1269: while frozen no runner pass runs, so nothing sampled the usage meter and the week burn fit lost its data. Adds one
    .runs/usage_hist.jsonl sample (same shape as runner.governor_pass, no lanes) every 10 minutes while frozen. -> True when added.
    Switch back: `freeze_usage_sample = false` in config.toml (the unfreeze also ends it)."""
    runs = Path(runs)
    if not enabled or not is_frozen(runs): return False
    try: usage = json.loads((runs / "usage.json").read_text(encoding="utf-8"))
    except Exception: return False
    hp = runs / "usage_hist.jsonl"
    try:
        lines = [l for l in hp.read_text(encoding="utf-8").splitlines() if l.strip()]
        if lines and now - json.loads(lines[-1]).get("at", 0) < every_s: return False
    except Exception: lines = []
    bk = {b.get("kind"): b for b in (usage.get("buckets") or []) if isinstance(b, dict)}
    pct = (bk.get("five_hour") or {}).get("pct", usage.get("five_h_pct")) if usage.get("buckets") is not None else usage.get("five_h_pct")
    reset = (bk.get("five_hour") or {}).get("reset") if usage.get("buckets") is not None else usage.get("five_h_reset")
    week = (bk.get("seven_day") or {}).get("pct") if usage.get("buckets") is not None else usage.get("week_pct")
    if pct is None and week is None: return False
    lines.append(json.dumps({"at": now, "pct": None if pct is None else float(pct), "reset": reset, "week": week, "buckets": usage.get("buckets"),
                             "busy": 0, "lanes": 0, "models": {}, "wlanes": 0}))
    hp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True

def running(terminals):
    """{issue: (window, step)} for live worker/fix/resolve/review windows."""
    out = {}
    for t in terminals:
        name = t.get("name") or ""
        m = WIN.match(name)
        if not m or t.get("state") != "live": continue
        n = int(m[2] or m[4])
        step = "review" if m[4] else {"-fix": "fix"}.get(m[3] or "", "resolve" if m[3] else "worker")
        out[n] = (name, step)
    return out

def frozen_marker(screen, n):
    """'pushed' / 'nothing' when a real output line `FROZEN: <n> pushed|nothing` is on screen (not the echoed instruction)."""
    m = re.search(rf"^\s*(?:[●⏺•]\s*)?FROZEN: {n} (pushed|nothing)\s*$", screen or "", re.M)
    return m[1] if m else ""

def instruction(n):
    return (f"FREEZE: the owner is restarting the machine. Stop what you are doing now. If the worktree has changes: commit them as WIP and push to origin lane/{n} "
            f"(never to main). Then print one line `FROZEN: {n} pushed` (or `FROZEN: {n} nothing` if there was nothing to push) and wait. Do nothing else.")

def freeze(runs, windows, send, read, pr, comment, remote, sleep, clock, timeout=600, poll=10):
    runs = Path(runs); runs.mkdir(parents=True, exist_ok=True)
    (runs / "frozen").write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")   # first: nothing new starts
    work = running(windows())
    data = {str(n): {"step": step, "branch": f"lane/{n}", "pr": pr(n), "window": w, "remote": remote(n), "state": "open"} for n, (w, step) in work.items()}
    for n, (w, _) in work.items(): send(w, instruction(n))
    start = clock()
    pending = set(work)
    while pending:
        for n in sorted(pending):
            if frozen_marker(read(work[n][0]), n):
                data[str(n)]["state"] = "pushed"; pending.discard(n)
                comment(n, f"Freeze: stopped at a safe point (step {data[str(n)]['step']}); WIP pushed to lane/{n}. Window {work[n][0]} stays open. Resume with run.cmd {n} after the restart.")
        if not pending or clock() - start >= timeout: break
        sleep(poll)
    for n in sorted(pending):
        comment(n, f"Freeze: window {work[n][0]} did not reach a safe point within {timeout // 60} min (step {data[str(n)]['step']}); parked. Its worktree may hold unpushed work.")
    (runs / "freeze.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    if pending:
        msg = "NOT everything is safe. Still open: " + ", ".join(f"#{n} ({work[n][0]})" for n in sorted(pending)) + ". State saved in .runs/freeze.json."
    else:
        msg = "safe to restart. State saved in .runs/freeze.json."
    return {"open": sorted(pending), "message": msg}

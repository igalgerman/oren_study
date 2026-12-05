"""#1825 (usage review #1807): model starts per merged PR, after batch 1797 against the baseline before it. No model, counts only.
Starts of an issue = its count in .runs/<n>/model_starts.json (starts.py, all restart paths); a merged PR = a `merged` event in
.runs/stats.jsonl. per_pr = starts of the issues merged in the window / merged PRs (None = unknown, never 0). Window: 3 days after the
batch merge and the 3 days before it. Once a day (watchdog nightly_tick) ONE comment on 'Daily retro <date>' with this line + the
daily USAGE line (usage_report.txt: week points, wasted-run minutes), deduplicated by the marker `<!-- usage-line <date> -->`.
No play data, no kid name. `python3 tools/runner/starts_per_pr.py` prints the line now."""
import json, os, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
BATCH_ISSUE = 1797
BATCH_TS = 1796303054      # 2026-12-03 13:04:14 UTC: when batch PR 1797 merged (used when stats.jsonl has no merged event for it)
WINDOW_D = 3
DAY = 86400

def _starts(n):
    try: return int(json.loads((RUNS / str(n) / "model_starts.json").read_text(encoding="utf-8")).get("count", 0) or 0)
    except (OSError, ValueError, AttributeError, TypeError): return 0

def compute(events, lo, hi):
    """pure-ish: -> {prs, starts, per_pr} for merges with lo < ts <= hi (per_pr None when no merge)."""
    seen = {e["issue"] for e in events if isinstance(e, dict) and e.get("event") == "merged" and isinstance(e.get("ts"), (int, float))
            and lo < e["ts"] <= hi and e.get("issue") is not None}
    s = sum(_starts(n) for n in seen)
    return {"prs": len(seen), "starts": s, "per_pr": s / len(seen) if seen else None}

def batch_ts(events):
    ts = [e["ts"] for e in events if isinstance(e, dict) and e.get("event") == "merged" and e.get("issue") == BATCH_ISSUE and isinstance(e.get("ts"), (int, float))]
    return min(ts) if ts else BATCH_TS

def line(events, now, batch_ts=...):
    b = globals()["batch_ts"](events) if batch_ts is ... else batch_ts
    if b is None or now < b: return f"STARTS: batch {BATCH_ISSUE} not merged yet, no measurement"
    f = lambda w: ("unknown" if w["per_pr"] is None else f"{w['per_pr']:.1f}") + f" ({w['prs']} PRs)"
    end = min(now, b + WINDOW_D * DAY)
    return (f"STARTS: model starts per merged PR, {WINDOW_D} days after batch {BATCH_ISSUE}: " + f(compute(events, b, end))
            + f" | baseline {WINDOW_D} days before: " + f(compute(events, b - WINDOW_D * DAY, b)))

def usage_line(date, runs=None):
    try: rows = (Path(runs or RUNS) / "usage_report.txt").read_text(encoding="utf-8").splitlines()
    except OSError: rows = []
    return next((r for r in reversed(rows) if r.startswith(f"USAGE {date}")), f"USAGE {date}: unknown")

def _events():
    out = []
    try:
        for ln in (RUNS / "stats.jsonl").read_text(encoding="utf-8").splitlines():
            try: out.append(json.loads(ln))
            except ValueError: pass
    except OSError: pass
    return out

def comment_once(date, gh, events=None, now=None, batch_ts=..., repo=None):
    """Post the day's comment on 'Daily retro <date>' once. -> the posted text, or None (done already, no retro issue yet, or a gh error)."""
    stf = RUNS / "starts_per_pr.json"
    try: st = json.loads(stf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    if st.get("day") == date: return None
    title = f"Daily retro {date}"
    rc, out = gh("issue", "list", "--state", "all", "--search", f'"{title}" in:title', "--json", "number,title")
    try: num = next((i["number"] for i in json.loads(out or "[]") if i.get("title") == title), None) if rc == 0 else None
    except ValueError: num = None
    if num is None: return None
    if repo is None:
        import runner as R; repo = R.REPO
    path = f"repos/{repo}/issues/{num}/comments"
    marker = f"<!-- usage-line {date} -->"
    rc, out = gh("api", path + "?per_page=100")
    try: have = rc == 0 and marker in "".join(c.get("body") or "" for c in json.loads(out or "[]"))
    except ValueError: have = False
    now = time.time() if now is None else now
    evs = _events() if events is None else events
    body = f"{marker}\n{usage_line(date)}\n{line(evs, now, batch_ts)}"
    if not have:
        rc, _ = gh("api", "-X", "POST", path, "-f", f"body={body}")
        if rc != 0: return None
    RUNS.mkdir(exist_ok=True); stf.write_text(json.dumps({"day": date}), encoding="utf-8")
    return None if have else body

def tick(log=print, now=None):
    """Watchdog hook (every tick, cheap once done): from retro_hour on, the comment for the retro day. Never raises."""
    try:
        import nightly, runner as R
        now = time.time() if now is None else now
        hour = int(R.CFG.get("retro_hour", 23))
        if hour <= 0: return None
        date = time.strftime("%Y-%m-%d", time.localtime(nightly.retro_start(hour, now)))
        t = comment_once(date, nightly.gh, repo=R.REPO)
        if t: log(f"starts_per_pr: usage comment on 'Daily retro {date}'")
        return t
    except Exception as e: log(f"starts_per_pr error: {e!r}")

if __name__ == "__main__":
    print(line(_events(), time.time()))

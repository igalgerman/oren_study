"""#1825 (usage review #1807): model starts per merged PR; since #3332 a rolling window (last 3 days vs the 3 days before), no fixed batch. No model, counts only.
Starts of an issue = `starts` saved in its merged event (#4640), else its count in .runs/<n>/model_starts.json (starts.py, all restart paths; the folder is cleaned a few days after the merge); a merged PR = a `merged` event in
.runs/stats.jsonl. per_pr = starts of the issues merged in the window / merged PRs (None = unknown, never 0). Once a day (watchdog nightly_tick) ONE comment on 'Daily retro <date>' with this line + the
daily USAGE line (usage_report.txt: week points, wasted-run minutes), deduplicated by the marker `<!-- usage-line <date> -->`.
No play data, no kid name. `python3 tools/runner/starts_per_pr.py` prints the line now."""
import json, os, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
WINDOW_D = 3
DAY = 86400

def _starts(n):
    """The start count of issue n from its run folder; None when there is no readable file (missing, never 0)."""
    try: return int(json.loads((RUNS / str(n) / "model_starts.json").read_text(encoding="utf-8")).get("count", 0) or 0)
    except (OSError, ValueError, AttributeError, TypeError): return None

def compute(events, lo, hi):
    """pure-ish: -> {prs, counted, starts, per_pr} for merges with lo < ts <= hi.
    #4640: the count is the `starts` saved in the merged event (survives the run-folder cleanup), else the run folder; neither = missing.
    per_pr = starts / counted PRs; None (unknown, never 0) when no merge, or fewer than half of the PRs have a count."""
    seen = {}
    for e in events:
        if isinstance(e, dict) and e.get("event") == "merged" and isinstance(e.get("ts"), (int, float)) and lo < e["ts"] <= hi and e.get("issue") is not None:
            c = e.get("starts") if isinstance(e.get("starts"), int) and not isinstance(e.get("starts"), bool) else None
            if seen.get(e["issue"]) is None: seen[e["issue"]] = c
    counts = [c for c in ((c if c is not None else _starts(n)) for n, c in seen.items()) if c is not None]
    s = sum(counts)
    return {"prs": len(seen), "counted": len(counts), "starts": s,
            "per_pr": s / len(counts) if counts and len(counts) * 2 >= len(seen) else None}

def line(events, now):
    """#3332: a rolling window, the last WINDOW_D days before `now`, against the WINDOW_D days before that (it was frozen on batch 1797)."""
    f = lambda w: ("unknown" if w["per_pr"] is None else f"{w['per_pr']:.1f}") + f" (counted {w['counted']} of {w['prs']} PRs)"
    lo = now - WINDOW_D * DAY
    return (f"STARTS: model starts per merged PR, last {WINDOW_D} days: " + f(compute(events, lo, now))
            + f" | baseline {WINDOW_D} days before that: " + f(compute(events, lo - WINDOW_D * DAY, lo)))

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

def comment_once(date, gh, events=None, now=None, repo=None):
    """Post the day's comment on the standing 'Daily retro' issue (#4313; an old dated 'Daily retro <date>' still works) once. -> the posted text, or None (done already, no retro issue yet, or a gh error)."""
    stf = RUNS / "starts_per_pr.json"
    try: st = json.loads(stf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    if st.get("day") == date: return None
    title = f"Daily retro {date}"
    rc, out = gh("issue", "list", "--state", "all", "--search", '"Daily retro" in:title', "--limit", "100", "--json", "number,title")      # #4313: the standing issue 'Daily retro' (else an old dated one)
    try: items = json.loads(out or "[]") if rc == 0 else []
    except ValueError: items = []
    dated = next((i["number"] for i in items if i.get("title") == title), None)      # a dated issue of that very day (the day of the switch) wins
    standing = None if dated else next((i["number"] for i in items if i.get("title") == "Daily retro"), None)
    num = dated or standing
    if num is None: return None
    if repo is None:
        import runner as R; repo = R.REPO
    path = f"repos/{repo}/issues/{num}/comments"
    marker = f"<!-- usage-line {date} -->"
    rc, out = gh("api", path + "?per_page=100", "--paginate")
    try: text = "".join(c.get("body") or "" for c in json.loads((out or "[]").replace("][", ",")))
    except (ValueError, AttributeError): text = ""
    have = rc == 0 and marker in text
    if standing and f"<!-- retro-day {date} -->" not in text: return None      # #4313: no report of the day yet (a comment now would hide a missing retro from the report registry)
    now = time.time() if now is None else now
    evs = _events() if events is None else events
    try: import run_cap; cap_line = "\n" + run_cap.summary_line(RUNS, now)       # #3674: tasks at the run cap (rounds per task) + the downgrade rate; the only place a task parked for good shows
    except Exception: cap_line = ""
    body = f"{marker}\n{usage_line(date)}\n{line(evs, now)}{cap_line}"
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

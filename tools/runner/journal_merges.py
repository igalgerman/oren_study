#!/usr/bin/env python3
"""#2895 (epic 2756) Factory journal: EVERY merge is recorded, and old history is filled in only from exact sources.
Pure code, no AI, no model. The only outside read is ONE `gh pr list --state merged` through the runner's cached GitHub reader (the same one the other ticks use),
once per TICK_EVERY_S, written locally to the journal (no D1, no console write: nothing here touches the D1 budget, #2623).

WHY: the runner writes `work_merged` only on its own merge step. A PR GitHub auto-merged, the owner merged by hand, a fast-path or batch PR left no event
(2 events against about 30 merged PRs in one day). GitHub is the source of truth, so this module reads the merged PRs and writes one `pr_merged` event per PR
(source "github", event time = GitHub's mergedAt, task = the first issue the PR fixes, detail pr / issues / title words never; ids and counts only).
MERGE PATHS and what records each:  runner merge step -> work_merged (journal_events.on_stat) | GitHub auto-merge, runner saw it end -> work_merged (journal_events.on_merged)
| owner / fast path / batch / anything else -> pr_merged (here, from GitHub). A PR is covered when ANY event names it (pr_merged by number).
CHECK: `python3 tools/runner/journal_merges.py check [--hours 24]` compares the journal with GitHub's merges of the last N hours and prints the PRs the journal lacks
(exit 1 when any); `tick` runs the same compare-and-write, so a gap closes by itself within TICK_EVERY_S.
BACKFILL (acceptance 5, only where the source is exact, never guessed): merges from GitHub (mergedAt), reviews from review_log.jsonl (ts, pr, model, effort, verdict),
merges and test results from stats.jsonl (ts, issue, event). Written with the SOURCE's own time, once per event (the dedupe key is event + task / pr + second), so running it twice
adds nothing. NOT filled in: workers, lanes, incidents, owner questions, restarts, Dot requests, message wakes (no record with an exact time exists before this journal).
  python3 tools/runner/journal_merges.py check|reconcile|backfill [--hours N] [--limit N]"""
import calendar, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_journal as J
import journal_events as JE

TICK_EVERY_S = 600
TICK_LIMIT = 100
FIRST_LIMIT = 300
FIXES = re.compile(r"(?i)\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+(?:[\w.-]+/[\w.-]+)?#(\d{1,7})")
STATE = "journal_merges.json"

def _runs(runs): return Path(runs) if runs else J.runs_dir()

def _epoch(iso):
    try: return calendar.timegm(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError): return None

def merged_prs(raw):
    """gh `pr list --json number,mergedAt,body,...` rows -> [{pr, ts, issues}] for the merged ones (no mergedAt = not merged, skipped), oldest first."""
    out = []
    for p in raw or []:
        if not isinstance(p, dict) or not isinstance(p.get("number"), int): continue
        ts = _epoch(p.get("mergedAt"))
        if ts is None: continue
        issues = []
        for m in FIXES.finditer(p.get("body") or ""):
            if int(m[1]) not in issues: issues.append(int(m[1]))
        out.append({"pr": p["number"], "ts": ts, "issues": issues})
    return sorted(out, key=lambda x: x["ts"])

def _known_prs(runs, since):
    """PR numbers the journal already has an event for (pr_merged), from `since` on."""
    return {e["detail"]["pr"] for e in J.read(event="pr_merged", since=since, runs=runs) if isinstance(e.get("detail"), dict) and "pr" in e["detail"]}

def missing(runs, prs, since=None, until=None):
    """-> the merged PRs (merged_prs rows) in [since, until) that the journal has no `pr_merged` event for."""
    rows = [r for r in prs if (since is None or r["ts"] >= since) and (until is None or r["ts"] < until)]
    if not rows: return []
    have = _known_prs(runs, min(r["ts"] for r in rows) - 1)
    return [r for r in rows if r["pr"] not in have]

def reconcile(runs, prs, since=None, until=None):
    """Write a `pr_merged` event for every merged PR the journal lacks (event time = mergedAt). -> how many were written. Never raises."""
    try:
        n = 0
        for r in missing(runs, prs, since, until):
            e = JE.note(runs, "github", "pr_merged", task=r["issues"][0] if r["issues"] else None, ts=r["ts"],
                        detail={"pr": r["pr"], "issues": ",".join(str(i) for i in r["issues"][:8]) or None, "n_issues": len(r["issues"])})
            n += 1 if e else 0
        return n
    except Exception: return 0

def check(runs, prs, since, until):
    """The one-day comparison: -> {github, journal, missing: [pr...], work_merged_missing: [issue...]}. `missing` = merged on GitHub, no journal event names the PR;
    `work_merged_missing` = a fixed issue with no `work_merged` event (a merge that did not go through the runner's merge step: informational)."""
    rows = [r for r in prs if since <= r["ts"] < until]
    miss = missing(runs, prs, since, until)
    wm = {e.get("task") for e in J.read(event="work_merged", since=since, until=until + 3 * 3600, runs=runs)}
    nowm = sorted({i for r in rows for i in r["issues"] if i not in wm})
    return {"github": len(rows), "journal": len(rows) - len(miss), "missing": [r["pr"] for r in miss], "work_merged_missing": nowm}

# ---------------------------------------------------------------- backfill from exact sources
def _seen(runs, since):
    """The dedupe keys of what is already stored: (event, task or pr, second)."""
    return {(e.get("event"), e.get("task") if "pr" not in (e.get("detail") or {}) else e["detail"]["pr"], int(e["ts"])) for e in J.read(since=since, runs=runs)}

def backfill_reviews(runs, now, days=J.KEEP_DAYS):
    """review_log.jsonl (exact: ts, pr, head, model, effort, verdict) -> `review_done` events with their own time. -> how many were written."""
    try:
        import review_log
        since = now - days * 86400; seen = _seen(runs, since); n = 0
        for r in review_log.rows(runs):
            ts = r.get("ts")
            if not isinstance(ts, (int, float)) or ts < since or ("review_done", r.get("pr"), int(ts)) in seen: continue
            if JE.on_review(runs, r.get("pr"), r.get("head"), r.get("model"), r.get("effort"), r.get("kind"), r.get("verdict"), ts): n += 1
        return n
    except Exception: return 0

def backfill_stats(runs, now, days=J.KEEP_DAYS):
    """stats.jsonl (exact: ts, issue, event) -> `work_merged` and `test_result` events with their own time (the attempt is `unknown`, never guessed). -> how many."""
    try:
        since = now - days * 86400; seen = _seen(runs, since); n = 0
        for ln in (_runs(runs) / "stats.jsonl").read_text(encoding="utf-8").splitlines():
            try: r = json.loads(ln)
            except ValueError: continue
            ts, issue, ev = r.get("ts"), r.get("issue"), r.get("event")
            if not isinstance(ts, (int, float)) or ts < since or not isinstance(issue, int) or ev not in ("merged", "test_pass", "test_fail", "test_skip"): continue
            name = "work_merged" if ev == "merged" else "test_result"
            if (name, issue, int(ts)) in seen: continue
            d = {"attempt": "unknown", **({"by": r["by"]} if ev == "merged" and isinstance(r.get("by"), str) else {"result": ev[5:]} if ev != "merged" else {})}
            if JE.note(runs, "runner", name, "warn" if ev == "test_fail" else "info", task=issue, ts=ts, detail=d): n += 1
        return n
    except Exception: return 0

# ---------------------------------------------------------------- the watchdog tick and the command line
def fetch(gh, limit):
    """ONE read of the merged PRs through the runner's cached reader -> rows for merged_prs, or None when GitHub could not be read."""
    rc, out = gh("pr", "list", "--state", "merged", "--limit", str(limit), "--json", "number,mergedAt,body")
    if rc: return None
    try: return json.loads(out)
    except ValueError: return None

def tick(runs=None, now=None, gh=None):
    """Watchdog step (every minute, runs its work every TICK_EVERY_S): write the merges the journal lacks; the very first run also backfills reviews and stats.
    -> how many events were written (0 = nothing, or GitHub unreadable). Never raises."""
    try:
        d = _runs(runs); now = time.time() if now is None else now
        try: st = json.loads((d / STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError): st = {}
        if now - float(st.get("at") or 0) < TICK_EVERY_S: return 0
        if gh is None:
            import runner; gh = runner.gh
        first = not st.get("backfilled")
        raw = fetch(gh, FIRST_LIMIT if first else TICK_LIMIT)
        if raw is None: return 0
        n = reconcile(d, merged_prs(raw), since=now - J.KEEP_DAYS * 86400)
        if first: n += backfill_reviews(d, now) + backfill_stats(d, now)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{STATE}.{os.getpid()}.tmp"; tmp.write_text(json.dumps({"at": now, "backfilled": True}), encoding="utf-8"); os.replace(tmp, d / STATE)
        return n
    except Exception: return 0

def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    if not a or a[0] not in ("check", "reconcile", "backfill"): print("usage: journal_merges.py check|reconcile|backfill [--hours N] [--limit N]", file=sys.stderr); return 2
    cmd, hours, limit = a[0], 24.0, 100
    rest = a[1:]
    while rest:
        k = rest.pop(0)
        if k in ("--hours", "--limit") and rest:
            try: v = float(rest.pop(0))
            except ValueError: print("bad number", file=sys.stderr); return 2
            if k == "--hours": hours = v
            else: limit = int(v)
        else: print("unknown flag " + k, file=sys.stderr); return 2
    import runner
    raw = fetch(runner.gh, limit)
    if raw is None: print("GitHub could not be read", file=sys.stderr); return 3
    now = time.time(); prs = merged_prs(raw); runs = _runs(None)
    if cmd == "check":
        r = check(runs, prs, now - hours * 3600, now); print(json.dumps(r)); return 1 if r["missing"] else 0
    if cmd == "reconcile": print(reconcile(runs, prs, since=now - hours * 3600)); return 0
    print(json.dumps({"merges": reconcile(runs, prs), "reviews": backfill_reviews(runs, now), "stats": backfill_stats(runs, now)})); return 0

if __name__ == "__main__": sys.exit(main())

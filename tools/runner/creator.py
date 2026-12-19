#!/usr/bin/env python3
"""#4315 Creator tag on every issue + the daily creator score (no model).
- Every issue is filed with ONE label `creator:<name>` (NAMES). The one filing path tools/file.py takes `--creator` (default `agent`);
  the script filers that call gh directly add `label(name)` (test_creators.py fails with the list of filers that do not).
- score(): per creator over 7 days: score = merged / (filed minus still open under 2 days old), no-change-closed share
  (closed as not planned, or labelled wontfix/duplicate/no-change), average starts per merged task. `deploy` and `groom` are scored apart
  (kinds, not merge yield): deploy = share of its alarms closed by themselves in time (no false alarm), groom = issues it filed already ready-for-agent (readying of existing issues by the ticket groom leaves no label trace, so it is not counted).
- alarms(): ONE per day to the inspector (never the owner): productive share below 40% with at least 8 filed, or a creator with 5+ issues
  in 24 h and none merged.
Run: python3 tools/runner/creator.py score [--dry-run]   (prints the score, never alarms; the daily alarm is watchdog alarm_tick -> tick() -> alerts.py, to the inspector side, never the owner)
     python3 tools/runner/creator.py backfill [--apply]  (one-off: tags the last 15 days by exact script title; without --apply a dry run)
Only issue numbers and counts appear here, never play data."""
import calendar, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

PREFIX = "creator:"
NAMES = ("diagnosis", "followup", "retro", "deploy", "groom", "health", "main-red", "canary", "owner", "alarm", "agent", "groomer")   # #4345: groomer = the AI cleaner's own splits and root-cause issues (scored like any creator)
MACHINE = tuple(n for n in NAMES if n not in ("owner", "agent"))   # #4520: the creators that are scripts, not people or role sessions; the one list (intake_cap, task_class, world_map import it)
SEPARATE = ("deploy", "groom", "retro", "canary", "main-red")   # scored apart from merge yield (#4343 1A): alarm and report creators are measured by their own number, not by merges (deploy: closed by itself; groom: ready issues; retro, canary, main-red: share closed with no change)
YOUNG_S = 2 * 86400
WINDOW_S = 7 * 86400
LOW_SHARE, MIN_FILED, BURST_N, BURST_S = 0.4, 8, 5, 86400
NO_CHANGE_LABELS = {"wontfix", "duplicate", "no-change"}
# exact script titles of the one-off backfill (a title that is not exactly one of these is left alone)
TITLE_CREATOR = {"Daily retro": "retro", "Deploy failed": "deploy", "Main is red": "main-red"}

def label(name):
    if name not in NAMES: raise ValueError(f"unknown creator {name!r}; one of {', '.join(NAMES)}")
    return PREFIX + name

def _names(labels): return [l.get("name") if isinstance(l, dict) else l for l in labels or []]

def of_labels(labels):
    return [n[len(PREFIX):] for n in _names(labels) if isinstance(n, str) and n.startswith(PREFIX)]

def ensure(run, name):
    """Create the label when missing (`gh issue create --label` fails on an unknown label). run(argv) -> anything; never raises."""
    try: run(["gh", "label", "create", label(name), "--color", "ededed", "--description", "who filed this issue (#4315)", "--force"])
    except Exception: pass

def title_creator(title): return TITLE_CREATOR.get(title or "")

# ---------- score ----------
def _pct(a, b): return round(100 * a / b) if b else None

def score(issues, merged, starts, now, window=WINDOW_S):
    """issues: [{number, state, created (epoch), labels, not_planned}]; merged: set of issue numbers; starts: {issue: n}.
    -> {creator: {filed, merged, score, no_change_share, starts_per_merged, kind, ...}}"""
    out = {}
    for i in issues:
        if i["created"] < now - window: continue
        names = _names(i["labels"])
        for c in (of_labels(i["labels"]) or ["unknown"]):
            r = out.setdefault(c, {"filed": 0, "merged": 0, "open_young": 0, "no_change": 0, "starts": 0, "closed_self": 0, "ready": 0})
            n = i["number"]; r["filed"] += 1
            if n in merged: r["merged"] += 1; r["starts"] += starts.get(n, 1)
            if i["state"] == "open" and now - i["created"] < YOUNG_S: r["open_young"] += 1
            if i["state"] == "closed" and (i.get("not_planned") or NO_CHANGE_LABELS & set(names)): r["no_change"] += 1
            if c == "deploy" and i["state"] == "closed" and n not in merged and not i.get("not_planned"): r["closed_self"] += 1
            if c == "groom" and "ready-for-agent" in names: r["ready"] += 1
    for c, r in out.items():
        r["kind"] = c if c in SEPARATE else "merge"
        r["score"] = _pct(r["merged"], r["filed"] - r["open_young"])
        r["no_change_share"] = _pct(r["no_change"], r["filed"])
        r["starts_per_merged"] = round(r["starts"] / r["merged"], 1) if r["merged"] else None
        if c == "deploy": r["alarm_closed_share"] = _pct(r["closed_self"], r["filed"])
        if c in ("retro", "canary", "main-red"): r["own_measure"] = "no-change share"
    return out

def alarms(scores, issues, merged, now):
    """-> plain-word lines for the inspector. Deploy and groom are not merge yield: only the burst rule can name them."""
    msgs = []
    pool = {c: r for c, r in scores.items() if r["kind"] == "merge" and c != "unknown"}
    base = sum(r["filed"] - r["open_young"] for r in pool.values()); done = sum(r["merged"] for r in pool.values())
    if sum(r["filed"] for r in pool.values()) >= MIN_FILED and base and done / base < LOW_SHARE:
        worst = min((c for c in pool if pool[c]["filed"] - pool[c]["open_young"] > 0), key=lambda c: pool[c]["score"] or 0)
        msgs.append(f"Only {_pct(done, base)}% of the issues filed this week were merged (limit 40%). Worst creator: {worst} "
                    f"({pool[worst]['merged']} merged of {pool[worst]['filed']}). Next step: read its last issues, then fix or stop what it files.")
    day = {}
    for i in issues:
        if i["created"] >= now - BURST_S:
            for c in of_labels(i["labels"]): day.setdefault(c, []).append(i["number"])
    for c, ns in sorted(day.items()):
        if len(ns) >= BURST_N and not any(n in merged for n in ns):
            msgs.append(f"Creator {c} filed {len(ns)} issues in the last 24 hours and none was merged. Next step: find why it keeps filing (a loop?) and stop it.")
    return msgs

def _epoch(s): return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) if s else None

def _gh_issues(since_epoch):
    import utf8run, runner as R
    p = utf8run.run(["gh", "api", "-X", "GET", f"repos/{R.REPO}/issues", "-f", "state=all", "-f", "per_page=100", "-f",
                     "since=" + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since_epoch)), "--paginate", "--jq",
                     '.[] | select(.pull_request==null) | {number,title,state,created_at,state_reason,labels:[.labels[].name]}'], capture_output=True)
    out = []
    for l in (p.stdout or "").splitlines():
        try: d = json.loads(l); out.append({"number": d["number"], "title": d.get("title"), "state": d["state"], "created": _epoch(d["created_at"]),
                                            "labels": d["labels"], "not_planned": d.get("state_reason") == "not_planned"})
        except (ValueError, KeyError): pass
    return out

def run_daily(now=None, dry=False, issues=None, events=None, send=None):
    """-> (report text, alarm lines). Sends the alarm lines (one message) through send() unless dry."""
    import stats
    now = time.time() if now is None else now
    issues = _gh_issues(now - WINDOW_S) if issues is None else issues
    events = stats.read_events() if events is None else events
    merged = {e["issue"] for e in events if e.get("event") == "merged" and e.get("ts", 0) >= now - WINDOW_S}
    starts = {}
    for e in events:
        if e.get("event") == "start": starts[e["issue"]] = starts.get(e["issue"], 0) + 1
    sc = score(issues, merged, starts, now); msgs = alarms(sc, issues, merged, now)
    lines = [f"{c}: filed {r['filed']}, merged {r['merged']}, score {r['score']}%, no-change {r['no_change_share']}%, starts/merged {r['starts_per_merged']}"
             + (f", alarms closed by themselves {r['alarm_closed_share']}%" if "alarm_closed_share" in r else "") + (f", filed ready-for-agent {r['ready']}" if c == "groom" else "") + (" (alarm/report: own measure, no-change share)" if r.get("own_measure") else "")
             for c, r in sorted(sc.items())]
    text = "Creator score (7 days):\n" + "\n".join(lines)
    try: text += __import__("loops").creator_note(sc)          # #4347 4C: loop cases and not-needed closes per creator; scores creator:groomer (under 60 percent: its splits off)
    except Exception: pass
    if msgs:
        text += "\nALARM:\n" + "\n".join(msgs)
        if not dry and send: send("\n".join(msgs))
    return text, msgs

def tick(now, runs, issues=None, events=None, send=None):
    """Once per local day (state .runs/creator_score.json): the score + the alarm. Never raises. -> report text or None. Skipped under OREN_TEST unless issues are given."""
    import os
    if issues is None and os.environ.get("OREN_TEST"): return None
    try:
        day = time.strftime("%Y-%m-%d", time.localtime(now)); sp = Path(runs) / "creator_score.json"
        try: last = json.loads(sp.read_text(encoding="utf-8")).get("day")
        except (OSError, ValueError, AttributeError): last = None
        if last == day: return None
        text, _ = run_daily(now, issues=issues, events=events, send=send)
        sp.parent.mkdir(parents=True, exist_ok=True); sp.write_text(json.dumps({"day": day}), encoding="utf-8")
        return text
    except Exception: return None

def backfill(issues, apply=False, run=None, now=None):
    """The last 15 days, no creator label yet, exact script title -> [(number, creator)]. apply: adds the label through run(argv)."""
    now = time.time() if now is None else now
    todo = [(i["number"], title_creator(i.get("title"))) for i in issues
            if i["created"] >= now - 15 * 86400 and not of_labels(i["labels"]) and title_creator(i.get("title"))]
    if apply and run:
        for n, c in todo: ensure(run, c); run(["gh", "issue", "edit", str(n), "--add-label", label(c)])
    return todo

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["score"] and set(a[1:]) <= {"--dry-run"}:
        print(run_daily(dry=True)[0])   # the live alarm goes only through the watchdog tick (alerts.py)
    elif a[:1] == ["backfill"] and set(a[1:]) <= {"--apply"}:
        import utf8run, runner as R
        todo = backfill(_gh_issues(time.time() - 15 * 86400), apply="--apply" in a,
                        run=lambda argv: utf8run.run([*argv, "--repo", R.REPO], capture_output=True))
        print(("tagged" if "--apply" in a else "dry run, would tag") + f" {len(todo)}: " + ", ".join(f"#{n}={c}" for n, c in todo))
    else: print(__doc__); sys.exit(2)

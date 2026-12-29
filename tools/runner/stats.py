"""Timing stats from .runs/stats.jsonl. `python stats.py` prints a short report; `--models` the model audit; `--machines` cloud against per-machine lane runs (#5325)."""
from token_settlement import apply_receipts
import calendar, json, os, sys, threading, time
from pathlib import Path
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

LOG = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs") / "stats.jsonl"   # #229

def mark_reopen(n, runs=None):
    """#4213: a tool reopened issue n on purpose; health Q5 leaves it out. Never raises."""
    try:
        path = Path(runs) / LOG.name if runs else LOG
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(time.time()), "issue": int(n), "lane": "", "event": "reopen"}) + chr(10))
    except Exception: pass

_EVENTS = globals().get("_EVENTS") or {}                       # path -> the parsed file, kept over a module reload
_EVENTS_LOCK = globals().get("_EVENTS_LOCK") or threading.Lock()
_GUARD = 256                                                    # bytes before the read end that must be unchanged for a tail parse

def _parse_lines(data):
    out = []
    for line in data.decode("utf-8", "replace").splitlines():
        if not line.strip(): continue
        try: out.append(json.loads(line))
        except ValueError: pass
    return out

def read_events(path=LOG):
    """The events of stats.jsonl. #5847: the file (several MB, read by many steps) is parsed once: an unchanged file is not read again, and of an
    appended one only the new lines are parsed. -> the caller's own list; the event dicts are shared, so never change one."""
    with _EVENTS_LOCK:
        try:
            st = os.stat(path)
            key = (st.st_ino, st.st_mtime_ns, st.st_size)
            c = _EVENTS.get(str(path))
            if c and c["key"] == key:
                if "view" not in c:
                    c["view"] = apply_receipts(c["events"] + c["torn"])
                return c["view"].copy()
            with open(path, "rb") as f:
                if c and c["key"][0] == st.st_ino and st.st_size > c["key"][2]:
                    f.seek(c["end"] - len(c["guard"]))
                    if f.read(len(c["guard"])) != c["guard"]: c = None      # rewritten in place, not appended
                else: c = None
                if not c: f.seek(0)
                data = f.read()
        except OSError:
            _EVENTS.pop(str(path), None)
            return []
        cut = data.rfind(b"\n") + 1                               # a last line with no newline may still be growing: parsed, never kept
        events = (c["events"] if c else []) + _parse_lines(data[:cut])
        torn = _parse_lines(data[cut:])
        view = apply_receipts(events + torn)
        _EVENTS[str(path)] = {"key": key, "events": events, "torn": torn, "view": view, "end": (c["end"] if c else 0) + cut,
                              "guard": ((c["guard"] if c else b"") + data[:cut])[-_GUARD:]}
        return view.copy()

def _avg(xs): return sum(xs) / len(xs) if xs else None

def compute(events, now=None):
    """Per issue (latest start): build, review, fix_rounds, merge seconds; plus totals."""
    now = time.time() if now is None else now
    per = {}
    for e in sorted(events, key=lambda e: e["ts"]):
        n = e["issue"]
        if e["event"] == "start": per[n] = {"issue": n, "start": e["ts"], "fix_rounds": 0}; continue
        p = per.get(n)
        if not p: continue
        ev, ts = e["event"], e["ts"]
        if ev == "worker_done" and "build" not in p: p["build"] = ts - p["start"]; p["_wd"] = ts
        elif ev == "review_pass" and "_wd" in p: p["review"] = ts - p["_wd"]
        elif ev == "review_fix": p["fix_rounds"] += 1
        elif ev == "merged": p["merge"] = ts - p["start"]; p["merged_at"] = ts
        elif ev in ("parked", "blocked"): p[ev] = p.get(ev, 0) + 1
    issues = []
    for p in per.values():
        issues.append({k: v for k, v in p.items() if not k.startswith("_")})
    merged = [p for p in issues if "merge" in p]
    totals = {
        "merged_24h": sum(1 for p in merged if p["merged_at"] > now - 86400),
        "merged_total": len(merged),
        "avg_merge": _avg([p["merge"] for p in merged]),
        "avg_build": _avg([p["build"] for p in issues if "build" in p]),
        "avg_review": _avg([p["review"] for p in issues if "review" in p]),
        "parked": sum(p.get("parked", 0) for p in issues),
        "blocked": sum(p.get("blocked", 0) for p in issues),
    }
    return {"issues": issues, "totals": totals}

def finish_rate(events, now=None, gated=(), alone=False):
    """#148, #2829: -> (finished, started) in the last 24 h: distinct issues with a merged event of any `by` / started.
    alone=True: only the runner's own merges (second number). gated = issues waiting only on an owner gate: not counted as started unless merged."""
    now = time.time() if now is None else now
    ev = [e for e in events if e.get("ts", 0) > now - 86400]
    done = {e["issue"] for e in ev if e.get("event") == "merged" and (not alone or e.get("by", "runner") == "runner")}
    begun = {e["issue"] for e in ev if e.get("event") == "start"}
    done &= begun                                           # only issues started in the window (a merge of an older start is not this rate)
    started = begun - (set(gated) - done)
    return (len(done), len(started))

def owner_wait_prs(prs, state):
    """#2855: numbers of open PRs that mergegap marked as waiting only for the owner's merge-OK on their CURRENT head (state = .runs/mergegap.json)."""
    return {p["number"] for p in prs if (state.get(str(p["number"])) or {}).get("owner") and state[str(p["number"])]["owner"] == p.get("headRefOid")}

def declined_prs(prs, state):
    """#3451: numbers of open PRs whose CURRENT head got the owner's 'not now' (state .runs/mergegap.json 'declined', or 'notnow' = carried over merges of main, #3952): held by his answer, not waiting for it."""
    return {p["number"] for p in prs if p.get("headRefOid") and p["headRefOid"] in ((state.get(str(p["number"])) or {}).get("declined"), (state.get(str(p["number"])) or {}).get("notnow"))}

def owner_no_prs(prs, state):
    """#3952: the ONE list of open PRs held by the owner's 'no' / 'not now' on their current head: declined_prs (the sweep's state, carried over merges of main) and his noted answers."""
    import merge_ok, owner_q
    out = declined_prs(prs, state)
    for p in prs:
        try:
            if (n := merge_ok.noted(p.get("number"), p.get("headRefOid") or "")) and owner_q.refusal(n.get("answer")): out.add(p["number"])
        except Exception: pass
    return out

def mergegap_state():
    try: return json.loads((LOG.parent / "mergegap.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def finish_numbers(events, now, prs, state):
    """#2829: the ONE place the finish numbers come from (dashboard and watchdog alarm both call it).
    -> dict finished (merged by anyone) / started (owner-gate waits left out) / alone (merged by the runner alone) / waiting_owner (started, unmerged, only the owner's gate missing)."""
    gated = {pr_issue(p) for p in prs if p["number"] in owner_wait_prs(prs, state)} - {0}
    held = gated | ({pr_issue(p) for p in prs if p["number"] in declined_prs(prs, state)} - {0})      # #3451: his 'not now' holds the PR too: not a miss, but not "waiting" either
    finished, started = finish_rate(events, now, held)
    ev = [e for e in events if e.get("ts", 0) > (time.time() if now is None else now) - 86400]
    waiting = len({e["issue"] for e in ev if e.get("event") == "start"} & gated) - len({e["issue"] for e in ev if e.get("event") == "merged"} & gated)
    return {"finished": finished, "started": started, "alone": finish_rate(events, now, held, alone=True)[0], "waiting_owner": max(0, waiting)}

def fmt(s):
    if s is None: return "-"
    m = round(s / 60)
    return f"{m}m" if m < 90 else f"{s / 3600:.1f}h"

def report(events, now=None, orders=None):
    """#1860: orders = owner_order.orders(cache): adds the OWNER-ORDER open-to-done line."""
    r = compute(events, now); t = r["totals"]
    lines = [f"merged: {t['merged_24h']} in 24h, {t['merged_total']} total; parked {t['parked']}, blocked {t['blocked']}",
             f"avg time to merge {fmt(t['avg_merge'])}; avg build {fmt(t['avg_build'])}, review {fmt(t['avg_review'])}"]
    if r["issues"]:
        p = max(r["issues"], key=lambda p: p["start"])
        lines.append(f"last #{p['issue']}: build {fmt(p.get('build'))}, review {fmt(p.get('review'))}, "
                     f"fix rounds {p['fix_rounds']}, merge {fmt(p.get('merge'))}")
    if orders is not None:
        import owner_order; lines.append(owner_order.metric_line(orders, time.time() if now is None else now))
    return "\n".join(lines)

# ---------- #717: model x effort audit (deterministic, reads only stats.jsonl + issue labels) ----------
RANK = {"haiku": 0, "sonnet": 1, "opus": 2, "fable": 3}
EFFORT = {"low": 0, "medium": 1, "high": 2, "xhigh": 3, "max": 4}
HIGH = {"high", "xhigh", "max"}
SKIP_OVER = ("design", "ui", "kid", "security", "save", "sync")   # never OVER: design/kid UI, security/save/sync

def _effort(e): return e.get("effort") if e.get("effort") in EFFORT else "medium"   # no effort (before #713) = medium
def _model(e): return e.get("model") if e.get("model") in RANK else "sonnet"

def models_data(events, labels=None, now=None):
    """-> per issue (latest start): lane, model, effort, fix count, merged?, worker seconds, lines, files, upgraded.
    labels: issue number -> label names. The reviewer is not looked at (always Opus)."""
    per = {}
    for e in sorted(events, key=lambda e: e["ts"]):
        n, ev = e["issue"], e["event"]
        if ev == "start":
            old = per.get(n)
            m, f = _model(e), _effort(e)
            up = bool(old and (old["up"] or RANK[m] > RANK[old["model"]] or EFFORT[f] > EFFORT[old["effort"]]))
            per[n] = {"issue": n, "lane": e.get("lane") or "?", "model": m, "effort": f, "start": e["ts"], "fix": 0,
                      "merged": None, "work": None, "lines": None, "files": None, "up": up}
            continue
        p = per.get(n)
        if not p: continue
        if ev == "fix_done": p["fix"] += 1
        elif ev == "worker_done" and p["work"] is None: p["work"] = e["ts"] - p["start"]
        elif ev == "merged":
            p["merged"] = e["ts"]
            for k in ("lines", "files"):
                if isinstance(e.get(k), int): p[k] = e[k]
    out = []
    for p in per.values():
        L = [l.lower() for l in (labels or {}).get(p["issue"], [])]
        p["labels"] = L
        p["first"] = p["merged"] is not None and p["fix"] == 0 and not p["up"]
        p["under"] = p["fix"] >= 2 or p["up"]
        p["over"] = (p["merged"] is not None and p["fix"] == 0 and not p["up"] and (p["model"] == "opus" or p["effort"] in HIGH)
                     and p["lines"] is not None and p["lines"] <= 60 and p["files"] is not None and p["files"] <= 3
                     and not any(w in l.replace("-", " ").replace(":", " ").split() for l in L for w in SKIP_OVER))
        out.append(p)
    return out

def _median(xs):
    xs = sorted(xs); n = len(xs)
    return None if not n else xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

def models_table(data):
    rows = {}
    for p in data: rows.setdefault((p["model"], p["effort"], p["lane"]), []).append(p)
    lines = ["model x effort x lane       issues  first-time  FIX/merged  median worker"]
    for k in sorted(rows, key=lambda k: (RANK[k[0]], EFFORT[k[1]], k[2])):
        r = rows[k]; mg = [p for p in r if p["merged"]]
        first = f"{100 * sum(p['first'] for p in mg) // len(mg)}%" if mg else "-"
        fpm = f"{sum(p['fix'] for p in mg) / len(mg):.1f}" if mg else "-"
        lines.append(f"{'/'.join(k):<27} {len(r):>6}  {first:>10}  {fpm:>10}  {fmt(_median([p['work'] for p in r if p['work'] is not None])):>13}")
    return "\n".join(lines if rows else ["no runs yet"])

def models_lists(data):
    """-> (UNDER issues, OVER issues)"""
    return [p for p in data if p["under"]], [p for p in data if p["over"]]

# ---------- #5325: cloud runs against the runs on each machine ----------
PLACE_DAYS = 30

def places_table(events, now=None, days=PLACE_DAYS):
    """One line per place (cloud, or the machine a local run was on; a cloud start that was refused and ran local counts as local): runs started, first review that passed, median minutes from start to the worker's end,
    average tokens of the worker and its fix rounds (input + output, no cache reads) over the runs that reported them. A number nobody recorded is '-', never 0."""
    now = time.time() if now is None else now
    rows, runs, cur = {}, [], {}
    local = lambda e: e.get("machine") or "local (no machine name)"
    for e in sorted(events, key=lambda e: e.get("ts", 0)):
        n, ev = e.get("issue"), e.get("event")
        if ev == "start":
            place = "not recorded" if not e.get("where") else "cloud" if e["where"] != "local" else local(e)
            cur[n] = {"place": place, "start": e["ts"], "work": None, "first": None, "tokens": 0}
            if e["ts"] > now - days * 86400: runs.append(cur[n])
        elif r := cur.get(n):
            if ev == "worker_done" and e.get("where") == "local" and r["place"] == "cloud": r["place"] = local(e)
            if ev == "worker_done" and r["work"] is None: r["work"] = e["ts"] - r["start"]
            if ev in ("review_pass", "review_fix") and r["first"] is None: r["first"] = ev == "review_pass"
            if ev in ("worker_done", "fix_done"): r["tokens"] += (e.get("input") or 0) + (e.get("output") or 0)
    for r in runs: rows.setdefault(r["place"], []).append(r)
    lines = [f"lane runs of the last {days} days", f"{'place':<24} {'runs':>5}  {'first review passed':>20}  {'minutes':>8}  tokens per run"]
    for place in sorted(rows, key=lambda p: (p != "cloud", p)):
        rs = rows[place]; seen = [r["first"] for r in rs if r["first"] is not None]; tk = [r["tokens"] for r in rs if r["tokens"]]; work = _median([r["work"] for r in rs if r["work"] is not None])
        lines.append(f"{place:<24} {len(rs):>5}  {f'{100 * sum(seen) // len(seen)}% ({sum(seen)} of {len(seen)})' if seen else '-':>20}  {'-' if work is None else round(work / 60):>8}  "
                     + (f"{round(sum(tk) / len(tk))} ({len(tk)} of {len(rs)} runs)" if tk else "-"))
    return "\n".join(lines if rows else ["no lane runs in the last " + str(days) + " days"])

MODELS_DOC = Path(__file__).resolve().parents[2] / "docs" / "agents" / "models.md"
HIT_DAYS = 7

def table_rows(doc=None):
    """#3068: the rows of the 'task type -> model, effort' table in docs/agents/models.md -> [(task type, model, effort)]."""
    rows = []
    try: text = (doc or MODELS_DOC).read_text(encoding="utf-8")
    except OSError: return rows
    for ln in text.splitlines():
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and len(c) == 3 and c[1].lower() in ("opus", "sonnet", "haiku", "fable"):
            rows.append((c[0], c[1].lower(), c[2].split()[0].lower()))
    return rows

def recent(data, now=None, days=HIT_DAYS):
    now = time.time() if now is None else now
    return [p for p in data if (p["merged"] or p["start"]) > now - days * 86400]

def hits_by_type(data, now=None, days=HIT_DAYS):
    """(model, effort) -> UNDER+OVER hits in the last `days`; 3+ = a row of docs/agents/models.md with that model and effort changes."""
    h = {}
    for p in recent(data, now, days):
        if p["under"] or p["over"]: h[(p["model"], p["effort"])] = h.get((p["model"], p["effort"]), 0) + 1
    return h

def models_line(data, now=None, seen=None):
    """The one nightly `MODELS:` line (#3068). The finding names the table row(s) that model/effort stands for, the inbox acts,
    and a finding already in `seen` (a set the caller keeps between nights) is not reported again."""
    w = recent(data, now); u, o = models_lists(w)
    head = f"MODELS: {len(w)} issues, UNDER {len(u)}, OVER {len(o)} in the last {HIT_DAYS} days"
    rows = table_rows(); out = []; held = []
    hot = {f"{m}/{e}": c for (m, e), c in hits_by_type(data, now).items() if c >= 3}
    if seen is not None: seen.intersection_update(hot)      # cooled down below 3 hits: a later finding is reported again
    for key, c in sorted(hot.items()):
        if seen is not None and key in seen: held.append(key); continue
        m, e = key.split("/")
        names = [r[0].split(" (")[0][:40] for r in rows if r[1] == m and r[2] == e] or ["no row with this model/effort: add one"]
        out.append(f"{key} {c} hits: row {' | '.join(names)}")
        if seen is not None: seen.add(key)
    if out: return head + f"; inbox: change one row of docs/agents/models.md: {'; '.join(out)}"
    return head + (f"; already sent to inbox: {', '.join(held)}" if held else "; no row to change")

def models_report(events, labels=None, now=None):
    d = models_data(events, labels, now); u, o = models_lists(d)
    fmt_l = lambda ps: ", ".join(f"#{p['issue']} ({p['model']}/{p['effort']}, {p['lane']}, FIX {p['fix']}{', upgraded' if p['up'] else ''})" for p in ps) or "none"
    return "\n".join([models_table(d), f"UNDER: {fmt_l(u)}", f"OVER: {fmt_l(o)}", models_line(d, now)])

def issue_labels():
    """issue number -> label names from .runs/gh_cache.json (best effort; empty when unreadable)."""
    try:
        import ghcache
        c = ghcache.load() or {}
        return {i["number"]: [x["name"] for x in i.get("labels", [])] for i in c.get("open", []) + c.get("closed", [])}
    except Exception: return {}

# ---------- #851: every merged PR gets one `merged` event, also auto-merge and merges by hand ----------
import re
_CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
RUNNER_SLACK = 6 * 3600     # a runner `merged` event without a PR number covers a PR of its issue merged within this time

def _epoch(iso):
    try: return int(calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError): return 0

def pr_issue(pr):
    """Pure: the issue a PR is for: `Closes/Fixes #n` in the body, else the branch lane/<n> or claude/github-issue-<n>-..., else the title's #n; 0 if unknown."""
    m = _CLOSES.search(pr.get("body") or "")
    if m: return int(m.group(1))
    m = re.match(r"(?:lane/|claude/github-issue-)(\d+)", pr.get("headRefName") or "")
    if m: return int(m.group(1))
    m = re.search(r"#(\d+)", pr.get("title") or "")
    return int(m.group(1)) if m else 0

def merge_events(prs, events, now=None, days=7):
    """Pure: the `merged` events still missing for the merged PRs of the last `days`: [{ts, issue, lane, event, pr, by, merged_at}].
    Recorded already = an event with this `pr`, or a runner event (no `pr`) of the same issue within RUNNER_SLACK of the merge.
    by: runner (the runner's own event covers it; never written again), auto (GitHub auto-merge was on), hand (anything else)."""
    now = time.time() if now is None else now
    have = {e["pr"] for e in events if e.get("event") == "merged" and "pr" in e}
    runner = [e for e in events if e.get("event") == "merged" and "pr" not in e]
    out = []
    for p in sorted(prs, key=lambda p: p.get("mergedAt") or ""):
        at = _epoch(p.get("mergedAt"))
        if not at or at < now - days * 86400 or p.get("number") in have: continue
        n = pr_issue(p)
        if any(e.get("issue") == n and abs(e.get("ts", 0) - at) <= RUNNER_SLACK for e in runner): continue
        lane = next((e.get("lane") for e in events if e.get("issue") == n and e.get("lane")), "")
        out.append({"ts": at, "issue": n, "lane": lane, "event": "merged", "pr": p["number"], "by": "auto" if p.get("autoMergeRequest") else "hand",
                    "merged_at": p["mergedAt"]})
        have.add(p["number"])
    return out

def record_merges(prs, now=None, days=7, path=LOG, dry=False):
    """Append the missing events to stats.jsonl (dry: only count); -> the list. Safe to call every minute."""
    new = merge_events(prs, read_events(path), now, days)
    if new and not dry:
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in new))
    return new

def merged_by(events, now=None, hours=24):
    """-> {by: distinct merged PRs/issues in the last `hours`}; an event without `by` is the runner's."""
    now = time.time() if now is None else now
    seen = {}
    for e in events:
        if e.get("event") == "merged" and e.get("ts", 0) > now - hours * 3600:
            seen[e.get("pr") or ("i", e.get("issue"), e.get("ts"))] = e.get("by", "runner")
    c = {}
    for b in seen.values(): c[b] = c.get(b, 0) + 1
    return c

def merged_count(events, lo, hi):
    """Pure (#3557): merged PRs with lo < ts <= hi. An event with a `pr` counts once per PR, so an issue with many PRs counts them all. An event without a PR
    number (an old runner line) counts once per issue, and not at all next to a numbered event of its issue within RUNNER_SLACK (the same merge, recorded twice)."""
    near = [e for e in events if e.get("event") == "merged" and lo - RUNNER_SLACK < e.get("ts", 0) <= hi + RUNNER_SLACK]
    numbered = [e for e in near if e.get("pr")]
    twin = lambda e: any(x.get("issue") == e.get("issue") and abs(x["ts"] - e["ts"]) <= RUNNER_SLACK for x in numbered)
    mine = [e for e in near if lo < e["ts"] <= hi]
    return len({e["pr"] for e in mine if e.get("pr")}) + len({e.get("issue") for e in mine if not e.get("pr") and not twin(e)})

def backfill(days=7, apply=False, run=None):
    """One time: `python3 stats.py --backfill [--apply]`. Without --apply it only prints how many events it would write (dry run)."""
    import subprocess
    run = run or (lambda: utf8run.run(["gh", "pr", "list", "--repo", __import__("repos").INFRA, "--state", "merged", "--limit", "300",
                  "--json", "number,title,body,headRefName,mergedAt,autoMergeRequest"], capture_output=True, timeout=120).stdout)
    new = record_merges(json.loads(run() or "[]"), days=days, dry=not apply)
    return f"backfill {days} days: {len(new)} merged events {'written' if apply else 'would be written (dry run; add --apply)'}"

def _orders_now():
    """#1860: the owner orders from the gh cache (None when it cannot be read: no line)."""
    try:
        import owner_order, ghcache; c = ghcache.load()
        return owner_order.orders(c) if c else None
    except Exception: return None

if __name__ == "__main__":
    if "--backfill" in sys.argv: print(backfill(apply="--apply" in sys.argv))
    elif "--machines" in sys.argv: print(places_table(read_events()))
    else: print(models_report(read_events(), issue_labels()) if "--models" in sys.argv else report(read_events(), orders=_orders_now()))

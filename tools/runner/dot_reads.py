#!/usr/bin/env python3
"""#2189 the dot's three read ops (T0), answered ONLY from the watchdog's gh cache (.runs/gh_cache.json): this module never runs gh (budget guard).
  python3 tools/runner/dot_reads.py ci_state [number] | open_bugs | owner_questions_open | task_card <number> | usage_line
A stale or missing cache -> ONE line saying so. Output is short neutral text; a line with a secret, the kid name or play data is replaced by 'withheld'.
Read only: no gate, merge, label or comment is possible here (it starts no process and writes nothing)."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import causes, ghcache, eta as E, no_lane, owner_q as OQ, slack_bridge as B

def _kid_names():
    import dot_request                                 # the one place that reads the kid names (private file + KID_NAME secret)
    return dot_request._names()

def _line(t, names=None): return "withheld (matched a privacy rule)" if B.scan(t, _kid_names() if names is None else names) else B.clean(" ".join(str(t).split()), 160)

def nameref(n, i):
    """#2413: name first, number after (the cached title, through the privacy line); no title says so."""
    t = (i or {}).get("title")
    return f"{_line(t)[:60] if t else 'name not cached'} (#{n})"

def _age(c, now): return int((now - c.get("ts", 0)) / 60)

def _names(i): return [l["name"] if isinstance(l, dict) else l for l in i.get("labels", [])]

def _issues(c): return {i["number"]: i for i in (c.get("open") or []) + (c.get("closed") or [])}

def _review(p):
    for cm in reversed(p.get("comments") or []):
        m = re.search(r"VERDICT:\s*(\w+)", cm.get("body") or "")
        if m: return m[1]
    return "none"

def ci_state(c, number=None, now=None):
    now = now or time.time(); out = []
    prs = [p for p in c.get("prs") or [] if str(p.get("state", "")).upper() == "OPEN"]
    try: m = json.loads((ghcache.RUNS / "main_ci.json").read_text(encoding="utf-8")).get("state")
    except Exception: m = None
    out.append(f"main: {m or 'no checks info'}")
    for p in prs[:10]:
        r = (p.get("statusCheckRollup") or [{}])[0].get("state") if p.get("statusCheckRollup") else None
        out.append(f"PR {nameref(p['number'], p)}: CI {r or 'pending'}, review {_review(p)}{', draft' if p.get('isDraft') else ''}")
    out.append(f"open PRs: {len(prs)}")
    d = ((c.get("deploys") or {}).get(ghcache.REPO) or [{}])[0]
    ctx = next(iter((d.get("ctx") or {}).values()), None)
    out.append("last deploy: " + (f"{ctx.get('state')} ({d.get('title', '')[:60]})" if ctx else "unknown"))
    if number:
        out.append(E.format_eta(E.eta(int(number), _issues(c), E.stats.read_events(), now, lanes=E.allowed_lanes()), now).split(" [")[0])
    return out

def open_bugs(c, now=None):
    now = now or time.time(); iss = _issues(c); out = []
    for i in sorted(c.get("open") or [], key=lambda i: i["number"]):
        l = _names(i); p = next((x for x in ("P0", "P1") if x in l), None)
        if not p or "bug" not in l and "owner-reported" not in l and p != "P0": continue
        age = int((now - E.time.mktime(time.strptime(i["createdAt"][:19], "%Y-%m-%dT%H:%M:%S"))) / 86400) if i.get("createdAt") else "?"
        bl = [b for b in E.blockers(i) if E._open(iss.get(b))]
        wait = "blocked by " + ", ".join(nameref(b, iss.get(b)) for b in bl) if bl else "owner OK" if {"owner-merge", "ready-for-human"} & set(l) else "in progress" if "in-progress" in l else "ready" if "ready-for-agent" in l else "triage"
        out.append(f"{nameref(i['number'], i)} {p} {age}d: waits for {wait}")
    return out or ["no open P0/P1 bugs"]

def owner_questions_open(c, now=None):
    q = next((i for i in c.get("open") or [] if i.get("title") == OQ.TITLE), None)
    if not q: return ["no questions issue in the cache"]
    qs = OQ.open_questions(q.get("comments") or [])
    try: tx = OQ._state().get("texts", {})            # the question text lives only in the private local store, never on GitHub (#877)
    except Exception: tx = {}
    out = [f"{x['key']} class {'B' if x.get('gates') else 'A'}: {(tx.get(x['key']) or {}).get('text') or x['window'] or '(no text)'}" for x in qs]
    if q.get("comments_cut"): out.append("(only the latest comments are cached)")
    return out or ["no open owner questions"]

def task_card(c, number, now=None):
    """#2195 one card: id, status (queued/active/blocked/done), blocker, result, ETA. Cache only."""
    now = now or time.time(); iss = _issues(c); i = iss.get(int(number))
    if not i: return [f"#{number}: not in the cache"]
    l = _names(i); n = i["number"]
    bl = [b for b in E.blockers(i) if E._open(iss.get(b))]
    if not E._open(i): st = "done"
    elif bl or no_lane.held(l) or {"owner-merge", "ready-for-human"} & set(l): st = "blocked"
    elif "in-progress" in l: st = "active"
    else: st = "queued"
    blocker = ", ".join(nameref(b, iss.get(b)) for b in bl) or ("owner step" if {"owner-merge", "ready-for-human"} & set(l) else "none")
    pr = next((p for p in c.get("prs") or [] if re.search(rf"(?i)\b(fixes|closes|resolves|refs)\s+(\S+)?#{n}\b", p.get("body") or "")), None)
    res = "none yet"
    if pr: res = f"PR {pr.get('url') or '#' + str(pr['number'])}"
    elif st == "done":
        k = next((m[1] for cm in reversed(i.get("comments") or []) for m in [re.search(r"(?:RESULT|VERDICT):\s*(\w+)", cm.get("body") or "")] if m), None)
        res = f"closed, {k}" if k else "closed"
    out = [f"{nameref(n, i)}: {st}", f"blocker: {blocker}", f"result: {res}"]
    out.append("ETA: " + (E.format_eta(E.eta(n, iss, E.stats.read_events(), now, lanes=E.allowed_lanes()), now).split(" [")[0].split(": ", 1)[-1] if st != "done" else "none (done)"))
    return out

def usage_line(now=None):
    """#2190 the last daily line usage_report.tick recorded (.runs/usage_report.txt): the SAME text usage_report.py prints, no key, no money action.
    No report recorded yet (or an unreadable file) -> one honest line, never a guess."""
    try: last = [l for l in (ghcache.RUNS / "usage_report.txt").read_text(encoding="utf-8").splitlines() if l.strip()][-1]
    except (OSError, IndexError): return "usage line unavailable: no daily usage report recorded yet"
    return "withheld (matched a privacy rule)" if B.scan(last, _kid_names()) else " ".join(last.split())

def idle_lanes(now, path=None):
    """#2329: idle lane-hours of the last 24 h from .runs/idle_lanes.jsonl (the watchdog writes one sample per 10 min: free lanes while ready work waits)."""
    try: rows = [json.loads(l) for l in (path or ghcache.RUNS / "idle_lanes.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError): return "idle lane-hours: not recorded"
    rows = [r for r in rows if r.get("ts", 0) >= now - 86400]
    return f"idle lane-hours (24 h): {sum(r.get('idle', 0) for r in rows) / 6:.1f}" if rows else "idle lane-hours: not recorded"

def throughput(now=None):
    """#2191 the trends numbers as counts (no issue number, title or name): merges/h (6 h), reviews and blocked-by-cause (24 h), from stats.jsonl + runner.log.
    Idle lane minutes are not recorded anywhere yet: said plainly, never guessed."""
    import collections, trends
    now = now or time.time(); ev = [e for e in E.stats.read_events() if e.get("ts", 0) >= now - 86400]
    if not ev: return ["throughput: no events recorded in the last 24 h"]
    m6 = len({e.get("pr") or ("i", e.get("issue"), e.get("ts")) for e in ev if e.get("event") == "merged" and e["ts"] >= now - 6 * 3600})
    ps, real = causes.review_counts(ev); fx = len(real)      # #2026: the same count as F6
    try: log = (ghcache.RUNS / "runner.log").read_text(encoding="utf-8", errors="replace")
    except OSError: log = ""
    by = collections.Counter(k for _, k in trends.blocked_lines(log, now - 86400))
    return [f"merges/h: {m6 / 6:.1f} ({m6} merges in 6 h)", f"reviews {ps} pass / {fx} fix (24 h)",
            "blocked by cause (24 h): " + ("; ".join(f"{k} x{n}" for k, n in by.most_common(3)) if by else "none"),
            idle_lanes(now)]

def cutover_state(c, now=None):
    """#2191 the three-repos line (from the gh cache, never gh) + how many owner to-do items the watchdog last saw open."""
    import three_repos
    try: tr = three_repos.one_line(three_repos.live_rows(c, lambda *a, **k: (1, "")))
    except Exception: tr = "three repos: unknown (skill three-repos)"
    try: n = f"{len(json.loads((ghcache.RUNS / 'owner_todo.json').read_text(encoding='utf-8')).get('seen', []))} open"
    except Exception: n = "unknown"
    return [tr, f"owner to-do: {n} (as of the last watchdog pass)"]

def answer(op, number=None, now=None, cache=None):
    """-> one short text. Stale/missing cache: one line, nothing else is read."""
    now = now or time.time()
    if op == "usage_line": return usage_line(now)      # #2190: reads the usage report file, not the gh cache
    if op == "snapshot": import dot_snapshot; return dot_snapshot.snapshot(now)      # #2276: local files only (board, usage, main_ci, card), no gh cache
    if op == "throughput": return "\n".join(_line(l) for l in throughput(now))      # #2191: stats + runner log files
    state, age = ghcache.freshness(now)
    if state != "ok": return f"cache {state}" + (f" ({age // 60} min old)" if age else "") + ": the watchdog cache cannot answer now"
    c = ghcache.load()
    fn = {"ci_state": lambda: ci_state(c, number, now), "open_bugs": lambda: open_bugs(c, now), "owner_questions_open": lambda: owner_questions_open(c, now), "cutover_state": lambda: cutover_state(c, now), "task_card": lambda: task_card(c, number, now)}[op]
    nm = _kid_names()
    return "\n".join(_line(l, nm) for l in fn())

def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in ("ci_state", "open_bugs", "owner_questions_open", "task_card", "usage_line", "throughput", "cutover_state", "snapshot") or len(a) > 2 or a[0] == "task_card" and not (len(a) == 2 and a[1].isdigit()): print("usage: dot_reads.py ci_state [number]|open_bugs|owner_questions_open|task_card <number>|usage_line|throughput|cutover_state|snapshot"); return 2
    print(answer(a[0], a[1] if len(a) > 1 else None)); return 0

if __name__ == "__main__": sys.exit(main())

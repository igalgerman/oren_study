"""#949 owner console: the TOPICS table (one row per topic, colour + status + ETA, a project column) and the from-X-to-Y view of what merged.
A plain script, NO model: the watchdog tick rebuilds the view from the local gh cache (ghcache.json, no per-issue call) and pushes it to the
console API (/api/console/topics, push key). The only gh call is ONE REST search per repo for the merged PRs of the last WINDOW_DAYS, and only when
the set of merged PRs in the cache changed (a merge); a refresh with nothing new makes no gh call. Never a Claude session, sub-agent or artifact.
Topic of an issue (every issue in exactly one): 1. an `epic:<name>` label, 'Part of (epic) #n' in the body (the epic itself too), 2. a title prefix
('PC setup 2/4: ...', 'Console: ...'), 3. its 'Blocked by' chain (the blocker's topic, else one topic per connected chain).
ETA only from eta.py (queue position + measured merge rate); no basis -> none ('—'). Range counts come from the same rows the card sums.
`range`: a date-only <to> counts that whole day (as gh search does); a <from> before the window start is cut to it, with a note.
CLI: python tools/runner/topics.py [show | range <from> <to> | tick]    (dates ISO, e.g. 2026-11-20 or 2026-11-20T08:00:00Z)"""
import hashlib, json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM
import eta as ETA
import ghcache
import israel_time as IL
import projects as P
import runner as R
import stats
import task_state as TS

WINDOW_DAYS = 14              # events kept for the range picker
PUSH_EVERY_S = 300            # the view is pushed when it changed, and at least this often (the card shows "data from HH:MM")
MAX_TOPICS, MAX_ITEMS, MAX_EVENTS = 150, 8, 2000
MAX_PAGES = 5                 # search pages (100 PRs each) of one refresh
STATE = R.RUNS / "topics.json"
NEED = {"ready-for-human", "owner-merge"}                  # an open issue with one of these waits for the owner
NO_PREFIX = {"batch", "fix", "bug", "task", "idea", "epic"}   # title words that name a kind of work, not a topic
STATES = ("need", "run", "wait", "done")
DONE_HE = "הסתיים"      # a topic with no open task; an open one says the name of a task state (task_state.py, #6596)
DAYS_HE = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]

def log(m): CM.log("topics: " + m)
def _labels(i): return ETA._labels(i)
def _open(i): return ETA._open(i)
def _ts(iso):
    try: return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp()
    except ValueError: return None

# ---------- projects ----------
def project_of(i, reg):
    """label `project:<n>` or a label named like a project; `core` = the game project; else the registry default."""
    names, ls = reg["project"], set(_labels(i))
    for l in sorted(ls):
        if l.startswith("project:") and l[8:] in names: return l[8:]
    for n in names:
        if n in ls: return n
    if "core" in ls:
        for n, p in names.items():
            if p.get("kind") == "game": return n
    return reg.get("default") or next(iter(names))

# ---------- topics ----------
_PART = re.compile(r"part of\s+(?:epic\s+)?(?:[\w.-]+/[\w.-]+)?#(\d+)", re.I)
_PREFIX_N = re.compile(r"^\s*([^:\d][^:]{1,40}?)\s+\d+\s*/\s*\d+\b")
_PREFIX_C = re.compile(r"^\s*([A-Za-z][\w &/-]{1,24}):\s")

def _clean_title(t): return re.sub(r"^\s*epic\s*[:\-]\s*", "", t or "", flags=re.I).strip()

def explicit(i, issues, parents):
    """-> (key, title) of the epic / prefix topic of issue i, or None."""
    n = i["number"]
    lab = lambda x: next(((("epic:" + l[5:].lower()), l[5:]) for l in _labels(x) if l.startswith("epic:") and len(l) > 5), None)
    if lab(i): return lab(i)
    m = _PART.search(i.get("body") or "")
    if m and int(m[1]) in issues and int(m[1]) != n:
        par = issues[int(m[1])]
        return lab(par) or (f"#{m[1]}", _clean_title(par.get("title")))      # the epic's own label names the topic, else its title
    if n in parents: return f"#{n}", _clean_title(i.get("title"))
    t = i.get("title") or ""
    m = _PREFIX_N.match(t) or _PREFIX_C.match(t)
    if m and m[1].strip().lower() not in NO_PREFIX: return "p:" + m[1].strip().lower(), m[1].strip()
    return None

def assign(issues):
    """issue number -> (topic key, topic title); every issue in exactly one topic. Deterministic (numbers in order)."""
    parents = {int(m[1]) for i in issues.values() for m in [_PART.search(i.get("body") or "")] if m and int(m[1]) in issues and int(m[1]) != i["number"]}
    out = {}
    for n in sorted(issues):
        e = explicit(issues[n], issues, parents)
        if e: out[n] = e
    for _ in range(len(issues)):                                    # a blocked issue joins the topic of its blocker
        grown = False
        for n in sorted(issues):
            if n in out: continue
            for b in ETA.blockers(issues[n]):
                if b in out and b != n: out[n] = out[b]; grown = True; break
        if not grown: break
    rest = [n for n in sorted(issues) if n not in out]              # the remaining chains: one topic per connected group
    adj = {n: set() for n in rest}
    for n in rest:
        for b in ETA.blockers(issues[n]):
            if b in adj and b != n: adj[n].add(b); adj[b].add(n)
    for n in rest:
        if n in out: continue
        grp, todo = set(), [n]
        while todo:
            x = todo.pop()
            if x in grp: continue
            grp.add(x); todo += adj[x]
        root = min(grp)
        for x in grp: out[x] = (f"c:{root}", _clean_title(issues[root].get("title")))
    return out

def _pr_for(n, prs):
    """the open PR of issue n (lane branch or closing reference), or None."""
    for p in prs:
        if str(p.get("state", "")).upper() != "OPEN": continue
        if p.get("headRefName") == f"lane/{n}" or any(r.get("number") == n for r in p.get("closingIssuesReferences") or []): return p
    return None

def eta_text(ts, now):
    """'today about HH:MM' / 'tomorrow' / 'about <weekday>' in Israel time, rounded UP to a half hour: never a made-up exact time."""
    ts = int((ts + 1799) // 1800 * 1800)
    d, today = IL.now_il(ts), IL.now_il(now)
    if d.date() == today.date(): return "היום בערך " + d.strftime("%H:%M")
    if (d.date() - today.date()).days == 1: return "מחר"
    return "בערך יום " + DAYS_HE[d.weekday()]

def topic_eta(members, issues, events, now, pre):
    """the ETA of a topic = the latest ETA of its agent-side issues, shown only when EVERY one has data; an owner step is not counted
    (named by the status 'מחכה לך'). -> {"label", "basis"} or None."""
    agent = [i for i in members if {"ready-for-agent", "in-progress"} & set(_labels(i)) and not NEED & set(_labels(i))]
    if not agent: return None
    rs = [ETA.eta(i["number"], issues, events, now, pre) for i in agent]
    if any(r.get("ts") is None for r in rs): return None
    r = max(rs, key=lambda r: r["ts"])
    basis = f"{r['ahead']} לפניו, {r['per_hour']:.1f} מיזוגים בשעה, מחזור {r['cycle'] / 3600:.1f} שעות"
    return {"label": eta_text(r["ts"], now), "basis": basis}

def build_topics(c, events, now, reg, known=None, record=()):
    """-> (topics, key_of): every open P0-P2 issue + the issues closed in the window, grouped. c = the gh cache."""
    issues = {i["number"]: i for i in (c.get("open") or []) + (c.get("closed") or [])}
    since = now - WINDOW_DAYS * 86400
    top = assign(issues)
    prs = c.get("prs") or []
    facts = TS.facts(c.get("open") or [], prs, now=now, record=record)
    pre = ETA.speed(issues, events, now)
    by = {}
    for n, i in sorted(issues.items()):
        if _open(i):
            if ETA._rank(i) > 2: continue                          # P3+ is not a row (counted nowhere, R5)
        elif (_ts(i.get("closedAt")) or 0) < since: continue
        k, title = top[n]
        t = by.setdefault(k, {"key": k, "title": title[:80], "members": [], "closed": []})
        (t["members"] if _open(i) else t["closed"]).append(i)
    rows = []
    for k, t in by.items():
        ms, cl = t["members"], t["closed"]
        each = [((known or {}).get(i["number"]) or TS.of(i, facts)[0], i) for i in ms]      # #6596: the same states as the board and the console
        ks = [k for k, _ in each]
        if "waits_for_you" in ks: state, best = "need", "waits_for_you"
        elif "working" in ks: state, best = "run", "working"
        elif ms: state, best = "wait", min(ks, key=TS.STATES.index)
        else: state, best = "done", None
        link = None
        if state == "need":
            need = next(i for k, i in each if k == "waits_for_you")
            pr = _pr_for(need["number"], prs)
            link = (pr or {}).get("url") or need.get("url")
        e = topic_eta(ms, issues, events, now, pre) if state in ("run", "wait") else None
        items = [{"n": i["number"], "t": (i.get("title") or "")[:80], "s": "open"} for i in sorted(ms, key=ETA._rank)] + \
                [{"n": i["number"], "t": (i.get("title") or "")[:80], "s": "done"} for i in sorted(cl, key=lambda i: -(_ts(i.get("closedAt")) or 0))]
        rows.append({"key": k, "project": project_of((ms or cl)[0], reg), "title": t["title"], "state": state, "status": TS.NAMES[best] if best else DONE_HE,
                     "open": len(ms), "done": len(cl), "eta": e, "link": link, "items": items[:MAX_ITEMS],
                     "last": int(max([_ts(i.get("closedAt")) or 0 for i in cl] + [_ts(i.get("updatedAt")) or 0 for i in ms] + [0]))})
    rows.sort(key=lambda r: (STATES.index(r["state"]), min([ETA._rank(i) for i in by[r["key"]]["members"]] or [9]), -r["last"]))
    return rows[:MAX_TOPICS], {n: top[n][0] for n in top}

# ---------- events (the range) ----------
LINK = re.compile(r"(?:fixes|closes|resolves)\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", re.I)

def merged_fp(c):
    """what the search is gated on: the merged PRs of the cache (INFRA + GAME)."""
    ps = [("i", p["number"]) for p in c.get("prs") or [] if p.get("mergedAt")] + [("g", p["number"]) for p in (c.get("game") or {}).get("prs") or [] if p.get("mergedAt")]
    return hashlib.sha1(json.dumps(sorted(ps)).encode()).hexdigest()

def search_merged(repo, since, run):
    """ONE REST search per repo (more pages only when more than 100 merged PRs): -> [{"n", "ts", "body", "labels"}] or None (unreadable)."""
    day = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for page in range(1, MAX_PAGES + 1):
        rc, text = run(["gh", "api", "-X", "GET", "search/issues", "-f", f"q=repo:{repo} is:pr is:merged merged:>={day}", "-f", "per_page=100",
                        "-f", f"page={page}", "--jq", '{total: .total_count, items: [.items[] | {n: .number, ts: .pull_request.merged_at, body: (.body // ""), labels: [.labels[].name]}]}'], timeout=60)
        if rc: return None
        try: d = json.loads(text)
        except ValueError: return None
        out += [{"n": x["n"], "ts": _ts(x["ts"]), "body": x["body"], "labels": x["labels"]} for x in d["items"] if x.get("ts")]
        if len(d["items"]) < 100 or len(out) >= d.get("total", 0): break
    return out

def events_of(c, merged_rows, key_of, now, reg):
    """-> {"merged": [[ts, topic key, project]], "closed": [...], "opened": [...]} (ts in seconds, newest first, capped)."""
    since = now - WINDOW_DAYS * 86400
    issues = {i["number"]: i for i in (c.get("open") or []) + (c.get("closed") or [])}
    closed = [[int(t), key_of.get(i["number"], ""), project_of(i, reg)] for i in issues.values() if not _open(i) for t in [_ts(i.get("closedAt"))] if t and t >= since]
    opened = [[int(t), key_of.get(i["number"], ""), project_of(i, reg)] for i in issues.values() for t in [_ts(i.get("createdAt"))] if t and t >= since]
    merged = []
    for r in merged_rows:
        m = LINK.search(r["body"] or "")
        n = int(m[1]) if m else None
        proj = project_of(issues[n], reg) if n in issues else project_of({"labels": r["labels"]}, reg)
        merged.append([int(r["ts"]), key_of.get(n, "") if n else "", proj])
    cut = lambda rows: sorted(rows, reverse=True)[:MAX_EVENTS]
    return {"merged": cut(merged), "closed": cut(closed), "opened": cut(opened)}

def range_counts(ev, a, b, since=None):
    """the counts at the top for [a, b] (seconds, both ends included): merged PRs, closed issues, opened issues. Same rule as the card.
    Only WINDOW_DAYS of events are kept: a range that starts before `since` (the window start) is cut to it and says so ("cut", "from")."""
    cut = since is not None and a < since
    if cut: a = since
    n = lambda rows: sum(1 for r in rows if a <= r[0] <= b)
    return {"merged": n(ev["merged"]), "closed": n(ev["closed"]), "opened": n(ev["opened"]), "from": int(a), "cut": cut}

# ---------- the view + the watchdog tick ----------
def view(c, merged_rows, events, now, reg):
    topics, key_of = build_topics(c, events, now, reg, TS.board_states(R.RUNS, now), TS.merged_record(events))      # `events` = stats.jsonl's
    return {"projects": sorted({t["project"] for t in topics}), "topics": topics, "events": events_of(c, merged_rows, key_of, now, reg),
            "since": window_start(now), "days": WINDOW_DAYS}       # the card cuts a range that starts earlier to it

def window_start(now):
    """the first second whose events are all kept, rounded UP to the hour (still inside the window; the view, and so the push, does not
    change every minute only because the clock moved)."""
    return int(-(-(now - WINDOW_DAYS * 86400) // 3600) * 3600)

def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(st):
    try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def merged_rows_of(c, st, now, run, repos_):
    """the merged PRs of the window: a new search only when the merged set of the cache changed; an unreadable search keeps the last rows."""
    fp = merged_fp(c)
    if st.get("fp") == fp and "merged" in st: return st["merged"]
    rows, ok = [], True
    for repo in repos_:
        st["searches"] = st.get("searches", 0) + 1
        got = search_merged(repo, now - WINDOW_DAYS * 86400, run)
        if got is None: ok = False; log(f"search for {repo} failed; the last rows stay"); break
        rows += got
    if not ok:
        return st.get("merged") or [{"n": p["number"], "ts": _ts(p["mergedAt"]), "body": p.get("body") or "", "labels": [l["name"] for l in p.get("labels") or []]}
                                    for p in c.get("prs") or [] if p.get("mergedAt")]      # first run, no search: the cache's own 100 PRs
    st["fp"], st["merged"] = fp, rows
    return rows

def tick(now=None, run=None, c=None, cache=None, events=None, reg=None, repos_=None):
    """One watchdog pass (every minute is cheap: cache + local math). -> True when something failed. Never raises, never calls a model."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    try:
        cc = cache if cache is not None else ghcache.view()
        if not cc or now - cc.get("ts", 0) > 600: return False        # no fresh cache: nothing to rebuild from (the next minute does)
        reg = reg or P.load()
        repos_ = repos_ if repos_ is not None else sorted({p["repo"] for p in reg["project"].values() if p.get("repo")})
        st = _load()
        rows = merged_rows_of(cc, st, now, run or R.run, repos_)
        v = view(cc, rows, stats.read_events() if events is None else events, now, reg)
        digest = hashlib.sha1(json.dumps(v, sort_keys=True).encode()).hexdigest()
        if digest == st.get("digest") and now - st.get("pushed_at", 0) < PUSH_EVERY_S: _save(st); return False
        code, _ = CM.http("POST", c["url"].rstrip("/") + "/api/console/topics", c["push_key"], v)
        if code != 200: log(f"view not pushed (HTTP {code}); retried next tick"); _save(st); return True
        st["digest"], st["pushed_at"], st["refreshes"] = digest, now, st.get("refreshes", 0) + 1
        _save(st); return False
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); return True

def summary_line():
    """the night report: refreshes, searches and model tokens (always 0: nothing here calls a model)."""
    st = _load()
    return f"TOPICS: {st.get('refreshes', 0)} refreshes, {st.get('searches', 0)} searches, 0 model tokens"

# ---------- CLI ----------
def _when(s, end=False):
    """ISO date or time -> seconds (UTC). A date-only END is that whole day (T23:59:59Z), like `gh search prs --merged-at A..B`."""
    t = _ts(s if "T" in s else s + ("T23:59:59+00:00" if end else "T00:00:00+00:00"))
    if t is None: raise SystemExit(f"bad date {s!r}")
    return t

def main(argv):
    try: sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError: pass
    cc, now, reg = ghcache.load(), time.time(), P.load()
    if not cc: print("no gh cache"); return 1
    st = _load()
    rows = merged_rows_of(cc, st, now, R.run, sorted({p["repo"] for p in reg["project"].values() if p.get("repo")}))
    _save(st)
    v = view(cc, rows, stats.read_events(), now, reg)
    if argv[:1] == ["range"] and len(argv) == 3:
        a, b = _when(argv[1]), _when(argv[2], end=True)
        r = range_counts(v["events"], a, b, v["since"])
        if r["cut"]: print(f"note: only the last {WINDOW_DAYS} days are kept: counted from {datetime.fromtimestamp(r['from'], timezone.utc):%Y-%m-%dT%H:%M:%SZ}, "
                           "not from the date asked (gh search counts the older days too)", file=sys.stderr)
        print(json.dumps(r))
        return 0
    if argv[:1] in ([], ["show"]):
        for t in v["topics"]:
            print(f"{t['state']:5} {t['project']:6} {t['title'][:50]:50} open {t['open']} done {t['done']} eta {(t['eta'] or {}).get('label', '—')}")
        return 0
    if argv[:1] == ["tick"]: return 1 if tick() else 0
    print(__doc__.splitlines()[-1]); return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

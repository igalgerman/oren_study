#!/usr/bin/env python3
"""#2782 (epic 2756) the journal keeps CACHED ITEM INFO: for each issue and PR the recent events mention, its title, state, labels and last-updated time, so the view
(journal_view, #2760) and the read-only API (#2761) answer from this cache and never ask GitHub per item.
Pure local code: NO gh call, no network, no new poll. The ONE reader of GitHub stays ghcache (the watchdog's batched refresh, #329 -> .runs/gh_cache.json); this module only
copies the few fields it needs from that snapshot, once per journal tick (`refresh`, called by journal_view.tick), into `<RUNNER_RUNS>/journal/items.json`.
  {"v": 1, "at": <time of the last refresh pass or None>, "items": {"<n>": {"kind": issue|pr, "title", "state": open|closed|merged, "labels": [..], "updated", "refreshed"}}}
WHAT IS CACHED: title (scrubbed, cut), state, label names, the last-updated time, and when this entry was refreshed. Never a body, a comment, a branch, a login, an answer or play data
(#786); a title or label that looks like a credential or holds a private name is not cached (the journal writer's own filter).
STALE / MISSING (`lookup`): an entry refreshed more than STALE_S ago is 'stale' (the old data is shown with the time it was refreshed); a mentioned number the cache never had is
'missing' (no title is invented). An old snapshot (the watchdog is down) is never copied: the entries just age. Numbers no longer mentioned are dropped on the next refresh."""
import atomic_io as AW
import json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_journal as J

WINDOW_S = 172800       # the events whose issues / PRs are cached: the same 48 h the view pushes (#3445)
STALE_S = 1800          # an entry older than this is 'stale' (the page already calls the whole row old after 30 min)
MAX_ITEMS = 30          # the most recently mentioned issues / PRs
TITLE_UNITS, MAX_LABELS, LABEL_LEN = 80, 5, 30

def path(runs=None): return Path(runs or J.runs_dir()) / "journal" / "items.json"

def _num(x):
    if isinstance(x, bool): return None
    if isinstance(x, int): return x if x > 0 else None
    if isinstance(x, str) and x.isdigit(): return int(x) or None
    return None

def mentioned(runs, now):
    """-> the issue / PR numbers named by the events of the last 48 h (task, or detail.pr), the MAX_ITEMS most recently mentioned, in number order."""
    last = {}
    for e in J.read(since=now - WINDOW_S, runs=runs):
        d = e.get("detail") if isinstance(e.get("detail"), dict) else {}
        for n in (_num(e.get("task")), _num(d.get("pr"))):
            if n is not None and e["ts"] >= last.get(n, 0): last[n] = e["ts"]
    return sorted(sorted(last, key=lambda n: (last[n], n))[-MAX_ITEMS:])

def load(runs):
    """#3862 the cached item info (public: the journal view reads it through this)."""
    return _load(runs)

def _load(runs):
    try:
        st = json.loads(path(runs).read_text(encoding="utf-8"))
        return st if isinstance(st, dict) and isinstance(st.get("items"), dict) else {"v": 1, "at": None, "items": {}}
    except (OSError, ValueError): return {"v": 1, "at": None, "items": {}}

def _epoch(s):
    import calendar
    try: return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return None

def _text(t, n):
    """A short scrubbed text, or None when the journal writer's filter refuses it (credential shape, private name)."""
    try:
        import scrub; t = scrub.scrub(str(t))
    except Exception: t = str(t)
    t = " ".join(t.split())[:n]
    try: J.check_text("item", t)
    except J.Refused: return None
    return t

def _entry(raw, kind, now):
    title = _text(raw.get("title") or "", TITLE_UNITS)
    if not title: return None
    state = str(raw.get("state") or "").lower()
    if state not in ("open", "closed", "merged"): return None
    labels = []
    for l in raw.get("labels") or []:
        name = _text(l.get("name") if isinstance(l, dict) else l, LABEL_LEN)
        if name and len(labels) < MAX_LABELS: labels.append(name)
    return {"kind": kind, "title": title, "state": state, "labels": labels, "updated": _epoch(raw.get("updatedAt")) or 0, "refreshed": int(now)}

def refresh(runs, now, cache=None):
    """Copy the fields of the mentioned issues / PRs out of the existing gh_cache snapshot (`cache`, default: the file ghcache keeps). -> how many entries were refreshed.
    An unusable (missing or old) snapshot refreshes nothing and changes nothing."""
    if cache is None:
        import ghcache; cache = ghcache.load()
    try: age_ok = isinstance(cache, dict) and now - cache.get("ts", 0) <= _max_age()
    except TypeError: age_ok = False
    if not age_ok: return 0
    by = {}
    for kind, rows in (("issue", (cache.get("open") or []) + (cache.get("closed") or [])), ("pr", cache.get("prs") or [])):
        for r in rows:
            if isinstance(r, dict) and _num(r.get("number")) is not None: by.setdefault(_num(r["number"]), (kind, r))
    old, new, n = _load(runs)["items"], {}, 0
    for num in mentioned(runs, now):
        hit = by.get(num)
        ent = _entry(hit[1], hit[0], now) if hit else None
        if ent: new[str(num)] = ent; n += 1
        elif str(num) in old: new[str(num)] = old[str(num)]       # not in this snapshot: keep the old data, it ages
    p = path(runs)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(p, json.dumps({"v": 1, "at": int(now), "items": new}, ensure_ascii=False))
    except OSError: return 0
    return n

def _max_age():
    import ghcache; return ghcache.MAX_AGE

def lookup(runs, now):
    """-> {"at": last refresh pass (None = never), "list": [item, ...]} for the mentioned numbers, in number order. Short keys (the pushed row is small):
    n number, k kind, t title, st state, lb labels, u updated, r refreshed, f 'ok' | 'stale' | 'missing' (a missing one has only n and f)."""
    st = _load(runs); out = []
    for num in mentioned(runs, now):
        e = st["items"].get(str(num))
        if not isinstance(e, dict) or "refreshed" not in e: out.append({"n": num, "f": "missing"}); continue
        out.append({"n": num, "k": e["kind"], "t": e["title"], "st": e["state"], "lb": e["labels"], "u": e["updated"], "r": e["refreshed"],
                    "f": "ok" if now - e["refreshed"] <= STALE_S else "stale"})
    return {"at": st.get("at"), "list": out}

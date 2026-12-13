#!/usr/bin/env python3
"""#3954 (owner 13 Dec: "if they not need me why it telling me 8 need me"): which open items the owner cannot act on NOW, what each waits for and when.
One list for the console and the panel: an item in it is not counted as "needs you" and is shown as waiting, never as a bare "waiting". Sources, in this order:
1. an explicit wait: `owner_todo.py wait <key> --issue N`, or `--on TEXT --until YYYY-MM-DD`, or `--on TEXT --unknown REASON`
2. a to-do step whose issue has an open "Blocked by:" issue
3. a merge card for a PR version the owner already answered "not now"
The date of a wait on an issue is eta.py's estimate with its basis. Everything is read from local files (the GitHub cache and the journal): no API call."""
import json, re, time
from pathlib import Path

import eta as E
import stats, trust
import merge_ok as MOK

FILE, OUT = "owner_waits.json", "owner_waiting.json"     # in the runner's .runs folder: the explicit waits (CLI) / the computed list (the panel reads it)
CUT = 200
LATER_RE = re.compile(r"OWNER ANSWER \([^\n]*?owner-q:([0-9a-f]{12})[^\n]*\):\s*" + MOK.LATER)
CARD_RE = re.compile(r"owner-q:([0-9a-f]{12})")
UNKNOWN_HE = {"no merges in the last 6 h": "לא היה מיזוג ב-6 השעות האחרונות", "no merged issue of this kind yet": "אין עדיין נתוני קצב למשימה כזאת"}

def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _write(path, d):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(path).with_suffix(".tmp"); tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); tmp.replace(path)

def set_wait(runs, key, on="", issue=None, until="", unknown=""):
    """Store an explicit wait. Exactly one "when": an issue (estimated), a date, or why no date is known; the last two need `on` (what it waits for)."""
    if sum(bool(x) for x in (issue, until, unknown.strip())) != 1: raise ValueError("give exactly one of: an issue, a date, or why no date is known")
    if until: time.strptime(until, "%Y-%m-%d")
    if not issue and not on.strip(): raise ValueError("say what it waits for")
    d = _read(Path(runs) / FILE)
    d[key] = {k: v for k, v in (("on", on.strip()), ("issue", issue), ("until", until), ("unknown", unknown.strip())) if v}
    _write(Path(runs) / FILE, d)

def clear_wait(runs, key):
    d = _read(Path(runs) / FILE)
    if d.pop(key, None) is None: return False
    _write(Path(runs) / FILE, d); return True

def issues_of(cache):
    """The GitHub cache -> {number: {number, state, title, body, labels}}."""
    out = {}
    for key, state in (("closed", "closed"), ("open", "open")):       # open last: it wins
        for i in (cache or {}).get(key) or []:
            if isinstance(i, dict) and isinstance(i.get("number"), int): out[i["number"]] = {**i, "state": state}
    return out

def later_heads(cache):
    """(#3954) -> (card key -> (pr, head), {(pr, head): the date of the owner's "not now"}) from the trusted comments of the cached issues."""
    marks, later = {}, []
    for i in (cache or {}).get("open") or []:
        for c in trust.only((i or {}).get("comments")):
            b = c.get("body") or ""
            m, k = MOK.mark_of(b), CARD_RE.search(b)
            if m and k: marks[k[1]] = m
            a = LATER_RE.search(b)
            if a: later.append((a[1], str(c.get("createdAt") or "")[:10]))
    return marks, {marks[k]: day for k, day in later if k in marks}

def _day(t, now):
    d = lambda x: time.strftime("%Y%m%d", time.localtime(x))
    return "היום" if d(t) == d(now) else "מחר" if d(t) == d(now + 86400) else time.strftime("%d.%m", time.localtime(t))

def when_issue(n, issues, events, now, pre):
    """One Hebrew line: the estimate for issue n with its basis, or why there is none."""
    r = E.eta(n, issues, events, now, pre)
    if r.get("why") == "closed": return "המשימה כבר נסגרה"
    if r.get("why") == "unknown issue": return f"לא ידוע: משימה #{n} לא נקראה"
    if r["ts"] is None: return "לא ידוע: " + UNKNOWN_HE.get(r.get("why"), "אין נתונים")
    basis = f"{r['ahead']} לפניה, {r['per_hour']:.1f} מיזוגים בשעה" + (f", {r['chain']} חוסמות" if r["chain"] else "")
    owner = ", ועוד אישור שלך" if "owner OK (merge)" in r["waits"] else ""
    return f"בערך {_day(r['ts'], now)} {time.strftime('%H:%M', time.localtime(r['ts']))} ({basis}{owner})"

def compute(todos, cards, cache, events, explicit, now, repo):
    """todos = open to-do rows {key, repo, issue}; cards = keys of the open cards (of `repo`); explicit = the stored waits.
    -> {key: {repo, on, when}} for every item the owner cannot act on now. A wait whose issue closed or whose date passed is over."""
    issues = issues_of(cache); pre = E.speed(issues, events, now) if issues else None
    title = lambda n: f"{(issues.get(n) or {}).get('title') or 'משימה'} (#{n})"
    row = lambda rp, on, when: {"repo": rp, "on": " ".join(on.split())[:CUT], "when": when[:CUT]}
    def stated(rp, w):
        n = w.get("issue")
        if n:
            if (issues.get(n) or {}).get("state") == "closed": return None
            return row(rp, w.get("on") or title(n), when_issue(n, issues, events, now, pre))
        if w.get("until"):
            if time.strftime("%Y-%m-%d", time.localtime(now)) > w["until"]: return None
            return row(rp, w["on"], "עד " + "{2}.{1}".format(*w["until"].split("-")))
        return row(rp, w["on"], "לא ידוע: " + w.get("unknown", ""))
    out = {}
    for t in todos:
        k, rp = t["key"], t.get("repo") or repo
        if k in explicit:
            r = stated(rp, explicit[k])
        else:
            n = t.get("issue") if rp == repo else None
            held = [b for b in E.blockers(issues.get(n) or {}) if b != n and (issues.get(b) or {}).get("state") == "open"] if n else []
            r = None
            if held:
                est = [(E.eta(b, issues, events, now, pre)["ts"], b) for b in held]
                last = max(est, key=lambda e: (e[0] is None, e[0] or 0))[1]      # the latest blocker (one with no estimate counts as latest)
                r = row(rp, title(last) + (f", ועוד {len(held) - 1}" if len(held) > 1 else ""), when_issue(last, issues, events, now, pre))
        if r: out[k] = r
    marks, later = later_heads(cache)
    for k in cards:
        r = stated(repo, explicit[k]) if k in explicit else None
        if not r and k not in explicit and marks.get(k) in later:
            d = later[marks[k]].split("-")
            r = row(repo, "דחית: לא עכשיו" + (f" ({d[2]}.{d[1]})" if len(d) == 3 else ""), "לא ידוע: ייספר שוב רק כשה-PR ישתנה")
        if r: out[k] = r
    return out

def update(todos, cards, repo, runs, now):
    """Compute from the runner's files, save the list for the panel -> {key: {repo, on, when}}."""
    runs = Path(runs)
    explicit = _read(runs / FILE)
    rows = compute(todos, cards, _read(runs / "gh_cache.json"), stats.read_events(runs / stats.LOG.name), explicit, now, repo)
    _write(runs / OUT, {"ts": now, "rows": rows})
    return rows

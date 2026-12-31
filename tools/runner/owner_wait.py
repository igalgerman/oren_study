#!/usr/bin/env python3
"""#3954 (owner 13 Dec: "if they not need me why it telling me 8 need me"): which open items the owner cannot act on NOW, what each waits for and when.
One list for the console and the panel: an item in it is not counted as "needs you" and is shown as waiting, never as a bare "waiting". Sources, in this order:
1. an explicit wait: `owner_todo.py wait <key> --issue N`, or `--on TEXT --until YYYY-MM-DD`, or `--on TEXT --unknown REASON`
2. a to-do step whose issue has an open "Blocked by:" issue
3. a merge card for a PR version the owner already answered "not now"
The date of a wait on an issue is eta.py's estimate with its basis. The main repo is read from local files (the GitHub cache and the journal); an issue of
another repo (the game has no issues in the cache) is read with `lookup` and has no estimate. A wait that ended is deleted: it can never hide an item later."""
import calendar, json, math, re, time
from pathlib import Path

import eta as E
import israel_time as IL
import stats, trust
import merge_ok as MOK
import atomic_io as AW

FILE, OUT = "owner_waits.json", "owner_waiting.json"     # in the runner's .runs folder: the explicit waits (CLI) / the computed list (the panel reads it)
SEEN = "owner_issues.json"                              # issues of other repos already read: {"owner/repo#n": {"at": last try, "issue": {...}}}
MAX_LIFE = 7 * 86400                                     # (#3954) a wait that cannot be checked (no date, no issue; or an issue that cannot be read) ends after this
CUT, LOOKUPS = 200, 8                                    # text length; issues of other repos read per pass (the least recently read first, the rest from SEEN)
LATER_RE = re.compile(r"OWNER ANSWER \([^\n]*?owner-q:([0-9a-f]{12})[^\n]*\):\s*" + MOK.LATER)
CARD_RE = re.compile(r"owner-q:([0-9a-f]{12})")
CARD_KEY = re.compile(r"[0-9a-f]{12}")
UNKNOWN_HE = {"no merges in the last 6 h": "לא היה מיזוג ב-6 השעות האחרונות", "no merged issue of this kind yet": "אין עדיין נתוני קצב למשימה כזאת"}
OTHER_HE = "לא ידוע: אין אומדן למשימה במאגר אחר"

def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _write(path, d):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(path, json.dumps(d, ensure_ascii=False))

def saved(runs):
    """The last computed list {key: {repo, on, when}}; {} when there is none."""
    rows = _read(Path(runs) / OUT).get("rows")
    return rows if isinstance(rows, dict) else {}

def issues_seen(runs):
    """The saved reads of other repos' issues; entries of an unknown shape are dropped."""
    return {k: v for k, v in _read(Path(runs) / SEEN).items() if isinstance(v, dict) and isinstance(v.get("at"), (int, float))}

def issues_of(cache):
    """The GitHub cache -> {number: {number, state, title, body, labels}}."""
    out = {}
    for key, state in (("closed", "closed"), ("open", "open")):       # open last: it wins
        for i in (cache or {}).get(key) or []:
            if isinstance(i, dict) and isinstance(i.get("number"), int): out[i["number"]] = {**i, "state": state}
    return out

CI_RED_HE = {"FAILURE": " (הבדיקות נכשלו)", "ERROR": " (הבדיקות נכשלו)"}

def open_pr(cache, n):
    """(#5060) the open PR n of the GitHub cache, or None (a merged or closed one is not waited for)."""
    return next((p for p in (cache or {}).get("prs") or [] if isinstance(p, dict) and p.get("number") == n and str(p.get("state", "")).upper() == "OPEN"), None)

def set_wait(runs, key, on="", issue=None, until="", unknown="", issue_repo="", lookup=None, now=None, check="", on_day=False):
    """Store an explicit wait. Exactly one "when": an open issue (estimated), a date from today on, or why no date is known; the last two need `on`.
    A date is waited for through that whole day; `on_day` (#6733, a card for a named date) ends the wait when that day starts.
    `issue` is a number of the main repo unless `issue_repo` names another. A number that is not an open issue is refused: it would hide the item."""
    if sum(bool(x) for x in (issue, until, unknown.strip(), check)) != 1: raise ValueError("give exactly one of: an issue, a date, a check, or why no date is known")
    if until:
        until = time.strftime("%Y-%m-%d", time.strptime(until, "%Y-%m-%d"))      # one shape: 2027-1-5 is compared as 2027-01-05
        if until < IL.now_il().strftime("%Y-%m-%d"): raise ValueError("that date has passed")
    if not issue and not on.strip(): raise ValueError("say what it waits for")
    pr = None
    if issue:
        cache = _read(Path(runs) / "gh_cache.json")
        i = (lookup(issue_repo, issue) if lookup else None) if issue_repo else issues_of(cache).get(issue)
        if not i and not issue_repo and open_pr(cache, issue): pr, issue = issue, None      # (#5060) a PR number: the wait is on that PR
        elif not i or str(i.get("state", "")).lower() != "open": raise ValueError(f"#{issue} was not found as an open issue or PR")
    d = _read(Path(runs) / FILE)
    d[key] = {k: v for k, v in (("on", on.strip()), ("issue", issue), ("pr", pr), ("repo", issue_repo), ("until", until), ("unknown", unknown.strip()), ("check", check)) if v}
    if until and on_day: d[key]["on_day"] = True
    d[key]["at"] = int(time.time() if now is None else now)      # when it was saved: an unchecked wait lives MAX_LIFE from here
    _write(Path(runs) / FILE, d)

def clear_wait(runs, key):
    d = _read(Path(runs) / FILE)
    if d.pop(key, None) is None: return False
    _write(Path(runs) / FILE, d); return True

def later_heads(cache):
    """(#3954) -> (card key -> (pr, head), {(pr, head): when the owner said "not now"}) from the trusted comments of the cached issues."""
    marks, later = {}, []
    for i in (cache or {}).get("open") or []:
        for c in trust.only((i or {}).get("comments")):
            b = c.get("body") or ""
            m, k = MOK.mark_of(b), CARD_RE.search(b)
            if m and k: marks[k[1]] = m
            a = LATER_RE.search(b)
            if a: later.append((a[1], str(c.get("createdAt") or "")))
    return marks, {marks[k]: at for k, at in later if k in marks}

def _date_he(iso):
    """' (DD.MM)' in Israel time for a GitHub timestamp; '' when unreadable."""
    try: return IL.now_il(calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))).strftime(" (%d.%m)")
    except ValueError: return ""

def _day(t, now):
    d, today = IL.now_il(t).date(), IL.now_il(now).date()
    return "היום" if d == today else "מחר" if (d - today).days == 1 else IL.now_il(t).strftime("%d.%m")

def when_issue(n, issues, events, now, pre, log=None):
    """One Hebrew line: the estimate for issue n with its basis, or why there is none. Rounded up to the hour (never a promise by the minute)."""
    r = E.eta(n, issues, events, now, pre)
    if r.get("why") == "closed": return "המשימה כבר נסגרה"
    if r.get("why") == "unknown issue": return f"לא ידוע: משימה #{n} לא נקראה"
    if r["ts"] is None: return "לא ידוע: " + UNKNOWN_HE.get(r.get("why"), "אין נתונים")
    if log: log(r)
    t = math.ceil(r["ts"] / 3600) * 3600
    basis = f"{r['ahead']} לפניה, {r['per_hour']:.1f} מיזוגים בשעה" + (f", {r['chain']} חוסמות" if r["chain"] else "")
    owner = ", ועוד אישור שלך" if "owner OK (merge)" in r["waits"] else ""
    return f"בערך {_day(t, now)} {IL.now_il(t).strftime('%H:%M')} ({basis}{owner})"

def ended(w, issues, complete, today, lookup=None, now=None, cache=None, check=None):
    """True when an explicit wait is over: its date passed, or its issue is closed (or is not among the open ones of a complete list).
    (#3954) A wait that cannot be checked ends after MAX_LIFE: one with no date and no issue (--unknown) from when it was saved, one on an issue of another repo from
    when that issue first could not be read ("failed"). `now` None = no age rule."""
    old = lambda t: now is not None and isinstance(t, (int, float)) and now - t > MAX_LIFE
    if w.get("check"): return bool(check and check(w["check"], w.get("repo")))      # (#6733) no age rule: the moment is the check
    if w.get("until"):
        try: d = time.strftime("%Y-%m-%d", time.strptime(w["until"], "%Y-%m-%d"))
        except ValueError: return True
        return d <= today if w.get("on_day") else d < today
    if w.get("pr"): return not open_pr(cache, w["pr"]) if cache and cache.get("prs") is not None else old(w.get("at"))      # (#5060) merged or closed = over
    n = w.get("issue")
    if not n: return old(w.get("at"))
    if w.get("repo"):
        i = lookup(w["repo"], n) if lookup else None
        return (bool(i) and str(i.get("state", "")).lower() == "closed") or old(w.get("failed"))      # the old copy of an unreadable issue must not keep the wait alive
    i = issues.get(n)
    return i["state"] == "closed" if i else complete

def compute(todos, cards, cache, events, explicit, now, repo, lookup=None, prev=None, log=None, check=None):
    """todos = open to-do rows {key, repo, issue}; cards = the open cards (a key of `repo`, or {key, repo}); explicit = the stored waits.
    -> {key: {repo, on, when}} for every item the owner cannot act on now. An explicit wait that is over (or whose issue is unknown) falls back to the rules.
    lookup(repo, n) -> an issue of another repo or None; prev = the last list (kept for an item that cannot be read now); log(key, estimate) per estimate shown."""
    issues = issues_of(cache); pre = E.speed(issues, events, now) if issues else None
    complete = bool((cache or {}).get("open_complete"))
    today, prev = IL.now_il(now).strftime("%Y-%m-%d"), prev or {}
    title = lambda i, n: f"{(i or {}).get('title') or 'משימה'} (#{n})"
    row = lambda rp, on, when: {"repo": rp, "on": " ".join(on.split())[:CUT], "when": when[:CUT]}
    def stated(k, rp):
        w = explicit.get(k)
        if not w or ended(w, issues, complete, today, lookup, now, cache, check): return None
        if w.get("check"): return row(rp, w["on"], "כשזה יקרה: נבדק אוטומטית")
        n = w.get("issue")
        if w.get("pr"): return row(rp, w.get("on") or f"PR {w['pr']}" + CI_RED_HE.get(str(((open_pr(cache, w["pr"]) or {}).get("statusCheckRollup") or [{}])[0].get("state")), ""), "כשה-PR ימוזג")
        if n and w.get("repo"):
            return row(rp, w.get("on") or title(lookup(w["repo"], n) if lookup else None, n), OTHER_HE)
        if n:
            if n not in issues: return None
            return row(rp, w.get("on") or title(issues[n], n), when_issue(n, issues, events, now, pre, log and (lambda r: log(k, r))))
        if w.get("until"): return row(rp, w["on"], "עד {2}.{1}".format(*time.strftime("%Y-%m-%d", time.strptime(w["until"], "%Y-%m-%d")).split("-")))
        return row(rp, w["on"], "לא ידוע: " + w.get("unknown", ""))
    def blocked(k, rp, n):
        if not n: return None
        if rp == repo:
            held = [b for b in E.blockers(issues.get(n) or {}) if b != n and (issues.get(b) or {}).get("state") == "open"]
            if not held: return None
            est = [(E.eta(b, issues, events, now, pre)["ts"], b) for b in held]
            last = max(est, key=lambda e: (e[0] is None, e[0] or 0))[1]      # the latest blocker (one with no estimate counts as latest)
            return row(rp, title(issues[last], last) + (f", ועוד {len(held) - 1}" if len(held) > 1 else ""), when_issue(last, issues, events, now, pre, log and (lambda r: log(k, r))))
        i = lookup(rp, n) if lookup else None
        if i is None: return prev.get(k)                                     # not read now: keep what was known
        found = [(b, lookup(rp, b)) for b in E.blockers(i) if b != n]
        if any(x is None for _, x in found): return prev.get(k)
        held = [(b, x) for b, x in found if str(x.get("state", "")).lower() == "open"]
        return row(rp, title(held[0][1], held[0][0]) + (f", ועוד {len(held) - 1}" if len(held) > 1 else ""), OTHER_HE) if held else None
    def unwanted(t, rp):
        """#6733: a step counts only when something waits for it: its card says what, or an open issue is 'Blocked by:' its issue."""
        n = t.get("issue")
        if t.get("kind") != "step" or ((t.get("why") or {}).get("blocks") or {}).get("n"): return None
        if n and rp == repo and any(i["state"] == "open" and n in E.blockers(i) for i in issues.values()): return None
        return row(rp, "לא רשום מה מחכה לצעד הזה", "לא ידוע: ייספר כשיירשם מה מחכה לו")
    out = {}
    for t in todos:
        k, rp = t["key"], t.get("repo") or repo
        r = stated(k, rp) or blocked(k, rp, t.get("issue")) or unwanted(t, rp)
        if r: out[k] = r
    marks, later = later_heads(cache)
    for card in cards:
        k, rp = (card["key"], card.get("repo") or repo) if isinstance(card, dict) else (card, repo)
        r = stated(k, rp)
        if not r and rp == repo and marks.get(k) in later:      # only the main repo's answers are in the cache
            r = row(rp, "דחית: לא עכשיו" + _date_he(later[marks[k]]), "לא ידוע: ייספר שוב רק כשה-PR ישתנה")
        if r: out[k] = r
    return out

def update(todos, cards, repo, runs, now, lookup=None, check=None):
    """Compute from the runner's files, delete the explicit waits that are over, save the list for the panel -> {key: {repo, on, when}}.
    cards None = the card list is not known now: their last rows are kept. No readable GitHub cache: the last list is returned (nothing appears actionable by mistake)."""
    runs = Path(runs)
    prev, cache = saved(runs), _read(runs / "gh_cache.json")
    if not isinstance(cache.get("open"), list): return prev
    events = stats.read_events(runs / stats.LOG.name)
    explicit = _read(runs / FILE)
    stamp = {k: {**w, "at": int(now)} for k, w in explicit.items() if isinstance(w, dict) and "at" not in w}      # a wait saved before the age rule starts its life now
    if stamp:
        explicit = {**explicit, **stamp}
        try: _write(runs / FILE, {**_read(runs / FILE), **{k: w for k, w in stamp.items() if k in _read(runs / FILE)}})
        except OSError: pass
    issues, today = issues_of(cache), IL.now_il(now).strftime("%Y-%m-%d")
    store, want, done = issues_seen(runs), {}, set()
    def look(rp, n):                                # from the saved reads only; what was asked for is noted
        k = f"{rp}#{n}"; want[k] = (rp, n)
        return (store.get(k) or {}).get("issue")
    def over_now():
        return {k for k, w in explicit.items() if ended(w, issues, bool(cache.get("open_complete")), today, look, now, cache, check)}
    while lookup and len(done) < LOOKUPS:           # a second round reads the blockers the first one revealed
        compute(todos, cards or [], cache, events, explicit, now, repo, look, prev, check=check); over_now()
        pick = sorted((k for k in want if k not in done), key=lambda k: (store.get(k) or {}).get("at", 0))[:LOOKUPS - len(done)]
        if not pick: break
        for k in pick:
            done.add(k)
            try: i = lookup(*want[k])
            except Exception: i = None
            was = store.get(k) or {}                 # a failed read keeps the old copy (for the display) and goes to the back of the line; the failing streak is timed apart from it
            store[k] = {"at": now, "issue": {f: i.get(f) for f in ("state", "title", "body")} if i else was.get("issue")}
            if not i: store[k]["failed"] = was.get("failed", now)       # a good read drops it
    want.clear()
    for k, w in list(explicit.items()):             # when did the issue of another repo first fail to be read? (cleared as soon as it is read)
        if w.get("repo") and w.get("issue") and not w.get("until"):
            s = store.get(f"{w['repo']}#{w['issue']}")
            if s is None: continue
            bad = s.get("failed")
            if bad is None and "failed" in w: explicit[k] = {x: y for x, y in w.items() if x != "failed"}
            elif bad is not None and w.get("failed") != int(bad): explicit[k] = {**w, "failed": int(bad)}
            else: continue
            try:
                d = _read(runs / FILE)
                if k in d: d[k] = explicit[k]; _write(runs / FILE, d)
            except OSError: pass
    def log(k, r):      # the estimate is logged once, when the item first shows it (the nightly retro reports hit / miss)
        if k not in prev: E.log_eta(r, now, runs / E.LOG.name)
    rows = compute(todos, cards or [], cache, events, explicit, now, repo, look, prev, log, check)
    if cards is None: rows.update({k: v for k, v in prev.items() if CARD_KEY.fullmatch(k)})
    over = over_now()
    try:
        if over:
            now_stored = _read(runs / FILE)         # read again: the CLI may have written meanwhile
            _write(runs / FILE, {k: w for k, w in now_stored.items() if not (k in over and w == explicit[k])})
        if want or store: _write(runs / SEEN, {k: v for k, v in store.items() if k in want})
    except OSError: pass                            # the rows still count; next pass tries again
    try: _write(runs / OUT, {"ts": now, "rows": rows})
    except OSError: pass                            # the panel reads the older file
    return rows

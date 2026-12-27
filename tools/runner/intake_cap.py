#!/usr/bin/env python3
"""#4343 part 1D: a cap and an alarm on new tasks per day (design reports/task-hygiene-design-v2.md, 13.1). No model, zero tokens.
Pure core: classify() / counts() / decide() / alarms() / step_cap(); thin shell: for_filing() (called by tools/file.py before the REST create of an issue)
and tick() (watchdog, once an hour: counts + alarms + the cap step-down). Counted over a rolling 24 hours from the `creator:<name>` label
(creator.NAMES), by the title family when the tag is missing:
  machine-made = diagnosis followup retro deploy groom health main-red canary | the owner's own = owner | role sessions = agent (and anything else).
Over the machine cap (30 in 24 h for all, 5 per creator in 60 min) a finding is NOT filed: one dated line goes on that creator's rolling list
(append_line(creator, line) -> list_ref, injected; the filer gets list_ref as its answer, nothing is dropped; no list_ref = file as today).
Never capped: the owner's own, a red main (the filer files it only after the re-run), a failed deploy, P0, security, privacy, the one canary a day.
Above 180 new issues in 24 h a role-session task that names no incident, alarm or number is filed with the normal low priority P3 (#5068: the label `later` is gone, no shelved work).
Alarms (rule HYGIENE, one each per day, to the inspector, via the injected send(subject, text)): all new > 130 in 24 h (top 3 creators), machine cap reached,
more new than closed by over 20 two days in a row. The cap steps down by itself 30 -> 25 -> 20 when the 7-day machine average is under 20 (once a week), never up.
One switch (hygiene_flags "intake-cap"): off | log | on, default log: in log mode nothing is blocked, would_have() says what would have been.
A count that cannot be read means "file as today". State: .runs/intake_cap.json. Only numbers and creator names, never play data."""
import atomic_io as AW
import calendar, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import rundir

MACHINE_CAP = 30          # machine-made issues in 24 h, all creators together (steps down to 25, 20)
CAP_STEPS = (30, 25, 20)
PER_CREATOR = 5           # per creator in 60 minutes (the creator pause)
ALARM_ALL = 130           # all new issues in 24 h: alarm
LATER_ALL = 180           # all new issues in 24 h: a role-session task without evidence gets `later`
PILE_GAP = 20             # new minus closed over 24 h, two windows in a row: alarm
STEP_AVG = 20             # 7-day machine average under this: the cap steps down one
DAY, HOUR, WEEK = 86400, 3600, 7 * 86400
from creator import MACHINE      # #4520: the one list of machine creators
PREFIX = "creator:"
LIST_LABEL = "rolling-list"           # the rolling list issues carry it and are not counted as new tasks
LIST_TITLE = "Rolling list: {}"
FAMILIES = (("diagnosis", ("failure with no ticket", "repeated runner failure", "diagnos")), ("followup", ("follow-up", "follow up", "followup")),
            ("retro", ("daily retro",)), ("deploy", ("deploy failed",)), ("groom", ("groom",)), ("health", ("health regression",)),
            ("main-red", ("main red", "main is red")), ("canary", ("canary",)))
EVIDENCE = re.compile(r"#\d+|\b\d+(?:\.\d+)?\s*(?:%|x|times|min|minutes|hours|h|s|ms|issues|runs|failures|days)\b|incident|alarm|alert", re.I)
SPECIAL = re.compile(r"\b(security|privacy|P0)\b", re.I)

# ---------- pure ----------
def _names(labels): return [l.get("name") if isinstance(l, dict) else l for l in labels or []]

def title_family(title):
    t = str(title or "").lower()
    for c, keys in FAMILIES:
        if any(k in t for k in keys): return c
    return None

def creator_of(issue):
    """The creator tag, else the title family, else None."""
    for n in _names(issue.get("labels")):
        if isinstance(n, str) and n.startswith(PREFIX): return n[len(PREFIX):]
    return title_family(issue.get("title"))

def klass(creator):
    return "machine" if creator in MACHINE else "owner" if creator == "owner" else "agent"

def counts(issues, now):
    """issues: [{number, title, labels, created (epoch)}] (PRs already left out). -> totals over 24 h, per class, per creator, per creator in 60 min, top 3."""
    c = {"total": 0, "class": {"machine": 0, "owner": 0, "agent": 0}, "creator": {}, "creator_hour": {}, "top3": []}
    for i in issues:
        if LIST_LABEL in _names(i.get("labels")): continue
        age = now - i["created"]
        if age < 0 or age > DAY: continue
        who = creator_of(i) or "untagged"
        c["total"] += 1; c["class"][klass(who)] += 1; c["creator"][who] = c["creator"].get(who, 0) + 1
        if age <= HOUR: c["creator_hour"][who] = c["creator_hour"].get(who, 0) + 1
    c["top3"] = sorted(c["creator"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return c

def has_evidence(title, body):
    return bool(EVIDENCE.search(f"{title}\n{body}"))

def never_capped(creator, title, labels, cnt):
    """-> why it is never capped, or ''. One test each."""
    low = {str(n).lower() for n in _names(labels)}
    t = str(title or "")
    if creator == "owner": return "owner's own task"
    if low & {"p0", "security", "privacy"} or SPECIAL.search(t): return "P0, security or privacy"
    if creator == "main-red" and t.lower().startswith("main red"): return "red main (filed after the re-run)"
    if creator == "deploy" and t.lower().startswith("deploy failed"): return "failed deploy"
    if creator == "canary" and not (cnt.get("creator") or {}).get("canary"): return "the one canary a day"
    return ""

def decide(creator, title, body, labels, cnt, mode="log", cap=MACHINE_CAP):
    """Pure. -> {action: file|list|low, reason, blocks}. blocks is True only in mode "on" (log: what would have been). No count = file."""
    out = {"action": "file", "reason": "", "blocks": mode == "on"}
    if mode == "off" or not cnt: return {**out, "blocks": False}
    why = never_capped(creator, title, labels, cnt)
    if why: return {**out, "reason": "never capped: " + why}
    cls = klass(creator)
    if cls == "machine":
        if cnt["creator_hour"].get(creator, 0) >= PER_CREATOR:
            return {**out, "action": "list", "reason": f"{creator} filed {cnt['creator_hour'][creator]} in 60 min (limit {PER_CREATOR})"}
        if cnt["class"]["machine"] >= cap:
            return {**out, "action": "list", "reason": f"machine-made {cnt['class']['machine']} in 24 h (cap {cap})"}
    elif cls == "agent" and cnt["total"] > LATER_ALL and not has_evidence(title, body):
        return {**out, "action": "low", "reason": f"{cnt['total']} new in 24 h (over {LATER_ALL}) and no incident, alarm or number named"}
    return out

def list_line(creator, title, body, now):
    """One dated line holding the whole finding (title and body), so nothing is dropped."""
    b = " ".join(str(body or "").split())[:2000]
    return f"{__import__('israel_time').fmt(now)} [{creator}] {title}" + (f" | {b}" if b else "")

def step_cap(avg7, cap, stepped, now):
    """The cap only goes down: 30 -> 25 -> 20 when the 7-day machine average is under 20, one step a week. -> new cap."""
    if cap not in CAP_STEPS: cap = MACHINE_CAP
    if avg7 is None or avg7 >= STEP_AVG or cap == CAP_STEPS[-1] or now - (stepped or 0) < WEEK: return cap
    return CAP_STEPS[CAP_STEPS.index(cap) + 1]

def alarms(cnt, cap, new_prev, closed_now, closed_prev):
    """-> [(subject, text)] plain words for the inspector. new_prev / closed_*: the 24 h before the last 24 h, and closed in each window (None = unknown)."""
    out = []
    if cnt["total"] > ALARM_ALL:
        top = ", ".join(f"{c} {n}" for c, n in cnt["top3"]) or "no tag"
        out.append(("all-130", f"{cnt['total']} new issues in the last 24 hours (alarm above {ALARM_ALL}). Top creators: {top}. Next step: read what the top creator files and stop what is not needed."))
    if cnt["class"]["machine"] >= cap:
        out.append(("machine-cap", f"The machine-made cap is reached: {cnt['class']['machine']} in 24 hours (cap {cap}). Over the cap findings go to rolling lists (when the switch is on). Next step: find which creator floods and fix it at its source."))
    if None not in (new_prev, closed_now, closed_prev) and cnt["total"] - closed_now > PILE_GAP and new_prev - closed_prev > PILE_GAP:
        out.append(("pile", f"The pile grows two days in a row: {cnt['total']} new against {closed_now} closed (last 24 h), {new_prev} new against {closed_prev} closed (the day before). Next step: the groomer and the orchestrator close or fold more than the factory files."))
    return out

# ---------- state ----------
def _path(path=None):
    if path: return Path(path)
    return rundir.runs() / "intake_cap.json"

def load(path=None):
    try:
        d = json.loads(_path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save(st, path=None):
    try:
        p = _path(path); p.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(p, json.dumps(st))
    except Exception: pass

def current_cap(path=None):
    c = load(path).get("cap")
    return c if c in CAP_STEPS else MACHINE_CAP

def _record_would(creator, action, now, path=None):
    st = load(path); w = [x for x in st.get("would", []) if isinstance(x, list) and len(x) == 3 and now - x[0] < WEEK][-500:]
    w.append([now, creator, action]); st["would"] = w; save(st, path)

def would_have(now=None, path=None, window=DAY):
    """What log mode would have done in the last `window` (24 h): findings that would have gone to a list or got the low priority. For the nightly line."""
    now = time.time() if now is None else now
    r = {"mode": _mode(), "window_h": window // HOUR, "listed": 0, "low": 0, "by_creator": {}}
    for ts, who, act in load(path).get("would", []):
        if now - ts > window: continue
        r["listed" if act == "list" else "low"] += 1
        r["by_creator"][who] = r["by_creator"].get(who, 0) + 1
    return r

def _mode():
    try:
        import hygiene_flags
        return hygiene_flags.state("intake-cap")
    except Exception: return "log"

# ---------- gh shell (run(args, capture_output=True, text=True) -> .returncode .stdout; tools/file.py passes its own gh) ----------
def _epoch(s): return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) if s else None

def _page(run, repo, query, page):
    r = run(["api", f"repos/{repo}/issues?{query}&per_page=100&page={page}"], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(f"gh api issues exit {r.returncode}")
    got = json.loads(r.stdout or "")
    if not isinstance(got, list): raise RuntimeError("unexpected gh output")
    return got

def fetch_created(repo, run, now, hours=24, max_pages=10):
    """Issues (no PRs) created in the last `hours`, newest first. Unreadable -> raises."""
    cut, out = now - hours * HOUR, []
    for p in range(1, max_pages + 1):
        got = _page(run, repo, "state=all&sort=created&direction=desc", p)
        for i in got:
            if "pull_request" in i: continue
            c = _epoch(i.get("created_at"))
            if c is not None and c >= cut: out.append({"number": i["number"], "title": i.get("title"), "created": c, "labels": _names(i.get("labels"))})
        if len(got) < 100 or (got and (_epoch(got[-1].get("created_at")) or 0) < cut): return out
    return out

def fetch_closed(repo, run, now, hours=48, max_pages=10):
    """Close times (epochs) of issues closed in the last `hours`."""
    cut, out = now - hours * HOUR, []
    for p in range(1, max_pages + 1):
        got = _page(run, repo, "state=closed&sort=updated&direction=desc", p)
        out += [c for i in got if "pull_request" not in i for c in [_epoch(i.get("closed_at"))] if c is not None and c >= cut]
        if len(got) < 100 or (_epoch(got[-1].get("updated_at")) or 0) < cut: return out
    return out

def find_list_line(repo, run, creator, marker):
    """Find a queued line by its marker in list issues and their comments."""
    query = f"state=all&labels={LIST_LABEL},{PREFIX}{creator}"
    for i in _pages(run, f"repos/{repo}/issues?{query}"):
        if i.get("title") != LIST_TITLE.format(creator) or "pull_request" in i:
            continue
        ref = i.get("html_url") or f"#{i['number']}"
        if marker in (i.get("body") or ""):
            return ref
        for c in _pages(run, f"repos/{repo}/issues/{i['number']}/comments?"):
            if marker in (c.get("body") or ""):
                return ref
    return None


def _pages(run, query):
    separator = "" if query.endswith("?") else "&"
    page = 1
    while True:
        r = run(["api", f"{query}{separator}per_page=100&page={page}"], capture_output=True, text=True)
        if r.returncode: raise RuntimeError("rolling list unreadable")
        items = json.loads(r.stdout)
        if not isinstance(items, list): raise ValueError("unexpected rolling list response")
        yield from items
        if len(items) < 100: return
        page += 1


def gh_append_line(repo, run):
    """-> append_line(creator, line) -> list ref (the URL of the creator's rolling list issue). One open issue `Rolling list: <creator>` per creator, a comment per line."""
    def append(creator, line):
        title = LIST_TITLE.format(creator)
        for i in _page(run, repo, f"state=open&labels={LIST_LABEL},{PREFIX}{creator}", 1):
            if i.get("title") == title and "pull_request" not in i:
                r = run(["api", "-X", "POST", f"repos/{repo}/issues/{i['number']}/comments", "-f", f"body={line}"], capture_output=True, text=True)
                return (i.get("html_url") or f"#{i['number']}") if r.returncode == 0 else None
        r = run(["api", "-X", "POST", f"repos/{repo}/issues", "-f", f"title={title}", "-f", f"body={line}",
                 "-f", f"labels[]={LIST_LABEL}", "-f", f"labels[]={PREFIX}{creator}"], capture_output=True, text=True)   # creator:<name> tag, not counted (rolling-list)
        if r.returncode: return None
        try: d = json.loads(r.stdout); return d.get("html_url") or f"#{d['number']}"
        except (ValueError, KeyError, TypeError): return None
    return append

def _issue_no(ref):
    m = re.search(r"/issues/(\d+)", str(ref)) or re.search(r"#(\d+)", str(ref))
    return int(m.group(1)) if m else 0

# ---------- the filing hook ----------
def for_filing(repo, creator, title, body, labels, run, append_line=None, now=None, mode=None, path=None, fetch=None, log_path=None, defer=None):
    """Called by tools/file.py before the REST create of an issue. Never raises. -> None (file as today) | {"action": "list", "ref": list_ref} | {"action": "low", "labels": ["P3"]}.
    A successful defer queues the line and returns {"action": "queued"}. Log mode records what would have been and returns None."""
    try:
        mode = _mode() if mode is None else mode
        if mode == "off": return None
        now = time.time() if now is None else now
        cnt = counts((fetch or (lambda: fetch_created(repo, run, now)))(), now)
        d = decide(creator, title, body, labels, cnt, mode, current_cap(path))
        if d["action"] == "file": return None
        if not d["blocks"]: _record_would(creator, d["action"], now, path); return None
        if d["action"] == "low": return {"action": "low", "labels": ["P3"], "reason": d["reason"]}
        line = list_line(creator, title, body, now)
        if defer and defer(line, d["reason"]):
            return {"action": "queued"}
        ref = (append_line or gh_append_line(repo, run))(creator, line)
        if not ref: return None          # nothing could be written: file as today, never drop
        log_list(ref, creator, title, body, line, d["reason"], now=now, path=log_path)
        return {"action": "list", "ref": ref, "reason": d["reason"]}
    except Exception: return None

def log_list(ref, creator, title, body, line, reason, *, now=None, path=None):
    try:
        import hygiene_log
        hygiene_log.log_action("hold", _issue_no(ref), "intake_cap", f"{creator} finding put on its rolling list: {reason}",
                               {"list": str(ref), "line": line, "creator": creator, "title": title, "body": str(body or "")[:2000]}, now=now, path=path)
    except Exception: pass


# ---------- the hourly watchdog step ----------
def tick(now, runs, send=None, fetch=None, mode=None, repo=None, run=None):
    """Once per hour (state .runs/intake_cap.json): counts, alarms (once a day each, send(subject, text)), the cap step-down. Never raises.
    fetch(now) -> (issues over 7 days, close epochs over 48 h) is injectable. -> summary dict or None. Skipped under OREN_TEST unless fetch is given."""
    try:
        if fetch is None and os.environ.get("OREN_TEST"): return None
        mode = _mode() if mode is None else mode
        if mode == "off": return None
        sp = Path(runs) / "intake_cap.json"; st = load(sp)
        if now - st.get("last_tick", 0) < HOUR: return None
        if fetch is None:
            import runner as R, utf8run
            repo = repo or R.REPO; run = run or (lambda a, **kw: utf8run.run(["gh", *a], **kw))
            fetch = lambda n: (fetch_created(repo, run, n, hours=7 * 24, max_pages=12), fetch_closed(repo, run, n, hours=48))
        week, closed = fetch(now)
        cnt = counts(week, now)
        prev = counts([{**i, "created": i["created"] + DAY} for i in week], now)["total"]     # the 24 h before the last 24 h
        cap = st.get("cap") if st.get("cap") in CAP_STEPS else MACHINE_CAP
        c_now = sum(1 for c in closed if now - c <= DAY); c_prev = sum(1 for c in closed if DAY < now - c <= 2 * DAY)
        has48 = bool(week) and min(i["created"] for i in week) <= now - 2 * DAY      # a window the data does not cover is unknown
        pile = (prev if has48 else None, c_now if has48 else None, c_prev if has48 else None)
        machine7 = sum(1 for i in week if klass(creator_of(i) or "") == "machine" and LIST_LABEL not in _names(i.get("labels")) and 0 <= now - i["created"] <= WEEK)
        avg7 = machine7 / 7 if week and min(i["created"] for i in week) <= now - 6 * DAY else None
        new_cap = step_cap(avg7, cap, st.get("stepped"), now)
        if new_cap != cap: st["cap"], st["stepped"] = new_cap, now
        day = __import__("israel_time").day(now); al = st.get("alarmed") if isinstance(st.get("alarmed"), dict) else {}
        sent = []
        for subj, text in alarms(cnt, new_cap, *pile):
            if al.get(subj) == day: continue
            if send: send(subj, text)
            al[subj] = day; sent.append(subj)
        st["alarmed"] = al; st["last_tick"] = now; st["counts"] = {"total": cnt["total"], "machine": cnt["class"]["machine"], "avg7": avg7}
        cur = load(sp)                                      # re-read: a `would` line written by file.py while the fetch ran must not be lost; only the keys this tick owns are set
        cur.update({k: st[k] for k in ("alarmed", "last_tick", "counts", "cap", "stepped") if k in st}); save(cur, sp)
        return {"total": cnt["total"], "class": cnt["class"], "top3": cnt["top3"], "cap": new_cap, "avg7": avg7, "alarms": sent}
    except Exception: return None

if __name__ == "__main__":
    print(json.dumps(would_have(), indent=1))

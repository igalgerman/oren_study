"""factory board writer (#1119, #1233): reads the runner's LOCAL files in .runs/ and writes ONE small board.json for the herdr-app view (main.js).
No network, no gh, no writes anywhere but board.json. A missing or stale source becomes None (= 'unknown' on the board),
never a green or red guess. The watchdog calls write() every minute (board_tick); the CLI is only for a one-off run.
Usage: python3 board.py [RUNS_DIR] [OUT_FILE]   (default RUNS = ../../runner/.runs, OUT = RUNS/board.json)"""
import calendar, json, os, re, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import no_lane as NL, blocker_hygiene as BH, prio_ladder as PL, task_state as TS   # #5067: the picker's own rule for what can block; #5068: the one label rule (pure, no I/O); #6596: the one task state

import voice_health

STALE_S = 600            # a source older than 10 min is unknown
LOOP_STALE_S = 1200      # #2786: files the watchdog writes once per loop (a loop can take over 10 min): 20 min, and the board says how old the GitHub read is
STRIP_STEP_S = 900       # #3402: the 24 h strip = the journal's samples in 15-min buckets (96); the board keeps no history points of its own
STRIP_SPAN_S = 86400
MOVING_RED_S = 1200      # last merge older than 20 min while PRs are ready -> red
RUNNER_CAN_MERGE = ("review", "ci", "merging")   # a PR in any other state (draft, blocked, ci-red, conflict, owner) is not ready for the runner
# #2786: work the runner merged or ended leaves Running now and Agents within LEAVE_S: one board write between watchdog steps (60 s + the longest step) + one panel read (60 s).
LEAVE_S = 360
FINISH_EVENTS = ("merged", "ended")
RESTART_EVENTS = ("start", "resolve", "retry")
FINISH_KEEP_S = 86400    # a finish record older than this no longer hides anything
CLOSED_TRUST_S = 3600    # the cached closed list may hide work while the cache is this young (it is only read, never fetched here)

def _src(runs, name, now, key="ts", max_age=STALE_S, d=None):
    """-> data when fresh, else None. Freshness = the file's own timestamp field `key` (epoch s); most usage.json / governor.json
    files carry no epoch field, so then the file's modified time is used (that is intended). `d` = the file's data when the caller already read it (#5696)."""
    p = Path(runs) / name
    try:
        if d is None: d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict): return None
        at = d.get(key)
        if not isinstance(at, (int, float)): at = p.stat().st_mtime
        return d if now - at <= max_age else None
    except Exception: return None

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")   # fixed English words: strftime("%a") follows the PC's locale

def _hhmm(t): return time.strftime("%H:%M", time.localtime(t))

def _reset_text(iso, with_day):
    """usage.json reset (ISO string, may be None or junk) -> local 'HH:MM' / 'Ddd HH:MM', else None. The mod never does time-zone math."""
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
        if with_day: return f"{DAYS[time.localtime(t).tm_wday]} {_hhmm(t)}"
        return _hhmm(t)
    except Exception: return None

def _limits(runs, now):
    """#6455: both usage limits as the governor last saw them (governor.json < LOOP_STALE_S old), the reset as local text; None = unknown."""
    lim = (_src(runs, "governor.json", now, "at", LOOP_STALE_S) or {}).get("limits")
    if not isinstance(lim, dict): return None
    out = dict(lim)
    for key, with_day in (("week", True), ("five", False)):
        w = lim.get(key)
        if isinstance(w, dict) and isinstance(w.get("reset"), (int, float)):
            out[key] = {**w, "reset": _reset_text(datetime.fromtimestamp(w["reset"], timezone.utc).isoformat(), with_day)}
    return out

def _read_at(ra):
    """usage.json read_at -> epoch seconds or None. The panel (lanes.ts usageJson) writes an ISO string; a number is kept too."""
    if isinstance(ra, bool): return None
    if isinstance(ra, (int, float)): return ra
    if not isinstance(ra, str) or not ra: return None
    try: return datetime.fromisoformat(ra.replace("Z", "+00:00")).timestamp()
    except Exception: return None

def _usage_read_at(usage):
    """#3464: when the panel last SUCCESSFULLY read the usage numbers: `checked_at` (moves on every good read), else `read_at` (an older file; it moves only when a number changes). Epoch s or None."""
    if not isinstance(usage, dict): return None
    t = _read_at(usage.get("checked_at"))
    return t if t is not None else _read_at(usage.get("read_at"))

def _lanes_file(runs, now):
    """#1233: lanes.py writes lanes.json only while the poller runs and deletes it on exit. Missing file = {"issues": []}.
    Fresh = its issues. Present but stale (> STALE_S) or not valid JSON = None (unknown)."""
    p = Path(runs) / "lanes.json"
    try: raw = p.read_text(encoding="utf-8")
    except FileNotFoundError: return {"issues": []}
    except Exception: return None
    try:
        d = json.loads(raw)
        if not isinstance(d, dict): return None
        at = d.get("at")
        if not isinstance(at, (int, float)): at = p.stat().st_mtime
        if now - at > STALE_S: return None
        return {"issues": [int(i) for i in d.get("issues") or []]}
    except Exception: return None

def _locked(runs, alive):
    """Issue numbers whose issue-<n>.lock is held by a live pid (the watchdog's locked_issues rule, #765). Cloud work leaves no lanes.json, only
    this lock. `alive(pid)` is the runner's own check (os.kill(pid, 0) would kill a process on Windows, so the board never does it itself);
    None = no check given = no locks counted."""
    out = set()
    if alive is None: return out
    for f in Path(runs).glob("issue-*.lock"):
        m = re.fullmatch(r"issue-(\d+)\.lock", f.name)
        try: pid = int(f.read_text(encoding="utf-8").split("\n")[0].strip())
        except (OSError, ValueError): continue
        try:
            if m and alive(pid): out.add(int(m[1]))
        except Exception: pass
    return out

def _windowed(windows):
    """#1802: issue numbers with a live run-<n> window (the launcher, or a cloud worker before it took its lock)."""
    out = set()
    for w in windows or []:
        m = re.fullmatch(r"run-(\d+)", str(w.get("name", ""))) if isinstance(w, dict) else None
        if m and w.get("state") == "live": out.add(int(m[1]))
    return out

def _lanes(runs, now, alive=None, windows=None):
    """#1233: the running issues = lanes.json plus the held issue locks, each once, sorted. lanes.json stale or unreadable: the held locks alone
    when there are any (a live lock is real evidence), else None (unknown). Nothing running = a real {"issues": []}."""
    f, locks = _lanes_file(runs, now), _locked(runs, alive) | _windowed(windows)
    if f is None and not locks: return None
    return {"issues": sorted(set((f or {}).get("issues") or []) | locks)}

def _prev(ts, now):
    """#2967: the count of the 24 h before the last 24 h, or None when the list does not reach back that far (missing history is unknown, never 0)."""
    if not ts or min(ts) > now - 172800: return None
    return sum(1 for t in ts if now - 172800 <= t < now - 86400)

def _ci_state(d):
    """#1327: main_ci.json `state` as ghcache.main_ci_of writes it: SUCCESS -> pass, FAILURE / ERROR -> fail; PENDING, "", anything else -> None."""
    st = (d or {}).get("state")
    return "pass" if st == "SUCCESS" else "fail" if st in ("FAILURE", "ERROR") else "running" if st in ("PENDING", "EXPECTED") else None   # #2967: checks still running is said, not n/a

def _plabel(issue):
    for l in issue.get("labels") or []:
        n = l.get("name") if isinstance(l, dict) else l
        if isinstance(n, str) and re.fullmatch(r"P[0-3]", n): return n
    return None

def _queue(runs, gh, now, base=""):
    q = _src(runs, "queue.json", now, "at")
    if q is None or not isinstance(q.get("order"), list): return None
    order = [n for n in q["order"] if isinstance(n, int)]
    by = {i.get("number"): i for i in (gh or {}).get("open") or []}
    tasks = [i for i in (gh or {}).get("open") or [] if NL.is_task(i)]      # #5344: every number counts tasks only
    nxt = []
    for n in order[:4]:
        issue = by.get(n, {})
        labels = _names(issue)
        nxt.append({"n": n, "title": str(issue.get("title") or ""), "p": _plabel(issue),
                    "rung": PL.rung_name(labels, PL.rung_of(labels, raised=1), hebrew=True), "url": _url(issue, base, "issues", n)})
    held = None   # #2786: marked ready but not startable (a blocker or a hold): said apart, never mixed into `ready`
    if gh and gh.get("open_complete"):
        held = sum(1 for i in tasks if "ready-for-agent" in _names(i) and not _names(i) & ({"in-progress"} | NL.HELD | NL.NO_LANE) and i.get("number") not in order)
    return {"ready": len(order), "held": held, "next": nxt, "open": len(tasks) if gh and gh.get("open_complete") else None}

MERGE_OK = "אישור מיזוג"   # the first words of every merge-ok question = merge_ok.PREFIX (test_board.py checks they stay equal; no runner import here); Hebrew by design, no English original

def _window_n(window):
    """The issue number a question window names: '#12', 'issue-12', 'review-12', 'intake-12', 'remote-12' (owner_q.issue_ref); else None."""
    m = re.match(r"(?:issue|review|intake|remote)-(\d+)", window or "") or re.match(r"#(\d+)$", window or "")
    return int(m[1]) if m else None

def _console_base():
    """#3409: the console address of the LOCAL config (the file console_mirror reads: console_mirror.CONF, env OREN_CONSOLE_JSON), or None. Only the `url` is read, never a key; nothing from it is kept in the repo."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import console_mirror as CM
        c = json.loads(Path(CM.CONF).read_text(encoding="utf-8"))
        u = c.get("url") if isinstance(c, dict) else None
        return u if isinstance(u, str) and u.startswith("https://") else None
    except (OSError, ValueError, ImportError): return None

def _card_link(base, key):
    """#3409: the console link of ONE card (console_mirror.card_link: `<base>/console#<key>`); None without an address or a key."""
    if not base or not key: return None
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import console_mirror as CM
    return CM.card_link(base, key)

def _questions(items, by=None, base=None):
    """The panel's rows = every item of the one needs-you list (#3726; #3277: no cap): a question or merge card (Hebrew text, English original en, window, link, title of the
    issue the window names from the cache, merge), or a to-do step (todo, text = its title, old = waits over 7 days). #1233 owner round: title + merge give a Hebrew-only question one line."""
    if items is None: return None
    s = lambda q, k: q[k] if isinstance(q.get(k), str) else ""
    title = lambda w: str((by or {}).get(_window_n(w), {}).get("title") or "")
    out = []
    for i in items:
        if i["kind"] == "todo":
            out.append({"text": i["text"], "en": "", "window": "", "url": "", "title": "", "merge": False, "todo": True, "old": i["old"], "since": i["at"]}); continue
        q = i["q"]
        out.append({"text": q["text"], "en": s(q, "en"), "window": s(q, "window"), "url": s(q, "url"),   # #1233: en = the English original (owner_q.open_questions)
                    "title": title(s(q, "window")), "merge": i["kind"] == "merge", "since": i["at"],   # #3404: since = when it was asked (None = unknown): the row says how long it waits
                    **({"key": q["key"], "console": _card_link(base, q["key"])} if isinstance(q.get("key"), str) and q["key"] else {}),   # #3409: the card key and its console link (the panel dialog's buttons open it); console None = no console address here. An old file with no key: neither field
                    **({"why": q["why"]} if isinstance(q.get("why"), dict) and q["why"] else {})})      # #3399: why / why-you / keep / blocks, already scrubbed by modcache.qs_of
    return out

OLD_STEP_S = 7 * 86400   # #3726: an open to-do step older than 7 days is marked old

def waiting_of(runs):
    """(#3954) key -> {on, when}: what the owner cannot act on now (the runner's owner_wait list). {} when there is none."""
    rows = (_raw(runs, "owner_waiting.json") or {}).get("rows")
    return {k: v for k, v in rows.items() if isinstance(v, dict)} if isinstance(rows, dict) else {}      # a row that is not an object is no wait (review note, PR 3984)

def actionable(items, waiting):
    """The needs-you list split: (what he can act on now, what waits, each with its `wait`). None stays None."""
    if items is None: return None, []
    key = lambda i: i.get("key") or (i.get("q") or {}).get("key")
    return [i for i in items if key(i) not in waiting], [{**i, "wait": waiting[key(i)]} for i in items if key(i) in waiting]

def yours_now(part_of, asks):
    """(#3954) the panel's second "waiting for you" numbers follow the top one: of the issues labelled as his, those something asks him about now.
    Returns part_of for the table and the tasks line, the others as parked. The work breakdown itself keeps counting labels (the console)."""
    if asks is None: return part_of
    return {n: "parked" if k == "waits_for_you" and n not in asks else k for n, k in part_of.items()}

def asked_issues(items, base):
    """(#3954) the issues that ask the owner for something he can act on now.
    None = the list is unknown. A step of another repo has its own numbers and is left out."""
    if items is None: return None
    here = lambda i: not i.get("repo") or str(base or "").rstrip("/").endswith("/" + i["repo"])
    ns = (i.get("issue") if i["kind"] == "todo" and here(i) else _window_n(str((i.get("q") or {}).get("window") or "")) if i["kind"] != "todo" else None for i in items)
    return {int(n) for n in ns if str(n or "").isdigit()}

def needs_you_items(insp, now):
    """#3726: THE list of what waits for the owner = the open questions + the open merge cards (both in `console_qs`: the cards the console's Needs-you screen lists) + the open to-do steps (`todos`), oldest first.
    The tile number, the panel's count and its rows are all this list (the console's own list is the same three kinds). None = a part is unknown: never a short count.
    Each item: {kind: question|merge|todo, text, at (epoch or None), old (a step older than 7 days)} plus the question's own fields."""
    qs, todos = (insp or {}).get("console_qs"), (insp or {}).get("todos")      # the questions are the console's own list (console_mirror.listed_snapshot): no notes, no held round questions, every console project
    if not isinstance(qs, list) or not isinstance(todos, list): return None
    items = [{"kind": "merge" if str(q["text"]).lstrip().startswith(MERGE_OK) else "question", "at": _epoch(str(q.get("at") or "")), "old": False, "q": q}
             for q in qs if isinstance(q, dict) and isinstance(q.get("text"), str)]
    for t in todos:
        if not isinstance(t, dict): continue
        at = t.get("at") if isinstance(t.get("at"), (int, float)) and not isinstance(t.get("at"), bool) else None
        items.append({"kind": "todo", "key": t.get("key"), "issue": t.get("issue") if isinstance(t.get("issue"), int) and not isinstance(t.get("issue"), bool) else None, "repo": t.get("repo"), "at": at, "old": at is not None and now - at > OLD_STEP_S, "text": str(t.get("title") or "צעד פתוח")[:120]})
    return sorted(items, key=lambda i: (i["at"] is None, i["at"] or 0))     # oldest first; an unknown time last

AGENT_QUIET_S = 3600     # #3401: an agent alarm with no repeat for 60 min is shown as quiet

def _alarm_name_he(key):
    """#4081: the owner reads Hebrew: the incident key `RULE|subject` becomes its Hebrew name (runner/alarm_names.py); without the table, a generic Hebrew name, never the English key."""
    try:
        p = str(Path(__file__).resolve().parents[2] / "runner")
        if p not in sys.path: sys.path.insert(0, p)
        import alarm_names
        return alarm_names.name_he(key)
    except Exception: return "התראה של סוכן"

def _agent_alarms(runs, now):
    """#3401: agent alarms = the journal's OPEN alarm incidents (journal_state.json, the one record journal_events writes), folded into ONE line:
    {count, items: [{name, since (when the incident was OPENED), who (the owner that handles it), quiet (no repeat for AGENT_QUIET_S)}]}. None = no journal state yet (unknown).
    They are the agents' own business: none of them counts in the health number or in Needs you."""
    d = _raw(runs, "journal_state.json")
    if d is None: return None
    inc = d.get("incidents")
    items = []
    for k, it in sorted((inc if isinstance(inc, dict) else {}).items()):
        if not isinstance(it, dict) or it.get("kind") != "alarm": continue
        op = it.get("opened") if isinstance(it.get("opened"), (int, float)) and not isinstance(it.get("opened"), bool) else None
        last = it.get("last") if isinstance(it.get("last"), (int, float)) and not isinstance(it.get("last"), bool) else op
        if op is None: continue
        items.append({"name": _alarm_name_he(k), "since": int(op), "since_local": _hhmm(op), "who": str(it.get("owner") or "")[:30], "quiet": now - last >= AGENT_QUIET_S})
    return {"count": len(items), "items": items}

def _open_lane_issues(gh):
    """#2645: the cached open issues as {number, labels: [names]} (what lane_count wants), or None without a cache."""
    if not gh or gh.get("open") is None: return None
    return [{"number": i.get("number"), "labels": [l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in gh["open"] if isinstance(i, dict)]

def _working(gh):
    """#2645: the issue numbers really working (the runner's own rule, lane_count.working: in-progress, local and cloud); None = no cache."""
    li = _open_lane_issues(gh)
    if li is None: return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import lane_count
        try: import runner as R; rule = (R.off_lane, R.CANARY_SLOT > 0)
        except Exception: rule = (None, False)
        return lane_count.working(li, *rule)
    except Exception: return None

def _express_limit():
    try: return int(_config_table().get("express_lanes") or 0)
    except Exception: return 0

def _fast_limit():
    try: return int(_config_table().get("fast_lanes", 1))
    except Exception: return 1

def _kind_nums(runs, nums, running):
    """#2866: the lane numbers by kind. The governor cap covers NEW work only (`new`); the rest holds a lane lock but is not new work:
    `testing` (stage-<n> = review: the cloud review / tester), `other` (stage = fix), `waiting` (its PR waits: merge OK, CI, conflict...)."""
    state = {r.get("n"): r.get("state") for r in running}
    k = {"new": [], "waiting": [], "testing": [], "other": []}
    for n in nums:
        try: st = (Path(runs) / f"stage-{n}").read_text(encoding="utf-8").strip()
        except OSError: st = ""
        k["testing" if st == "review" else "other" if st == "fix" else "waiting" if state.get(n, "running") != "running" else "new"].append(n)
    return k

def _governor_floor():
    try: return int(_config_table().get("governor_floor", 1))
    except Exception: return 1

def _plan(runs, now, lanes, gh=None, running=None):
    """#1413: lanes allowed (the governor's last decision, governor.json < STALE_S old) vs working now, with the governor's own reason line and
    its week projection; None = no fresh governor file (unknown). #2645: busy is the length of `lanes` (the one list Running now, Agents and the header
    all show); express = break-glass lanes above the governor number (config express_lanes, #1261): 3 working vs allowed 2 + express 1 is no warning.
    #2866: the express count is taken among the NEW lanes only (an express label on a waiting lane does not hide an over-cap)."""
    g = _src(runs, "governor.json", now, "at", LOOP_STALE_S)
    if g is None or not isinstance(g.get("lanes"), (int, float)): return None
    wp = g.get("week_projected")
    nums = None if lanes is None else list(lanes.get("issues") or [])
    busy = None if nums is None else len(nums)
    ex = 0
    kn = None if nums is None else _kind_nums(runs, nums, running or [])
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import lane_count
        li = _open_lane_issues(gh)
        if li is not None and kn is not None: ex = min(sum(lane_count.exempt_split(li, kn["new"], _express_limit(), _fast_limit()).values()), max(0, len(kn["new"]) - lane_count.allowed_of(g)))   # only the express lanes really above allowed
        pl = lane_count.plan(g, list(range(len(kn["new"]) if kn else 0)), ex)   # #2866: the cap covers new work only
    except Exception: pl = {"allowed": 0 if g.get("stop") else int(g["lanes"]), "warn": None}
    return {"kinds": None if kn is None else {k: len(v) for k, v in kn.items()}, "allowed": pl["allowed"], "busy": busy, "express": ex, "floor": _governor_floor(),
            "warn": None if busy is None else pl["warn"] if "working" in pl else busy != pl["allowed"],
            "stop": bool(g.get("stop")), "reason": str(g.get("line") or g.get("text") or ""), "rule": _gov_rule(g), "zero_until": _zero_until(g), "projected": round(wp) if isinstance(wp, (int, float)) else None}

def _zero_until(g):
    """#3501: the expected restart (epoch) of a budget 0 in governor.json, else None."""
    u = (g.get("budget_zero") or {}).get("until") if isinstance(g.get("budget_zero"), dict) else None
    return int(u) if isinstance(u, (int, float)) else None

def _gov_rule(g):
    """#3397: the governor's rule name: lane_rule (the step that moved the count), else rule, else the 'rule: X' part of its decision line; '' when none."""
    if g.get("stop"): return "stop"
    r = g.get("lane_rule") or g.get("rule")
    if r: return str(r)
    m = re.search(r"rule:\s*([^|]+)", str(g.get("line") or ""))
    return m.group(1).strip() if m else ""

def _pass(runs):
    """#2276: .runs/pass.json (the runner pass: ready count, why nothing started) -> {at, ready, idle_cause}; None = missing. The age is the `at` inside, said by the reader."""
    try:
        d = json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8"))
        return {"at": int(d["at"]), "ready": int(d["ready"]), "idle_cause": str(d.get("idle_cause") or "")[:120]}
    except Exception: return None

def _midnight(now, back=0):
    """Start of the ISRAEL calendar day of `now` (`back` days earlier), whatever the PC's time zone (#2786)."""
    d = _il().now_il(now).date() - timedelta(days=back)
    return _day_epoch(d.isoformat())

def _raw(runs, name):
    """A local JSON object however old it is (for ages and finish records), else None."""
    try:
        d = json.loads((Path(runs) / name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except Exception: return None

def _lock_since(runs, n):
    try: return float((Path(runs) / f"issue-{n}.lock").read_text(encoding="utf-8").split("\n")[2])
    except (OSError, ValueError, IndexError): return None

def _still_on(gh, windows, ow):
    """#5090: issue numbers that are not finished, whatever merged before: a live owner-task-<n> terminal, or an open PR on a lane/<n>-<something> branch.
    Never a worker of `ow` (owner_task.json) whose last report is RESULT: DONE: its tab may be kept open, its work is over."""
    on = [re.fullmatch(r"owner-task-(\d+)", str(w.get("name", ""))) for w in windows or [] if isinstance(w, dict) and w.get("state") == "live"]
    on += [re.match(r"lane/(\d+)-", str(p.get("headRefName") or "")) for p in (gh or {}).get("prs") or [] if str(p.get("state", "")).upper() == "OPEN"]
    said_done = {r.get("issue") for r in (ow or {}).get("panel_rows") or [] if isinstance(r, dict) and r.get("reported_done")}
    return {int(m[1]) for m in on if m} - said_done

def _finished(runs, now, windows, raw, events):
    """#2786: issue numbers whose work is over, from local files only. (a) closed in the cached GitHub list (cache younger than CLOSED_TRUST_S);
    (b) the runner's own `merged` / `ended` record in stats.jsonl with no later restart: not when a lock was taken after it, and not when a
    GitHub read made AFTER it still shows an open PR for the issue. #5090: never an issue of _still_on (live owner-task terminal, open lane/<n>-* PR) unless it reported done.
    raw = gh_cache.json however old, events = _events(): build() reads each file once (#5696)."""
    raw = raw or {}
    ts = raw.get("ts") if isinstance(raw.get("ts"), (int, float)) else 0
    by_num = lambda k: {i.get("number") for i in raw.get(k) or [] if isinstance(i, dict)}
    out = by_num("closed") - by_num("open") if now - ts <= CLOSED_TRUST_S else set()
    events = [e for e in events or [] if isinstance(e.get("issue"), int)
              and e.get("event") in FINISH_EVENTS + RESTART_EVENTS and now - e["ts"] <= FINISH_KEEP_S]
    done = {}
    for e in sorted(events, key=lambda e: e["ts"]):
        if e["event"] in FINISH_EVENTS: done[e["issue"]] = e["ts"]
        else: done.pop(e["issue"], None)
    open_pr = {_issue_of(p) for p in raw.get("prs") or [] if str(p.get("state", "")).upper() == "OPEN"}
    for n, at in done.items():
        since = _lock_since(runs, n)
        if since is not None and since > at: continue
        if n in open_pr and ts > at + 60: continue
        out.add(n)
    return {n for n in out if isinstance(n, int) and n > 0} - _still_on(raw, windows, _raw(runs, "owner_task.json"))

def _five_h_note(runs, u, now):
    """#2786: why the usage reading is missing, in words; None when there is a reading. #3547: a reading with no 5-hour figure is normal (the plan has no 5-hour limit): no note."""
    if u is not None: return None
    when = lambda t: _il().fmt(t)
    if u is None:
        try: return f"The usage file was last written {when((Path(runs) / 'usage.json').stat().st_mtime)}: check that the usage panel is open."
        except OSError: return "There is no usage file yet: the usage panel has not written one."

PANEL_DIR = "panel"   # #3398: the view watches this small folder; it holds only the mirror of board.json

def _stamp(runs, name, key):
    """#3398: the time a local file's numbers date from: its own epoch field `key`, else its modified time, else None."""
    d = _raw(runs, name)
    if d is None: return None
    at = d.get(key)
    if isinstance(at, (int, float)) and not isinstance(at, bool): return int(at)
    try: return int((Path(runs) / name).stat().st_mtime)
    except OSError: return None

def _input_at(runs, gh_at):
    """#3398: when each input of the panel was last read (epoch s or None): lanes, GitHub cache, usage, CI. The view turns it into ages."""
    ra = _usage_read_at(_raw(runs, "usage.json"))
    return {"lanes": _stamp(runs, "lanes.json", "at"), "github": gh_at, "usage": int(ra) if ra is not None else _stamp(runs, "usage.json", "ts"), "ci": _stamp(runs, "main_ci.json", "at")}

ICONS = ("icon-cloud.svg", "icon-local.svg")   # the panel's own icons, copied with the view (main.js draws them from mods/factory-board/)

def view_sync(runs, app_home=None):
    """#3398: the panel herdr shows is a COPY made by install.sh. When it differs from the repo, copy the new files into the mod's own folder
    (mods/factory-board) and nothing else: never app settings, keys or layouts. A copy that still reads runs/board.json is moved to read runs/panel/board.json
    (same path form). No copy, or one that reads another folder = untouched. -> the names of the files written ([] = nothing)."""
    home = Path(app_home or os.environ.get("HERDR_APP_HOME") or Path(os.environ.get("USERPROFILE") or Path.home()) / ".config" / "herdr-app")
    dest, here = home / "mods" / "factory-board", Path(__file__).resolve().parent
    text = lambda p: p.read_text(encoding="utf-8").replace("\r\n", "\n")
    norm = lambda s: os.path.normcase(os.path.normpath(s))
    try:
        main = text(dest / "main.js")
        m = re.search(r'^const BOARD = "(.*)";$', main, re.M)
        if not m: return []
        cur = m[1]
        if norm(cur) == norm(str(Path(runs) / "board.json")): want = cur[: len(cur) - len("board.json")] + PANEL_DIR + "/board.json"   # the old install: move it to the watched folder
        elif norm(cur) == norm(str(Path(runs) / PANEL_DIR / "board.json")): want = cur
        else: return []
        new_main = text(here / "main.js").replace('const BOARD = "__BOARD_JSON__";', f'const BOARD = "{want}";', 1)
        files = {"main.js": new_main, **{n: text(here / n) for n in ("board.js", "mod.json", *ICONS)}}      # owner 21 Dec: + the two place icons (cloud / this PC)
        todo = [n for n, body in files.items() if not (dest / n).is_file() or text(dest / n) != body]
        for n in todo: (dest / n).write_text(files[n], encoding="utf-8")
    except OSError: return []
    return todo

def _list_floor(gh):
    """The cache holds the 100 most recently UPDATED PRs: every PR merged after the oldest update in it is in it. -> that time, or None (list complete or unknown)."""
    if not gh or gh.get("prs_complete") is not False: return None
    ups = [t for t in (_epoch(p.get("updatedAt")) for p in gh.get("prs") or []) if t]
    return min(ups) if ups else None

def _runner_only(ev, gh_issues, floor):
    """#2786: times of the runner's `merged` events (no PR number) older than the cache list reaches: stats.merge_events never writes a second, numbered
    event for those, so without this they vanish once the PR leaves the list. One whose PR is still listed or numbered (same issue, 6 h) is not counted twice."""
    if floor is None: return []
    known = list(gh_issues) + [(e.get("issue"), _epoch(e.get("merged_at"))) for e in ev if e.get("event") == "merged" and "pr" in e]
    out = []
    for e in sorted((e for e in ev if e.get("event") == "merged" and "pr" not in e and isinstance(e.get("issue"), int) and e["issue"] > 0 and e["ts"] < floor), key=lambda e: e["ts"]):
        if not any(n == e["issue"] and t and abs(t - e["ts"]) <= 6 * 3600 for n, t in known):
            out.append(e["ts"]); known.append((e["issue"], e["ts"]))
    return out

def _events(runs):
    """The events of stats.jsonl that carry a time; None when the file is missing or unreadable. build() reads it ONCE (5 MB, #5696)."""
    try: text = (Path(runs) / "stats.jsonl").read_text(encoding="utf-8")
    except (OSError, ValueError): return None
    return [e for e in _json_lines(text) if isinstance(e.get("ts"), (int, float))]

def _today(ev, gh_merged, now, gh_issues=(), floor=None):
    """#1233: {merged, started, blocked, tests_failed}, each [today, yesterday] by ISRAEL calendar day. gh_merged = {PR key: merge time} of the gh cache
    (None when it is stale); #2786: stats.jsonl `merged` events add the PRs that fell out of the cache's last-100 list. The rest from stats.jsonl
    (`ev` = _events(); None when the file is missing)."""
    t0, y0 = _midnight(now), _midnight(now, 1)
    pair = lambda ts: [sum(1 for t in ts if t0 <= t <= now), sum(1 for t in ts if y0 <= t < t0)]
    of = lambda name: None if ev is None else pair([e["ts"] for e in ev if e.get("event") == name])
    merged = None
    if gh_merged is not None:
        every = dict(gh_merged)
        for e in ev or []:
            at = _epoch(e.get("merged_at")) if e.get("event") == "merged" and isinstance(e.get("pr"), int) else None
            if at: every.setdefault(e["pr"], at)
        merged = pair(list(every.values()) + _runner_only(ev or [], gh_issues, floor))
        if floor is not None and floor > y0: merged[1] = None      # #6734: the list does not reach back to all of yesterday: not known, never a number that is too low
    out = {"merged": merged, "started": of("start"), "blocked": of("blocked"), "tests_failed": of("test_fail")}
    return out if any(v is not None for v in out.values()) else None

def _registry():
    """-> (registry, projects dict) or None when projects.toml cannot be read."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        import projects as P
        reg = P.load(os.environ.get("PROJECTS_TOML") or None)   # read the env at call time (tests point it at a dummy registry)
        return reg, P.projects(reg)
    except Exception: return None

def _base_url(r):
    """https://github.com/<repo of the default project>, '' when unknown. The links of PRs and issues are built on it when the cache has no url."""
    if not r: return ""
    try: return "https://github.com/" + r[1][r[0]["default"]]["repo"]
    except Exception: return ""

def _url(item, base, kind, n):
    u = (item or {}).get("url")
    if isinstance(u, str) and u.startswith("https://"): return u
    return f"{base}/{kind}/{n}" if base and isinstance(n, int) else ""

def _by_number(gh):
    """Issues of the cache by number (closed first, open wins): the titles of running tasks and questions."""
    by = {}
    for k in ("closed", "open"):
        for i in (gh or {}).get(k) or []:
            if isinstance(i, dict) and isinstance(i.get("number"), int): by[i["number"]] = i
    return by

def _names(item):
    return {(l.get("name") if isinstance(l, dict) else l) for l in (item or {}).get("labels") or []}

def _issue_of(p):
    """The issue a PR works on: its closing references, lane/<n> or lane/<n>-<part> (#5219), or a `Fixes #n` line; else None."""
    for r in p.get("closingIssuesReferences") or []:
        if isinstance(r, dict) and isinstance(r.get("number"), int): return r["number"]
    m = re.fullmatch(r"lane/(\d+)(?:-.*)?", p.get("headRefName") or "") or re.search(r"Fixes\s+(?:\S+)?#(\d+)", p.get("body") or "")
    return int(m[1]) if m else None

GAME_LABELS = {"core", "game"}         # #1228 split: the board counts an item as game only with one of these; everything else is infra (the default project). repos.route also reads the `area:` tag (#796); here area:game alone stays a mismatch to report (#6610)
SIDE_LABELS = GAME_LABELS | {"infra"}   # a PR's own label that names a side decides; without one its issue's labels decide

def _projects(gh, r=None, running=None):
    """#1233: rows: the registry's default project, then its kind='game' project. Game and infra share ONE repo today, so an item is the game
    project's only with the label `core` or `game` (the #1228 split, repos.route), else the default's. The registry's `labels` (`pack`) are a lane
    label on nearly every issue, tools-only ones too, so they never pick a project. A PR goes by its own side label (core / game / infra), else by
    its issue's labels (closingIssuesReferences, lane/<n>, `Fixes #n`); PRs of the separate game repo (cache section `game`) are all game.
    Counts = open issues / open PRs. No cache = None (unknown); any other project has no source, so no row."""
    r = r or _registry()
    if not r: return None
    reg, allp = r
    d = reg.get("default")
    if d not in allp: return None
    game = next((n for n, pr in allp.items() if n != d and pr.get("kind") == "game"), None)
    rows = [{"name": d, "kind": allp[d].get("kind", ""), "issues": None, "prs": None}]
    if game: rows.append({"name": game, "kind": "game", "issues": None, "prs": None})
    if gh is None: return rows
    # #1777: a PR shown under Running now counts in the card of its row's project (one source for the list and the card)
    pin = {x["pr"]["n"]: x["project"] for x in running or [] if x.get("pr") and x.get("project") in {y["name"] for y in rows}}
    by, cnt = _by_number(gh), {x["name"]: x for x in rows}
    side = lambda names: game if game and names & GAME_LABELS else d
    for x in rows:
        x["issues"] = 0 if isinstance(gh.get("open"), list) else None
        x["prs"] = 0
    for i in gh.get("open") or []:
        if NL.is_task(i): cnt[side(_names(i))]["issues"] += 1
    for p in gh.get("prs") or []:
        if str(p.get("state", "")).upper() != "OPEN": continue
        own, n = _names(p), _issue_of(p)
        if p.get("number") in pin: cnt[pin[p["number"]]]["prs"] += 1; continue
        cnt[side(own if own & SIDE_LABELS or n not in by else _names(by[n]))]["prs"] += 1
    if game and isinstance(gh.get("game"), dict) and isinstance(gh["game"].get("open_prs"), int): cnt[game]["prs"] += gh["game"]["open_prs"]
    return rows

def _mentions_game_path(issue, names):
    text = f"{issue.get('title') or ''} {issue.get('body') or ''}"
    if any(name.startswith("area:") and name != "area:game" for name in names):
        # A non-game task can mention the folder in a rule that spans projects.
        return bool(re.search(r"oren2/(?:[\w.-]+/)*[\w.-]+\.[\w-]+(?![\w/-]|\.[\w.-])", text))  # game-tree-ok: text only
    return "oren2/" in text  # game-tree-ok: text only

def _split_check(gh, rows):
    """#2416: one source of truth for the split (the labels core / game). -> {mismatch, game_labelled, alarm} or None without a cache.
    mismatch = open issues with no game label whose title or body names a game path (a file is required for non-game areas). alarm = the game row
    shows fewer issues than the open game-labelled ones (counted again here straight from the labels). The real wrong-side case is `mismatch`
    (game text, no game label): any such issue raises the alarm, except a rolling mixed list and a health regression (#2857)."""
    if not isinstance(gh, dict) or not isinstance(gh.get("open"), list): return None
    op = [i for i in gh["open"] if isinstance(i, dict) and NL.is_task(i)]
    lab = [i for i in op if _names(i) & GAME_LABELS]
    mis = sorted(i["number"] for i in op if isinstance(i.get("number"), int) and not (names := _names(i)) & GAME_LABELS
                 and not BH.rolling(i) and not str(i.get("title") or "").startswith("Health regression:")   # #2857: a rolling mixed list has no right side; the health template only names the folder
                 and _mentions_game_path(i, names))
    g = next((x for x in rows or [] if x.get("kind") == "game"), None)
    shown = g.get("issues") if g else None
    return {"mismatch": mis, "game_labelled": len(lab), "alarm": bool(mis) or (isinstance(shown, int) and shown < len(lab))}

def _side(r, names):
    """#1413: the project name an item belongs to (the game project with label core / game, else the registry's default); '' when no registry."""
    if not r: return ""
    reg, allp = r; d = reg.get("default")
    game = next((n for n, pr in allp.items() if n != d and pr.get("kind") == "game"), None)
    return game if game and names & GAME_LABELS else d or ""

def _project_names(r):
    """#3734 the project names of the console's switcher, in the order of the board's project rows (the default first, then the game); [] without a registry."""
    if not r: return []
    reg, allp = r; d = reg.get("default")
    if d not in allp: return []
    game = next((n for n, pr in allp.items() if n != d and pr.get("kind") == "game"), None)
    return [d] + ([game] if game else [])

def task_projects(runs, now=None):
    """#3734 -> (default project name, {issue number: project name}) from the GitHub cache (open and closed issues): the journal's events say their project through it. ('', {}) without a registry."""
    r = _registry()
    if not r: return "", {}
    gh = _raw(runs, "gh_cache.json") or {}
    return r[0].get("default") or "", {n: _side(r, _names(i)) for n, i in _by_number(gh).items()}

def _game_project(r):
    """#3734 the name of the registry's game project, None when there is none."""
    names = _project_names(r)
    return names[1] if len(names) > 1 else None

def _pr_project(p, by, r):
    """#3734 a PR goes by its own side label (core / game / infra), else by its issue's labels (closing reference, lane/<n>, `Fixes #n`), else the default project."""
    own, n = _names(p), _issue_of(p)
    return _side(r, own if own & SIDE_LABELS or n not in by else _names(by[n]))

def _merged_today_by_project(gh, r, total, now):
    """#3734 the merges of today (Israel day) per project; they add up to `total` (the tile's number): a merge the cache does not list (the runner's own record) counts for the default project."""
    names = _project_names(r)
    if not names or total is None or not isinstance(gh, dict): return None
    t0, by = _midnight(now), _by_number(gh)
    out = {nm: 0 for nm in names}
    for p in gh.get("prs") or []:
        at = _epoch(p["mergedAt"]) if isinstance(p, dict) and isinstance(p.get("mergedAt"), str) else None
        if at and t0 <= at <= now and sum(out.values()) < total: out[_pr_project(p, by, r)] += 1
    out[names[0]] += total - sum(out.values())
    return out

def _owner_q_by_project(ny, gh, r, oq):
    """#3734 the owner's open items (`needs_you_items`, the 'needs you' tile) per project: an item whose window names an issue goes to that issue's project, the rest (no issue, an issue the cache does not know,
    merge cards and steps with no window) to the default project, so they add up to `oq`. None when the total is unknown or there is no registry."""
    names = _project_names(r)
    if not names or ny is None or not isinstance(oq, int) or isinstance(oq, bool): return None
    by, out = _by_number(gh), {nm: 0 for nm in names}
    for i in ny:
        q = i.get("q") if isinstance(i.get("q"), dict) else {}
        n = _window_n(q.get("window") if isinstance(q.get("window"), str) else "")
        own = q.get("project") if q.get("project") in out else None      # #3857 a card of another console project keeps its own project (modcache.qs_of): it is not looked up in the main repo's cache
        out[own or (_side(r, _names(by[n])) if n in by else names[0])] += 1
    return out

LANES = ("core", "pack", "review")   # #3445 the lane labels (FLOW.md "Lanes"); the one place the running rows read them (console_now passes the value on)

def _running(lanes, gh, base, prs_raw, proj=None):
    """#1233 owner round: the cloud lanes as rows {n, title, url, state, pr}: state = 'running', or the word of its open PR (pr_why) once there is one; the link is the issue.
    lanes None (unknown) -> None; no lane process -> []."""
    if lanes is None: return None
    by = _by_number(gh)
    open_pr = {}
    for p in prs_raw or []:
        if str(p.get("state", "")).upper() == "OPEN" and _issue_of(p) is not None: open_pr.setdefault(_issue_of(p), p)
    out = []
    for n in lanes.get("issues") or []:
        p = open_pr.get(n)
        out.append({"n": n, "project": _side(proj, _names(by.get(n))), "title": str(by.get(n, {}).get("title") or ""), "url": _url(by.get(n), base, "issues", n),
                    "state": pr_why(p) if p else "running", "pr": {"n": p.get("number"), "url": _url(p, base, "pull", p.get("number"))} if p else None,
                    "lane": next((x for x in LANES if x in _names(by.get(n))), None)})      # #3445 the lane label of the issue (core / pack / review), None when it has none
    return out

OWN_STATES = ("running", "waiting")      # owner_task.WORKING (a test keeps them equal): a gone, resumed, finished or parked worker is no work going on
OVER_STATES = ("finished", "merged", "closed", "reported")      # #5090: owner_task states read from a merged PR / report; wrong while the worker is still on. #5204: not waiting-owner: a recorded owner step is listed under Needs you, not as work going on

def _own_rows(ow, seen, gh, base, proj=None, still_on=()):
    """#5068, #4105: the owner's own workers that really run (owner_task.json panel_rows) as rows of Working now, marked `own`; one already listed as a lane, or finished, is no second row.
    #5090: a worker of `still_on` that owner_task.py calls finished after an earlier merge is still running."""
    by, out = _by_number(gh), []
    for r in (ow or {}).get("panel_rows") or []:
        n = r.get("issue") if isinstance(r, dict) else None
        if not isinstance(n, int) or n in seen: continue
        state = "running" if n in still_on and r.get("state") in OVER_STATES else r.get("state")
        if state not in OWN_STATES: continue
        i = by.get(n) or {}; pr = re.fullmatch(r"#(\d+)", str(r.get("pr") or ""))
        out.append({"n": n, "project": _side(proj, _names(i)), "title": _own_title(r, i), "url": _url(i, base, "issues", n), "state": state,
                    "pr": {"n": int(pr[1]), "url": _url(None, base, "pull", int(pr[1]))} if pr else None, "lane": None, "own": True})
    return out


def _providers(runs, now):
    """#5061 (minimal, no new tile): one row per ENABLED provider (mode, week %, one state word) and the one move / stuck line, from tools/runner/providers.view (a screen never starts a Codex read).
    An old reading is None = unknown (providers.shown, the console's rule too). None = the provider table cannot be read (the panel shows no provider rows)."""
    try:
        _il(); import providers as P
        c = P.cfg(); v = P.view(c, runs, now)
        return {"rows": v["rows"], "move": v["move"], "stuck": v["stuck"], "roles": _roles(c)}
    except Exception: return None

def _roles(c):
    """#6177: which tool runs each step of the factory (the owner's rows, tools/runner/role_switch.view); None = cannot be read: nothing is shown."""
    try: import role_switch; return role_switch.view(c)
    except Exception: return None

def _by(runs, n):
    """#5061: who runs task n (provider, mode, model, effort): providers.who, the same rule as the console; None = no record: nothing is invented."""
    try:
        _il(); import providers as P; return P.who(n, runs)
    except Exception: return None

def _later(runs, now, waiting=None, by=None, base=None):
    """#3954: the items the owner cannot act on now (owner_todo's last tick: what each waits for, and when); not counted in Needs you. None = unknown (no fresh list).
    `waiting` (the needs-you items that wait, from actionable) only gives a row its link, by key: the data is owner_todo's, the one list."""
    st = _raw(runs, "owner_todo.json") or {}
    at, rows = st.get("later_at"), st.get("later")
    if not isinstance(rows, list) or not isinstance(at, (int, float)) or now - at > LOOP_STALE_S: return None
    urls = {}
    for i, r in zip(waiting or [], _questions(waiting, by, base) or []):
        k = i.get("key") or (i.get("q") or {}).get("key")
        if k: urls[k] = r.get("console") or r.get("url") or ""
    return [{"text": str(r.get("title") or "")[:120], "on": str(r.get("on") or ""), "when": str(r.get("when") or ""), "url": urls.get(r.get("key"), "")} for r in rows if isinstance(r, dict)]

def _held(runs, gh):
    """#5280: one line per task a limit holds (which limit, since when, what happens next). [] = none or unknown."""
    try: _il(); import hold_rules; return hold_rules.board_lines(runs, (gh or {}).get("open") or [])
    except Exception: return []

def _epoch(iso):
    try: return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception: return None

BUSY_STATES = ("running", "draft", "review")      # #5272: a row in one of these words has a worker on it; the others (a PR waiting for checks, a merge, the owner...) only wait

def _where(runs, n):
    try: return (Path(runs) / str(n) / "where").read_text(encoding="utf-8").strip()
    except OSError: return ""

def _waits(runs, r, fixing):
    """#5272: True when the row only waits and uses no worker. A fix or review round (stage-<n>, live fix lock) is a worker again, whatever its PR says."""
    if r.get("own"): return r.get("state") != "running"
    n = r["n"]
    try: stage = (Path(runs) / f"stage-{n}").read_text(encoding="utf-8").strip()
    except OSError: stage = ""
    if stage in ("review", "fix") or n in fixing: return False
    try:
        _il(); import remote
        if remote.waiting_core(n, Path(runs)): return True      # #277: waits for a core slot, nothing runs yet
        if remote.waiting_core(n, Path(runs), "tester_wait"): return False      # #1396: its tester runs now
        if _where(runs, n) == "remote" and remote.waiting_core(n, Path(runs), "post_pass"): return True      # #5260: a cloud run with its PR open holds no lane (#1219, #2329); its reviews and fixes write stage-<n> (a local review does not)
    except Exception: pass
    return r.get("state") not in BUSY_STATES

def _working_count(runs, rows, counted, now, gh, by):
    """#5272: marks every row `waits` and -> the number of lane workers in the list: rows that use a worker, without the owner's own and hand-started runs (they are `extra`).
    With a fresh lane line (`counted` not None, #3960) a row it does not list counts only when it is a cloud worker (.runs/<n>/where): just started, the line not there yet."""
    _il(); import lane_count, no_lane as NL
    fixing = set(lane_count.fix_rounds(runs, now, heads=lane_count.pr_heads((gh or {}).get("prs")), issues=_open_lane_issues(gh)))
    for r in rows: r["waits"] = _waits(runs, r, fixing)
    mine = [r["n"] for r in rows if not r["waits"] and not r.get("own") and not _names(by.get(r["n"])) & set(NL.NO_LANE)]
    cloud = set(lane_count.cloud_nums(runs, mine, fixing))
    return sum(counted is None or n in counted or n in cloud for n in mine)

def pr_why(p):
    """One word for why an open PR waits."""
    labels = {(l.get("name") if isinstance(l, dict) else l) for l in p.get("labels") or []}
    ci = ((p.get("statusCheckRollup") or [{}])[0] or {}).get("state")
    if p.get("isDraft"): return "draft"
    if "blocked" in labels: return "blocked"
    if p.get("mergeable") == "CONFLICTING": return "conflict"
    if ci in ("FAILURE", "ERROR"): return "ci-red"
    if labels & {"owner-merge", "no-automerge"}: return "owner"
    if ci in ("PENDING", "EXPECTED"): return "ci"
    if p.get("autoMergeRequest"): return "merging"
    return "review"

# ---- #1464 API credit panel: lane state, estimated spend, estimated amount left per grant, expiry in Israel time, unused warning.
# Grants come from the LOCAL file ~/.oren/api_credit.json (env OREN_API_CREDIT_FILE; never committed):
#   {"monthly_usd": 20, "next_grant": "2026-12-15", "grants": [{"usd": 20, "expires": "2026-12-31", "from": "2026-12-01", "left_usd": 14.5, "left_at": "2026-12-03T10:00:00Z"}]}
# `expires` / `next_grant` = a date (Israel time: the day it ends / starts) or an ISO time with an offset. `from` is optional (default: 31 days before expiry).
# `left_usd` + `left_at` = the amount the Console showed at that time (set by `python3 board.py credit-set <usd>`); spend after `left_at` is taken off it.
# After `next_grant` passes a new grant of `monthly_usd` starts by itself, one month long; expired leftovers drop to zero (no carry-over).
# The key file is never read here: only whether it exists (stat). Spend is an ESTIMATE from the local ledgers, never the real balance.
CREDIT_FILE_ENV = "OREN_API_CREDIT_FILE"
UNUSED_DAYS = 10         # warn when <= this many days are left and the estimated leftover will not be used at the recent pace

def _il():
    p = str(Path(__file__).resolve().parents[2] / "runner")
    if p not in sys.path: sys.path.insert(0, p)
    import israel_time
    return israel_time

def _home(): return Path(os.environ.get("USERPROFILE") or Path.home()) / ".oren"

def _credit_path():
    p = os.environ.get(CREDIT_FILE_ENV)
    return Path(p) if p else _home() / "api_credit.json"

def _budget_path():
    p = os.environ.get("OREN_CREDIT_BUDGET_FILE")
    return Path(p) if p else _home() / "credit_budget.json"

def _balance(pts, now):
    """#1777: balance left = the snapshot minus the ledger spend since snapshot_time; on or after next_refill it is monthly_credit_usd minus the spend
    since that refill, and next_refill moves one month on. Local file ~/.oren/credit_budget.json only (never in the repo). -> (usd or None, next refill epoch or None)."""
    try: f = json.loads(_budget_path().read_text(encoding="utf-8"))
    except Exception: return None, None
    def num(k):   # #1801: a number, or a numeric string ("30.5"); anything else is unknown
        v = f.get(k) if isinstance(f, dict) else None
        if isinstance(v, str):
            try: v = float(v)
            except ValueError: return None
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    d = f if isinstance(f, dict) else {}
    monthly = num("monthly_credit_usd")
    snap = num("balance_snapshot_usd")
    st = _day_epoch(d.get("snapshot_time"))
    nx = _day_epoch(d.get("next_refill"))
    start, base, n = st, snap, 0
    if nx is not None and monthly is not None:
        while nx <= now and n < 24:
            if st is None or st < nx: start, base = nx, float(monthly)   # #1801: reset only when the snapshot is BEFORE the refill; one taken after it already holds it
            nx = _add_month(nx); n += 1
    if start is None or base is None: return None, nx
    return round(max(0.0, base - sum(u for t, u in pts if t >= start)), 2), nx

def _key_path():
    p = os.environ.get("OREN_API_KEY_FILE")
    return Path(p) if p else _home() / "anthropic_key"

def _day_epoch(v, end_of_day=False):
    """'YYYY-MM-DD' = that Israel calendar day (its start, or its end); an ISO time with an offset = that instant. -> epoch or None."""
    try:
        s = str(v).strip()
        if len(s) == 10:
            u = calendar.timegm(datetime.fromisoformat(s).timetuple()) + (86400 - 60 if end_of_day else 0)
            return u - _il().offset_hours(u) * 3600
        t = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T", 1) if "T" not in s else s.replace("Z", "+00:00"))
        if t.tzinfo: return t.timestamp()
        u = calendar.timegm(t.timetuple()); return u - _il().offset_hours(u) * 3600   # #1801: no offset = Israel local time
    except Exception: return None

def _add_month(t):
    """Epoch one calendar month later, same Israel day-of-month and time (day clamped to 28)."""
    il = _il(); d = il.now_il(t)
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    u = calendar.timegm((y, m, min(d.day, 28), d.hour, d.minute, 0))
    return u - il.offset_hours(u) * 3600

def _roll(f, now):
    """The automatic monthly grants due by `now` (a new one starts on `next_grant`, ends at 23:59 the day before the next start, like a hand-entered one).
    -> ([{usd, from, expires}] as dates, the epoch of the next start or None). Pure: the file dict is not changed."""
    monthly = f.get("monthly_usd") if isinstance(f.get("monthly_usd"), (int, float)) and not isinstance(f.get("monthly_usd"), bool) else None
    nx = _day_epoch(f.get("next_grant")); auto = []; n = 0; il = _il()
    while monthly and nx is not None and nx <= now and n < 24:
        end = _add_month(nx)
        auto.append({"usd": float(monthly), "from": il.fmt(nx)[:10], "expires": il.fmt(end - 60)[:10]}); nx = end; n += 1
    return auto, nx

def _config_table():
    try:
        runner = str(Path(__file__).resolve().parents[2] / "runner")
        if runner not in sys.path: sys.path.append(runner)
        import localcfg   # #1837: the owner's config.local.toml (next to the file) wins, as in the runner
        return localcfg.load_file(os.environ.get("OREN_CREDIT_CONFIG") or localcfg.CONFIG)
    except Exception: return {}

def _json_lines(text):
    out = []
    for line in text.splitlines():
        try:
            e = json.loads(line)
            if isinstance(e, dict): out.append(e)
        except ValueError: pass
    return out

def _jsonl(p):
    try: return _json_lines(Path(p).read_text(encoding="utf-8"))
    except OSError: return []

def _credit_spend(runs):
    """(reviews done, [(epoch, usd)]) from the lane's ledger (#1460) and #1352's call log: local estimates only."""
    led = [e for e in _jsonl(Path(runs) / "credit_review_ledger.jsonl") if isinstance(e.get("ts"), (int, float))]
    pts = [(e["ts"], float(e["cost_usd"])) for e in led if isinstance(e.get("cost_usd"), (int, float))]
    reviews = sum(1 for e in led if e.get("status") == "ok" and not e.get("compare") and not e.get("job"))     # #1870: a job row is spend, not a review
    try: calls = json.loads((Path(runs) / "api_credit.json").read_text(encoding="utf-8")).get("calls") or []
    except Exception: calls = []
    pts += [(c["at"], float(c["usd"])) for c in calls if isinstance(c, dict) and isinstance(c.get("at"), (int, float)) and isinstance(c.get("usd"), (int, float))]
    return reviews, pts

def _lane_state(runs, cfg, grants, now):
    """-> (state, why): not built (no [credit_review] table) | off | key problem | credit used up | on. The key file is only stat-ed, never read."""
    t = (cfg or {}).get("credit_review")
    if not isinstance(t, dict): return "not built", "the review lane (#1460) is not in the runner yet"
    if not (t.get("enabled") and t.get("autoreload_off_confirmed")): return "off", "switched off in config, or auto-reload not confirmed off"
    try: st = json.loads((Path(runs) / "credit_review.json").read_text(encoding="utf-8"))
    except Exception: st = {}
    kx = _day_epoch(t.get("key_expires"), True) if t.get("key_expires") else None
    if not _key_path().is_file() or st.get("key_bad") or (kx is not None and now > kx): return "key problem", "the key file is missing, expired, revoked or invalid"
    if st.get("used_up_at") or (grants and all(g["left"] <= 0 for g in grants)): return "credit used up", "reviews run on the plan until the next grant"
    return "on", ""

def _credit(runs, now, cfg=None):
    """#1464: the API credit block of board.json. grants None = no readable local file (unknown, said in words)."""
    cfg = _config_table() if cfg is None else cfg
    reviews, pts = _credit_spend(runs)
    out = {"lane": "", "why": "", "reviews": reviews, "spent": round(sum(u for _, u in pts), 2), "grants": None, "next_grant": None, "next_in_days": None, "warn": None,
           "cap": None, "spent_of_cap": None, "balance": None}
    # #1772: today's spend and reviews (ok / unread), the last review; no grant file = cap and balance stay None (unknown, said in words)
    t0 = _midnight(now)
    out["today_usd"] = round(sum(u for t, u in pts if t0 <= t <= now), 2)
    led = [e for e in _jsonl(Path(runs) / "credit_review_ledger.jsonl") if isinstance(e.get("ts"), (int, float)) and not e.get("compare") and not e.get("job")]      # #1870: reviews only
    today = [e for e in led if t0 <= e["ts"] <= now]
    out["today_ok"] = sum(1 for e in today if e.get("status") == "ok")
    out["today_unread"] = sum(1 for e in today if e.get("status") != "ok")
    last = max(led, key=lambda e: e["ts"], default=None)
    out["last"] = None if last is None else {"status": str(last.get("status") or ""), "at_local": _hhmm(last["ts"]), "today": last["ts"] >= t0}
    try: f = json.loads(_credit_path().read_text(encoding="utf-8")); f = f if isinstance(f, dict) else None
    except Exception: f = None
    if f is not None:
        il = _il()
        gl = []
        for g in f.get("grants") or []:
            e = _day_epoch(g.get("expires"), True) if isinstance(g, dict) and isinstance(g.get("usd"), (int, float)) else None
            if e is not None: gl.append({"usd": float(g["usd"]), "exp": e, "from": _day_epoch(g.get("from")), "src": g})
        auto, nx = _roll(f, now)                                        # a new cycle starts by itself on the grant date
        for a in auto: gl.append({"usd": a["usd"], "exp": _day_epoch(a["expires"], True), "from": _day_epoch(a["from"]), "src": {}})
        grants = []; live = []
        for g in sorted(gl, key=lambda x: x["exp"]):
            if g["exp"] <= now: continue                                # expired leftovers drop to zero, no carry-over
            g["start"] = g["from"] if g["from"] is not None else g["exp"] - 31 * 86400; live.append(g)
        own = {id(g): 0.0 for g in live}                                # each spend counts once: against the live grant that expires first
        for t, u in pts:
            g = next((g for g in live if g["start"] <= t < g["exp"]), None)
            if g is not None: own[id(g)] += u
        for g in live:
            s = g["src"]; la = _day_epoch(s.get("left_at")) if isinstance(s.get("left_usd"), (int, float)) else None
            if la is not None: left = float(s["left_usd"]) - sum(u for t, u in pts if t >= la)
            else: left = g["usd"] - own[id(g)]
            grants.append({"usd": round(g["usd"], 2), "left": round(max(0.0, left), 2), "expires": il.fmt(g["exp"]), "days_left": max(0, int((g["exp"] - now + 86399) // 86400))})
        out["grants"] = grants
        out["cap"] = round(sum(g["usd"] for g in grants), 2)
        out["spent_of_cap"] = round(out["cap"] - sum(g["left"] for g in grants), 2)
        if nx is not None: out["next_grant"] = il.fmt(nx)[:10]; out["next_in_days"] = max(0, int((nx - now + 86399) // 86400))
        cur = next((g for g in grants if g["left"] > 0), None)
        rate = sum(u for t, u in pts if now - 7 * 86400 <= t <= now) / 7.0
        if cur and cur["days_left"] <= UNUSED_DAYS and cur["left"] > rate * cur["days_left"]:
            out["warn"] = f"בערך ${cur['left']:.0f} (הערכה) מהמענק שמסתיים ב-{cur['expires'][:10]} כנראה יפוגו בלי שימוש בקצב האחרון"
    out["balance"], nxr = _balance(pts, now)   # #1777
    try: sa = _day_epoch(json.loads(_budget_path().read_text(encoding="utf-8")).get("snapshot_time"))   # #1951: how old the hand snapshot is
    except Exception: sa = None
    out["snapshot_age_h"] = None if sa is None else max(0, int((now - sa) // 3600))
    out["next_refill_days"] = None if nxr is None else max(0, int((nxr - now + 86399) // 86400))
    out["spent_24h"] = round(sum(u for t, u in pts if now - 86400 <= t <= now), 2)   # #2226: days until empty at the last 24 h pace; None = no estimate (no balance or no burn)
    out["days_left_at_pace"] = round(out["balance"] / out["spent_24h"], 1) if isinstance(out["balance"], (int, float)) and out["spent_24h"] > 0 else None
    out["lane"], out["why"] = _lane_state(runs, cfg, out["grants"], now)
    out["pace"] = _pace(runs, cfg, now)
    if out["pace"] and isinstance(out["balance"], (int, float)): out["pace"]["account"] = out["balance"]   # #3612: the account balance next to the pace figure, so the panel labels both
    return out


def _pace(runs, cfg, now):
    """#2786: the ONE credit figure of the panel = the runner's own (credit_pace.compute, #1868: the governor and the night report use it), with the pace
    and where it ends. None = not configured / unknown / expired (the hand-kept files below are then shown, as before)."""
    try:
        _il()   # puts tools/runner on the path
        import credit_pace
        i = credit_pace.compute(cfg, runs, now, _il().now_il(now).date())
        if i["status"] not in ("behind", "on pace", "ahead"): return None
        bal, rate, days = i["balance"], i["spent_24h"], i["days_left"]
        out = rate > 0 and rate * days > bal
        cs = credit_pace.settings(cfg)
        note = str(cs["console_note_date"]) if i["from_console"] else None
        # #3612: the figure is the month-limit headroom (not the account balance) when the console note's month spend leaves less than its credit
        by_limit = bool(i["from_console"] and float(cs["console_month_spend_usd"]) > 0 and (float(cs["credit_monthly_usd"]) - float(cs["console_month_spend_usd"]) < float(cs["console_balance_usd"]) or float(cs["console_balance_usd"]) <= 0))
        return {"status": i["status"], "left": round(bal, 2), "per_day": round(rate, 2), "need_per_day": round(i["need_per_day"], 2), "days": days, "ends": str(i["expires"]),
                "unused": None if out else round(bal - rate * days, 2), "runs_out_days": round(bal / rate, 1) if out else None, "console_note": note, "by_limit": by_limit, "account": None}
    except Exception: return None

def credit_set(usd, now=None):
    """The one-line correction: `python3 board.py credit-set <usd>` stores what the Console shows now on the current grant of the local file.
    Automatic monthly grants live only in memory, so when none in the file is live the file is rolled forward first (grants appended, next_grant moved)."""
    now = time.time() if now is None else now; p = _credit_path()
    f = json.loads(p.read_text(encoding="utf-8"))
    def live_of(f): return [g for g in f.get("grants") or [] if isinstance(g, dict) and (_day_epoch(g.get("expires"), True) or 0) > now]
    auto, nx = _roll(f, now)
    if auto:
        f["grants"] = [g for g in f.get("grants") or [] if isinstance(g, dict)] + auto
        f["next_grant"] = _il().fmt(nx)[:10]
    live = live_of(f)
    if not live: raise SystemExit("credit-set: no current grant in " + str(p))
    cur = min(live, key=lambda g: _day_epoch(g.get("expires"), True))   # the Console shows the total balance; it is stored on the grant that expires first
    cur["left_usd"] = float(usd); cur["left_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(f, indent=1), encoding="utf-8"); os.replace(tmp, p)

def _topics(runs, now, projects, moving, base):
    """#1362: the owner-chosen topics (board_topics.py: config + feeds). A broken config or module never stops the writer: None = no topic data."""
    try:
        import board_topics as BT
        return BT.build(runs, now, BT.load_config(), projects, moving, base)
    except Exception: return None

# ---------- #3397: ONE snapshot: the counts, the work breakdown and the six tiles. board.json, the panel and the console all read this build() ----------
LANE_LINE_FRESH_S = 300   # = lane_count.WORKING_MAX_AGE_S: the lane line writes working.json every minute
TILE_KEYS = ("needs_you", "workers", "can_start", "done_today", "health", "week")
PARTS = TS.STATES      # #6596: the nine states of the glossary
HOLD_HE = {**TS.LIMIT_HE, **TS.REFUSED_HE, **TS.PR_HELD_HE}      # #5344: the hold rules of ready_hold.split, in words
ITEMS_MAX, REASONS_MAX = 10, 4

def _lane_line(runs, now):
    """#3397: the lane line's own record (lane_count.tick -> working.json: the working lanes and the can-start list it counted). -> ("ok", record), ("stale", last time or None)
    when it is unknown or older than LANE_LINE_FRESH_S, or ("none", None) when the file does not exist (a test, or a runner that never ran): then the board counts by the same rule itself."""
    r = _raw(runs, "working.json")
    if r is None: return "none", None
    at = r.get("at") if isinstance(r.get("at"), (int, float)) and not isinstance(r.get("at"), bool) else None
    if r.get("unknown") or at is None or now - at > LANE_LINE_FRESH_S: return "stale", at
    return "ok", r

def _last_at(runs, name, key="at", d=None):
    """The time a local source was last written, however old (for 'unknown since <time>'); None when there is no file. `d` = its data when already read (#5696)."""
    d = _raw(runs, name) if d is None else d
    at = (d or {}).get(key)
    if isinstance(at, (int, float)) and not isinstance(at, bool): return at
    try: return (Path(runs) / name).stat().st_mtime
    except OSError: return None

def _blockers(body):
    """Issue numbers in 'Blocked by: #1, #2' lines (the runner's own rule, runner.blockers)."""
    out = []
    for line in (body or "").splitlines():
        if line.lstrip(" \t-*>").lower().startswith("blocked by"): out += BH.refs(line)      # #5067: a reference to another repo (owner/repo#12) is not a local number
    return out

def _batch_of(op):
    """member number -> number of its batch: an open 'Batch:' issue that is ready, in progress or blocked lists its members as #n (parked.batch_holds's rule, #5435)."""
    out = {}
    nums = {i.get("number") for i in op}
    for i in sorted(op, key=lambda i: i.get("number") or 0):
        if str(i.get("title") or "").startswith("Batch:") and (_names(i) & {"ready-for-agent", "in-progress", "blocked"} or nums & set(_blockers(i.get("body")))):
            for m in re.findall(r"#(\d+)", i.get("body") or ""):
                if int(m) != i.get("number") and int(m) not in _blockers(i.get("body")): out[int(m)] = i["number"]
    return out

def _held_cards(runs, now):
    """#5056: the issues whose owner card exists and waits for the ONE daily round (owner_q.json pending, held_until_round, #4597); #5953: only until its round hour, then a card still not posted is a gap again."""
    import owner_auto
    try: pend = json.loads((Path(runs) / "owner_q.json").read_text(encoding="utf-8")).get("pending") or []
    except (OSError, ValueError, AttributeError): return set()
    held = [p for p in pend if isinstance(p, dict) and owner_auto.round_held(p, now)]
    return {_window_n(p.get("window")) for p in held} | {g for p in held for g in p.get("gates") or [] if isinstance(g, int)}

GROUP_HE = (("מחכה לאצווה", "חלק מקבוצת משימות"), ("נדחתה בכוונה", "סומנו לאחר כך"), ("נחמד שיהיה", "נחמד שיהיה"))

def _groups(items, by):
    """#3954: every item of a part in one group (the mockup's words), biggest first: unlike the top reasons, the groups add up to the part."""
    cnt = {}
    for x in items:
        g = next((he for start, he in GROUP_HE if x["why"].startswith(start)), None)
        if g is None and x["why"].startswith("מחכה ל-"):   # waits for an open issue: one that is the owner's own, or any other
            owner = any("ready-for-human" in _names(by[b]) for b in _blockers(by[x["n"]].get("body")) if b in by)
            g = "מחכות לתשובה או לצעד שלך" if owner else "מחכות למשימה אחרת"
        g = g or x["why"]
        cnt[g] = cnt.get(g, 0) + 1
    return [{"why": w, "n": c} for w, c in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))]

def _approver_retrying(runs):
    """#4672: the issues whose silent Opus approver was started again and is not yet alarmed twice (files .runs/<n>/approver_retry_<sha12>, set by the runner)."""
    out = set()
    try:
        for f in Path(runs).glob("*/approver_retry_*"):
            if f.name.startswith("approver_retry_alarmed_") or not f.parent.name.isdigit(): continue
            if not (f.parent / ("approver_retry_alarmed_" + f.name[len("approver_retry_"):])).exists(): out.add(int(f.parent.name))
    except OSError: pass
    return out

def _carded_holder(n, gh, cards, runs):
    """#5191: the task with an open card that n's PR is stacked behind (any number of steps, runner_stack.stack_holders), else None."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import runner_stack
    open_ = {i.get("number") for i in gh.get("open") or [] if isinstance(i, dict)}
    seen, todo = {n}, [n]
    while todo and cards:
        for b in sorted(runner_stack.stack_holders(todo.pop(0), gh.get("prs"), open_, Path(runs))):
            if b in cards: return b
            if b not in seen: seen.add(b); todo.append(b)

def _real_holds(n, open_blk, gh, runs):
    """#5458: the open blockers that hide issue n's missing card: those the runner holds it on. Not one that waits for the owner's merge OK (runner.owner_waiting and
    _unchained: a merge_ok_hold that is not the approver's, on a blocker itself stacked on nothing open), and not one n is stacked on (runner_stack.stack_holders; also a
    record the merge guard released, #5425: the runner's start cover asks the record alone)."""
    if not runs or not open_blk: return []
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import runner_stack
    open_ = {i.get("number") for i in gh.get("open") or [] if isinstance(i, dict) and not BH.never_blocks(i)}
    def read(b, name):
        try: d = json.loads((Path(runs) / str(b) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}
        return d if isinstance(d, dict) else {}
    def waits_owner(b):
        h = read(b, "merge_ok_hold")
        return bool(h.get("pr") and h.get("sha") and not h.get("model")) and not any(int(g) != b and int(g) in open_ for g in read(b, "stacked_on"))
    stacked = runner_stack.stack_holders(n, gh.get("prs"), open_, Path(runs), released=False)
    return [b for b in open_blk if b not in stacked and not waits_owner(b)]

def _stage(n, k, f, idle, why=""):
    """#6728: how far task n (in state k) got: "now" = an agent works on it, "built" = its code is written (merged, or an open PR), whatever its state (owner's rule), else "todo".
    A ready task is to do even after a merge: it was opened again for more work."""
    if k == "working": return "built" if n in idle else "now"
    if why == TS.RUN_OVER and n not in f["merged"]: return "todo"      # #6734: a run that ended with no PR: no code is known to exist
    return "built" if k in ("merging", "verifying") or (k != "can_start" and n in f["open_pr"] | f["merged"]) else "todo"

def _split(stage, yours, by, game):
    """#6728: the open tasks in three numbers that add up to all of them: to do (by state with its reasons; `game` = how many of them are the game project's), an agent on it now, built. stage = {n: (_stage, state, item)} from _work;
    yours = part_of after yours_now: a task of the owner's that asks nothing now is set aside. A built row that only waits for its check is merging."""
    todo, built = {}, {}
    for n, (s, k, x) in stage.items():
        if k == "waits_for_you" and yours.get(n) == "parked": k, x = "parked", {**x, "why": "שלך, אבל אין כרגע מה לעשות"}
        if s == "todo" and k == "merging": k, x = "unsorted", {**x, "why": "הריצה נגמרה בלי בקשת מיזוג"}
        if s == "todo": todo.setdefault(k, []).append(x)
        elif s == "built": k = "merging" if k == "working" else k; built[k] = built.get(k, 0) + 1
    return {"todo": {k: {"n": len(v), "why": _groups(v, by)[:REASONS_MAX]} for k, v in todo.items()}, "game": sum(s == "todo" and bool(game) and x["project"] == game for s, _, x in stage.values()), "now": sum(s == "now" for s, _, _ in stage.values()), "built": built}

def _work(gh, working, ready, held, proj=None, cards=None, running=None, runs=None, now=None, record=()):
    """#3397: the ONE work breakdown. Every open issue is in exactly one of the nine states of GLOSSARY.md (#6596, task_state.py, the console and the topics table read the same function),
    so they sum to the open count. Each part: n, its top reasons with counts, and the first items.
    #3727: an issue is in "waits for you" only when it has an open card (a question or a merge card: `cards` = the issue numbers the console lists, None = unknown: the old rule stands);
    without one it shows the real reason and its number goes to `no_card`.
    None when the open list is not complete (unknown, never a partial sum). -> (breakdown, part_of): part_of maps EVERY open issue to its part, built before the
    ITEMS_MAX cut (the fix-issue state must not be unknown because its part has more than ITEMS_MAX items).
    #3885: a running issue that is not in the cached open list (the cache is older than the lane line) is still working: `running` (the board's running rows) gives it a working item
    under the project its row says, so "all" equals the sum of the projects; it is not in part_of (it is not an open issue of the cache)."""
    if not gh or not isinstance(gh.get("open"), list) or not gh.get("open_complete"): return None, {}
    op = [i for i in gh["open"] if isinstance(i, dict) and isinstance(i.get("number"), int) and NL.is_task(i)]      # #5344
    by = {i["number"]: i for i in gh["open"] if isinstance(i, dict) and isinstance(i.get("number"), int)}; batch = _batch_of(op); held = held or {}; rv = BH.review(op)
    parts = {k: [] for k in PARTS}; no_card = []
    title = lambda n: str(by[n].get("title") or "")[:70]
    idle = {r["n"] for r in running or [] if isinstance(r, dict) and r.get("waits")}; at_work = lambda n: "מחכה, בלי עובד" if n in idle else "סוכן עובד עליה"      # #5260: a row that only waits has no agent on it (#5272)
    waits_on = lambda bs: "מחכה ל-" + " ול-".join(f"#{b} {title(b)}" for b in bs[:2])
    # the lane line's ready rule first: a ready batch member still counts as can start (the one number)
    f = TS.facts(list(by.values()), gh.get("prs"), now=now, working=set(working), cards=cards, held=held, ready=ready, batch={m: b for m, b in batch.items() if m not in (ready or ())}, record=record)
    for i in sorted(op, key=lambda i: i["number"]):
        n, L = i["number"], _names(i)
        rung = PL.rung_of(L, raised=1 if ready is not None and n in ready else None)      # #5720
        k, why = TS.of(i, f)
        if k == "working": why = at_work(n)
        elif k != "waits_for_you" and cards is not None and n not in cards:      # #3727: said to wait for the owner, but nothing asks him
            if "ready-for-human" in L:
                no_card.append(n)
                if k in ("unsorted", "merging"): why = "מסומנת כמחכה לך, אבל אין שאלה פתוחה"
            elif n in set(held.get("owner") or []):
                if runs and (b := _carded_holder(n, gh, cards, runs)): why = f"ה-PR שלה מחכה לאישור המיזוג של #{b}, הכרטיס שם"      # #5191: covered by that card
                elif holds := _real_holds(n, TS.blockers(i, f), gh, runs): why = waits_on(holds)      # #5458: nothing to ask the owner yet
                else:
                    no_card.append(n); why = "מחכה לאישור שלך, אבל אין עדיין כרטיס (ה-PR בביקורת או שעוד אין PR)"
        parts[k].append({"n": n, "title": title(n), "why": why, "p": _plabel(i), "rung": PL.rung_name(L, rung, hebrew=True), "project": _side(proj, L)})   # #3734 the project of the task (the same rule as the running rows)
    names = _project_names(proj)
    out, part_of = {}, {x["n"]: k for k, items in parts.items() for x in items}
    extra = [r for r in running or [] if isinstance(r, dict) and isinstance(r.get("n"), int) and r["n"] in working and r["n"] not in by]
    parts["working"] += [{"n": r["n"], "title": str(r.get("title") or "")[:70], "why": at_work(r["n"]), "p": None, "project": r.get("project")} for r in sorted(extra, key=lambda r: r["n"])]
    for k, items in parts.items():
        cnt = {}
        for x in items: cnt[x["why"]] = cnt.get(x["why"], 0) + 1
        out[k] = {"n": len(items), "reasons": [{"why": w, "n": c} for w, c in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))[:REASONS_MAX]], "items": items[:ITEMS_MAX], **({"groups": _groups(items, by)} if k in ("blocked", "parked") else {}),
                  "by_project": {nm: sum(1 for x in items if x["project"] == nm) for nm in names}}   # #3734 counted before the cut: the projects add up to `n`
    all_held = {n for v in held.values() for n in v or []}
    held_n = sum(1 for x in parts["can_start"] if x["n"] in all_held)
    tops = sorted(((c, w) for c, w in ((len(parts["blocked"]), "חסומות"), (len(parts["stuck"]), "תקועות"), (held_n, "מעוכבות לפני ההתחלה"), (len(parts["waits_for_you"]), "מחכות לך")) if c), reverse=True)[:3]
    return {"total": len(op) + len(extra), "parts": out, "no_card": no_card, "stops": [f"{c} {w}" for c, w in tops], "stage": {x["n"]: (_stage(x["n"], k, f, idle, x["why"]), k, x) for k, items in parts.items() for x in items}, "blocked": len(rv["blocked"]), "free": rv["free"]}, part_of      # #5067: why the rest cannot start, the top 3; #5068: the blocked count and the free count come from blocker_hygiene.review, the alarm's own source

def _tree(runs, now):
    """#5068 h: the task tree's two numbers from .runs/tree_state.json (tree_check.tick writes it every watchdog pass; board_check reads the same file): every open issue is in the tree or OUT of it by a fault. None = unknown
    (no file, older than the freshness, the open list not complete)."""
    d = _src(runs, "tree_state.json", now, "at")
    if not d or d.get("unknown") or not isinstance(d.get("total"), int) or not isinstance(d.get("outside"), int): return None
    return {"total": d["total"], "outside": d["outside"]}

IDLE_HE = (("core limit", "מגבלת משימות הליבה הושגה"), ("start failed", "ההתחלה נכשלה"), ("no ready", "אין משימה מוכנה"), ("budget", "תקציב השבוע לא מספיק"), ("stop", "המווסת עצר עבודה חדשה"), ("paused", "ההפעלה מושהית"))

def _idle_he(cause):
    """#3728: the runner pass's idle cause is English text; the owner sees a short Hebrew phrase (a known cause by its key words, else a neutral line), never the English."""
    c = str(cause or "").lower()
    return next((he for key, he in IDLE_HE if key in c), "הריצה האחרונה לא התחילה עבודה")

def _why_no_worker(runs, now, plan, counts, work):
    """#3397: the ONE call site of 'why no more workers'. #3728: names a reason from the lane state and the runner pass whenever one exists; 'unknown' only when every source is unknown."""
    w, a, cs = counts.get("working"), counts.get("allowed"), counts.get("can_start")
    if w is not None and a is not None and w >= a: return "אין עוד: כל המקומות לעובדים תפוסים."
    if cs == 0: return "אין עוד: אין משימה מוכנה להתחלה."
    p = _pass(runs)
    if p and now - p["at"] <= LOOP_STALE_S and p["idle_cause"]: return f"אין עוד: {_idle_he(p['idle_cause'])}."
    if w is not None and a is not None and cs:
        since = f" (נכון ל־{_when(p['at'], now)})" if p else ""      # #5260: the time of the last runner pass, not since when a worker is missing
        return f"אין עוד: יש מקום לעובד והריצה לא התחילה עבודה{since}."
    if p and p["idle_cause"]: return f"אין עוד: {_idle_he(p['idle_cause'])} (נכון ל־{_when(p['at'], now)})."
    return "למה אין עוד: הסיבה עדיין לא ידועה."

RULE_HE = (("budget zero", "תקציב השבוע לא מספיק: אין עובדים חדשים עד החזרה האוטומטית"), ("ci gate", "שער ה־CI: המצב הרע הוריד מקומות לעובדים"), ("behind", "מאחורי הקצב, נוספו מקומות לעובדים"), ("pace", "בלם הקצב היומי"), ("use it or lose it", "ניצול התקציב שנשאר"),
           ("owner override", "הגדרה ידנית של הבעלים"), ("governor rule", "כלל זמני של המווסת"), ("night floor", "לילה, מעל תקציב השבוע"), ("floor", "מינימום לעבודה מוכנה"),
           ("stop", "המווסת עצר עבודה חדשה"), ("efficiency", "עצירת יעילות"), ("ready/5h cap", "תקרת 5 השעות"), ("week pace", "לפי תקציב השבוע"),
           ("auto lanes", "מספר המקומות האוטומטי לעובדים"), ("measured cost", "לפי העלות שנמדדה"))

def _rule_he(rule):
    """#3397: the governor's rule (English, governor.json) -> a short Hebrew phrase for the workers tile; never the English line itself.
    Only the step name counts: the text before the first ':' (a core rule has none, so it is the whole rule). The text after it carries earlier steps' words."""
    r = str(rule or "").split(":", 1)[0].strip().lower()
    if not r: return "סיבת המווסת לא רשומה"
    return next((he for key, he in RULE_HE if r.startswith(key)), "כלל של המתזמן")

def _age_text(s):
    s = max(0, int(s))
    return f"{round(s / 60)} דקות" if s < 5400 else f"{round(s / 3600)} שעות" if s < 172800 else f"{round(s / 86400)} ימים"   # #3726: a step can wait for weeks

def _unknown(key, label, last):
    why = f"לא ידוע מאז {_hhmm(last)}: אין נתון עדכני מ{label}" if last else f"לא ידוע: עוד אין נתון מ{label}"
    return {"key": key, "value": None, "why": why, "at": None if last is None else int(last), "at_local": None if last is None else _hhmm(last), "unknown": True}

def _known(key, value, why, at):
    return {"key": key, "value": value, "why": why, "at": int(at), "at_local": _hhmm(at), "unknown": False}

DEPLOY_RUN_ID = re.compile(r"/actions/runs/(\d+)")
NOT_A_DEPLOY = ("cancelled", "skipped", "startup_failure", "neutral", "stale", "action_required")   # #3725: a deploy.yml run that ended like this did not deploy anything

def _deploys(gh):
    """#3725: the deploys that really ran, from the watchdog's GitHub cache (gh_cache.json, no new gh call): the `deploy` commit status of the newest main commits (its time =
    when the deploy job posted its result) -> [{ts, ok, sha}]. A run still going (PENDING) is no result yet; a status whose deploy.yml run was cancelled (a cancelled job still posts a
    failed status) is not a deploy, so an older success stays the last one. No cache = [] (unknown): the local stats.jsonl is never read (it stopped at the last PC deploy)."""
    out = []
    concl = {r.get("id"): str(r.get("conclusion") or "").lower() for rs in ((gh or {}).get("deploy_runs") or {}).values() for r in rs or [] if isinstance(r, dict)}
    for commits in ((gh or {}).get("deploys") or {}).values():
        for c in commits or []:
            x = ((c or {}).get("ctx") or {}).get("deploy")
            st = str((x or {}).get("state") or "").upper()
            ts = _epoch(str((x or {}).get("at") or ""))
            m = DEPLOY_RUN_ID.search(str((x or {}).get("url") or ""))
            if st not in ("SUCCESS", "FAILURE", "ERROR") or ts is None or str(c.get("oid") or "") == "": continue
            if st != "SUCCESS" and m and concl.get(int(m[1])) in NOT_A_DEPLOY: continue   # only a FAILED status of a cancelled run is no deploy; a success is a deploy whatever the run list says
            out.append({"ts": ts, "ok": st == "SUCCESS", "sha": str(c["oid"])[:7]})
    return out

def _when(t, now):
    """#3725: HH:MM for a time today, 'DD.MM HH:MM' for any earlier day: an old time never shows only HH:MM."""
    a, b = time.localtime(t), time.localtime(now)
    return _hhmm(t) if a[:3] == b[:3] else time.strftime("%d.%m ", a) + _hhmm(t)

def _fix_issue(gh, run, part_of):
    """The open issue that fixes a red main CI: its title names the failed check, or says main CI is red. -> 'fix issue #n (<its state>)' or 'no fix issue open'."""
    if not gh or not gh.get("open_complete"): return "לא ידוע אם יש משימת תיקון פתוחה"
    state = TS.NAMES
    for i in sorted((i for i in gh["open"] if isinstance(i, dict) and isinstance(i.get("number"), int)), key=lambda i: i["number"]):
        t = str(i.get("title") or "")
        if (run and run.lower() in t.lower()) or re.search(r"main\s+ci|ci\s+is\s+red|ci\s+red", t, re.I):
            return f"משימת תיקון #{i['number']} ({state.get(part_of.get(i['number']), 'מצב לא ידוע')})"
    return "אין משימת תיקון פתוחה"

HEALTH_KEYS = ("main_tests", "deploy", "this_pc", "game_site", "usage", "no_worker")
HEALTH_SHOWN = HEALTH_KEYS[:5]   # the rows the owner sees listed (#3404); the sixth, no worker while work waits, shows as the strip's red mark
HEALTH_PROJECT = {"game_site": "game"}   # #3734 the health rows that belong to one project (by kind); the others are the whole system's
HEALTH_LABEL = {"main_tests": "בדיקות הענף הראשי", "deploy": "הפריסה האחרונה", "this_pc": "המחשב הזה", "game_site": "אתר המשחק", "usage": "קריאת השימוש", "no_worker": "עובד כשיש עבודה"}
LIVE_STALE_S = 1800      # the live check runs at most every 10 min: older than this is a fault (#3956)
LIVE_WAIT_S = 1200       # #3956: a new deploy is checked on the watchdog's next pass; still not checked after this long is a fault
USAGE_READ_MAX_MIN = 30  # the panel's last read of the usage numbers older than this = failing (the file itself is fresh)

# #6734: the factory's own health check (.runs/health/card.json, health_act.build_card): its red metrics in the owner's words
CHECK_HE = {"F1": "משימה מוכנה מחכה הרבה זמן", "F2": "הרבה זמן עד שהקוד נכתב", "F3": "הרבה זמן מסיום הקוד עד המיזוג", "F4": "הרבה זמן ממשימה עד מיזוג", "F5": "משימה חסומה הרבה זמן", "F6": "הרבה תיקונים אחרי ביקורת",
    "F7": "הבדיקות ארוכות", "F8": "עובד אחד איטי", "T1": "מעט מיזוגים", "T2": "נפתחות יותר משימות משנסגרות", "T3": "רשימת המשימות גדלה", "Q2": "הרבה בדיקות נכשלות", "Q3": "הענף הראשי שבור", "Q4": "שינויים שבוטלו השבוע",
    "Q5": "משימות שנסגרו ונפתחו שוב השבוע", "Q6": "בדיקות שעוברות רק בניסיון שני", "Q7": "בדיקת הניסיון של המפעל נכשלת", "Q8": "ההעלאה לאוויר נכשלה", "O1": "שאלה שמחכה לך הרבה זמן", "O2": "הרבה זמן עד תשובה ממך", "G1": "אתר המשחק לא עונה",
    "G2": "שינוי במשחק שעוד לא עלה", "G3": "חסרות הקלטות במשחק", "C1": "עובדים פנויים ויש עבודה", "C2": "הרבה זמן בלי עבודה היום", "C3": "נעילה תפוסה הרבה זמן", "C4": "מכסת הקריאות כמעט נגמרה", "C5": "התראה פעילה על השימוש", "C6": "שימוש גבוה לכל מיזוג",
    "S1": "עובד ששותק", "S2": "בקשת מיזוג פתוחה הרבה זמן", "S3": "בקשת מיזוג עם התנגשות", "S4": "משימה חסומה שלא מטופלת", "I1": "המשגיח לא פועם", "I2": "אין סבב הפעלה", "I3": "תפקיד ניהול לא פעיל", "I4": "המחשב עמוס", "I5": "בדיקת הבריאות לא רצה"}
CHECK_ROW = {"Q3": "main_tests", "Q8": "deploy", "G1": "game_site", "I1": "this_pc"}      # the same fault as a fixed row: counted once

def _health_check(runs, now, rows):
    """#6734: -> {"reds": [{id, name, state}]}: the red metrics of the factory's health check that no failing fixed row already says. None = not read, or older than its own limit: never "all fine"."""
    card = _src(runs, "health/card.json", now, "at", 1800)
    if card is None or not isinstance(card.get("reds"), list): return None
    said = {r["key"] for r in rows if r["state"] == "failing"}
    return {"reds": [{"id": x["id"], "name": CHECK_HE.get(x["id"], "בדיקה בלי שם בעברית"), "state": str(x.get("state") or ""), **({"task": x["task"]} if "task" in x else {})} for x in card["reds"] if isinstance(x, dict) and isinstance(x.get("id"), str) and CHECK_ROW.get(x["id"]) not in said]}

FOR_OWNER, FOR_AGENTS = "בשבילך: ", "לא בשבילך: "      # #5068: a health row that is not ok starts with whom it is for
HEALTH_FOR_OWNER = ("this_pc",)      # only he can switch his PC on; everything else the agents repair

def _num_of(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def _health(runs, now, c, prev=None):
    """#3401: Owner-facing health = a FIXED short list computed at every snapshot (never the alarms): main tests, last deploy, this PC alive, game site, usage reading, and
    'no worker while work can start' (from the same counts and the same reason as the workers tile). Each row: key, label, state (ok | failing | unknown), text (ONE plain Hebrew
    sentence), since = when the condition BEGAN. A source older than its limit is unknown, never red or green. A condition that ended is simply ok again at the next snapshot.
    since: the source's own begin time when it has one (the failing commit, the deploy, the first live-check problem), else kept from the previous snapshot's row while the state
    is the same (`prev` = the last board's health rows), else now. Rows come from the one snapshot, so two rows never contradict each other (the no-worker row reads the same counts
    as the workers tile: it is failing only at 0 working, never together with 'over the cap')."""
    prev = {r.get("key"): r for r in prev or [] if isinstance(r, dict)}
    cn = c["counts"]
    rows = {}
    def put(key, state, text, begin=None):
        p = prev.get(key) or {}
        kept = p["since"] if p.get("state") == state and _num_of(p.get("since")) is not None and p["since"] <= now else None   # the same condition went on since the previous snapshot
        if state != "ok" and key != "no_worker": text = (FOR_OWNER if key in HEALTH_FOR_OWNER else FOR_AGENTS) + text
        since = now if begin is None and kept is None else min(x for x in (begin, kept) if x is not None)   # the OLDEST start wins: a newer failing commit or deploy never moves "since" forward
        rows[key] = {"key": key, "label": HEALTH_LABEL[key], "state": state, "text": text, "since": int(since), "since_local": _when(since, now)}   # #3725: a condition that began on an earlier day shows its date
    # main tests
    ci, st = c["ci"], c["ci_state"]
    if ci is None or st is None: put("main_tests", "unknown", "אין נתון עדכני מהבדיקות של הענף הראשי")
    elif st == "fail":
        run = ci.get("run") or "בדיקה"
        begin = _epoch(str(ci.get("committedDate") or "")) or _num_of(ci.get("at"))
        put("main_tests", "failing", f"הבדיקה {run} נכשלה בענף הראשי" + ("" if begin is None else f" מאז {_hhmm(begin)}") + f"; {_fix_issue(c['gh'], ci.get('run'), c.get('part_of') or {})}", begin)
    else: put("main_tests", "ok", "הבדיקות של הענף הראשי עוברות" if st == "pass" else "הבדיקות של הענף הראשי רצות עכשיו")
    # last deploy
    dep = c["dep"]
    if dep is None: put("deploy", "unknown", "אין נתון על פריסה מ-GitHub")
    elif dep.get("ok") is False: put("deploy", "failing", f"הפריסה האחרונה ב-{_when(dep['ts'], now)} ({dep['sha']}) נכשלה", dep["ts"])
    else: put("deploy", "ok", f"הפריסה האחרונה ב-{_when(dep['ts'], now)} ({dep['sha']}) הצליחה", dep["ts"])
    # this PC alive: the watchdog beat
    try: beat = int((Path(runs) / "watchdog.beat").read_text(encoding="utf-8").strip())
    except (OSError, ValueError): beat = None
    if beat is None or now - beat > LOOP_STALE_S: put("this_pc", "unknown", "אין דופק עדכני מהמשגיח של המחשב הזה")
    else: put("this_pc", "ok", "המחשב הזה פעיל, המשגיח דופק")
    # game site: the live check (live_check.json: `checked` = last check, `read` = the live page was fetched, `told` = problems found, by first time)
    lc = _raw(runs, "live_check.json"); chk = _num_of((lc or {}).get("checked"))
    if lc is None or chk is None: put("game_site", "unknown", "אין בדיקת אתר עדיין")      # the check never ran: no evidence either way
    elif now - chk > LIVE_STALE_S: put("game_site", "failing", f"בדיקת האתר לא רצה מאז {_hhmm(chk)}; המשגיח של המחשב הזה אחראי להריץ אותה ומנהל המשמרת בודק", chk)
    elif lc.get("read") is False: put("game_site", "failing", f"אתר המשחק לא נקרא בבדיקה האחרונה ({_hhmm(chk)}); המשגיח ינסה שוב ומנהל המשמרת בודק", chk)      # the live page could not be fetched
    else:
        told = [t for t in (lc.get("told") or {}).values() if _num_of(t) is not None] if isinstance(lc.get("told"), dict) else []
        seen = str((lc.get("ok") or {}).get("sha") or "") if isinstance(lc.get("ok"), dict) else ""   # #3725: the commit the live check compared the site with
        good = c.get("dep_ok")                                                                        # the newest deploy that succeeded: the one that should be live
        if told: put("game_site", "failing", "האתר באוויר לא תואם לפריסה האחרונה", min(told))
        elif seen and good and good["sha"] != seen:                                                    # the check is still behind the newest deploy (#3956)
            if now - good["ts"] <= LIVE_WAIT_S: put("game_site", "ok", f"הפריסה החדשה {good['sha']} עוד לא נבדקה באתר; הבדיקה האחרונה ({seen}) הייתה תקינה והבאה תרוץ בסבב הבא של המשגיח")
            else: put("game_site", "failing", f"הפריסה {good['sha']} עוד לא נבדקה באתר (הבדיקה האחרונה השוותה את {seen}); המשגיח של המחשב הזה אחראי ומנהל המשמרת בודק", good["ts"])
        elif seen: put("game_site", "ok", f"האתר באוויר תואם לפריסה {seen}")
        else: put("game_site", "ok", "האתר באוויר תואם לפריסה האחרונה")
        rows["game_site"]["checked_local"] = _when(chk, now)   # #3954: the panel says when the site was last checked
    # usage reading
    u = c["usage"]
    if u is None: put("usage", "unknown", "אין קריאת שימוש עדכנית")
    elif _num_of(u.get("read_age_min")) is not None and u["read_age_min"] > USAGE_READ_MAX_MIN:
        ra = now - u["read_age_min"] * 60
        put("usage", "failing", f"מספרי השימוש נקראו לאחרונה לפני {_age_text(u['read_age_min'] * 60)}", ra)
    else: put("usage", "ok", "מספרי השימוש מתעדכנים")
    # no worker while work can start (the workers tile's counts and reason)
    if cn["working"] is None or cn["allowed"] is None or cn["can_start"] is None: put("no_worker", "unknown", "אין נתון עדכני על העובדים או על העבודה המוכנה")
    elif cn["working"] == 0 and cn["can_start"] > 0 and cn["allowed"] > 0:
        put("no_worker", "failing", f"אף עובד לא רץ וגם {cn['can_start']} משימות מוכנות. {c['why_no']}")
    else: put("no_worker", "ok", "יש עובדים, או שאין עבודה שיכולה להתחיל")
    for k, r in rows.items(): r["project"] = HEALTH_PROJECT.get(k) and _game_project(c.get("reg"))   # #3734 a row says its project where it applies (the game site is the game's), else none
    return [rows[k] for k in HEALTH_KEYS]

def _tiles(runs, now, c):
    """#3397: the six tiles, same order and meaning on the panel and the console. Each is value + why (one plain sentence) + source time (`at`).
    A missing or old source gives value None and 'unknown since <time>', never a number. `c` = the facts build() already read."""
    out = []
    part_of = c.get("part_of") or {}
    # 1 needs you
    d = (c["insp"].get("data") or c["insp"]) if c["insp"] is not None else None
    items, held = actionable(needs_you_items(d, now) if d else None, c.get("waiting") or {})
    if items is None: out.append(_unknown("needs_you", "קובץ המפקח", _last_at(runs, "inspector_mod.json")))
    else:
        n = lambda k: sum(i["kind"] == k for i in items)
        at0 = next((i["at"] for i in items if i["at"] is not None), None)     # the list is oldest first
        old = sum(i["old"] for i in items)
        why = "שום דבר לא מחכה לך" if not items else f"{len(items)} פתוחים: {n('merge')} אישורי מיזוג, {n('question')} שאלות, {n('todo')} צעדים" + (f" ({old} ישנים)" if old else "") + \
              (f"; הוותיק מחכה {_age_text(now - at0)}" if at0 else "; לא ידוע כמה זמן הוותיק מחכה")
        if held: why += f"; ועוד {len(held)} מחכים למשהו אחר (לא נספרים)"
        out.append(_known("needs_you", len(items), why, c["insp"]["at"]))
    # 2 workers
    cn = c["counts"]
    if cn["working"] is None or cn["allowed"] is None:
        out.append(_unknown("workers", "קובץ מגבלת העובדים" if cn["allowed"] is None else "שורת המקומות לעובדים", _last_at(runs, "governor.json") if cn["allowed"] is None else c["at_working"]))
    else:
        reason = _rule_he((c["plan"] or {}).get("rule")) if c["plan"] else "אין שורת מווסת"
        zu = (c["plan"] or {}).get("zero_until")
        if zu: reason += f", חזרה צפויה {_il().now_il(zu):%d.%m %H:%M}"      # #3501: the budget 0 says until when
        ex = cn.get("extra") or 0; more = f" ועוד {ex} מחוץ למקומות לעובדים" if ex else ""      # #5068: the two numbers add up to the rows of the work screen
        out.append(_known("workers", f"{'≈' if c.get('est_note') else ''}{cn['working']} מתוך {cn['allowed']}{more}",   # #3648: an estimated count carries ≈ on the tile itself, a verified one has none
                           f"{cn['working']} עובדים{c.get('est_note', '')}{more}, {cn['allowed']} מותרים, נקבע ב־{_when(c['at_gov'], now)} ({reason}). {c['why_no']}", c["at_working"]))      # #5068: the age is the age of the COUNT; the allowed number is a decision and says when it was made
    # 3 can start
    if cn["can_start"] is None: out.append(_unknown("can_start", "שורת המקומות לעובדים או קובץ התור", c["at_ready_last"]))
    else:
        p = (c["work"] or {}).get("parts")
        out.append(_known("can_start", cn["can_start"], f"{cn['can_start']} מוכנות עכשיו; " + (f"{p['blocked']['n']} חסומות, {p['waits_for_you']['n']} מחכות לך. מה עוצר: {', '.join(c['work'].get('stops') or []) or 'כלום'}. {c['work'].get('free')} לא חסומות מתוך {c['work']['total']}. " + (f"עץ המשימות: {c['work']['tree']['total']}, {c['work']['tree']['outside']} מחוץ לעץ" if c['work'].get('tree') else "עץ המשימות: לא ידוע") if p else "ספירת החסומות והממתינות לא ידועה"), c["at_ready"]))
    # 4 done today
    mt = (c["today"] or {}).get("merged")
    if mt is None: out.append(_unknown("done_today", "קריאת GitHub", c["gh_last"]))
    else:
        last = None if (c["merged"] or {}).get("last_age_s") is None else now - c["merged"]["last_age_s"]
        dep = c["dep"]
        live = "לא ידוע אם זה באוויר" if dep is None else f"באוויר מאז הפריסה ב-{_when(dep['ts'], now)}" if dep.get("ok") is not False and (last is None or dep["ts"] >= last) else \
               f"הפריסה האחרונה ב-{_when(dep['ts'], now)} נכשלה" if dep.get("ok") is False else f"עדיין לא באוויר (הפריסה האחרונה ב-{_when(dep['ts'], now)} ישנה מהמיזוג האחרון)"
        out.append(_known("done_today", mt[0], ("" if mt[1] is None else f"אתמול {mt[1]}; ") + "מיזוג אחרון " + (_hhmm(last) if last is not None else "לא רשום") + f"; {live}", c["gh_at"]))
    # 5 health (#3401: the fixed list of six rows, never the alarms)
    rows = [r for r in c["health"] if r["key"] in HEALTH_SHOWN]   # #3404: the tile counts the five rows the panel and the console list; no_worker is the strip's red mark
    bad = [r for r in rows if r["state"] == "failing"]; unk = [r for r in rows if r["state"] == "unknown"]
    at_h = c["health_at"]
    check = c["health_check"]; reds = (check or {}).get("reds") or []      # #6734: the number is every red check, the fixed rows and the factory's own
    if not bad and not reds and (unk or check is None): out.append(_unknown("health", "מקורות הבריאות: " + ", ".join([r["label"] for r in unk[:3]] + ["בדיקות המפעל"] * (check is None)), None if c["health_at"] is None else c["health_at"]))
    else:
        why = "; ".join([f"{r['label']}: {r['text']}" for r in bad] + [x["name"] for x in reds]) + (f"; {len(unk)} לא ידועים" if unk else "") if bad or reds else "כל הבדיקות תקינות"
        out.append(_known("health", len(bad) + len(reds) or "תקין", why, at_h))
    # 6 week
    u = c["usage"]
    if u is None or not isinstance(u.get("week"), (int, float)): out.append(_unknown("week", "קובץ השימוש", _last_at(runs, "usage.json")))
    else:
        pr = (c["plan"] or {}).get("projected")
        why = "הקצב לא ידוע" if pr is None else f"בקצב (צפי {pr}% באיפוס)" if pr <= 100 else f"מעל הקצב (צפי {pr}% באיפוס)"
        ra_min = u.get("read_age_min")
        if ra_min is not None: why += f"; הקריאה בת {_age_text(ra_min * 60)}"      # #3728: the tile says how old the reading is
        out.append(_known("week", round(u["week"]), why, c["at_usage"]))
    return [_fresh_or_unknown(t, now) for t in out]

TILE_FRESH_S = 900       # #3546: while the factory is on, no tile number is older than 15 min: an older source says "unknown since <time>", never the old value as current
TILE_SOURCE_HE = {"needs_you": "קובץ המפקח", "workers": "שורת המקומות לעובדים", "can_start": "שורת המקומות לעובדים", "done_today": "קריאת GitHub", "health": "מקורות הבריאות", "week": "קריאת השימוש"}

def _tile_limit(key): return USAGE_READ_MAX_MIN * 60 if key == "week" else TILE_FRESH_S

def _fresh_or_unknown(t, now):
    """#3602 (owner 12 Dec, over #3546): a source older than its limit keeps its LAST value on the tile, marked `stale` (the view shows the value with its age); 'no data' only when there never was a value."""
    if t["unknown"] or t.get("at") is None or now - t["at"] <= _tile_limit(t["key"]): return t   # #3728: the week tile uses the usage reading's own limit
    return {**t, "stale": True}

def _last_of(t):
    """#3602: the last value a tile had: a known tile's own value (stale or not), or the `last` an unknown tile carries. None = there never was one."""
    if not isinstance(t, dict): return None
    if not t.get("unknown") and t.get("value") is not None and isinstance(t.get("at"), (int, float)): return {k: t.get(k) for k in ("value", "why", "at", "at_local")}
    l = t.get("last")
    return l if isinstance(l, dict) and l.get("value") is not None and isinstance(l.get("at"), (int, float)) else None

def carry_last(tiles, prev):
    """#3602: an unknown tile (its source is gone or too old) gets `last` = the last value the PREVIOUS board.json had for it, so the view can show it with its age."""
    pb = {x.get("key"): x for x in prev or [] if isinstance(x, dict)}
    for t in tiles:
        l = _last_of(pb.get(t["key"])) if t.get("unknown") else None
        if l: t["last"] = l
    return tiles

def stale_tiles(b, now):
    """#3602: [(key, age_s)] of the tiles whose source is older than its limit (TILE_FRESH_S): a stale value, or an unknown tile (age since its source was last written; no time = skipped).
    The watchdog raises ONE alarm per change of this list; the tile itself keeps the last value and its age."""
    out = []
    for t in (b or {}).get("tiles") or []:
        if not isinstance(t, dict): continue
        at = t.get("at") if isinstance(t.get("at"), (int, float)) else (t.get("last") or {}).get("at")
        if (t.get("stale") or t.get("unknown")) and isinstance(at, (int, float)) and now - at > _tile_limit(t.get("key")): out.append((t.get("key"), int(now - at)))
    return out

DONE_FILE = "area_done.json"   # #3957: beside board.json: the closed issues of the last 8 days (the gh cache reaches only a few days back)

def _areas(runs, gh, part_of, now, prev, todo=()):
    """#3957: the per-tag rows (mission.py holds the list and the counting). -> (rows block, the ledger to save); (None, None) = unknown: no complete open list."""
    if not gh or not isinstance(gh.get("open"), list) or not gh.get("open_complete"): return None, None
    try:
        _il()   # puts tools/runner on the path
        import mission
        cfg = mission._config(); known = mission.areas(cfg)
        if not known: return None, None
        ledger = mission.done_ledger(prev, gh, now, known)
        return mission.area_rows(gh, part_of, ledger, now, known, mission.area_goals(gh, now, cfg), mission.sub_list(cfg), todo), ledger
    except Exception: return None, None

def _redesign(runs, b, gh, now, todos):
    """#3954: the data of the redesigned panel (board_day.py). A broken module never stops the writer: None."""
    try:
        import board_day
        return board_day.build(runs, b, gh, now, _rule_he((b.get("plan") or {}).get("rule")), todos)
    except Exception as e: print(f"redesign: {e!r}", file=sys.stderr); return None

HE_TITLE = re.compile(r"^[ \t>*_-]*שם בעברית[*_]*\s*:[*_]*\s*(.+)$", re.M)   # #3954: the panel is Hebrew; an issue / PR body may carry its Hebrew title on one line

def _hebrew_titles(gh):
    """The title of every issue and PR whose body has a `שם בעברית:` line is that line, everywhere on the board; the others keep the GitHub title."""
    for key in ("open", "closed", "prs"):
        for i in (gh or {}).get(key) or []:
            m = HE_TITLE.search(str(i.get("body") or "")) if isinstance(i, dict) else None
            h = re.match(r"Health: ([A-Z]\d+) ", str(i.get("title") or "")) if isinstance(i, dict) and not m else None      # #6734: the health check files its own tasks, with its own English name
            if h and h[1] in CHECK_HE: i["title"] = "בדיקה אדומה: " + CHECK_HE[h[1]]
            if m and m[1].strip(" *_\r"): i["title"] = " ".join(m[1].strip(" *_\r").split())[:100]
            if isinstance(i, dict) and (h and h[1] in CHECK_HE or m and m[1].strip(" *_\r")): i["he"] = True      # #6749: its title is now Hebrew
    return gh

def _own_title(row, issue):
    """#6749: an owner task's row shows its issue's Hebrew title when there is one, else its own title."""
    i = issue or {}
    return str(i.get("title") if i.get("he") else row.get("title") or i.get("title") or "")

def build(runs, now=None, alive=None, windows=None, prev_health=None, prev_tiles=None, prev_done=None, todos=None):
    now = time.time() if now is None else now
    gh_raw, events = _raw(runs, "gh_cache.json"), _events(runs)      # #5696: the two big files, read once per build; gh = the cache while it is fresh, gh_raw = however old
    gh = None if gh_raw is None else _hebrew_titles(_src(runs, "gh_cache.json", now, max_age=LOOP_STALE_S, d=gh_raw))
    reg = _registry(); base = _base_url(reg)
    prs = merged = gh_merged = open_prs = issues_closed = None
    if gh is not None:
        cl = [t for t in (_epoch(i.get("closedAt")) for i in gh.get("closed") or [] if isinstance(i, dict)) if t]   # #2862: issues closed in the last 24 h and the 24 h before
        issues_closed = {"last24": sum(1 for t in cl if now - 86400 <= t <= now), "prev24": _prev(cl, now)}
        allp = gh.get("prs") or []
        by_n = _by_number(gh)
        prs = [{"n": p.get("number"), "why": pr_why(p), "title": str(p.get("title") or ""), "url": _url(p, base, "pull", p.get("number")), "project": _pr_project(p, by_n, reg)} for p in allp if str(p.get("state", "")).upper() == "OPEN"]   # #3734
        ts = sorted(t for t in (_epoch(p.get("mergedAt")) for p in allp) if t)
        game = gh.get("game") if isinstance(gh.get("game"), dict) else {}
        # #2786: PR numbers of the game repo restart at 1, so its keys are its own
        gh_merged = {k: t for k, t in [(p.get("number"), _epoch(p.get("mergedAt"))) for p in allp] + [(("game", p.get("number")), _epoch(p.get("mergedAt"))) for p in game.get("prs") or []] if t}
        total = lambda sec, listed: max(sec["open_prs"] if isinstance(sec.get("open_prs"), int) else 0, listed)
        open_prs = total(gh, len(prs)) + total(game, sum(1 for p in game.get("prs") or [] if str(p.get("state", "")).upper() == "OPEN"))
        # #2786: "no merge for N min" is judged only on time we have data for: up to the GitHub read, or since a newer merge the runner recorded
        read = gh["ts"] if isinstance(gh.get("ts"), (int, float)) else now
        local = max((e["ts"] for e in events or [] if e.get("event") == "merged" and e["ts"] <= now), default=None)
        ages = [a for a in (read - ts[-1] if ts else None, None if local is None else now - local) if a is not None]
        merged = {"last_age_s": max(0, int(min(ages))) if ages else None,
                  "last24": sum(1 for t in ts if now - 86400 <= t <= now), "prev24": _prev(ts, now)}
    usage = _src(runs, "usage.json", now, "at", USAGE_READ_MAX_MIN * 60)   # #3728: the same limit as the usage health row
    insp = _src(runs, "inspector_mod.json", now, "at", LOOP_STALE_S)
    ci = _src(runs, "main_ci.json", now, "at", LOOP_STALE_S)
    rate = (gh or {}).get("rate") or {}
    g = rate.get("graphql")
    gh_pct = round(100 * g[0] / g[1]) if isinstance(g, list) and len(g) == 2 and g[1] else None
    moving = None
    if merged is not None:
        age, waiting = merged["last_age_s"], sum(p["why"] in RUNNER_CAN_MERGE for p in prs or [])
        moving = "red" if waiting and (age is None or age > MOVING_RED_S) else "ok"
    u, ra = None, None
    if usage is not None:
        bk = {b.get("kind"): b for b in usage.get("buckets") or [] if isinstance(b, dict)}   # #706 shape (buckets) or the old flat fields
        five, week = bk.get("five_hour") or {}, bk.get("seven_day") or {}
        u = {"five_h": five.get("pct", usage.get("five_h_pct")), "week": week.get("pct", usage.get("week_pct")),
             "five_h_reset": _reset_text(five.get("reset", usage.get("five_h_reset")), False), "week_reset": _reset_text(week.get("reset", usage.get("week_reset")), True)}
        ra = _usage_read_at(usage)   # #1413, #3464: when the panel last READ the numbers (checked_at, else read_at; the file's own time can be newer than its numbers)
        u["read_at_local"] = _hhmm(ra) if ra is not None else None
        u["read_age_min"] = max(0, round((now - ra) / 60)) if ra is not None else None
    waiting = waiting_of(runs)
    ny, not_yet = actionable(needs_you_items(insp.get("data") or insp, now) if insp is not None else None, waiting)     # #3726: the one list; #3954: only what he can act on now
    oq = None if ny is None else len(ny)
    lanes = _lanes(runs, now, alive, windows)
    work = _working(gh)    # #2645: every working lane (local and cloud) is in the ONE list; the header, Running now and Agents all read it
    if work: lanes = {"issues": sorted(set((lanes or {}).get("issues") or []) | set(work))}
    done = _finished(runs, now, windows, gh_raw, events)    # #2786: a held lock or an old label never keeps finished work on the board
    if lanes is not None: lanes = {"issues": [n for n in lanes["issues"] if n not in done]}
    counted = set()
    ll_mode, ll = _lane_line(runs, now)    # #3397: the lane line's own count wins: the working lanes are the ones it counted (the 10 Dec board said 2 where the lane line said 0)
    if ll_mode == "ok":
        # #3546: the lane line does not count hand-started / express runs (`manual` + in-progress), but they hold a live lock: they still show as running (a finished run is dropped by `done`)
        held = {n for n in _locked(runs, alive) | _windowed(windows) if n not in done}
        counted = {n for n in ll.get("labels") or [] if isinstance(n, int) and not isinstance(n, bool)}
        lanes = {"issues": sorted(counted | held)}
    gh_at = (gh_raw or {}).get("ts")
    gh_at = int(gh_at) if isinstance(gh_at, (int, float)) else None
    running = _running(lanes, gh, base, (gh or {}).get("prs"), reg)
    ow = _src(runs, "owner_task.json", now, "at", LOOP_STALE_S)    # #2654: the owner workers (owner_task.py); ONE warning when the week projection goes over the line
    still = _still_on(gh, windows, ow)
    own = _own_rows(ow, {r["n"] for r in running or []} | done, gh, base, reg, still)    # #5068: the owner's workers are rows of the ONE working list
    proj_rows = _projects(gh, reg, running)
    split = _split_check(gh, proj_rows)
    agent_alarms = _agent_alarms(runs, now)    # #3401: the journal's open alarm incidents, one folded line; never in the health number
    plan = _plan(runs, now, lanes, gh, running)
    credit = _credit(runs, now)
    # ---- #3397: the one snapshot: counts (working / allowed / can start), the work breakdown, the six tiles
    q = _src(runs, "queue.json", now, "at")
    q_order = [n for n in q["order"] if isinstance(n, int)] if q is not None and isinstance(q.get("order"), list) else None
    ready_set = set(n for n in ll.get("ready_nums") or [] if isinstance(n, int)) if ll_mode == "ok" and isinstance(ll.get("ready_nums"), list) else None
    if ready_set is not None: can_start, at_ready = len(ready_set), ll["at"]
    elif q_order is not None: ready_set, can_start, at_ready = set(q_order), len(q_order), _last_at(runs, "queue.json")
    else: can_start, at_ready = None, None
    # #3591: the owner does not want "no data" while work is plainly running: when the lane line is stale but the lanes file, the held locks or the in-progress labels show running work, that count is shown as an estimate
    # (its tile says so); a stale lane line with NO running work stays unknown (0 and "not read" cannot be told apart)
    working_est = ll_mode == "stale" and lanes is not None and bool(lanes["issues"])
    if own: running = (running or []) + own    # #5068: after the plan: it is about the lanes only
    for r in running or []:
        if r["n"] in still: r["still_on"] = True    # #5204: kept on purpose (#5090): board_check.py does not call it finished or closed
    # #5272: the number is counted from the rows themselves, so it cannot disagree with the list
    busy_n = _working_count(runs, running or [], counted if ll_mode == "ok" else None, now, gh, _by_number(gh))
    working_n = None if lanes is None or (ll_mode == "stale" and not working_est) else busy_n
    at_working = ll["at"] if ll_mode == "ok" else (_last_at(runs, "lanes.json") or now) if working_est else _last_at(runs, "working.json") if ll_mode == "stale" else _last_at(runs, "lanes.json") or now
    at_gov = _last_at(runs, "governor.json")
    counts = {"working": working_n, "allowed": None if plan is None else plan["allowed"], "can_start": can_start,
              "extra": None if working_n is None or running is None else sum(not r["waits"] for r in running) - working_n}   # #5068, #5272: busy rows outside the lane count (owner workers, hand-started runs): working + extra = the rows that use a worker
    cards = None if ny is None else {_window_n(i["q"].get("window")) for i in ny + not_yet if i["kind"] != "todo"} | {g for i in ny + not_yet if i["kind"] != "todo" for g in i["q"].get("gates") or [] if isinstance(g, int)} | {i["issue"] for i in ny + not_yet if i["kind"] == "todo" and isinstance(i.get("issue"), int)}   # #3933: a card also covers every issue it gates    # #3727: the issues that have an open question or merge card (the console's list); #4408: an open to-do step of the issue is its card too
    wk, part_of = _work(gh, set((lanes or {}).get("issues") or []) | {r["n"] for r in own}, ready_set, (ll or {}).get("held") if ll_mode == "ok" else None, reg, cards, running, runs, now, TS.merged_record(events))
    if wk: wk["no_card"] = [n for n in wk.get("no_card") or [] if n not in _approver_retrying(runs) | _held_cards(runs, now)]     # #4672: an issue whose approver step is mid-retry is no WAITS-NO-CARD gap; #5056: nor one whose card waits for the daily round
    if wk and counts["can_start"] is not None:      # #6596: a task with an open PR is "merging", not "ready": the can-start number and the ready part stay one number
        counts["can_start"] = max(0, counts["can_start"] - sum(1 for n in ready_set or () if part_of.get(n) == "merging"))
    if wk: wk["tree"] = _tree(runs, now)     # #5068 h: the work line also says how many tasks stand in the tree and how many are outside it
    yours = part_of if wk is None else yours_now(part_of, asked_issues(ny, base))
    stage = wk.pop("stage") if wk else {}
    if wk: wk["split"] = _split(stage, yours, _by_number(gh), (_project_names(reg) + [""])[1:2][0] if reg else "")
    est_note = " (ספירה לפי המקומות לעובדים והמנעולים: שורת המקומות לא התעדכנה)" if working_est else ""
    areas, area_done = _areas(runs, gh, yours, now, prev_done, {n for n, x in stage.items() if x[0] == "todo"})
    today = _today(events, gh_merged, now, [(_issue_of(p), _epoch(p.get("mergedAt"))) for p in (gh or {}).get("prs") or [] if p.get("mergedAt")], _list_floor(gh))
    deploys = _deploys(gh)    # #3725: from the GitHub cache the watchdog already reads
    dep = max(deploys, key=lambda e: e["ts"], default=None)
    dep_ok = max((e for e in deploys if e["ok"]), key=lambda e: e["ts"], default=None)
    why_no = _why_no_worker(runs, now, plan, counts, wk)   # #3404: ONE call per build; the no-worker row, the workers tile and the panel sentence read the same text
    health = _health(runs, now, {"why_no": why_no, "part_of": part_of, "dep": dep, "dep_ok": dep_ok, "counts": counts, "work": wk, "plan": plan, "gh": gh, "ci": ci, "ci_state": None if ci is None else _ci_state(ci), "usage": u, "reg": reg}, prev_health)
    check = _health_check(runs, now, [x for x in health if x["key"] in HEALTH_SHOWN])
    tiles = _tiles(runs, now, {"why_no": why_no, "est_note": est_note, "part_of": part_of, "dep": dep, "insp": insp, "waiting": waiting, "counts": counts, "work": wk, "plan": plan, "at_working": at_working, "at_gov": at_gov, "at_ready": at_ready,
                               "at_ready_last": at_ready if at_ready is not None else _last_at(runs, "queue.json") or _last_at(runs, "working.json"),
                               "today": today, "merged": merged, "gh": gh, "gh_at": gh_at, "gh_last": _last_at(runs, "gh_cache.json", "ts", gh_raw),
                               "health": health, "health_check": check, "health_at": int(now), "usage": u, "at_usage": int(ra) if ra is not None else _last_at(runs, "usage.json")})
    tiles = carry_last(tiles, prev_tiles)   # #3602: the last known value of a tile that is unknown now
    for r in running or []:
        by_rec = _by(runs, r["n"])
        if by_rec: r["by"] = by_rec      # #5061: the row says who runs it, when its record says so
    for r in running or []: r["since"] = _lock_since(runs, r["n"])   # #3404: the panel row says how long a task has run (the PC lock's start; a cloud lane has none = None)
    by_issue = _by_number(gh)   # #2867: an owner worker row sits under its issue's project (same rule as the running rows)
    owner_workers = None if ow is None else {"rows": [{**r, "title": _own_title(r, by_issue.get(r.get("issue"))), "project": _side(reg, _names(by_issue.get(r.get("issue")))), **({"still_on": True} if r.get("issue") in still else {})} for r in ow.get("panel_rows") or [] if isinstance(r, dict)], "warn": str(ow.get("warn") or ""),
                                             "usage_line": str(ow.get("usage_line") or "")}
    out = {"areas": areas, "area_done": area_done, "owner_workers": owner_workers, "at": int(now), "at_local": _hhmm(now), "repo_url": base,
            "lanes": lanes, "running": running, "plan": plan, "done": sorted(done), "leave_min": LEAVE_S // 60,
            "open_prs": open_prs, "issues_closed": issues_closed, "gh_at": gh_at, "input_at": _input_at(runs, gh_at), "gh_at_local": None if gh_at is None else _hhmm(gh_at), "gh_age_min": None if gh_at is None else max(0, round((now - gh_at) / 60)),
            "five_h_note": _five_h_note(runs, u, now),
            "prs": prs, "merged": merged, "moving": moving,
            "queue": _queue(runs, gh, now, base),
            "pass": _pass(runs),   # #2276: the runner pass's ready count + idle cause
            "owner_q": oq if isinstance(oq, int) else None,   # #2967: all open cards (modcache owner_q); never the qs list, which modcache.qs_of cuts to 5
            "owner_q_by_project": _owner_q_by_project(ny, gh, reg, oq),   # #3734 the same items per project (they add up to owner_q)
            "owner_later": _later(runs, now, not_yet, _by_number(gh), _console_base()), "providers": _providers(runs, now),   # #3954 folded, not counted (main's data: owner_todo's last tick); #5061
            "owner_qs": _questions(ny, _by_number(gh), _console_base()),   # #3726: questions, merge cards and steps, oldest first
            "health": health, "health_check": check, "voice_health": voice_health.latest(Path(runs) / voice_health.FILE, now), "agent_alarms": agent_alarms, "split_check": split, "held": _held(runs, gh),
            "gh_pct": gh_pct,
            "main_ci": None if ci is None else _ci_state(ci), "main_ci_run": ci.get("run") if ci and _ci_state(ci) == "fail" else None,
            "usage": u, "limits": _limits(runs, now),
            "projects": proj_rows,
            "today": today, "done_by_project": _merged_today_by_project(gh, reg, ((today or {}).get("merged") or [None])[0], now),   # #3734 the merges of today per project (they add up to the tile)
            "counts": counts, "working_estimate": bool(working_est), "why_no_more": None if counts["working"] is None or counts["allowed"] is None else why_no,   # #3404: the one sentence under Working now
            "state_of": {str(n): k for n, k in part_of.items()},   # #6596: the console card and the topics table show the same state
            "work": wk, "tiles": tiles, "deploy": None if dep is None else {"at": int(dep["ts"]), "ok": dep.get("ok") is not False, "sha": dep["sha"]},   # #3397
            "credit": credit,
            "frozen": (Path(runs) / "frozen").exists(),   # #1772: freeze flag (freeze.py)
            "topics": _topics(runs, now, proj_rows, moving, base)}
    labelled = [{**r, "labels": sorted(_names(by_issue.get(r["n"])))} for r in running or []]   # #3954: why more run than the cap (express, manual, owner work); not written to board.json
    out["redesign"] = _redesign(runs, {**out, "running": labelled}, gh, now, todos)
    return out

def _strip(runs, b):
    """#3402: b["history"] = the 24 h strip, drawn from the journal's `sample` events (journal_events.buckets, one per 5 min since #3402): 96 buckets of 15 min, oldest first. A point = {at (bucket start),
    at_local, running (most workers), allowed, can_start, blocked, merges, problem (0|1|None), unknown (0|1)}; a bucket with no sample is all None with unknown 1 (PC off = no data, never filled in).
    The board writes no history points of its own. Unreadable journal = None (the board says 'no history data')."""
    try:
        p = str(Path(__file__).resolve().parents[2] / "runner")
        if p not in sys.path: sys.path.insert(0, p)
        import journal_events as JE
        now = b["at"]; bk = JE.buckets(runs, now, STRIP_SPAN_S, STRIP_STEP_S); first = (int(now) // STRIP_STEP_S - len(bk) + 1) * STRIP_STEP_S
        b["history"] = [{"at": first + i * STRIP_STEP_S, "at_local": _hhmm(first + i * STRIP_STEP_S), "running": x[0], "allowed": x[1], "can_start": x[2], "blocked": x[3],
                         "merges": x[4], "problem": x[5], "unknown": x[6], "why": x[8] if len(x) > 8 else None} for i, x in enumerate(bk)]
    except Exception: b["history"] = None
    return b

NAMES_ALARM_S = 30 * 60   # #2413: a title missing from the cached snapshot this long raises an alarm

def _name_gap(out, b):
    """#2413: b["names"] = {missing: how many listed issues/PRs have no cached title, since: epoch the gap began (kept from the last board.json while it lasts, else None)}."""
    rows = [*(b.get("running") or []), *(((b.get("queue") or {}).get("next")) or []), *(b.get("prs") or [])]
    missing = sum(1 for x in rows if isinstance(x, dict) and not x.get("title"))
    since = None
    if missing:
        try: old = (json.loads(Path(out).read_text(encoding="utf-8")).get("names") or {}).get("since")
        except Exception: old = None
        since = old if isinstance(old, (int, float)) and old <= b["at"] else b["at"]
    b["names"] = {"missing": missing, "since": since}
    return b

def names_alarm(b, now=None):
    """#2413: the alarm text when titles were missing for over 30 min, else ''. The watchdog sends it (alarm + Slack/Dot)."""
    n = b.get("names") or {}
    now = b["at"] if now is None else now
    if n.get("missing") and isinstance(n.get("since"), (int, float)) and now - n["since"] >= NAMES_ALARM_S:
        return f"NAMES MISSING (board): {n['missing']} listed issue/PR rows have had no cached title for {round((now - n['since']) / 60)} min, so Dot shows 'name not cached'"
    return ""

NOCARD_ALARM_S = 15 * 60   # #3727: an issue that would say "waits for you" with no open card this long raises an alarm (to the orchestrator, never the owner); #5056: 15 min (was 30)

def _nocard_gap(out, b):
    """#3727: b["no_card"] = {issues: the issues that are marked as waiting for the owner but have no open card, since: epoch the gap began (kept from the last board.json while it lasts, else None)}."""
    iss = sorted(((b.get("work") or {}).get("no_card")) or [])
    since = None
    if iss:
        try: old = (json.loads(Path(out).read_text(encoding="utf-8")).get("no_card") or {}).get("since")
        except Exception: old = None
        since = old if isinstance(old, (int, float)) and old <= b["at"] else b["at"]
    b["no_card"] = {"issues": iss, "since": since}
    return b

def nocard_alarm(b, now=None):
    """#3727: the alarm text when an item said "waits for you" with no card for over 15 min (#5056), else ''. The watchdog makes the cards (nocard_fix) and sends it to the orchestrator."""
    n = b.get("no_card") or {}
    now = b["at"] if now is None else now
    if n.get("issues") and isinstance(n.get("since"), (int, float)) and now - n["since"] >= NOCARD_ALARM_S:
        return f"WAITS-NO-CARD (board): {len(n['issues'])} issue(s) wait for the owner but have no open question or merge card for {round((now - n['since']) / 60)} min: " + ", ".join(f"#{x}" for x in n["issues"]) + ". Action: create the card or correct the label/reason."
    return ""

def split_alarm(b):
    """#2416: the alarm text (sent like the names alarm: alarm + Slack/Dot by the watchdog) when open game-path issues carry no game label, else ''."""
    s = b.get("split_check") or {}
    if s.get("mismatch"):
        return f"SPLIT MISMATCH (board): {len(s['mismatch'])} open issue(s) name the game folder but have no core/game label, so they count as infra: " + ", ".join(f"#{n}" for n in s["mismatch"][:10])
    return ""

def write(runs, out, now=None, alive=None, notify=None, windows=None, alarm=None, view_log=None):
    """notify(text) -> truthy: the owner push (#1362); a topic that needs him is told once per change. None = the one-off CLI tells nobody."""
    out = Path(out); tmp = out.with_suffix(".tmp")
    try:   # #1362: the watcher step: folder topics are read (read only) and pushed as feeds before the board is built
        import board_topics as BT
        BT.watch(runs, BT.load_config(), now, min_age_s=BT.WATCH_EVERY_S)
    except Exception: pass
    try: old = json.loads(out.read_text(encoding="utf-8")); prev, prev_t, prev_server = old.get("health"), old.get("tiles"), old.get("server")
    except Exception: prev, prev_t, prev_server = None, None, None
    if isinstance(prev, list) and (time.time() if now is None else now) - (_num_of(old.get("at")) or 0) > LOOP_STALE_S:
        prev = [r for r in prev if not (isinstance(r, dict) and r.get("key") == "this_pc")]   # #3954: nobody looked meanwhile, so "running without a break since" starts again
    df = out.parent / DONE_FILE
    try: prev_done = json.loads(df.read_text(encoding="utf-8"))
    except (OSError, ValueError): prev_done = None
    b = build(runs, now, alive, windows, prev if isinstance(prev, list) else None, prev_t if isinstance(prev_t, list) else None, prev_done)
    done = b.pop("area_done", None)   # not in board.json: the view never needs it
    if done is not None:
        try: dtmp = df.with_suffix(".tmp"); dtmp.write_text(json.dumps(done), encoding="utf-8"); os.replace(dtmp, df)
        except OSError: pass
    try:   # #5665: the SERVER section (only a server writes it; its failure never stops the board)
        import server_status as SS
        if SS.enabled(runs): b["server"] = SS.snapshot(runs, b.get("at"), windows, prev_server, (b.get("owner_workers") or {}).get("rows"))
    except Exception as e:
        if view_log is not None: view_log(f"panel server section failed: {e!r}")
    body = json.dumps(_strip(runs, _nocard_gap(out, _name_gap(out, b))), ensure_ascii=False)
    tmp.write_text(body, encoding="utf-8"); os.replace(tmp, out)
    try:   # #3398: the view reads the mirror in its own folder (a file watch on a folder that holds only this file)
        pd = out.parent / PANEL_DIR; pd.mkdir(exist_ok=True); ptmp = pd / "board.tmp"
        ptmp.write_text(body, encoding="utf-8"); os.replace(ptmp, pd / "board.json")
    except OSError: pass
    try:
        for a in (names_alarm(b), split_alarm(b), nocard_alarm(b)):
            if a and alarm is not None: alarm(a)
    except Exception: pass
    try:   # #3398: an installed copy that differs from the repo is refreshed here (mod folder only), one log line
        done = view_sync(out.parent)
        if done and view_log is not None: view_log(f"panel view updated from the repo: {', '.join(done)}")
    except Exception: pass
    if notify is not None and b.get("topics"):
        try:
            import board_topics as BT
            BT.notify_changes(runs, b["topics"], notify)
        except Exception: pass

def main(argv):
    if len(argv) == 3 and argv[1] == "credit-set": credit_set(float(argv[2])); print("credit-set: saved"); return
    runs = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[2] / "runner" / ".runs"
    out = Path(argv[2]) if len(argv) > 2 else runs / "board.json"
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import runner; alive = runner.pid_alive
    except Exception: alive = None   # no runner = the one-off CLI counts no locks
    write(runs, out, None, alive)

if __name__ == "__main__": main(sys.argv)

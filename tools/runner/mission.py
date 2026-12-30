"""#2019 Owner mission: ONE live status line per owner topic, a stall alarm and a daily owner line. A plain script, NO model; the watchdog tick reads the gh cache.
Topics (the owner's three, 4 Dec): credit lane, the 3 repos, dot and Slack. TOPICS lists each topic's issues; add or drop a number there, nothing else.
status line = `<topic>: <pct>% (<done>/<total>), next #n, blocker <none|#n (owner)|#n>, owner <owner|orchestrator>`; written to .runs/mission.json,
printed by `startup.py state`, and pushed to the console in the 'now' state (console_now `mission`). Read by script: `python3 tools/runner/mission.py [lines|json]`.
#2021 stall step (decide_stall, pure): ready work exists, no lane running and no step (issue closed, PR merged, RESULT/VERDICT comment) for STALL_MIN (60) min -> the
watchdog starts the next ready issue of the topic itself (label express) and sends ONE line to the orchestrator (never the owner, #3356); a merge or lane re-arms it. A merged topic issue -> ONE progress line to the orchestrator. No route (the only open work waits for the owner)
-> ONE owner to-do item with a script (the callback `todo`), never a free-text question. A new step re-arms the alarm.
Daily owner line (once per Israel day): done today, next, ETA from eta.py (with its basis; no data -> 'no ETA').
Topic 1 target: spend of the last 24 h within 15 percent of the needed daily pace, 3 days in a row (credit_target, one record a day in the state)."""
import atomic_io as AW
import calendar, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import no_lane as NL   # #5344: tasks only

STALL_MIN = 60
TOLERANCE, TARGET_DAYS = 0.15, 3
# key -> name, issues (the owner's list of 4 Dec), owner = who works the topic when nothing waits for the owner
TOPICS = {
    "credit": {"name": "Credit lane", "issues": [1988, 2005, 2006], "owner": "orchestrator"},
    "repos": {"name": "3 repos", "issues": [796, 797, 1636, 1637, 2011, 2012], "owner": "orchestrator"},
    "dot-slack": {"name": "Dot and Slack", "issues": [1982, 2008, 2010, 2013, 2014], "owner": "orchestrator"},
}
def topics(cfg=None):
    """#2021: the topic table is a config value: `[mission.topics.<key>]` name / issues / owner in config.toml; none there -> TOPICS above."""
    t = ((cfg or {}).get("mission") or {}).get("topics")
    return {k: {"name": v.get("name", k), "issues": [int(n) for n in v.get("issues", [])], "owner": v.get("owner", "orchestrator")} for k, v in t.items()} if t else TOPICS

OWNER_WAIT = {"ready-for-human", "owner-merge"}
_SIGNAL = re.compile(r"^\s*(RESULT|VERDICT)\b", re.M)
_BLOCKED = re.compile(r"blocked by:?\s*(.*)", re.I)

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def _iso(s):
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0
def _names(i): return [x["name"] if isinstance(x, dict) else x for x in i.get("labels") or []]
def _blockers(i): return [int(n) for m in _BLOCKED.finditer(i.get("body") or "") for n in re.findall(r"#(\d+)", m.group(1))]

# ---------- pure: status of one topic ----------
def status(key, cache, now, topics=None):
    """-> {key, name, pct, done, total, next, blocker, owner, ready, last, line}. Issues the cache does not know count as not done (never as a blocker)."""
    t = (topics or TOPICS)[key]; nums = t["issues"]
    opn = {i["number"]: i for i in cache.get("open") or []}
    cls = {i["number"]: i for i in cache.get("closed") or []}
    done = [n for n in nums if n in cls and n not in opn]
    open_ = sorted(n for n in nums if n in opn)
    def startable(n):
        l = set(_names(opn[n]))
        return "ready-for-agent" in l and not (OWNER_WAIT & l) and not [b for b in _blockers(opn[n]) if b in opn]
    ready = [n for n in open_ if startable(n) or "in-progress" in _names(opn[n])]
    running = [n for n in open_ if "in-progress" in _names(opn[n])]          # #2021: a lane is working on it now
    starts = [n for n in open_ if startable(n) and "in-progress" not in _names(opn[n])]
    owner_n = next((n for n in open_ if OWNER_WAIT & set(_names(opn[n]))), None)
    held = next(((n, b) for n in open_ for b in _blockers(opn[n]) if b in opn), None)
    nxt = next((n for n in open_ if startable(n)), open_[0] if open_ else None)
    if owner_n and not ready: blocker, who = f"#{owner_n} (owner)", "owner"
    elif held and not ready: blocker, who = f"#{held[1]}", t["owner"]
    else: blocker, who = "none", t["owner"]
    last = [_iso(cls[n].get("closedAt")) for n in done]
    for n in open_: last += [_iso(c.get("createdAt")) for c in opn[n].get("comments") or [] if _SIGNAL.search(c.get("body") or "")]
    pat = [re.compile(r"#(%s)\b" % "|".join(str(n) for n in nums))]
    for p in cache.get("prs") or []:
        if p.get("mergedAt") and (pat[0].search(p.get("body") or "") or any(x.get("number") in nums for x in p.get("closingIssuesReferences") or [])): last.append(_iso(p["mergedAt"]))
    pct = round(100 * len(done) / len(nums)) if nums else 100
    nx = f"#{nxt}" if nxt else "-"
    line = f"{t['name']}: {pct}% ({len(done)}/{len(nums)}), next {nx}, blocker {blocker}, owner {who}"
    return {"key": key, "name": t["name"], "pct": pct, "done": len(done), "total": len(nums), "next": nxt, "blocker": blocker, "owner": who,
            "ready": len(ready), "running": len(running), "startable": starts, "last": max(last or [0]), "line": line, "done_numbers": done, "closed_at": {n: _iso(cls[n].get("closedAt")) for n in done}}

def all_status(cache, now, topics=None): return [status(k, cache, now, topics) for k in (topics or TOPICS)]

# ---------- pure: stall alarm ----------
def decide_stall(now, s, st, min_=STALL_MIN):
    """-> 'start' | 'todo' | 'no'. st = this topic's state {alarmed_for, todo_for, lane_at} (changed in place).
    #2021: 'start' = ready work, no lane running and no step (merge, RESULT/VERDICT) or lane for 60 min -> start the next ready issue itself, ONCE per
    last-activity time: a merge or a lane in between moves that time and re-arms it."""
    if s["done"] >= s["total"]: return "no"
    if s.get("running"): st["lane_at"] = now; return "no"            # a lane is running: not stalled, and it counts as activity
    last = max(s["last"], st.get("lane_at", 0))
    if now - last < min_ * 60: return "no"
    if s.get("startable"):
        if st.get("alarmed_for") == last: return "no"
        st["alarmed_for"] = last; return "start"
    if s["ready"] == 0 and s["owner"] == "owner" and st.get("todo_for") != last:       # only the owner can move it: no route -> ONE to-do item
        st["todo_for"] = last; return "todo"
    return "no"

def stall_text(s, minutes, n):
    """#2021: the ONE line to the orchestrator when a stalled topic's next ready issue was started by the watchdog (express)."""
    return f"MISSION STALL ({s['name']}): no merge and no lane for {minutes} min; started the next ready issue #{n} itself (express)."

def progress_text(s, n):
    """#2021: ONE line to the orchestrator per merged topic issue."""
    nx = f"#{s['next']}" if s["next"] else "-"
    return f"MISSION PROGRESS ({s['name']}): #{n} merged, {s['pct']}% ({s['done']}/{s['total']}), next {nx}."

# ---------- daily line ----------
def daily_line(s, day_start, eta_text=""):
    """done today (closed since the start of the Israel day), next, ETA."""
    n = sum(1 for t in s["closed_at"].values() if t >= day_start)
    nx = f"#{s['next']}" if s["next"] else "-"
    return f"{s['name']}: done today {n}, next {nx}, ETA {eta_text or 'no ETA'}"

def credit_target(st, info, today):
    """One record a day (spend within 15% of the need). -> (met, streak): met when the last TARGET_DAYS records are all within."""
    if info and info.get("need_per_day", 0) > 0:
        need, spent = info["need_per_day"], info.get("spent_24h", 0.0)
        st.setdefault("credit_days", {})[str(today)] = abs(spent - need) <= TOLERANCE * need
    days = sorted(st.get("credit_days", {}).items())[-TARGET_DAYS:]
    streak = 0
    for _, ok in reversed(sorted(st.get("credit_days", {}).items())):
        if not ok: break
        streak += 1
    return len(days) == TARGET_DAYS and all(ok for _, ok in days), streak

# ---------- state file ----------
def load_state(path=None):
    try: d = json.loads(Path(path or _runs() / "mission.json").read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save_state(st, path=None):
    p = Path(path or _runs() / "mission.json")
    try: p.parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, json.dumps(st, ensure_ascii=False))
    except OSError: pass

def lines(st=None):
    """The saved status lines (what startup.py state and the console show); [] before the first tick."""
    return list((st if st is not None else load_state()).get("lines") or [])

def console_text(st=None):
    return " | ".join(lines(st))

def day_start(now):
    import israel_time as IL
    d = IL.now_il(now); off = IL.offset_hours(now)
    return calendar.timegm(d.replace(hour=0, minute=0, second=0, microsecond=0).timetuple()) - off * 3600

def il_day(now):
    import israel_time as IL
    return IL.now_il(now).strftime("%Y-%m-%d")

# ---------- #3957: tags in two levels (project `area:<key>`, sub-project `sub:<slug>` under it) and the per-tag status rows ----------
AREA, SUB, UNTAGGED = "area:", "sub:", "none"
AREA_ITEMS, DONE_KEEP_S = 15, 8 * 86400
def _config():
    try:
        import localcfg   # #1837: the one reader of config.toml (the owner's local file wins)
        return localcfg.load()
    except Exception: return {}

def areas(cfg=None):
    """The ONE tag list: `[mission.areas]` in config.toml, key = Hebrew name, in panel order. Unreadable or missing = {} (nothing is tagged, filing never fails)."""
    return dict((((_config() if cfg is None else cfg).get("mission") or {}).get("areas")) or {})

def area_of(labels, known):
    """The first tag of an issue that is on the list; None = untagged (an unknown `area:` label is untagged too)."""
    names = [x["name"] if isinstance(x, dict) else x for x in labels or []]
    return next((k for k in known if AREA + k in names), None)

def sub_list(cfg=None):
    """The ONE sub-project list: `[mission.subs.<project key>]` in config.toml, `<slug> = {name, words, default}` (or just the name), in panel order.
    -> {project: {slug: {name, words, default}}}; {} = no second level."""
    table = (((_config() if cfg is None else cfg).get("mission") or {}).get("subs")) or {}
    entry = lambda k, v: {"name": v.get("name") or k, "words": v.get("words") or "", "default": bool(v.get("default"))} if isinstance(v, dict) else {"name": str(v), "words": "", "default": False}
    return {p: {k: entry(k, v) for k, v in t.items()} for p, t in table.items() if isinstance(t, dict) and t}

def sub_of(labels, table):
    """The first sub-project of an issue that is in `table` (its project's subs); None = none."""
    names = [x["name"] if isinstance(x, dict) else x for x in labels or []]
    return next((k for k in table or {} if SUB + k in names), None)

def sub_for(area, title="", labels=(), subs=None):
    """The sub-project of a new issue of project `area`: the one it has, else the one whose words match EARLIEST in the title (a tie: list order),
    else the default one. None = the project has no subs, or nothing matches and it has no default (shown as "no sub-project")."""
    table = (sub_list() if subs is None else subs).get(area) or {}
    have = sub_of(labels, table)
    if have: return have
    hits = []
    for i, (k, e) in enumerate(table.items()):
        try: m = re.search(e["words"], str(title), re.I) if e["words"] else None
        except re.error: m = None                                                    # a bad pattern never stops a filing
        if m: hits.append((m.start(), i, k))
    return min(hits)[2] if hits else next((k for k, e in table.items() if e["default"]), None)

def _project_of_sub(labels, subs, known):
    """The one project that has the issue's `sub:` label; None = no such label, or more than one project has it."""
    have = [p for p in known if sub_of(labels, subs.get(p))]
    return have[0] if len(have) == 1 else None

def missing_tags(labels, title="", paths=(), project="infra", known=None, subs=None):
    """The tag labels a new issue still needs: up to [area:<project>, sub:<slug>]. Never raises."""
    known = areas() if known is None else known
    if not known: return []
    subs = sub_list() if subs is None else subs
    names = [x["name"] if isinstance(x, dict) else x for x in labels or []]
    add = []
    if any(str(x).startswith(AREA) for x in names): a = area_of(names, known)
    else:
        a = _project_of_sub(names, subs, known) or area_for(title, paths, names, project, known)
        add.append(AREA + a)
    if a and not any(str(x).startswith(SUB) for x in names):
        s = sub_for(a, title, names, subs)
        if s: add.append(SUB + s)
    return add

_PATHS = (("game", r"(^|/)oren2?/"), ("panel", r"tools/(herdr|mods)/"), ("console", r"tools/console/"), ("3-repos", r"tools/split/|three-repos"),
          ("dot", r"tools/runner/(test_)?(dot|slack)_"), ("credit", r"tools/runner/(test_)?(credit|api_credit|usage)"))
_WORDS = (("game", r"oren2|parent (panel|screen|dashboard)"), ("panel", r"herdr|factory[- ]board|\bpanel\b|פאנל"), ("console", r"\bconsole|קונסול"),
          ("3-repos", r"\b(3|three)[- ]repos?\b|cutover|repo split"), ("dot", r"\bdot(\b|_)|slack"), ("credit", r"credit|\busage\b|quota|(week|token)(ly)? budget|קרדיט"),
          ("factory", r"runner|merg|\blanes?\b|watchdog|governor|canary|\bci\b|worktree|orchestrator|inspector|executor|inbox|observer|retro|handoff|health"),
          ("game", r"\bgame|\bkid\b|arcade|chess|story|lesson|quiz|nikud|משחק"))

def area_for(title="", paths=(), labels=(), project="infra", known=None):
    """The tag of a new issue: the one it already has, else by the game project, the file paths, the words of the title; else `factory`. None = no tag list."""
    known = areas() if known is None else known
    if not known: return None
    have = area_of(labels, known)
    if have: return have
    if project == "game" and "game" in known: return "game"
    for key, pat in _PATHS:
        if key in known and any(re.search(pat, str(p).replace("\\", "/")) for p in paths or ()): return key
    for key, pat in _WORDS:
        if key in known and re.search(pat, str(title), re.I): return key
    return "factory" if "factory" in known else next(iter(known))

def with_tags(labels, title="", paths=(), project="infra", known=None, subs=None):
    """-> labels with exactly one project tag and, when that project has sub-projects, one sub-project tag (none only when nothing matches and there
    is no default). ValueError = two of one level, a tag that is not on the list, or a sub-project of another project."""
    known = areas() if known is None else known
    if not known: return list(labels)
    subs = sub_list() if subs is None else subs
    given = list(dict.fromkeys(x for x in labels if x.startswith(AREA)))
    bad = [x for x in given if x[len(AREA):] not in known]
    if bad: raise ValueError(f"unknown tag {', '.join(bad)}; the tags: {', '.join(known)}")
    if len(given) > 1: raise ValueError(f"one tag per issue, got {', '.join(given)}")
    second = list(dict.fromkeys(x for x in labels if x.startswith(SUB))) if subs else []
    if len(second) > 1: raise ValueError(f"one sub-project per issue, got {', '.join(second)}")
    out = [*labels, *missing_tags(labels, title, paths, project, known, subs)]
    if second:
        a = area_of(out, known)
        if not sub_of(second, subs.get(a)):
            raise ValueError(f"{second[0]} is not a sub-project of {AREA}{a}; its sub-projects: {', '.join(subs.get(a) or {}) or 'none'}")
    return out

def _our_repos():
    try:
        import projects as P
        return {p["repo"].lower() for p in P.projects().values()}
    except Exception: return set()

def tag_cmd(cmd, input=None, known=None, repos=None, subs=None):
    """-> (cmd, input): a `gh` command that CREATES an issue in one of our repos gets the tags it does not name (project and sub-project, from its
    title). Every gh write passes scrub.scrub_cmd, which calls this, so every automatic filer (and a future one) tags its issues. Any other command is
    returned unchanged."""
    known = areas() if known is None else known
    if not known or len(cmd) < 3 or cmd[0] != "gh": return cmd, input
    def values(*flags):
        out = [cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a in flags]
        return out + [a.split("=", 1)[1] for a in cmd if any(f.startswith("--") and a.startswith(f + "=") for f in flags)]
    ours = lambda r: not r or r.lower() in (_our_repos() if repos is None else repos)
    if cmd[1:3] == ["issue", "create"]:
        labels = [x.strip() for v in values("--label", "-l") for x in v.split(",") if x.strip()]
        if not ours((values("--repo", "-R") or [""])[0]): return cmd, input
        add = missing_tags(labels, (values("--title", "-t") or [""])[0], known=known, subs=subs)
        return [*cmd, *[x for l in add for x in ("--label", l)]], input
    if cmd[1] != "api" or (values("-X", "--method") or ["POST"])[0].upper() != "POST": return cmd, input
    path = next((m for m in (re.match(r"/?repos/([^/]+/[^/]+)/issues$", a) for a in cmd[2:]) if m), None)
    if not path or not ours(path[1]): return cmd, input
    fields = values("-f", "-F", "--field", "--raw-field")
    title = next((f[6:] for f in fields if f.startswith("title=")), None)
    labels = [f.split("=", 1)[1] for f in fields if f.startswith("labels[]=")]
    if title is not None:
        return [*cmd, *[x for l in missing_tags(labels, title, known=known, subs=subs) for x in ("-f", f"labels[]={l}")]], input
    if "-" in values("--input") and isinstance(input, str):
        try: d = json.loads(input)
        except ValueError: return cmd, input
        add = missing_tags(d.get("labels") or [], d["title"], known=known, subs=subs) if isinstance(d, dict) and d.get("title") else []
        if add:
            d["labels"] = [*(d.get("labels") or []), *add]
            return cmd, json.dumps(d, ensure_ascii=False)
    return cmd, input

# ---------- #3957: the rows (pure; board.py feeds them from the gh cache) ----------
def done_ledger(prev, cache, now, known):
    """The closed issues of the last 8 days (the gh cache keeps only the newest 300, a few days). -> {since, at, closed: {n: [epoch, tag or '', sub or '']}}.
    since = from this time on every closed issue is in it (0 = all of them)."""
    prev = prev if isinstance(prev, dict) else {}
    rows = [i for i in cache.get("closed") or [] if isinstance(i, dict) and _iso(i.get("closedAt"))]
    counted = [i for i in rows if NL.is_task(i)]
    at = cache.get("ts") if isinstance(cache.get("ts"), (int, float)) else now
    closed = {str(n): v for n, v in (prev.get("closed") or {}).items() if isinstance(v, list) and len(v) >= 2 and v[0] >= now - DONE_KEEP_S}
    for i in counted:
        if _iso(i["closedAt"]) >= now - DONE_KEEP_S:
            sub = next((x[len(SUB):] for x in _names(i) if x.startswith(SUB)), "")
            closed[str(i["number"])] = [_iso(i["closedAt"]), area_of(i.get("labels"), known) or "", sub]
    for i in cache.get("open") or []: closed.pop(str(i.get("number")), None)          # reopened: not done
    oldest = min((_iso(i["closedAt"]) for i in rows), default=now)
    if cache.get("closed_total", len(rows)) <= len(cache.get("closed") or []): since = 0
    elif isinstance(prev.get("since"), (int, float)) and prev.get("at", 0) >= oldest: since = min(prev["since"], oldest)   # no gap since the last write
    else: since = oldest
    return {"since": since, "at": at, "closed": closed}

def area_rows(cache, part_of, ledger, now, known, goals=None, subs=None, todo=()):
    """One row per project tag in list order, then the untagged row when an open issue has no tag: open, in work, waiting for the owner, blocked, done
    24 h / 7 d, and the first open issues (working first). `subs` of a row = the same per sub-project of that project (+ "no sub-project" when an open
    issue has none); [] for a project without sub-projects. part_of = {issue: 'working' | 'waits_for_you' | 'blocked' | ...} (board.py's one work breakdown).
    todo = the issues still to do, nothing built yet (board.py `_split`)."""
    subs = sub_list() if subs is None else subs
    order = {"working": 0, "waits_for_you": 1, "blocked": 2}
    new = lambda k, v: {"key": k, "name": v, "open": 0, "working": 0, "waits": 0, "blocked": 0, "todo": 0, "done_24h": 0, "done_7d": 0, "items": []}
    rows = {k: {**new(k, v), "goal": (goals or {}).get(k)} for k, v in [*known.items(), (UNTAGGED, "בלי תגית")]}
    under = {k: {s: new(s, e["name"]) for s, e in subs[k].items()} | {UNTAGGED: new(UNTAGGED, "בלי תת-פרויקט")} for k in known if subs.get(k)}
    def both(key, sub):                                   # the project row and, when it has sub-projects, the sub row
        u = under.get(key)
        return [rows[key]] + ([u[sub if sub in u else UNTAGGED]] if u else [])
    for i in cache.get("open") or []:
        if not NL.is_task(i): continue      # #5344: tasks only
        key, part = area_of(i.get("labels"), known) or UNTAGGED, part_of.get(i.get("number"))
        item = {"n": i.get("number"), "title": str(i.get("title") or "")[:70], "part": part}
        for r in both(key, sub_of(i.get("labels"), subs.get(key))):
            r["open"] += 1
            for field, name in (("working", "working"), ("waits", "waits_for_you"), ("blocked", "blocked")):
                if part == name: r[field] += 1
            r["todo"] += i.get("number") in todo
            r["items"].append(item)
    for t, key, *sub in ledger["closed"].values():
        for r in both(key if key in rows else UNTAGGED, sub[0] if sub else ""):
            if now - 7 * 86400 <= t <= now: r["done_7d"] += 1
            if now - 86400 <= t <= now: r["done_24h"] += 1
    def done(r):
        r["items"] = sorted(r["items"], key=lambda x: (order.get(x["part"], 3), x["n"]))[:AREA_ITEMS]
        return r
    for k, r in rows.items():
        u = under.get(k) or {}
        r["subs"] = [done(x) for s, x in u.items() if s != UNTAGGED or x["open"]]
        done(r)
    if not rows[UNTAGGED]["open"]: del rows[UNTAGGED]
    return {"rows": list(rows.values()), "since": ledger["since"], "partial": ledger["since"] > now - 7 * 86400}

def area_goals(cache, now, cfg):
    """{tag: [done steps, all steps]} of the owner topics that name a tag (`area = "..."` in their [mission.topics.<key>] block)."""
    table = ((cfg or {}).get("mission") or {}).get("topics") or {}
    named = {k: v["area"] for k, v in table.items() if isinstance(v, dict) and v.get("area")}
    return {named[s["key"]]: [s["done"], s["total"]] for s in all_status(cache, now, topics(cfg)) if s["key"] in named}

# ---------- the tick ----------
def tick(cache, now, st, tell_insp, tell_owner, todo, eta_text=None, credit_info=None, topics=None, start=None):
    """One pass. cache = gh cache dict; st = the state dict (changed in place; the caller saves it); callbacks: tell_insp(text) (orchestrator only, #2021/#3356),
    tell_owner(text) (the daily line only), todo(key, text), eta_text(n) -> str, start(n) (label the issue express so the runner picks it first).
    -> the list of status dicts. A callback that raises leaves the step armed (retried next tick)."""
    ss = all_status(cache, now, topics); per = st.setdefault("topics", {}); out = []
    for s in ss:
        ts = per.setdefault(s["key"], {}); before = dict(ts)
        seen = ts.get("seen_done"); ts["seen_done"] = sorted(s["done_numbers"])
        d = decide_stall(now, s, ts)
        minutes = round((now - max(s["last"], before.get("lane_at", 0))) / 60) if s["last"] else STALL_MIN
        try:
            if seen is not None:                                      # #2021: ONE progress line per newly merged topic issue (the first tick only records)
                for n in ts["seen_done"]:
                    if n not in seen: tell_insp(progress_text(s, n))
            if d == "start" and start:
                n = s["startable"][0]; start(n); tell_insp(stall_text(s, minutes, n))
            elif d == "todo": todo(s["key"], f"{s['name']}: only you can do {s['blocker']}; the script for it is in that issue. No other route exists.")
        except Exception: ts.clear(); ts.update(before)
        out.append(s)
    if credit_info is not None and "credit" in (topics or TOPICS):
        met, streak = credit_target(st, credit_info, il_day(now)); st["credit_streak"] = streak
        for s in out:
            if s["key"] == "credit": s["line"] += f", pace {streak}/{TARGET_DAYS} days" + (" MET" if met else "")
    day = il_day(now)
    if st.get("daily") != day and out:
        ds = day_start(now)
        try:
            tell_owner("\n".join(daily_line(s, ds, (eta_text(s["next"]) if eta_text and s["next"] else "")) for s in out)); st["daily"] = day
        except Exception: pass
    st["lines"] = [s["line"] for s in out]; st["at"] = now
    return out

def main(argv):
    cmd = argv[0] if argv else "lines"
    if cmd == "lines": print("\n".join(lines()) or "no mission status yet (the watchdog writes it)"); return 0
    if cmd == "json": print(json.dumps(load_state(), ensure_ascii=False, indent=1)); return 0
    print(__doc__.splitlines()[0]); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

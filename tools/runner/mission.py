"""#2019 Owner mission: ONE live status line per owner topic, a stall alarm and a daily owner line. A plain script, NO model; the watchdog tick reads the gh cache.
Topics (the owner's three, 4 Dec): credit lane, the 3 repos, dot and Slack. TOPICS lists each topic's issues; add or drop a number there, nothing else.
status line = `<topic>: <pct>% (<done>/<total>), next #n, blocker <none|#n (owner)|#n>, owner <owner|orchestrator>`; written to .runs/mission.json,
printed by `startup.py state`, and pushed to the console in the 'now' state (console_now `mission`). Read by script: `python3 tools/runner/mission.py [lines|json]`.
#2021 stall step (decide_stall, pure): ready work exists, no lane running and no step (issue closed, PR merged, RESULT/VERDICT comment) for STALL_MIN (60) min -> the
watchdog starts the next ready issue of the topic itself (label express) and sends ONE line to the orchestrator (never the owner, #3356); a merge or lane re-arms it. A merged topic issue -> ONE progress line to the orchestrator. No route (the only open work waits for the owner)
-> ONE owner to-do item with a script (the callback `todo`), never a free-text question. A new step re-arms the alarm.
Daily owner line (once per Israel day): done today, next, ETA from eta.py (with its basis; no data -> 'no ETA').
Topic 1 target: spend of the last 24 h within 15 percent of the needed daily pace, 3 days in a row (credit_target, one record a day in the state)."""
import calendar, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))

STALL_MIN = 60
TOLERANCE, TARGET_DAYS = 0.15, 3
# key -> name, issues (the owner's list of 4 Dec), owner = who works the topic when nothing waits for the owner
TOPICS = {
    "credit": {"name": "Credit lane", "issues": [1988, 2005, 2006], "owner": "orchestrator"},
    "repos": {"name": "3 repos", "issues": [796, 797, 1636, 1637, 2011, 2012], "owner": "orchestrator"},
    "dot-slack": {"name": "Dot and Slack", "issues": [1963, 1982, 2008, 2010, 2013, 2014], "owner": "orchestrator"},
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
    try: p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8"); os.replace(tmp, p)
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

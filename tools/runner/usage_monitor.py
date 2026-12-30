"""#1227 usage monitoring from the hook records (.claude/hooks/usage_record.py -> .runs/usage_sessions.jsonl). No model calls.
Pure functions: totals() per role (a session counts by its highest token reading: a Stop line carries the total so far),
unknown_pct(), meter_check() (hook total vs the account week meter), red_alarm() (ONE alarm naming ONE fix), report() (daily page:
top 5, change since yesterday, did the last cut save what it promised), screen() (the one-screen view).
The cut log .runs/usage_cuts.jsonl ({ts, entity, promised_pct}) is appended by record_cut() whenever a cut is made.
Usage: python3 usage_monitor.py [screen|report|alarm|zero [<since, YYYY-MM-DDTHH:MM:SSZ>]]   (zero: the ZERO-TOKEN-RUNS reading, exit 1 over the limit)"""
import json, os, re, sys, time
from pathlib import Path
from usage_entities import NO_MODEL_VIA      # #4870: imported once, not per event

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
UNKNOWN_MAX = 5.0       # % of tokens that may be 'other' (acceptance: under 5%)
DAY = 86400
FIX = {"consumer": "that session loops or carries too much: hand it off and restart it fresh (usage_entities FIX per role)",
       "pace": "slow down for a while (governor.py rule cap <n> --for 6h --reason ..) or let the governor agent decide (gov_agent.py run)"}

def jsonl(name, since=0, runs=None):
    if name == "stats.jsonl":
        from stats import read_events
        return [e for e in read_events((runs or RUNS) / name) if isinstance(e, dict) and e.get("ts", 0) >= since]
    out = []
    try:
        for l in ((runs or RUNS) / name).read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("ts", d.get("at", 0)) >= since: out.append(d)
    except OSError: pass
    return out

def cloud_records(events, since):
    """#1285 pure, no model call: stats.jsonl events -> hook-shaped records for the cloud runs (worker, reviewer, tester, fix, resolve), marked
    proxy. Tokens are RAW (run-minutes x usage_entities.PROXY_TOK_PER_MIN, no model weight): the unit of the hook records. Role '#n worker' etc.,
    never 'other'. Bad events are skipped; nothing raises."""
    try:
        import usage_entities as UE
        ev = [e for e in events or [] if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)) and isinstance(e.get("issue"), int) and isinstance(e.get("event"), str)]
        return [{"ts": int(r["ts"]), "event": "Stop", "session": f"cloud:{r['entity']}:{int(r['ts'])}", "role": r["entity"], "model": r.get("model") or "",
                 "effort": "", "tokens": int(r["minutes"] * UE.PROXY_TOK_PER_MIN), "context": 0, "origin": "cloud", "proxy": True}
                for r in UE.cloud_rows(ev, since) if not r.get("merged") and not r.get("zero") and r.get("minutes", 0) > 0]      # #4829: a 0-token short resume (booked 0) is no record
    except Exception: return []

def merge_cloud(lines, events, since):
    """#1285 pure: hook records + proxy cloud records. An issue that has a hook record (role '#n ...') is not counted again from the stats;
    old proxy records in `lines` are dropped first, so merging twice gives the same totals. The skip is per issue, not per run: any hook record of #n
    drops ALL cloud runs of #n (e.g. a local worker + a cloud reviewer), so the total can come out low, never doubled."""
    hook = [r for r in lines if not r.get("proxy")]
    have = {m.group(1) for r in hook for m in [re.match(r"#(\d+) ", str(r.get("role") or ""))] if m}
    return hook + [r for r in cloud_records(events, since) if str(r["role"]).split(" ")[0][1:] not in have]

def parent_records(since, root=None, runs=None):
    """#4829 no model call: transcripts of the parent folder of the repo (the inspector starts there, outside the repo hooks) -> hook-shaped
    records, one per session: role 'inspector' (its prompt or recorded session id) or 'owner-session' (the owner's own chats), numbers only.
    Nothing raises; a missing folder adds nothing."""
    try:
        import usage_entities as UE
        base = Path(root) if root else UE.projects_root() / re.sub(r"[^A-Za-z0-9]", "-", str(HERE.parent.parent.parent))
        if not base.is_dir(): return []
        g = {}
        for r in UE.transcript_rows(base, since, sessions=UE.control_session_map(runs)):
            a = g.setdefault(r["session"], {"role": str(r["entity"]).split("/")[0], "tokens": 0, "ts": 0, "model": "", "effort": ""})
            a["tokens"] += r["tokens"]
            if r["ts"] >= a["ts"]: a.update(ts=r["ts"], model=r["model"], effort=r["effort"])
        return [{"ts": int(a["ts"]), "event": "Stop", "session": sid, "role": a["role"], "model": a["model"], "effort": a["effort"], "tokens": int(a["tokens"]),
                 "context": 0, "origin": "parent-folder"} for sid, a in g.items() if a["tokens"] > 0]
    except Exception: return []

def records_with_cloud(since=0, runs=None, parent_root=None):
    """#1285 the records every total uses: usage_sessions.jsonl (hooks) + proxy cloud rows from stats.jsonl (+ #4829 the parent-folder sessions the
    hooks never see; a session that has a hook record is not added again). A missing or broken file adds nothing."""
    try: ev = jsonl("stats.jsonl", since - DAY, runs)
    except Exception: ev = []
    hook = jsonl("usage_sessions.jsonl", since, runs)
    seen = {r.get("session") for r in hook}
    return merge_cloud(hook + [r for r in parent_records(since, parent_root, runs) if r["session"] not in seen], ev, since)

# #2051: real tokens per cloud run. A cloud session writes `TOKENS: input=N output=N cache_read=N` (run_tokens.py prints it) in its comment;
# the runner copies the numbers into the run's stats.jsonl line. A run line always has the fields (0 = the session did not report).
RUN_ROLE = {"worker_done": "worker", "fix_done": "fix", "review_pass": "reviewer", "review_fix": "reviewer", "test_pass": "tester", "test_fail": "tester", "resolve_done": "resolver"}   # #4337: a resolve run reports tokens too
TOK_FIELDS = ("input", "output", "cache_read")
_NUM = r"(\d[\d,_.]*)"
_TOK_LINE = re.compile(r"TOKENS\W{0,4}[ \t]*:(.*)$", re.M)       # #2051: the line may be wrapped in `code`, **bold** or a list dash
_TOK_KEY = {"input": re.compile(r"\binput\W*=\W*" + _NUM), "output": re.compile(r"\boutput\W*=\W*" + _NUM), "cache_read": re.compile(r"\bcache[_-]?read\W*=\W*" + _NUM)}

_TOK_MODEL = re.compile(r"\bmodel\W*=\W*(claude-[a-z0-9]+(?:[.-][a-z0-9]+)*(?:\[1m\])?)")   # #5110: the full id the session ran on

def parse_tokens(bodies):
    """Return the last complete TOKENS report with nonzero usage, including its model ID when given.
    Accept wrappers, different field orders, commas and underscores inside numbers, and `cache-read`."""
    found = None
    for b in bodies or []:
        for m in _TOK_LINE.finditer(str(b or "")):
            got = {k: r.search(m.group(1)) for k, r in _TOK_KEY.items()}
            if not all(got.values()): continue
            tokens = {k: int(re.sub(r"[,_.]", "", v.group(1)) or 0) for k, v in got.items()}
            if not any(tokens.values()): continue       # a transcript read with no usage cannot replace a real reading
            found = tokens
            model = _TOK_MODEL.search(m.group(1))
            if model: found["model"] = model.group(1)
    return found

def run_fields(event, tokens=None):
    """pure: the fields a run line carries: role + input/output/cache_read ({} for an event that is not a run end)."""
    role = RUN_ROLE.get(event)
    if not role: return {}
    t = tokens or {}
    return {"role": role, **{k: int(t.get(k) or 0) for k in TOK_FIELDS}, **({"model_id": t["model"]} if t.get("model") else {})}

def token_coverage(events, since=0):
    """pure (#2051): ONE line, how many run lines carry real numbers: 'Token coverage: 166 of 790 runs reported (21%); worker a/b, ...'."""
    runs = [e for e in events if isinstance(e, dict) and e.get("event") in RUN_ROLE and e.get("ts", 0) >= since]
    if not runs: return "Token coverage: no runs"
    got = lambda e: all(isinstance(e.get(k), int) for k in TOK_FIELDS) and sum(e[k] for k in TOK_FIELDS) > 0
    per = []
    for role in ("worker", "fix", "reviewer", "tester", "resolver"):
        r = [e for e in runs if RUN_ROLE[e["event"]] == role]
        if r: per.append(f"{role} {sum(map(got, r))}/{len(r)}")
    n = sum(map(got, runs))
    return f"Token coverage: {n} of {len(runs)} runs reported ({100 * n // len(runs)}%); " + ", ".join(per)

COV_TARGET = 90      # #2051: % of the cloud run lines per role that must carry real numbers, 2 days in a row

def coverage_target(events, now):
    """pure (#2051): ONE line: per role the coverage of the last 24 h / the 24 h before, met when both reach COV_TARGET; NOT met names the runs without tokens. No-model runs (`via`) are left out. Cloud runs only: a local run carries
    a total only (the hooks), so a role with such runs says so instead of failing silently."""
    runs = [e for e in events if isinstance(e, dict) and e.get("event") in RUN_ROLE and now - 2 * DAY <= e.get("ts", 0) <= now and e.get("via") not in NO_MODEL_VIA]
    if not runs: return "Token coverage target: no runs"
    got = lambda e: all(isinstance(e.get(k), int) for k in TOK_FIELDS) and sum(e[k] for k in TOK_FIELDS) > 0
    per, local = [], False
    for role in ("worker", "fix", "reviewer", "tester", "resolver"):
        r = [e for e in runs if RUN_ROLE[e["event"]] == role]
        if not r: continue
        local = local or any(e.get("where") == "local" for e in r)
        day = lambda lo, hi: [e for e in r if lo <= e["ts"] <= hi and e.get("where") != "local"]
        pc = []
        for d in (day(now - DAY, now), day(now - 2 * DAY, now - DAY)):
            pc.append(None if not d else 100 * sum(map(got, d)) // len(d))
        met = all(p is None or p >= COV_TARGET for p in pc) and any(p is not None for p in pc)
        why = ""
        if not met:
            miss = [e for e in day(now - 2 * DAY, now) if not got(e)]
            names = ", ".join(f"#{e.get('issue')} {e['event']}" for e in miss[:3])
            why = f" ({len(miss)} run{'' if len(miss) == 1 else 's'} without tokens: {names})" if miss else " (no cloud runs)"
        per.append(f"{role} {'/'.join('-' if p is None else f'{p}%' for p in pc)} {'met' if met else 'NOT met'}{why}")
    return (f"Token coverage target ({COV_TARGET}% per role, 2 days in a row, cloud runs; today/yesterday): " + ", ".join(per)
            + ("; local runs carry a total only (hooks), so they are not counted" if local else ""))

ZERO_MAX = 2.0     # #4337: % of the run lines that may carry zero tokens

def zero_token_check(events, since=0):
    """pure (#4337): -> (ok, text). A run line with a real model call (not the script pre-check, the API credit or no call at all, `via`, #4884) and zero tokens is a gap:
    over ZERO_MAX percent of the run lines the named check ZERO-TOKEN-RUNS fails and names the runs; never a silent zero."""
    runs = [e for e in events if isinstance(e, dict) and e.get("event") in RUN_ROLE and e.get("ts", 0) >= since and e.get("via") not in NO_MODEL_VIA and e.get("where") != "local"]      # a local run has no cloud comment to carry the line
    zero = [e for e in runs if not all(isinstance(e.get(k), int) for k in TOK_FIELDS) or sum(e[k] for k in TOK_FIELDS) == 0]
    pct = 100.0 * len(zero) / len(runs) if runs else 0.0
    if pct <= ZERO_MAX: return True, f"zero-token runs {len(zero)} of {len(runs)} ({pct:.1f}%, limit {ZERO_MAX:.0f}%)"
    names = ", ".join(f"#{e.get('issue')} {e['event']}" for e in zero[:5])
    return False, (f"ZERO-TOKEN-RUNS: {len(zero)} of {len(runs)} run lines ({pct:.0f}%) had a model call and no tokens (limit {ZERO_MAX:.0f}%): {names}. "
                   "Fix: the session must put the run_tokens.py TOKENS line in its comment (runner.TOKEN_NOTE in its prompt)")

def kpi(events, hist, now):
    """pure (#4337): week points (the account week meter, usage_hist) over the merged PRs of the last 7 days: -> {points, merged, game, per_merge, per_game}.
    A game PR = a `merged` stat line with area game (runner.pr_area). per_game = all the week's points / the game PRs."""
    pts = week_burn(hist, now, 7 * DAY)
    mg = [e for e in events if isinstance(e, dict) and e.get("event") == "merged" and now - 7 * DAY <= e.get("ts", 0) <= now]
    game = [e for e in mg if e.get("area") == "game"]
    return {"points": pts, "merged": len(mg), "game": len(game),
            "per_merge": pts / len(mg) if pts is not None and mg else None, "per_game": pts / len(game) if pts is not None and game else None}

def kpi_line(k):
    """pure (#4337): the ONE dashboard line."""
    if k["per_merge"] is None: return "Week points per merged PR: no data yet (needs two week-meter samples and a merged PR in 7 days)"
    g = f"per merged game PR: {k['per_game']:.1f} ({k['game']} game PRs)" if k["per_game"] is not None else "per merged game PR: no game PR merged"
    return f"Week points per merged PR: {k['per_merge']:.1f} ({k['points']:.1f} points, {k['merged']} PRs); {g}"

def token_report(events, since=0):
    """pure: stats events -> text lines: tokens per merged issue (input+output+cache_read of all its runs), and per role: runs, cache-read share,
    average context (input + cache_read per run). Runs that reported 0 tokens are left out of the averages."""
    runs = [e for e in events if isinstance(e, dict) and e.get("event") in RUN_ROLE and e.get("ts", 0) >= since and all(isinstance(e.get(k), int) for k in TOK_FIELDS)]
    runs = [e for e in runs if sum(e[k] for k in TOK_FIELDS) > 0]
    merged = {e["issue"] for e in events if isinstance(e, dict) and e.get("event") == "merged" and e.get("ts", 0) >= since}
    per = {}
    for e in runs: per[e["issue"]] = per.get(e["issue"], 0) + sum(e[k] for k in TOK_FIELDS)
    got = [per[n] for n in merged if n in per]
    out = [f"Tokens per merged issue: {sum(got) / len(got) / 1000:.0f}k avg over {len(got)} issues" if got else "Tokens per merged issue: no data"]
    for role in ("worker", "fix", "reviewer", "tester", "resolver"):
        r = [e for e in runs if e["role"] == role]
        if not r: continue
        tot = sum(sum(e[k] for k in TOK_FIELDS) for e in r) or 1
        out.append(f"  {role}: {len(r)} runs, cache-read {100 * sum(e['cache_read'] for e in r) / tot:.0f}%, avg context {sum(e['input'] + e['cache_read'] for e in r) / len(r) / 1000:.0f}k, {tot / len(r) / 1000:.0f}k tok per run")
    return out

def proxy_tokens(lines):
    return sum(t for _, t in session_tokens([r for r in lines if r.get("proxy")]).values())

def session_tokens(lines):
    """pure: records -> {session: (role, tokens)}; tokens = the largest reading of the session (readings only grow)."""
    s = {}
    for r in lines:
        sid = r.get("session") or "?"
        role, tok = s.get(sid, (r.get("role") or "other", 0))
        s[sid] = (r.get("role") or role, max(tok, r.get("tokens") or 0))
    return s

def week_burn(hist, now, span=DAY):
    """pure: usage_hist samples ({at, week}) -> points the week meter rose over the last `span` s (a drop = reset, ignored); None when < 2 samples."""
    rows = sorted((h for h in hist if isinstance(h.get("week"), (int, float)) and now - span <= h.get("at", 0) <= now), key=lambda h: h["at"])
    if len(rows) < 2: return None
    return sum(max(0, b["week"] - a["week"]) for a, b in zip(rows, rows[1:]))

def totals(lines):
    """pure: -> {role: tokens}."""
    t = {}
    for role, tok in session_tokens(lines).values(): t[role] = t.get(role, 0) + tok
    return t

def unknown_pct(t):
    tot = sum(t.values())
    return 100.0 * sum(v for k, v in t.items() if k in ("other", "", "unknown")) / tot if tot else 0.0

def meter_check(t, week_burn, proxy=0):
    """pure: hook total vs the week meter movement over the same period -> (ok, text). The meter moved but no token was recorded = the
    hooks are silent; unknown share over the limit = attribution is broken. Both name a fix."""
    tot, u = sum(t.values()), unknown_pct(t)
    if week_burn and week_burn > 0.5 and tot == 0:
        return False, f"week meter moved {week_burn:.1f}% but the hooks recorded 0 tokens. Fix: check .claude/settings.json hooks and OREN_USAGE_HOOKS"
    if u >= UNKNOWN_MAX:
        return False, f"{u:.1f}% of the tokens are 'unknown' (limit {UNKNOWN_MAX:.0f}%). Fix: record the control session ids (recover.record_session)"
    per = f", {tot / week_burn / 1000:.0f}k tokens per week-%" if week_burn and week_burn > 0 else ""
    est = f", {100.0 * proxy / tot:.0f}% estimated (proxy: cloud run-minutes x 20k, in raw tokens like the hook records)" if proxy and tot else ""
    return True, f"{tot / 1000:.0f}k tokens{est}, unknown {u:.1f}%{per}"

def red_alarm(t, gv=None):
    """pure: -> ONE alarm text or None: the week pace over sustainable. #1513: the per-role share limits are NOT checked here (the recorded tokens
    are the PC hooks only, so cloud runs were missing and the orchestrator looked like 60%); they live in usage_entities.alarms (cloud included, model weighted)."""
    wp = (gv or {}).get("week_projected")
    if wp is not None and wp >= 100: return f"RED the week is projected at {wp:.0f}% before the reset. Fix: {FIX['pace']}"
    return None

def record_cut(entity, promised_pct, now=None):
    """append one cut: `entity` was cut and promised to save `promised_pct` points of the recorded tokens."""
    try:
        RUNS.mkdir(exist_ok=True)
        with open(RUNS / "usage_cuts.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"ts": int(now or time.time()), "entity": entity, "promised_pct": promised_pct}) + "\n")
    except OSError: pass

def shares(t):
    tot = sum(t.values()) or 1
    return {k: 100.0 * v / tot for k, v in t.items()}

def report(lines, cuts, now=None, events=None):
    """pure: the daily one-page text from all records of the last 48 h. events (#2051): stats.jsonl events -> the real-token lines."""
    now = now or time.time()
    today = totals([r for r in lines if r.get("ts", 0) >= now - DAY])
    before = totals([r for r in lines if now - 2 * DAY <= r.get("ts", 0) < now - DAY])
    st, sb = shares(today), shares(before)
    out = ["USAGE DAILY (PC hooks + cloud run-minute proxy records, #1285)", "Top 5:"]
    for role, p in sorted(st.items(), key=lambda kv: -kv[1])[:5]:
        out.append(f"  {role}: {p:.0f}% ({today[role] / 1000:.0f}k tok), change since yesterday {p - sb.get(role, 0):+.0f} pts")
    if not st: out.append("  no records")
    if cuts:
        c = max(cuts, key=lambda c: c["ts"])
        pre = totals([r for r in lines if c["ts"] - DAY <= r.get("ts", 0) < c["ts"]]); post = totals([r for r in lines if r.get("ts", 0) >= c["ts"]])
        got = shares(pre).get(c["entity"], 0) - shares(post).get(c["entity"], 0)
        out.append(f"Last cut ({c['entity']}): promised {c['promised_pct']:.0f} pts, saved {got:.0f} pts -> {'YES' if got >= 0.8 * c['promised_pct'] else 'NO'}")
    else: out.append("Last cut: none recorded")
    if events is not None: out += [token_coverage(events, now - 7 * DAY), coverage_target(events, now), zero_token_check(events, now - DAY)[1]] + token_report(events, now - 7 * DAY)
    return "\n".join(out)

def screen(gv, hist, running, waiting, plan, now=None, split=""):
    """pure: the one screen. gv = governor.json, hist = usage_hist samples, running = [names], waiting = int, plan = (x, y) or None,
    split = usage_split.sentence (#1306: system / owner's other sessions on this PC / unexplained; '' = none yet)."""
    now = now or time.time()
    W, reset = gv.get("week_pct"), gv.get("week_reset")
    rows = [h for h in hist if isinstance(h.get("week"), (int, float)) and now - h.get("at", 0) <= 3 * 3600]
    rate = None
    if len(rows) >= 2:
        rows.sort(key=lambda h: h["at"]); span = (rows[-1]["at"] - rows[0]["at"]) / 3600
        if span > 0 and rows[-1]["week"] >= rows[0]["week"]: rate = (rows[-1]["week"] - rows[0]["week"]) / span
    allowed = (100 - W) / ((reset - now) / 3600) if W is not None and reset and reset > now else None
    out_day = "-"
    if W is not None and rate:
        out_day = "after the reset" if reset and W + rate * (reset - now) / 3600 < 100 else time.strftime("%a %d %b %H:%M", time.localtime(now + (100 - W) / rate * 3600))
    f = lambda v, u="": "-" if v is None else f"{v:.1f}{u}"
    return "\n".join([f"Week used: {f(W, '%')}", f"Use per hour: {f(rate, '%/h')} (the week allows {f(allowed, '%/h')})",
                      f"Runs out: {out_day}", f"Running now: {', '.join(running) if running else 'nothing'}",
                      f"Waiting for the owner: {waiting}", f"Plan step: {f'{plan[0]}/{plan[1]}' if plan else '-'}"] + ([split] if split else []))

def tick(tell=print, log=print, now=None, alarm=None):
    """Watchdog hook (from usage_tick, every 30 min): the red alarm (once per 3 h), the daily page .runs/usage_daily.txt (once a day),
    the checked total. Never raises, never calls a model."""
    now = now or time.time()
    try:
        from token_settlement import settle
        try:
            if said := settle(RUNS, now=now): log(said)      # #4884: late runs booked, and the reads GitHub refused
        except Exception as e: log(f"token settlement: {e!r}")
        lines = records_with_cloud(now - 2 * DAY)
        t = totals([r for r in lines if r.get("ts", 0) >= now - DAY])
        st = _read("usage_monitor.json", {})
        ok, why = meter_check(t, week_burn(jsonl("usage_hist.jsonl", now - DAY), now), proxy_tokens([r for r in lines if r.get("ts", 0) >= now - DAY]))
        zok, zwhy = zero_token_check(jsonl("stats.jsonl", now - DAY), now - DAY)      # #4337
        a = red_alarm(t, _read("governor.json", {})) or (None if ok else "RED hooks: " + why) or (None if zok else zwhy)
        if a and now - st.get("alarm_at", 0) >= 3 * 3600:
            st["alarm_at"] = now
            if alarm: alarm("USAGE-HOOKS", "", "ALARM (usage): " + a)
            else: tell("ALARM (usage): " + a)
        if now - st.get("daily_at", 0) >= DAY:
            st["daily_at"] = now; (RUNS / "usage_daily.txt").write_text(report(lines, jsonl("usage_cuts.jsonl"), now, jsonl("stats.jsonl", now - 7 * DAY)), encoding="utf-8")
        RUNS.mkdir(exist_ok=True); (RUNS / "usage_monitor.json").write_text(json.dumps(st), encoding="utf-8")
    except Exception as e: log(f"usage monitor: {e!r}")

def _read(name, default):
    try: return json.loads((RUNS / name).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def _split_text():
    try:
        import usage_split; return usage_split.sentence(usage_split.load(RUNS))
    except Exception: return ""

def live_screen(now=None):
    """reads the local files only (governor.json, usage_hist, freeze.json for what runs, owner_todo.json, plan.json {step, total})."""
    gv, plan = _read("governor.json", {}), _read("plan.json", {})
    todo = _read("owner_todo.json", {})
    items = todo.get("items", todo) if isinstance(todo, dict) else todo
    waiting = sum(1 for i in (items.values() if isinstance(items, dict) else items) if isinstance(i, dict) and i.get("status") == "open")
    running = sorted(f"#{k}" for k in _read("freeze.json", {}))
    return screen(gv, jsonl("usage_hist.jsonl"), running, waiting, (plan["step"], plan["total"]) if "step" in plan and "total" in plan else None, now,
                  split=_split_text())

if __name__ == "__main__":
    cmd, now = (sys.argv[1] if len(sys.argv) > 1 else "screen"), time.time()
    if cmd == "zero":      # #4884: the live reading of ZERO-TOKEN-RUNS; the raw stats.jsonl keeps the zeros of rows that were booked later
        from stats import _epoch
        ok, why = zero_token_check(jsonl("stats.jsonl"), _epoch(sys.argv[2]) if len(sys.argv) > 2 else now - DAY)
        print(why); sys.exit(0 if ok else 1)
    lines = records_with_cloud(now - 2 * DAY)
    if cmd == "report": print(report(lines, jsonl("usage_cuts.jsonl"), now, jsonl("stats.jsonl", now - 7 * DAY)))
    elif cmd == "alarm":
        t = totals([r for r in lines if r.get("ts", 0) >= now - DAY]); print(red_alarm(t, _read("governor.json", {})) or "no alarm")
        print(meter_check(t, week_burn(jsonl("usage_hist.jsonl", now - DAY), now), proxy_tokens([r for r in lines if r.get("ts", 0) >= now - DAY]))[1])
    else: print(live_screen(now))

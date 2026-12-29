"""#708 usage per entity: who burns the budget. Builds the daily table .runs/usage_by_entity.json ({day, rows, attention, at}) from
  - local Claude Code transcripts (~/.claude/projects/<cwd>/<session>.jsonl + <session>/subagents/agent-*.jsonl): ONLY the numeric
    usage fields, model, effort and timestamp are read; message content is never stored or printed (the first user prompt is only
    compared with the known control prompts, equality/prefix, to tell which control session it is);
  - headless `claude -p` calls: record_headless() appends one numeric line to .runs/usage_headless.jsonl;
  - cloud runs: no token data on the PC, so run-minutes from .runs/stats.jsonl (rows marked proxy).
Units = "Sonnet-equivalent tokens" (WEIGHTS are priors). Share of the week = share of the day x the week-% burned in the period
(.runs/usage_hist.jsonl `week`). Alarms: alarms() (pure), sent by the watchdog's usage_tick; at most once per entity per 3 h.
Usage: python usage_entities.py [--write]"""
import json, os, re, sys, time
from pathlib import Path

NO_MODEL_VIA = ("credit", "script", "none", "codex")      # #6174 codex = a review or test on Codex's plan; #2875 API credit, script pre-check; #4884 none = the runner wrote the run line without a model call (auto-resume, a failed start)

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
OUT_NAME = "usage_by_entity.json"
WEIGHTS = {"sonnet": 1.0, "opus": 2.0, "haiku": 0.05, "fable": 4.0}   # priors, unverified
CACHE_READ_W = 0.1            # a cache read costs about a tenth of a fresh input token
PROXY_TOK_PER_MIN = 20000     # prior: a cloud run-minute counted as this many tokens (before the model weight)
CONTROL = ("orchestrator", "inbox", "inspector", "executor")
ALARM_EVERY_H = 3
MIN_PREFIX = 20               # a first prompt shorter than this never matches as a prefix of a known prompt
LIMITS = {"orchestrator": 15.0, "control": 10.0, "governor": 3.0}   # % of the day
ISSUE_WEEK_LIMIT = 5.0                                              # % of the week, one issue
SOFT = "the limit is soft: nothing is stopped or delayed"     # #1353
HANDOFF_FIX = "it hands off and restarts fresh at the next quiet moment (automatic, no action needed) and keeps serving the owner, express/P0 items and merges until then"
FIX = {"orchestrator": "shorten its turns / cut polling loops, hand work to the runner; " + HANDOFF_FIX,
       "control": "check what that session loops on; " + HANDOFF_FIX,
       "governor": "run the governor step less often",
       "issue": "split the issue or check for a fix loop (review rounds); park it if it keeps failing"}

def other_account(model):
    """#6455 pure: True for a model of another account (Codex, ...): its runs use none of the Claude quota. No model named = Claude."""
    m = (model or "").lower()
    return bool(m) and not any(k in m for k in (*WEIGHTS, "claude"))

def weight(model):
    m = (model or "").lower()
    return next((w for k, w in WEIGHTS.items() if k in m), 1.0)

def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0

def cache_parts(u):
    """#2396 pure: a usage dict -> (cache read tokens, prompt tokens = fresh input + cache writes + cache reads), plain counts."""
    u = u or {}
    cr = _num(u.get("cache_read_input_tokens"))
    return cr, _num(u.get("input_tokens")) + _num(u.get("cache_creation_input_tokens")) + cr

def usage_tokens(u):
    """Pure: a usage dict -> weighted-by-kind token count (numbers only)."""
    u = u or {}
    return _num(u.get("input_tokens")) + _num(u.get("output_tokens")) + _num(u.get("cache_creation_input_tokens")) \
        + CACHE_READ_W * _num(u.get("cache_read_input_tokens"))

_warned = []
def known_prompts():
    try:
        import recover as RC
        return {"inbox": RC.INBOX_PROMPT, "orchestrator": RC.ORCH_PROMPT, "inspector": RC.INSPECTOR_PROMPT, "executor": RC.EXECUTOR_PROMPT}
    except Exception as e:
        if not _warned: _warned.append(1); print(f"usage_entities: cannot read the control prompts from recover.py ({e!r}); control sessions count as 'other'", file=sys.stderr)
        return {}

HANDOFF_RE = re.compile(r"(?:^|\n)\s*Read your handoff \(python .*? show (\w+)\), say in one line that you restarted from it, and continue as the \1\.\s*")

OWNER_TASK_RE = re.compile(r"Owner task: .*?\(issue #(\d+); branch lane/\1;", re.S)

INTAKE_RE = re.compile(r"/(?:[\w-]+:)?grill-me issue #(\d+)\b")
# #4116: the transcript stores a slash command as command tags, not as typed text
INTAKE_TAGS_RE = re.compile(r"<command-name>\s*/(?:[\w-]+:)?grill-me\s*</command-name>\s*<command-args>\s*issue #(\d+)\b")

def classify(first_prompt, known):
    """Pure: the first user prompt -> a control session name or 'other' (equality or prefix only). #955: a restart prompt starts with
    the handoff line (recover.HANDOFF_LINE), which names the role itself; without it the rest is compared as before."""
    p = (first_prompt or "").strip()
    ot = OWNER_TASK_RE.match(p[:20000])     # #2654: an owner worker's first message (owner_task.spawn_cmd) names its issue: its own entity; #4018: the marker follows the whole task text, so no 400-char cut
    if ot: return f"owner-task-{ot.group(1)}"
    it = INTAKE_RE.match(p) or INTAKE_TAGS_RE.search(p[:2000])                 # #4018: an intake window (watchdog: first message is the grill-me command for an issue)
    if it: return f"intake-{it.group(1)}"
    m = HANDOFF_RE.search(p[:2000])      # #955: a reminder/wrapper block may stand before the handoff line
    if m:
        if m.group(1) in CONTROL: return m.group(1)
        p = p[m.end():].strip()
    for name, k in known.items():
        k = k.strip()
        if p and (p == k or p.startswith(k) or (len(p) >= MIN_PREFIX and k.startswith(p))): return name
    return "other"

OWNER_SESSION = "owner-session"      # #4829: a session of the owner's own from the parent folder of the repo (not a control prompt)
PARENT_NAME = HERE.parent.parent.parent.name.lower()      # the folder that holds the checkouts (a, wt-<n>); an env override is not needed
APPROVER_RE = re.compile(r"^PR\d+ approver$")

def rollup(entity):
    """#4829 pure: 'PR12 approver' (one estimate row per approver run, #4804) -> 'approver', so the approver shows as ONE line; any other entity unchanged."""
    return "approver" if APPROVER_RE.match(str(entity or "")) else entity

def parent_cwd(cwd):
    """#4829 pure: True when cwd is the parent folder of the repo checkouts (the inspector starts there: recover.control_argv uses Path(mc).parent)."""
    return _norm_cwd(cwd).rsplit("/", 1)[-1] == PARENT_NAME

def _norm_cwd(c):
    return str(c or "").replace("\\", "/").rstrip("/").lower()

def terminal_hints(terminals):
    """#955 pure: live herdr terminals -> {cwd: control role} for a cwd that belongs to exactly ONE control role (a tab label
    like 'Oren control / inspector', a name or --remote-control, via recover.control_role). A cwd shared by two roles is left out."""
    try:
        import recover as RC
    except Exception: return {}
    seen = {}
    for t in terminals or []:
        if not isinstance(t, dict) or t.get("state", "live") != "live": continue
        c, r = _norm_cwd(t.get("cwd")), RC.control_role(t)
        if c and r: seen.setdefault(c, set()).add(r)
    return {c: next(iter(rs)) for c, rs in seen.items() if len(rs) == 1}

def control_session_map(runs=None):
    """#955 pure-ish: .runs/control_sessions.json -> {session id: role}. Every start of a role is recorded (recover.record_session keeps a
    history), so an old session of a role is still known; the transcript file name is the session id (--session-id)."""
    try: d = json.loads((Path(runs or RUNS) / "control_sessions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    out = {}
    for role, v in (d.items() if isinstance(d, dict) else ()):
        if role not in CONTROL or not isinstance(v, dict): continue
        for sid in [*(v.get("history") or []), v.get("session")]:
            if isinstance(sid, str) and sid: out[sid] = role
    return out

def attribution_on():
    """#955: config.toml `usage_attribution` (default true); false = the old attribution only (first prompt, --name, tab/cwd hints)."""
    try:
        import localcfg
        return bool(localcfg.load(HERE).get("usage_attribution", True))   # #1837
    except Exception: return True

def classify_session(first_prompt, known, title="", cwd="", hints=None, sid="", sessions=None):
    """#955 pure: a session's control name by its first prompt (classify), else by its --name / custom title ('oren-inspector'),
    else by its cwd matching a live control tab (hints). Anything else is 'other'."""
    r = (sessions or {}).get(sid) or classify(first_prompt, known)
    if r != "other": return r
    for role in CONTROL:
        if re.sub(r"-\d{4}-\d{4}$", "", re.sub("^o" "ren-", "", (title or "").strip().lower())) == role: return role
    n = local_issue(cwd)
    if n: return f"#{n} local"
    h = (hints or {}).get(_norm_cwd(cwd))
    if h: return h
    return OWNER_SESSION if parent_cwd(cwd) else "other"      # #4829: an owner chat from the parent folder is never mixed with a factory role

def local_issue(cwd):
    """#955 pure: a local worker/reviewer window runs in worktree wt-<n> -> n (int), else None."""
    m = re.search(r"/wt-(\d+)(?:/|$)", _norm_cwd(cwd))
    return int(m.group(1)) if m else None

def _first_text(msg):
    c = (msg or {}).get("content")
    if isinstance(c, str): return c
    if isinstance(c, list):
        for b in c:
            if isinstance(b, dict) and isinstance(b.get("text"), str): return b["text"]
    return ""

def parse_transcript(path):
    """-> (first user prompt text [for classify only, never stored], [ {ts, model, effort, tokens} ]); one row per message.id."""
    first, rows, _ = parse_meta(path)
    return first, rows

def parse_meta(path, skip_meta=None):
    """-> (first prompt, rows, {title, cwd}); title = the session --name (custom-title / agent-name line), cwd = its first cwd."""
    first, seen, rows, meta = None, set(), [], {"title": "", "cwd": ""}
    skip_meta = attribution_on() if skip_meta is None else skip_meta
    try: lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: return "", [], meta
    for l in lines:
        try: d = json.loads(l)
        except ValueError: continue
        if not isinstance(d, dict): continue
        if not meta["cwd"] and isinstance(d.get("cwd"), str): meta["cwd"] = d["cwd"]
        if d.get("type") in ("custom-title", "agent-name"):
            t = d.get("customTitle") or d.get("agentName")
            if isinstance(t, str): meta["title"] = t
        if d.get("type") == "user" and first is None:
            if skip_meta and d.get("isMeta"): continue      # #955: a hook/command meta line is not the prompt
            first = _first_text(d.get("message"))
        if d.get("type") != "assistant": continue
        m = d.get("message") or {}
        mid = m.get("id")
        if mid is not None:
            if mid in seen: continue
            seen.add(mid)
        rows.append({"ts": _ts(d.get("timestamp")), "model": m.get("model") or "", "effort": d.get("effort") or "", "tokens": usage_tokens(m.get("usage")),
                     **dict(zip(("cache_read", "prompt"), cache_parts(m.get("usage"))))})      # #2396
    return first or "", rows, meta

def _ts(v):
    if isinstance(v, (int, float)): return float(v)
    try:
        import calendar
        return float(calendar.timegm(time.strptime(str(v)[:19], "%Y-%m-%dT%H:%M:%S")))
    except Exception: return 0.0

def transcript_rows(root, since, known=None, hints=None, sessions=None, attribution=None):
    """All transcripts under root (a ~/.claude/projects folder or its parent) -> [ {entity, model, effort, tokens, ts} ] newer than since."""
    known, out = known if known is not None else known_prompts(), []
    on = attribution_on() if attribution is None else attribution
    sessions = (sessions if sessions is not None else control_session_map()) if on else {}
    for f in Path(root).rglob("*.jsonl"):
        if f.parent.name == "subagents": continue
        try:
            if f.stat().st_mtime < since: continue
        except OSError: continue
        first, rows, meta = parse_meta(f, on)
        ent = classify_session(first, known, meta["title"], meta["cwd"], hints, f.stem, sessions)
        iss = {"issue": local_issue(meta["cwd"])} if ent.startswith("#") else {}
        out += [{**r, "entity": ent, "session": f.stem, **iss} for r in rows]
        for sf in (f.parent / f.stem / "subagents").glob("agent-*.jsonl") if (f.parent / f.stem / "subagents").is_dir() else ():
            meta = {}
            try: meta = json.loads(sf.with_suffix(".meta.json").read_text(encoding="utf-8"))
            except Exception: pass
            _, srows = parse_transcript(sf)
            kind = re.sub(r"[^A-Za-z0-9_-]", "", str(meta.get("agentType") or "agent"))[:30]
            out += [{**r, "model": r["model"] or str(meta.get("model") or ""), "entity": f"{ent}/sub:{kind}", "session": f.stem, **iss} for r in srows]
    return [r for r in out if r["ts"] >= since]

def record_headless(entity, model, usage=None, cost=None, now=None):
    """Append one numeric line for a `claude -p --output-format json` call (never raises)."""
    try:
        RUNS.mkdir(exist_ok=True)
        with open(RUNS / "usage_headless.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": int(now or time.time()), "entity": entity, "model": model or "", "tokens": usage_tokens(usage),
                                **dict(zip(("cache_read", "prompt"), cache_parts(usage))), "cost": _num(cost)}) + "\n")
    except Exception: pass

def log_start(entity, model="", now=None):
    """#1482: every headless `claude -p` start logs its caller: one line {ts, entity, model, by} in .runs/headless_starts.jsonl
    (`by` = the program that made the call, e.g. watchdog.py). So a background start that shows up in the usage report is traced
    to who started it, also when the call has no JSON usage to record. Never raises; no prompt text is stored."""
    try:
        RUNS.mkdir(exist_ok=True)
        with open(RUNS / "headless_starts.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": int(now or time.time()), "entity": entity, "model": model or "", "by": os.path.basename(sys.argv[0] or "")}) + "\n")
    except Exception: pass

def unwrap(stdout, entity, model="", now=None):
    """For a `claude -p --output-format json` call: record its numeric usage / total_cost_usd for `entity` and return the reply
    text. Output that is not that JSON (an older claude, a fake in a test) comes back unchanged. Never raises."""
    try:
        d = json.loads(stdout)
        if not isinstance(d, dict) or "result" not in d: return stdout
    except (ValueError, TypeError): return stdout
    record_headless(entity, model, d.get("usage"), d.get("total_cost_usd"), now)
    r = d.get("result")
    return r if isinstance(r, str) else ""

def _jsonl(name, since=0):
    if name == "stats.jsonl":
        from stats import read_events
        return [e for e in read_events(RUNS / name) if isinstance(e, dict) and e.get("ts", 0) >= since]
    out = []
    try:
        for l in (RUNS / name).read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("ts", d.get("at", 0)) >= since: out.append(d)
    except OSError: pass
    return out

def headless_rows(since):
    return [{"entity": str(d.get("entity")), "model": d.get("model", ""), "effort": "", "tokens": _num(d.get("tokens")), "ts": d["ts"],
             "cache_read": _num(d.get("cache_read")), "prompt": _num(d.get("prompt"))}
            for d in _jsonl("usage_headless.jsonl", since)]

RESOLVE_CAP_MIN = 40      # #1654: = conflicts.RESOLVE_WAIT_MIN, the most a resolve round counts as running

def run_units(e, model):
    """Pure (#2875): the REAL tokens a run line carries (#2051, input + output + cache reads at their weight), x the model weight; 0 = not reported."""
    return usage_tokens({"input_tokens": e.get("input"), "output_tokens": e.get("output"), "cache_read_input_tokens": e.get("cache_read")}) * weight(model)

SHORT_RUN_MIN = 1.0      # #4804: a run this short that reported 0 tokens never ran (a resume start that stopped at once)

def cloud_rows(events, since, approvers=None):
    """Pure: stats.jsonl events -> rows for the cloud runs. start->worker_done = worker, worker_done->review_* = reviewer,
    review_fix->fix_done (or worker_done) = fix, review_pass->test_* = tester (Sonnet, Opus at T3), resolve->next event = resolve. A row: {entity '#n worker|reviewer|fix',
    issue, model, minutes, tokens (units, model weight included), proxy, measured, merged}. #2875: a run that reported its tokens counts them
    (measured); one that did not counts the median of the measured runs of its role, and by run-minutes only when the role has none. A review that
    ran on the API credit or was the script pre-check (`via`) used no plan: no row. #4804: a run of SHORT_RUN_MIN or less that reported 0 tokens
    (the keys are there, all 0) is booked as 0 and is not a median sample; a run with no token keys keeps the median. `approvers` = review_log
    lines: each kind "approver" line is booked with the real tokens of its approver_done row (#4840), else at the reviewer median, `estimate` True."""
    per, out = {}, []
    for e in sorted((e for e in events if isinstance(e, dict) and "ts" in e and "issue" in e), key=lambda e: e["ts"]):
        n, ev, ts = e["issue"], e.get("event"), e["ts"]
        st = per.setdefault(n, {"at": None, "role": None, "model": "sonnet"})
        mdl = e.get("model") or st["model"]
        def close(role, model=None):
            m = model or mdl
            real = run_units(e, m)      # #4337: a resolve run reports tokens too
            timed = st["at"] is not None and ts > st["at"]
            if ts >= since and e.get("via") not in NO_MODEL_VIA and not other_account(m) and (timed or real):
                mins = (ts - st["at"]) / 60 if timed else 0.0
                zero = not real and mins <= SHORT_RUN_MIN and any(k in e for k in ("input", "output", "cache_read"))
                if role == "resolve": mins = min(mins, RESOLVE_CAP_MIN)      # #1654: no resolve run is booked as a long block (a watchdog round has no end event: capped at its wait)
                out.append({"entity": f"#{n} {role}", "issue": n, "model": m, "effort": "", "minutes": round(mins, 2),
                            "tokens": 0 if zero else real or mins * PROXY_TOK_PER_MIN * weight(m), "proxy": True, "measured": bool(real), "role": role, "ts": ts,
                            **({"zero": True} if zero else {})})
            st["at"] = None
        if st["role"] == "resolve" and st["at"] is not None and ev not in ("start", "resolve"): close("resolve")   # #1220: a resolve round ends at its resolve_done (#1654) or the next event
        if ev == "start": st.update(at=ts, role="worker", model=mdl)
        elif ev == "resolve": st.update(at=ts, role="resolve")
        elif ev == "worker_done": close(st["role"] or "worker"); st.update(at=ts, role="reviewer")
        elif ev == "fix_done": close("fix"); st.update(at=ts, role="reviewer")      # #2875: the fix round was booked as review time before
        elif ev in ("review_pass", "review_fix"):
            close("reviewer", e.get("review_model") or "opus")            # #1220: the reviewer is Opus; #1340: the event names the real model (old rows: Opus)
            st.update(at=ts, role="fix" if ev == "review_fix" else "tester")     # a PASS is followed by the tester (T1+) until test_pass/test_fail
        elif ev in ("test_pass", "test_fail"): close("tester", e.get("tester_model") or ("opus" if e.get("level") == "T3" else "sonnet")); st.update(role=None)   # #1654: the tester's own model, never the worker's
        elif ev in ("merged", "parked", "blocked", "test_skip"): st["at"] = None
        if ev == "merged" and ts >= since: out.append({"entity": f"#{n} merged", "issue": n, "model": mdl, "effort": "", "minutes": 0, "tokens": 0, "proxy": True, "ts": ts, "merged": 1})
    seen = {}
    for r in out:
        if r.get("measured"): seen.setdefault(r["role"], []).append(r["tokens"])
    for r in out:
        v = seen.get(r.get("role"))
        if v and not r.get("measured") and not r.get("zero"): r["tokens"] = sorted(v)[len(v) // 2]
    rv = seen.get("reviewer")
    med = sorted(rv)[len(rv) // 2] if rv else None
    done = [d for d in (approvers or []) if d.get("kind") == "approver_done" and isinstance(d.get("tokens"), dict)]
    for d in (approvers or []):
        if d.get("kind") != "approver" or d.get("ts", 0) < since: continue
        got = next((x for x in done if x.get("pr") == d.get("pr") and x.get("head") == d.get("head") and x.get("ts", 0) >= d.get("ts", 0)), None)
        real = run_units(got["tokens"], "opus") if got else 0      # #4840: the approver's own TOKENS line (its approver_done row)
        if got: done.remove(got)
        if not real and med is None: continue
        out.append({"entity": f"PR{d.get('pr')} approver", "issue": None, "model": "opus", "effort": "", "minutes": 0, "tokens": real or med, "proxy": True,
                    "measured": bool(real), "estimate": not real, "role": "approver", "ts": d["ts"]})      # #4804: no token record = the reviewer median, an estimate
    return out

def week_burn(hist, now, hours=24):
    """Pure: week-% burned in the last `hours` from usage_hist samples with a `week` field (a reset inside the period: last value)."""
    ws = [(h["at"], h["week"]) for h in hist if isinstance(h.get("week"), (int, float)) and h.get("at", 0) >= now - hours * 3600]
    if len(ws) < 2: return None
    ws.sort(); d = ws[-1][1] - ws[0][1]
    return d if d >= 0 else ws[-1][1]

def build(rows, wk, day="", now=None):
    """Pure: raw rows -> the table. Rows are grouped by (entity, model, effort); shares are of the day's total units
    (units = tokens x model weight; proxy rows already carry their weight); week share = day share x wk (None when wk unknown)."""
    now = now or time.time()
    rows = [r for r in rows if not other_account(r.get("model"))]      # #6455
    units = lambda r: r["tokens"] * (1.0 if r.get("proxy") else weight(r["model"]))
    tot = sum(units(r) for r in rows) or 1.0
    g = {}
    for r in rows:
        k = (rollup(r["entity"]), r.get("model") or "", r.get("effort") or "")      # #4829: one approver line
        a = g.setdefault(k, {"entity": k[0], "model": k[1], "effort": k[2], "tokens": 0.0, "minutes": 0.0, "units": 0.0, "runs": 0,
                             "merged": 0, "proxy": bool(r.get("proxy")), "issue": r.get("issue")})
        a["tokens"] += r["tokens"]; a["minutes"] += r.get("minutes", 0) or 0; a["units"] += units(r)
        a["runs"] += 0 if r.get("merged") else 1; a["merged"] += r.get("merged", 0)
    out, iw = [], {}      # iw: an issue's whole week share (all its rows), the base of "merged PRs per 1% of the week"
    for a in g.values():
        if a["issue"] is not None and wk is not None: iw[a["issue"]] = iw.get(a["issue"], 0.0) + 100 * a["units"] / tot * wk / 100
    for a in sorted(g.values(), key=lambda a: -a["units"]):
        day_pct = 100 * a["units"] / tot
        wk_pct = None if wk is None else day_pct * wk / 100
        out.append({"entity": a["entity"], "model": a["model"], "effort": a["effort"], "tokens": round(a["tokens"]),
                    **({"minutes": round(a["minutes"], 1), "proxy": True} if a["proxy"] else {}),
                    "issue": a["issue"], "day_pct": round(day_pct, 2), "week_pct": None if wk_pct is None else round(wk_pct, 3),
                    "runs": a["runs"], "merged_per_week_pct": round(a["merged"] / iw[a["issue"]], 2) if a["merged"] and iw.get(a["issue"]) else None})
    return out

def by_session(rows, wk):
    """Pure (#850): -> {session_id: {entity, day_pct, week_pct}}: a session's units / the day's total units (same units as build);
    week_pct = day_pct x wk / 100, None when wk is unknown. Rows without a session (headless, cloud) are skipped; < 0.01% dropped."""
    units = lambda r: r["tokens"] * (1.0 if r.get("proxy") else weight(r["model"]))
    tot = sum(units(r) for r in rows) or 1.0
    g = {}
    for r in rows:
        if not r.get("session"): continue
        a = g.setdefault(r["session"], {"entity": str(r["entity"]).split("/")[0], "u": 0.0})
        a["u"] += units(r)
    out = {}
    for sid, a in g.items():
        d = 100 * a["u"] / tot
        if d < 0.01: continue
        out[sid] = {"entity": a["entity"], "day_pct": round(d, 2), "week_pct": None if wk is None else round(d * wk / 100, 3)}
    return out

def entity_totals(rows):
    """Pure: -> ({entity: day %} for non-issue entities, {issue: (day %, week % or None)})."""
    ents, iss = {}, {}
    for r in rows:
        if r.get("issue") is not None:
            d, w = iss.get(r["issue"], (0.0, None))
            iss[r["issue"]] = (d + r["day_pct"], None if r["week_pct"] is None and w is None else (w or 0) + (r["week_pct"] or 0))
        else:
            ents[r["entity"]] = ents.get(r["entity"], 0.0) + r["day_pct"]
    return ents, iss

def alarms(rows, sent, now):
    """Pure: -> ([alarm text], new sent {key: ts}). orchestrator > 15% of the day, another control session > 10%, the governor
    step > 3%, one issue > 5% of the week. Every alarm names the entity, its share and one fix; the same key again only after 3 h."""
    ents, iss = entity_totals(rows)
    hits = []
    for e, p in ents.items():
        base = e.split("/")[0]
        if base == "orchestrator" and p > LIMITS["orchestrator"]: hits.append((e, f"{p:.1f}% of the day (limit {LIMITS['orchestrator']:.0f}%)", FIX["orchestrator"]))
        elif base in CONTROL and base != "orchestrator" and p > LIMITS["control"]: hits.append((e, f"{p:.1f}% of the day (limit {LIMITS['control']:.0f}%)", FIX["control"]))
        elif base == "governor" and p > LIMITS["governor"]: hits.append((e, f"{p:.1f}% of the day (limit {LIMITS['governor']:.0f}%)", FIX["governor"]))
    for n, (d, w) in iss.items():
        if w is not None and w > ISSUE_WEEK_LIMIT: hits.append((f"#{n}", f"{w:.1f}% of the week (limit {ISSUE_WEEK_LIMIT:.0f}%)", FIX["issue"]))
    new, texts = dict(sent), []
    for key, what, fix in hits:
        if now - sent.get(key, 0) < ALARM_EVERY_H * 3600: continue
        new[key] = now; texts.append(f"ENTITY {key} takes {what} ({SOFT}). Fix: {fix}.")
    return texts, new

def control_over_limit(rows):
    """#1087 pure: the control roles (orchestrator, inbox, inspector, executor) over their share of the day -> they get the automatic refresh."""
    ents, _ = entity_totals(rows)
    return [r for r in CONTROL if any(e.split("/")[0] == r and p > LIMITS["orchestrator" if r == "orchestrator" else "control"] for e, p in ents.items())]

def other_share(rows):
    """#955 pure: % of the day in unattributed sessions (entity 'other' and 'other/sub:*')."""
    return sum(r["day_pct"] for r in rows if str(r["entity"]).split("/")[0] == "other")

def usage_line(rows, n=5):
    """Pure: the nightly `USAGE:` line, top n entities (an entity's rows summed), then the unattributed `other` share (#955)."""
    ents = {}
    for r in rows: ents[r["entity"]] = ents.get(r["entity"], 0.0) + r["day_pct"]
    top = sorted(ents.items(), key=lambda kv: -kv[1])[:n]
    if not top: return "USAGE: no data"
    return "USAGE: " + " · ".join(f"{e} {p:.0f}%" for e, p in top) + f" · other total {other_share(rows):.1f}%"

def text(table, n=8):
    """Dashboard lines for the table (top n rows)."""
    if not table or not table.get("rows"): return ""
    lines = [f"Usage per entity ({table.get('day', '')}; share of the day / week; proxy = cloud run-minutes, not tokens):"]
    for r in table["rows"][:n]:
        amt = f"{r['minutes']:.0f} min proxy" if r.get("proxy") else f"{r['tokens'] / 1000:.0f}k tok"
        wk = "-" if r["week_pct"] is None else f"{r['week_pct']:.2f}%"
        lines.append(f"  {r['entity'][:34]:34} {r['model'][:8]:8} {r['effort'][:6]:6} {amt:>14} · day {r['day_pct']:.1f}% · week {wk} · runs {r['runs']}")
    if table.get("attention"): lines.append("NEEDS-ATTENTION: " + " · ".join(table["attention"]))
    try:
        import usage_split; sp = usage_split.sentence(table.get("split"))
        if sp: lines.append(sp)
    except Exception: pass
    return "\n".join(lines)

def load():
    try: return json.loads((RUNS / OUT_NAME).read_text(encoding="utf-8"))
    except Exception: return None

def projects_root():
    return Path(os.environ.get("CLAUDE_PROJECTS") or Path.home() / ".claude" / "projects")

def raw_rows(since, root=None, known=None, terminals=None):
    """Every usage row since then: transcripts, headless calls and the cloud run-minute estimate."""
    raw = []
    try: raw += transcript_rows(root or projects_root(), since, known, terminal_hints(terminals))
    except Exception: pass
    local = {r["issue"] for r in raw if r.get("issue") is not None}
    # #955: an issue run in a local wt-<n> window has real tokens: its run-minute proxy rows would count it twice
    return raw + headless_rows(since) + [r for r in cloud_rows(_jsonl("stats.jsonl", since - 86400), since, _jsonl("review_log.jsonl", since)) if r["issue"] not in local]

def compute(now=None, root=None, known=None, terminals=None):
    """Read everything for the last 24 h -> the table dict (not written). terminals = live herdr terminals (#955)."""
    now = now or time.time()
    raw = raw_rows(now - 86400, root, known, terminals)
    wk = week_burn(_jsonl("usage_hist.jsonl"), now)
    rows = build(raw, wk, now=now)
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    import usage_roles
    return {"day": day, "rows": rows, "roles": usage_roles.by_role(usage_roles.of_day(raw, day)),      # #4965: only today's rows, the 24 h window crosses midnight
             "sessions": by_session(raw, wk), "split": split_of(raw, wk, day), "window": window(raw, day, now), "attention": [], "at": now}

def window(raw, day, now):
    """#6488: -> {since, rows, split} of the time since the newest change that made old costs wrong (limits.epoch), when it lies inside the
    24 h of the table, else None. forecast.rates() splits the burn since then with these shares, so both cover the same window."""
    import forecast, limits, localcfg
    hist = _jsonl("usage_hist.jsonl")
    try: cfg = localcfg.load(HERE)
    except Exception: cfg = {}
    since = limits.epoch(hist, now, cfg)[0]
    if since is None or since <= now - 86400: return None
    part = [r for r in raw if r["ts"] >= since]
    burn = forecast.burned(hist, now, span=now - since)[0]
    return {"since": since, "rows": build(part, None, now=now), "split": split_of(part, burn, day, sample=False)}

def split_of(raw, burn, day, runs=None, sample=True):
    """#1306 the week meter split (system / owner's other sessions on this PC / unexplained) of `raw` over `burn` points: see usage_split. Reads
    the saved calibration days, adds today's 24 h in memory (tick() saves it; sample=False: not a 24 h reading, #6488); no model call."""
    import usage_split as SP
    parts = [(r["entity"], r["tokens"] * (1.0 if r.get("proxy") else weight(r["model"])), bool(r.get("proxy"))) for r in raw]
    try:
        import localcfg; ov = localcfg.load(HERE).get("usage_units_per_pct")   # #1837
    except Exception: ov = None
    try: saved = json.loads((Path(runs or RUNS) / "usage_calib.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): saved = {}
    samples = SP.add_sample(saved if isinstance(saved, dict) else {}, day, sum(u for _, u, _ in parts), burn if sample else None)
    k, days = SP.units_per_pct(samples, ov)
    sp = SP.compute(parts, burn, k, days, set(control_session_map(runs).values()))
    sp["units_today"] = round(sum(u for _, u, _ in parts))
    return sp

def load_sent(runs=None):
    """#2566: the alarms already sent (.runs/usage_alarm.json); {} when missing or torn."""
    try: return json.loads((Path(runs or RUNS) / "usage_alarm.json").read_text(encoding="utf-8"))
    except Exception: return {}

def tick(tell=print, log=print, now=None, send=None, alarm=None, **kw):
    """Watchdog hook: write the table, send the due alarms (watchdog tell + owner push) and keep them as NEEDS-ATTENTION."""
    now = now or time.time()
    t = compute(now, **kw)
    sent = load_sent()
    texts, sent = alarms(t["rows"], sent, now)
    try:        # #1087: the alarm is not only a message: the role is handed off and restarted at the first idle gap (handoff.tick)
        import handoff
        for r in control_over_limit(t["rows"]):
            if any(x.startswith(f"ENTITY {r}") for x in texts): handoff.request_refresh(RUNS / "handoff.json", r, now)
    except Exception as e: log(f"refresh request not saved: {e!r}")
    t["attention"] = [k for k, v in sent.items() if now - v < ALARM_EVERY_H * 3600]
    try:
        import usage_split; sp = t.get("split") or {}
        usage_split.calibrate_file(t["day"], sp.get("units_today", 0), sp.get("burn"), RUNS)      # #1306: today's calibration sample
    except Exception as e: log(f"usage calibration not saved: {e!r}")
    try:
        import usage_roles; usage_roles.save_day(t["day"], t.get("roles") or {}, RUNS, now)      # #2396: per role and model, 7 days, with cache reads
    except Exception as e: log(f"usage roles not saved: {e!r}")
    try:
        import owner_days; owner_days.record(t.get("split"), now, RUNS)      # #2875: the history of the owner's own use per day
    except Exception as e: log(f"owner day not saved: {e!r}")
    try:
        RUNS.mkdir(exist_ok=True)
        (RUNS / OUT_NAME).write_text(json.dumps(t), encoding="utf-8")
        (RUNS / "usage_alarm.json").write_text(json.dumps(sent), encoding="utf-8")
    except OSError as e: log(f"usage table not saved: {e!r}")
    for x in texts:
        if alarm: alarm("USAGE-ENTITY", re.sub(r"[^A-Za-z0-9#_.\-]", "", x.split(":")[0].replace(" ", "-"))[:30], "ALARM (usage): " + x); continue   # #844
        tell("ALARM (usage): " + x)
        try:
            (send or __import__("owner_push").send)("ALARM (usage): " + x)
        except Exception: pass
    return t

if __name__ == "__main__":
    t = tick(now=None) if "--write" in sys.argv else compute()
    print(text(t)); print(usage_line(t["rows"]))

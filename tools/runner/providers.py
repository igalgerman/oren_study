#!/usr/bin/env python3
"""#5061 Provider lanes: which provider, mode, model and effort does a step (worker, reviewer, tester). Plain code, no model. docs/agents/providers.md.
Tables: config.toml [providers.<name>], [grades]; the owner's overrides in config.local.toml; [role_routing] is his alone (role_switch.py, #6177). A role on "claude" (the default) keeps the
old rules; on "router" pick() chooses: the lowest grade that is enough for the task, a near tie goes to the provider furthest behind its week pace.
A blocked provider (limit, error, outage, login, timeout) is noted for a while and the next pick goes past it: same need or stronger first, one tier
weaker only for a task that is not strong, else wait + ONE alarm. State: .runs/providers.json (blocks, readings, last move), .runs/<n>/record.json.
Usage: python3 tools/runner/providers.py [show] | grades [--approve]"""
import json, os, re, sys, time
from pathlib import Path
import harness as HN

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NEED = {"small": 40, "standard": 60, "strong": 80}
TIER_OF = {"haiku": "small", "sonnet": "standard", "opus": "strong", "fable": "strong"}      # the old labels stay as aliases
TIERS = ("small", "standard", "strong")
EFFORT_ADD = {"high": 5, "xhigh": 8, "max": 8}
TIE_POINTS = 3.0
BLOCK_MIN = {"limit": 60, "error": 30, "outage": 15, "login": 60, "timeout": 30, "busy": 10, "pc": 10, "unsafe": 60}
ROLES = ("worker", "reviewer", "tester")
OWNER_ONLY = {"fable"}                                    # never picked by code
# what each launcher really passes, per provider + mode, from its adapter (test_providers.py compares it with the launchers); a mode that is not here cannot run unattended
PERMISSIONS = {(k, m): v for k, a in HN.ADAPTERS.items() for m, v in (a.get("permissions") or {}).items()}
MIN_RUNS, MAX_WEEK, MAX_TOTAL = 10, 5.0, 15.0

def cfg():
    import localcfg
    return for_machine(localcfg.load(HERE))

def for_machine(c, os_name=None):
    """#5318, #5324: the config as this machine can use it: on Linux the Codex row is off (no pick, no reading, no alarm) until the Codex settings file is there."""
    row = (c.get("providers") or {}).get("codex")
    if not row: return c
    import codex_launch
    if codex_launch.set_up(os_name): return c
    return {**c, "providers": {**c["providers"], "codex": {**row, "enabled": False}}}

def routed(c, role):
    """The provider table chooses for this step: the row is "router", or names a tool or a model (#6177). "claude" alone (or a broken value) = the old rules."""
    import role_switch
    return role_switch.row(c, role) != ("claude", "", "")

def ordered(c, role, e):
    """#6177: the entry is the one the owner's row names (its tool, and its model and effort when given)."""
    import role_switch
    tool, model, effort = role_switch.row(c, role)
    return routed(c, role) and e["provider"] == tool and model in ("", e["model"]) and effort in ("", e["effort"])

# ---------------------------------------------------------------- state
def _load(path, empty):
    try: v = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return empty
    return v if isinstance(v, type(empty)) else empty

def _save(path, v):
    import atomic_io
    Path(path).parent.mkdir(parents=True, exist_ok=True); atomic_io.write_text(path, json.dumps(v, ensure_ascii=False), retries=3)

def state(runs=None): return _load(Path(runs or RUNS) / "providers.json", {})
def save_state(st, runs=None): _save(Path(runs or RUNS) / "providers.json", st)

def note_block(provider, mode, kind, why="", runs=None, now=None, until=None, model=""):
    """A provider (or one model of it) cannot be used until `until` (default: BLOCK_MIN of the kind); it is tried again by itself after that."""
    now = time.time() if now is None else now
    st = state(runs)
    st.setdefault("blocks", {})[f"{provider}/{mode}" + (f"/{model}" if model else "")] = {
        "kind": kind, "why": str(why)[:200], "at": now, "until": until or now + BLOCK_MIN.get(kind, 30) * 60}
    save_state(st, runs)

def clear_block(provider, mode, runs=None):
    """A run that worked ends every block of that provider + mode."""
    st = state(runs); b = st.get("blocks") or {}
    keep = {k: v for k, v in b.items() if k != f"{provider}/{mode}" and not k.startswith(f"{provider}/{mode}/")}
    if keep != b: st["blocks"] = keep; save_state(st, runs)

def blocked(st, provider, mode, model, now):
    for k in (f"{provider}/{mode}", f"{provider}/{mode}/{model}"):
        b = (st.get("blocks") or {}).get(k)
        if b and b.get("until", 0) > now: return b
    return None

# ---------------------------------------------------------------- the table
def modes(p): return [m for m in ("online", "local") if p.get(m)]

def allowed(name, p, mode):
    """True when this provider + mode has the permission setup that finishes a task without a question."""
    want = ((HN.ADAPTERS.get(name) or {}).get("permissions") or {}).get(mode)
    return bool(want) and (p.get("permissions") or {}).get(mode) == want

def unready(c): return [f"{k}/{m}" for k, p in (c.get("providers") or {}).items() if p.get("enabled") and not HN.lacks(k) for m in modes(p) if not allowed(k, p, m)]

def no_adapter(c):
    """#6179: {provider: what its adapter lacks} of the enabled providers the harness registry cannot run; provider_run.setup_watch raises the one alarm."""
    return {k: v for k, p in (c.get("providers") or {}).items() if p.get("enabled") and (v := HN.lacks(k))}

def over(p, pct, key):
    """True when the week percent is at the provider's stop_pct / limit_pct (0 or missing = no such line; unknown usage = not over)."""
    line = p.get(key) or 0
    return bool(line) and pct is not None and pct >= line

def grade_of(c, key, live=None):
    """The current grade of 'model.effort': the approved adaptive value, else the start value of config.toml."""
    start = ((c.get("grades") or {}).get("start") or {}).get(key)
    if start is None: return None
    g = (live or {}).get(key) or {}
    return start if key.split(".")[0] in ((c.get("grades") or {}).get("frozen") or []) else g.get("grade", start)

def entries(c, live=None):
    """-> every (provider, mode, model, effort, grade) of the enabled providers. An owner-only model is left out."""
    out = []
    for name, p in (c.get("providers") or {}).items():
        if not p.get("enabled"): continue
        for m, efforts in (p.get("models") or {}).items():
            if m in OWNER_ONLY: continue
            for e in efforts:
                g = grade_of(c, f"{m}.{e}", live)
                if g is not None: out += [{"provider": name, "mode": md, "model": m, "effort": e, "grade": g} for md in modes(p)]
    return out

def need_of(labels, c=None):
    """-> (tier, needed grade) from tier:<t> (or the old model: label, two = the stronger) and the effort: label."""
    l = set(labels or ())
    found = [t for t in TIERS if f"tier:{t}" in l] or [t for t in TIERS if any(f"model:{m}" in l for m, x in TIER_OF.items() if x == t)]
    tier = found[-1] if found else "standard"
    base = {**NEED, **((c or {}).get("grades") or {}).get("need", {})}[tier]
    return tier, base + max([EFFORT_ADD.get(x[7:], 0) for x in l if x.startswith("effort:")] or [0])

def usable(c, st, usage, role, now, live=None, skip=()):
    """The entries that can take a NEW step of this role now: the role is in the provider's `roles`, no block, week under stop_pct and limit_pct."""
    out = []
    for e in entries(c, live):
        p = c["providers"][e["provider"]]
        if role not in p.get("roles", ROLES) or HN.lacks(e["provider"], role) or not allowed(e["provider"], p, e["mode"]): continue
        if e["provider"] in skip or e["model"] == "haiku": continue                 # haiku: the owner's floor (#714)
        if role == "reviewer" and e["model"] not in p.get("review_models", p["models"]): continue
        pct = (usage.get(e["provider"]) or {}).get("pct")
        if over(p, pct, "stop_pct") or over(p, pct, "limit_pct") or blocked(st, e["provider"], e["mode"], e["model"], now): continue
        out.append(e)
    return out

def pace(c, usage, provider, now):
    """How far the provider is ahead of its week pace (used share of its target minus the share of the week gone); smaller = use it first."""
    p, u = c["providers"][provider], usage.get(provider) or {}
    target = p.get("week_aim") or p.get("stop_pct") or 100
    reset = u.get("reset")
    gone = min(1.0, max(0.0, 1 - (reset - now) / (7 * 86400))) if reset else 0.0
    return (u.get("pct") or 0) / target - gone

def pick(c, role, labels, st, usage, now, live=None, avoid="", skip=()):
    """Pure -> {provider, mode, model, effort, grade, need, tier, weaker} or None (nothing fits: wait). avoid = the implementer's provider: a reviewer takes
    another provider whenever one is good enough. A provider:<x> label goes first while that provider can work, then what the owner's row for this step names (#6177)."""
    tier, need = need_of(labels, c)
    pool = usable(c, st, usage, role, now, live, skip)
    pins = {l[9:] for l in labels or () if l.startswith("provider:")}
    def best(floor, among):
        ok = [e for e in among if e["grade"] >= floor]
        if not ok: return None
        low = min(e["grade"] for e in ok)
        near = [e for e in ok if e["grade"] <= low + TIE_POINTS]
        return min(near, key=lambda e: (round(pace(c, usage, e["provider"], now), 3), e["grade"], e["provider"], e["mode"]))
    groups = [[e for e in pool if e["provider"] in pins]] if pins else []
    mine = [e for e in pool if ordered(c, role, e)]
    if mine: groups.append(mine)
    if avoid: groups.append([e for e in pool if e["provider"] != avoid])
    for g in [*groups, pool]:
        e = best(need, g) or (max(g, key=lambda e: e["grade"]) if mine and g is mine else None)      # his word counts also when the grade is under the need
        if e: return {**e, "need": need, "tier": tier, "weaker": False}
    if tier == "strong" or role != "worker": return None
    down = NEED[TIERS[max(0, TIERS.index(tier) - 1)]]                               # one tier weaker, the strongest of it
    ok = [e for e in pool if e["grade"] >= down]
    return {**max(ok, key=lambda e: e["grade"]), "need": need, "tier": tier, "weaker": True} if ok else None

# ---------------------------------------------------------------- usage readings
def claude_usage(runs=None):
    g = _load(Path(runs or RUNS) / "governor.json", {})
    pct = g.get("week_pct")
    return {"pct": pct, "at": g.get("at"), "reset": g.get("week_reset"), "limit": bool(g.get("limit_hit"))}

def codex_usage(runs=None):
    try:
        import codex_task as T, codex_launch as L
        system = L.here(); pct, at, reset = T.plan_reading(L.load_settings(None, system.linux), system)
        return {"pct": pct, "at": at, "reset": reset}
    except Exception as e: return {"pct": None, "at": None, "why": type(e).__name__}

def usage_now(runs=None, now=None, read=True, max_age=300):
    """-> {provider: {pct, at, reset}}, each through its adapter. Claude's is the governor's own file; every other one is read at most once in 5 minutes (kept in providers.json);
    read=None = the kept reading only (a function = the reader itself, for tests)."""
    now = time.time() if now is None else now
    out = {HN.BACKUP: HN.call(HN.BACKUP, "usage", runs)}
    for k in HN.others():
        u = (state(runs).get("usage") or {}).get(k)
        if read and not HN.lacks(k) and (not u or now - u.get("read", 0) > max_age):
            u = {**(read() if callable(read) else HN.call(k, "usage", runs)), "read": now}
            st = state(runs); st.setdefault("usage", {})[k] = u; save_state(st, runs)
        out[k] = u or {}
    return out

# ---------------------------------------------------------------- the task record
def record(n, runs=None): return _load(Path(runs or RUNS) / str(n) / "record.json", {})

def note_record(n, role, who, runs=None, now=None, **extra):
    """The task's record: implementer (the last one; earlier ones stay in `moves`), reviewers (a list), tester: provider, mode, model, effort."""
    r = record(n, runs)
    row = {k: who.get(k) for k in ("provider", "mode", "model", "effort")}
    if who.get("weaker"): row["weaker"] = True
    row = {**row, **extra, "at": time.time() if now is None else now}
    same = lambda a: a and all(a.get(k) == row.get(k) for k in ("provider", "mode", "model", "effort"))
    if role == "reviewer":
        if not any(same(x) for x in r.setdefault("reviewers", [])): r["reviewers"].append(row)
    else:
        key = "implementer" if role == "worker" else role
        if r.get(key) and not same(r[key]): r.setdefault("moves", []).append(r[key])
        r[key] = row
    _save(Path(runs or RUNS) / str(n) / "record.json", r)
    return r

# ---------------------------------------------------------------- choose with fallback
NAMES = {"claude": "Claude", "codex": "Codex", "agy": "Agy", "opencode": "OpenCode"}
def label(e): return f"{NAMES.get(e['provider'], e['provider'])} {e['model']} {e['effort']}"

def journal(runs, event, sev, n, detail):
    """The factory journal gets ONE line per fallback / stop (the console draws it in the hour it happened). Never raises."""
    try:
        import journal_events as JE
        JE.note(Path(runs or RUNS), "providers", event, sev, task=n, detail={k: v for k, v in detail.items() if v})      # an empty value would read as the next word in the one-line detail
    except Exception: pass

def elsewhere(runs=None):
    """#5323: '' or why Codex is not this machine's to start (another one holds it)."""
    import placement; return placement.why_not("codex", runs or RUNS)

def gated(c, runs=None, now=None):
    """#5346: {provider: why} of the local providers this PC refuses to start now (pcload.codex_block): no try and no block while it lasts."""
    if not ((c.get("providers") or {}).get("codex") or {}).get("enabled"): return {}
    import pcload
    why = pcload.codex_block(runs or RUNS, now, (c.get("codex_limits") or {}).get("ram_min_pct")) or elsewhere(runs)
    return {"codex": why} if why else {}

WHY_HE = {"limit": "מגבלת שימוש", "error": "שגיאה", "outage": "תקלה בשירות", "login": "צריך להתחבר מחדש", "timeout": "ריצה לא הסתיימה", "pc": "המחשב עמוס", "unsafe": "בדיקת הבטיחות נכשלה"}

def refusal(c, st, name, now, runs=None):
    """#5346: why provider `name` is refused now ('' = it is not): the PC gate, else an active block ('busy' = its own other task is running: work, not a refusal)."""
    if name == "codex" and elsewhere(runs): return ""      # #5323: held by another machine: no fault here
    if why := gated(c, runs, now).get(name): return why
    for m in modes(c["providers"][name]):
        b = blocked(st, name, m, "", now)
        if b and b.get("kind") not in ("busy", "governor"): return b.get("why") or b.get("kind", "")
    return ""

def board_why(c, st, name, now, runs=None):
    """#5346: the board's short Hebrew reason of a refused provider ('' = none). A running task of its own may fill the RAM: that is no refusal."""
    import provider_run
    if name == "codex" and provider_run.extras(runs): return ""
    if why := gated(c, runs, now).get(name):
        m = re.match(r"RAM (\d+)%", why)
        return f"זיכרון פנוי {m[1]}% בלבד" if m else "המחשב עמוס"
    for md in modes(c["providers"][name]):
        b = blocked(st, name, md, "", now)
        if b and b.get("kind") in WHY_HE: return WHY_HE[b["kind"]]
    return ""

def choose(n, role, labels, c=None, runs=None, now=None, usage=None, alarm=None, avoid="", after=None, skip=(), quiet=False):
    """The live pick: reads state and usage, writes the move line and the one alarm. after = the entry that was just blocked (note_block first).
    skip = providers that failed on THIS task. -> the entry, or None = nothing fits: the task waits (one alarm until something fits again; a provider that is
    only busy with another task is no alarm). quiet (#5098) = nothing fits is no news: another way takes the task."""
    c = c or cfg(); now = time.time() if now is None else now
    usage = usage or usage_now(runs, now)
    closed = gated(c, runs, now)
    e = pick(c, role, labels, state(runs), usage, now, _load(Path(runs or RUNS) / "grades.json", {}), avoid, {*skip, *closed})
    st = state(runs)
    bad = unready(c)
    if bad != (st.get("unready") or []):
        st["unready"] = bad; save_state(st, runs)
        if bad and alarm: alarm(f"PROVIDERS: {', '.join(bad)} is switched on without a permission setup that works unattended: the router does not use it.")
    if e is None:
        if quiet: return None
        if not st.get("stuck") and not closed and not any(b.get("kind") in ("busy", "pc") and b.get("until", 0) > now for b in (st.get("blocks") or {}).values()):
            st["stuck"] = {"at": now, "issue": n, "role": role}; save_state(st, runs)
            journal(runs, "provider_stuck", "warn", n, {"role": role})
            if alarm: alarm(f"PROVIDERS: no provider can take #{n} ({role}): every one that is good enough is blocked or at its limit. The task waits and starts by itself when one is free.")
        return None
    if st.pop("stuck", None) or after:
        if after:
            st["move"] = {"at": now, "issue": n, "from": after["provider"], "to": e["provider"], "text": f"{label(after)} -> {label(e)}"}
            kind = (blocked(st, after["provider"], after["mode"], after["model"], now) or {}).get("kind", "")
            journal(runs, "provider_moved", "info", n, {"from": after["provider"], "to": e["provider"], "why": kind, "role": role})
        save_state(st, runs)
    return e

def word(c, st, usage, name, now):
    """The one state word of a provider row: working / no new tasks / blocked / off."""
    p = c["providers"][name]; pct = (usage.get(name) or {}).get("pct")
    if not p.get("enabled") or not modes(p): return "off"
    st = {"blocks": {k: b for k, b in (st.get("blocks") or {}).items() if b.get("kind") != "busy"}}      # busy with a task = working
    if over(p, pct, "limit_pct") or (usage.get(name) or {}).get("limit") or HN.lacks(name) or all(blocked(st, name, m, "", now) or not allowed(name, p, m) for m in modes(p)): return "blocked"
    return "no new tasks" if over(p, pct, "stop_pct") else "working"

SHOWN_MAX_S = 1800      # a reading we last looked at longer ago than this is unknown on every screen, never a number that looks current
def shown(usage, now):
    """The readings a screen may show. The age counts from when we last LOOKED (`read`; Claude's has only `at`): Codex's own `at` moves only while Codex is used."""
    old = lambda v: isinstance(v.get("read") or v.get("at"), (int, float)) and now - (v.get("read") or v.get("at")) > SHOWN_MAX_S
    return {k: ({**(v or {}), "pct": None} if old(v or {}) else v or {}) for k, v in usage.items()}

def who(n, runs=None):
    """Who runs task n, for every screen: {provider, mode, model, effort} of the implementer in its record, also while it is in review (a review is recorded when it ends, so the last
    reviewer may be an old one). None = no record, or a field that is missing: nothing is invented."""
    w = record(n, runs).get("implementer")
    if not isinstance(w, dict): return None
    out = {k: str(w.get(k) or "") for k in ("provider", "mode", "model", "effort")}
    return out if all(re.fullmatch(r"[\w.-]{1,20}", v, re.ASCII) for v in out.values()) else None      # the console accepts exactly this

def view(c=None, runs=None, now=None, usage=None):
    """What the panel and the console draw (a screen never starts a Codex read: the runner's pass keeps the reading fresh): one row per enabled provider, and the last move while its provider is still blocked."""
    c = c or cfg(); now = time.time() if now is None else now
    usage = shown(usage or usage_now(runs, now, read=None), now); st = state(runs)
    pct = lambda v: v if isinstance(v, (int, float)) and 0 < v <= 100 else None
    why = {k: board_why(c, st, k, now, runs) for k, p in (c.get("providers") or {}).items() if p.get("enabled") and modes(p)}
    rows = [{"name": k, "title": NAMES.get(k, k), "mode": "/".join(modes(p)), "week": (usage.get(k) or {}).get("pct"), "state": "blocked" if why.get(k) else word(c, st, usage, k, now), "why": why.get(k, ""),
             "stop": pct(p.get("stop_pct")) or (pct(c.get("governor_week_stop")) if k == "claude" else None), "limit": pct(p.get("limit_pct"))}      # owner 21 Dec: the week's stop (no new task) and end (every run ends) lines; Claude's stop = the governor's week stop
            for k, p in (c.get("providers") or {}).items() if p.get("enabled")]
    mv = st.get("move")
    live = bool(mv) and any(k.startswith(mv["from"] + "/") and b.get("until", 0) > now and b.get("kind") != "busy" for k, b in (st.get("blocks") or {}).items())
    return {"rows": rows, "move": mv if live else None, "stuck": st.get("stuck")}

# ---------------------------------------------------------------- adaptive grades
def propose(c, outcomes, live=None):
    """Pure: outcomes = [{model, effort, tier, first_pass, fix_rounds, tester_ok}] of one week -> [{key, now, new, runs, why}]. A model + effort is
    compared with the others on the same tier; needs MIN_RUNS there; at most MAX_WEEK per week and MAX_TOTAL from the start; frozen models never move."""
    q = lambda o: (1.0 if o.get("first_pass") else 0.0) - 0.25 * min(o.get("fix_rounds") or 0, 4) - (0.5 if o.get("tester_ok") is False else 0.0)
    groups, moves = {}, {}
    for o in outcomes: groups.setdefault(o.get("tier") or "standard", {}).setdefault(f"{o['model']}.{o['effort']}", []).append(q(o))
    for tier, by in groups.items():
        for key, v in by.items():
            rest = [x for k, xs in by.items() if k != key for x in xs]
            if len(v) >= MIN_RUNS and len(rest) >= MIN_RUNS: moves.setdefault(key, []).append((len(v), sum(v) / len(v) - sum(rest) / len(rest)))
    out, start = [], (c.get("grades") or {}).get("start") or {}
    for key, m in sorted(moves.items()):
        if key not in start or key.split(".")[0] in ((c.get("grades") or {}).get("frozen") or []): continue
        runs = sum(a for a, _ in m); cur = grade_of(c, key, live)
        step = max(-MAX_WEEK, min(MAX_WEEK, 10 * sum(a * d for a, d in m) / runs))
        new = round(max(start[key] - MAX_TOTAL, min(start[key] + MAX_TOTAL, cur + step)), 1)
        if new != cur: out.append({"key": key, "now": cur, "new": new, "runs": runs, "why": "first-pass reviews, fix rounds and tester against the other models of the tier"})
    return out

def approve(runs=None, now=None):
    """The owner's OK on the last weekly proposal -> the applied list. A proposal is applied once."""
    runs = Path(runs or RUNS); p = _load(runs / "grades_proposal.json", {}); live = _load(runs / "grades.json", {})
    rows = [] if p.get("applied") else p.get("rows") or []
    for r in rows: live[r["key"]] = {"grade": r["new"], "at": time.time() if now is None else now}
    if rows: _save(runs / "grades.json", live); _save(runs / "grades_proposal.json", {**p, "applied": True})
    return rows

def outcomes(events, c, since=0):
    """Pure: the stats events -> one row per merged task since `since` (propose() input). A task that changed its model is left out: no one model earned the result."""
    names = {v: k for p in (c.get("providers") or {}).values() for k, v in (p.get("ids") or {}).items()}
    by = {}
    for e in events: by.setdefault(e.get("issue"), []).append(e)
    out = []
    for n, ev in by.items():
        done = [e for e in ev if e.get("event") == "merged"]
        if not done or done[-1].get("ts", 0) < since: continue
        who = {(names.get(e.get("model"), e.get("model")), e.get("effort")) for e in ev if e.get("event") in ("worker_done", "fix_done") and e.get("model")}
        if len(who) != 1: continue
        (m, eff), kinds = who.pop(), [e.get("event") for e in ev]
        fixes = kinds.count("review_fix")
        out.append({"issue": n, "model": m, "effort": eff, "tier": next((e["tier"] for e in ev if e.get("tier")), TIER_OF.get(m, "strong")), "first_pass": not fixes and "review_pass" in kinds,
                    "fix_rounds": fixes, "tester_ok": False if "test_fail" in kinds else True if "test_pass" in kinds else None})
    return out

def weekly(c=None, runs=None, now=None, events=None):
    """The weekly grade report: writes grades_proposal.json once in 7 days -> its text ('' = not due). Nothing changes before the owner's OK."""
    c = c or cfg(); runs = Path(runs or RUNS); now = time.time() if now is None else now
    if now - _load(runs / "grades_proposal.json", {}).get("at", 0) < 7 * 86400 - 3600: return ""
    if events is None:
        import stats; events = stats.read_events(runs / "stats.jsonl")
    rows = propose(c, outcomes(events, c, now - 7 * 86400), _load(runs / "grades.json", {}))
    _save(runs / "grades_proposal.json", {"at": now, "rows": rows})
    return report(rows)

def report(rows):
    if not rows: return "Model grades this week: no change proposed (a model needs 10 merged tasks on a tier, and 10 of others to compare with)."
    return "Model grades, proposed changes (nothing changed yet; to apply: python3 tools/runner/providers.py grades --approve):\n" + \
        "\n".join(f"- {r['key'].replace('.', ' ')}: {r['now']:g} -> {r['new']:g} ({r['runs']} tasks)" for r in rows)

def show(v):
    out = [f"{r['title']} ({r['mode']}): " + ("week unknown" if r["week"] is None else f"week {r['week']:g}%") + f", {r['state']}" for r in v["rows"]]
    return "\n".join(out + ([f"moved: {v['move']['text']} (#{v['move']['issue']})"] if v["move"] else []))

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Provider lanes (#5061)", allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd"); sub.add_parser("show")
    g = sub.add_parser("grades", allow_abbrev=False); g.add_argument("--approve", action="store_true", help="apply the last weekly proposal (the owner's OK)")
    a = ap.parse_args(argv)
    if a.cmd == "grades":
        if a.approve:
            done = approve(); print("\n".join(f"{r['key']}: {r['now']:g} -> {r['new']:g}" for r in done) or "Nothing to apply.")
        else: print(report(_load(RUNS / "grades_proposal.json", {}).get("rows") or []))
    else: print(show(view()))
    return 0

if __name__ == "__main__": sys.exit(main())

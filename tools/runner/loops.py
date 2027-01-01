"""#4347 Build 4, parts 4A to 4C (design 4.4, 6.2, 8, 9.3 and 16): the part that goes after the fix loop. Pure functions + small state files under .runs; no model here
(the groomer's read-only session proposes, this module checks, caps and records). Every entry point never raises into the runner: an error means "as today".
Switches (hygiene_flags, all land OFF; all off = exactly as after Build 3):
  repair    4A + 4B text repair: off | shadow (requests and would-be only) | split (odd issue numbers get the text repair of flagged issues, even ones are only logged, until
            the gate decides) | on
  done-lines 4B: off | split (odd issue numbers) | on  (the two definition-of-done prompt lines of Build 2, hygiene_hooks.done_active)
  learning  4C: off | on   (loop cases, the 5-whys cause lines, the lessons file, the retro section, the creator columns)
  severity-levels 4D: see severity_levels.py
4A  REPAIR: a task that still has an S1 or S2 point after fix round 2 (never a third round) or got its 2nd fix verdict gets its TEXT rewritten by the groomer (two keys, Opus
    high observer) so the missed point is checkable. Never delays a fix round; at most 8 a day; once per task; spec-missed first; no point vanishes; the owner's words stay.
4B  split tests: half(n) odd = treated, even = control; both halves' first-review fix rate and share of tasks with 2+ fix verdicts go in the nightly HYGIENE line; the gate
    keeps the text repair for all only when the treated half's rate is at least 25 percent lower (after 14 days or 120 started flagged tasks per half), else only for owner
    orders and size splits.
4C  learning: loop cases (2+ fix verdicts or 10+ runs) marked by script, one cause line each (fixed list, at most 10 a day, written inside the groom's daily read), a lessons
    file (<= 20 lines; in at 3 hits in 7 days, out after 14 days with no hit), a retro section, creator columns; under 60 percent productive the groomer's splits go off.
Test: tools/runner/test_loops.py."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atomic_io as AW
import hygiene_flags as HF

STATE, CASES, CAUSELOG, LESSONS_MD, LESSONS_JSON, GATE = "loops_state.json", "loop_cases.json", "loop_causes.jsonl", "lessons.md", "lessons.json", "repair_gate.json"
REPAIR_DAY_CAP, CAUSE_DAY_CAP, LESSON_MAX, LESSON_HITS, LESSON_OUT_D = 8, 10, 20, 3, 14
GATE_DAYS, GATE_TASKS, GATE_DROP = 14, 120, 0.25
CAUSES = ("unclear Acceptance", "too big", "live proof", "hub-file conflict", "review scope creep", "flaky check", "stale at start", "waits counted", "other")
LESSON_TEXT = {"unclear Acceptance": "write each Acceptance point so a test or a file can prove it before the worker starts",
               "too big": "split a task of more than 7 points or about 150 lines before it starts (#4340, #6814)",
               "live proof": "a point only a live run can show gets its own `Live proof:` line, not a unit test",
               "hub-file conflict": "tasks that touch the same hub file never run at once (the start rule holds them, no Blocked by for a file, #5268)",
               "review scope creep": "from round 2 the reviewer reads only the delta and the earlier red points",
               "flaky check": "rerun a red check once; green after the rerun is flaky, not a fix round",
               "stale at start": "re-read the code on main before the first edit; the point may be done",
               "waits counted": "a wait for a lane or a blocker is not a fix round: do not count it"}
RUN_EVENTS = ("start", "fix_done", "resolve", "retry")
IO = {}                           # tests inject: runs, events, flagged, gh, alarm

# ---------- small helpers ----------
def _runs(runs=None):
    if runs: return Path(runs)
    if IO.get("runs"): return Path(IO["runs"])
    import runner as R
    return R.RUNS
def _read(p, default):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8")); return d if isinstance(d, type(default)) else default
    except (OSError, ValueError): return default
def _write(p, d):
    try: Path(p).parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, json.dumps(d, ensure_ascii=False))      # atomic: several processes (runner, watchdog, groomer) write these files
    except OSError: pass
def _jsonl(p, since=0):
    out = []
    try:
        for l in Path(p).read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("ts", 0) >= since: out.append(d)
    except OSError: pass
    return out
def _append(p, d):
    try:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps(d, ensure_ascii=False) + "\n")
    except OSError: pass
def _day(now):
    import israel_time as T; return T.now_il(now).strftime("%Y-%m-%d")
def _norm(s): return re.sub(r"[\s`*_\[\]]+", " ", str(s or "")).strip().lower()
def _scrub(t, n=200):
    try:
        import scrub; t = scrub.scrub(str(t or ""))
    except Exception: t = str(t or "")
    return " ".join(t.split())[:n]
def repair_mode(): return HF.state("repair")
def learning_on(): return HF.state("learning") == "on"
def half(n): return "treated" if isinstance(n, int) and n % 2 == 1 else "control"      # 4B: odd issue numbers are treated

# ---------- 4A: REPAIR requests ----------
def request(n, points, tags=(), kind="red-after-2", runs=None, now=None, pr=None):
    """Remember that task n needs a text REPAIR (the reviewer's still-open S1/S2 points, quoted). Once per task. Queues it for the groomer's next run. -> True when recorded."""
    try:
        if repair_mode() == "off": return False
        runs = _runs(runs); now = time.time() if now is None else now
        st = _read(runs / STATE, {}); rq = st.setdefault("requests", {})
        if str(n) in rq or str(n) in (st.get("repaired") or {}): return False
        pts = [_scrub(p, 300) for p in points or [] if str(p).strip()]
        if not pts: return False
        rq[str(n)] = {"ts": now, "kind": kind, "points": pts, "tags": sorted(set(tags or ())), "pr": pr}
        _write(runs / STATE, st)
        import groom as G
        gst = G._read(runs / G.STATE, {}); gst.setdefault("queue", {}).setdefault(str(n), {"ts": now, "why": "repair"}); G._write(runs / G.STATE, gst)
        return True
    except Exception: return False

def pending(runs=None):
    """Open repair requests, spec-missed first, then oldest first."""
    st = _read(_runs(runs) / STATE, {})
    done = st.get("repaired") or {}
    rows = [{"issue": int(k), **v} for k, v in (st.get("requests") or {}).items() if k not in done]
    return sorted(rows, key=lambda r: (0 if "spec_miss" in (r.get("tags") or []) else 1, r.get("ts", 0)))

def repairs_today(runs, now):
    return int(((_read(_runs(runs) / STATE, {}).get("days") or {}).get(_day(now)) or {}).get("repairs", 0))

def mark_repaired(n, runs=None, now=None):
    """After an applied REPAIR: once per task, counted for the day's cap."""
    try:
        runs = _runs(runs); now = time.time() if now is None else now
        st = _read(runs / STATE, {}); st.setdefault("repaired", {})[str(n)] = now
        d = st.setdefault("days", {}).setdefault(_day(now), {"repairs": 0}); d["repairs"] += 1
        for k in sorted(st["days"])[:-10]: st["days"].pop(k, None)
        _write(runs / STATE, st)
    except Exception: pass

def was_repaired(n, runs=None): return str(n) in (_read(_runs(runs) / STATE, {}).get("repaired") or {})

def quote_ok(text, n, runs=None):
    """Evidence type `review`: the quoted words are (part of) a missed point the reviewer left on task n."""
    req = (_read(_runs(runs) / STATE, {}).get("requests") or {}).get(str(n)) or {}
    q = _norm(text)
    return bool(q) and any(q in _norm(p) or _norm(p) in q for p in req.get("points") or [])

def place_ok(new_text, place, missed):
    """The missed point has a place in the new text: a `Live proof:` line, a `New task:` line with a title, or a clarified Acceptance bullet that repeats at least half of the
    missed point's words. The line must stand in the new text word for word."""
    line = str(place or "").strip()
    if not line or _norm(line) not in _norm(new_text): return False
    bare = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*(?:\[[ xX]\]\s*)?", "", line)
    if re.match(r"(?i)live proof:\s*\S", bare): return True
    if re.match(r"(?i)new task:\s*\S{5,}", bare): return True
    words = {w for w in re.findall(r"\w{4,}", _norm(missed))}
    return bool(re.match(r"^\s*(?:[-*]|\d+[.)])\s*(?:\[[ xX]\]\s*)?\S", line)) and bool(words) and len({w for w in words if w in _norm(line)}) * 2 >= len(words)

def verify(p, issue, group, runs=None, now=None):
    """-> (ok, why). The checks of design 16 part 4A for one REPAIR proposal: a request exists and is not repaired yet (once per task), under the day's cap of 8, the reviewer's
    missed point is quoted as evidence, no Acceptance point is lost or weakened (the owner's words stay), and the missed point has a place."""
    import groom as G
    runs = _runs(runs); now = time.time() if now is None else now; n = p["issue"]
    if repair_mode() == "off": return False, "REPAIR is switched off"
    st = _read(runs / STATE, {}); req = (st.get("requests") or {}).get(str(n))
    if not req: return False, "no repair request for this task (no reviewer point left open)"
    if str(n) in (st.get("repaired") or {}): return False, "once per task: it was repaired before"
    if repairs_today(runs, now) >= REPAIR_DAY_CAP: return False, f"the daily cap of {REPAIR_DAY_CAP} repairs"
    ev = [e for e in p.get("evidence") or [] if e.get("type") == "review"]
    if not ev or not all(quote_ok(e.get("text") or e.get("ref"), n, runs) for e in ev): return False, "the reviewer's missed point is not quoted from the request"
    new = p.get("new_text")
    if not isinstance(new, str) or not new.strip(): return False, "no new text"
    lost = G.lost_points(G.points((issue or {}).get("body")), new)
    if lost: return False, f"{len(lost)} Acceptance point(s) would be lost or weakened: {lost[0][:60]}"
    missed = ev[0].get("text") or ev[0].get("ref")
    if not place_ok(new, p.get("place"), missed): return False, "the missed point has no place: a `Live proof:` line, a `New task:` line or a clarified bullet in the new text"
    return True, ""

def fix_rounds(n, rounds, runs=None):
    """#4347: the fix rounds a run of task n gets: `rounds` (today), or exactly ONE after an applied REPAIR (then `after_two_rounds` parks it). Off = today. Never raises."""
    try: return 1 if repair_mode() != "off" and was_repaired(n, runs) else rounds
    except Exception: return rounds

def after_two_rounds(n, points, tags=(), runs=None, now=None, pr=None):
    """The runner's step when a blocker is still open after fix round 2 (no round 3). -> {action: none|repair|park, why}. Repair off = none (today: to the orchestrator);
    first time = request a repair; after a repair = park (the second failure). Never raises."""
    try:
        import severity_levels as SL, runner as R
        if repair_mode() == "off": return {"action": "none", "why": ""}
        rep = was_repaired(n, runs)
        step = SL.next_step(R.FIX_ROUNDS, True, R.FIX_ROUNDS, repaired=rep)
        HF.acted("repair", runs=runs, key=f"{n}-{pr}")
        if step == "park": return {"action": "park", "why": "the task failed again after its text was repaired"}
        if repair_mode() == "shadow": request(n, points, tags, "red-after-2", runs, now, pr); return {"action": "none", "why": "REPAIR shadow: requested, nothing applied"}
        return {"action": "repair" if request(n, points, tags, "red-after-2", runs, now, pr) else "none", "why": "its text is repaired first"}
    except Exception: return {"action": "none", "why": ""}

# ---------- 4B: split tests ----------
def split_stats(events, flagged, since, now):
    """Per half (treated = odd issue number, control = even) over started tasks in [since, now]: started, first-review fix rate, share with 2+ fix verdicts; and the same
    for the flagged ones. events = the factory log; flagged = set of issue numbers the skeptic flagged. -> {half: {...}}"""
    started, first, fixes = {}, {}, {}
    for e in sorted((e for e in events or [] if isinstance(e, dict) and e.get("issue") is not None), key=lambda e: e.get("ts", 0)):
        n, t, ev = e["issue"], e.get("ts", 0), e.get("event")
        if not (since <= t <= now): continue
        if ev == "start": started.setdefault(n, t)
        if ev in ("review_pass", "review_fix") and n not in first: first[n] = ev == "review_fix"
        if ev == "review_fix": fixes[n] = fixes.get(n, 0) + 1
    out = {}
    for h in ("treated", "control"):
        ns = [n for n in started if half(n) == h]
        for tag, sel in (("", ns), ("flagged_", [n for n in ns if n in (flagged or ())])):
            r = [n for n in sel if n in first]
            out.setdefault(h, {}).update({tag + "started": len(sel), tag + "reviewed": len(r), tag + "first_fix": (len([n for n in r if first[n]]) / len(r)) if r else None,
                                          tag + "two_fix": (len([n for n in sel if fixes.get(n, 0) >= 2]) / len(sel)) if sel else None})
    return out

def gate_verdict(stats, split_start, now):
    """-> 'running' | 'all' | 'narrow'. After 14 days or 120 started flagged tasks per half: 'all' only when the treated half's first-review fix rate is at least 25 percent
    lower than the control half's; no data or no gap = 'narrow' (the text repair stays for owner orders and size splits only)."""
    t, c = stats.get("treated") or {}, stats.get("control") or {}
    enough = min(t.get("flagged_started", 0), c.get("flagged_started", 0)) >= GATE_TASKS
    if not enough and (not split_start or now - split_start < GATE_DAYS * 86400): return "running"
    rt, rc = t.get("flagged_first_fix"), c.get("flagged_first_fix")
    if rt is None or rc is None or rc <= 0: return "narrow"
    return "all" if rt <= rc * (1 - GATE_DROP) else "narrow"

def gate(runs=None):
    return (_read(_runs(runs) / GATE, {}) or {}).get("verdict") or "running"

def split_active(): return repair_mode() == "split"

def gate_tick(now, runs=None, events=None, flagged=None):
    """Called by the nightly step: starts the clock when the split begins, decides the gate once. -> the verdict. Never raises."""
    try:
        runs = _runs(runs); st = _read(runs / STATE, {})
        if not split_active() and gate(runs) == "running": return "running"
        if not st.get("split_start"): st["split_start"] = now; _write(runs / STATE, st)
        if gate(runs) != "running": return gate(runs)
        ev = events if events is not None else IO.get("events") or _events()
        fl = flagged if flagged is not None else IO.get("flagged") or _flagged(runs)
        stats = split_stats(ev, fl, st["split_start"], now)
        v = gate_verdict(stats, st["split_start"], now)
        if v != "running": _write(runs / GATE, {"verdict": v, "at": now, "stats": stats})
        return v
    except Exception: return "running"

def _events():
    import stats; return stats.read_events()
def _flagged(runs):
    import skeptic
    return {d["issue"] for d in skeptic.read_log(runs, 0) if d.get("result") == "FLAG" and isinstance(d.get("issue"), int)}

def text_repair_allowed(n, group, action, flagged, runs=None):
    """-> (allowed, how). The groomer's text repair (REWRITE or SPLIT) of a FLAGGED ordinary factory task, by the split test: treated (odd) = allowed, control (even) = logged
    only; after the gate 'all' = everyone, 'narrow' = only size splits (SPLIT) here (owner orders keep their own class b). Anything else, and repair off/shadow/on = today."""
    if action not in ("REWRITE", "SPLIT") or group != "ordinary" or not flagged or not split_active(): return True, ""
    v = gate(runs)
    if v == "all": return True, ""
    if v == "narrow": return (action == "SPLIT"), "the split test kept the text repair for owner orders and size splits only"
    return (half(n) == "treated"), "split test: the even half is logged only"

def note_split(now, runs=None, events=None, flagged=None):
    """The split-test part of the HYGIENE line ('' when no split test runs)."""
    try:
        runs = _runs(runs)
        if not (split_active() or HF.state("done-lines") == "split" or gate(runs) != "running"): return ""
        st = _read(runs / STATE, {}); since = st.get("split_start") or now - GATE_DAYS * 86400
        s = split_stats(events if events is not None else IO.get("events") or _events(), flagged if flagged is not None else IO.get("flagged") or _flagged(runs), since, now)
        f = lambda v: "no data" if v is None else f"{round(100 * v)}%"
        t, c = s["treated"], s["control"]; v = gate(runs)
        verdict = {"running": "running", "all": "text repair kept for all (the repaired half's first-review fix rate is 25 percent or more lower)",
                   "narrow": "text repair kept for owner orders and size splits only (no 25 percent gap)"}[v]
        return (f" | split test: odd (treated) {t['started']} started, first-review fix {f(t['first_fix'])}, 2+ fix verdicts {f(t['two_fix'])}; even (control) {c['started']} started, "
                f"first-review fix {f(c['first_fix'])}, 2+ fix verdicts {f(c['two_fix'])}; flagged per half {t['flagged_started']}/{c['flagged_started']}; gate {verdict}")
    except Exception: return ""

# ---------- 4C: learning ----------
def loop_cases(events, now, since=None):
    """Pure: tasks with 2+ fix verdicts or 10+ runs. -> {issue: {fix_verdicts, runs, tags, tokens, merged}}."""
    out = {}
    for e in events or []:
        if not isinstance(e, dict) or e.get("issue") is None or (since and e.get("ts", 0) < since): continue
        r = out.setdefault(e["issue"], {"fix_verdicts": 0, "runs": 0, "tags": [], "tokens": 0, "merged": False}); ev = e.get("event")
        r["runs"] += ev in RUN_EVENTS; r["tokens"] += sum(e[k] for k in ("input", "output") if isinstance(e.get(k), int))
        if ev == "review_fix":
            r["fix_verdicts"] += 1; r["tags"] += [t for t in e.get("tags") or [] if t not in r["tags"]]
        if ev == "merged": r["merged"] = True
    return {n: r for n, r in out.items() if r["fix_verdicts"] >= 2 or r["runs"] >= 10}

def mark_cases(runs=None, events=None, now=None, creators=None):
    """After each merge (the watchdog's step): loop cases of the last 14 days are marked, once each, in .runs/loop_cases.json. -> the newly marked numbers."""
    try:
        if not learning_on(): return []
        runs = _runs(runs); now = time.time() if now is None else now
        cur = _read(runs / CASES, {}); new = []
        for n, r in loop_cases(events if events is not None else IO.get("events") or _events(), now, now - 14 * 86400).items():
            if str(n) not in cur: cur[str(n)] = {"ts": now, **r, "creator": (creators or {}).get(n, "")}; new.append(n)
            else: cur[str(n)].update({k: r[k] for k in ("fix_verdicts", "runs", "tokens", "merged")})
        _write(runs / CASES, {k: v for k, v in cur.items() if now - v.get("ts", now) <= 30 * 86400})
        return sorted(new)
    except Exception: return []

def uncaused(runs=None):
    """Marked loop cases with no cause line yet, the costliest first."""
    runs = _runs(runs); done = {d.get("issue") for d in _jsonl(runs / CAUSELOG)}
    rows = [{"issue": int(k), **v} for k, v in _read(runs / CASES, {}).items() if int(k) not in done]
    return sorted(rows, key=lambda r: -(r.get("tokens") or 0))

def cause_request(runs=None, now=None):
    """The text added to the groomer's daily read (no extra model run): the loop cases waiting for their ONE cause line, at most 10 a day."""
    try:
        if not learning_on(): return ""
        runs = _runs(runs); now = time.time() if now is None else now
        room = CAUSE_DAY_CAP - sum(1 for d in _jsonl(runs / CAUSELOG, now - 86400))
        rows = uncaused(runs)[:max(0, room)]
        if not rows: return ""
        return ("\n\nLOOP CASES (a task with 2 or more fix verdicts or 10 or more runs; costliest first). For each write ONE 5-whys line as ONE JSON line: "
                '{"action": "CAUSE", "issue": <n>, "cause": "<one of: ' + "; ".join(CAUSES) + '>", "why": "<one plain line>"}. No tools, no other output for these.\n'
                + "\n".join(f"#{r['issue']}: {r['fix_verdicts']} fix verdicts, {r['runs']} runs, tags {','.join(r.get('tags') or []) or 'none'}, creator {r.get('creator') or '?'}" for r in rows))
    except Exception: return ""

def take_causes(text, runs=None, now=None):
    """Parse the CAUSE lines out of the groom run's output. Valid = a marked case, a cause from the fixed list, no line yet, under 10 a day. -> how many were recorded."""
    try:
        if not learning_on(): return 0
        runs = _runs(runs); now = time.time() if now is None else now
        cases = _read(runs / CASES, {}); done = {d.get("issue") for d in _jsonl(runs / CAUSELOG)}
        room = CAUSE_DAY_CAP - sum(1 for d in _jsonl(runs / CAUSELOG, now - 86400)); got = 0
        for l in (text or "").splitlines():
            l = l.strip().strip("`")
            if not l.startswith("{") or got >= room: continue
            try: d = json.loads(l)
            except ValueError: continue
            if not isinstance(d, dict) or d.get("action") != "CAUSE": continue
            n = d.get("issue")
            if not isinstance(n, int) or str(n) not in cases or n in done or d.get("cause") not in CAUSES: continue
            _append(runs / CAUSELOG, {"ts": now, "issue": n, "cause": d["cause"], "why": _scrub(d.get("why"), 160), "creator": cases[str(n)].get("creator") or "", "tags": cases[str(n)].get("tags") or []})
            done.add(n); got += 1
        if got: update_lessons(runs, now)
        return got
    except Exception: return 0

def update_lessons(runs=None, now=None):
    """The lessons file the skeptic and the groomer read: a lesson enters at 3 hits in 7 days and leaves after 14 days with no hit; at most 20 lines. -> the lines."""
    runs = _runs(runs); now = time.time() if now is None else now
    log = _jsonl(runs / CAUSELOG, now - 30 * 86400); state = _read(runs / LESSONS_JSON, {})
    for c in CAUSES:
        if c == "other": continue
        hits7 = sum(1 for d in log if d.get("cause") == c and d.get("ts", 0) >= now - 7 * 86400)
        last = max([d["ts"] for d in log if d.get("cause") == c] or [0])
        if hits7 >= LESSON_HITS: state[c] = {"since": (state.get(c) or {}).get("since") or now, "last": last, "hits7": hits7}
        elif c in state:
            state[c]["last"] = max(state[c].get("last", 0), last); state[c]["hits7"] = hits7
            if now - state[c]["last"] > LESSON_OUT_D * 86400: state.pop(c)
    lines = [f"- {c}: {LESSON_TEXT[c]} ({v['hits7']} hits in 7 days)" for c, v in sorted(state.items(), key=lambda kv: -kv[1].get("hits7", 0)) if c in LESSON_TEXT][:LESSON_MAX]
    _write(runs / LESSONS_JSON, state)
    try: (runs / LESSONS_MD).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    except OSError: pass
    return lines

def cause_counts(runs=None, now=None, days=7):
    now = time.time() if now is None else now; c = {}
    for d in _jsonl(_runs(runs) / CAUSELOG, now - days * 86400): c[d["cause"]] = c.get(d["cause"], 0) + 1
    return c

def retro_section(runs=None, now=None):
    """One section for the standing retro issue's daily comment ('' when learning is off or there is nothing): the top causes and the lessons. No new issue."""
    try:
        if not learning_on(): return ""
        c = cause_counts(runs, now)
        if not c: return ""
        top = sorted(c.items(), key=lambda kv: -kv[1])[:5]; ls = update_lessons(runs, now)
        HF.acted("learning", runs=runs, key=f"retro-{time.strftime('%Y-%m-%d')}")
        return ("\n\n### Fix-loop causes (7 days)\n" + "\n".join(f"- {k}: {v}" for k, v in top) + ("\n\nLessons now in force:\n" + "\n".join(ls) if ls else "")
                + f"\n\nLoop cases waiting for a cause line: {len(uncaused(runs))}.")
    except Exception: return ""

def groomer_low(rows, min_filed=8):
    """-> True when `creator:groomer` is under 60 percent productive (the creator score of 7 days): its splits switch off. rows = creator.score()."""
    r = (rows or {}).get("groomer") or {}
    return bool(r.get("score") is not None and r.get("filed", 0) >= min_filed and r["score"] < 60)

def creator_note(rows, runs=None, now=None):
    """Loop cases and not-needed closes per creator for the daily creator score (and the groomer's own gate: written to the state). -> text lines ('' when learning is off)."""
    try:
        if not learning_on(): return ""
        runs = _runs(runs); now = time.time() if now is None else now
        cases = _read(runs / CASES, {}); by = {}
        for v in cases.values():
            if now - v.get("ts", now) <= 7 * 86400: by[v.get("creator") or "unknown"] = by.get(v.get("creator") or "unknown", 0) + 1
        st = _read(runs / STATE, {}); st["groomer_low"] = groomer_low(rows); _write(runs / STATE, st)
        names = sorted(set(by) | set(rows or {}))
        return "\nLoop cases and not-needed closes per creator (7 days):\n" + "\n".join(
            f"{c}: loop cases {by.get(c, 0)}, no-change closes {(rows or {}).get(c, {}).get('no_change', 0)}" for c in names) + ("\ncreator:groomer is under 60 percent productive: its splits are off." if st["groomer_low"] else "")
    except Exception: return ""

def splits_off(runs=None): return bool(_read(_runs(runs) / STATE, {}).get("groomer_low")) and learning_on()

def tick(now, runs=None, alarm=None):
    """The watchdog's loop step: mark cases, decide the gate, and raise ONE alarm when loop cases exist but no cause line was written in 3 days. Never raises."""
    try:
        runs = _runs(runs); out = {}
        if learning_on():
            out["marked"] = mark_cases(runs, None, now)
            old = [r for r in uncaused(runs) if now - r.get("ts", now) > 3 * 86400]
            st = _read(runs / STATE, {})
            if old and not _jsonl(runs / CAUSELOG, now - 3 * 86400) and st.get("alarm_day") != _day(now):
                st["alarm_day"] = _day(now); _write(runs / STATE, st)
                (alarm or IO.get("alarm") or (lambda s, t: None))("loops-no-cause", f"HYGIENE: {len(old)} loop case(s) have waited over 3 days with no cause line (e.g. #{old[0]['issue']}). Owner: orchestrator. Action: is the groomer's daily read running (.runs/groom_runs.jsonl)?")
                out["alarm"] = True
        if repair_mode() != "off": out["gate"] = gate_tick(now, runs)
        q = queue_stopped(runs, None, now)
        if q: out["stopped"] = q
        return out
    except Exception: return {}

def note(now, runs=None):
    """The 4A-4C part of the nightly HYGIENE line."""
    try:
        runs = _runs(runs); out = note_split(now, runs)
        if repair_mode() != "off": out += f" | repair {repair_mode()}: {len(pending(runs))} waiting, {repairs_today(runs, now)} today"
        if learning_on():
            c = cause_counts(runs, now); out += f" | loop causes (7 days): " + (", ".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda kv: -kv[1])[:4]) or "none") + f"; waiting {len(uncaused(runs))}"
        return out
    except Exception: return ""

def repair_packet(scope, runs=None, now=None):
    """The REPAIR REQUESTS part of the groomer's packet: each open request whose task is in scope, spec-missed first, with the reviewer's still-open points quoted. At most what is left of the day's 8."""
    try:
        if repair_mode() == "off": return ""
        runs = _runs(runs); now = time.time() if now is None else now
        rows = [r for r in pending(runs) if r["issue"] in set(scope)][:max(0, REPAIR_DAY_CAP - repairs_today(runs, now))]
        if not rows: return ""
        return "\n\nREPAIR REQUESTS (a review blocker is still open; make the text checkable, keep every point):\n" + "\n".join(
            f"#{r['issue']} ({r.get('kind')}{', spec missed' if 'spec_miss' in (r.get('tags') or []) else ''}): " + " | ".join(r["points"][:4]) for r in rows)
    except Exception: return ""

# ---------- owner decisions of 16 Dec (switch `owner-rules`, default on) ----------
_EV = {"sig": None, "ev": []}
def _events_cached():
    """The factory log, re-read only when the file changed (the start pass asks for every candidate)."""
    try:
        import stats; p = Path(stats.LOG); sg = (p.stat().st_mtime_ns, p.stat().st_size)
        if _EV["sig"] != sg: _EV["ev"] = stats.read_events(); _EV["sig"] = sg
        return _EV["ev"]
    except Exception: return []

def owner_rules_on(): return HF.state("owner-rules") != "off"

NOT_WORKER = ("runner error", "resolve gave up", "tester",                       # blocked events the worker did not cause: the runner crashed, the conflict resolver gave up, a tester level blocked,
              "merge step failed", "ci ", "head moved", "re-review of the moved head",   # the merge step failed, a check was red (flaky CI), the head moved after the review,
              "the tests of pr", "busy", "cannot start terminal", "deploy failed")       # the checks were still pending, the lane was busy, a terminal or the deploy failed
RESETS = ("groomed", "unblocked")                                  # a groomer REWRITE / REPAIR / SPLIT of the task, or its unblock (runner.set_labels writes it on every `blocked` removal): the count starts again

def worker_block(e):
    """True for a `blocked` event the worker caused (its run ended stuck or RED after the review rounds); never a runner error, a resolve give-up or a tester block."""
    return isinstance(e, dict) and e.get("event") == "blocked" and not str(e.get("why") or "").lower().startswith(NOT_WORKER)

def failed_attempts(events, n):
    """Worker attempts of task n that ended blocked by the worker, counted after the last groomer decision (`groomed`) or unblock of that task."""
    cnt = 0
    for e in sorted((e for e in (events if events is not None else _events_cached()) if isinstance(e, dict) and e.get("issue") == n), key=lambda e: e.get("ts") or 0):
        if e.get("event") in RESETS: cnt = 0
        elif worker_block(e): cnt += 1
    return cnt

def mark_decided(n, runs=None, now=None, event="groomed"):
    """A groomer decision on task n (REWRITE, REPAIR, SPLIT) or an unblock: the failed-attempt count of rules 11/31 starts again, and the task may be queued for a decision again."""
    try:
        runs = _runs(runs); now = time.time() if now is None else now
        _append(runs / "stats.jsonl", {"ts": int(now), "issue": n, "lane": "groom", "event": event})
        st = _read(runs / STATE, {}); q = st.get("stopped_queued") or []      # a task decided or unblocked may be queued for a decision again (a rejected proposal must not refuse it for good)
        if n in q: st["stopped_queued"] = [x for x in q if x != n]; _write(runs / STATE, st)
        _EV["sig"] = None
    except Exception: pass

def rung_after_failures(n, rung, events=None):
    """Rule 31: Opus does the work only if the owner named it or the risk needs it; after 2 Sonnet failures the task moves up to Opus. -> (model, effort). Never lowers."""
    try:
        m, e = rung
        if owner_rules_on() and m == "sonnet" and failed_attempts(events, n) >= 2: HF.acted("owner-rules", key=n); return ("opus", e if e in ("high", "xhigh", "max") else "medium")
    except Exception: pass
    return rung

def _groom_on():
    try: return HF.state("groom") == "on"      # shadow applies nothing (its proposals only go to the would-log), so a refusal then could never be decided
    except Exception: return False

def retry_stopped(n, events=None):
    """Rule 11: after 3 failed worker attempts stop retrying (the task is handed to a decision). Only while the groomer is on: its 'decide' step is the one that runs the decision; with groom off the pick must not be refused for good."""
    try: return owner_rules_on() and _groom_on() and failed_attempts(events, n) >= 3
    except Exception: return False

def decide_line(n, events=None):
    return f"#{n}: {failed_attempts(events, n)} failed worker attempts: stop retrying and decide: drop (close it), simplify (rewrite it smaller) or split it (rule 11)."

def queue_stopped(runs=None, events=None, now=None):
    """The tasks past 3 failed attempts go to the groomer's queue once each. -> the newly queued numbers."""
    try:
        if not owner_rules_on(): return []
        runs = _runs(runs); now = time.time() if now is None else now
        ev = events if events is not None else _events_cached()
        counts = {n: failed_attempts(ev, n) for n in {e["issue"] for e in ev if isinstance(e, dict) and worker_block(e) and e.get("issue") is not None}}
        st = _read(runs / STATE, {}); done = set(st.get("stopped_queued") or []); new = sorted(n for n, c in counts.items() if c >= 3 and n not in done)
        if not new: return []
        import groom as G
        gst = G._read(runs / G.STATE, {}); q = gst.setdefault("queue", {})
        for n in new: q.setdefault(str(n), {"ts": now, "why": "retry-stopped"}); HF.acted("owner-rules", runs=runs, key=f"stop-{n}")
        G._write(runs / G.STATE, gst); st["stopped_queued"] = sorted(done | set(new))[-500:]; _write(runs / STATE, st)
        return new
    except Exception: return []

def stopped_packet(scope, runs=None, events=None):
    try:
        if not owner_rules_on(): return ""
        ev = events if events is not None else _events_cached(); rows = [decide_line(n, ev) for n in sorted(set(scope)) if retry_stopped(n, ev)]
        return ("\n\nSTOPPED AFTER 3 FAILED ATTEMPTS (decide each: CLOSE = drop, REWRITE = simplify, SPLIT):\n" + "\n".join(rows)) if rows else ""
    except Exception: return ""

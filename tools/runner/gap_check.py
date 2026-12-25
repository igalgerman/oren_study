"""#3731 governor gap check, every 5 min, no AI. The governor says N lanes are wanted, the runner has M startable tasks, yet fewer run: nobody asked why (12 Dec 15:15: 0 running, 24 allowed, 40 startable).
gap = min(wanted, startable) - running. Act only when gap > 0 two checks in a row. Every unstarted task gets ONE reason code:
  GOOD (explained): SAME-FILE, BLOCKED-BY, WAIT-REVIEW, WAIT-MERGE, CAP, FREEZE, PACE-BRAKE, USAGE-RESET, DAY-LIMIT (#4031).
  BAD  (a fault):   GH-READ-FAILED, POLLER-DEAD, START-CRASH, USAGE-READ-FAILED, UNKNOWN.
  WAIT (#5165):     WAIT-PASS: the free lane waits for a running or the next runner pass (pass_wait). Neither GOOD nor BAD: no alert, no cap (a cap would hold back that pass).
Modes (.runs/gap_check.json, which is also the governor's request file):
  OK        no gap, or the first check with one.
  EXPLAINED every reason is GOOD: the governor request is lowered to what can run (running; a GOOD reason means that task cannot start), ONE log line per change, no alert.
  HELD      a BAD reason the remedy did not fix (or UNKNOWN, which has none): ONE alert (no phone push at night), request = running, no more remedies, ONE reminder after 4 h.
            UNKNOWN alone alerts but sets NO request (#5151): an unexplained gap never lowers the lanes.
`running` is the factory's one lane count (lane_count.counted, fix rounds included) plus just-started workers. After a lane raise the check waits (mode OK, no request) until a
runner pass has finished (pass.json newer than the raise) or RAISE_GRACE_S, then judges two checks in a row again (#5151).
A BAD reason has a fixed remedy (REMEDIES), then the check is read again to see that it worked; at most 3 rounds per incident and 6 per day.
The incident key is the set of BAD reason codes (never task ids). HELD ends when that set changes, a worker starts, the gap closes, or by a manual clear (`gap_check.py clear`).
The request is only honoured while fresh (REQUEST_TTL_S): a dead checker never keeps lanes capped. Runs in its own daemon thread (start_thread, one per process) so a slow watchdog loop
cannot delay it; `python3 tools/runner/gap_check.py once|loop|status|clear` runs it by hand. #3373 (one reason + one idle alarm) reuses GOOD / BAD / explain(). Never raises into the caller."""
import no_lane as NL
import atomic_io as AW
import json, os, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = "gap_check.json"
CLEAR = "gap_clear"
EVERY_S = 300
REQUEST_TTL_S = 15 * 60
REMIND_S = 4 * 3600
RAISE_GRACE_S = 15 * 60     # #5151: the longest wait for a runner pass to finish after a lane raise
MAX_ROUNDS, MAX_DAY = 3, 6
def _floor():
    """#3843: governor_floor from config.toml (default 1), so the two never drift."""
    try:
        import localcfg; return int(localcfg.load(HERE).get("governor_floor", 1))
    except Exception: return 1
FLOOR = _floor()           # #3289: governor_floor; HELD / EXPLAINED requests are never below it
NIGHT = (23, 7)            # Israel hours with no phone push

GOOD = ("SAME-FILE", "BLOCKED-BY", "WAIT-REVIEW", "WAIT-MERGE", "CAP", "FACTORY-CAP", "FREEZE", "PACE-BRAKE", "USAGE-RESET", "DAY-LIMIT")
BAD = ("GH-READ-FAILED", "POLLER-DEAD", "START-CRASH", "USAGE-READ-FAILED", "PASS-KILLED", "UNKNOWN")
WAIT = "WAIT-PASS"
REMEDIES = {"GH-READ-FAILED": "backoff_retry", "POLLER-DEAD": "restart_poller", "START-CRASH": "requeue_once", "USAGE-READ-FAILED": "refresh_usage", "PASS-KILLED": "restart_poller"}
TASK_GOOD = (("same_file", "SAME-FILE"), ("blocked_by", "BLOCKED-BY"), ("wait_review", "WAIT-REVIEW"), ("wait_merge", "WAIT-MERGE"), ("core_full", "CAP"))
GLOBAL_GOOD = (("frozen", "FREEZE"), ("pace_brake", "PACE-BRAKE"), ("usage_reset", "USAGE-RESET"), ("day_limit", "DAY-LIMIT"), ("factory_cap", "FACTORY-CAP"), ("cap", "CAP"))
GLOBAL_BAD = (("gh_read_failed", "GH-READ-FAILED"), ("poller_dead", "POLLER-DEAD"), ("start_crash", "START-CRASH"), ("usage_read_failed", "USAGE-READ-FAILED"), ("pass_killed", "PASS-KILLED"))

# ---------- pure ----------
def gap(s):
    """snapshot {wanted, startable, running, tasks, global} -> min(wanted, startable) - running."""
    return min(int(s.get("wanted") or 0), int(s.get("startable") or 0)) - int(s.get("running") or 0)

def explain(s):
    """-> {per_task: {issue: code}, codes: sorted incident key, bad: bool}. A task fact (same file, blocked by, waiting PR) wins, then a global GOOD reason, then the first active BAD flag, else WAIT-PASS when a runner pass is due (#5165), else UNKNOWN.
    codes = the BAD codes (every active BAD flag when any task is BAD) or, when nothing is BAD, the GOOD codes seen."""
    g = s.get("global") or {}
    flags = [code for key, code in GLOBAL_BAD if g.get(key)]
    glob_good = next((code for key, code in GLOBAL_GOOD if g.get(key)), None)
    per = {}
    for n, facts in (s.get("tasks") or {}).items():
        code = next((c for key, c in TASK_GOOD if (facts or {}).get(key)), None) or glob_good or (flags[0] if flags else WAIT if g.get("pass_wait") else "UNKNOWN")
        per[n] = code
    bad = sorted({c for c in per.values() if c in BAD} | (set(flags) if any(c in BAD for c in per.values()) else set()))
    return {"per_task": per, "codes": bad or sorted(set(per.values())), "bad": bool(bad)}

def is_night(now):
    import israel_time
    h = israel_time.now_il(now).hour
    return h >= NIGHT[0] or h < NIGHT[1]

def day_key(now):
    import israel_time
    return israel_time.fmt(now)[:10]

def owner_lanes(gv, runs=None, now=None):
    """#5453: the lane count the owner ordered and this decision `gv` allows (0 = no order): an applied override (fast / save keep the count, lanes N = N)
    or an active owner boost rule. The request never goes below it."""
    import gov_rules
    now = time.time() if now is None else now
    ov, n = gv.get("override") or {}, int(gv.get("lanes") or 0)
    want = [int(ov.get("n") or 0)] if ov.get("mode") == "lanes" else [n] if ov.get("mode") in ("fast", "save") else []
    want += [r["lanes"] for r in gov_rules.active(gov_rules.load(runs or RUNS), now) if r["kind"] == "boost" and r.get("by") == gov_rules.OWNER]
    return min(n, max(want, default=0))

def apply_cap(gv, runs=None, now=None):
    """The governor step: lower gv['lanes'] to the fresh request (never raises the count, never touches a stop, never goes below the owner's number); the uncapped number stays in gv['gap_uncapped'] for the next check."""
    try:
        gv = dict(gv); lanes = int(gv.get("lanes") or 0)
        if gv.get("stop"): return gv
        cap = governor_cap(runs, now)
        if cap is not None: cap = max(cap, FLOOR, owner_lanes(gv, runs, now))       # #3289: a gap-check request never goes below the floor of 1 (0 is only the pace brake or the safety stop, both already in gv); #5453: nor below an owner order
        gv["gap_uncapped"] = lanes
        if cap is None or cap >= lanes: return gv
        st = load(runs)
        return {**gv, "lanes": cap, "lane_rule": f"gap check {st.get('mode', '')}: request {cap} of {lanes} ({', '.join(st.get('codes') or [])})"[:140]}
    except Exception: return gv

def day_limit(gv, running):
    """#4031: True when today's budget holds the lanes: the day room is used up (auto.room <= 0) and either the governor plans 0 lanes or the floor worker already runs
    (ready_hold.day_limit_held). A free floor lane still starts work, so then it is no reason. Pure, never raises."""
    try:
        import ready_hold, sos
        used = sos.room_used(gv)
        return bool(used and (int((gv or {}).get("lanes", 1)) <= 0 or ready_hold.day_limit_held(gv, running)))
    except (TypeError, ValueError, AttributeError): return False

def just_started(events, now, window=600):
    """#3893: issues whose worker 'start' event is younger than `window` s and not merged: they run, though the cached labels may not show in-progress yet."""
    done = {e.get("issue") for e in events if e.get("event") == "merged"}
    return {e["issue"] for e in events if e.get("event") == "start" and now - float(e.get("ts", 0)) <= window and e.get("issue") not in done}

def running_set(open_, started, runs=None, now=None, prs=None, off_lane=None, canary_slot=False):
    """#5151: the factory's lane count (lane_count.counted: fix rounds in, finished and off-lane runs out) plus the just-started workers (#3893), each issue once."""
    import lane_count
    runs = runs or RUNS; now = time.time() if now is None else now
    run = set(lane_count.counted(open_, runs, now, prs, off_lane or (lambda n: False), canary_slot))
    return run | {n for n in started if not lane_count.finished(runs, n)}

def blocked_fact(body, open_):
    """#3893: True when a 'Blocked by:' issue of `body` is still open in `open_` (the named reason BLOCKED-BY)."""
    import runner
    return any(b in {i["number"] for i in open_} for b in runner.blockers(body))

# ---------- state ----------
def _path(runs=None): return Path(runs or RUNS) / STATE

def load(runs=None):
    try: d = json.loads(_path(runs).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save(runs, st):
    try:
        p = _path(runs); p.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(p, json.dumps(st, ensure_ascii=False))
    except OSError: pass

def governor_cap(runs=None, now=None):
    """The lane count the governor must not exceed (None = no request, or an old one)."""
    st = load(runs); now = time.time() if now is None else now
    if st.get("request") is None or now - float(st.get("at", 0) or 0) > REQUEST_TTL_S: return None
    return int(st["request"])

def clear(runs=None):
    """Manual clear: the next check ends a HELD incident."""
    try: p = Path(runs or RUNS) / CLEAR; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("1", encoding="utf-8"); return True
    except OSError: return False

# ---------- one check ----------
def _raise_pending(st, s, now):
    """#5151: -> (st, pending). The wanted lane count rose and no runner pass has finished since (bounded by RAISE_GRACE_S). Stamps st['wanted'] / st['raised_at']."""
    wanted, prev, at = int(s.get("wanted") or 0), st.get("wanted"), st.get("raised_at")
    if at is None and prev is not None and wanted > int(prev): at = now
    if at is not None and (float(s.get("pass_at") or 0) >= at or now - at >= RAISE_GRACE_S): at = None
    return {**st, "wanted": wanted, "raised_at": at}, at is not None

def _fresh_incident(st, key, now):
    return {**st, "codes": key, "rounds": 0, "since": now, "alerted_at": None, "reminded": False}

def tick(now, runs, collect, remedies, alert, log, settle=None):
    """One check. collect() -> snapshot (or None = unreadable); remedies = {name: fn()}; alert(text, push); log(line); settle() waits a moment before the re-read. -> the saved state. Never raises."""
    runs = Path(runs); st = load(runs)
    try: return _tick(now, runs, st, collect, remedies, alert, log, settle or (lambda: time.sleep(20)))
    except Exception as e:
        try: log(f"gap check failed: {e!r}")
        except Exception: pass
        return st or {"mode": "OK"}

def _tick(now, runs, st, collect, remedies, alert, log, settle):
    st = dict(st); st.setdefault("mode", "OK"); st.setdefault("streak", 0)
    cleared = (runs / CLEAR).exists()
    if cleared:
        try: (runs / CLEAR).unlink()
        except OSError: pass
    s = collect()
    if not s:                                    # unreadable: no verdict, keep what is there
        st["at"] = now; save(runs, st); return st
    if st.get("day") != day_key(now): st["day"], st["day_rounds"] = day_key(now), 0
    st["at"], st["running"] = now, int(s.get("running") or 0)
    st, raising = _raise_pending(st, s, now)
    g = gap(s)
    if g <= 0:
        if st["mode"] != "OK": log(f"gap check: gap closed ({st['mode']} -> OK), running {s.get('running')}")
        st.update(mode="OK", streak=0, request=None, codes=[], rounds=0); save(runs, st); return st
    ex = explain(s); key = ex["codes"]
    if raising: ex, key = explain({**s, "global": {**(s.get("global") or {}), "pass_wait": True}}), [WAIT]      # #5151: the start pass for the new lanes is not finished
    waiting = raising or (WAIT in ex["per_task"].values() and not ex["bad"])
    if waiting and not (st["mode"] == "HELD" and cleared):      # #5165: no verdict and no cap of ours; a HELD incident already running stays
        if st["mode"] != "HELD":
            if st.get("logged") != key: log(f"gap check {WAIT}: {_why(ex, s)}")
            st.update(mode="OK", streak=0, request=None, codes=key, logged=key)
        save(runs, st); return st
    st["streak"] = int(st.get("streak", 0)) + 1
    if st["mode"] == "HELD":
        if cleared or key != st.get("codes") or st["running"] > int(st.get("held_running", 0)):
            log("gap check: HELD ended (" + ("manual clear" if cleared else "reasons changed" if key != st.get("codes") else "a worker started") + ")")
            st.update(mode="OK", streak=1, request=None, codes=[], rounds=0, reminded=False, alerted_at=None)
            save(runs, st); return st
        st["request"] = _held_request(key, st["held_running"])
        if not st.get("reminded") and now - float(st.get("alerted_at") or now) >= REMIND_S:
            st["reminded"] = True; alert(f"Gap check: still HELD after {int((now - st['alerted_at']) // 3600)} h [{', '.join(key)}]: {_why(ex, s)}. Nothing was fixed; {_held_text(st['request'])}.", not is_night(now))
        save(runs, st); return st
    if st["mode"] == "EXPLAINED" and key != st.get("codes"):     # our own cap (request = running) may be why a new task did not start: lift it, one uncapped pass, then judge the new set (two checks in a row again)
        log(f"gap check: reasons changed while EXPLAINED ({', '.join(st.get('codes') or [])} -> {', '.join(key)}): request lifted, judging again at the next check")
        st.update(mode="OK", request=None, streak=1, codes=[], logged=None); save(runs, st); return st
    if st["streak"] < 2: save(runs, st); return st
    if key != st.get("codes"): st = _fresh_incident(st, key, now)
    if not ex["bad"]:
        if st.get("logged") != key: log(f"gap check EXPLAINED: gap {g}, running {s.get('running')}, {_why(ex, s)}"); st["logged"] = key
        st.update(mode="EXPLAINED", request=max(int(s.get("running") or 0), FLOOR)); save(runs, st); return st
    st["logged"] = None
    todo = [REMEDIES[c] for c in key if c in REMEDIES]
    if todo and st["rounds"] < MAX_ROUNDS and st["day_rounds"] < MAX_DAY:
        st["rounds"] += 1; st["day_rounds"] += 1; st["mode"] = "OK"; st["request"] = None
        for name in todo:
            try: remedies[name](); log(f"gap check remedy {st['rounds']}/{MAX_ROUNDS}: {name} ({', '.join(key)})")
            except Exception as e: log(f"gap check remedy {name} failed: {e!r}")
        try: settle()
        except Exception: pass
        s2 = None
        try: s2 = collect()
        except Exception: pass
        if s2 and (gap(s2) <= 0 or not explain(s2)["bad"]):
            log(f"gap check: remedy worked ({', '.join(key)}), gap now {gap(s2)}")
            st.update(streak=0, codes=[], rounds=0)
        else: log(f"gap check: remedy did not fix it yet (round {st['rounds']}/{MAX_ROUNDS})")
        save(runs, st); return st
    why = "no remedy exists for it" if not todo else "3 remedy rounds did not fix it" if st["rounds"] >= MAX_ROUNDS else "the 6 remedies of the day are used"
    st.update(mode="HELD", held_running=int(s.get("running") or 0), request=_held_request(key, s.get("running")), alerted_at=now, reminded=False)
    alert(f"Gap check HELD [{', '.join(key)}]: {_why(ex, s)}; {why}. {_held_text(st['request']).capitalize()} until the reasons change, a worker starts or you clear it (python3 tools/runner/gap_check.py clear).", not is_night(now))
    log(f"gap check HELD: {', '.join(key)} ({why})")
    save(runs, st); return st

def _held_request(codes, running):
    """#5151: the cap of a HELD incident: none for UNKNOWN alone, else max(running, floor)."""
    return None if codes == ["UNKNOWN"] else max(int(running or 0), FLOOR)

def _held_text(request):
    return "no lane cap is set (unexplained only)" if request is None else f"the governor request is held at max(running, floor {FLOOR}) = {request}"

def _why(ex, s):
    c = {}
    for code in ex["per_task"].values(): c[code] = c.get(code, 0) + 1
    return f"gap {gap(s)} (wanted {s.get('wanted')}, startable {s.get('startable')}, running {s.get('running')}): " + ", ".join(f"{k} x{v}" for k, v in sorted(c.items()))

# ---------- the real world (thin, best effort) ----------
def _rj(runs, name):
    try: d = json.loads((Path(runs) / name).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def collect(R, now=None, runs=None):
    """The live snapshot from the runner's own files and the gh cache (no new gh call). None when there is no cache at all."""
    runs = Path(runs or R.RUNS); now = time.time() if now is None else now
    import ghcache, health, freeze, lanes
    c = ghcache.load()
    if not c: return None
    gv = _rj(runs, "governor.json")
    wanted = 0 if gv.get("stop") else int(gv.get("gap_uncapped", gv.get("lanes", 0)) or 0)
    open_ = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in c.get("open") or []]
    sp = health.ready_split(c, R) or {"startable": []}
    prs = [p for p in c.get("prs") or [] if p.get("state", "OPEN") == "OPEN"]
    by_issue, progress = {}, []
    import re
    for p in prs:
        m = re.fullmatch(r"lane/(\d+)", p.get("headRefName") or "")
        if m: by_issue[int(m[1])] = p
    import stats
    started = just_started(stats.read_events(runs / "stats.jsonl"), now)      # #3893: a worker started a few minutes ago counts as running
    run = running_set(open_, started, runs, now, c.get("prs"), R.off_lane, R.CANARY_SLOT > 0)
    running = len(run)
    import doublework, runner, runner_samefile
    progress = runner_samefile.working_only(open_)      # #5758: the start rule: a run that only waits holds no files
    orders = doublework.ready_orders([{**i, "labels": [x["name"] if isinstance(x, dict) else x for x in i.get("labels") or []]} for i in open_])      # #5597
    labs = {i.get("number"): i["labels"] for i in open_}
    tasks = {}
    for n in sorted(set(sp.get("startable", []) + sp.get("same_file", [])) - started - run):      # #3626: same-file issues left "startable" but this check still names them SAME-FILE
        body = next((i.get("body", "") for i in open_ if i["number"] == n), "")
        f = {}
        try:
            labels = labs.get(n, [])
            if not doublework.red_p0(labels) and (
                doublework.overlap_why(n, body, progress)
                or ("owner-order" not in labels and doublework.overlap_why(n, body, orders, one=True))
            ):
                f["same_file"] = True
        except Exception: pass
        try:
            if blocked_fact(body, open_): f["blocked_by"] = True              # #3893: a named reason, not UNKNOWN
        except Exception: pass
        p = by_issue.get(n)
        if p: f["wait_merge" if p.get("autoMergeRequest") else "wait_review"] = True
        tasks[n] = f
    usage_age = None
    try: usage_age = now - (runs / "usage.json").stat().st_mtime
    except OSError: pass
    pass_ = _rj(runs, "pass.json"); crash = []
    if pass_.get("code") == "NO-START" and "start failed" in str(pass_.get("idle_cause")) and now - float(pass_.get("at", 0)) < 900: crash = pass_.get("issues") or [1]
    pause = ""
    try: pause = R.pause_why(R.refusal_state(), now)
    except Exception: pass
    g = {"gh_read_failed": ghcache.freshness(now, max_age=600)[0] != "ok", "usage_read_failed": usage_age is None or usage_age > 7200,
         "poller_dead": bool(wanted and tasks) and bool(lanes.queued(runs)) and not lanes.primary_alive(runs, R.pid_alive), "start_crash": crash,
         "frozen": freeze.is_frozen(runs) or bool(pause), "pace_brake": _rj(runs, "pace.json").get("level") == "far" and not R.override_on(now, gv.get("week_reset")), "usage_reset": bool(gv.get("stop")), "day_limit": day_limit(gv, running), "pass_wait": pass_wait(R, runs, now), **pass_flags(runs, now)}
    return {"wanted": wanted, "pass_at": float(pass_.get("at") or 0), "startable": len(tasks), "running": running, "tasks": tasks, "global": g}

PASS_STALE_S = 1800      # #4249: the runner pass writes pass.json each time; older than this = the pass was killed

def pass_flags(runs, now):
    """pure-ish (#4249): from .runs/pass.json -> {pass_killed, factory_cap}. No file = nothing claimed."""
    p = _rj(runs, "pass.json")
    if not p: return {"pass_killed": False, "factory_cap": False}
    return {"pass_killed": now - float(p.get("at") or 0) > PASS_STALE_S, "factory_cap": "factory cap holds" in str(p.get("step") or "") or "factory share cap" in str(p.get("step") or "")}

def pass_wait(R, runs, now):
    """#5165: True while a free lane only waits for a pass: one is running, the last one started work (the next takes the rest), or a run freed its lane after
    the last one. Each counts for at most RAISE_GRACE_S, so a real stall still shows."""
    lock = R.FileLock("pass"); info = lock.info()
    if info and R.pid_alive(info[0]) and now - info[2] <= RAISE_GRACE_S: return True
    p = _rj(runs, "pass.json"); at = float(p.get("at") or 0)
    if p.get("idle_cause") == "" and now - at <= RAISE_GRACE_S: return True
    return R.lane_freed_since(max(at, now - RAISE_GRACE_S), runs)

def default_remedies(R, runs=None):
    """The fixed remedies. Each is one small, reversible action; the re-read after it says whether it worked."""
    runs = Path(runs or R.RUNS)
    def backoff_retry():           # re-read GitHub into the cache through the shared backoff (a failing read waits 2, 4, 8 ... min, never a hot loop)
        import backoff, ghcache
        if not backoff.due("gap_gh_retry"): return
        try: ghcache.refresh(R.run); backoff.ok("gap_gh_retry")
        except Exception as e: backoff.failed("gap_gh_retry", reason=repr(e)[:120])
    def spawn_pass():              # a runner pass re-reads usage + governor and brings the lanes poller up for queued issues
        if not R.FileLock("pass").held_by_other(): R.spawn_out([])
    def requeue_once():            # hand a crashed start to the poller once more
        import lanes
        for n in (_rj(runs, "pass.json").get("issues") or [])[:3]:
            if not lanes.is_queued(runs, n): lanes.queue(runs, n)
        spawn_pass()
    return {"backoff_retry": backoff_retry, "restart_poller": spawn_pass, "requeue_once": requeue_once, "refresh_usage": spawn_pass}

# ---------- own thread / process ----------
_thread = globals().get("_thread") or {"t": None}      # #5690: survives a reload (else a second endless thread starts)

def run_once(R, log, alert, now=None, runs=None, settle=None):
    runs = Path(runs or R.RUNS); now = time.time() if now is None else now
    return tick(now, runs, lambda: collect(R, time.time(), runs), default_remedies(R, runs), alert, log, settle=settle)

def start_thread(R, log, alert, every=EVERY_S):
    """ONE daemon thread per process, its own 5 min clock: independent of the watchdog loop. Calling again while it lives does nothing. -> True when started."""
    t = _thread["t"]
    if t is not None and t.is_alive(): return False
    def loop():
        while True:
            try: run_once(R, log, alert)
            except Exception as e:
                try: log(f"gap check thread: {e!r}")
                except Exception: pass
            time.sleep(every)
    _thread["t"] = threading.Thread(target=loop, name="gap-check", daemon=True); _thread["t"].start()
    return True

def status(runs=None, now=None):
    st = load(runs); now = time.time() if now is None else now
    return f"gap check: {st.get('mode', 'OK')}, request {st.get('request')}, codes {', '.join(st.get('codes') or []) or '-'}, last check {int(now - st['at'])} s ago" if st.get("at") else "gap check: no check yet"

def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "clear": print("cleared" if clear() else "could not clear"); return 0
    if cmd == "status": print(status()); return 0
    if cmd in ("once", "loop"):
        sys.path.insert(0, str(HERE)); import runner as R
        log = lambda l: print(time.strftime("%H:%M:%S"), l, flush=True)
        alert = lambda text, push: print("ALERT" + ("" if push else " (night, no push)") + ":", text, flush=True)
        if cmd == "once": run_once(R, log, alert); print(status()); return 0
        while True: run_once(R, log, alert); time.sleep(EVERY_S)
    print("usage: gap_check.py once|loop|status|clear", file=sys.stderr); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

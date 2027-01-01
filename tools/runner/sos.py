"""#2595 SOS: a stalled factory is detected by rules, handed to the orchestrator as ONE standing task, and its worst case (a poller on old code) is fixed by the watchdog itself.
SOS = one of (the FIRST that holds is named):
  1. the lanes poller runs older code than the runner code on disk and the watchdog's own restart did not take (a runner process older than the code it runs),
  2. the last SAME_N start attempts all failed with the same error (numbers in the text do not count),
  3. no lane running for STALL_MIN minutes while ready work exists (not while a budget 0 or the day limit holds the lanes on purpose: the watchdog takes that work out, #3501, #4031).
In SOS the orchestrator gets the task at once and again every REPEAT_MIN minutes while it is open (the last blocker text is kept); a receipt never closes it
(no receipt is read). It clears only when no blocker holds and a lane runs AND a worker start succeeded after the SOS opened, or when no ready work is left.
Case 1 is fixed here without the owner (ONE log line): an idle poller (no running lane) is killed (the next pass starts a new one); a busy poller is asked to
exit once its running lanes finish (lanes.request_restart; it takes no new pick meanwhile, for lanes.DRAIN_MAX_S at most: #2878 then a poller on the new code takes the queue), so a restart never cuts a live run.
A restart-asked poller that holds a queued pick for DRAIN_ALARM_S (an older poller without the bound) is ONE SOS naming the drain as the holder (drain_holder).
State (.runs/sos.json) survives a watchdog reload. Zero model tokens. The tick reads the world through an `io` object (tests give a fake one)."""
import json, os, re, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STALL_MIN, REPEAT_MIN, SAME_N, KILL_GAP_MIN, KILL_GRACE_MIN, KEEP = 30, 10, 3, 30, 5, 10
STOP_FRESH_S = 3600             # #6897: an older stop decision (a dead governor) no longer silences SOS
DRAIN_ALARM_S = 300        # #2878: a queued pick that waited this long behind a poller drain is an alarm (the poller itself retires after lanes.DRAIN_MAX_S; an older poller cannot)

# result texts of a lanes run (runner.py `done`) that mean the worker session never started
START_FAILED = ("WAITING: cloud start refused", "WAITING: cloud start network error", "BLOCKED: lanes error", "BLOCKED: runner error")

def start_failed(res):
    """-> True when a lanes run result says its start failed (a refused cloud start, a crashed lane, or any 'start failed')."""
    r = (res or "").strip()
    return r.startswith(START_FAILED) or "start failed" in r

# ---------- start attempts (runner.py calls note_start; the watchdog reads starts) ----------
def _starts_file(runs): return Path(runs) / "sos_starts.json"

def norm_err(s):
    """Same error = same text without numbers (pids, window names, issue numbers)."""
    return re.sub(r"\d+", "#", (s or "").strip().lower())[:120]

def starts(runs=None):
    try: d = json.loads(_starts_file(runs or RUNS).read_text(encoding="utf-8"))
    except (OSError, ValueError): return []
    return d if isinstance(d, list) else []

def note_start(runs, ok, error="", now=None):
    """One lane/model start attempt: ok or the error text. Keeps the last KEEP. Never raises."""
    try:
        rows = starts(runs)[-(KEEP - 1):] + [{"at": int(now or time.time()), "ok": bool(ok), "err": "" if ok else (error or "?")[:200]}]
        f = _starts_file(runs); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(rows), encoding="utf-8")
    except Exception: pass

# ---------- the rules (pure) ----------
def stale(poller, code_mtime):
    return bool(poller and code_mtime and poller[1] < code_mtime)

ERR_STREAK_S = 15 * 60     # #2753: two identical start errors within this long on a stale poller = restart it at once

def err_streak(rows, now):
    """#2753: True when the last two start attempts both failed with the same error (numbers ignored) within ERR_STREAK_S."""
    last = list(rows or [])[-2:]
    if len(last) < 2 or any(r.get("ok") for r in last): return False
    if any(now - r.get("at", 0) > ERR_STREAK_S for r in last): return False
    return norm_err(last[0].get("err")) == norm_err(last[1].get("err"))

def drain_holder(runs, alive, now):
    """#2878: -> text naming the poller drain as the holder of queued cloud picks, or None. Holds when a restart was asked of a LIVE poller and a pick
    has waited DRAIN_ALARM_S in the queue (it is shown as waiting, not working, so the stall rule never sees it)."""
    import lanes
    info = lanes.restart_info(runs)
    if not info or not alive(info[0]): return None
    waits = []
    for p in sorted((Path(runs) / "lanes").glob("*.json"), key=lambda p: int(p.stem) if p.stem.isdigit() else 0):
        try: age = now - p.stat().st_mtime
        except OSError: continue
        if age >= DRAIN_ALARM_S: waits.append(f"#{p.stem} {int(age / 60)} min")
    if not waits: return None
    busy = sum(len(st.get("issues") or []) for st, _ in lanes._states(runs) if st.get("pid") == info[0])
    return (f"the lanes poller drain holds {len(waits)} queued cloud pick(s) ({', '.join(waits)}): poller pid {info[0]} was asked to restart "
            f"{int((now - info[1]) / 60)} min ago and still runs {busy} lane(s); it takes no new pick until they end (#2878)")

START_SLACK_S = 60          # #4667: a ps-derived start time (now - elapsed) jitters by seconds; a reused pid starts minutes or hours later

def same_killed(st, poller):
    """#4667: True when poller is the very process the watchdog killed: the same pid AND the same start time (a reused pid is a new process).
    A record without a start time (older code) cannot prove it, so it does not match."""
    ks = st.get("killed_started")
    return bool(poller and st.get("killed_pid") == poller[0] and ks is not None and abs(float(ks) - float(poller[1])) <= START_SLACK_S)

def blocker(now, st, lanes, ready, rows, poller, code_mtime, raw=None, refusal="", drain=None, disk=None):
    """-> the text of the FIRST blocker, or None. st is the state dict (idle_since, killed_pid, killed_at are kept in it).
    poller = (pid, started epoch[, running lanes]) or None. A stale poller is a blocker only when the watchdog's kill did not take
    (the same process, pid AND start time (#4667), still up KILL_GRACE_MIN after it was killed); before that the watchdog fixes it by itself (tick)."""
    raw = max(ready, raw or 0)     # #2740: ready work the runner itself refuses (cloud pause, PC load, disk stop) is still waiting work; owner merge-OK holds are not in it
    if lanes > 0 or raw <= 0: st["idle_since"] = None
    elif st.get("idle_since") is None: st["idle_since"] = now
    if st.get("killed_pid") is not None and not same_killed(st, poller) and now - st.get("killed_at", now) >= 2 * KILL_GRACE_MIN * 60:
        for k in ("killed_pid", "killed_at", "killed_started"): st.pop(k, None)     # #4667: an old record that does not prove the same process (another pid, a reused pid, a legacy record with no start time) is dropped: the intended superset
    if stale(poller, code_mtime) and same_killed(st, poller) and now - st.get("killed_at", now) >= KILL_GRACE_MIN * 60:
        return f"the lanes poller (pid {poller[0]}) is older than the code it runs and is still up {int((now - st['killed_at']) / 60)} min after the watchdog killed it"
    if drain: return drain
    if disk: return disk       # #3038: a disk stop is a blocker at once (evidence in disk_stops.jsonl)
    last = rows[-SAME_N:]
    if len(last) == SAME_N and all(not r.get("ok") for r in last) and len({norm_err(r.get("err")) for r in last}) == 1:
        return f"the last {SAME_N} starts all failed with the same error: {last[-1].get('err', '?')[:160]}"
    if st.get("idle_since") is not None and now - st["idle_since"] >= STALL_MIN * 60:
        return f"no lane has run for {int((now - st['idle_since']) / 60)} min (limit {STALL_MIN}) while {raw} ready issue(s) wait" + (f" (runner refusal: {refusal})" if refusal and ready <= 0 else "")
    return None

def day_limit_hold(gv):
    """#4031: 'day limit used' when the governor plans 0 lanes because today's room is used up (auto.room <= 0), else None. A deliberate daily cap, not a stall:
    the watchdog takes the ready work out of the SOS counts (budget_zero.quiet_counts) and the lanes line names the day limit (lane_count.factor). Pure, never raises."""
    try: return "day limit used" if room_used(gv) and int((gv or {}).get("lanes", 1)) <= 0 else None
    except (TypeError, ValueError, AttributeError): return None

def weekly_stop_hold(gv, now):
    """#6897: True while a fresh (1 h at most) governor decision says stop: workers wait on purpose and STOPPED has its own alarm, so no SOS. Pure, never raises."""
    try: return bool(gv and gv.get("stop") and now - float(gv["at"]) <= STOP_FRESH_S)
    except (KeyError, TypeError, ValueError, AttributeError): return False

def room_used(gv):
    """#4031/#4870: the ONE 'today's day room is used up' check (the governor's auto.room <= 0), shared with gap_check.day_limit. Raises on a bad value (callers catch)."""
    a = (gv or {}).get("auto") or {}
    return isinstance(a, dict) and a.get("room") is not None and float(a["room"]) <= 0

def started_since(rows, since):
    """-> True when a start succeeded at or after since."""
    return any(r.get("ok") and (r.get("at") or 0) >= since for r in rows)

def message(n, b, since, now):
    return (f"SOS #{n} (standing task, re-sent every {REPEAT_MIN} min until a lane runs and an issue starts; a receipt does not close it; open {int((now - since) / 60)} min). "
            f"FIRST BLOCKER: {b}. You own it now: find the cause, fix it (a restart, a stuck lock, a bad config, a fix PR), and in your reply every cycle say the blocker and what you tried. "
            f"Ask the owner only for a hard-stop action (money, a secret or login, an irreversible delete, a click only his account can make).")

def _journal(io, fn, *a, **kw):
    """#2759: the SOS as incident events of the factory journal (one correlation id: open, owner, actions, resolution). Never raises."""
    try:
        import journal_events
        return getattr(journal_events, fn)(getattr(io, "runs", None), *a, **kw)
    except Exception: return None

def _cause(io, st, now, acts, why):
    """#3082: WHAT ended the stall: restart (a poller restart/kill since it opened), merge (a PR merged since), lane_freed (a lane runs and an issue started), else no_ready_work."""
    since = st.get("since") or now
    if acts or max(st.get("killed_at") or 0, st.get("asked_at") or 0) >= since: return "restart"      # asked_at: poller_tick asked a busy one earlier in this same tick (#5857)
    try:
        import factory_journal as J
        if any(J.read(since=since, until=now + 1, event=e, runs=getattr(io, "runs", None), limit=1) for e in ("pr_merged", "work_merged")): return "merge"
    except Exception: pass
    return "lane_freed" if "lane runs" in why else "no_ready_work"

RETIRED_MAX = 2      # #5758, #5847: with this many retired pollers still running their old runs, the working one is not asked to go: each poller holds 250-1100 MB, and with
                     # many of them its replacement finds no free window name (runner.POLLER_NAMES has 5) and nothing starts (24 Dec: 10 min, 8 picks waiting)
RESTART_GAP_S = 3600 # #5847, #5692: at most one restart request an hour, whichever poller it is for and whatever asks (every code change would retire one more poller)

def poller_step(now, io, st):
    """A poller older than the code on disk: a busy one is asked to exit when its lanes finish, an idle one is killed; once per process. st is changed. -> what was done."""
    acts = []                                          # #2759: what the watchdog did itself, recorded once the incident (if any) is known
    if stale(io.poller, io.code):
        pid, busy = io.poller[0], (io.poller[2] if len(io.poller) > 2 else 0)
        errs = err_streak(io.starts, now)             # #2753: old code + the same start error twice: no waiting for a gap, ask again now
        due = busy and (st.get("restart_pid") != pid or (errs and st.get("err_restart_at") != io.starts[-1].get("at")))
        many = getattr(io, "retired", 0) >= RETIRED_MAX
        soon = now - st.get("asked_at", -1e18) < RESTART_GAP_S      # #5847, #5692: also for the poller asked before (the start error path)
        if due and (many or soon):      # asked on a later check: when an old one has ended / the gap is over
            if st.get("restart_held") != pid:
                st["restart_held"] = pid
                why = f"{io.retired} retired pollers still run" if many else f"the last restart request is under {RESTART_GAP_S // 60} min old (#5847)"
                io.log(f"sos: lanes poller (pid {pid}) is older than the runner code on disk, but {why}; it keeps taking picks and is asked to exit when fewer than {RETIRED_MAX} are left and {RESTART_GAP_S // 60} min have passed (#5758)")
        elif busy:                                    # live lane threads: never kill them; the poller exits by itself once they finish
            if due:
                if errs:
                    st["err_restart_at"] = io.starts[-1].get("at")
                    io.log(f"sos: lanes poller (pid {pid}) runs old code and the same start error came twice within 15 min; asking it to restart again (#2753)")
                st["restart_pid"], st["asked_at"] = pid, now
                acts.append("poller_restart_requested"); _journal(io, "on_restart", "poller", f"pid-{pid}", None, "asked to exit when its lanes finish")      # #2895
                io.log(f"sos: lanes poller (pid {pid}) is older than the runner code on disk; it has {busy} running lane(s), so it is asked to exit once they finish (no kill, no new pick; the next pass starts it on the new code), no owner needed (#2595)")
                try: io.restart(pid)
                except Exception as e: io.log(f"sos: restart request for the poller failed: {e!r}")
        elif errs or not same_killed(st, io.poller) or now - st.get("killed_at", -1e18) >= KILL_GAP_MIN * 60:
            st["killed_pid"], st["killed_at"], st["killed_started"] = pid, now, io.poller[1]; acts.append("poller_killed"); _journal(io, "on_restart", "poller", f"pid-{pid}", None, "killed, idle and older than the code")      # #2895
            io.log(f"sos: lanes poller (pid {pid}) is older than the runner code on disk and idle; the watchdog restarts it (killed; the next pass starts it on the new code), no owner needed (#2595)")
            try: io.kill(pid)
            except Exception as e: io.log(f"sos: restart of the poller failed: {e!r}")
    return acts

def poller_tick(now, io, state_file):
    """#5758: poller_step alone, run before any GitHub read. 24 Dec: the read was refused, so a poller on old code started new work on Sonnet after the merge that asked for Opus."""
    try: st = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    was = dict(st); acts = poller_step(now, io, st)
    if st == was: return acts
    try: Path(state_file).parent.mkdir(parents=True, exist_ok=True); Path(state_file).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    for a in acts: _journal(io, "incident_action", "sos", a, now)
    return acts

def tick(now, io, state_file):
    """One check. io has: lanes (running lane count), ready (ready issue count), starts (rows), poller ((pid, started, running) or None), code (code mtime),
    kill(pid), restart(pid) (ask a busy poller to exit when its lanes finish), send(text) -> rc, log(text).
    -> 'ok' | 'raised' | 'repeated' | 'held' | 'cleared'."""
    try: st = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    raw, refusal = getattr(io, "raw", None), getattr(io, "refusal", "")
    b = blocker(now, st, io.lanes, io.ready, io.starts, io.poller, io.code, raw, refusal, getattr(io, "drain", None), getattr(io, "disk", None))
    acts = poller_step(now, io, st)
    out = "ok"
    is_open = bool(st.get("since"))
    clear = is_open and not b and (max(io.ready, raw or 0) <= 0 or (io.lanes >= 1 and started_since(io.starts, st["since"])))
    if not b and is_open and not clear: b = st.get("blocker") or "the last blocker is gone but no lane runs a newly started issue yet"   # open SOS: keep re-sending
    if b:
        if not is_open:
            st["count"] = int(st.get("count") or 0) + 1
            st["since"], st["n"], st["sent_at"], st["sent_once"] = now, st["count"], None, False
        st["blocker"] = b
        if st.get("sent_at") is None or now - st["sent_at"] >= REPEAT_MIN * 60:
            out = "repeated" if st.get("sent_once") else "raised"
            sent = io.send(message(st["n"], b, st["since"], now)) == 0
            if sent: st["sent_at"], st["sent_once"] = now, True; acts.append("task_sent")    # a failed send is tried again next tick
            _journal(io, "incident_open", "sos", "sos", "sos", "orchestrator", now, severity="error", reason=b, event_on_repeat=sent and out == "repeated")   # a failed send is no repeat
        else: out = "held"
    elif clear:
        why = "no ready work waits" if max(io.ready, raw or 0) <= 0 else "a lane runs and an issue started"
        io.send(f"SOS #{st['n']} cleared: no blocker holds and {why} (open {int((now - st['since']) / 60)} min). The standing task ends.")
        acts_before = list(acts)
        for a in acts: _journal(io, "incident_action", "sos", a, now)       # a poller fix of this same tick belongs to the incident BEFORE it ends
        acts.clear()
        _journal(io, "incident_resolve", "sos", why, now, cause=_cause(io, st, now, acts_before, why))
        io.log(f"sos: #{st['n']} cleared after {int((now - st['since']) / 60)} min")
        for k in ("since", "n", "sent_at", "sent_once", "blocker"): st.pop(k, None)
        out = "cleared"
    try: Path(state_file).parent.mkdir(parents=True, exist_ok=True); Path(state_file).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    for a in acts: _journal(io, "incident_action", "sos", a, now)
    return out

# ---------- #2746 held-only backlog: one notice that lists the holders (not an SOS, the runner is not broken) ----------
def held_message(held, mins):
    rows = "; ".join(f"#{n}: {why}" for n, why in sorted(held.items()))
    return (f"HELD (a wait on others, the runner is not broken): no lane has run for {mins} min and every ready issue is held by someone else. Holders: {rows}. "
            f"Nothing to restart; unblock the holder (merge/review the PR, answer the owner, wait for the cloud session or a free core slot).")

def held_tick(now, held, lanes, raw, ready, state_file, send):
    """-> 'ok' | 'raised' | 'held'. held = {issue: holder text} of ready issues someone else holds. Raises ONE notice when lanes == 0, raw == ready == 0
    (no startable work: that case is the SOS) and held is not empty for STALL_MIN minutes; re-armed when a lane runs or the holds are gone."""
    try: st = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    out = "ok"
    if lanes > 0 or raw or ready or not held: st = {}
    else:
        st.setdefault("idle_since", now)
        if now - st["idle_since"] >= STALL_MIN * 60:
            if st.get("sent"): out = "held"
            elif send(held_message(held, int((now - st["idle_since"]) / 60))) == 0: st["sent"], out = now, "raised"
    try: Path(state_file).parent.mkdir(parents=True, exist_ok=True); Path(state_file).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return out

# ---------- #2740 the tick log: one capped row per watchdog call ----------
TICK_CAP = 1500     # ~50 h at one row per 2 min

def tick_row(now, tabs, lanes, raw, ready, refusal, st, blocker_text):
    """One row: time, lane tabs, working lanes, raw ready (all work waiting for the runner), startable ready, refusal code, idle since, blocker."""
    return {"ts": int(now), "tabs": list(tabs), "lanes": lanes, "raw": raw, "ready": ready, "refusal": refusal or "",
            "idle_since": (st or {}).get("idle_since"), "blocker": (blocker_text or "")[:160]}

def tick_rows(runs=None):
    try: lines = (Path(runs or RUNS) / "sos_ticks.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return []
    out = []
    for l in lines:
        try: out.append(json.loads(l))
        except ValueError: pass
    return out

def log_tick(runs, row, cap=TICK_CAP):
    """Append a row, keep the last `cap`. Never raises."""
    try:
        f = Path(runs) / "sos_ticks.jsonl"; f.parent.mkdir(parents=True, exist_ok=True)
        rows = (tick_rows(runs) + [row])[-cap:]
        f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    except Exception: pass

# ---------- #2750 one definition of a working lane ----------
MISMATCH_S = 600

def lane_view(tabs, working, finished=None):
    """-> (count or None, set of lane ids). A lane = a live run tab of an unfinished run, or an in-progress issue of lane_count.read_working (`working` = its record,
    None = the GitHub cache is stale/unreadable) even with no tab (a cloud lane). A leftover tab of a finished run (`finished(n)`) is no lane. No lane seen and the
    working count unknown -> None (unknown, never 0)."""
    fin = finished or (lambda n: False)
    ids = set()
    for t in tabs or []:
        m = re.match(r"run-(\d+)", t or "")
        if not (m and fin(int(m.group(1)))): ids.add(m.group(1) if m else str(t))
    if working is not None: ids |= {str(n) for n in working.get("labels", [])}
    return (len(ids) if ids or working is not None else None), ids

def mismatch(st, tabs_n, working_n, now):
    """-> ONE log text when the tab count and the working count have differed for MISMATCH_S, else None. st is kept; agreement or unknown re-arms it."""
    if working_n is None or tabs_n == working_n:
        st.clear(); return None
    st.setdefault("since", now)
    if now - st["since"] >= MISMATCH_S and not st.get("logged"):
        st["logged"] = True
        return f"sos: lane counts differ for {int((now - st['since']) / 60)} min: tabs {tabs_n}, working {working_n}"
    return None

# ---------- the real world (watchdog) ----------
def code_mtime(root=HERE):
    """Newest change of the runner code on disk (test files do not count)."""
    best = 0
    for p in Path(root).glob("*.py"):
        if p.name.startswith("test_"): continue
        try: best = max(best, p.stat().st_mtime)
        except OSError: pass
    return best

def proc_start(pid):
    """Epoch the process started (None when unknown)."""
    return __import__("procs").started(pid)

def poller_info(runs, alive):
    """-> (pid, started epoch, running lanes) of the live lanes poller, or None. Its own `started` field (lanes.py) first, else the process start time (an old poller has none)."""
    try: d = json.loads((Path(runs) / "lanes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    pid = d.get("pid")
    if not pid or not alive(int(pid)): return None
    t = d.get("started") or proc_start(pid)
    return (int(pid), float(t), len(d.get("issues") or [])) if t else None

def kill(pid): __import__("procs").stop(pid)

class World:
    """What the watchdog hands tick(): lanes = running run-<n> rows, ready = the issues the pass would start now."""
    def __init__(self, lanes, ready, runs, alive, send, log, raw=None, refusal=""):
        self.raw, self.refusal = raw, refusal
        self.lanes, self.ready, self.starts, self.poller, self.code = lanes, ready, starts(runs), poller_info(runs, alive), code_mtime()
        self.send, self.log, self.kill = send, log, kill
        self.restart = lambda pid: __import__("lanes").request_restart(runs, pid)
        self.runs, self.retired = runs, __import__("lanes").retired_count(runs, alive)
        self.drain = drain_holder(runs, alive, time.time())      # #2878
        try: import diskwatch; self.disk = diskwatch.stop_evidence(runs)      # #3038
        except Exception: self.disk = None

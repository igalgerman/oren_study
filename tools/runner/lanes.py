"""#289: ONE poller serves all cloud lanes (no run-<n> process per cloud lane).

The runner pass queues each cloud pick as .runs/lanes/<n>.json and makes sure ONE herdr window `lanes`
(`runner.py --lanes`) is live. That one process runs every cloud lane's flow (worker -> review -> fix -> merge) in a
thread, and all of them poll GitHub on the same minute grid (aligned_sleep), so one ghcache read answers all lanes at once.
It writes .runs/lanes.json {pid, issues, at} and exits after IDLE_S with nothing to do (the next pass starts it again).

The watchdog, observer and recover still see one `run-<n>` per lane: virtual(runs) lists them (no address) while the
poller is alive (or the issue is still queued). The #364 safety net cannot kill a virtual run: it asks with stop(runs, n);
the lane's wait loop sees stopped() and ends the run."""
from __future__ import annotations
import atomic_io as AW   # #5692
import json, os, threading, time
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import Pick

IDLE_S = 300
STEP_S = 10
RETIRED_STEP_S = 30               # #5847: a retired poller takes no pick, so it loops slower (its lane threads keep their own grid)
PASS_END_S = 60                   # #3144: a retired poller whose every run is past review PASS (holds no lane) ends after this long, so it frees its window name, but only when every run is handed over (head has PASS and TEST: PASS: only the merge wait left; re-queued at step merge)
AWAY_ASK_S = 60                   # #6061: a poller whose machine does not hold the control block asks again this often while its last lanes run
RETIRE_RETRY_S = 60               # #3000: a retired poller with a queued pick and no live primary poller tries the replacement start again this often
DRAIN_MAX_S = 180                 # #2878: a poller asked to restart takes no new pick for at most this long; then it retires and a poller on the new code takes the queue
MISMATCH = (TypeError, AttributeError, ImportError, NameError)   # #1195: what a half-reloaded code base throws

def _q(runs): return Path(runs) / "lanes"
def _state(runs): return Path(runs) / "lanes.json"

def queue(runs, issue: Pick) -> None:
    """Hand one cloud pick to the poller."""
    d = _q(runs); d.mkdir(parents=True, exist_ok=True)
    AW.write_text(d / f"{issue['number']}.json", json.dumps(issue, ensure_ascii=False))

def queued(runs) -> list[Pick]:
    """-> [issue dict] waiting to be picked up, oldest number first."""
    out = []
    for p in sorted(_q(runs).glob("*.json"), key=lambda p: int(p.stem) if p.stem.isdigit() else 0):
        try: out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError): pass
    return out

def take(runs, n):
    """#4798: -> True only for the caller that removed the queued pick; a second poller that saw the same file gets False and must not start it."""
    try: (_q(runs) / f"{n}.json").unlink(); return True
    except FileNotFoundError: return False

def _retired(runs, pid): return Path(runs) / f"lanes.{int(pid)}.json"

def write_state(runs, pid, nums, now=None, started=None, retired=False):
    """started = when this poller process began (#2595: the watchdog compares it with the code on disk).
    #2878: a retired poller (its drain limit passed, it runs only its old lanes now) writes lanes.<pid>.json and leaves lanes.json to the poller on the new code."""
    rec = json.dumps({"pid": pid, "issues": sorted(nums), "at": int(now or time.time()), "started": int(started or time.time())})
    try:
        if retired:
            AW.write_text(_retired(runs, pid), rec); clear_state(runs, pid, keep_retired=True)
        else: AW.write_text(_state(runs), rec)
    except OSError: pass

def clear_state(runs, pid, keep_retired=False):
    try:
        if json.loads(_state(runs).read_text(encoding="utf-8")).get("pid") == pid: _state(runs).unlink()
    except (OSError, ValueError): pass
    if not keep_retired: _retired(runs, pid).unlink(missing_ok=True)

def _states(runs):
    """-> [(state dict, retired?)] of every poller state file: lanes.json and the retired lanes.<pid>.json."""
    out = []
    for p in [_state(runs)] + sorted(Path(runs).glob("lanes.*.json")):
        try: out.append((json.loads(p.read_text(encoding="utf-8")), p != _state(runs)))
        except (OSError, ValueError): pass
    return out

def running_of(runs, alive, exclude=None):
    """#2878: issues run now by a live poller (retired ones too), except the poller `exclude`."""
    out = set()
    for st, _ in _states(runs):
        if st.get("pid") and int(st["pid"]) != exclude and alive(int(st["pid"])): out |= {int(n) for n in st.get("issues") or []}
    return out

def primary_alive(runs, alive):
    """#2878: True when the poller that takes new picks (lanes.json) is live."""
    try: st = json.loads(_state(runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    return bool(st.get("pid") and alive(int(st["pid"])))

def retired_count(runs, alive):
    """#3144: how many retired pollers are alive (each may hold a window name)."""
    return sum(1 for st, r in _states(runs) if r and st.get("pid") and alive(int(st["pid"])))

def is_queued(runs, n):
    """#2878: the pick is handed to the poller but no lane runs it yet: it waits, it holds no lane."""
    return (_q(runs) / f"{n}.json").exists()

def held(runs, alive) -> set[int]:
    """Issues the poller runs now (its pid alive) plus the queued ones."""
    out = {int(i["number"]) for i in queued(runs) if str(i.get("number", "")).isdigit()}
    return out | running_of(runs, alive)

def virtual(runs, alive, names=()):
    """Terminal-like rows `run-<n>` for the poller's lanes (no address: nothing to kill or read); names already listed are skipped.
    #2878: a pick still queued is `waiting`, a running one `working`."""
    have, ran = set(names), running_of(runs, alive)
    return [{"name": f"run-{n}", "state": "live", "status": "working" if n in ran else "waiting", "virtual": True} for n in sorted(held(runs, alive)) if f"run-{n}" not in have]

def with_virtual(terms, runs, alive):
    return list(terms) + virtual(runs, alive, [t.get("name") for t in terms if t.get("state") == "live"])

def stop(runs, n):
    d = Path(runs) / str(n); d.mkdir(parents=True, exist_ok=True)
    (d / "lanes_stop").write_text(str(int(time.time())), encoding="utf-8")

def stopped(runs, n):
    return (Path(runs) / str(n) / "lanes_stop").exists()

def clear_stop(runs, n):
    (Path(runs) / str(n) / "lanes_stop").unlink(missing_ok=True)

def _restart(runs): return Path(runs) / "lanes_restart"

def request_restart(runs, pid, now=None):
    """#2595: the watchdog asks poller `pid` (older than the code on disk) to exit once its running lanes finish; it takes no new pick meanwhile.
    #2878: that holds for DRAIN_MAX_S at most (the request records when it was made)."""
    try: _restart(runs).write_text(json.dumps({"pid": int(pid), "at": int(now or time.time())}), encoding="utf-8")
    except OSError: pass

def restart_info(runs):
    """-> (pid, asked-at epoch) of the restart request, or None. The old format (a bare pid) counts from the file's age."""
    try:
        raw = _restart(runs).read_text(encoding="utf-8").strip()
        try: d = json.loads(raw)
        except ValueError: d = None
        if isinstance(d, dict): return int(d.get("pid") or 0), float(d.get("at") or 0)
        return int(raw or 0), _restart(runs).stat().st_mtime
    except (OSError, ValueError): return None

def restart_asked(runs, pid, alive=None):
    """-> True when a restart was asked for this pid. A request for another poller is dropped when that poller is dead (or `alive` is not given);
    #2878: a live other poller keeps its request (a retired poller is still draining while the new one runs)."""
    info = restart_info(runs)
    if not info: return False
    if info[0] == pid: return True
    if alive is None or not alive(info[0]): _restart(runs).unlink(missing_ok=True)
    return False

def _alive(pid):
    """#2982, #5318: procs.alive (never os.kill on Windows: it TERMINATES the process there, so the replacement poller killed the retired one and crashed)."""
    return __import__("procs").alive(pid)

def aligned_sleep(s, clock=time.time, sleep=time.sleep):
    """Sleep up to the next multiple of s on the wall clock: every lane thread wakes at the same moment (one shared poll)."""
    sleep(s - clock() % s or s)

def serve(runs, process, done, pid=None, clock=time.time, sleep=time.sleep, idle_s=IDLE_S, step_s=STEP_S, start=None, alive=None, on_retire=None, log=None, post_pass=None, hand_over=None, heavy=None, placed=None):
    """The poller loop. process(issue) -> result text (runs the whole cloud lane); done(n, result) logs it and starts a pass.
    start(fn) runs fn in the background (a thread; tests run it inline). -> number of lanes served.
    #2878: asked to restart, it drains (no new pick) for DRAIN_MAX_S; with a pick still queued after that it RETIRES: its state moves to lanes.<pid>.json,
    on_retire() starts the poller on the new code (which takes the queue), and it only finishes its running lanes. Never two pollers on one issue.
    #5847: heavy() True asks for a restart when fewer than two retired pollers are alive. With both retirement slots occupied, keep taking picks.
    #6061: placed() -> '' or why this machine does not hold the control block (runner.not_here), asked before every pick: away = no new pick and no replacement poller; it ends once its running lanes finish, the picks stay queued."""
    pid = pid or os.getpid()
    alive = alive or _alive
    start = start or (lambda fn: threading.Thread(target=fn, daemon=True).start())
    running, served, idle_since = set(), 0, clock()
    began = clock()
    lock = threading.Lock()
    retried, retired = set(), [False]
    only_pass_since, issues_of = [None], {}
    last_try, last_ans = [None], [None]
    def try_retire():
        """#3000: start the replacement poller; a failure (exception or a bad answer) writes ONE line with the reason to log."""
        last_try[0], last_ans[0] = clock(), None
        jr("replaced", "drain limit: a queued pick waited, replacement poller on the new code started")
        why = ""
        try:
            res = on_retire()
            rc, out = (res + ("",))[:2] if isinstance(res, tuple) and res else (0, "")
            if rc and "name_taken" not in str(out).lower().replace(" ", "_"): why = f"rc {rc}: {str(out).strip()[:200]}"
            else: last_ans[0] = f"rc {rc}: {str(out).strip()[:100]}"      # answered fine: if no poller is live later, the retry says so
        except Exception as e: why = f"{e!r}"[:200]
        if why and log:
            try: log(f"lanes: poller {pid} retired, replacement poller NOT started ({why}); retrying in {RETIRE_RETRY_S} s")
            except Exception: pass
    away_at, away_why = [None], [""]
    def away():
        """#6061: '' or why this machine may not take a pick now. A yes is never kept: the block may move between two picks."""
        if not placed: return ""
        if away_why[0] and clock() - away_at[0] < AWAY_ASK_S: return away_why[0]
        why, was = placed(), away_why[0]
        away_at[0], away_why[0] = clock(), why
        if bool(why) != bool(was) and log:
            try: log(f"lanes: poller {pid} takes no new pick: {why}" if why else f"lanes: poller {pid} takes picks again: this machine holds the control block")
            except Exception: pass
        return why
    said_heavy = [False]
    def too_heavy():
        if not heavy or not heavy() or retired_count(runs, alive) >= 2: return False
        if not said_heavy[0] and log:
            try: log(f"lanes: poller {pid} is over its memory limit (#5847): it takes no new pick and ends once its lanes finish")
            except Exception: pass
        said_heavy[0] = True
        return True
    def save(): write_state(runs, pid, set(running), clock(), began, retired[0])
    def lane(issue):
        n = int(issue["number"])
        try: res = process(issue)
        except MISMATCH as e:
            if n not in retried:             # #1195: old and new modules mixed by a reload: not the issue's fault, run it again once
                retried.add(n)
                with lock: running.discard(n)
                save(); queue(runs, issue); return
            res = f"BLOCKED: lanes error {e!r}"
        except Exception as e: res = f"BLOCKED: lanes error {e!r}"
        with lock: running.discard(n)
        save()
        done(n, res)
    def jr(what, reason):                           # #3082: one journal event (never raises, never blocks the poller)
        try:
            import journal_events; journal_events.on_poller(runs, what, pid, reason, clock())
        except Exception: pass
    save()                                          # #2878: the state is on disk before the first pick (a second poller start sees this one)
    while True:
        draining = retired[0] or restart_asked(runs, pid, alive)    # #2595: on old code: no new pick, exit once the running lanes finish
        if not draining and too_heavy():                            # #5847, #6059
            draining = True
            request_restart(runs, pid, clock())
        if draining and not retired[0] and queued(runs):            # #2878: ...but not longer than DRAIN_MAX_S for a waiting pick
            info = restart_info(runs)
            if info and info[0] == pid and clock() - info[1] >= DRAIN_MAX_S and not away():
                retired[0] = True; save()
                if on_retire: try_retire()
        elif retired[0] and on_retire and queued(runs) and not primary_alive(runs, alive) and last_try[0] is not None and clock() - last_try[0] >= RETIRE_RETRY_S and not away():
            if last_ans[0] is not None and log:                     # #3000: the start answered ok but no poller came up: one line per retry
                try: log(f"lanes: poller {pid}: previous replacement start answered {last_ans[0]} but no primary poller is live after {RETIRE_RETRY_S} s; retrying")
                except Exception: pass
            try_retire()                                            # #3000: nobody took the queue: try the start again
        others = running_of(runs, alive, exclude=pid)               # #2878: an issue another (retired) poller still runs is never started a second time
        moved = "" if draining or not queued(runs) else away()          # #6061
        for issue in ([] if draining or moved else queued(runs)):
            n = int(issue["number"])
            with lock:
                if n in running or n in others: continue    # its earlier run is still ending (a #364 stop): start it after that
                running.add(n); issues_of[n] = issue
            if not take(runs, n):                   # #4798: another poller took this pick first: it runs the lane, we do not
                with lock: running.discard(n); issues_of.pop(n, None)
                continue
            clear_stop(runs, n); served += 1
            save()
            start(lambda i=issue: lane(i))
        with lock: busy = bool(running)
        save()
        if retired[0] and busy and post_pass and hand_over:                       # #3144: only post-PASS runs left (no lane held): end instead of keeping the window name for 30 min
            with lock: only_pass = all(post_pass(n) for n in running)
            if not only_pass: only_pass_since[0] = None
            elif only_pass_since[0] is None: only_pass_since[0] = clock()
            elif clock() - only_pass_since[0] >= PASS_END_S:
                with lock: mine = sorted(running)
                try: ok = hand_over([issues_of.get(n) or {"number": n} for n in mine])     # all runs checked first, then the resume steps stored; a run whose review or tester may still run keeps the poller up
                except Exception: ok = False
                if not ok: only_pass_since[0] = clock() + 10 * PASS_END_S       # try again much later
                else:
                    for n in mine: queue(runs, issues_of.get(n) or {"number": n})   # the primary poller adopts each run at its stored step: no second review or tester session
                    if log:
                        try: log(f"lanes: retired poller {pid} ends: its {len(mine)} run(s) are past review PASS and hold no lane; handed over (PASS + TEST: PASS, re-queued at step merge) (#3144)")
                        except Exception: pass
                    jr("exit", "retired: only post-PASS runs left"); clear_state(runs, pid); return served
        if (draining or moved) and not busy:                   # the queued picks stay queued: the next pass starts a poller on the new code
            info = restart_info(runs)
            if not info or info[0] == pid: _restart(runs).unlink(missing_ok=True)
            jr("exit", "over its memory limit (#5847), lanes finished" if said_heavy[0] else f"no new pick on this machine: {moved}" if moved else "restart: asked to exit on old code, lanes finished"); clear_state(runs, pid); return served
        if busy or queued(runs): idle_since = clock()
        elif clock() - idle_since >= idle_s:
            jr("exit", "idle: nothing to do"); clear_state(runs, pid)
            if not queued(runs): return served      # a pick that arrived while we stopped keeps us going
            save(); idle_since = clock()
        sleep(RETIRED_STEP_S if retired[0] else step_s)

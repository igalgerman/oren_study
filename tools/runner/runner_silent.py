"""The silent cloud worker's follow-up (#1057), split from runner.py (#5576: it may not grow, #5450): restart or owner push, and the lost-minutes line.
runner.py re-exports every name here (`from runner_silent import *`); runner's names are read through _R() at call time."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['RED_DEAD_S', 'silent_action', 'push_silent', 'record_silence', 'silence_line', 'wait_remote', 'stop_silent_fix']

RED_DEAD_S = 600      # #5576: a silent session on a red-main P0 is replaced after 10 min, at once (never back to the queue first)

def silent_action(resumes):
    """First silence of the issue -> restart; silent again after that restart -> owner push."""
    return "restart" if resumes < 1 else "push"

def push_silent(n, url, minutes):
    try:
        import owner_push; owner_push.send(f"cloud worker for #{n} silent {minutes} min after a nudge and a restart ({url}); needs a look")
    except Exception: pass

def record_silence(n, minutes, now=None):
    now = _R().time.time() if now is None else now
    try:
        _R().RUNS.mkdir(parents=True, exist_ok=True)
        with open(_R().RUNS / "silence.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"t": now, "n": n, "min": minutes}) + chr(10))
    except OSError: pass

def silence_line(now=None):
    """The daily line: cloud minutes lost to silent workers in the last 24 h."""
    now = _R().time.time() if now is None else now
    rows = []
    try:
        for l in (_R().RUNS / "silence.jsonl").read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if now - d.get("t", 0) < 24 * 3600: rows.append(d)
    except OSError: pass
    return f"SILENCE: {sum(d.get('min', 0) for d in rows)} cloud minutes lost to silent workers in 24 h ({len(rows)} runs)"

def wait_remote(get_status, sleep, clock, timeout_s=3 * 3600, poll_s=60, ended=None, life=None, dead_s=None, nudge=None, nudge_s=None, warn=None, warn_s=None, waiting_on=None):
    """Pure loop (#133): poll the GitHub-based status until it is done/stuck/question. Returns that status dict, or {'state': 'timeout'}.
    ended() True (#234: issue closed / lane PR merged elsewhere) -> {'state': 'ended'}.
    #841: life() = a signature of the session's signs of life (comments, branch heads); it and the status unchanged for dead_s -> {'state': 'dead', 'minutes': n}.
    A life() that fails is no news either way (never counts as death).
    #1057: nudge() is called ONCE when the session has been silent nudge_s; any sign of life re-arms it. A failing nudge is ignored.
    #1339: warn() is called ONCE when the run is warn_s old (warn only, nothing is stopped; warn_s None = off). A failing warn is ignored."""
    start = clock(); sig = None; seen = start; nudged = False; warned = False
    while True:
        try: st = get_status()
        except _R().subprocess.TimeoutExpired: st = {}         # #284: a gh timeout under load: just poll again
        if st.get("state") in ("done", "stuck", "question"):
            return st
        if ended and ended():
            return {"state": "ended", "line": "", "pr": st.get("pr")}
        if waiting_on is not None and not waiting_on():
            return {"state": "lock_released"}
        if timeout_s is not None and clock() - start >= timeout_s:
            return {"state": "timeout", "line": "", "pr": st.get("pr")}
        if warn and warn_s and not warned and clock() - start >= warn_s:
            warned = True
            try: warn()
            except Exception: pass
        if life and dead_s:
            try: cur = (st.get("state"), (st.get("pr") or {}).get("number"), life())
            except Exception: cur = None
            if cur is not None and cur != sig: sig, seen, nudged = cur, clock(), False
            elif cur is not None:
                if nudge and nudge_s and not nudged and clock() - seen >= nudge_s:
                    nudged = True
                    try: nudge()
                    except Exception: pass
                if clock() - seen >= dead_s:
                    return {"state": "dead", "line": "", "pr": st.get("pr"), "minutes": int((clock() - seen) // 60)}
        sleep(poll_s)

def stop_silent_fix(n, session, minutes, clock, stop):
    """Record the first silence even when stopping and replacing the session fails."""
    R = _R()
    R.record_silence(n, minutes, now=clock())
    return bool(session and (stop or R.remote.stop)(session))

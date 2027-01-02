"""The silent cloud worker's follow-up (#1057), split from runner.py (#5576: it may not grow, #5450): restart or owner push, and the lost-minutes line.
runner.py re-exports every name here (`from runner_silent import *`); runner's names are read through _R() at call time."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['RED_DEAD_S', 'silent_action', 'push_silent', 'record_silence', 'silence_line', 'wait_remote', 'note_restart']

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
    #1339: warn() is called ONCE when the run is warn_s old (warn only, nothing is stopped; warn_s None = off). A failing warn is ignored.
    #6057: waiting_on() = is the round we wait for (the fix lock's holder) still alive? No longer -> one last status read (its RESULT may have come
    between the two reads), then {'state': 'lock_released'}. timeout_s None = no time limit (the holder's lock limit ends the wait)."""
    def read():
        try: return get_status()
        except _R().subprocess.TimeoutExpired: return {}         # #284: a gh timeout under load: just poll again
    start = clock(); sig = None; seen = start; nudged = False; warned = False
    while True:
        st = read()
        if st.get("state") in ("done", "stuck", "question"):
            return st
        if ended and ended():
            return {**st, "state": "ended", "line": ""}
        if waiting_on is not None and not waiting_on():
            st = read()
            return st if st.get("state") in ("done", "stuck", "question") else {"state": "lock_released"}
        if timeout_s is not None and clock() - start >= timeout_s:
            return {**st, "state": "timeout", "line": ""}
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
                    return {**st, "state": "dead", "line": "", "minutes": int((clock() - seen) // 60)}
        sleep(poll_s)

def note_restart(n, what, minutes, clock):
    """#6057: a red main replaces a silent session at once: record this first silence and log it, before the new session starts (also when that start is refused).
    The old session is not stopped: that needs the Claude login token, which the factory never reads or sends (owner, 29 Dec)."""
    R = _R()
    R.record_silence(n, minutes, now=clock())
    R.log_line(f"{R.now()} #{n}: cloud {what} session silent for {minutes} min and main is red: starting one new session (the old one is not stopped)")

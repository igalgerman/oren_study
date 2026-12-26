"""The pause of cloud starts after a failed one (#137, #5596), split from runner.py (#4912): a refusal by the cloud = 1 h; a network error
is no refusal: 3 min, doubled while it repeats. State: .runs/remote_refused.json {at, until, error, issue, tfails}.
runner.py re-exports every name here (`from runner_pause import *`). Runner's names are read through _R() at call time, so a fake set on runner
reaches this code (test_runner_split.py checks it)."""
import atomic_io as AW   # #5692
import json, re, sys

def _R(): return sys.modules["runner"]

__all__ = ['REFUSE_PAUSE_S', 'TRANSIENT_FIRST_S', 'TRANSIENT_RE', 'refusal_state', 'pause_end', 'remote_paused', 'pause_why', 'note_due',
           'write_refusal', 'record_refusal', 'fail_status', 'note_started', 'answer_lost', 'hold_lost', 'blip_until']

REFUSE_PAUSE_S = 3600   # #137: after a refused cloud start: no new cloud start, and at most one orchestrator note, per hour
TRANSIENT_FIRST_S = 180  # #5596: a network error is no refusal by the cloud: 3 min, doubled while it repeats, up to REFUSE_PAUSE_S
NO_CONNECT = r"\bconnect E[A-Z]+|ECONNREFUSED|ENOTFOUND|EAI_AGAIN|ENETUNREACH|EHOSTUNREACH"      # the request never reached the cloud
TRANSIENT_RE = re.compile(rf"ECONNRESET|ETIMEDOUT|ECONNABORTED|EPIPE|socket hang ?up|timeout of \d+ ?ms exceeded|\bnetwork error\b|{NO_CONNECT}", re.I)

def refusal_state():
    try: return json.loads((_R().RUNS / "remote_refused.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def pause_end(state):
    return state.get("until", state.get("at", -REFUSE_PAUSE_S) + REFUSE_PAUSE_S)

def remote_paused(state, now):
    return now < pause_end(state)

def pause_why(state, now):
    """#1364: the cloud refusal pause as text (reason + end time) for the pass and --dry-run; '' when no pause is on."""
    if not remote_paused(state, now): return ""
    end = _R().time.strftime("%H:%M", _R().time.localtime(pause_end(state)))
    if _R().login_watch.active(): return f"cloud starts paused: login revoked, waiting for the owner to log in (probe every 5 min): {str(state.get('error', '?'))[:80]}"
    return f"cloud starts paused until {end}: {str(state.get('error', '?'))[:120]} (#{state.get('issue', '?')})"

def note_due(state, now, key="noted"):
    return now - state.get(key, -REFUSE_PAUSE_S) >= REFUSE_PAUSE_S

def write_refusal(st):
    _R().RUNS.mkdir(parents=True, exist_ok=True)
    AW.write_text(_R().RUNS / "remote_refused.json", json.dumps(st))

def fail_status(error):
    return "cloud start network error" if TRANSIENT_RE.search(error) else "cloud start refused"

def record_refusal(n, error, now=None):
    """Remember the refusal (pauses cloud starts: 1 h; a network error far shorter, #5596); one orchestrator note + watchdog.log line per hour. -> True when noted."""
    now = _R().time.time() if now is None else now
    network = bool(TRANSIENT_RE.search(error))
    with _R().FileLock("remote_refused", wait=True):
        st = _R().refusal_state()
        if network:
            if remote_paused(st, now): return False      # the same blip hit another lane, or a longer pause is on: nothing changes
            fails = st.get("tfails", 0) + 1 if now - pause_end(st) < REFUSE_PAUSE_S else 1      # in a row: failed again within 1 h of the last pause's end
            pause, key = min(REFUSE_PAUSE_S, TRANSIENT_FIRST_S * 2 ** min(fails - 1, 10)), "noted_blip"      # own note throttle: a blip never silences a real refusal
            st["tfails"] = fails
        else:
            pause, key = REFUSE_PAUSE_S, "noted"
            st.pop("tfails", None)
        due = note_due(st, now, key)
        st.update(at=now, until=now + pause, error=error[:300], issue=n)
        if due: st[key] = now
        write_refusal(st)
    try: _R().login_watch.on_refusal(error, now, _R().login_watch.default_card, _R().owner_push_send)   # #2749: a revoked login = one owner card + one push per 3 h
    except Exception: pass
    if due:
        msg = f"{fail_status(error)} for #{n}: {error[:200]} - cloud starts paused {pause // 60} min; issues run locally if a local lane is free, else wait"
        with open(_R().RUNS / "watchdog.log", "a", encoding="utf-8") as f:
            f.write(_R().time.strftime("%Y-%m-%d %H:%M:%S ", _R().time.localtime(now)) + msg + chr(10))
        _R().tell_orchestrator(msg)
    return due

def answer_lost(error):
    """#5596: a network error after the request went out (the client's timeout, a reset): the cloud may have made the session all the same, and no
    command lists cloud sessions. The caller holds this one issue, so a retry or another provider does not become a second worker on it."""
    return bool(TRANSIENT_RE.search(error or "")) and not re.search(NO_CONNECT, error or "", re.I)

def hold_lost(n, error):
    """#5596: a start whose answer was lost: the short pause for all, and #n alone is held 1 h: no second worker (cloud, local or another provider)
    beside a session that may be alive. After the hold fresh_probe sees that session's branch or PR. -> True when it did."""
    if not answer_lost(error): return False
    _R().record_refusal(n, error); _R().record_issue_hold(n, error, tell=False)
    return True

def blip_until(error):
    """#5596: when the pause of a network error ends (epoch s); None for a real refusal."""
    return pause_end(_R().refusal_state()) if TRANSIENT_RE.search(error or "") else None

def note_started():
    """#5596: a cloud start worked: the next network error is a single one again."""
    with _R().FileLock("remote_refused", wait=True):
        st = _R().refusal_state()
        if st.pop("tfails", None): write_refusal(st)

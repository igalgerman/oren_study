"""#2749 (postmortem 2741 F6): a revoked cloud login is an owner-only step. The refused start pauses cloud starts (runner.REFUSE_PAUSE_S);
this module (1) makes ONE owner to-do card + ONE push for it, none again within 3 h, (2) probes the login every 5 min and ends the pause at the
first success, (3) gives the stall alarms the cause (`login-revoked`, runner.refusal_code). State: .runs/login_revoked.json {at, noted, probe}."""
import json, os, re, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = RUNS / "login_revoked.json"
NOTE_S = 3 * 3600
PROBE_S = 300
LOGIN_RE = re.compile(r"login (revoked|expired|required|failed)|(revoked|expired) (login|session|token)|(login|session|token)( has| have| is| was)?( been)? (revoked|expired)|not logged in|please run /?login|run claude (/)?login|claude[^\n]{0,40}(401|unauthori[sz]ed)", re.I)

def is_login_error(error):
    return bool(LOGIN_RE.search(error or ""))

def _read(f):
    try: return json.loads(Path(f or STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _write(st, f):
    f = Path(f or STATE)
    try: f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def _kept(st):
    """A resume ends the pause but keeps the 3 h push mark: a false-OK probe followed by a new refusal must not push the owner again."""
    return {"noted": st["noted"]} if st.get("noted") else {}

def active(f=None):
    return bool(_read(f).get("at"))

def why(f=None):
    return "login revoked: the cloud login needs the owner" if active(f) else ""

CARD = {"title_he": "להתחבר מחדש ל-Claude (ההתחברות לענן בוטלה)",
        "steps_he": ["לפתוח טרמינל במחשב", "להריץ: claude auth login", "להשלים את ההתחברות בדפדפן"],
        "check": "cloud-login"}

def on_refusal(error, now, card, push, f=None):
    """A refused cloud start: a login error opens the pause record; ONE card + ONE push, none again within 3 h. -> True when announced."""
    if not is_login_error(error): return False
    st = _read(f); due = now - st.get("noted", -NOTE_S) >= NOTE_S
    st.update(at=st.get("at") or now, error=(error or "")[:200], probe=st.get("probe", now))
    if due: st["noted"] = now
    _write(st, f)
    if not due: return False
    try: card(dict(CARD))
    except Exception: pass
    try: push("הענן לא עובד: ההתחברות ל-Claude בוטלה. מחכה לך כרטיס עם 3 צעדים; ההמשך יתחיל לבד תוך 5 דקות מההתחברות.")
    except Exception: pass
    return True

def default_check():
    """The cheap login check: `claude auth status` (no model call, no session)."""
    import remote
    rc, out = remote.sh([remote.CLAUDE, "auth", "status"], env=remote.clean_env())
    try:
        d = json.loads(out)
        if isinstance(d, dict) and "loggedIn" in d: return rc == 0 and d["loggedIn"] is True   # exit 0 with loggedIn false is NOT logged in
    except ValueError: pass
    return rc == 0 and not is_login_error(out) and not re.search(r"not logged in|logged out", out or "", re.I)

def probe(now, check, clear, f=None):
    """Every 5 min while a revoke is on: check the login; the first success clears the pause. -> idle | wait | failed | resumed."""
    st = _read(f)
    if not st.get("at"): return "idle"
    if now - st.get("probe", 0) < PROBE_S and st.get("probed"): return "wait"
    st["probe"] = now; st["probed"] = True
    try: ok = bool(check())
    except Exception: ok = False
    if ok:
        try: clear()
        finally: _write(_kept(st), f)
        return "resumed"
    _write(st, f)
    return "failed"

def resume(runs=None):
    """End the pause now: drop the refusal record so cloud starts resume on the next pass."""
    runs = Path(runs or RUNS)
    try: (runs / "remote_refused.json").unlink()
    except OSError: pass
    f = runs / "login_revoked.json"; _write(_kept(_read(f)), f)

def default_card(item):
    """The owner to-do card (#895): project/repo of the infra registry entry, one card per revoke (the key is stable: an open card is 'exists')."""
    import owner_todo as OT, console_mirror as CM
    c = CM.conf()
    if not c: return False
    repo = OT.repo_of("infra")
    it = OT.build("infra", repo, 2749, item["title_he"], item["steps_he"], item["check"], "step", "cloud-login-revoked")
    return OT.add(c, it, OT.Ctx()) in ("added", "exists")

def tick(now=None):
    """Watchdog tick (every 5 min): probe while a revoke is on; the first success ends the pause. -> the probe result."""
    now = time.time() if now is None else now
    r = probe(now, default_check, resume)
    if r == "resumed":
        try:
            import owner_push; owner_push.send("הענן חזר לעבוד: ההתחברות תקינה, ההרצות בענן ממשיכות.", silent=True)
        except Exception: pass
    return r

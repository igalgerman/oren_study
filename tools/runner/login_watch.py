"""#2749 (postmortem 2741 F6): a revoked cloud login is an owner-only step. The refused start pauses cloud starts (runner.REFUSE_PAUSE_S);
this module (1) makes ONE owner to-do card + ONE push for it, none again within 3 h, (2) probes the login every 5 min and ends the pause at the
first success, (3) gives the stall alarms the cause (`login-revoked`, runner.refusal_code). State: .runs/login_revoked.json {at, noted, probe}.
#5722: the days left of each tool login (Claude, GitHub, Drive) on this machine, read once an hour; 7 days or less = ONE owner to-do item for the
daily reminder, no push. Only expiry times are read and kept, never a token. `python3 tools/runner/login_watch.py` prints one line per login.
State: .runs/login_days.json {read_at, tools: {name: {ok, expiry, told}}}."""
import json, math, os, re, subprocess, sys, time
from datetime import datetime
from pathlib import Path
HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = RUNS / "login_revoked.json"
IS_PC = os.name == "nt"
NOTE_S = 3 * 3600
PROBE_S = 300
DAYS_STATE = RUNS / "login_days.json"
DAYS_EVERY_S, WARN_DAYS, DAY = 3600, 7, 86400
TOOLS = ("Claude", "GitHub", "Drive")
LOGIN_STEPS = {"Claude": ["לפתוח טרמינל במחשב של המפעל", "להריץ: claude auth login", "להשלים את ההתחברות בדפדפן"],
               "GitHub": ["לפתוח טרמינל במחשב של המפעל", "להריץ: gh auth login", "להשלים את ההתחברות בדפדפן"],
               "Drive": ["לפתוח טרמינל במחשב של המפעל", "להריץ: python tools/backup/drive.py connect", "להדביק client id ו-secret ולאשר בדף של Google"]}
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

SERVER_LOGIN = "ssh -t factory .local/bin/claude auth login"

def on_refusal(error, now, card, push, f=None):
    """A refused cloud start: a login error opens the pause record; ONE card + ONE push, none again within 3 h. -> True when announced."""
    if not is_login_error(error): return False
    st = _read(f); due = now - st.get("noted", -NOTE_S) >= NOTE_S
    st.update(at=st.get("at") or now, error=(error or "")[:200], probe=st.get("probe", now))
    if due: st["noted"] = now
    _write(st, f)
    if not due: return False
    item = dict(CARD)
    if IS_PC:
        instructions = "מחכה לך כרטיס עם 3 צעדים; ההמשך יתחיל לבד תוך 5 דקות מההתחברות."
    else:
        item["steps_he"] = [SERVER_LOGIN]
        instructions = f"ההמשך יתחיל לבד תוך 5 דקות מההתחברות. פקודת ההתחברות לשרת:\n{SERVER_LOGIN}"
    try: card(item)
    except Exception: pass
    try: push(f"הענן לא עובד: ההתחברות ל-Claude בוטלה. {instructions}")
    except Exception: pass
    return True

def default_check():
    """The cheap login check: `claude auth status` (no model call, no session)."""
    import remote
    rc, out = remote.sh([remote.claude(), "auth", "status"], env=remote.clean_env())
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
    from runner import FileLock
    with FileLock("remote_refused", wait=True, runs=runs):
        try: (runs / "remote_refused.json").unlink()
        except OSError: pass
    f = runs / "login_revoked.json"; _write(_kept(_read(f)), f)

def default_card(item):
    """The owner to-do card (#895): project/repo of the infra registry entry, one card per revoke (the key is stable: an open card is 'exists')."""
    import owner_todo as OT, console_mirror as CM
    c = CM.conf()
    if not c: return False
    repo = OT.repo_of("infra")
    it = OT.build("infra", repo, 2749, item["title_he"], item["steps_he"], item["check"], "step", "cloud-login-revoked", keep="account-click", waits_for="עבודת הענן, עד שההתחברות הישנה מבוטלת")
    return OT.add(c, it, OT.Ctx()) in ("added", "exists")

# ---------- #5722: days left per login. Each reader -> (the login was read, expiry epoch or None = it cannot be told) ----------
def _run(argv):
    if os.environ.get("OREN_TEST"): return None, ""       # no real GitHub call from a test
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return None, ""
    return p.returncode, p.stdout.decode("utf-8", "replace")

def expiry_claude(path=None):
    """The refresh token's expiry in the CLI's login file, when it has one. `expiresAt` is the hours-long access token, not the login."""
    path = Path(path or Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / ".credentials.json")
    try: d = json.loads(path.read_text(encoding="utf-8"))["claudeAiOauth"]
    except (OSError, ValueError, KeyError, TypeError): return False, None
    ms = d.get("refreshTokenExpiresAt") if isinstance(d, dict) else None
    return True, ms / 1000 if isinstance(ms, (int, float)) and ms > 0 else None

def expiry_github(run=_run):
    """GitHub names the expiry of a token that has one in an answer header; only the headers are read."""
    rc, out = run(["gh", "api", "-i", "user"])
    if rc != 0: return False, None
    head = re.split(r"\r?\n\r?\n", out, maxsplit=1)[0]
    m = re.search(r"^github-authentication-token-expiration:\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (UTC|[+-]\d{4})\s*$", head, re.I | re.M)
    if not m: return True, None
    return True, int(datetime.strptime(f"{m[1]} {'+0000' if m[2].upper() == 'UTC' else m[2]}", "%Y-%m-%d %H:%M:%S %z").timestamp())

def expiry_drive(now, form=None, token=None):
    """Google says `refresh_token_expires_in` when the saved Drive login is time limited. The access token it gives back is dropped."""
    try:
        if form is None or token is None:
            sys.path.insert(0, str(HERE.parent / "backup"))
            import drive
            form, token = form or drive._form, token or drive.token_file()
        t = json.loads(Path(token).read_text(encoding="utf-8"))
        code, d = form("/token", client_id=t["client_id"], client_secret=t["client_secret"], refresh_token=t["refresh_token"], grant_type="refresh_token")
    except Exception: return False, None          # not connected, or Google unreachable; never the text of the error (it may quote the request)
    if code != 200: return False, None
    left = d.get("refresh_token_expires_in")
    return True, now + left if isinstance(left, (int, float)) else None

def read_expiries(now):
    return {"Claude": expiry_claude(), "GitHub": expiry_github(), "Drive": expiry_drive(now)}

def days_left(expiry, now):
    return max(0, math.ceil((expiry - now) / DAY))

def line(tool, expiry, now):
    if expiry is None: return f"{tool}: expiry cannot be read"
    n = days_left(expiry, now)
    return f"{tool}: {n} day{'' if n == 1 else 's'} left"

def days_item(tool, expiry):
    date = time.strftime("%Y-%m-%d", time.gmtime(expiry))
    return {"title_he": f"לחדש את ההתחברות ל-{tool} (תפוג ב-{date[8:]}.{date[5:7]})", "steps_he": LOGIN_STEPS[tool],
            "check": f"login-days:{tool}", "slug": f"login-days-{tool.lower()}-{date}"}

def days_card(item):
    """The ONE owner to-do item (#895); no push: the daily reminder carries it (owner_todo.pings_at_once). -> True when it is on the list."""
    import owner_todo as OT, console_mirror as CM
    c = CM.conf()
    if not c: return False
    it = OT.build("infra", OT.repo_of("infra"), 5722, item["title_he"], item["steps_he"], item["check"], "step", item["slug"],
                  why="ההתחברות עומדת לפוג והעבודה תיעצר", why_you="רק אתה יכול להתחבר לחשבון שלך", keep="account-click", waits_for="העבודה של הסוכנים, שתיעצר כשההתחברות תפוג")
    return OT.add(c, it, OT.Ctx()) in ("added", "exists", "done")

def days_tick(now, read=read_expiries, card=days_card, f=None, log=print):
    """Once an hour: one line per login; a login with WARN_DAYS or less left gets its item once (again only for a new expiry, or if the list was unreachable)."""
    f = f or DAYS_STATE
    st = _read(f)
    if now - st.get("read_at", 0) < DAYS_EVERY_S: return
    tools = st.setdefault("tools", {})
    for tool, (ok, expiry) in read(now).items():
        rec = tools.setdefault(tool, {})
        rec.update(ok=ok)
        if ok: rec["expiry"] = expiry
        log("login: " + line(tool, expiry, now))
        if not ok or expiry is None or days_left(expiry, now) > WARN_DAYS or abs(expiry - rec.get("told", -DAY)) < DAY: continue
        try:
            if card(days_item(tool, expiry)): rec["told"] = expiry
        except Exception as e: log(f"login item for {tool} failed: {type(e).__name__}")
    st["read_at"] = now
    _write(st, f)

def days_ok(tool, now=None, f=None):
    """The item's done check: True = renewed (more than WARN_DAYS left, or no expiry now), False = still due, None = not read."""
    rec = (_read(f or DAYS_STATE).get("tools") or {}).get(tool) or {}
    if not rec.get("ok"): return None
    return rec.get("expiry") is None or days_left(rec["expiry"], time.time() if now is None else now) > WARN_DAYS

def tick(now=None, log=print):
    """Watchdog tick (every 5 min): probe while a revoke is on; the first success ends the pause. -> the probe result.
    #5722: also reads the days left of the logins (once an hour)."""
    now = time.time() if now is None else now
    try: days_tick(now, log=log)
    except Exception as e: log(f"login days: {type(e).__name__}")
    r = probe(now, default_check, resume)
    if r == "resumed":
        try:
            import owner_push; owner_push.send("הענן חזר לעבוד: ההתחברות תקינה, ההרצות בענן ממשיכות.", silent=True)
        except Exception: pass
    return r

def main(argv):
    if argv:
        print("usage: login_watch.py"); return 2
    now = time.time()
    for tool, (_, expiry) in read_expiries(now).items(): print(line(tool, expiry, now))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

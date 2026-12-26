"""#829: the repo interaction limit (collaborators only) ends after at most 6 months; the owner must renew it.
Deterministic (no AI): for each public repo read `gh api repos/<repo>/interaction-limits` -> expires_at. One alarm (watchdog tell + owner push)
14 days before the expiry, repeated once a day until renewed; a limit already gone (empty answer) is an immediate alarm.
#1388: each repo is read with the App first and, when the App is refused, with the owner login (the same read the owner can do); a repo that stays
unreadable for 24 hours gives ONE alarm to the orchestrator (never the owner) naming the repo and the last error; a read that works clears it.
#1820: a private repo (visibility read first, or GitHub's 405 'not available for private repositories') is skipped: no alarm, no unreadable state.
State: .runs/interaction_limit.json {sent: {repo: last alarm}, unreadable: {repo: {since, err, alarmed}}}. Never renews anything or changes any permission itself."""
import json, os, time
import repos, localcfg   # localcfg: #1837
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
try: _C = localcfg.load(HERE)
except Exception: _C = {}
REPOS = list(_C.get("interaction_limit_repos", repos.both(repos.INFRA, repos.GAME) + ([repos.DATA] if repos.DATA else [])))   # #792: INFRA, GAME and DATA from config
WARN_DAYS, EVERY_H, STATE = 14, 24, "interaction_limit.json"
UNREADABLE_H = 24      # #1388: unreadable this long = one alarm to the orchestrator
LOGINS = ("app", "owner")

def command(repo):
    return f"gh api -X PUT repos/{repo}/interaction-limits -f limit=collaborators_only -f expiry=six_months"

def expiry(answer):
    """Pure: the gh answer -> epoch of expires_at, or 0 when the limit is gone (empty answer / no expires_at); None = unreadable."""
    try: d = json.loads(answer)
    except Exception: return None
    if not isinstance(d, dict): return None
    e = d.get("expires_at")
    if not e: return 0
    try: return time.mktime(time.strptime(e[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except ValueError: return None

def alarm(repo, exp, now):
    """Pure: the alarm text, or '' when quiet."""
    cmd = f"Owner: run once in a terminal: {command(repo)} , then write in the chat \"חודש\" (renews for 6 months)."
    if exp == 0: return f"The interaction limit (collaborators only) of {repo} is gone. {cmd}"
    if exp - now > WARN_DAYS * 86400: return ""
    date = time.strftime("%Y-%m-%d", time.gmtime(exp))
    return f"The interaction limit (collaborators only) of {repo} expires on {date}. {cmd}"

def _fetch(repo, login="app"):
    """#1388: -> (rc, output) of the read as `login`: 'app' = the bots' GitHub App token, 'owner' = the owner's login."""
    import runner as R, ghauth
    return R.run(["gh", "api", f"repos/{repo}/interaction-limits"], env={ghauth.OWNER: "1"} if login == "owner" else None, timeout=60)

PRIVATE = "private"   # #1820: read() answer for a private repo
PRIVATE_405 = "not available for private repositories"      # #1820: GitHub's own answer for a private repo: it needs no limit

def _private(repo):
    """#1820: True when the repo is private (visibility read first, with the App then the owner login); unreadable = False (then the limit read decides)."""
    import runner as R, ghauth
    for env in (None, {ghauth.OWNER: "1"}):
        rc, out = R.run(["gh", "api", f"repos/{repo}", "--jq", ".private"], env=env, timeout=60)
        if rc == 0 and (out or "").strip() in ("true", "false"): return out.strip() == "true"
    return False

def read(repo, fetch):
    """#1388: -> (expiry or None, error text): the first login that answers wins (the owner login is asked only when the App is refused)."""
    err = "no answer"
    for login in LOGINS:
        rc, out = fetch(repo, login)
        if rc != 0 and PRIVATE_405 in (out or ""): return PRIVATE, ""      # #1820: never an unreadable state
        if rc == 0:
            e = expiry(out)
            if e is not None: return e, ""
            err = f"{login}: unparsable answer"
        else: err = f"{login}: {(out or '').strip().splitlines()[0][:120] if (out or '').strip() else 'rc ' + str(rc)}"
    return None, err

def tick(tell=print, log=print, now=None, send=None, fetch=None, repos=None, private=None):
    now = now or time.time()
    try: d = json.loads((RUNS / STATE).read_text(encoding="utf-8"))
    except Exception: d = {}
    sent, texts, orch = dict(d.get("sent", {})), [], []
    unread = {r: dict(v) for r, v in (d.get("unreadable") or {}).items()}
    keep = {}
    if private is None: private = _private if fetch is None else (lambda r: False)     # an injected fetch (tests) has no visibility read
    for repo in repos or REPOS:
        if private(repo): sent.pop(repo, None); continue                   # #1820: a private repo needs no interaction limit: no read, no state, no alarm
        e, err = read(repo, fetch or _fetch)
        if e == PRIVATE: sent.pop(repo, None); continue
        if e is None:
            log(f"interaction limit of {repo} unreadable ({err})")
            u = unread.get(repo) or {"since": now, "alarmed": False}
            u["err"] = err
            if not u.get("alarmed") and now - u["since"] >= UNREADABLE_H * 3600 - 300:
                u["alarmed"] = True
                orch.append(f"The interaction limit of {repo} has been unreadable for {UNREADABLE_H} hours (last error: {err}), so an expiring limit would go unnoticed. "
                            f"Orchestrator: check the read `gh api repos/{repo}/interaction-limits` with the App and the owner login; if a permission is missing, it is ONE owner to-do item (#895).")
            keep[repo] = u; continue
        text = alarm(repo, e, now)
        if not text: sent.pop(repo, None); continue            # fine or renewed: cleared
        if now - sent.get(repo, 0) < EVERY_H * 3600 - 300: continue
        sent[repo] = now; texts.append("ALARM (interaction limit): " + text)
    try:
        RUNS.mkdir(exist_ok=True)
        (RUNS / STATE).write_text(json.dumps({"sent": sent, "unreadable": keep, "at": now}), encoding="utf-8")
    except OSError as e: log(f"interaction limit state not saved: {e!r}")
    for x in orch: tell("ALARM (interaction limit unreadable): " + x)      # #1388: the orchestrator only; an observer finding is no owner push
    for x in texts:
        tell(x)
        try: (send or __import__("owner_push").send)(x)
        except Exception: pass
    return texts

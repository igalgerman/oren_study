"""#895 owner to-do list: the ONE list of everything that waits on the owner (manual steps, merge-OKs, notices; questions have their own
rows, #869). Rows live in the console D1 table `todos` (API: /api/console/todo*, keys in ~/.oren/console.json), for every project and repo.
Projects come from config.toml [projects.<name>] repos = [...] (plus the registry repo of the same name in projects.toml): no repo name here.
Done checks run in the watchdog tick, with the App token on THAT repo, and say only present / missing (never a value):
  restarted-after-main  secret:<NAME>  app-all  branch-rule  interaction-limit  pages-secret:<NAME>  repo-exists  trigger-seen  variable:<NAME>=<VALUE>
  main-has:<PATH>=<TEXT> (#1607: the file on main contains TEXT, e.g. an owner script's change has merged)
  slack-prefix (#1900: the topic channels in Slack carry the factory- prefix; read with the bridge's own bot token on the PC, no token / unreadable = stays open)
  slack-dot-ids (#1899/#5224: the flag dot:ids-missing is gone: dot_id and dot_channel in the private slack folder, and a bot id (file, else auth.test) other than dot_id)
  slack-owner-channel (#2084: the id file owner_channel of the private factory-owner channel exists)
  slack-dot-channels (#2010: the private slack folder holds the ids of both dot channels, factory-to-dot and factory-from-dot, made by the owner script)
  drop-key-stored (#2420: the marker file in the private folder exists)
  factory-key-shown (#3969: the marker file 3445_factory_read_key.py writes after it showed Roy's key, removed by --revoke)
  dot-do-on (#3321: the private switch dot/relay_owner_order of the Dot DO route is on; read through dot_do.switch)
  dot-powers-on (#3354: the DO switch is on and the answerer switch + its read-only profile are installed; read through dot_do.switch and dot_answerer.enabled)
  console-login (#3732: the console's own site answers its sign-in start with a redirect to Google = the Google login is set up; asked with no key, no login)
  console-own-site (#3730: console.json points to the console's own site AND >= 1 phone has notifications on there; a count, never a key)
  cf-read-token (#2635: the private folder's cf_read.token holds a token; present / missing only, never the value)
  app-key-present (#2634: the file named by github_app_key in the config exists and is a PEM private key; present / missing only)
  local-config (#1837: on the PC, the main checkout has tools/runner/config.local.toml and a clean tools/runner/config.toml)
  drive-connected (#5321: `drive.py connect` turned the daily backup on; only the login file's `daily` flag is used)
  cloud-login (#2749: the revoked-login record is cleared by the login probe)
  login-days:<tool> (#5722: the Claude / GitHub / Drive login has more than 7 days left again, or no expiry; no push when such an item appears)
  week-stop (#2251: the PC's tools/runner/config.local.toml sets governor_week_stop = 99)
  ask-page-off (#875: retired, the PC question page is gone: always passes, so a card still open from #3303 closes with no notice)
  secret:DIAG_KEY (#3967: retired, no owner step is needed for the audio version: passes and closes the card from #2088 the same way)
  script-done:<file or id> (#4083: the owner script's registry entry is done / retired, or the runner's done mark exists: the script's own record closes its card)
  play-timers (#5698: on a server, the five play-data timers are enabled and the last hourly health job has ended and succeeded: it fails while a key or the Claude login is missing)
  codex-set-up (#5755: on the server, 5755_codex_server.py finished every step and its settings file is there; on Windows = cannot tell); codex-set-up:browser = also the browser of its tester runs works (#6174)
  agy-set-up (#6183: the same for 6183_agy_server.py, the Antigravity CLI)
  agy-locked (#6184: that script's last step: agy's rules and hook are locked)
  agy-work (#6185: the same script made the folder of agy's task runs)
  none (#4083: no automatic check is possible; the reason is the item's `no_check_why`; the owner's 'done' tap closes it)
#5668 only what is really the owner's: a card needs a KEEP kind (`keep`, owner_why.KEEP without the kinds the agents decide; a registered owner-only script brings its own), is not optional and
no agent can do it (`not_his`); build refuses anything else (NotOwners) and the tick retires an open card that breaks it, or whose issue was closed as not planned, with ONE line to the orchestrator.
Every item has a done check or `none` + a `no_check_why` (build refuses anything else); the same step asked twice is ONE item (same_step / add).
(trigger-seen: an issue comment carrying `<!-- trigger-run -->` newer than the item.) An unknown check -> the owner confirms with one tap.
CLI: python tools/runner/owner_todo.py add --project P --repo R --issue N --title "..." --steps "a|b|c" --keep KIND [--check secret:NAME]
     python tools/runner/owner_todo.py list | seed | tick
     python tools/runner/owner_todo.py notice --issue N --text "<one Hebrew line>"   (#4074 a decision notice for the weekly round; no console = queued in owner_notice_seed.json)
     python tools/runner/owner_todo.py check   (#4562 dry run: every open card with its check result true / false / could not tell (and why); sends nothing)
     python tools/runner/owner_todo.py close <key> --status done|dropped --evidence "<what you saw>"   (#4562 an agent closes ONE open card, done_by agent)
  pages-secret:<NAME> reads the console's own Pages project (config `pages_project`, default sw-factory); pages-secret:<project>/<NAME> another project's secret (the game site).
#2968: each new open item is also posted once to the dot (one line, no link or path), by the watchdog's todo_tick."""
import argparse, datetime, hashlib, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor   # #2803: the item checks run side by side
from pathlib import Path
from urllib.parse import quote
import urllib.error, urllib.request
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM

DAY = 86400
SEED = HERE / "owner_todo_seed.json"
SEED_WAITS = HERE / "owner_todo_waits.json"       # #6733: slug -> {waits, later} of the seed cards
NOTICE_SEED = HERE / "owner_notice_seed.json"    # #4074: decision notices a cloud session queued (no console there); the tick posts each once
STATE = CM.R.RUNS / "owner_todo.json"
KINDS = ("question", "step", "merge-ok", "notice")
KEEP_KINDS = ("question", "step", "merge-ok")
RETIRED = ("ask-page-off", "secret:DIAG_KEY",        # #875 #3967 (the deploy bumps the audio version itself): whole checks of cards that are not needed any more: they pass at once and the card closes with no '✓' notice
           "pages-secret:FACTORY_READ_KEY")          # #3969: the first factory-read-key card (it looked at the game site); factory-read-key-3969 replaces it
RETIRED_SLUGS = ("claude-md-approver-1607", "merge-app-secrets", "slack-factory-prefix",   # #5255: seed entries removed (their scripts left the tree): a card still open on the console closes the same way
                 "console-watch-key-3503",   # #5798: an agent makes this key now (tools/console_key.py)
                 "console-mail-key", "console-owner-email",   # #5709: the mailed sign-in code is gone (Google session, #3786)
                 "branch-rule", "restart-all", "week-stop-99", "claude-md-owner-merge-3295", "claude-md-privacy-merge-3290", "claude-md-owner-scripts-3972", "console-answer-key-3589", "trigger-secrets-delete-3381",   # #5668: a duplicate, over, or the agents' own work
                 "hook-python-start-5285")   # #6617: closed as no longer needed
def retired(it): return it.get("check") in RETIRED or (it.get("key") or "").rsplit(":", 1)[-1] in RETIRED_SLUGS

NONE = "none"         # #4083: the check of an item that has no automatic check; the reason is the separate field `no_check_why` (the console check pattern is ^[\w:.-]{0,80}$, so the check stays a short token)

def log(m): CM.log("todo: " + m)

def no_check(check): return (check or "").strip() == NONE or (check or "").startswith(NONE + ":")

# ---------- projects ----------
def projects(cfg=None, reg=None):
    """-> {project: [repos]} from config [projects.*] + the registry repo of the same name (config repos first). Adding a project = one entry."""
    cfg = CM.R.CFG if cfg is None else cfg
    out = {}
    try:
        import projects as P
        reg = P.load() if reg is None else reg
        for n, p in reg.get("project", {}).items(): out[n] = [p["repo"]] if p.get("repo") else []
    except Exception: pass
    for n, p in (cfg.get("projects") or {}).items():
        rs = list(p.get("repos") or [])
        out[n] = rs + [r for r in out.get(n, []) if r not in rs]
    return out

def repo_of(project, cfg=None, reg=None):
    rs = projects(cfg, reg).get(project)
    if not rs: raise KeyError(f"unknown project {project!r}")
    return rs[0]

def slugify(s):
    return (re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or hashlib.sha1(s.encode()).hexdigest()[:8])[:60]

def title_slug(title):
    """#1523: the key slug of a title = its ASCII words + a short hash of the WHOLE title, so two Hebrew titles that share one Latin word
    ('API') never share a key. The same title (stray spaces ignored) always gives the same slug."""
    t = " ".join((title or "").split())
    base = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:45].strip("-")
    return (base + "-" if base else "") + hashlib.sha1(t.encode("utf-8")).hexdigest()[:8]

def make_key(project, repo, slug):
    """Unique across repos: the same slug in two repos is two keys. Charset of the console's key rule ([\\w.:#-])."""
    return f"{project}:{repo.replace('/', '.')}:{slug}"

# ---------- done checks ----------
def _once(fn):
    """#4724: fn(path) cached per path for the life of one Ctx (one tick); parallel checks of the same path wait for the one read."""
    import threading
    memo, locks, guard = {}, {}, threading.Lock()
    def get(path):
        with guard: lk = locks.setdefault(path, threading.Lock())
        with lk:
            if path not in memo: memo[path] = fn(path)
            return memo[path]
    return get

class Ctx:
    """gh(path) -> (rc, parsed json or None); cf(path) -> same for the Cloudflare API. Both replaced by fakes in tests."""
    def __init__(self, gh=None, cf=None, now=None, cfg=None, main=None, run=None):
        self.run = run      # #5698: systemctl for play-timers; a fake in tests
        self.gh, self.cf, self.now, self.cfg = _once(gh or _gh), cf or _cf, now or time.time(), CM.R.CFG if cfg is None else cfg   # #4724: one Ctx = one tick: a path is read once, not once per card
        self.main = Path(main or CM.R.MAIN_CHECKOUT)   # #1837: the PC's main checkout (local-config check)

def _gh(path):
    rc, out = CM.R.run(["gh", "api", path], timeout=60)
    try: return rc, json.loads(out)
    except Exception: return rc, ({"status": "403"} if rc and "HTTP 403" in (out or "") else None)      # #4562: a 403 is kept as a 403 (gh prints it on stderr when the body is not JSON)

def _cf(path):
    tok, acct = os.environ.get("CLOUDFLARE_API_TOKEN", ""), os.environ.get("CLOUDFLARE_ACCOUNT_ID") or CM.R.CFG.get("cloudflare_account_id", "")
    if not tok or not acct: return 1, None
    import urllib.request
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{acct}/{path}", headers={"Authorization": "Bearer " + tok})
    try:
        with CM.R.ghcache.waiting("http cloudflare api"), urllib.request.urlopen(req, timeout=20) as r: return 0, json.loads(r.read().decode("utf-8"))
    except Exception: return 1, None

def _login_probe(url):
    """#3732 -> (status, Location) of GET url WITHOUT following the redirect; (0, "") when there is no answer. Replaced by a fake in tests."""
    CM.TGD.http("console login probe")
    class _No(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    try:
        with CM.R.ghcache.waiting("http login probe"), urllib.request.build_opener(_No).open(urllib.request.Request(url, headers={"user-agent": "owner-todo"}), timeout=10) as r: return r.status, r.headers.get("location", "")
    except urllib.error.HTTPError as e: return e.code, e.headers.get("location", "")
    except Exception: return 0, ""


FORBIDDEN = "HTTP 403: this token cannot read it; use the owner login or a read-only token"   # #4562
_WHY = {}      # (repo, check) -> why the last read of that card's check could not tell (only a 403 so far); read by blind_reason

def run_check(check, repo, ctx):
    """-> True (done) | False (missing) | None (could not tell: the item stays open) | 'unknown' (owner confirms)."""
    name, _, arg = (check or "").partition(":")
    k0, orig = (repo, check), ctx; _WHY.pop(k0, None)
    def gh(path):      # #4562: a read that answers 403 is 'could not tell' (the callers treat any failed read so), and the reason says 403
        rc, d = orig.gh(path)
        if rc and isinstance(d, dict) and str(d.get("status")) == "403": _WHY[k0] = FORBIDDEN
        return rc, d
    class _C:      # the same context, with the watching read
        def __getattr__(self, n): return getattr(orig, n)
    ctx = _C(); ctx.gh = gh
    try:
        if check in RETIRED: return True    # #875: not needed any more: the card closes
        if name == "none": return None      # #4083: no automatic check (the reason follows the colon): see run_item
        if name == "saves-copy":
            import private_jobs as PJ
            return PJ.saves_ready(ctx.cfg, ctx.run or PJ._run)
        if name == "play-timers":      # #5698: the play-data timers of this server are on and the health job passed
            import private_jobs as PJ
            return PJ.ready(ctx.cfg, ctx.run or PJ._run)
        if name == "secret":
            rc, d = ctx.gh(f"repos/{repo}/actions/secrets?per_page=100")
            return None if rc or not isinstance(d, dict) else arg in [s.get("name") for s in d.get("secrets", [])]
        if name == "app-all":
            rc, d = ctx.gh("installation/repositories?per_page=1")
            return None if rc or not isinstance(d, dict) or "repository_selection" not in d else d["repository_selection"] == "all"
        if name in ("branch-rule", "repo-exists") and arg: repo = repo.split("/")[0] + "/" + arg   # #3977: `name:<repo name>` = the NEW repo of the move (same owner; the console check pattern has no '/'), not the project's repo
        if name == "branch-rule":
            rc, d = ctx.gh(f"repos/{repo}/branches/main/protection")
            if rc or not isinstance(d, dict): return False if d is None and rc else None
            rs = d.get("required_status_checks") or {}
            if not ("tests" in (rs.get("contexts") or []) + [c.get("context") for c in rs.get("checks") or []] and bool((d.get("enforce_admins") or {}).get("enabled"))): return False
            rc, r = ctx.gh(f"repos/{repo}")   # #3938 phase 2 is the rule AND the auto-merge switch (owner_create_repo.py --settings-only turns on both)
            return None if rc or not isinstance(r, dict) else r.get("allow_auto_merge") is True
        if name == "interaction-limit":
            import interaction_limit as IL
            rc, d = ctx.gh(f"repos/{repo}/interaction-limits")
            e = IL.expiry(json.dumps(d)) if d is not None else None
            return None if rc or e is None else e - ctx.now > IL.WARN_DAYS * DAY
        if name == "pages-secret":
            proj, _, arg = arg.rpartition("/")      # #4562: `pages-secret:<project>/<NAME>` is a secret of another Pages project (the game site); plain `pages-secret:<NAME>` is the console's own
            rc, d = ctx.cf(f"pages/projects/{proj or ctx.cfg.get('pages_project', 'sw-factory')}")
            if rc or not isinstance(d, dict): return None
            ev = (((d.get("result") or {}).get("deployment_configs") or {}).get("production") or {}).get("env_vars") or {}
            return arg in ev
        if name == "variable":      # #815: an Actions variable (not a secret) has exactly this value; unreadable / not set = stays open
            n, _, want = arg.partition("=")
            rc, d = ctx.gh(f"repos/{repo}/actions/variables/{n}")
            return None if rc or not isinstance(d, dict) else str(d.get("value", "")).strip() == want
        if name == "main-has":      # #1607: the file on main contains this text; unreadable = stays open, no file / no text = missing
            path, _, want = arg.partition("=")
            rc, d = ctx.gh(f"repos/{repo}/contents/{path}?ref=main")
            if rc or not isinstance(d, dict): return None
            import base64
            try: text = base64.b64decode(d.get("content") or "").decode("utf-8")
            except ValueError: return None
            return bool(want) and want in text
        if name == "local-config":  # #1837: the owner's overrides moved out of the tracked config.toml; git unreadable = stays open
            import subprocess
            with CM.R.ghcache.waiting("git status"): p = subprocess.run(["git", "-C", str(ctx.main), "status", "--porcelain", "--", "tools/runner/config.toml"], capture_output=True, text=True, encoding="utf-8", timeout=30, creationflags=CM.R.no_window())   # #1861: no console flash under pythonw
            if p.returncode: return None
            return (ctx.main / "tools" / "runner" / "config.local.toml").is_file() and not p.stdout.strip()
        if name == "drive-connected":  # #5321: `drive.py connect` turned the daily upload on; a restore's login does not count
            try: d = json.loads((__import__("scrub").HOME / "drive_token.json").read_text(encoding="utf-8"))
            except (OSError, ValueError): return False
            return isinstance(d, dict) and d.get("daily") is True
        if name == "cloud-login":   # #2749: done when the 5 min login probe has cleared the revoke (nothing stored = no revoke on record)
            import login_watch
            return not login_watch.active()
        if name == "login-days":    # #5722: the login <arg> has more than 7 days left again (login_watch's hourly reading); not read = stays open
            import login_watch
            return login_watch.days_ok(arg)
        if name == "week-stop":     # #2251: config.local.toml in the PC's main checkout sets governor_week_stop to 99 or 100 (the owner script ran, #3765); unreadable = stays open
            try: import tomllib; return tomllib.loads((ctx.main / "tools" / "runner" / "config.local.toml").read_text(encoding="utf-8")).get("governor_week_stop", 0) >= 99
            except (OSError, ValueError): return None
        if name == "origin":        # the PC checkout's origin is the repo named <arg> (the remote switch ran); unreadable = stays open
            import subprocess
            with CM.R.ghcache.waiting("git remote"): p = subprocess.run(["git", "-C", str(ctx.main), "remote", "get-url", "origin"], capture_output=True, text=True, encoding="utf-8", timeout=30, creationflags=CM.R.no_window())
            return None if p.returncode else re.split(r"[/:]", p.stdout.strip().rstrip("/").removesuffix(".git"))[-1] == arg
        if name == "repo-frozen":   # the repo <arg> of the same account is archived AND private AND Actions off (#4258); unreadable = stays open
            rp = f"repos/{repo.split('/')[0]}/{arg}"
            rc, d = ctx.gh(rp); rc2, a = ctx.gh(rp + "/actions/permissions")
            if rc or not isinstance(d, dict) or "archived" not in d: return None
            if not (d["archived"] and d.get("private")): return False
            return None if rc2 or not isinstance(a, dict) or "enabled" not in a else a["enabled"] is False
        if name == "slack-prefix":  # #1900: every allow-listed topic has its factory- channel (the owner's rename ran); no token / Slack unreadable = stays open
            import slack_bridge as SB, slack_io as SIO
            conf = SB.load_conf()
            if not conf: return None
            have = {c.get("name") for c in SIO.SlackTopicsApi(conf.bot).list()}
            return all(SB.channel_name(t) in have for t in SB.ALLOWED_TOPICS)
        if name == "slack-dot-ids":  # #1899/#5224: the bridge's own rule for the flag dot:ids-missing (values never leave this check); Slack unreadable = stays open
            d = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "slack"
            def val(n):
                try: return (d / n).read_text(encoding="utf-8").strip()
                except OSError: return ""
            if not (val("dot_id") and val("dot_channel")): return False
            bot = val("bot_id")
            if not bot:      # as in slack_io.make_bridge: our own user id from auth.test
                import slack_bridge as SB, slack_io as SIO
                conf = SB.load_conf()
                if not conf: return None
                bot = SIO.api("auth.test", conf.bot).get("user_id") or ""
            import slack_threads as ST
            return ST.ids_ok(val("dot_id"), bot)
        if name in ("slack-dot-channels", "slack-owner-channel"):  # (#2084 owner_channel: the id of the private factory-owner channel) # #2010: both ids (factory-to-dot, factory-from-dot) are in the private slack folder; dot_from_channel only exists once the owner script made the two channels (names only, never a value)
            d = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "slack"
            def has2(n):
                try: return bool((d / n).read_text(encoding="utf-8").strip())
                except OSError: return False
            return all(has2(n) for n in (("owner_channel",) if name == "slack-owner-channel" else ("dot_channel", "dot_from_channel")))
        if name == "restarted-after-main":  # #1881: the watchdog's lock was taken after the PC checkout's main commit (the restart script ran); unreadable = stays open
            import subprocess
            with CM.R.ghcache.waiting("git log"): p = subprocess.run(["git", "-C", str(ctx.main), "log", "-1", "--format=%ct", "HEAD"], capture_output=True, text=True, encoding="utf-8", timeout=30, creationflags=CM.R.no_window())
            try: since = float((ctx.main / "tools" / "runner" / ".runs" / "watchdog.lock").read_text(encoding="utf-8").split("\n")[2])
            except (OSError, IndexError, ValueError): return None
            return None if p.returncode or not p.stdout.strip().isdigit() else since > int(p.stdout.strip())
        if name == "drop-key-stored":  # #2420: the marker file that 2415_drop_key.py writes exists
            return (Path(__import__("playlog").HOME) / "drop_key_stored").is_file()   # the private data folder, as tools/playlog.py
        if name == "console-login":  # #3732: the sign-in start of the console's own site redirects to Google (the redirect is not followed; no key, no cookie, nothing about the owner is sent)
            try: c = json.loads(CM.CONF.read_text(encoding="utf-8"))
            except (OSError, ValueError): return False
            if not (c.get("old_url") and c.get("url") and c["old_url"].rstrip("/") != c["url"].rstrip("/")): return False
            code, loc = _login_probe(c["url"].rstrip("/") + "/api/console/auth/start")
            return None if not code else code == 302 and loc.startswith("https://accounts.google.com/")
        if name == "console-own-site":  # #3730: console.json points to the console's own site (old address kept as old_url) AND the owner turned notifications on THERE (>= 1 subscription on the new site: he opened the new address on his phone); a count only, never a key; the new site unreadable = stays open
            try: c = json.loads(CM.CONF.read_text(encoding="utf-8"))
            except (OSError, ValueError): return False
            if not (c.get("old_url") and c.get("url") and c["old_url"].rstrip("/") != c["url"].rstrip("/")): return False
            code, d = CM.http("GET", c["url"].rstrip("/") + "/api/console/push-count", c.get("read_key") or "")
            return int(d.get("n") or 0) >= 1 if code == 200 and isinstance(d, dict) else None
        if name == "factory-key-shown":  # #3969: 3445_factory_read_key.py writes this marker only after it showed the key (the secret itself is there since #3730)
            return (Path(__import__("playlog").HOME) / "factory_key_shown").is_file()
        if name == "dot-do-on":  # #3321: the Dot DO switch in the private folder is on (read by dot_do.switch; unreadable or anything unexpected = off; no value is shown)
            import dot_do
            return dot_do.switch()[0]
        if name == "dot-powers-on":  # #3354: the Dot DO switch is on AND the answerer switch is on with its allowed read-only profile (dot_answerer.enabled; unreadable or anything unexpected = off)
            import dot_do, dot_answerer
            return bool(dot_do.switch()[0] and dot_answerer.enabled()[0])
        if name == "cf-read-token":  # #2635: the file the owner script saves holds something that looks like a token (the value is never read out)
            import re as _re
            try: v = (Path(__import__("playlog").HOME) / "cf_read.token").read_text(encoding="utf-8").strip()
            except OSError: return False
            return bool(_re.match(r"^[A-Za-z0-9_\-]{20,}$", v))
        if name == "app-key-present":  # #2634: the App private key the bots sign with is on the PC (the content is never printed)
            import ghauth
            a = ghauth.app_cfg(ghauth._cfg())
            if not a: return False
            try: return Path(a[2]).expanduser().read_text(encoding="utf-8", errors="replace").lstrip().startswith(("-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN PRIVATE KEY-----"))
            except OSError: return False
        if name == "agy-set-up":  # #6183: the same for the Antigravity CLI
            import agy_launch
            if os.name == "nt": return None
            try: done = json.loads(Path("/etc/factory-agy-setup.json").read_text(encoding="utf-8")).get("done")
            except (OSError, ValueError): done = False
            return bool(done) and agy_launch.set_up()
        if name in ("agy-locked", "agy-work"):  # #6184: the same script's last step, agy's rules belong to root; #6185: its step for the folder of agy's runs
            if os.name == "nt": return None
            try: return bool(json.loads(Path("/etc/factory-agy-setup.json").read_text(encoding="utf-8")).get("locked" if name == "agy-locked" else "work"))
            except (OSError, ValueError): return False
        if name == "codex-set-up":  # #5755: the server's Codex settings file is there (the owner script writes it only after the launcher's check passed)
            import codex_launch
            if os.name == "nt": return None
            try: st = json.loads(Path("/etc/factory-codex-setup.json").read_text(encoding="utf-8")); done = st.get("done") and (not arg or st.get(arg))   # written after the restart, the last step
            except (OSError, ValueError): done = False
            return bool(done) and codex_launch.set_up()
        if name == "script-done":   # #4083: an owner script is done when its registry entry says so (done / retired) or the runner's done mark for it exists; no such script = stays open
            import owner_run as OR
            hd = OR.home_dir()
            e = next((x for x in OR.effective(OR.load_registry(), OR.read_state(hd), OR.read_refused(hd)) if arg in (x.get("file"), x.get("id"))), None)
            return None if e is None else e.get("status") in ("done", "retired")
        if name == "repo-exists":
            rc, d = ctx.gh(f"repos/{repo}")
            return True if not rc and isinstance(d, dict) else None if rc and d is not None else False
        if name == "trigger-seen":
            return None   # needs the item's issue + created_at: see run_item
    except Exception as e:
        log(f"check {check} on {repo} failed: {type(e).__name__}"); return None
    return "unknown"

def pings_at_once(it):
    """#5722: an early warning about a login waits for the daily round; no '➕' push when it appears."""
    return not (it.get("check") or "").startswith("login-days:")

def run_item(it, ctx):
    if retired(it): return True
    if no_check(it.get("check")): return True if it.get("tap_at") or (script_entry(it) or {}).get("status") == "done" else None    # #4083: no automatic check: only the owner's 'done' tap closes it; #6733: or the recorded run of the script it names
    if (it.get("check") or "").split(":")[0] == "trigger-seen":
        rc, d = ctx.gh(f"repos/{it['repo']}/issues/{it['issue']}/comments?per_page=100&sort=created&direction=desc") if it.get("issue") else (1, None)
        if rc or not isinstance(d, list): return None
        since = (it.get("created_at") or 0) / 1000
        return any("<!-- trigger-run -->" in (c.get("body") or "") and _iso(c.get("created_at")) > since for c in d)
    return run_check(it.get("check"), it["repo"], ctx)

def _iso(s):
    try: return time.mktime(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except ValueError: return 0

# ---------- console API ----------
def _u(c, p): return c["url"].rstrip("/") + p

_FAILS = []   # #3949: why the last tick failed (what + HTTP status), for the watchdog alarm
def _note(what, code, detail=""):
    r = f"{what}: {'HTTP ' + str(code) if code else 'no network'}"
    if r not in _FAILS and len(_FAILS) < 5: _FAILS.append(r)
    log("call failed, " + r + (f" {detail}" if detail else ""))      # #6679: the card and the reason travel in the log line, the alarm's reason stays short
def fail_reason(): return "; ".join(_FAILS)

def fetch(c, state="open"):
    code, d = CM.http("GET", _u(c, f"/api/console/todos?state={state}"), c.get("read_key") or "")
    if code != 200: _note("read todos", code)
    return d.get("todos", []) if code == 200 else None

def no_check_line(it):
    """#4095: ONE plain Hebrew line for an item with no automatic check: the reason, and that his 'done' tap closes it; '' for an item that has a check."""
    if not no_check(it.get("check")) or not it.get("no_check_why"): return ""
    return f"אין בדיקה אוטומטית ({it['no_check_why']}). לחיצה על ״בוצע״ סוגרת את המשימה."

TITLE_MAX, STEP_MAX, STEPS_MAX = 300, 200, 3      # #6679: the console's limits (console_part.js, /api/console/todo): a longer item is HTTP 400 and no card at all
CHECK_RE = re.compile(r"[\w:.=#/-]{0,80}", re.ASCII)      # its conCheck

def _utf16_len(s):
    return len(s.encode("utf-16-le", errors="surrogatepass")) // 2

def _split_step(s):
    """-> (head, tail) of a step over STEP_MAX, cut after a sentence or a ':' only, so a pasted command stays whole; None when there is no such place."""
    for mark in (". ", ": "):
        at = [m.end() for m in re.finditer(re.escape(mark), s[:STEP_MAX + 1])
              if _utf16_len(s[:m.end()].rstrip()) <= STEP_MAX]
        if at:
            best = at[-1]
            return s[:best].rstrip(), s[best:]
    return None

def fit(it):
    """#6679: the item within the console's limits. A long step is split into more steps (up to STEPS_MAX) with no word lost; what still does not fit is cut,
    the card says so (with the issue that holds the full text) and the log names it. A fitting item is returned as it is."""
    title, steps = it.get("title_he") or "", list(it.get("steps_he") or [])
    i = 0
    while i < len(steps) and len(steps) < STEPS_MAX:
        parts = _split_step(steps[i]) if _utf16_len(steps[i]) > STEP_MAX else None
        if parts: steps[i:i + 1] = parts
        else: i += 1
    ref = f" ב-#{it['issue']}" if it.get("issue") else ""
    def cut(s, limit, tail):
        if _utf16_len(s) <= limit: return s
        remaining = limit - _utf16_len(tail)
        for i, char in enumerate(s):
            remaining -= 2 if ord(char) > 0xFFFF else 1
            if remaining < 0: return s[:i].rstrip() + tail
    short = [cut(s, STEP_MAX, f"… (קוצר, לא להדביק; הטקסט המלא{ref})") for s in steps[:STEPS_MAX]]
    new_title = cut(title, TITLE_MAX, f"… (קוצר; הטקסט המלא{ref})")
    if new_title != title or short != steps: log(f"card {it.get('key')} cut to the console's limits (title {_utf16_len(title)}, steps {[_utf16_len(s) for s in steps]})")
    if new_title == title and short == list(it.get("steps_he") or []): return it
    return dict(it, title_he=new_title, steps_he=short)

def refused_why(it):
    """The console's rules this item breaks (its own answer is only 'bad request')."""
    out = []
    title_units = _utf16_len(it.get("title_he") or "")
    if not 0 < title_units <= TITLE_MAX: out.append(f"title_he {title_units} UTF-16 units (1-{TITLE_MAX})")
    step_units = [_utf16_len(s) for s in it.get("steps_he") or []]
    if len(step_units) > STEPS_MAX or any(not 0 < n <= STEP_MAX for n in step_units): out.append(f"steps_he {step_units} UTF-16 units (at most {STEPS_MAX}, each 1-{STEP_MAX})")
    if it.get("check") is not None and not CHECK_RE.fullmatch(it["check"]): out.append(f"check {it['check'][:80]!r}")
    if not re.fullmatch(r"[\w.:#-]{1,120}", it.get("key") or "", re.ASCII): out.append("key")
    return "; ".join(out) or "no known rule broken"

def push(c, it):
    line = no_check_line(it)
    if line:      # #4095: the console has no field for the reason; it travels as the card's 'why it is his' line (the console shows why_you), before the scrub below
        w = dict(it.get("why") or {}); w["why_you"] = (w.get("why_you", "") + " " + line).strip(); it = dict(it, why=w)
    if it.get("why"):
        import owner_why as OW; it = dict(it, why=OW.scrubbed(it["why"]))     # #3399: scrubbed like every payload to the console
    it = fit(it)
    it = {k: v for k, v in it.items() if k != "later"}      # #6733: the later moment is kept on this machine (owner_waits.json), the console has no field for it
    code, d = CM.http("POST", _u(c, "/api/console/todo"), c["push_key"], it)
    if code != 200: _note("save todo", code, f"card={it.get('key')} console={(d or {}).get('error') or 'no reason given'}: {refused_why(it)}")
    return code == 200

DONE_BY = ("check", "owner", "agent", "retired", "credit_review")   # #3538: retired and credit_review are accepted by the console too; the only words the console accepts (console_part.js todo-done); any other is a 400 and the card never closes
BLIND_S = 24 * 3600
def blind_reason(check, repo=None):
    """#3538: why a check answers 'could not tell' in this process (confirmed: the Pages secret read needs the Cloudflare token + account id from the environment/config). #4562: a 403 read says so."""
    if (repo, check) in _WHY: return _WHY[(repo, check)]
    if (check or "").startswith("pages-secret:") and not (os.environ.get("CLOUDFLARE_API_TOKEN") and (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or CM.R.CFG.get("cloudflare_account_id"))): return "no Cloudflare token/account id in this process"
    return "the check could not be read (no answer)"
def blind_note(st, it, now):
    """A check that answered 'could not tell' for 24 h raises ONE alarm line naming the card and the reason (the tick's _FAILS -> watchdog alarm)."""
    b = st.setdefault("blind", {}); k = it["key"]; e = b.setdefault(k, {"since": now})
    if now - e["since"] >= BLIND_S and not e.get("alarmed"):
        e["alarmed"] = True; _FAILS.append(f"check unreadable >24h: {k} ({it.get('check')}): {blind_reason(it.get('check'), it.get('repo'))}")
        return True        # the tick must report a failure, else the watchdog never alarms and alarmed=True stops a second try
    return False
def close(c, it, by, status="done"):
    by = by if by in DONE_BY else "agent"
    code = CM.http("POST", _u(c, "/api/console/todo-done"), c["push_key"], {"key": it["key"], "status": status, "done_by": by})[0]
    if code != 200: _note("close todo", code)
    return code == 200

# ---------- relabel (#3453) ----------
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "owner_scripts"
def script_of(check):
    """The owner script file a card's check names (`script-done:<file>` or `script:<file>`), else ''."""
    m = re.match(r"script(?:-done)?:(.+)$", (check or "").strip()); return m.group(1).strip() if m else ""

def relabel_title(it, scripts_dir=None):
    """#3453 pure: the title an open script card should have under the CURRENT registry/rules (its old [label] tail replaced), or the same title."""
    f = script_of(it.get("check")); p = (scripts_dir or SCRIPTS_DIR) / f if f else None
    if not p or not p.is_file(): return it.get("title_he", "")
    import script_gate as SG
    return SG.todo_title(p, re.sub(r"\s*\[[^\]]*\]\s*$", "", it.get("title_he") or ""))

def relabel(c, items, scripts_dir=None):
    """Push the corrected title of every open script card whose label no longer matches the registry (same key: no second card). -> number changed."""
    n = 0
    for it in items:
        if it.get("status", "open") != "open": continue
        t = relabel_title(it, scripts_dir)
        if t != it.get("title_he") and push(c, dict(it, title_he=t)): it["title_he"] = t; n += 1
    return n

# ---------- #5668: is it really his? ----------
class NotOwners(ValueError):
    """The step is not the owner's (no KEEP kind, optional, obsolete, or the agents can do it): the orchestrator handles it."""

OPTIONAL = re.compile(r"\boptional\b|nice to have|אופציונלי|לא חובה", re.I)
IF_YOU_WANT = re.compile(r"אם (אתה |את )?(רוצה|תרצה)|only if you (want|like)|if you want", re.I)     # #6733: anywhere in the card, not only at a step's start
_MONTHS = "ינואר|פברואר|מרץ|אפריל|מאי|יוני|יולי|אוגוסט|ספטמבר|אוקטובר|נובמבר|דצמבר"
LATER_WORDS = re.compile(rf"כשיש|כשיהיה|כשתקנה|(אחרי|לאחר) (ה)?(רכישה|רכישת|קנייה|קניית|שתקנה)|(ב|מ|אחרי )-?\d{{1,2}} ב({_MONTHS})|once you (have|buy)|after (you )?buy", re.I)

class NoMoment(NotOwners):
    """#6733: a card for a later moment (a purchase, a date, a merge that is not there yet) does not name it."""

def _later_ok(later):
    """-> the `later` dict of a card: {on, and ONE of until (date) / issue (N: an issue or PR) / check (a done check that passes when the moment came)}."""
    if not later: return None
    d = {k: v for k, v in later.items() if v}
    if not str(d.get("on") or "").strip() or sum(k in d for k in ("until", "issue", "check")) != 1:
        raise ValueError("a later moment is named as: on = what it waits for, and exactly one of until (date), issue (N) or check")
    return d

SCRIPT_REF = re.compile(r"owner_run\.py (?:--only|--cmd) ([\w-]+)|ONE_COMMAND:([\w.-]+)|owner_scripts/([\w-]+\.py)")
SCRIPT_KEEP = {"force-push": "delete", "gate": "settings"}      # registry reasons that are not KEEP words: a force push cannot be undone; a script the gate refused needs his permission
CHECK_KEEP = {**dict.fromkeys(("secret", "pages-secret", "cf-read-token", "app-key-present", "drop-key-stored", "factory-key-shown"), "secret"),
              **dict.fromkeys(("cloud-login", "login-days", "console-login", "console-own-site", "drive-connected", "app-all", "repo-exists", "slack-prefix", "slack-dot-ids", "slack-owner-channel", "slack-dot-channels"), "account-click"),
              **dict.fromkeys(("branch-rule", "interaction-limit", "variable", "local-config", "origin", "repo-frozen", "dot-do-on", "dot-powers-on"), "settings")}      # only for a card made before the kind was asked for

def script_entry(it):
    """The registry entry of the owner script a card runs (its check, else its steps), with the done marks and gate refusals of this machine; None when it runs none."""
    m = SCRIPT_REF.search(" ".join(str(s) for s in it.get("steps_he") or []))
    ref = script_of(it.get("check")) or next((g for g in (m.groups() if m else ()) if g), "")
    if not ref: return None
    try:
        import owner_run as OR
        hd = OR.home_dir()
        return next((e for e in OR.effective(OR.load_registry(), OR.read_state(hd), OR.read_refused(hd)) if ref in (e.get("file"), e.get("id"))), None)
    except Exception: return None

def script_keep(e):
    r = (e or {}).get("reason") if (e or {}).get("kind") == "owner-only" else ""
    return SCRIPT_KEEP.get(r, r) or ""

def keep_of(it):
    """The KEEP kind of a card. A card made before #5668 has none: read from its text, its script, its seed entry, else its check."""
    import owner_why as OW
    w = it.get("why") or {}
    if w.get("keep"): return w["keep"]
    k = next((k for k, t in OW.KEEP.items() if t in (w.get("why_you") or "")), "") or script_keep(script_entry(it))
    if k: return k
    slug = (it.get("key") or "").rsplit(":", 1)[-1]
    try: k = next((s.get("keep") for s in json.loads(SEED.read_text(encoding="utf-8")) if s.get("slug") == slug), "")
    except (OSError, ValueError): k = ""
    return k or CHECK_KEEP.get((it.get("check") or "").partition(":")[0], "")

def not_his(it, his_script=False):
    """-> why this card is not the owner's, '' when it is. his_script = the script gate refused the script, so the agents cannot run it."""
    import owner_why as OW
    if it.get("kind") == "notice": return ""
    e = script_entry(it) or {}
    if e.get("optional") or OPTIONAL.search(it.get("title_he") or "") or any(OPTIONAL.match(str(s).lstrip()) for s in it.get("steps_he") or []) \
            or any(IF_YOU_WANT.search(str(s)) for s in [it.get("title_he") or "", *(it.get("steps_he") or [])]):
        return "optional: nothing waits for it"
    if e.get("status") == "retired": return f"obsolete: owner script {e['id']} is retired"
    if e.get("status") == "done" and no_check(it.get("check")): return f"done: owner script {e['id']} has run"
    if e and e.get("kind", "agent") != "owner-only" and e.get("status") != "done" and not his_script: return f"the agents run owner script {e['id']} (script_gate.py)"
    k = keep_of(it)
    return OW.check(k) or (OW.REFUSAL if k in OW.DECIDED else "")

def _tell(key, text):
    import alerts; return alerts.raise_alarm("OWNER-CARD-RETIRED", key, text, every=1440)
TELL = None      # tests set it; None = the real alarm, and under OREN_TEST nothing
def tell_orchestrator(key, text):
    try:
        fn = TELL or (None if os.environ.get("OREN_TEST") else _tell)
        return fn is None or fn(key, text) != "deferred"
    except Exception as e:
        log(f"orchestrator not told: {type(e).__name__}")
        return False

ISSUE_EVERY_S, ISSUES_PER_TICK = 6 * 3600, 2      # the issue of a card is read at most every 6 h, two reads per tick
def _dropped_issue(it, ctx):
    try: rc, d = ctx.gh(f"repos/{it['repo']}/issues/{it['issue']}")
    except Exception as e: log(f"issue of {it['key']} not read: {type(e).__name__}"); return False      # unreadable = the card stays
    return not rc and isinstance(d, dict) and d.get("state") == "closed" and d.get("state_reason") == "not_planned"      # closed as a duplicate: the step lives on in the other issue, the card stays

def retire_pass(c, items, st, now, ctx):
    """Close (dropped, by 'retired') every open card that is not the owner's any more; the orchestrator gets ONE line per card, so nothing is lost. -> True when a close failed."""
    failed, at = False, st.get("issue_at") if isinstance(st.get("issue_at"), dict) else {}
    # Keep notices across ticks because closed cards disappear from the next open read.
    untold = st.get("retired_untold") or {}
    ops = [i for i in items if i.get("status", "open") == "open" and i.get("kind") != "notice" and not (i.get("tap_at") and no_check(i.get("check"))) and not retired(i)]      # tapped with no check: his 'done' closes it
    due = sorted((i for i in ops if i.get("issue") and now - at.get(i["key"], 0) >= ISSUE_EVERY_S), key=lambda i: at.get(i["key"], 0))[:ISSUES_PER_TICK]
    st["issue_at"] = {**{k: v for k, v in at.items() if k in {i["key"] for i in ops}}, **{i["key"]: now for i in due}}
    for it in ops:
        why = not_his(it, his_script=bool((it.get("why") or {}).get("keep"))) or (f"obsolete: #{it['issue']} was closed as not planned" if it in due and _dropped_issue(it, ctx) else "")
        if not why: continue
        if not close(c, it, "retired", "dropped"):
            failed = True; st["issue_at"].pop(it["key"], None); continue
        it["status"] = "dropped"; log(f"retired {it['key']}: {why}")
        untold[it["key"]] = f"Owner card retired ({why}): {it.get('title_he') or it['key']}. If it is still needed, do it yourself, or add a card with a new title and its --keep kind (a closed key never opens again)."
        st["retired_untold"] = untold
        _save(st)
        if not it.get("tap_at") and not why.startswith("done:"):
            try:
                import owner_count
                _, key, _ = owner_count.of_step(it)
                owner_count.withdraw(key)
            except Exception: pass       # counting never stops a retirement
    for key, message in list(untold.items()):
        if tell_orchestrator(key, message):
            del untold[key]
            _save(st)
    return failed

# ---------- add / seed ----------
def build(project, repo, issue, title, steps, check="", kind="step", slug=None, why="", why_you="", no_check_why="", keep="", gate_refused=False, waits_for="", later=None):
    """#6733: `waits_for` = what waits for this step (shown on the card); a step with none, and no open task 'Blocked by:' its issue, goes to the waiting list. `later` = the moment it becomes possible (_later_ok); a card
    whose words name a later moment and no `later` = NoMoment.
    #4083: an item has a done check, or `no_check_why` (stored as the check `none:<why>`): the reason no automatic check is possible. Neither = ValueError.
    #5668: `keep` = the KEEP kind that makes it his (an owner-only script of the registry brings its own); not his = NotOwners. gate_refused = the script gate refused this script."""
    reason = " ".join((no_check_why or "").split())[:120]
    if no_check(check) and not reason: reason = " ".join(check.strip()[len(NONE) + 1:].split())[:120]      # #4431: `none:<reason>` is the written form; the console gets only `none` (its check rule has no spaces), the reason travels apart
    if (check or "").strip().startswith(NONE + ":") and reason: check = NONE
    if not (check or "").strip() and reason: check = NONE
    if not (check or "").strip() or (no_check(check) and not reason and not check.strip()[len(NONE) + 1:].strip()):
        raise ValueError("a to-do needs a done check, or no_check_why (the reason no automatic check is possible)")
    steps = [s.strip() for s in (steps if isinstance(steps, list) else str(steps or "").split("|")) if s.strip()]
    if len(steps) > 3: raise ValueError("at most 3 short steps")
    if kind not in KINDS: raise ValueError(f"kind must be one of {KINDS}")
    it = {"key": make_key(project, repo, slug or title_slug(title)), "project": project, "repo": repo, "issue": issue, "kind": kind,
          "title_he": title, "steps_he": steps, "check": check or ""}
    if no_check(check) and reason: it["no_check_why"] = reason      # not sent as the check: the console would answer 400 on spaces / length
    import owner_why as OW                                  # #3399: the same why / why-you fields as a question card; an item without them says 'אין סיבה רשומה' on the console
    keep = keep or script_keep(script_entry(it)) or ("settings" if gate_refused else "")
    if kind != "notice": it["why"] = {k: OW.plain(v) for k, v in (("why", why), ("keep", keep), ("why_you", why_you or OW.KEEP.get(keep, ""))) if OW.plain(v)}
    if kind != "notice" and OW.plain(waits_for): it["why"]["blocks"] = {"n": 1, "titles": [OW.plain(waits_for, 100)]}
    moment = _later_ok(later)
    if moment: it["later"] = moment
    bad = OW.REFUSAL if kind != "notice" and not keep else not_his(it, his_script=gate_refused)
    if bad: raise NotOwners(bad)
    if kind != "notice" and not moment and any(LATER_WORDS.search(str(s)) for s in [title, *steps]):
        raise NoMoment("it is for a later moment: name it (later = on + until / issue / check)")
    return fit(it)      # #6679: fitted here too, so a re-scan compares equal to the saved card

def _norm_title(t):
    """The words of a title for the same-step test: no [bracket] tail (the owner-script label), no punctuation, no case."""
    return re.sub(r"[^\w]+", " ", re.sub(r"\s*\[[^\]]*\]\s*$", "", t or "").lower()).strip()

def same_step(a, b):
    """#4083 pure: two items ask the same step of the owner = same project, and the same owner script (one `script-done:` check) or the same title words."""
    if a.get("project") != b.get("project"): return False
    ca, cb = a.get("check") or "", b.get("check") or ""
    if ca.startswith("script-done:") or cb.startswith("script-done:"): return ca == cb
    if ca and ca == cb and not no_check(ca) and ca != "local-config": return a.get("repo") == b.get("repo")      # #5668: one real check = one step, whatever the words (two repo-settings cards); `local-config` is the end state of two different scripts
    if ca and cb and not no_check(ca) and not no_check(cb) and ca != cb: return False      # #4091: two different real checks = two different steps, even with the same title words
    return bool(_norm_title(a.get("title_he"))) and _norm_title(a.get("title_he")) == _norm_title(b.get("title_he"))

def duplicate_of(it, items):
    """The OPEN item of `items` that asks the same step as `it` (another key), else None."""
    return next((x for x in items if x.get("status", "open") == "open" and x.get("key") != it.get("key") and same_step(x, it)), None)

def extra_duplicates(items):
    """#4083 pure: of the open items that ask the same step, the keys of every one but the one that stays (a real check first, then the oldest)."""
    op = sorted((i for i in items if i.get("status", "open") == "open"), key=lambda i: (no_check(i.get("check")) or not i.get("check"), i.get("created_at") or 0, i.get("key") or ""))      # #4091: an item with a real check stays before an older one without
    keep, extra = [], []
    for i in op:
        (extra if any(same_step(k, i) for k in keep) else keep).append(i)
    return [i["key"] for i in extra]

def by_key(rows):
    """key -> row, for the 'have' read of add() and seed()."""
    return {x["key"]: x for x in (rows or [])}

def _missing_why(old, new):
    """A field of `why` (the KEEP kind, #6733 what waits for it) the open card does not have yet."""
    return any((new.get("why") or {}).get(f) and not (old.get("why") or {}).get(f) for f in ("keep", "blocks"))

def _update_existing(c, old, new):
    if old.get("status", "open") == "open" and (
        any(old.get(field) != new.get(field) for field in ("title_he", "steps_he", "check"))
        or _missing_why(old, new)
    ):
        if not push(c, dict(new, key=old["key"])): return "failed"
    return "exists"

def add(c, it, ctx, record_done=False, skip_if="", have=None):
    """Run the check once: already done -> not added (record_done: added as done, for the seed). -> 'added' | 'done' | 'exists' | 'failed'.
    skip_if (#1586): a state check that only decides 'already set = no ask' (nothing recorded); the item's own check stays '' when the owner must confirm."""
    if have is None: have = by_key(fetch(c, "full"))   # #2628: "full" = every row (the bounded "all" would forget old done items)
    if it.get("later"): set_later(it["key"], it["later"], ctx)      # #6733: saved before the card reaches the console, so no tick counts it early
    if it["key"] in have:                      # #4083: the same step asked again (the same key): an OPEN item takes the new words and check, no second item
        return _update_existing(c, have[it["key"]], it)
    old = have.get(make_key(it["project"], it["repo"], slugify(it["title_he"])))   # #1523: an item made before the hash keeps its old key; the same title is still 'exists'
    if old and old.get("title_he") == it["title_he"]:
        if old.get("status", "open") == "open" and _missing_why(old, it):
            why = {**it["why"], **{k: v for k, v in (old.get("why") or {}).items() if v}}
            if not push(c, dict(old, why=why)): return "failed"
        return "exists"
    dup = duplicate_of(it, have.values())      # #4083: the same step is already open (another key, e.g. a second issue for the same owner script): that item is updated, no second one
    if dup: return _update_existing(c, dup, it)
    if skip_if and run_check(skip_if, it["repo"], ctx) is True:
        if record_done and not push(c, dict(it, status="done", done_by="skip_if")): return "failed"   # note of PR #2129: the seed saves 'already set', else its Cloudflare check re-runs every tick
        return "done"
    r = run_item(dict(it, created_at=0), ctx) if it["check"] else None
    if r is True:
        if not record_done: return "done"
        return "done" if push(c, dict(it, status="done", done_by="check")) else "failed"
    return "added" if push(c, it) else "failed"

def set_later(key, later, ctx):
    """#6733: a card for a later moment waits in owner_wait's explicit list until it comes. A moment that already passed (the date, a closed issue) sets no wait."""
    import owner_wait as OW
    try: OW.set_wait(CM.R.RUNS, key, later["on"], later.get("issue"), later.get("until", ""), check=later.get("check", ""), lookup=_issue_of(ctx))
    except ValueError as e: log(f"no wait for {key}: {e}")

CLOSED_MAX = 2000
def closed_record(rows):
    """#4562 the keys the console has as done / dropped, remembered on the PC (owner_todo.json `closed`) from every full read: a console list that comes back EMPTY (a new or wiped database) must not
    get them again as open cards. -> the set of closed keys (the record plus this read)."""
    st = _st(); old = [k for k in (st.get("closed") or []) if isinstance(k, str)]
    new = [r["key"] for r in rows if r.get("status") in ("done", "dropped") and r.get("key") and r["key"] not in old]
    if new: st["closed"] = (old + new)[-CLOSED_MAX:]; _save(st)
    return set(old) | set(new)

def seed_item(s, repo):
    """#4431 the item a seed entry becomes (ValueError when it has no done check): the same build the seed pushes, so a test can run every entry through the console's rules."""
    try: extra = json.loads(SEED_WAITS.read_text(encoding="utf-8")).get(s["slug"], {})      # #6733: what waits for each seed card (and its later moment)
    except (OSError, ValueError): extra = {}
    return build(s["project"], repo, s.get("issue"), s["title_he"], expand_steps(s.get("steps_he", [])), s.get("check", ""), s.get("kind", "step"), s["slug"], keep=s.get("keep", ""),
                 waits_for=s.get("waits") or extra.get("waits", ""), later=s.get("later") or extra.get("later"))

def held_script(s):
    """#4431 pure-ish: True when the seed entry's owner script (`... owner_run.py --only <id>` in a step) is HELD in the registry (status blocked): no card for a step he cannot take yet."""
    m = next(iter(re.findall(r"owner_run\.py --only (\d+)", " ".join(s.get("steps_he") or []))), None)
    if not m: return False
    try:
        import owner_run as OR
        return any(e.get("id") == m and OR.held(e) for e in OR.load_registry())
    except Exception: return False

def expand_steps(steps):
    """#4019: a seed step `ONE_COMMAND:<script file>` becomes the paste-ready absolute line of owner_run.one_command (no checkout path in the seed file).
    #5315: {{PYTHON}} and {{MAIN}} in a step = this machine's python and main checkout, from the settings."""
    out = []
    for x in steps:
        if str(x).startswith("ONE_COMMAND:"):
            import owner_run as OR; x = OR.paste_step(x.split(":", 1)[1])
        elif "{{" in str(x):
            import owner_run as OR; x = x.replace("{{PYTHON}}", OR._py.python()).replace("{{MAIN}}", OR._py.main_checkout())
        if "owner_run.py" in str(x):
            import owner_run as OR; x = OR.written_step(x)
        out.append(x)
    return out

def seed(c, ctx, cfg=None):
    """Idempotent: a second run adds nothing (the keys exist). #3972: an OPEN card whose seed title or steps changed gets the new text."""
    n = {"added": 0, "done": 0, "exists": 0, "failed": 0, "held": 0, "deferred": 0}
    rows = fetch(c, "full")   # #2628: ONE full read per seed, not one per seed entry (that was the ~6.7 s poll)
    if rows is None: log("seed skipped: the full read failed"); n["failed"] += 1; return n     # #4544: never seed against an empty 'have' (it would push every entry as new)
    have = by_key(rows); closed = closed_record(rows)
    for s in json.loads(SEED.read_text(encoding="utf-8")):
        try: repo = repo_of(s["project"], cfg)
        except KeyError as e: log(f"seed skipped: {e}"); n["failed"] += 1; continue
        try: it = seed_item(s, repo)
        except NotOwners as e: log(f"seed: {s.get('slug')} is not the owner's: {e}"); n["held"] += 1; continue      # #5668: e.g. its script was retired since
        except ValueError as e: log(f"seed skipped {s.get('slug')}: {e}"); n["failed"] += 1; continue      # #4083: a seed entry with no done check is refused (the test names it)
        old = have.get(it["key"])
        if not old and it["key"] in closed: n["exists"] += 1; continue      # #4562: the console had this card closed (it is missing from the list now): never open it again
        if not old and not no_check(it["check"]) and any(r.get("status") == "dropped" and same_step(r, it) for r in rows): n["exists"] += 1; continue      # #5668: the same step under another key was dropped: not again
        if held_script(s) and not old: n["held"] += 1; continue      # #4431: its owner script is held: no card until the registry releases it
        if old and old.get("status") == "open" and it.get("later"): set_later(it["key"], it["later"], ctx)
        if old and old.get("status") == "open" and ((old.get("title_he"), old.get("steps_he")) != (it["title_he"], it["steps_he"])
                                                    or (it["check"] and not old.get("check")) or _missing_why(old, it)):   # new text (#3972), a check the seed got later or what waits for it (#6733): it reaches the open card
            n["exists" if push(c, it) else "failed"] += 1; continue
        first = s.get("after") and make_key(s["project"], repo, s["after"])      # #6184: a card that comes only when another one is done
        if first and not old and (have[first].get("status") != "done" if first in have else first not in closed): n["held"] += 1; continue
        if it["key"] not in have and n["added"] + n["done"] + n["failed"] >= SEED_CHECKS_PER_RUN: n["deferred"] += 1; continue   # #4724: its check (a GitHub read) waits for the next seed run
        n[add(c, it, ctx, record_done=True, skip_if=s.get("skip_if", ""), have=have)] += 1
    return n

# ---------- #4074 decision notices (CLAUDE.md 'Owner load': a reversible choice the agents took, listed in the weekly round for override) ----------
NOTICE_SEED_DAYS = 14     # an older queued entry is never posted (a wiped PC state must not re-post old notices)

def notice_payload(project, repo, issue, text):
    """The console notice row: ONE Hebrew line + its issue number. ValueError on a bad one."""
    text = (text or "").strip()
    if not isinstance(issue, int) or issue <= 0: raise ValueError("needs an issue number")
    if not text or "\n" in text or "\r" in text or len(text) > 200: raise ValueError("needs ONE line of at most 200 characters")
    if not re.search(r"[\u05d0-\u05ea]", text): raise ValueError("the notice is in Hebrew")
    return {"repo": repo, "project": project, "issue": issue, "text_he": f"{text} (#{issue})"}

def _notice_key(e): return hashlib.sha1(f"{e['issue']}|{e['text_he'].strip()}".encode("utf-8")).hexdigest()[:12]

def post_notice(c, payload):
    code = CM.http("POST", _u(c, "/api/console/notice"), c["push_key"], payload)[0]
    if code != 200: _note("notice", code)
    return code == 200

def queue_notice(project, issue, text, today):
    """No console here (a cloud session): the notice goes into NOTICE_SEED (commit it in the PR). -> 'queued' or 'exists'."""
    rows = json.loads(NOTICE_SEED.read_text(encoding="utf-8")) if NOTICE_SEED.exists() else []
    e = {"project": project, "issue": issue, "text_he": text.strip(), "date": today}
    if any(_notice_key(r) == _notice_key(e) for r in rows): return "exists"
    NOTICE_SEED.write_text(json.dumps(rows + [e], ensure_ascii=False, indent=1) + "\n", encoding="utf-8"); return "queued"

def post_notice_seed(c, st, now, cfg=None):
    """The tick posts every queued notice once (key in st['notice_sent']); younger than NOTICE_SEED_DAYS only (an older one is logged once). -> True when one failed."""
    try: rows = json.loads(NOTICE_SEED.read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    sent, failed, today = set(st.get("notice_sent", [])), False, israel_now(now).date()
    for e in rows:
        k = _notice_key(e)
        if k in sent: continue
        try:
            if (today - datetime.date.fromisoformat(e["date"])).days > NOTICE_SEED_DAYS:     # #4870: said once (kept in notice_sent), never posted
                log(f"notice seed entry #{e['issue']} of {e['date']} skipped: older than {NOTICE_SEED_DAYS} days, not posted"); sent.add(k); continue
            p = notice_payload(e["project"], repo_of(e["project"], cfg), e["issue"], e["text_he"])
        except (KeyError, ValueError) as x: log(f"notice seed entry skipped: {x}"); continue
        if post_notice(c, p): sent.add(k)
        else: failed = True; break
    st["notice_sent"] = sorted(sent)[-500:]
    return failed

# ---------- the watchdog tick ----------
POLL_MIN_S = 60       # #2628: the console todos list is read at most once a minute (D1 rows_read quota)
SEED_EVERY_S = 3600   # #2628: the seed's full read at most once an hour
SEED_CHECKS_PER_RUN = 8   # #4724: a seed run checks at most this many new entries (each a serial GitHub read in the watchdog step: 49-72 reads per seed pass abandoned todo_tick at 120 s)
SEED_RETRY_S = 600    # #4431: after a failed seed the next try is 10 min later (not an hour, not every minute)
def _st():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def _save(s):
    try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(s), encoding="utf-8")
    except OSError: pass

OPEN_FRESH_S = 1200   # #3726: the saved open list is current for 20 min (the watchdog loop can take 10 min); an older one is unknown, never a short count
def open_snapshot(now):
    """#3726: the open to-do steps the last tick read from the console -> [{key, kind, title, at}] (at = when it was made, epoch s or None); None when there is none or it is older than OPEN_FRESH_S.
    The factory board counts these with the open questions and merge cards as ONE needs-you list (board.needs_you_items)."""
    st = _st()
    ok, at = st.get("open"), st.get("open_at")
    if not isinstance(ok, list) or not isinstance(at, (int, float)) or now - at > OPEN_FRESH_S: return None
    return ok

def drop_open(key):
    """#5060: a to-do closed right now (owner_run after ALL PASSED, the CLI close / done) leaves the saved needs-you list at once: the board's next fast pass does not show it until the next tick."""
    st = _st()
    if isinstance(st.get("open"), list): st["open"] = [i for i in st["open"] if i.get("key") != key]
    st["dropped"] = sorted({*st.get("dropped", []), key})      # a tick that is running now read it as open: its end leaves it out too
    if isinstance(st.get("merge_steps"), list): st["merge_steps"] = [i for i in st["merge_steps"] if i.get("key") != key]
    _save(st)

MERGE_EVERY_S = 60
def merge_pass(now=None, c=None, ctx=None, send=None):
    """#5060: a merged PR closes its merge-click step (check `main-has:`) within 2 minutes, not at the next slow tick. The watchdog's fast pass starts it in the background; it reads at most once
    a minute, only the steps the last tick saved. -> number closed."""
    now = time.time() if now is None else now
    st = _st()
    steps = st.get("merge_steps")
    if not steps or 0 <= now - st.get("merge_at", 0) < MERGE_EVERY_S: return 0
    c = c or CM.conf()
    if not c: return 0
    st["merge_at"] = now; _save(st)
    ctx, n = ctx or Ctx(now=now), 0
    for it in steps:
        try:
            if run_item(it, ctx) is not True or not close(c, it, "retired" if retired(it) else "check"): continue
            drop_open(it["key"]); n += 1
            if retired(it): continue                   # #5255: a removed seed entry closes with no '✓' notice, as in tick
            if _round_hour_managed() is not None:      # #5668: told in the one daily round
                s2 = _st(); s2["done_fast"] = s2.get("done_fast", []) + [it["title_he"]]; _save(s2); continue
            if send is None:
                import owner_push; send = owner_push.send
            send("✓ " + it["title_he"])
        except Exception as e: log(f"merge step failed: {type(e).__name__}: {e}")
    return n

def _later_of(items, waits, now):
    """#3954: the items that wait (not counted in Needs you), each with its title, what it waits for and when: [{key, title, on, when}], oldest first. A card has no title here: what it waits for stands in."""
    title = {i["key"]: i.get("title_he") or "" for i in items}
    return [{"key": k, "title": title.get(k) or w.get("on") or "", "on": w.get("on", ""), "when": w.get("when", "")} for k, w in sorted(waits.items())]

def _open_of(items, now):
    items = [i for i in items if not (isinstance(i.get("later_until"), (int, float)) and i["later_until"] > now * 1000)]      # #4443 moved to later on the console: not in the needs-you count (a due time that passed counts it again)
    return [{"key": i["key"], "kind": i.get("kind") or "step", "auto": bool(i.get("check")) and not no_check(i.get("check")), "title": i.get("title_he") or "", "at": i["created_at"] / 1000 if isinstance(i.get("created_at"), (int, float)) and i["created_at"] > 0 else None,
             **{k: v for k, v in (("issue", i.get("issue")), ("repo", i.get("repo")), ("steps", i.get("steps_he")), ("waits", waits_text(i))) if v}} for i in items]   # #3954: the panel's "do now" card

def waits_text(it):
    """#6733: what waits for this step, as the card says it; '' when it does not say."""
    b = (it.get("why") or {}).get("blocks") or {}
    return str((b.get("titles") or [""])[0]) if b.get("n") else ""

def needs_count(act, waits, now):
    """#6733: THE needs-you number = the to-do steps he can do now + the open question and merge cards that do not wait: the same list as the board's tile and the console's count."""
    listed = CM.listed_snapshot(now) or []
    return len(act) + sum(1 for q in listed if isinstance(q, dict) and q.get("key") not in waits)

def daily_text(items, now, min_age=DAY):
    """ONE line with the count per project; no titles, no secret values. '' when nothing is open over `min_age` s (#5654: 0 = every open item)."""
    old = [i for i in items if i.get("status") == "open" and (not min_age or now * 1000 - (i.get("created_at") or 0) > min_age * 1000)]
    if not old: return ""
    per = {}
    for i in old: per[i["project"]] = per.get(i["project"], 0) + 1
    return "⏳ מחכה לך: " + " · ".join(f"{p} {n}" for p, n in sorted(per.items())) + f" (סה״כ {len(old)})"

def with_done(text, st):
    """#5668 self-managed: the round's text plus what closed since the last one."""
    return "\n".join([x for x in [text] if x] + ["✓ " + t for t in (st.get("done_lines") or [])[-20:]])

def weekly_text(items, notices, unseen="", merge="", questions=0):
    """Sunday round: decisions the agents made by rule (each with 'לשנות') + the open KEEP items + (#3390) ONE idle line "N changes still unseen in play" (`unseen`, from tools/seen_in_play.py)."""
    lines = ["📋 סיכום שבועי"]
    if unseen: lines += [unseen]
    if notices: lines += ["החלטות שהסוכנים קיבלו לפי כלל (לשנות: ענה 'לשנות <מספר>'):"] + [f"{n}. {x.get('text_he', '')}" for n, x in enumerate(notices, 1)]
    keep = [i for i in items if i.get("status") == "open" and i.get("kind") in KEEP_KINDS]
    if keep: lines += ["פתוח אצלך:"] + [f"• [{i['project']}] {i['title_he']}" for i in keep]
    if questions: lines += [f"שאלות פתוחות אצלך: {questions}"]      # #5654: the open question cards (question_items)
    if merge: lines += [merge]      # #5654: the open merge cards (merge_ok_list_text)
    return "\n".join(lines) if len(lines) > 1 else ""

def israel_now(now):
    import israel_time
    return israel_time.now_il(now)   # #1092: no tz database needed (Windows)

def merge_ok_items(project=None):
    """#904: the open merge-ok questions (Tier R PRs waiting for the owner's tap) as to-do-like rows for the daily reminder. [] when unreadable."""
    try:
        import owner_q as OQ, merge_ok
        project = project or CM.R.CFG.get("console_project", "oren")
        dec = CM.declined_set(CM._load())      # #4083: a head the owner answered 'not now' is not a reminder
        return [{"status": "open", "kind": "merge-ok", "key": q.get("key"), "project": project, "created_at": _iso(q.get("at")) * 1000}
                for q in OQ.open_list() or [] if (merge_ok.is_merge_ok(q.get("text")) or merge_ok.mark_of(q.get("text")))
                and not (merge_ok.mark_of(q.get("text")) and "%d:%s" % merge_ok.mark_of(q.get("text")) in dec)]
    except Exception: return []

def question_items(now):
    """#5654: self-managed = an open question card that was not asked --urgent is counted in the daily reminder. -> to-do-like rows over every console repo.
    Posted cards plus queued ones. Reads only: the owner_q state belongs to the owner_q steps."""
    out = {}
    try:
        import owner_q as OQ, merge_ok, qwin as QW
        for project, repo in OQ.console_projects().items():
            with OQ.in_repo(repo):
                qs = list(OQ.open_list() or [])
                qs += [{"key": OQ.key_of(p["window"], p["question"]), "text": p["question"], "window": p["window"], **OQ.meta_of(OQ.key_of(p["window"], p["question"]))}
                       for p in OQ._state().get("pending", [])]
                bad = CM.unlisted(qs)
            for q in qs:
                text, k = q.get("text") or "", q.get("key")
                if k in bad or q.get("urgent") or OQ.is_test_key(k) or QW.is_note(q) or merge_ok.is_merge_ok(text) or merge_ok.mark_of(text): continue   # merge cards: merge_ok_items
                out[k] = {"status": "open", "kind": "question", "key": k, "project": project, "created_at": 0}
    except Exception as e: log(f"question count failed: {type(e).__name__}: {e}")
    return list(out.values())

# ---------- #2469: the merge-OK cards as ONE batched list at fixed Israel hours (the gate and who approves stay as they are) ----------
MERGE_OK_SLOTS = (9, 13, 17, 21)
CARD_RE = re.compile(r"PR #(\d+) - (.*?)\. (?:בדיקה|סקירת הקוד:)", re.S)      # #3500: the review is named 'סקירת הקוד' now; cards posted before say 'בדיקה עצמאית'

def merge_ok_slots(cfg):
    """Hours (Israel) of the batched list: config `merge_ok_slots = "9,13,17,21"`; bad value -> the default."""
    try:
        h = sorted({int(x) for x in str(cfg.get("merge_ok_slots", "")).split(",") if x.strip()})
        if h and all(0 <= x <= 23 for x in h): return h
    except ValueError: pass
    return list(MERGE_OK_SLOTS)

def merge_ok_cards(open_qs, declined=()):
    """Pure: [{pr, title}] of the open merge-ok questions (PR number and its title in plain words). #4083: not a card of a head the owner answered 'not now' (`declined` = {'pr:head'})."""
    import merge_ok
    out = []
    for q in open_qs or []:
        t = q.get("text") or ""
        if not merge_ok.is_merge_ok(t): continue
        mk = merge_ok.mark_of(t)
        if mk and f"{mk[0]}:{mk[1]}" in declined: continue
        m = CARD_RE.search(t)
        if m: out.append({"pr": int(m.group(1)), "title": re.sub(r"\s+", " ", m.group(2)).strip()})
    return out

def merge_ok_list_text(cards):
    """One header line + one plain line per card, the PR named. '' when no card."""
    if not cards: return ""
    return "\n".join([f"📋 מחכים לאישור מיזוג שלך ({len(cards)}):"] + [f"• PR #{c['pr']} - {c['title']}" for c in cards])

def merge_ok_due(w, slots, last):
    """The slot id ('YYYY-MM-DDTHH') of the latest slot already passed today that was not sent yet; None when nothing is due."""
    passed = [h for h in slots if h <= w.hour]
    if not passed: return None
    sid = f"{w:%Y-%m-%d}T{passed[-1]:02d}"
    return None if last == sid else sid

def merge_ok_cards_now():
    try:
        import owner_q as OQ
        skip = waiting_now()
        return merge_ok_cards([q for q in OQ.open_list() or [] if q.get("key") not in skip], CM.declined_set(CM._load()))   # #3954: a waiting card is not asked for now; #4083: nor a declined head
    except Exception: return []

def _round_hour_managed():
    """#5487: the hour of the daily reminder while the owner's self-managed rules are on, else None."""
    try:
        import owner_auto
        return owner_auto.ROUND_HOUR if owner_auto.self_managed() else None
    except Exception: return None

def merge_ok_batch(now, send, st):
    """At each fixed hour send ONE list of every open merge-ok card; the slot is recorded in `st` (sent or nothing open). -> True when sent.
    #5487 self-managed: no list of its own (the cards are in the one daily reminder)."""
    if _round_hour_managed() is not None: return False
    sid = merge_ok_due(israel_now(now), merge_ok_slots(CM.R.CFG), st.get("merge_ok_slot", ""))
    if not sid: return False
    t = merge_ok_list_text(merge_ok_cards_now())
    st["merge_ok_slot"] = sid
    if t: send(t)
    return bool(t)

OLD_NO_CHECK = NONE

def audit(todos, ctx=None, questions=(), declined=()):
    """#4083 pure (the check runs only when `ctx` is given): everything on the Needs-you list that breaks 'only what the owner can act on now', as ['<kind> <key>: <rule>'].
    to-do steps: no-check (neither a done check nor a reason), duplicate (the same step open twice), done (its check passes now). questions and merge cards: answered / declined / duplicate (console_mirror.unlisted)."""
    out = [f"step {i['key']}: no-check" for i in todos if i.get("status", "open") == "open" and not (i.get("check") or "").strip()]
    out += [f"step {k}: duplicate" for k in extra_duplicates(todos)]
    out += [f"step {i['key']}: {w}" for i in todos if i.get("status", "open") == "open" for w in [not_his(i, his_script=bool((i.get("why") or {}).get("keep")))] if w]      # #5668
    if ctx is not None:
        out += [f"step {i['key']}: done" for i in todos if i.get("status", "open") == "open" and (i.get("check") or "").strip() and run_item(dict(i, tap_at=None), ctx) is True]
    out += [f"question {k}: {why}" for k, why in CM.unlisted(list(questions), declined).items()]
    return out

CHECKS_PER_TICK = 8      # #3632: owner to-do done checks per pass (8 run side by side)

def waiting_now():
    """(#3954) key -> {repo, on, when}: the open items the owner cannot act on now, as the last tick computed them (owner_wait). {} when none / unreadable."""
    try:
        import owner_wait as OW
        return OW.saved(CM.R.RUNS)
    except Exception: return {}

def _issue_of(ctx):
    """(#3954) lookup(repo, n) for an issue of another repo -> the issue or None."""
    def look(repo, n):
        rc, d = (ctx or Ctx()).gh(f"repos/{repo}/issues/{int(n)}")
        return d if not rc and isinstance(d, dict) else None
    return look

def _steady(rows):
    """The list without the basis of each estimate: the counts inside it move all the time and are not a change worth a send."""
    return [(r["repo"], r["key"], r["on"], re.sub(r" \([^()]*\)$", "", r["when"])) for r in rows]

WAITS_WHEN_S = 1800      # #5818 a list where only an estimate moved is sent at most this often: every send writes D1 rows (the free plan has 100,000 a day for the whole account)

def waits_pass(c, items, now, st, ctx=None):
    """(#3954) compute what waits (to-dos and cards), save it and give the console the whole list when it changed (only an estimate moved: at most every WAITS_WHEN_S) and once an hour. -> {key: {repo, on, when}}.
    A failure returns the last saved list: a waiting item never turns "new" (a ping) just because something could not be read."""
    try:
        import owner_wait as OW
        listed = CM.listed_snapshot(now)
        cards = None if listed is None else [{"key": q["key"], "repo": q.get("repo") or CM.R.REPO} for q in listed if isinstance(q, dict) and q.get("key")]
        rows = OW.update(items, cards, CM.R.REPO, CM.R.RUNS, now, lookup=_issue_of(ctx),
                         check=lambda chk, rp: run_check(chk, rp or CM.R.REPO, ctx or Ctx(now=now)) is True)
    except Exception as e:
        log(f"waits failed: {type(e).__name__}: {e}"); return waiting_now()
    try:        # sending never stops the pass: a lost send is made again next tick
        body = [{"repo": v["repo"], "key": k, "on": v["on"], "when": v["when"]} for k, v in sorted(rows.items())]
        last = st.get("waits_sent") or {}
        old, age = last.get("rows") or [], now - last.get("at", 0)
        who = lambda rows: [r[:3] for r in _steady(rows)]
        if who(body) != who(old) or (_steady(body) != _steady(old) and age >= WAITS_WHEN_S) or "rows" not in last or age >= SEED_EVERY_S:
            code = CM.http("POST", _u(c, "/api/console/waits"), c["push_key"], {"waits": body})[0]
            if code == 200: st["waits_sent"] = {"rows": body, "at": now}
            else: log(f"waits not taken: HTTP {code}, {len(body)} rows")   # #5017 tried again next tick; a lasting refusal (a list over the console's 400 cap) shows in the log
    except Exception as e: log(f"waits not sent: {type(e).__name__}")
    return rows

def tick(now=None, send=None, ctx=None, c=None, notices=None, dot=None, unseen=None):
    """One pass: run every open item's check (a passing one closes with ONE '✓ title' line), answer 'עשיתי' taps, ping on new items,
    the daily reminder, the Sunday 20:00 (Israel) weekly round,
    new items to the dot (#2968; only with the real sender or an explicit `dot`). -> True when something failed. Never raises."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    _FAILS.clear()
    if not c: return False
    try:
        ring = send
        if send is None:
            import owner_push; send, ring = owner_push.send, owner_push.ring
        ctx = ctx or Ctx(now=now)
        rh = _round_hour_managed()      # #5487: self-managed = the daily reminder of what is still open (and the done lines) leaves at this hour; a new item rings at once (#6312, owner order 27 Dec)
        done_line = (lambda t: send("✓ " + t)) if rh is None else (lambda t: st.setdefault("done_lines", []).append(t))      # #5668: the done lines too
        st0 = _st()
        if 0 <= now - st0.get("poll_at", 0) < POLL_MIN_S: return False   # #2628: never read the console list more often than once a minute
        st0["poll_at"] = now; st0.pop("dropped", None); _save(st0)
        seed_failed = False
        if now - st0.get("seed_at", 0) >= (SEED_RETRY_S if st0.get("seed_failed") else SEED_EVERY_S):               # #2628: the seed (one full read) at most once an hour; #4431: a failed one is tried again after SEED_RETRY_S
            st0["seed_at"], st0["seed_failed"] = now, True; _save(st0)      # #4724: 'tried now' BEFORE the seed: a seed the watchdog abandons waits SEED_RETRY_S, never restarts on the next pass
            seed_more = False
            try:
                r = seed(c, ctx); seed_failed = bool(r.get("failed")); seed_more = bool(r.get("deferred"))      # #2116: a merged seed entry appears by itself (idempotent; its new keys ping below); note of PR #2129: a failed entry sets the tick's failed flag
                if seed_failed: _FAILS.append(f"seed: {r['failed']} entries failed")
            except Exception as e: log(f"seed failed: {type(e).__name__}: {e}"); seed_failed = True; _FAILS.append(f"seed: {type(e).__name__}")
            st0 = _st(); st0["seed_at"], st0["seed_failed"] = (now - SEED_EVERY_S + SEED_RETRY_S if seed_more and not seed_failed else now), seed_failed; _save(st0)      # #4724: deferred entries come SEED_RETRY_S later; #4431: the failure is remembered until a seed succeeds, so the next tick is not reported as 'recovered'
        elif st0.get("seed_failed"): seed_failed = True; _FAILS.append("seed: the last seed failed, not tried again yet")
        items = fetch(c, "open")
        if items is None: return True
        st, failed = _st(), seed_failed
        failed = retire_pass(c, items, st, now, ctx) or failed         # #5668: only what is really his stays
        items = [i for i in items if i.get("status", "open") == "open"]
        try: relabel(c, items)                                         # #3453: an open script card takes its label from the current registry
        except Exception as e: log(f"relabel failed: {type(e).__name__}: {e}")
        for it in items:                                               # #4083: an old item with no check at all gets the written reason (the owner's tap closes it)
            if not (it.get("check") or "").strip(): it["check"] = OLD_NO_CHECK; push(c, it)
        todo = [it for it in items if it.get("check") and (not no_check(it["check"]) or it.get("tap_at"))]   # #4083: a `none:` item is looked at only after the owner's 'done' tap
        if len(todo) > CHECKS_PER_TICK:                                # #3632: each check can be a gh/cf call of up to 60 s: a fixed number per pass, the longest unchecked first
            at = st.get("chk_at") if isinstance(st.get("chk_at"), dict) else {}
            fresh = lambda it: (it.get("tap_at") or 0) / 1000 > at.get(it["key"], 0)     # #3897: tapped 'done' after its last check: checked in this pass, not after the rotation
            todo = sorted(todo, key=lambda it: (not fresh(it), at.get(it["key"], 0), it["key"]))[:CHECKS_PER_TICK]
            st["chk_at"] = {**{k: v for k, v in at.items() if k in {i["key"] for i in items}}, **{it["key"]: now for it in todo}}
        # #2803: each check can wait on a gh/cf call; run them side by side, handle results in order. The watchdog's tick mode is
        # thread-local, so it is copied into every worker (as watchdog.step does): bounded calls, one try, no rate-limit sleeps.
        G = CM.R.ghcache; cap, down = G.tick_cap(), bool(getattr(G._TICK, "gh_down", False)); downs = []
        wt, cnt = getattr(G._TICK, "waits", None), getattr(G._TICK, "count", None)      # #5068: the step's call timing and call count follow the checks into the workers
        def _chk(it):
            try:
                if not cap: return run_item(it, ctx)
                with CM.R.tick_mode(cap):
                    G._TICK.gh_down = down; G._TICK.waits = wt; G._TICK.count = cnt
                    try: return run_item(it, ctx)
                    finally: downs.append(bool(getattr(G._TICK, "gh_down", False)))
            except Exception as e: log(f"check failed: {type(e).__name__}: {e}"); return None
        with ThreadPoolExecutor(max_workers=8) as ex: results = list(ex.map(_chk, todo))
        if cap and any(downs): G._TICK.gh_down = True     # a gh timeout in a worker: the tick's later gh calls fail at once (#365)
        for it, r in zip(todo, results):
            if r is True:
                if close(c, it, "retired" if retired(it) else "owner" if no_check(it.get("check")) else "check"):
                    if not retired(it) and it["key"] not in _st().get("dropped", []): done_line(it["title_he"])      # #5060: merge_pass told it already
                    it["status"] = "done"
                else: failed = True
            elif r is None: failed = blind_note(st, it, now) or failed                   # #3538: a check nobody can read is told, never silently open
            elif it.get("tap_at") and r is not None and not it.get("missing"):
                why = "לא מוכר לבדיקה אוטומטית" if r == "unknown" else "עדיין חסר"
                push(c, dict(it, missing=why))
        _ro, _batch, _open = {it["key"] for it, r in zip(todo, results) if r is None}, {it["key"] for it in todo}, {i["key"] for i in items}
        st["blind"] = {k: v for k, v in (st.get("blind") or {}).items() if k in _ro or (k in _open and k not in _batch)}   # #3538: readable again -> forgotten; #4570: a card still open that was not in this tick's batch keeps its time (the rotation will reach it), else the 24 h alarm never fires with more than CHECKS_PER_TICK cards
        items = [i for i in items if i.get("status") == "open"]
        for k in extra_duplicates(items):                              # #4083: the same step open twice (an older record): only the oldest stays, the others close at once
            dup = next(i for i in items if i["key"] == k)
            if close(c, dup, "agent"): dup["status"] = "done"; log(f"closed duplicate item {k}")
            else: failed = True
        items = [i for i in items if i.get("status") == "open"]
        waits = waits_pass(c, items, now, st, ctx)
        st["dropped"] = _st().get("dropped", [])                       # #5060: closed while this tick ran (owner_run, the CLI, merge_pass): never put back
        items = [i for i in items if i["key"] not in st["dropped"]]
        act = [i for i in items if i["key"] not in waits]              # #3954: only what he can act on now counts, pings and reaches the dot
        seen = set(st.get("seen", []))
        new = [i for i in act if i["key"] not in seen]                 # an item that stops waiting is new to him: it pings then
        if new and "seen" in st:
            try:
                import owner_count
                for i in new:
                    if i.get("kind") == "step":
                        kind, key, keep = owner_count.of_step(i)
                        owner_count.note(kind, key, now, keep=keep, issue=i.get("issue"))
            except Exception: pass       # counting never delays the notification
            if any(pings_at_once(i) for i in new): ring(f"➕ מחכה לך ({needs_count(act, waits, now)})")
        st["seen"] = sorted({i["key"] for i in act})
        st["later"], st["later_at"] = _later_of(items, waits, now), now      # #3954: the folded Later list of the panel
        st["merge_steps"] = [{k: i.get(k) for k in ("key", "repo", "check", "title_he")} for i in items if (i.get("check") or "").startswith("main-has:")]
        st["open"], st["open_at"] = _open_of(act, now), now                  # #3726: the same list, for the needs-you tile; #4992: only what he can act on now (act, #3954), as the board counts: a step that waits on other work is not "needs you"
        w = israel_now(now)
        week = w.strftime("%G-%V")
        weekly_due = w.weekday() == 6 and w.hour >= (20 if rh is None else rh) and st.get("weekly") != week
        today = w.strftime("%Y-%m-%d")
        if rh is None: daily_due = now - st.get("daily", 0) >= DAY
        else: daily_due = w.hour >= rh and st.get("daily_day") != today and not weekly_due      # on Sunday the weekly text IS the round
        told = act      # #5654: self-managed = the round carries every open step made before today's round hour; a later one waits for the next round
        if rh is not None:
            cut = now - (w.hour - rh) * 3600 - w.minute * 60 - w.second
            told = [i for i in act if (i.get("created_at") or 0) <= cut * 1000]
        asked = [q for q in question_items(now) if q["key"] not in waits] if rh is not None and (daily_due or weekly_due) else []      # #5654
        if daily_due:
            t = daily_text(told + asked + [m for m in merge_ok_items() if m.get("key") not in waits], now, DAY if rh is None else 0)             # #904: the merge-ok questions count in the daily reminder (the only nag for them)
            t = with_done(t, st) if rh is not None else t
            if t: send(t); st.pop("done_lines", None); st["daily"], st["daily_day"] = now, today
        merge_ok_batch(now, send, st)                                  # #2469
        try: failed = post_notice_seed(c, st, now) or failed          # #4074: queued decision notices reach the console before the weekly round reads it
        except Exception as e: log(f"notice seed failed: {type(e).__name__}: {e}"); failed = True
        if weekly_due:
            if notices is None:
                code, d = CM.http("GET", _u(c, "/api/console/notices"), c.get("read_key") or "")
                notices = [n for n in d.get("notices", []) if n.get("at", 0) / 1000 > now - 7 * DAY] if code == 200 else []
            if unseen is None:   # #3390: lines of docs/agents/seen-in-play.md waiting more than 7 days with no real play (the weekly gate above = once a week)
                try: import seen_in_play; unseen = seen_in_play.weekly_line(now)
                except Exception as e: log(f"unseen line failed: {type(e).__name__}"); unseen = ""
            t = weekly_text(told, notices, unseen, "" if rh is None else merge_ok_list_text(merge_ok_cards_now()), len(asked))
            if rh is not None: t = with_done(t, st)
            if t: send(t); st.pop("done_lines", None)
            if rh is None: st["weekly"] = week
            elif t: st["weekly"], st["daily"], st["daily_day"] = week, now, today      # #5654: nothing sent = the day is not done
        fresh = _st(); gone = set(fresh.get("dropped", []))
        if fresh.get("done_fast"): st["done_lines"] = st.get("done_lines", []) + fresh["done_fast"]      # #5668: closed by merge_pass, for the next round
        st.pop("done_fast", None)
        st.update(dropped=sorted(gone), open=[i for i in st["open"] if i["key"] not in gone], merge_steps=[i for i in st["merge_steps"] if i["key"] not in gone])
        _save(st)
        return failed
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); _FAILS.append(f"tick: {type(e).__name__}"); return True

# ---------- CLI ----------
def main(argv=None, conf=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    for f in ("project", "repo", "title"): a.add_argument("--" + f, required=(f != "repo"))
    a.add_argument("--issue", type=int); a.add_argument("--steps", default=""); a.add_argument("--check", default=""); a.add_argument("--kind", default="step")
    a.add_argument("--no-check-why", default="")   # #4083: no automatic check is possible: the reason (an item has a --check or this)
    a.add_argument("--why", default=""); a.add_argument("--why-you", default="")   # #3399: why this is on the list, and why it is his
    a.add_argument("--keep", default="", help="the KEEP kind that makes it his: money|secret|privacy|delete|account-click|settings (#5668); none = refused, unless its owner script is registered owner-only")
    a.add_argument("--gate-refused", action="store_true", help="#5668: the script gate refused this script, so the agents cannot run it")
    a.add_argument("--waits", default="", help="#6733: what waits for this step (one Hebrew line); without it the card goes to the waiting list")
    a.add_argument("--later-on", default="", help="#6733: what the later moment is, with one of --later-until / --later-issue / --later-check")
    a.add_argument("--later-until", default=""); a.add_argument("--later-issue", type=int); a.add_argument("--later-check", default="")
    a.add_argument("--script", default="")   # #2422: an owner script -> the title says "auto-run if approved" or "needs you"
    sub.add_parser("list"); sub.add_parser("seed"); sub.add_parser("tick")
    nt = sub.add_parser("notice", help="#4074 record a decision notice (ONE Hebrew line + issue) for the weekly owner round; no console here = queued in owner_notice_seed.json (commit it)")
    nt.add_argument("--issue", type=int, required=True); nt.add_argument("--text", required=True); nt.add_argument("--project", default="infra"); nt.add_argument("--repo", default="")
    sub.add_parser("check", help="#4562 dry run: every open card with its check result (true / false / could not tell); sends nothing")
    cl = sub.add_parser("close", help="#4562 an agent closes ONE open card that is done or dropped (done_by agent), with the evidence")
    cl.add_argument("key"); cl.add_argument("--status", default=""); cl.add_argument("--evidence", default="")
    sub.add_parser("done", help="the owner said (chat) that he did it: close the item").add_argument("key")
    w = sub.add_parser("wait", help="#3954: an item (to-do or card key) he cannot act on now: what it waits for and when")
    w.add_argument("key"); w.add_argument("--on", default=""); w.add_argument("--issue", default="", help="N of the main repo, or owner/repo#N (required for a step of another repo)"); w.add_argument("--until", default="", help="YYYY-MM-DD")
    w.add_argument("--unknown", default="", help="why no date is known"); w.add_argument("--clear", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "close" and (args.status not in ("done", "dropped") or not args.evidence.strip()):
        print("close needs --status done|dropped and --evidence <what you saw>; nothing closed", file=sys.stderr); return 2
    c = CM.conf() if conf is None else conf
    if args.cmd == "notice":
        try: p = notice_payload(args.project, args.repo or repo_of(args.project), args.issue, args.text)
        except (ValueError, KeyError) as e: print(f"not recorded: {e}", file=sys.stderr); return 2
        if not c:
            r = queue_notice(args.project, args.issue, args.text, israel_now(time.time()).strftime("%Y-%m-%d"))
            print(f"{r} in {NOTICE_SEED.name}: commit it in your PR; the watchdog posts it once"); return 0
        if not post_notice(c, p): print("the console did not take it: " + (fail_reason() or "?"), file=sys.stderr); return 1
        print("recorded: the next weekly round lists it"); return 0
    if not c: print("no ~/.oren/console.json", file=sys.stderr); return 2
    if args.cmd == "list":
        code, d = CM.http("GET", _u(c, "/api/console/todos?state=open"), c.get("read_key") or "")   # #1308: an error is never an empty list
        if code != 200:
            print(f"console error: {'HTTP ' + str(code) + (' (wrong console key?)' if code in (401, 403) else '') if code else 'no network'}", file=sys.stderr); return 1
        for i in d.get("todos", []): print(f"{i['key']}  [{i['kind']}] {i['title_he']}  check={i.get('check') or '-'}")
        return 0
    if args.cmd == "wait":
        import owner_wait as OW
        items = fetch(c, "open")
        hit = [i for i in items or [] if args.key in (i["key"], i["key"].split(":")[-1])]
        if len(hit) > 1: print("that short key names more than one item; use the full key (see: list); nothing changed", file=sys.stderr); return 1
        key = hit[0]["key"] if hit else args.key
        if args.clear: print("cleared " + key if OW.clear_wait(CM.R.RUNS, key) else "no wait was set on " + key); return 0
        if not hit and not OW.CARD_KEY.fullmatch(key):
            print("the console was not read; nothing changed" if items is None else "not an open to-do key (see: list) or a card key; nothing changed", file=sys.stderr); return 1
        m = re.fullmatch(r"(?:([\w.-]+/[\w.-]+)#)?#?(\d+)", args.issue.strip())
        if args.issue and not m: print("--issue is N or owner/repo#N; nothing changed", file=sys.stderr); return 1
        other = (m[1] or "") if m else ""
        of = hit[0] if hit else next((q for q in CM.listed_snapshot(time.time()) or [] if q.get("key") == key), {})   # a card names its repo too
        if m and not other and of.get("repo") not in (None, CM.R.REPO):
            print(f"this item belongs to another repo: write --issue owner/repo#{m[2]}; nothing changed", file=sys.stderr); return 1
        try: OW.set_wait(CM.R.RUNS, key, args.on, int(m[2]) if m else None, args.until, args.unknown, "" if other == CM.R.REPO else other, _issue_of(Ctx()))
        except ValueError as e: print(f"{e}; nothing changed", file=sys.stderr); return 1
        drop_open(key)      # #5060: it leaves the needs-you list now, not at the next tick
        print("waiting " + key + (f"; no date and no issue to check: it ends by itself after {OW.MAX_LIFE // 86400} days and the item counts and pings again" if args.unknown.strip() else "")); return 0
    if args.cmd == "check":      # #4562 read only: no push, no close, no ping
        items = fetch(c, "open")
        if items is None: print("the console was not read; " + (fail_reason() or "no list"), file=sys.stderr); return 1
        ctx = Ctx()
        for i in items:
            r = run_item(i, ctx)
            word = "true" if r is True else "false" if r is False else "could not tell"
            print(f"{i['key']}  check={i.get('check') or '-'}  {word}" + (f"  ({blind_reason(i.get('check'), i.get('repo'))})" if word == "could not tell" and not no_check(i.get("check")) else ""))
        return 0
    if args.cmd == "close":
        items = fetch(c, "open")
        if items is None: print("the console was not read; nothing closed", file=sys.stderr); return 1
        hit = [i for i in items if args.key in (i["key"], i["key"].split(":")[-1])]
        if len(hit) != 1: print("not exactly one open item with that key (see: list); nothing closed", file=sys.stderr); return 1
        if not close(c, hit[0], "agent", args.status): print("the console did not close it", file=sys.stderr); return 1
        drop_open(hit[0]["key"]); log(f"closed {hit[0]['key']} as {args.status} by an agent: {' '.join(args.evidence.split())[:200]}"); print(f"closed {hit[0]['key']} ({args.status})"); return 0
    if args.cmd == "done":
        items = fetch(c, "open")
        if items is None: print("the console was not read; nothing closed", file=sys.stderr); return 1
        hit = [i for i in items if args.key in (i["key"], i["key"].split(":")[-1])]
        if len(hit) != 1: print("not exactly one open item with that key (see: list); nothing closed", file=sys.stderr); return 1
        if not close(c, hit[0], "owner"): print("the console did not close it", file=sys.stderr); return 1
        drop_open(hit[0]["key"]); print("closed " + hit[0]["key"]); return 0
    if args.cmd == "seed": print(seed(c, Ctx())); return 0
    if args.cmd == "tick": return 1 if tick(c=c) else 0
    if args.script: import script_gate as SG; args.title = SG.todo_title(args.script, args.title)
    try: it = build(args.project, args.repo or repo_of(args.project), args.issue, args.title, args.steps, args.check, args.kind, why=args.why, why_you=args.why_you, no_check_why=args.no_check_why, keep=args.keep, gate_refused=args.gate_refused,
                    waits_for=args.waits, later={"on": args.later_on, "until": args.later_until, "issue": args.later_issue, "check": args.later_check} if (args.later_on or args.later_until or args.later_issue or args.later_check) else None)
    except ValueError as e: print(f"not added: {e}", file=sys.stderr); return 2
    r = add(c, it, Ctx()); print(r, it["key"]); return 0 if r != "failed" else 1

if __name__ == "__main__":
    sys.exit(main())

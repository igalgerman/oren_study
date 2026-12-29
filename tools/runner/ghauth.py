"""#363 step A: the bots (runner, watchdog, panel, ghcache, remote.py) call gh with a GitHub App installation token,
so they have their own primary AND secondary rate limits instead of the owner's personal login.
Claude sessions keep the owner's login: only commands that start with `gh` get GH_TOKEN (apply()).
Config (tools/runner/config.toml): github_app_id, github_app_installation_id, github_app_key (path of the private key,
OUTSIDE the repo). The key is read only to sign the JWT; it is never printed, logged or copied.
Not set up, key missing or a mint failing -> '' = gh uses the owner login as before (the failure is logged, retried after BACKOFF)."""
import atomic_io as AW
import base64, json, os, shutil, subprocess, time, tempfile, urllib.request
from datetime import datetime, timezone
from pathlib import Path
import localcfg   # #1837: config.toml + the owner's config.local.toml
import testguard   # #5547: retry waits take no time under a test

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
TOKEN_FILE, LOG = RUNS / "gh_app_token.json", RUNS / "ghauth.log"   # .runs is gitignored; one token shared by every bot process
REFRESH = 600              # s before expiry a new token is minted (tokens live 1 h)
BACKOFF = 300              # s after a failed mint before the next try
MINT_TRIES, MINT_WAIT = 3, (1, 3)   # #912: a mint is tried 3 times (waits between) before falling back / logging a failure
LOCK_FILE, LOCK_STALE = RUNS / "gh_app_token.lock", 90   # #912: one process mints; the others wait for its token (a lock older than this is dead)
OWNER = "OREN_GH_OWNER"    # env marker: run this gh call as the owner (e.g. the owner's budget on the dashboard)
API = "https://api.github.com"

def _cfg():
    try:
        return localcfg.load(HERE)
    except Exception: return {}

def app_cfg(cfg):
    """(app_id, installation_id, key_path) or None when the App is not set up."""
    a, i, k = cfg.get("github_app_id"), cfg.get("github_app_installation_id"), cfg.get("github_app_key")
    return (int(a), int(i), str(k)) if a and i and k else None

def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

def _openssl():
    git = Path(_cfg().get("bash") or "bash").parent.parent      # #5315: Git for Windows ships openssl next to the configured bash
    return shutil.which("openssl") or next((p for p in (f"{git.as_posix()}/{d}/bin/openssl.exe" for d in ("usr", "mingw64")) if os.path.exists(p)), "openssl")

def sign_rs256(data, key_path):
    """RS256 signature of data with the PEM key at key_path (python `cryptography` if installed, else the openssl CLI)."""
    key_path = os.path.expanduser(key_path)
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError:
        p = subprocess.run([_openssl(), "dgst", "-sha256", "-sign", key_path], input=data, capture_output=True, timeout=30,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        if p.returncode: raise RuntimeError(f"openssl sign failed rc {p.returncode}")   # stderr not echoed: no key material in logs
        return p.stdout
    key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=None)
    return key.sign(data, padding.PKCS1v15(), hashes.SHA256())

def make_jwt(app_id, key_path, now, sign=None):
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"iat": int(now) - 60, "exp": int(now) + 540, "iss": str(app_id)}, separators=(",", ":")).encode())
    msg = f"{head}.{body}"
    return f"{msg}.{_b64((sign or sign_rs256)(msg.encode(), key_path))}"

def post_token(url, jwt):
    req = urllib.request.Request(url, method="POST", data=b"", headers={
        "Authorization": f"Bearer {jwt}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

def parse_time(s):
    try: return int(datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError): return 0

def _read():
    try: return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _write(d):
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        AW.sweep(TOKEN_FILE, prefix=".gh_app_token.")      # #3379: start-up sweep of this helper's old temp files
        fd, tmp = tempfile.mkstemp(dir=RUNS, prefix=".gh_app_token.", suffix=".tmp")   # mkstemp: owner-only file mode
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(d, f)
        except BaseException: AW.replace_failed(tmp); raise
        AW.replace(tmp, TOKEN_FILE)                        # atomic: other bot processes never read half a file; a failed rename removes the temp file
    except OSError: pass

def _log(now, msg):
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f: f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))} {msg[:300]}\n")
    except OSError: pass

_held = False
def _lock(now, sleep=None, waits=10):
    """#912: take the mint lock (O_EXCL file; a lock older than LOCK_STALE is dead). Another process holds it: wait up to `waits` s for its
    token to land -> False (the caller reads the token file). True = we hold it."""
    global _held
    for i in range(waits + 1):
        try:
            RUNS.mkdir(parents=True, exist_ok=True)
            fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.close(fd); _held = True; return True
        except FileExistsError:
            try:
                if time.time() - LOCK_FILE.stat().st_mtime > LOCK_STALE: LOCK_FILE.unlink(); continue
            except OSError: continue
        except OSError: return True                     # cannot lock (read-only .runs): mint anyway, as before
        d = _read()
        if d.get("token") and d.get("expires_at", 0) - now > REFRESH: return False
        if i < waits: (sleep or time.sleep)(1)
    return False

def _unlock():
    global _held
    if _held:
        _held = False
        try: LOCK_FILE.unlink()
        except OSError: pass

def token(cfg=None, now=None, post=None, sign=None, sleep=None):
    """The App installation token ('' = use the owner login). Minted once, shared via TOKEN_FILE, refreshed REFRESH s before expiry."""
    app = app_cfg(_cfg() if cfg is None else cfg)
    if not app or os.environ.get("OREN_NO_APP_MINT"): return ""   # #862: in the merge workflow GH_TOKEN already is the App token (actions/create-github-app-token); no key file there
    now = time.time() if now is None else now
    d = _read()
    if d.get("token") and d.get("expires_at", 0) - now > REFRESH: return d["token"]
    if d.get("failed_at") and now - d["failed_at"] < BACKOFF:
        return d["token"] if d.get("token") and d.get("expires_at", 0) - now > 0 else ""   # #2780: a still-valid token is used during the backoff
    app_id, inst, key = app
    import ghcache
    if not _lock(now, sleep, 0 if ghcache.tick_cap() else 10):                          # #912: another process is minting: use its token when it lands
        d = _read()
        return d["token"] if d.get("token") and d.get("expires_at", 0) - now > 0 else ""
    try:
        d = _read()                                    # a process that held the lock before us may have minted already
        if d.get("token") and d.get("expires_at", 0) - now > REFRESH: return d["token"]
        err = None
        tries = 1 if ghcache.tick_cap() else MINT_TRIES   # #1148: inside a watchdog tick one try, no waits (the tick is bounded; the next tick retries)
        for k in range(tries):                         # #912: retried before the owner login / a queued record
            try:
                r = (post or post_token)(f"{API}/app/installations/{inst}/access_tokens", make_jwt(app_id, key, now, sign))
                tok, exp = r["token"], parse_time(r.get("expires_at"))
                _write({"token": tok, "expires_at": exp or int(now) + 3600})
                _log(now, f"app token minted (expires {r.get('expires_at')})" + (f" after {k + 1} tries" if k else ""))
                return tok
            except Exception as e:
                err = e
                if k + 1 < tries: (sleep or testguard.retry_sleep)(MINT_WAIT[min(k, len(MINT_WAIT) - 1)])
        _write({**({k: d[k] for k in ("token", "expires_at")} if d.get("token") and d.get("expires_at", 0) - now > 0 else {}), "failed_at": now})   # #2780: a failed REFRESH keeps the still-valid token (it used to be dropped: "no App token" for BACKOFF s)
        _log(now, f"app token mint failed ({tries} tries), gh uses the owner login for {BACKOFF} s: {type(err).__name__}: {err}")
        return d["token"] if d.get("token") and d.get("expires_at", 0) - now > 0 else ""
    finally: _unlock()

def apply(cmd, env, tok=None, cfg=None):
    """Set GH_TOKEN in env (in place) for a `gh` command; other commands (claude, git, bash) keep the owner login.
    env[OWNER] = '1' -> this gh call runs as the owner (GH_TOKEN removed)."""
    owner = env.pop(OWNER, None)
    if not cmd or os.path.basename(str(cmd[0])).lower() not in ("gh", "gh.exe"): return env
    if owner:
        env.pop("GH_TOKEN", None); env.pop("GITHUB_TOKEN", None); return env
    t = (tok or (lambda: token(cfg)))()   # #2033: cfg = the caller's loaded config (no config.toml re-parse per gh call)
    if t: env["GH_TOKEN"] = t
    return env

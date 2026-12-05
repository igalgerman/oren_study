#!/usr/bin/env python3
"""Owner script (#2091): create the dot's own key DOT_READ_KEY (a Pages secret of oren-game), redeploy, verify, print the key ONCE. Agents never run it.
The dot key is its own secret (not LOG_READ_KEY, not DIAG_KEY, not MCP_TOKEN): header only, read routes only (summary, raw, review, digest, health),
refused on every write route and on /api/mcp, every use audited, no expiry. Revoke it alone with --revoke (rotate = --revoke, then run again).
Retry-safe (#2192): after the secret is set a pending marker (no key) is written in HOME; it is removed only after the key is shown. If the redeploy failed, a plain rerun
(secret exists + marker pending) makes a NEW key, sets it, redeploys, verifies and prints it once. A failed redeploy prints the Cloudflare status and error text (never a key).
  --check   = dry run: only reads the Pages project (secret NAMES), changes NOTHING (no secret, no file, no deploy) and prints what it would do.
  --revoke  = delete the DOT_READ_KEY secret and redeploy: the key stops working (the undo of a normal run).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env.
Run from the repo root: python3 tools/owner_scripts/2091_dot_read_key.py [--check | --revoke]
The key goes only to this terminal: never Slack, never a file, never a log, never the repo."""
import argparse, json, os, re, secrets, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

NAME = "DOT_READ_KEY"
ACC = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "4c3b50ff49c164a76d735099e5d0e932")
PROJECT = "oren-game"
SITE = "https://oren-game.pages.dev"
API = f"https://api.cloudflare.com/client/v4/accounts/{ACC}/pages/projects/{PROJECT}"
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
ENV = Path(os.environ.get("OREN_ENV") or Path(__file__).resolve().parents[2] / ".env")

def token():
    """CLOUDFLARE_API_TOKEN from the environment, else from the repo-root .env, else ''."""
    k = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if k: return k
    try: lines = ENV.read_text(encoding="utf-8").splitlines()
    except OSError: return ""
    for line in lines:
        m = re.match(r"\s*(?:export\s+)?CLOUDFLARE_API_TOKEN\s*=\s*(.*)$", line)
        if m: return m[1].strip().strip("\"'")
    return ""

def http(method, url, headers=None, body=None):
    """-> (status, parsed json or None); status 0 = no answer."""
    req = urllib.request.Request(url, method=method, headers=headers or {}, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=30) as r: raw, st = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e: raw, st = e.read().decode("utf-8", "replace"), e.code
    except Exception: return 0, None
    try: return st, json.loads(raw)
    except ValueError: return st, None

def newkey(): return "dotk_" + secrets.token_urlsafe(36)

def names_of(d):
    try: return set(d["result"]["deployment_configs"]["production"].get("env_vars") or {})
    except Exception: return None

def latest_prod(d):
    """id of the newest successful production deployment of a deployments answer, else ''."""
    try:
        for x in d["result"]:
            if x.get("environment") == "production" and (x.get("latest_stage") or {}).get("status") == "success": return x["id"]
    except Exception: pass
    return ""

def main(check=False, revoke=False, call=None, probe=None, dispatch=None, gen=None, home=None, tok=None, wait=10, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed).
    call(method, path, body) -> (status, json) is the Cloudflare API, probe(method, path, headers) -> status the live site (tests swap both)."""
    tok = token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: http(m, API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = probe or (lambda m, p, h=None: http(m, SITE + p, dict(h or {}, **{"User-Agent": "owner-script-2091"}))[0])
    st, d = cf("GET", "")
    have = names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % PROJECT); return 1
    exists = NAME in have
    pend = marker(home); pending = pend.exists()
    if revoke:
        if not exists: out("%s is not set: already revoked. Nothing changed." % NAME); return 0
        if check: out("CHECK: would delete the secret %s and redeploy (the key stops working). Nothing changed." % NAME); return 0
        out("Backup (secret names): %s" % backup(home, have, out))
        st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: None}}}})
        if st == 200: pend.unlink(missing_ok=True)
        if st != 200: out("Could not delete the secret. Nothing changed."); return 1
        ok = redeploy(dispatch or dispatch_deploy, None, wait, tries, out)
        out("%s deleted%s. The old key is dead once the deployment is live. To make a new one: run this script again." % (NAME, "" if ok else " (REDEPLOY FAILED: see the step above)")); return 0 if ok else 2
    if exists and not pending: out("%s already exists (its value cannot be read back). To replace it: run with --revoke, then again. Nothing changed." % NAME); return 1
    if check:
        out("CHECK: the Pages project is readable and %s is %s. Would: back up the secret names, create a fresh key, set it as a Pages secret, redeploy production, "
            "verify (read 200, write 403, /api/mcp 403) and print the key once. Nothing changed." % (NAME, "set but a PENDING run is marked (an earlier redeploy failed): a plain run makes a new key" if exists else "missing")); return 0
    out("Backup (secret names): %s" % backup(home, have, out))
    key = (gen or newkey)()
    st, d = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: {"type": "secret_text", "value": key}}}}})
    if st != 200: out("Could not set the secret (HTTP %s%s). Nothing changed." % (st, err_text(d))); return 1
    pend.parent.mkdir(parents=True, exist_ok=True); pend.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "note": "secret set, key not yet shown; a plain rerun makes a new key"}), encoding="utf-8")
    if not redeploy(dispatch or dispatch_deploy, lambda: live("GET", "/api/log/raw?n=1", {"Authorization": "Bearer " + key}) == 200, wait, tries, out):
        out("The secret is set but the redeploy did not finish. Undo: python3 tools/owner_scripts/2091_dot_read_key.py --revoke (or deploy by hand, see the step above, then run --check). The key was NOT shown. Or just run this script again: it makes a new key and tries the redeploy again."); return 2
    bad = verify(live, key)
    if bad:
        out("VERIFY FAILED: %s. The key was NOT shown. Undo: python3 tools/owner_scripts/2091_dot_read_key.py --revoke" % bad); return 2
    out("Verified on the live site: read 200, write refused 403, /api/mcp refused 403, key in the URL refused 401.")
    out("-" * 60); out("DOT_READ_KEY (shown ONCE; paste it into the dot tool settings, header Authorization: Bearer <key> or x-dot-key):"); out(key); out("-" * 60)
    pend.unlink(missing_ok=True)
    out("Not in Slack, not in a file, not in the repo. Undo / revoke: python3 tools/owner_scripts/2091_dot_read_key.py --revoke")
    return 0

def marker(home): return Path(home or HOME) / "pending" / "2091_dot_read_key.pending"

def err_text(d):
    """', <first API error message>' (never a secret; cut to 200 chars) or ''."""
    try: m = d["errors"][0]["message"]
    except Exception: return ""
    return ", " + re.sub(r"\s+", " ", str(m))[:200]

def backup(home, have, out):
    """Secret NAMES before the change (values cannot be read back), outside the repo. -> the path."""
    bk = Path(home or HOME) / "backups" / "2091_dot_read_key" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have), "note": "secret values cannot be read back"}), encoding="utf-8")
    return bk

MANUAL = "GitHub > Actions > the deploy workflow > Run workflow on main"

def gh_token():
    """GitHub token for the workflow dispatch: GH_TOKEN / GITHUB_TOKEN, else `gh auth token`, else ''."""
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k, "").strip(): return os.environ[k].strip()
    try: r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, encoding="utf-8", timeout=20)
    except Exception: return ""
    return r.stdout.strip() if r.returncode == 0 else ""

def dispatch_deploy():
    """Start the repo deploy workflow on main (workflow_dispatch). -> (status, json); status 0 = no token / no answer."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import projects
    t = gh_token()
    if not t: return 0, None
    return http("POST", "https://api.github.com/repos/%s/actions/workflows/deploy.yml/dispatches" % projects.repo_for("game"),
                {"Authorization": "Bearer " + t, "Accept": "application/vnd.github+json", "User-Agent": "owner-script-2091"}, {"ref": "main"})

def redeploy(dispatch, ready, wait, tries, out):
    """A secret is live only after a new deployment. The Pages API retry / new deployment are refused for a Direct Upload project (#2230), so ONLY the
    deploy workflow is dispatched; if that cannot be done, ONE exact manual step is printed. ready() -> True when live (None = do not wait). -> bool."""
    st, d = dispatch()
    if st != 204:
        why = "no GitHub token: set GH_TOKEN or run gh auth login" if st == 0 else "HTTP %s%s" % (st, err_text({"errors": [{"message": (d or {}).get("message", "")}]}))
        out("Could not start the deploy workflow (%s). Do ONE step by hand: %s. Then run this script again." % (why, MANUAL)); return False
    if ready is None: out("Deploy workflow started (about 3 minutes)."); return True
    out("Deploy workflow started; waiting for the new deployment to go live.")
    for _ in range(tries):
        if ready(): return True
        time.sleep(wait)
    out("The deploy did not go live in time. Check %s." % MANUAL); return False

def verify(live, key):
    """Live proof, key sent only in headers. -> '' when all four checks hold, else a short reason (never the key)."""
    B = {"Authorization": "Bearer " + key}
    if live("GET", "/api/log/raw?n=1", B) != 200: return "a read with the key is not 200"
    if live("PUT", "/api/log/health", B) != 403: return "a write with the key is not refused (403)"
    if live("GET", "/api/mcp", B) != 403: return "/api/mcp with the key is not refused (403)"
    if live("GET", "/api/log/raw?n=1&key=" + key) != 401: return "the key in the URL is not refused (401)"
    return ""

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="delete the DOT_READ_KEY secret and redeploy")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))

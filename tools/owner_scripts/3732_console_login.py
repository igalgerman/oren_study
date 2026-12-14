#!/usr/bin/env python3
"""Owner script (#3732): set up "Sign in with Google" for the console (your account only). Agents never run it: the support email is shown on Google's consent screen, so it touches privacy.
It: makes a free Firebase project (generic name "Console", no billing), writes firebase.json in a temporary folder OUTSIDE the repo (the support email is read at run time from OREN_OWNER_EMAIL or
<private home>/owner_email, never committed; redirect = <console address>/api/console/auth/callback), runs `firebase deploy --only auth`, reads the Google client id and secret from Identity Toolkit,
sets GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and OWNER_EMAIL as Pages secrets of the console site (never printed), starts the console deploy, and then checks with NO login: the sign-in start URL
redirects to Google and Google does not answer redirect_uri_mismatch. What is already set is read first and not done again. Needs the console on its own site (3730), the firebase CLI
(npm i -g firebase-tools) and CLOUDFLARE_API_TOKEN. At most one login click: `firebase login` is run once, only when the CLI is not logged in.
If a step fails it stops and names the next fallback (plan: console-v2-login.md in the reports folder); a client made by hand needs your OK first.
  --check = dry run: only READS (CLI version and login, the Pages project); changes NOTHING and prints what it would do.
  --undo  = remove the three secrets from the console site (login is off again). The Firebase project is left (deleting it is irreversible: do it in the Firebase console if you want).
  any other flag stops with exit code 2 BEFORE any change.
Run from the repo root: python3 tools/owner_scripts/3732_console_login.py [--check | --undo]"""
import argparse, importlib.util, json, os, re, secrets, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner2091", HERE / "2091_dot_read_key.py")
K = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(K)     # the same Cloudflare helpers (token, http, redeploy)

NAME = "sw-factory"                      # the console's own Pages project (3730)
ME = "tools/owner_scripts/3732_console_login.py"
ACC = K.ACC
CF = f"https://api.cloudflare.com/client/v4/accounts/{ACC}"
CONF = Path(os.environ.get("OREN_CONSOLE_JSON") or "~/.oren/console.json").expanduser()
SECRETS = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OWNER_EMAIL")
BAD_MARKS = ("redirect_uri_mismatch", "invalid_client", "deleted_client", "access_blocked")     # what Google's page says when the client or its redirect list is wrong
FALLBACK = {   # step -> the next fallback (plan: console-v2-login.md, reports folder)
    "project": "make the project with the gcloud CLI instead (gcloud projects create), then run this script again",
    "deploy": "set the Google sign-in provider through the Identity Toolkit Admin API directly (defaultSupportedIdpConfigs) instead of firebase deploy",
    "client": "an OAuth client through the Google Cloud API; a client made by hand in the Google Cloud console only with your OK",
    "check": "fix the client's redirect list and deploy auth again; if Google still refuses, the by-hand client, only with your OK",
}

def stop(out, step, why, rc):
    out("%s. Next fallback (%s): %s. A client made by hand needs your OK first: nothing was asked of you." % (why, step, FALLBACK[step])); return rc

def firebase(args, cwd=None, interactive=False, timeout=180):
    """-> (returncode, text). Every call has a timeout. interactive = the CLI talks to the owner (a browser window opens once, for the login)."""
    exe = shutil.which("firebase") or shutil.which("firebase.cmd")
    if not exe: return 127, "firebase not found"
    try: r = subprocess.run([exe] + list(args), cwd=cwd, capture_output=not interactive, text=True, encoding="utf-8", errors="replace", timeout=600 if interactive else timeout)
    except subprocess.TimeoutExpired: return 124, "timeout"
    except OSError as e: return 127, str(e)[:100]
    return r.returncode, ("" if interactive else (r.stdout or "") + (r.stderr or ""))

def access_token():
    """A Google access token for Identity Toolkit: GOOGLE_ACCESS_TOKEN, else gcloud, else the firebase CLI's own fresh login (read from its config, never printed)."""
    t = os.environ.get("GOOGLE_ACCESS_TOKEN", "").strip()
    if t: return t
    g = shutil.which("gcloud")
    if g:
        try:
            r = subprocess.run([g, "auth", "print-access-token"], capture_output=True, text=True, encoding="utf-8", timeout=30)
            if r.returncode == 0 and r.stdout.strip(): return r.stdout.strip()
        except Exception: pass
    try:
        d = json.loads(Path("~/.config/configstore/firebase-tools.json").expanduser().read_text(encoding="utf-8")).get("tokens") or {}
        if d.get("access_token") and int(d.get("expires_at") or 0) > time.time() * 1000 + 60000: return d["access_token"]
    except (OSError, ValueError): pass
    return ""

def identity_toolkit(pid):
    """-> (status, json) of the Google sign-in provider of the project (clientId, clientSecret). 0 = no token / no answer."""
    t = access_token()
    if not t: return 0, None
    return K.http("GET", f"https://identitytoolkit.googleapis.com/admin/v2/projects/{pid}/defaultSupportedIdpConfigs/google.com", {"Authorization": "Bearer " + t, "x-goog-user-project": pid})

def probe_start(url):
    """-> (status, Location) of GET url WITHOUT following the redirect; (0, '') = no answer. Nothing but the plain address is sent."""
    class No(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    try:
        with urllib.request.build_opener(No).open(urllib.request.Request(url, headers={"User-Agent": "owner-script-3732"}), timeout=20) as r: return r.status, r.headers.get("location", "")
    except urllib.error.HTTPError as e: return e.code, e.headers.get("location", "")
    except Exception: return 0, ""

def google_page(url):
    """-> (status, text) of Google's sign-in page for that address (no login, no cookie): an error page names the problem."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r: return r.status, r.read(60000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e: return e.code, e.read(60000).decode("utf-8", "replace")
    except Exception: return 0, ""

def load_conf(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def owner_email(email, home):
    """The support email: argument, else OREN_OWNER_EMAIL, else <private home>/owner_email. Never committed, never printed."""
    e = (email or os.environ.get("OREN_OWNER_EMAIL") or "").strip()
    if not e:
        try: e = (Path(home or K.HOME) / "owner_email").read_text(encoding="utf-8").strip()
        except OSError: e = ""
    return e if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e) else ""

def state_path(home): return Path(home or K.HOME) / "state" / "3732_console_login.json"
def load_state(home):
    try: return json.loads(state_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def save_state(home, st):
    p = state_path(home); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")

def backup(home, have, note):
    """Secret NAMES before the change (values cannot be read back; never the email or a client secret), outside the repo. -> the path."""
    bk = Path(home or K.HOME) / "backups" / "3732_console_login" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have), "note": note}), encoding="utf-8")
    return bk

def scrub(text, *hide):
    for h in hide:
        if h: text = text.replace(h, "***")
    return " ".join(text.split())[-200:]

def main(check=False, undo=False, call=None, cli=None, idp=None, probe=None, google=None, dispatch=None, home=None, tok=None, conf=None, email=None, wait=10, tries=60, out=print, tmp_base=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what was done and the next fallback are printed).
    call(method, path, body) -> (status, json) is the Cloudflare API (path after /accounts/<id>); cli(args, cwd, interactive, timeout) -> (rc, text) the firebase CLI; idp(project id) -> (status, json) Identity Toolkit;
    probe(url) -> (status, Location) no redirect followed; google(url) -> (status, text)."""
    cli, idp, probe, google = cli or firebase, idp or identity_toolkit, probe or probe_start, google or google_page
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: K.http(m, CF + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    # 1. read what is there (nothing is changed before the end of this block)
    st, pj = cf("GET", f"/pages/projects/{NAME}")
    if st != 200: out("Cannot read the console's Pages project %s (HTTP %s): the console is not on its own site yet (script 3730) or the token has no access. Nothing changed." % (NAME, st)); return 1
    have = set((((pj or {}).get("result") or {}).get("deployment_configs") or {}).get("production", {}).get("env_vars") or {})
    if undo:
        if check: out("CHECK: would remove %s from the console site (login is off again). Nothing changed." % ", ".join(sorted(have & set(SECRETS)) or ["(none are set)"])); return 0
        if not have & set(SECRETS): out("Already off: none of the three login secrets is set. Nothing changed."); return 0
        bk = backup(home, have, "before --undo"); out("Backup (secret names only): %s" % bk)
        st, d = cf("PATCH", f"/pages/projects/{NAME}", {"deployment_configs": {"production": {"env_vars": {n: None for n in SECRETS}}}})
        if st != 200: out("Could not remove the secrets (HTTP %s%s). Nothing else was changed." % (st, K.err_text(d))); return 1
        out("The three login secrets are removed; login is off after the next console deploy. The Firebase project is left in place. Run the script again to switch login on."); return 0
    c = load_conf(conf or CONF)
    if not c or not c.get("url") or not c.get("old_url") or c["old_url"].rstrip("/") == c["url"].rstrip("/"):
        out("console.json does not point to the console's own site yet (run tools/owner_scripts/3730_console_project.py first, script 3730). Nothing changed."); return 1
    url = c["url"].rstrip("/"); start = url + "/api/console/auth/start"; redirect = url + "/api/console/auth/callback"
    addr = owner_email(email, home)
    if not addr: out("No support email: set OREN_OWNER_EMAIL or put it in <private home>/owner_email (it is shown on Google's consent screen, never committed). Nothing changed."); return 1
    def live(): s, loc = probe(start); return s == 302 and loc.startswith("https://accounts.google.com/")
    def google_ok():
        s, loc = probe(start); gs, body = google(loc)
        bad = [m for m in BAD_MARKS if m in body]
        return (not bad and gs in (200, 302)), ("Google says " + ", ".join(bad)) if bad else "Google did not answer (HTTP %s)" % gs
    if set(SECRETS) <= have and live():
        ok, why = google_ok()
        out("Already done: the three secrets are set and the sign-in start redirects to Google%s. Nothing changed." % ("" if ok else " (but " + why + ": see the fallback below)"))
        return 0 if ok else stop(out, "check", why, 2)
    code, ver = cli(["--version"], None, False, 30)
    if code != 0: out("The firebase CLI is not installed (npm i -g firebase-tools). Nothing changed."); return 1
    lc, lt = cli(["login:list"], None, False, 60)
    logged = lc == 0 and "@" in lt
    if check:
        s0 = load_state(home)
        out("CHECK: the Pages project is there; secrets already set: %s; firebase login: %s; project: %s." % (", ".join(sorted(have & set(SECRETS))) or "none", "yes" if logged else "NO (one login window would open, one click)", s0.get("project_id") or "to be made (generic name, no billing)"))
        out("CHECK: would write firebase.json in a temporary folder outside the repo (support email read at run time, redirect %s), deploy auth, read the client from Identity Toolkit, "
            "set the three Pages secrets (never printed), start the console deploy and check with no login that the start URL redirects to Google. Nothing changed." % redirect); return 0
    # 2. the change
    bk = backup(home, have, "before the Google login setup"); out("Backup (secret names only): %s" % bk)
    if not logged:
        out("One login window opens (firebase login): click your Google account once.")
        if cli(["login"], None, True, 600)[0] != 0: out("The login did not finish. Nothing was changed except the backup."); return 1
    s = load_state(home); pid = s.get("project_id")
    if not pid:
        pid = "sw-console-" + secrets.token_hex(3)
        rc, text = cli(["projects:create", pid, "--display-name", "Console"], None, False, 240)
        if rc != 0: return stop(out, "project", "Could not make the Firebase project (%s)" % scrub(text, addr), 1)
        save_state(home, {"project_id": pid, "at": time.strftime("%Y-%m-%d %H:%M")}); out("Firebase project made: %s (free plan, no billing)." % pid)
    else: out("Reusing the Firebase project %s from the earlier run." % pid)
    base = Path(tmp_base) if tmp_base else None
    if base: base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="oren3732-", dir=str(base) if base else None))
    try:
        try: os.chmod(tmp, 0o700)
        except OSError: pass
        (tmp / "firebase.json").write_text(json.dumps({"auth": {"providers": {"googleSignIn": {"oAuthBrandDisplayName": "Console", "supportEmail": addr, "authorizedRedirectUris": [redirect]}}}}, indent=1), encoding="utf-8")
        rc, text = cli(["deploy", "--only", "auth", "--project", pid, "--non-interactive"], str(tmp), False, 300)
    finally: shutil.rmtree(tmp, ignore_errors=True)       # the support email lives only inside this folder, and only for this call
    if rc != 0: return stop(out, "deploy", "firebase deploy --only auth failed (%s). The project %s is kept; a second run reuses it" % (scrub(text, addr), pid), 2)
    ist, d = idp(pid)
    cid, csec = ((d or {}).get("clientId"), (d or {}).get("clientSecret")) if ist == 200 else (None, None)
    if not cid or not csec: return stop(out, "client", "Identity Toolkit gave no Google client for %s (HTTP %s)" % (pid, ist), 2)
    st, d = cf("PATCH", f"/pages/projects/{NAME}", {"deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text", "value": v} for n, v in zip(SECRETS, (cid, csec, addr))}}}}); cid = csec = None
    if st != 200: out("Could not set the three secrets on the console site (HTTP %s%s). The Firebase client exists; run again." % (st, K.err_text(d))); return 2
    out("The three login secrets are set on the console site (not shown).")
    if not K.redeploy(dispatch or dispatch_console_deploy, live, wait, tries, out):
        out("The console site does not redirect to Google yet. Run the script again (it reuses everything made)."); return 2
    ok, why = google_ok()
    if not ok: return stop(out, "check", "The sign-in start redirects to Google but %s" % why, 2)
    out("Checked with no login: %s redirects to Google and Google accepts it (no redirect_uri_mismatch)." % start)
    out("מה נשאר לעשות אצלך: בטלפון לפתוח את הקונסולה וללחוץ פעם אחת על \"כניסה עם Google\", ולענות על כרטיס אחד. הכרטיס ברשימת המשימות נסגר לבד.")
    out("Done. Undo: " + _py.cmd(ME + " --undo") + " (removes the three secrets: login is off again).")
    return 0

def dispatch_console_deploy():
    """Start .github/workflows/console-deploy.yml on main (the one GitHub write; body is only the ref, #2230). -> (status, json)."""
    sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
    import _deploy_dispatch
    return _deploy_dispatch.dispatch_deploy(K.http, workflow="console-deploy.yml", project="infra")

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="remove the three login secrets from the console site")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

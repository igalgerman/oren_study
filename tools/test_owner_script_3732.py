"""#3732: owner script that sets up "Sign in with Google" for the console: a free Firebase project (generic name, no billing), firebase.json in a temp folder OUTSIDE the repo,
`firebase deploy --only auth`, the client id + secret read from Identity Toolkit, the three Pages secrets, a redeploy, and the no-login check (the start URL redirects to Google, Google does not
answer redirect_uri_mismatch). Fake Cloudflare, fake firebase CLI, fake Identity Toolkit, fake Google, temp console.json. No network.
Run: python3 tools/test_owner_script_3732.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
for _k in ("OREN_OWNER_EMAIL", "GOOGLE_ACCESS_TOKEN"): os.environ.pop(_k, None)
SCRIPT = ROOT / "tools" / "owner_scripts" / "3732_console_login.py"
spec = importlib.util.spec_from_file_location("owner3732", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

URL = "https://sw-factory.pages.dev"; EMAIL = "owner.private@gmail.example"; CID = "123-abc.apps.googleusercontent.com"; CSEC = "GOCSPX-super-secret-xyz"
CONF = {"url": URL, "old_url": "https://oren-game.pages.dev", "read_key": "RK"}
GOOGLE_LOC = "https://accounts.google.com/o/oauth2/v2/auth?client_id=" + CID + "&redirect_uri=" + URL + "/api/console/auth/callback"

class Cf:
    """fake Cloudflare Pages: the secret NAMES the project holds, and every PATCH"""
    def __init__(self, have=()): self.have, self.log, self.patches = set(have), [], []
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if path == "/pages/projects/sw-factory" and method == "GET":
            return 200, {"result": {"subdomain": "sw-factory.pages.dev", "deployment_configs": {"production": {"env_vars": {k: {"type": "secret_text"} for k in self.have}}}}}
        if path == "/pages/projects/sw-factory" and method == "PATCH":
            self.patches.append(body); ev = body["deployment_configs"]["production"]["env_vars"]
            for k, v in ev.items(): (self.have.discard(k) if v is None else self.have.add(k))
            return 200, {}
        raise AssertionError((method, path))

class Cli:
    """fake firebase CLI: records every call; options let one step fail"""
    def __init__(self, present=True, logged=True, create=0, deploy=0, tmp_seen=None):
        self.present, self.logged, self.create, self.deploy, self.calls, self.cfg, self.cwds = present, logged, create, deploy, [], None, []
    def __call__(self, args, cwd=None, interactive=False, timeout=60):
        self.calls.append((tuple(args), interactive)); self.cwds.append(cwd)
        if args[0] == "--version": return (0, "13.0.0") if self.present else (127, "not found")
        if args[0] == "login:list": return (0, "Logged in as someone@example.invalid") if self.logged else (0, "No authorized accounts")
        if args[0] == "login": self.logged = True; return 0, "ok"
        if args[0] == "projects:create": return self.create, "created" if not self.create else "error"
        if args[0] == "deploy":
            self.cfg = json.loads((Path(cwd) / "firebase.json").read_text(encoding="utf-8")) if cwd and (Path(cwd) / "firebase.json").is_file() else None
            return self.deploy, "deployed" if not self.deploy else "error"
        raise AssertionError(args)

def run(cf=None, cli=None, conf=CONF, idp=None, probe=None, google=None, **kw):
    t = Path(tempfile.mkdtemp(prefix="t3732-")); cp = t / "console.json"
    if conf is not None: cp.write_text(json.dumps(conf), encoding="utf-8")
    cf = cf or Cf(); cli = cli or Cli(); lines, disp, gcalls = [], [], []
    idp = idp or (lambda pid: (200, {"clientId": CID, "clientSecret": CSEC}))
    live = {"n": 0}
    def default_probe(u):          # before the redeploy: no redirect yet; after: Google
        return (302, GOOGLE_LOC) if disp else (503, "")
    rc = m.main(call=cf, cli=cli, idp=idp, probe=probe or default_probe, google=google or (lambda u: gcalls.append(u) or (200, "<html>Sign in with Google</html>")),
                dispatch=lambda: disp.append(1) or (204, None), home=t / "h", tok="fake", conf=cp, email=kw.pop("email", EMAIL), wait=0, tries=1, out=lines.append, tmp_base=t / "tmp", **kw)
    return rc, "\n".join(lines), dict(t=t, cf=cf, cli=cli, disp=disp, gcalls=gcalls, conf=cp)

# ---- --check: only reads (the CLI's --version and login:list, Cloudflare GET); nothing is made, written, set or deployed
rc, o, c = run(check=True)
assert rc == 0 and "Nothing changed" in o and [x[0] for x in c["cf"].log] == ["GET"] and not c["cf"].patches and not c["disp"], (o, c["cf"].log)
assert [a[0] for a, _ in c["cli"].calls] == ["--version", "login:list"], c["cli"].calls
assert not (c["t"] / "h").exists() and not (c["t"] / "tmp").exists(), "no backup, no state, no temp folder in a dry run"
assert EMAIL not in o and CSEC not in o

# ---- the real run
rc, o, c = run()
assert rc == 0, o
cli = c["cli"]; calls = [a for a, _ in cli.calls]
create = [a for a in calls if a[0] == "projects:create"]; assert len(create) == 1, calls
pid = create[0][1]; assert pid.startswith("sw-console-") and len(pid) <= 30 and "--display-name" in create[0] and create[0][create[0].index("--display-name") + 1] == "Console", create
assert not any("billing" in " ".join(a) for a in calls), "no billing, ever"
dep = [a for a in calls if a[0] == "deploy"]; assert dep and "--only" in dep[0] and dep[0][dep[0].index("--only") + 1] == "auth" and pid in dep[0], dep
gs = cli.cfg["auth"]["providers"]["googleSignIn"]
assert gs["supportEmail"] == EMAIL and gs["authorizedRedirectUris"] == [URL + "/api/console/auth/callback"] and gs["oAuthBrandDisplayName"], cli.cfg
dcwd = [w for (a, _), w in zip(cli.calls, cli.cwds) if a[0] == "deploy"][0]
assert dcwd and ROOT not in Path(dcwd).resolve().parents and Path(dcwd).resolve() != ROOT, "firebase.json is written OUTSIDE the repo"
assert not Path(dcwd).exists(), "and the temp folder (with the support email) is deleted again"
assert not (ROOT / "firebase.json").exists() and not (ROOT / ".firebaserc").exists()
env = c["cf"].patches[-1]["deployment_configs"]["production"]["env_vars"]
assert env == {"GOOGLE_CLIENT_ID": {"type": "secret_text", "value": CID}, "GOOGLE_CLIENT_SECRET": {"type": "secret_text", "value": CSEC}, "OWNER_EMAIL": {"type": "secret_text", "value": EMAIL}}, "the three Pages secrets, as secrets"
assert c["disp"] == [1], "a secret is live only after a new deployment: the console deploy is started once"
for secret in (CSEC, EMAIL, CID): assert secret not in o, "never printed: " + secret[:6]
assert c["gcalls"] == [GOOGLE_LOC], "the no-login check opened Google's page for the redirect the site gave"
assert "Undo" in o and "--undo" in o
assert "ללחוץ" in o and "Google" in o, "the last Hebrew line: one click on the phone"
st = json.loads((c["t"] / "h" / "state" / "3732_console_login.json").read_text(encoding="utf-8")); assert st["project_id"] == pid and CSEC not in json.dumps(st) and EMAIL not in json.dumps(st)
bk = list((c["t"] / "h" / "backups" / "3732_console_login").glob("*.json")); assert len(bk) == 1 and CSEC not in bk[0].read_text() and EMAIL not in bk[0].read_text()

# ---- already set up (secrets present and the start URL redirects to Google): nothing is asked, nothing changed
cf = Cf(have={"GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OWNER_EMAIL"})
rc, o, c = run(cf=cf, probe=lambda u: (302, GOOGLE_LOC))
assert rc == 0 and "Already done" in o and not cf.patches and not c["disp"] and not [a for a, _ in c["cli"].calls if a[0] in ("projects:create", "deploy", "login")], (o, c["cli"].calls)

# ---- the support email must be known at run time; no address = stop, nothing changed
rc, o, c = run(email=""); assert rc == 1 and "Nothing changed" in o and not c["cf"].patches and not [a for a, _ in c["cli"].calls if a[0] in ("projects:create", "deploy")], o
# ---- the console is not on its own site yet
rc, o, c = run(conf={"url": "https://oren-game.pages.dev", "read_key": "RK"}); assert rc == 1 and "3730" in o and "Nothing changed" in o and not c["cf"].patches, o
# ---- no CLI
rc, o, c = run(cli=Cli(present=False)); assert rc == 1 and "firebase" in o.lower() and "Nothing changed" in o and not c["cf"].patches, o
# ---- not logged in: ONE login (a window, one click), then the run goes on
cli = Cli(logged=False); rc, o, c = run(cli=cli); logins = [(a, i) for a, i in cli.calls if a[0] == "login"]
assert rc == 0 and logins == [(("login",), True)], (rc, logins, o)
# ---- the project cannot be made: stop at once, name the next fallback, set nothing, no hand-made client without his OK
rc, o, c = run(cli=Cli(create=1)); assert rc == 1 and "fallback" in o.lower() and "OK" in o and not c["cf"].patches and not c["disp"], o
# ---- deploy of auth fails: stop with the next fallback; the project id is kept so the next run reuses it (no second project)
cli = Cli(deploy=1); rc, o, c = run(cli=cli)
assert rc == 2 and "fallback" in o.lower() and not c["cf"].patches and (c["t"] / "h" / "state" / "3732_console_login.json").is_file(), o
home = c["t"] / "h"; cli2 = Cli(); st_before = json.loads((home / "state" / "3732_console_login.json").read_text())["project_id"]
lines, disp = [], []; cf2 = Cf()
rc = m.main(call=cf2, cli=cli2, idp=lambda p: (200, {"clientId": CID, "clientSecret": CSEC}), probe=lambda u: (302, GOOGLE_LOC) if disp else (503, ""), google=lambda u: (200, "ok"), dispatch=lambda: disp.append(1) or (204, None),
            home=home, tok="fake", conf=c["conf"], email=EMAIL, wait=0, tries=1, out=lines.append, tmp_base=c["t"] / "tmp")
assert rc == 0 and not [a for a, _ in cli2.calls if a[0] == "projects:create"] and [a for a, _ in cli2.calls if a[0] == "deploy"][0][-1] != "" and st_before in " ".join([a for a, _ in cli2.calls if a[0] == "deploy"][0]), "the second run reuses the project"
# ---- Identity Toolkit has no client: stop, nothing set
rc, o, c = run(idp=lambda p: (200, {})); assert rc == 2 and "fallback" in o.lower() and not c["cf"].patches, o
rc, o, c = run(idp=lambda p: (403, {})); assert rc == 2 and not c["cf"].patches, o
# ---- Google answers redirect_uri_mismatch (or invalid_client): not done, say so, name the next fallback
for bad in ("Error 400: redirect_uri_mismatch", "Error 401: invalid_client"):
    rc, o, c = run(google=lambda u, b=bad: (400, "<html>" + b + "</html>")); assert rc == 2 and bad.split(": ")[1] in o and "fallback" in o.lower(), o
# ---- the start URL does not redirect to Google after the deploy: not done
rc, o, c = run(probe=lambda u: (503, "")); assert rc == 2 and c["disp"] == [1], o

# ---- --undo: the three secrets go (null), a backup is made first; the Firebase project is left
cf = Cf(have={"GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OWNER_EMAIL", "CONSOLE_READ_KEY"})
rc, o, c = run(cf=cf, undo=True, check=True); assert rc == 0 and "Nothing changed" in o and not cf.patches
rc, o, c = run(cf=cf, undo=True)
assert rc == 0 and cf.patches[-1]["deployment_configs"]["production"]["env_vars"] == {"GOOGLE_CLIENT_ID": None, "GOOGLE_CLIENT_SECRET": None, "OWNER_EMAIL": None} and cf.have == {"CONSOLE_READ_KEY"}, o
assert list((c["t"] / "h" / "backups" / "3732_console_login").glob("*.json")), "a backup before the change"

# ---- flags: any other flag stops with exit 2 BEFORE any change
for bad in (["--bogus"], ["--check", "--nope"]):
    r = subprocess.run([sys.executable, str(SCRIPT)] + bad, capture_output=True, text=True, timeout=30); assert r.returncode == 2, (bad, r.returncode, r.stderr)

# ---- the registry: registered, owner-only for privacy (the support email is on Google's consent screen), needs the console's own site first
import sys as _sys; _sys.path.insert(0, str(ROOT / "tools" / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = {e["id"]: e for e in _load_registry(ROOT / "tools" / "owner_scripts" / "registry")}
e = reg["3732"]; assert e["file"] == "3732_console_login.py" and e["kind"] == "owner-only" and e["reason"] == "privacy" and e.get("needs") == "3730" and e["status"] in ("pending", "done", "blocked", "retired"), e
print("ok: test_owner_script_3732")

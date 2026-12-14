#!/usr/bin/env python3
"""Owner script (#3445, fixed #3969): give Roy a working read-only key on the console's OWN site (Pages project sw-factory, sw-factory.pages.dev): a NEW FACTORY_READ_KEY, console deploy, live proof, the key printed ONCE. Agents never run it.
The key opens ONE door: GET /api/console/factory (workers, queue, the last 48 h of journal events, owner-question metadata, to-do status, health, review route). It cannot write, answer,
approve, merge or send a command, it opens no other read route, and it shows no personal or game data (docs/agents/factory-read-api.md). Header x-console-key only.
The site already holds a FACTORY_READ_KEY that the 3730 script made and never showed: a run REPLACES it, deploys with console-deploy.yml (never the game deploy) and writes the same new value into
factory_key of your local console.json (no other field changes). It then removes the unused FACTORY_READ_KEY that the run of 13 Dec left on the game's Pages project (never shown, so nobody has it).
Once a key was shown, a plain run keeps that key (rotate = --revoke, then run again) and only retries the removal of the 13 Dec secret while it is still there. A run that stopped before the key was shown: just run again, it makes a new key.
  --check   = dry run: only reads the two Pages projects (secret NAMES), changes NOTHING (no secret, no file, no deploy) and prints what it would do.
  --revoke  = delete the FACTORY_READ_KEY secret of the console site and deploy it again: the key stops working (the undo of a normal run).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env, and a GitHub login (gh auth login) to start the deploy.
Run from the repo root: python3 tools/owner_scripts/3445_factory_read_key.py [--check | --revoke]
The key goes only to this terminal and console.json on this PC: never Slack, never a log, never the repo."""
import argparse, importlib.util, json, os, re, secrets, shutil, sys, time, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner3730", HERE / "3730_console_project.py")
C = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(C)     # console.json read / write, as the script that made the site does

NAME = "FACTORY_READ_KEY"
ACC = C.ACC
CF = f"https://api.cloudflare.com/client/v4/accounts/{ACC}"
PROJECT = C.NAME                       # the console's own Pages project
HOST = PROJECT + ".pages.dev"
SITE = "https://" + HOST
GAME_PROJECT = "oren-game"             # only to remove the unused secret of 13 Dec
ME = "tools/owner_scripts/3445_factory_read_key.py"
NO_ANSWER_KEY = "answer key not set on server"     # #3589: the console's 503 when a site has no answer secret: a refusal before the request is read
PROBE_BODY = {}                        # the write checks send no repo, key, answer or command: the server could never apply it, whatever the key opens
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()
ENV = Path(os.environ.get("OREN_ENV") or HERE.parents[1] / ".env")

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

def newkey(): return "fk_" + secrets.token_urlsafe(36)

def names_of(d):
    try: return set(d["result"]["deployment_configs"]["production"].get("env_vars") or {})
    except Exception: return None

def short(text, key=""):
    """One line of server text, cut, with the key and anything that looks like a key masked."""
    s = " ".join(str(text).split())
    if key: s = s.replace(key, "***")
    return re.sub(r"[A-Za-z0-9_\-]{24,}", "***", s)[:80]

def got(route, answer, key, want):
    """The line of a failed check: the route, the HTTP status, the server's short `error` text. Never a key, a header or a body."""
    st, d = answer
    e = d.get("error") if isinstance(d, dict) else None
    return "%s answered HTTP %s%s%s, expected %s" % (route, st, "" if st else " (no answer)", ' "%s"' % short(e, key) if isinstance(e, str) else "", want)

def err_text(d):
    """', <first API error message>' (never a secret; cut) or ''."""
    try: m = d["errors"][0]["message"]
    except Exception: return ""
    return ", " + short(m)

def marker(home): return Path(home or HOME) / "pending" / "3445_factory_read_key.pending"
def shown(home): return Path(home or HOME) / "factory_key_shown"     # the done check of the owner to-do (factory-key-shown)

def backup(home, have, game, conf, out):
    """Secret NAMES of both projects and console.json before the change (secret values cannot be read back), outside the repo."""
    bk = Path(home or HOME) / "backups" / "3445_factory_read_key" / time.strftime("%Y%m%d-%H%M%S")
    bk.mkdir(parents=True, exist_ok=True)
    if conf.is_file(): shutil.copy2(conf, bk / "console.json")
    (bk / "names.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": {PROJECT: sorted(have), GAME_PROJECT: None if game is None else sorted(game)},
                                              "note": "secret values cannot be read back"}), encoding="utf-8")
    out("Backup (secret names and console.json): %s" % bk)

def keep_conf(conf, value, out):
    """factory_key of console.json = the secret of the site (None = no key); every other field stays as it is."""
    c = C.load_conf(conf)
    if not isinstance(c, dict): out("No console.json at %s: nothing to update there." % conf); return
    if value is None: c.pop("factory_key", None)
    else: c["factory_key"] = value
    try: C.save_conf(conf, c)
    except OSError as e: out("Could not write factory_key into console.json (%s): the site has the new value, the file has the old one." % type(e).__name__); return
    out("console.json: factory_key %s (no other field changed)." % ("removed" if value is None else "updated"))

MANUAL = "GitHub > Actions > console-deploy > Run workflow on main"

def dispatch_console_deploy():
    """Start .github/workflows/console-deploy.yml on main (see _deploy_dispatch.py: the body is only the ref, #2230). -> (status, json)."""
    import _deploy_dispatch
    return _deploy_dispatch.dispatch_deploy(http, workflow="console-deploy.yml", project="infra")

def redeploy(dispatch, ready, wait, tries, out):
    """A secret is live only after a new deployment, and only the deploy workflow can make one (#2230); if it cannot be started, ONE exact manual step is printed.
    ready() -> True when live (None = do not wait). -> bool."""
    st, d = dispatch()
    if st != 204:
        why = "no GitHub token: set GH_TOKEN or run gh auth login" if st == 0 else "HTTP %s%s" % (st, err_text({"errors": [{"message": (d or {}).get("message", "")}]}))
        out("Could not start the console deploy (%s). Do ONE step by hand: %s. Then run this script again." % (why, MANUAL)); return False
    if ready is None: out("Console deploy started (about 2 minutes)."); return True
    out("Console deploy started; waiting for the new deployment to go live.")
    every = max(1, int(60 / wait)) if wait and wait > 0 else 0       # #2240-wait: one progress line a minute, so a long wait does not look stuck
    for i in range(tries):
        if ready(): return True
        if every and i and i % every == 0: out("still waiting (%d of %d)" % (i, tries))
        time.sleep(wait)
    out("The new key did not work on the site in time. Check %s." % MANUAL); return False

def drop_leftover(cf, left, out):
    """Remove the unused secret of 13 Dec from the game's project. -> True when removed; else says how to try again."""
    st, d = cf("PATCH", "/pages/projects/" + GAME_PROJECT, {"deployment_configs": {"production": {"env_vars": {NAME: None}}}})
    if st == 200: out("%s is removed (it stops working at the next game deploy). Undo: none, a secret cannot be read back, and none is needed: that key was never shown or saved." % left); return True
    out("%s was NOT removed (HTTP %s%s). Try again: %s (after the key was shown it only retries this; Roy's key stays). Or remove it by hand: Cloudflare > Workers & Pages > %s > Settings > Variables and Secrets."
        % (left, st, err_text(d), _py.cmd("%s/%s" % (_py.main_checkout(), ME)), GAME_PROJECT)); return False

def verify(live, key):
    """Live proof, key sent only in headers. -> '' when every check holds, else the line of the first failed one (never the key)."""
    B = {"x-console-key": key}
    st, d = live("GET", "/api/console/factory", B)
    if st != 200: return got("GET /api/console/factory", (st, d), key, "200")
    state = d.get("state") if isinstance(d, dict) else None
    if state != "ok": return "GET /api/console/factory answered HTTP 200 but its state is \"%s\", expected \"ok\": the data on this site is not current (is the factory PC on and pushing to it?)" % short(state, key)
    for path in ("/api/console/answer", "/api/console/cmd"):
        st, d = live("POST", path, B)
        if not (st == 403 or (st == 503 and isinstance(d, dict) and d.get("error") == NO_ANSWER_KEY)):
            return got("POST " + path, (st, d), key, "a refusal (403, or 503 \"%s\")" % NO_ANSWER_KEY)
    a = live("GET", "/api/console/questions", B)
    if a[0] != 403: return got("GET /api/console/questions", a, key, "403 (no other read door)")
    a = live("GET", "/api/console/factory?key=not-the-real-key-" + "x" * 16)     # a dummy: the real key is never put in a URL (it could land in a request log)
    if a[0] != 403: return got("GET /api/console/factory?key=<a dummy>", a, key, "403 (no key in the URL)")
    return ""

def main(check=False, revoke=False, call=None, probe=None, dispatch=None, gen=None, home=None, tok=None, conf=None, wait=10, tries=60, out=print, keep=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed).
    keep(name, value) (#4117) is offered the new key after it was shown: save it in Bitwarden / clipboard (_vault.offer); None = not offered (tests).
    call(method, path, body) -> (status, json) is the Cloudflare API (path after /accounts/<id>), probe(method, path, headers) -> (status, json) the console site (tests swap both)."""
    tok = token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    conf = Path(conf or C.CONF)
    if conf.exists() and not isinstance(C.load_conf(conf), dict): out("%s is not readable JSON. Nothing changed." % conf); return 1
    cf = call or (lambda m, p, b=None: http(m, CF + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = probe or (lambda m, p, h=None: http(m, SITE + p, dict(h or {}, **{"User-Agent": "owner-script-3445", "Content-Type": "application/json"}), PROBE_BODY if m == "POST" else None))
    own, game_path = "/pages/projects/" + PROJECT, "/pages/projects/" + GAME_PROJECT
    st, d = cf("GET", own)
    have = names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (HTTP %s%s: token or access). Nothing changed." % (PROJECT, st, err_text(d))); return 1
    sub = d["result"].get("subdomain")
    if sub and sub != HOST: out("The Pages project %s is at %s, not %s: the key would be sent to another address. Nothing changed." % (PROJECT, short(sub), HOST)); return 1
    st, d = cf("GET", game_path)
    game = names_of(d) if st == 200 else None
    leftover = game is not None and NAME in game
    exists, pend, seen = NAME in have, marker(home), shown(home)

    if revoke:
        if not exists: out("%s is not set on %s: already revoked. Nothing changed." % (NAME, PROJECT)); return 0
        if check: out("CHECK: would delete the secret %s of %s and deploy the console again (the key stops working). Nothing changed." % (NAME, PROJECT)); return 0
        backup(home, have, game, conf, out)
        st, d = cf("PATCH", own, {"deployment_configs": {"production": {"env_vars": {NAME: None}}}})
        if st != 200: out("Could not delete the secret (HTTP %s%s). Nothing changed." % (st, err_text(d))); return 1
        pend.unlink(missing_ok=True); seen.unlink(missing_ok=True)
        keep_conf(conf, None, out)
        ok = redeploy(dispatch or dispatch_console_deploy, None, wait, tries, out)
        out("%s deleted%s. The old key is dead once the deployment is live. To make a new one: run this script again." % (NAME, "" if ok else " (the deploy was NOT started: see above)")); return 0 if ok else 2

    left = "The unused %s on the game's project %s" % (NAME, GAME_PROJECT)
    if exists and seen.exists() and not pend.exists():
        if not leftover:
            unread = " (The game's project could not be read, so the old secret there was not checked.)" if game is None else ""
            out("Roy's key was already made and shown. To replace it: run with --revoke, then again. Nothing changed." + unread); return 1
        if check: out("CHECK: Roy's key was already made and shown and stays. %s is still there: a plain run would back up and remove it. Nothing changed." % left); return 0
        out("Roy's key was already made and shown and stays.")
        backup(home, have, game, conf, out)
        return 0 if drop_leftover(cf, left, out) else 1
    if check:
        out("CHECK: the console project %s is readable and %s is %s." % (PROJECT, NAME, "set (a plain run REPLACES it with a new key)" if exists else "missing"))
        if pend.exists(): out("CHECK: a PENDING run is marked (an earlier run stopped before its key was shown).")
        out("CHECK: would back up the secret names and console.json, set a new key on %s, write it as factory_key into console.json, deploy with console-deploy.yml, verify on %s "
            "(read 200 with current data, answer and command refused, another read door 403, key in the URL 403) and print the key once." % (PROJECT, SITE))
        out("CHECK: %s %s. Nothing changed." % (left, "would be removed" if leftover else "could not be checked (project not readable)" if game is None else "is not there"))
        return 0

    backup(home, have, game, conf, out)
    key = (gen or newkey)()
    st, d = cf("PATCH", own, {"deployment_configs": {"production": {"env_vars": {NAME: {"type": "secret_text", "value": key}}}}})
    if st != 200: out("Could not set the secret (HTTP %s%s). Nothing changed." % (st, err_text(d))); return 1
    pend.parent.mkdir(parents=True, exist_ok=True); pend.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "note": "secret set, key not yet shown; a plain rerun makes a new key"}), encoding="utf-8")
    seen.unlink(missing_ok=True)
    keep_conf(conf, key, out)
    undo = "The key was NOT shown. Undo: " + _py.cmd(ME + " --revoke") + ". Or fix the cause and run this script again: it makes a new key."
    last = []
    def ready():
        last[:] = [live("GET", "/api/console/factory", {"x-console-key": key})]
        return last[0][0] == 200
    if not redeploy(dispatch or dispatch_console_deploy, ready, wait, tries, out):
        if last: out("Last check: " + got("GET /api/console/factory", last[0], key, "200") + ".")
        out("The secret is set on %s but the new key was not proved on the site. %s" % (PROJECT, undo)); return 2
    bad = verify(live, key)
    if bad: out("VERIFY FAILED: %s. %s" % (bad, undo)); return 2
    out("Verified on %s: read 200 with current data, answer and command refused, another read door refused 403, key in the URL refused 403." % SITE)
    if leftover: drop_leftover(cf, left, out)
    elif game is None: out("Could not read the game's project: check by hand that it holds no %s." % NAME)
    out("-" * 60); out("FACTORY_READ_KEY (shown ONCE; give it to Roy through his own tool settings, header x-console-key: <key>, address %s/api/console/factory; see docs/agents/factory-read-api.md):" % SITE); out(key); out("-" * 60)
    seen.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
    pend.unlink(missing_ok=True)
    if keep: keep(NAME, key)
    out("Not in Slack, not in the repo. Undo / revoke: " + _py.cmd(ME + " --revoke"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="delete the FACTORY_READ_KEY secret of the console site and deploy it again")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:])
    try: import _vault; keep = _vault.offer      # #4117: after the key was shown: offer Bitwarden / clipboard
    except ModuleNotFoundError: keep = None
    sys.exit(main(check=a.check, revoke=a.revoke, keep=keep))

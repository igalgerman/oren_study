#!/usr/bin/env python3
"""Owner script (#5728): make the console's key-store token, so agents can store a new key of the console's own site without a new owner script each time. Agents never run it.
The token opens ONE door of the console site: POST /api/console/key-store, write only, and only for the key names on the site's allow list (never a key that decides who the owner is). It is not a Cloudflare
token: it opens no Cloudflare account, no GitHub, no other site and no other door of the console.
It: writes a backup (the secret NAMES before the change, outside the repo), makes the token and a sealing secret (stored keys are encrypted with it), sets both as secrets of the console's own Pages project, keeps the
token in your private folder (console_key_store.json, readable by your user only; the sealing secret stays only on the site), starts the console deploy and checks the live site. Nothing secret is printed or logged.
  --check = dry run: only reads (secret NAMES; an empty request the site refuses), changes NOTHING and prints what it would do.
  --undo  = remove the token from the site and from this machine and deploy again: agents can store no more keys. Keys already stored keep working (the sealing secret stays).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env, and a GitHub login (gh auth login) to start the deploy.
Run: python3 tools/owner_scripts/5728_console_key_store.py [--check | --undo]
After it, agents run: python3 tools/console_key.py <NAME>"""
import argparse, importlib.util, json, secrets, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print

def _load(name, path):
    s = importlib.util.spec_from_file_location(name, path); mod = importlib.util.module_from_spec(s); s.loader.exec_module(mod); return mod
C = _load("owner3730", HERE / "3730_console_project.py")      # the console's own project: name, API address, console deploy
K = C.K                                                       # the shared Cloudflare helpers (token, http, names_of, redeploy)
def agent(): return _load("console_key", HERE.parent / "console_key.py")      # the agent command: where it reads the token, the route, the private write

TOKEN, SEAL = "CONSOLE_STORE_TOKEN", "CONSOLE_STORE_SEAL"
PROJECT = "/pages/projects/" + C.NAME
ME = "tools/owner_scripts/5728_console_key_store.py"

def backup(home, have):
    """Secret NAMES before the change (values cannot be read back), outside the repo. -> the path."""
    bk = Path(home or K.HOME) / "backups" / "5728_console_key_store" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have), "note": "secret values cannot be read back; no value is kept here"}), encoding="utf-8")
    return bk

def main(check=False, undo=False, call=None, probe=None, dispatch=None, home=None, tok=None, wait=10, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to do is printed).
    call(method, path, body) -> (status, json) is the Cloudflare API (path after /accounts/<id>); probe(url, token) -> HTTP status of an EMPTY store request: 400 = the token is accepted (and nothing is stored)."""
    home = home or K.HOME
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    A = agent()
    cf = call or (lambda m, p, b=None: K.http(m, C.CF + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = probe or (lambda u, k: A.post(u, k, {})[0])
    deploy = dispatch or C.dispatch_console_deploy
    st, d = cf("GET", PROJECT)
    have = K.names_of(d) if st == 200 else None
    sub = ((d or {}).get("result") or {}).get("subdomain") if have is not None else None
    if not sub: out("Cannot read the Pages project %s (HTTP %s: token or access). Nothing changed." % (C.NAME, st)); return 1
    url, f, mine = "https://" + sub, A.token_file(home), A.load_token(home)
    key = mine["token"] if mine else ""
    undo_cmd = _py.cmd(ME + " --undo")

    if undo:
        if TOKEN not in have and not f.exists(): out("The key-store token is not set: already off. Nothing changed."); return 0
        if check: out("CHECK: would back up the secret names, remove %s from the site %s and %s, and deploy the console again. Nothing changed." % (TOKEN, C.NAME, f)); return 0
        out("Backup (secret names): %s" % backup(home, have))
        if TOKEN in have:
            st, _ = cf("PATCH", PROJECT, {"deployment_configs": {"production": {"env_vars": {TOKEN: None}}}})
            if st != 200: out("Could not remove %s from the site (HTTP %s). Nothing changed." % (TOKEN, st)); return 1
        f.unlink(missing_ok=True)
        if not K.redeploy(deploy, (lambda: live(url, key) in (403, 503)) if key else None, wait, tries, out):
            out("The token is removed, but the site still runs the old deployment. Deploy the console by hand: GitHub > Actions > console-deploy > Run workflow on main."); return 2
        out("Done: the key-store token is removed from the site and from this machine. Keys that agents stored keep working. To turn it on again: %s" % _py.cmd(ME)); return 0

    is_set = TOKEN in have and SEAL in have
    if TOKEN in have and not mine: out("The site already has a key-store token, but this machine has no copy of it (it cannot be read back). To make a new one: %s, then run this again. Nothing changed." % undo_cmd); return 1
    if is_set and live(url, key) == 400: out("Already done: the site %s accepts this machine's key-store token. Nothing changed." % url); return 0
    if check:
        out("CHECK: would %sstart the console deploy and check the live site (%s). Nothing changed." % ("" if is_set else "back up the secret names, make the key-store token and the sealing secret (not shown), set them on the site %s, keep the token in %s (your user only), " % (C.NAME, f), url)); return 0
    if not is_set:
        out("Backup (secret names): %s" % backup(home, have))
        env = {}
        if TOKEN not in have: key = env[TOKEN] = "cst_" + secrets.token_urlsafe(36)
        if SEAL not in have: env[SEAL] = "css_" + secrets.token_urlsafe(36)      # an existing one is never replaced: the stored keys would stop working
        try: A.write_private(f, json.dumps({"url": url, "token": key}))
        except OSError as e: out("Cannot write %s (%s). Nothing changed." % (f, type(e).__name__)); return 1
        st, _ = cf("PATCH", PROJECT, {"deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text", "value": v} for n, v in env.items()}}}})
        if st == 0: out("No answer from Cloudflare: the secrets may or may not be set. Run this again: it finishes the job. Undo: %s" % undo_cmd); return 2
        if st != 200:
            if TOKEN in env: f.unlink(missing_ok=True)
            out("Cloudflare refused the secrets (HTTP %s). Nothing changed." % st); return 1
        env = None
    if not K.redeploy(deploy, lambda: live(url, key) == 400, wait, tries, out):
        out("The secrets are set, but the site does not accept the token yet. Deploy the console by hand (GitHub > Actions > console-deploy > Run workflow on main) or run this again. Undo: %s" % undo_cmd); return 2
    out("Done: agents can now store keys of the console site (allow-listed names only). The token was not shown; it is in %s, readable by your user only. Undo: %s" % (f, undo_cmd))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="remove the token from the site and from this machine, and deploy again")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

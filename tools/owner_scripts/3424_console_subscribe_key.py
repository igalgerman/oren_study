#!/usr/bin/env python3
"""Owner script (#3424): set the Cloudflare Pages secret CONSOLE_SUBSCRIBE_KEY (a random key the script makes itself, never printed) and redeploy, so a script (not the owner's phone) may add a push subscription. Agents never run it.
The owner's phone subscribes with his login session; the console READ key can no longer subscribe. Subscriptions made with this key are pushed to only after the owner's own, so they can never push him out of the limit of 20.
An existing key is never replaced. Backup first: the variable NAMES before the change, outside the repo (a secret value cannot be read back).
  --check = dry run: only reads the Pages project (names), changes NOTHING and prints what it would do.
  --undo  = delete CONSOLE_SUBSCRIBE_KEY and redeploy (nothing can subscribe with a key; the owner's session still can).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env.
Run from the repo root: python3 tools/owner_scripts/3424_console_subscribe_key.py [--check | --undo]"""
import argparse, importlib.util, json, secrets, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner3424", Path(__file__).resolve().parent / "2091_dot_read_key.py")
K = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(K)     # the same Cloudflare helpers (token, http, names_of, redeploy)

NAME = "CONSOLE_SUBSCRIBE_KEY"
ME = "tools/owner_scripts/3424_console_subscribe_key.py"

def backup(home, have):
    bk = Path(home or K.HOME) / "backups" / "3424_console_subscribe_key" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "variable_names_before": sorted(have)}), encoding="utf-8")
    return bk

def has_db(d):
    try: return bool(d["result"]["deployment_configs"]["production"].get("d1_databases", {}).get("DB"))
    except Exception: return False

def main(check=False, undo=False, call=None, dispatch=None, gen=None, home=None, tok=None, wait=10, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: K.http(m, K.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    st, d = cf("GET", "")
    have = K.names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % K.PROJECT); return 1
    on = NAME in have
    if undo and not on: out("%s is not set: already off. Nothing changed." % NAME); return 0
    if not undo:
        if on: out("%s is already set (it is never replaced; to rotate: --undo, then run again). Nothing changed." % NAME); return 0
        if not has_db(d): out("The D1 binding DB is missing on production: the console cannot run. Add it in Pages > Settings > Bindings, then run again. Nothing changed."); return 1
    if check:
        out("CHECK: would %s and redeploy production. Nothing changed." % ("delete %s (no key can subscribe)" % NAME if undo else "set %s (random, not shown)" % NAME)); return 0
    out("Backup (variable names): %s" % backup(home, have))
    val = None if undo else {"type": "secret_text", "value": (gen or (lambda: "csk3424_" + secrets.token_urlsafe(48)))()}
    st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: val}}}}); val = None
    if st != 200: out("Could not change %s (HTTP %s). Nothing changed." % (NAME, st)); return 1
    if not K.redeploy(dispatch or K.dispatch_deploy, None, wait, tries, out):
        out("The secret is changed but the redeploy did not finish. Undo: " + _py.cmd(ME + ("" if undo else " --undo")) + " or deploy by hand (step above)."); return 2
    out("Done: key-made push subscriptions are %s after the deployment is live. Undo: %s" % ("OFF" if undo else "ON", _py.cmd(ME + ("" if undo else " --undo"))))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="delete CONSOLE_SUBSCRIBE_KEY and redeploy (no key can subscribe)")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

#!/usr/bin/env python3
"""Owner script (#3589): create the console ANSWER key CONSOLE_ANSWER_KEY (a Pages secret of oren-game) that is missing on the server, redeploy (waits, one progress line a minute),
check it live, and show the new key ONCE on this screen so you paste it once into the console page (the page keeps it in your browser). Agents never run it.
Why: without this secret the server refuses every console answer (403, and after PR 3604 a clear 503), so no tap on a card can be saved.
The key is made here (secrets module), goes to Cloudflare in the API call only, and is never written to a file, a log, chat, a commit or an issue. Only a pending note without the key is kept.
  --check   = dry run: only reads the Pages project (secret NAMES); changes NOTHING (no secret, no file, no deploy) and prints what it would do.
  --revoke  = the undo: delete the CONSOLE_ANSWER_KEY secret and redeploy (answers stop being accepted again; nothing else changes).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env, and a gh login for the deploy start.
Run from the repo root: python tools/owner_scripts/3589_console_answer_key.py [--check | --revoke]
After it: open the console page, tap an answer, paste the key once. The old key (if you had one) is dead: a secret that was never set has nothing to replace."""
import argparse, importlib.util, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_s = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)      # the same Cloudflare helpers (token, http, redeploy, backup): one tested copy
NAME = "CONSOLE_ANSWER_KEY"
ME = "tools/owner_scripts/3589_console_answer_key.py"

def newkey(): return "cona_" + B.secrets.token_urlsafe(36)

def marker(home): return Path(home or B.HOME) / "pending" / "3589_console_answer_key.pending"

def backup(home, have):
    """Secret NAMES before the change (values cannot be read back), outside the repo. -> the path."""
    bk = Path(home or B.HOME) / "backups" / "3589_console_answer_key" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have), "note": "secret values cannot be read back; no key is kept here"}), encoding="utf-8")
    return bk

def verify(live, key):
    """Live proof, the key only in a header, nothing is written: an empty answer with a WRONG key is refused 403, with the NEW key it passes the key check and is refused 400 (bad request). -> '' or a short reason."""
    if live("POST", "/api/console/answer", {"x-console-key": "wrong-" + key[-6:], "content-type": "application/json"}) != 403: return "a wrong key is not refused (403)"
    st = live("POST", "/api/console/answer", {"x-console-key": key, "content-type": "application/json"})
    if st == 503: return "the site still says the answer key is not set (the new deployment is not live)"
    if st != 400: return "the new key is not accepted by the key check (got HTTP %s, want 400 bad request)" % st
    return ""

def main(check=False, revoke=False, call=None, probe=None, dispatch=None, gen=None, home=None, tok=None, wait=10, tries=90, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    tok = B.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: B.http(m, B.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = probe or (lambda m, p, h=None: B.http(m, B.SITE + p, dict(h or {}, **{"User-Agent": "owner-script-3589"}), {})[0])
    st, d = cf("GET", "")
    have = B.names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % B.PROJECT); return 1
    exists = NAME in have; pend = marker(home); pending = pend.exists()
    undo = "Undo: " + _py.cmd(ME + " --revoke")
    if revoke:
        if not exists: out("%s is not set: already revoked. Nothing changed." % NAME); return 0
        if check: out("CHECK: would delete the secret %s and redeploy (console answers stop being accepted). Nothing changed." % NAME); return 0
        out("Backup (secret names): %s" % backup(home, have))
        st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: None}}}})
        if st != 200: out("Could not delete the secret. Nothing changed."); return 1
        pend.unlink(missing_ok=True)
        ok = B.redeploy(dispatch or B.dispatch_deploy, None, wait, tries, out)
        out("%s deleted%s. To make a new one run: %s" % (NAME, "" if ok else " (REDEPLOY FAILED: see the step above)", _py.cmd(ME))); return 0 if ok else 2
    if exists and not pending: out("%s already exists on the server (its value cannot be read back). Nothing to do; to replace it run --revoke, then this again. Nothing changed." % NAME); return 0
    if check:
        out("CHECK: the Pages project is readable and %s is %s. Would: back up the secret names, make a fresh key, set it as a Pages secret, redeploy production, "
            "check live (wrong key 403, new key passes the key check), and show the key once. Nothing changed." % (NAME, "set but a PENDING run is marked (an earlier redeploy failed): a plain run makes a new key" if exists else "missing")); return 0
    out("Backup (secret names): %s" % backup(home, have))
    key = (gen or newkey)()
    st, d = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: {"type": "secret_text", "value": key}}}}})
    if st != 200: out("Could not set the secret (HTTP %s%s). Nothing changed." % (st, B.err_text(d))); return 1
    pend.parent.mkdir(parents=True, exist_ok=True); pend.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "note": "secret set, key not yet shown; a plain rerun makes a new key"}), encoding="utf-8")
    if not B.redeploy(dispatch or B.dispatch_deploy, lambda: verify(live, key) == "", wait, tries, out):
        out("The secret is set but the deploy did not go live. The key was NOT shown. %s (or deploy by hand, see the step above). Or just run this script again: it makes a new key." % undo); return 2
    out("Checked on the live site: a wrong key is refused, the new key passes.")
    out("-" * 60); out("%s (shown ONCE; paste it once into the console page when it asks for the answer key):" % NAME); out(key); out("-" * 60)
    pend.unlink(missing_ok=True)
    out("Not saved anywhere, not in Slack, not in the repo. %s" % undo)
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="delete the secret and redeploy (the undo)")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))

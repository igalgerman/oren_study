#!/usr/bin/env python3
"""Owner script (#2415): FALLBACK of 2240 for a key that already exists on the server. 2240 itself now makes the key and stores it (no paste); use this only when the secret is set
and you still have the key: it asks for the key with a HIDDEN prompt (getpass, nothing echoed), tests it live, stores it as the user variable DROP_WRITE_KEY (and in the untracked
.env when that exists) and tests one dummy write + delete with the stored value. If the secret is not set yet it simply runs the 2240 flow. Prints only OK or the reason, never the key. Agents never run it (only --check).
  --check   = dry run: only reads the Pages project (secret NAMES) and the stored variable (set / not set); changes NOTHING and prints what it would do.
  --revoke  = remove the stored variable and the done marker. (The server side stays: to stop the key working everywhere also run 2240_drop_write_key.py --revoke.)
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env (for the create path).
Run from the repo root: python tools/owner_scripts/2415_drop_key.py [--check | --revoke]
Running processes (watchdog, runner) read the variable only when they start: after this run restart the factory (tools/owner_scripts/1881_restart_all.py)."""
import argparse, getpass, importlib.util, json, os, re, sys, time
from pathlib import Path
_s = importlib.util.spec_from_file_location("owner2240", Path(__file__).resolve().parent / "2240_drop_write_key.py")
D = importlib.util.module_from_spec(_s); _s.loader.exec_module(D)      # the #2240 flow (and through it the #2091 Cloudflare helpers): one tested copy
B = D.B
NAME = "DROP_WRITE_KEY"
SHAPE = re.compile(r"^dropw_[A-Za-z0-9_\-]{32,}$")

# the store helpers live in 2240 (one tested copy): user variable in the registry, the untracked .env, the done marker
reg_get, reg_set, reg_del, _marker = D.reg_get, D.reg_set, D.reg_del, D.marker
def _home(home): return Path(home or B.HOME)

def main(check=False, revoke=False, call=None, probe=None, dispatch=None, gen=None, home=None, tok=None, wait=5, tries=180, out=print,
         getkey=getpass.getpass, get=reg_get, put=reg_set, drop=reg_del, env_path=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    if revoke:
        was = get() is not None
        if check: out("CHECK: would remove the stored variable %s (%s) and the done marker. Nothing changed." % (NAME, "set" if was else "not set")); return 0
        if not was and not _marker(home).exists(): out("%s is not stored: already revoked. Nothing changed." % NAME); return 0
        D.unstore(home, drop, Path(env_path) if env_path else B.ENV, out)
        out("Stored %s removed. To stop the key working on the server too: python tools/owner_scripts/2240_drop_write_key.py --revoke" % NAME); return 0
    tok = B.token() if tok is None else tok
    cf = call or ((lambda m, p, b=None: B.http(m, B.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b)) if tok else None)
    live = probe or (lambda m, p, h=None, body=None: B.http(m, B.SITE + p, dict(h or {}, **{"User-Agent": "owner-script-2415"}), body)[0])
    have = None
    if cf:
        st, d = cf("GET", ""); have = B.names_of(d) if st == 200 else None
    if have is None:
        out("Cannot read the Pages project %s (no CLOUDFLARE_API_TOKEN in the environment or .env, or no access). Nothing changed." % B.PROJECT); return 1
    exists, stored = D.NAME in have, get() is not None
    if check:
        if not exists:
            out("CHECK: %s is not set on the server (variable stored here: %s). Would: back up, run the #2240 steps (create the secret, redeploy, live test) keeping the new key in memory only, "
                "store it as the user variable %s, test one dummy write + delete. Nothing changed." % (D.NAME, "yes" if stored else "no", NAME)); return 0
        out("CHECK: %s already exists on the server (variable stored here: %s). Would: ask for the key with a hidden prompt, test it live, store it as the user variable %s. Nothing changed."
            % (D.NAME, "yes" if stored else "no", NAME)); return 0
    bk = _home(home) / "backups" / "2415_drop_key" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "variable_was_set": stored, "secret_names_before": sorted(have),
                              "note": "no key value is kept here; undo = this script --revoke"}), encoding="utf-8")
    out("Backup (no key inside): %s" % bk)
    if not exists:      # the 2240 script now does everything itself (create, deploy wait 15 min, verify, store): this is only a wrapper that passes the stores through
        return D.main(call=cf, dispatch=dispatch, probe=probe, gen=gen, home=home, tok=tok, wait=wait, tries=tries, out=out, get=get, put=put, drop=drop, env_path=env_path)
    key = (getkey("%s (typed hidden, nothing is shown): " % NAME) or "").strip()
    if not SHAPE.match(key): out("That is not a drop key (wrong shape). Nothing stored."); return 1
    bad = D.verify(live, key)
    if bad: out("The key does not work on the live site: %s. Nothing stored. (To make a new one: 2240_drop_write_key.py --revoke, then run 2240 again: it stores the key itself.)" % bad); return 1
    ep = Path(env_path) if env_path else B.ENV
    bad = D.store(key, home, get, put, ep, out)
    if bad: out("Could not store the key: %s. Undo: python tools/owner_scripts/2415_drop_key.py --revoke" % bad); return 2
    bad = D.verify(live, get())
    if bad: out("Stored, but the stored value fails the live test: %s. Undo: python tools/owner_scripts/2415_drop_key.py --revoke" % bad); return 2
    out("OK: %s is stored for the Factory and one dummy write + delete worked." % NAME)
    out("Restart the factory so running processes read it: python tools/owner_scripts/1881_restart_all.py")
    out("Undo: python tools/owner_scripts/2415_drop_key.py --revoke (and 2240_drop_write_key.py --revoke on the server).")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="remove the stored variable and the done marker")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))

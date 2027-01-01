#!/usr/bin/env python3
"""Owner script (#6883): make a phone a PARENT'S device of the game: it approves new devices, sees the list and disconnects. Agents never run it (only --check, which changes nothing and asks nothing, is safe for an agent).
For the first phone, and for a new one after a lost phone (then disconnect the old one on the new phone). There is no code and no link: the phone shows a number, you type it here.
  1. First run only: sets the random Pages secret FAMILY_SIGN (the signature of a device's connection; never printed, never replaced) and redeploys from the game repo.
  2. On the phone: open <site>/pair, tap the button, type the number here. The script shows what asked (phone / computer, country) and asks once more.
  --check     = dry run: changes NOTHING and prints what it would do (it reads, and tries the token's database permission with a DELETE that fits no row).
  --undo DEV  = disconnect the device this script connected, or withdraw an approval the phone did not fetch yet (the id is printed at the end). With --check: only says what it would do.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit, D1 edit) in the environment or in <repo>/.env.
Run from any folder: python3 <repo>/tools/owner_scripts/6883_parent_phone.py [--check] [--undo DEV]"""
import argparse, importlib.util, re, secrets, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _deploy_dispatch, _py   # #2431: the python path to print
def _load(name, f):
    s = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / f); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
S = _load("fam6883", "2785_fam_switch.py"); K = S.B     # the D1 and the Cloudflare helpers (make_db; token, http, names_of, redeploy, backup): one tested copy

NAME, ME, OPEN_MS = "FAMILY_SIGN", "tools/owner_scripts/6883_parent_phone.py", 300_000   # OPEN_MS: DA_OPEN in devask_part.js
WAITS = "SELECT id,dev,num,kind,cc FROM famask WHERE st='new' AND at>? AND num=?"

PROBE = "DELETE FROM famadm WHERE dev=''"   # fits no row (a device id is 32 characters): only shows that the token may write

def tell(out, s): out(s); return 1

def answer(ask, q):
    try: return ask(q).strip()
    except EOFError: return ""   # no more input = stop

def undo_device(db, dev, check, out):
    if not re.fullmatch(r"[a-f0-9]{32}", dev): out("That is not a device id. Nothing changed."); return 2
    # also an approval the phone did not fetch yet: without this it could still connect after the undo
    r = db("SELECT dev FROM famdev WHERE dev=?1 UNION SELECT dev FROM famadm WHERE dev=?1 UNION SELECT dev FROM famask WHERE dev=?1 AND st='ok'", (dev,))
    if r is None: return tell(out, "Cannot read the devices (database read error). Nothing changed.")
    if not r: return tell(out, "No device with that id is connected or approved. Nothing changed.")
    if check: out("CHECK: would disconnect this device and withdraw its approval. Nothing changed."); return 0
    # the approval first (from then on the phone cannot fetch it), the device row last: until it is gone the device is still connected and this command can be run again
    for q in ("UPDATE famask SET st='off' WHERE dev=?", "DELETE FROM famadm WHERE dev=?", "DELETE FROM famdev WHERE dev=?"):
        if db(q, (dev,)) is None: out("A write failed. Run the same command again."); return 2
    out("Done: disconnected, and its approval is withdrawn. To connect it again: " + _py.cmd(ME)); return 0

def main(check=False, undo=None, db=None, call=None, dispatch=None, live=None, ask=input, home=None, tok=None, now=None, wait=10, tries=60, out=print):
    """-> 0 done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to do is printed)."""
    tok = K.token() if tok is None else tok
    if not tok: return tell(out, "No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed.")
    db = db or S.make_db(tok); ms = lambda: int((now or time.time)() * 1000)
    if db is None: return tell(out, "Cannot reach the database (token or access). Nothing changed.")
    if undo is not None: return undo_device(db, undo, check, out)
    cf = call or (lambda m, p, b=None: K.http(m, K.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = live or (lambda: K.http("GET", K.SITE + "/api/dev", {"User-Agent": "owner-script-6883"})[0])   # 200 = the game's new part is on the site and the secret is live
    st, d = cf("GET", ""); have = K.names_of(d) if st == 200 else None
    if have is None: return tell(out, "Cannot read the Pages project %s: the token is not valid, or it needs the permission Account > Cloudflare Pages > Edit. Nothing changed." % K.PROJECT)
    if db("SELECT count(*) AS n FROM famask") is None or db("SELECT count(*) AS n FROM famadm") is None:
        return tell(out, "The site does not have this feature yet (its tables are missing), or the database cannot be read. Nothing changed.")
    if db(PROBE) is None: return tell(out, "The token can read the database but not write to it: it needs the permission Account > D1 > Edit. Nothing changed.")
    if check:
        out("CHECK: the token reads the site and may write to the database. Would %s, then wait for the phone's number and make that phone a parent's device. Nothing changed." % ("use the secret %s that is set" % NAME if NAME in have else "set the random secret %s (not shown) and redeploy" % NAME)); return 0
    if NAME not in have:
        if dispatch is None and not _deploy_dispatch.gh_token(): return tell(out, "No GitHub login here, so the deploy could not be started. Run gh auth login first. Nothing changed.")
        out("Backup (secret names): %s" % K.backup(home, have, out))
        st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: {"type": "secret_text", "value": secrets.token_urlsafe(48)}}}}})
        if st != 200: return tell(out, "Could not set %s (HTTP %s): the token needs the permission Account > Cloudflare Pages > Edit. Nothing changed." % (NAME, st))
    if live() != 200 and not K.redeploy(dispatch or K.dispatch_deploy, lambda: live() == 200, wait, tries, out):
        out("The secret is set, but the site does not answer with it yet (the deploy workflow of the game repo). Run this same command again in a few minutes."); return 2
    out("On the phone: open %s/pair and tap the button. A number appears." % K.SITE)
    row = None
    for _ in range(5):
        num = answer(ask, "The number on the phone (empty = stop): ")
        if not num: return tell(out, "Stopped. No phone was connected.")
        if not re.fullmatch(r"[1-9][0-9]", num): out("Two digits, please."); continue
        r = db(WAITS, (ms() - OPEN_MS, int(num)))
        if r is None: return tell(out, "Cannot read the requests (database read error). No phone was connected.")
        if len(r) != 1: out("No request with that number is waiting. A number is good for five minutes: tap the button again on the phone."); continue
        row = r[0]; break
    if not row: return tell(out, "Stopped. No phone was connected.")
    if answer(ask, "Is it this one: %s%s, number %s? It will be able to approve and disconnect devices. [y/N] " % (row["kind"], " (" + row["cc"] + ")" if row["cc"] else "", row["num"])).lower() != "y":
        return tell(out, "Stopped. No phone was connected.")
    # first the parent's mark (worth nothing without a connected device), then the answer, in one statement with the five minutes; the site connects the phone when it asks again
    undo_cmd = _py.cmd("%s --undo %s" % (ME, row["dev"]))
    new = db("INSERT OR IGNORE INTO famadm(dev,at) VALUES(?,?) RETURNING dev", (row["dev"], ms()))   # empty = it was a parent's device before this run: its mark stays whatever happens
    if new is None: out("The write failed. Run this same command again."); return 2
    ok = db("UPDATE famask SET st='ok' WHERE id=? AND st='new' AND at>? RETURNING id", (row["id"], ms() - OPEN_MS))
    if ok is None: out("The write failed, so it is not certain that the phone was approved. Withdraw it: " + undo_cmd + " , then run this command again."); return 2
    if not ok:
        if new: db("DELETE FROM famadm WHERE dev=?", (row["dev"],))
        return tell(out, "The five minutes passed. Run this same command again.")
    for _ in range(12):
        if db("SELECT 1 AS x FROM famdev WHERE dev=?", (row["dev"],)):
            out("Done: the phone is a parent's device and shows the list. Undo: " + undo_cmd); return 0
        time.sleep(wait / 2)
    out("Approved, but the phone did not fetch it yet: keep the page open on the phone (good for 15 minutes from the tap). Undo: " + undo_cmd); return 2

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", metavar="DEV", help="disconnect the device this script connected")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

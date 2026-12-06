#!/usr/bin/env python3
"""Owner script (#2623): save a NEW read-only Cloudflare token (Account Analytics: Read + D1: Read, NOT the deploy token) on this PC only, as cf_meter.key in the private data folder (HOME of tools/playlog.py), for the D1 rows_read meter. Agents never run it.
The token is typed into a hidden prompt; it is checked against Cloudflare (read-only verify call) and then written to the file with owner-only rights. It is never printed, logged, committed or sent anywhere else.
Backup first: an existing file is copied to cf_meter.key.bak. Undo: delete that cf_meter.key (and restore .bak).
  --check  = dry run: changes NOTHING, prints the dashboard steps and what it would do.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/2623_cf_meter_token.py [--check]"""
import argparse, getpass, json, os, shutil, sys, urllib.request
from pathlib import Path
STEPS = """Dashboard steps (about 3 min), all in Hebrew-short:
 1. dash.cloudflare.com > My Profile > API Tokens > Create Token > Create Custom Token. Name: factory meter (read only).
 2. Permissions, exactly two: Account / Account Analytics / Read  and  Account / D1 / Read. Nothing else (no Edit, no Pages, no deploy). Account Resources: Include > your account. Create Token, copy the value once.
 3. Paste it here when asked (nothing is shown while you paste)."""
VERIFY = "https://api.cloudflare.com/client/v4/user/tokens/verify"

def target():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import playlog; return playlog.HOME / "cf_meter.key"

def verify(tok):
    """-> True when Cloudflare says the token is active. Read-only call."""
    try:
        req = urllib.request.Request(VERIFY, headers={"authorization": "Bearer " + tok, "user-agent": "owner-script"})
        with urllib.request.urlopen(req, timeout=20) as r: return bool((json.loads(r.read().decode("utf-8")).get("result") or {}).get("status") == "active")
    except Exception: return False

def main(check=False, ask=getpass.getpass, verify_fn=verify):
    """-> 0 done / already done, 1 nothing changed, 2 stopped half-way."""
    t = target(); had = t.is_file()
    print(STEPS)
    if check:
        print("CHECK: %s %s; would ask for the token (hidden), verify it with Cloudflare, %swrite the file (owner only). Nothing changed." % (t, "exists (would be backed up, then replaced)" if had else "is missing", "")); return 0
    tok = ask("Paste the read-only token (hidden), Enter: ").strip()
    if len(tok) < 20 or " " in tok: print("That does not look like a token. Nothing changed."); return 1
    if not verify_fn(tok): print("Cloudflare does not accept this token (inactive or wrong). Nothing changed."); return 1
    t.parent.mkdir(parents=True, exist_ok=True)
    if had: shutil.copy2(t, t.with_name(t.name + ".bak")); print("Backup: %s" % t.with_name(t.name + ".bak"))
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(tok)
    tok = ""
    print("Done: the meter token is saved in %s. Undo: delete that file%s." % (t, " (the old value is in the .bak next to it)" if had else ""))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))

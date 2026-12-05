#!/usr/bin/env python3
"""Owner script (#2240): create the private file drop's write key DROP_WRITE_KEY (a Pages secret of oren-game), redeploy, verify, print the key ONCE. Agents never run it.
The Factory writes documents with this key (tools/runner/dot_drop.py); the Dot reads them with its own DOT_READ_KEY (#2091). The two keys are separate; the drop has no list route.
  --check   = dry run: only reads the Pages project (secret NAMES), changes NOTHING (no secret, no file, no deploy) and prints what it would do.
  --revoke  = delete the DROP_WRITE_KEY secret and redeploy: nobody can write any more (stored documents expire alone after 7 days; the undo of a normal run).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env.
Run from the repo root: python3 tools/owner_scripts/2240_drop_write_key.py [--check | --revoke]
The key goes only to this terminal (put it in the Factory's environment as DROP_WRITE_KEY): never Slack, never a file, never a log, never the repo."""
import argparse, importlib.util, json, secrets, sys, time
from pathlib import Path
_s = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)      # the same Cloudflare helpers (token, http, redeploy, backup): one tested copy
NAME = "DROP_WRITE_KEY"
DOC = "synthetic self-test document (#2240), no real data"   # the worker answers 400 to an empty body

def newkey(): return "dropw_" + secrets.token_urlsafe(36)

def verify(live, key):
    """Live proof, key sent only in a header. -> '' when it holds, else a short reason (never the key)."""
    H = {"x-drop-key": key}
    if live("PUT", "/api/drop/selftest-2240", dict(H, **{"content-type": "text/plain"}), DOC) != 200: return "a write with the key is not 200"
    if live("DELETE", "/api/drop/selftest-2240", H) != 200: return "the delete with the key is not 200"
    if live("PUT", "/api/drop/selftest-2240", {}, DOC) != 401: return "a write without the key is not refused (401)"
    if live("GET", "/api/drop/selftest-2240", H) != 401: return "a read with the write key is not refused (401)"
    return ""

def main(check=False, revoke=False, call=None, dispatch=None, probe=None, gen=None, home=None, tok=None, wait=5, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    tok = B.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: B.http(m, B.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = probe or (lambda m, p, h=None, body=None: B.http(m, B.SITE + p, dict(h or {}, **{"User-Agent": "owner-script-2240"}), body)[0])
    st, d = cf("GET", ""); have = B.names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % B.PROJECT); return 1
    exists = NAME in have
    if revoke:
        if not exists: out("%s is not set: already revoked. Nothing changed." % NAME); return 0
        if check: out("CHECK: would delete the secret %s and redeploy (nobody can write any more). Nothing changed." % NAME); return 0
        out("Backup (secret names): %s" % _backup(home, have))
        st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: None}}}})
        if st != 200: out("Could not delete the secret. Nothing changed."); return 1
        ok = B.redeploy(dispatch or B.dispatch_deploy, None, wait, tries, out)
        out("%s deleted%s." % (NAME, "" if ok else " (REDEPLOY FAILED: redeploy production by hand: GitHub > Actions > the deploy workflow > Run workflow on main)")); return 0 if ok else 2
    if exists: out("%s already exists (its value cannot be read back). To replace it: run with --revoke, then again. Nothing changed." % NAME); return 1
    if "DOT_READ_KEY" not in have: out("DOT_READ_KEY (#2091) is not set: the Dot could not read the drop. Run tools/owner_scripts/2091_dot_read_key.py first. Nothing changed."); return 1
    if check:
        out("CHECK: the Pages project is readable, %s is missing, DOT_READ_KEY is set. Would: back up the secret names, create a fresh key, set it as a Pages secret, redeploy production, "
            "verify (write 200, delete 200, write without key 401, read with the write key 401) and print the key once. Nothing changed." % NAME); return 0
    out("Backup (secret names): %s" % _backup(home, have))
    key = (gen or newkey)()
    st, d = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: {"type": "secret_text", "value": key}}}}})
    if st != 200: out("Could not set the secret (HTTP %s%s). Nothing changed." % (st, B.err_text(d))); return 1
    if not B.redeploy(dispatch or B.dispatch_deploy, lambda: live("PUT", "/api/drop/selftest-2240", {"x-drop-key": key}, "selftest-2240") == 200, wait, tries, out):
        out("The secret is set but the redeploy did not finish. The key was NOT shown. Undo: python3 tools/owner_scripts/2240_drop_write_key.py --revoke (then run again)."); return 2
    bad = verify(live, key)
    if bad: out("VERIFY FAILED: %s. The key was NOT shown. Undo: python3 tools/owner_scripts/2240_drop_write_key.py --revoke" % bad); return 2
    out("Verified on the live site (synthetic test document written, deleted, refused without the key).")
    out("-" * 60); out("DROP_WRITE_KEY (shown ONCE; set it in the Factory's environment as DROP_WRITE_KEY):"); out(key); out("-" * 60)
    out("Not in Slack, not in a file, not in the repo. Undo / revoke: python3 tools/owner_scripts/2240_drop_write_key.py --revoke")
    return 0

def _backup(home, have):
    bk = Path(home or B.HOME) / "backups" / "2240_drop_write_key" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have), "note": "secret values cannot be read back"}), encoding="utf-8")
    return bk

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--revoke", action="store_true", help="delete the DROP_WRITE_KEY secret and redeploy")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))

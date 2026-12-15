#!/usr/bin/env python3
"""Owner script (#2240): create the private file drop's write key DROP_WRITE_KEY (a Pages secret of oren-game), redeploy (waits up to 15 min, one progress line a minute), verify,
and STORE the key itself for the Factory (user environment variable DROP_WRITE_KEY, plus the untracked repo-root .env when that file exists): one command, no paste, the key is NEVER printed
(only OK / the reason, and the last 4 characters). Agents never run it.
The Factory writes documents with this key (tools/runner/dot_drop.py); the Dot reads them with its own DOT_READ_KEY (#2091). The two keys are separate; the drop has no list route.
  --check   = dry run: only reads the Pages project (secret NAMES), changes NOTHING (no secret, no file, no deploy) and prints what it would do.
  --revoke  = delete the DROP_WRITE_KEY secret and redeploy: nobody can write any more, and the stored variable / .env line / marker are removed too (stored documents expire alone after 7 days; the undo of a normal run).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env.
Run from the repo root: python3 tools/owner_scripts/2240_drop_write_key.py [--check | --revoke]
Lesson of the first real run (5 Dec): the deploy succeeded but the old 5 min wait ran out, the key was never shown and was lost: now 15 min and the key is stored inside the run, never lost to a timeout.
After the run restart the factory (tools/owner_scripts/1881_restart_all.py) so running processes read the variable."""
import argparse, importlib.util, json, re, secrets, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_s = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)      # the same Cloudflare helpers (token, http, redeploy, backup): one tested copy
NAME = "DROP_WRITE_KEY"
SHAPE = re.compile(r"^dropw_[A-Za-z0-9_\-]{32,}$")
DOC = "synthetic self-test document (#2240), no real data"   # the worker answers 400 to an empty body

# ---- where the key is stored for the Factory: the user environment (Windows registry HKCU\Environment) + the untracked .env. Tests swap get/put/drop and env_path. ----
def reg_get(name=NAME):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k: return winreg.QueryValueEx(k, name)[0]
    except Exception: return None

def reg_set(value, name=NAME):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as k: winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    _broadcast()

def reg_del(name=NAME):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k: winreg.DeleteValue(k, name)
    except Exception: return
    _broadcast()

def _broadcast():
    try:
        import ctypes
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 5000, None)      # WM_SETTINGCHANGE: new processes see the variable
    except Exception: pass

def marker(home): return Path(home or B.HOME) / "drop_key_stored"          # a time stamp only, never the key: the owner to-do done check reads it

def env_line(path, key=None):
    """Set (key) or remove (None) the DROP_WRITE_KEY line of the .env file, only when the file exists. -> True when a line was written/removed."""
    try: lines = path.read_text(encoding="utf-8").splitlines()
    except OSError: return False
    keep = [l for l in lines if not re.match(r"\s*(?:export\s+)?%s\s*=" % NAME, l)]
    if key: keep.append("%s=%s" % (NAME, key))
    if keep == lines: return False
    path.write_text(chr(10).join(keep) + chr(10), encoding="utf-8"); return True

def store(key, home, get, put, env_path, out):
    """-> '' when stored and read back, else a short reason. Prints only the last 4 characters."""
    try: put(key)
    except Exception as e: return "could not write the user variable (%s)" % type(e).__name__
    if get() != key: return "the stored variable does not read back"
    env_line(env_path, key)
    m = marker(home); m.parent.mkdir(parents=True, exist_ok=True); m.write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
    out("Stored for the Factory as the user variable %s%s (ends ...%s). Never printed." % (NAME, " and in .env" if env_path.exists() else "", key[-4:])); return ""

def unstore(home, drop, env_path, out):
    drop(); env_line(env_path, None)
    try: marker(home).unlink()
    except OSError: pass
    out("Stored variable, .env line and marker removed.")

def newkey(): return "dropw_" + secrets.token_urlsafe(36)

def verify(live, key):
    """Live proof, key sent only in a header. -> '' when it holds, else a short reason (never the key)."""
    H = {"x-drop-key": key}
    if live("PUT", "/api/drop/selftest-2240", dict(H, **{"content-type": "text/plain"}), DOC) != 200: return "a write with the key is not 200"
    if live("DELETE", "/api/drop/selftest-2240", H) != 200: return "the delete with the key is not 200"
    if live("PUT", "/api/drop/selftest-2240", {}, DOC) != 401: return "a write without the key is not refused (401)"
    if live("GET", "/api/drop/selftest-2240", H) != 401: return "a read with the write key is not refused (401)"
    return ""

def main(check=False, revoke=False, call=None, dispatch=None, probe=None, gen=None, home=None, tok=None, wait=5, tries=180, out=print, get=reg_get, put=reg_set, drop=reg_del, env_path=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    env_path = Path(env_path) if env_path else B.ENV
    tok = B.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: B.http(m, B.API + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    live = probe or (lambda m, p, h=None, body=None: B.http(m, B.SITE + p, dict(h or {}, **{"User-Agent": "owner-script-2240"}), body)[0])
    st, d = cf("GET", ""); have = B.names_of(d) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % B.PROJECT); return 1
    exists = NAME in have
    if revoke:
        has_local = get() is not None or marker(home).exists()
        if not exists and not has_local: out("%s is not set: already revoked. Nothing changed." % NAME); return 0
        if check: out("CHECK: would delete the secret %s%s, redeploy, and remove the stored variable / .env line / marker. Nothing changed." % (NAME, "" if exists else " (not set on the server)")); return 0
        if not exists: unstore(home, drop, env_path, out); return 0
        out("Backup (secret names): %s" % _backup(home, have))
        st, _ = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: None}}}})
        if st != 200: out("Could not delete the secret. Nothing changed."); return 1
        ok = B.redeploy(dispatch or B.dispatch_deploy, None, wait, tries, out)
        unstore(home, drop, env_path, out)
        out("%s deleted%s." % (NAME, "" if ok else " (REDEPLOY FAILED: redeploy production by hand: GitHub > Actions > the deploy workflow > Run workflow on main)")); return 0 if ok else 2
    if exists: out("%s already exists (its value cannot be read back). To replace it: run with --revoke, then again. Nothing changed." % NAME); return 1
    if "DOT_READ_KEY" not in have: out("DOT_READ_KEY (#2091) is not set: the Dot could not read the drop. Run tools/owner_scripts/2091_dot_read_key.py first. Nothing changed."); return 1
    if check:
        out("CHECK: the Pages project is readable, %s is missing, DOT_READ_KEY is set. Would: back up the secret names, create a fresh key, set it as a Pages secret, redeploy production, "
            "verify (write 200, delete 200, write without key 401, read with the write key 401) and store the key as the user variable %s%s (never printed). Nothing changed." % (NAME, NAME, " and in .env" if env_path.exists() else "")); return 0
    out("Backup (secret names): %s" % _backup(home, have))
    key = (gen or newkey)()
    st, d = cf("PATCH", "", {"deployment_configs": {"production": {"env_vars": {NAME: {"type": "secret_text", "value": key}}}}})
    if st != 200: out("Could not set the secret (HTTP %s%s). Nothing changed." % (st, B.err_text(d))); return 1
    if not B.redeploy(dispatch or B.dispatch_deploy, lambda: live("PUT", "/api/drop/selftest-2240", {"x-drop-key": key}, "selftest-2240") == 200, wait, tries, out):
        out("The secret is set but the redeploy did not finish. The key was NOT stored. Undo: " + _py.cmd("tools/owner_scripts/2240_drop_write_key.py --revoke") + " (then run again)."); return 2
    bad = verify(live, key)
    if bad: out(("VERIFY FAILED: %s. The key was NOT stored. Undo: " + _py.cmd("tools/owner_scripts/2240_drop_write_key.py --revoke") + "") % bad); return 2
    out("Verified on the live site (synthetic test document written, deleted, refused without the key).")
    bad = store(key, home, get, put, env_path, out)
    if bad:
        out(("STORE FAILED: %s. The key is lost (never printed). Undo: " + _py.cmd("tools/owner_scripts/2240_drop_write_key.py --revoke") + ", then run again.") % bad); return 2
    bad = verify(live, get())
    if bad: out(("The stored value fails the live test: %s. Undo: " + _py.cmd("tools/owner_scripts/2240_drop_write_key.py --revoke") + "") % bad); return 2
    out("OK: the drop key is made, live-tested and stored. Restart the factory so running processes read it: " + _py.cmd("tools/owner_scripts/1881_restart_all.py") + "")
    out("Undo / revoke: " + _py.cmd("tools/owner_scripts/2240_drop_write_key.py --revoke") + " (also removes the stored variable)")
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
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, revoke=a.revoke))

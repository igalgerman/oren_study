#!/usr/bin/env python3
"""Owner script (#5709): remove what the console no longer uses, after the #5709 change is live. Agents never run it (it touches a secret and deletes something that cannot be brought back).
It: checks that the live console runs the new version (else it stops), writes a backup outside the repo (console.json, the secret NAMES, the list of site copies), deletes the unused secret CONSOLE_ANSWER_KEY
from the console's own Pages project, takes the three unused fields (answer_key, old_read_key, old_push_key) out of your local console.json, and deletes the OLDER copies of the console site that
Cloudflare keeps (every deployment made before the live one). The live site, its database, your sign-in and your notifications are not touched. No key is printed.
  CANNOT BE UNDONE: the deleted older copies. Going back to an older version is then done from GitHub (revert and deploy), not in the Cloudflare dashboard.
  Undo of the rest: copy the backed-up console.json back (the path is printed). The secret is not needed by the live version.
  --check = dry run: only reads, changes NOTHING and prints what it would do. A second run finishes what a first one left, and says "Already done" when nothing is left.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit) in the environment or in <repo>/.env.
Run: python3 tools/owner_scripts/5709_console_cleanup.py [--check]"""
import argparse, importlib.util, json, os, shutil, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner3730", HERE / "3730_console_project.py")
C = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(C)     # the console's own project: name, API address, console.json reader and writer
K = C.K                                                                     # the shared Cloudflare helpers (token, http, names_of)

SECRET = "CONSOLE_ANSWER_KEY"
FIELDS = ("answer_key", "old_read_key", "old_push_key")
PROJECT = "/pages/projects/" + C.NAME
ME = "tools/owner_scripts/5709_console_cleanup.py"
PER = 25                                                                    # the most deployments one page of the API gives

def copies(cf):
    """-> every deployment of the project (all pages), or None when the list cannot be read."""
    rows, page = [], 1
    while page <= 100:
        st, d = cf("GET", f"{PROJECT}/deployments?per_page={PER}&page={page}")
        if st == 400 and page > 1: return rows                              # past the last page
        if st != 200 or not isinstance((d or {}).get("result"), list): return None
        rows += d["result"]
        if len(d["result"]) < PER or page >= int((d.get("result_info") or {}).get("total_pages") or 101): return rows
        page += 1
    return None

def older(rows, live):
    """The deployments made before the live one. A newer one (a deploy that runs now) stays. -> list, or None when the live one is not in the list."""
    me = next((r for r in rows if r.get("id") == live), None)
    if not me or not me.get("created_on"): return None
    return [r for r in rows if r.get("id") and r["id"] != live and r.get("created_on") and r["created_on"] < me["created_on"]]

def live_id(d): return (((d or {}).get("result") or {}).get("canonical_deployment") or {}).get("id") or ""

def backup(home, conf, have, rows):
    bk = Path(home or K.HOME) / "backups" / "5709_console_cleanup" / time.strftime("%Y%m%d-%H%M%S")
    bk.mkdir(parents=True, exist_ok=True)
    if Path(conf).is_file():
        shutil.copy2(conf, bk / "console.json")
        try: os.chmod(bk / "console.json", 0o600)
        except OSError: pass
    (bk / "before.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have), "deployments_before": [{k: r.get(k) for k in ("id", "created_on", "url")} for r in rows]}), encoding="utf-8")
    return bk

def main(check=False, call=None, probe=None, home=None, tok=None, conf=None, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (run it again).
    call(method, path, body) -> (status, json) is the Cloudflare API (path after /accounts/<id>); probe(url) -> the status of the removed copy route on that site, asked with no key: 404 = the new version."""
    conf = Path(conf or C.CONF)
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: K.http(m, C.CF + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    ask = probe or (lambda u: K.http("POST", u + "/api/console/import", {"User-Agent": "owner-script-5709", "Content-Type": "application/json"}, {})[0])
    st, d = cf("GET", PROJECT)
    have, live = (K.names_of(d), live_id(d)) if st == 200 else (None, "")
    sub = ((d or {}).get("result") or {}).get("subdomain") if have is not None else None
    if not sub or not live: out("Cannot read the Pages project %s (HTTP %s: token or access). Nothing changed." % (C.NAME, st)); return 1
    url = "https://" + sub
    code = ask(url)
    if code != 404: out("The new console version is not live yet at %s (HTTP %s). Run this again after the console deploy. Nothing changed." % (url, code)); return 1
    rows = copies(cf); old = older(rows, live) if rows is not None else None
    if old is None: out("Cannot read the list of site copies. Nothing changed."); return 1
    c = C.load_conf(conf)
    if c is None and conf.exists(): out("Cannot read %s. Nothing changed." % conf); return 1
    mine = [f for f in FIELDS if f in (c or {})]
    if SECRET not in have and not mine and not old: out("Already done: no unused secret, no unused field, no older copy. Nothing changed."); return 0
    if check:
        out("CHECK: would back up console.json and the lists, delete the secret %s (%s), take %s out of console.json, and delete %d older copies of the console site for good (the live one stays). Nothing changed."
            % (SECRET, "there" if SECRET in have else "already gone", ", ".join(mine) or "nothing", len(old))); return 0
    out("Backup: %s" % backup(home, conf, have, rows))
    if SECRET in have:
        st, _ = cf("PATCH", PROJECT, {"deployment_configs": {"production": {"env_vars": {SECRET: None}}}})
        if st != 200: out("Could not delete the secret %s (HTTP %s). Nothing changed." % (SECRET, st)); return 1
        out("The secret %s is deleted from the site." % SECRET)
    if mine:
        C.save_conf(conf, {k: v for k, v in c.items() if k not in FIELDS}); out("Taken out of console.json: %s." % ", ".join(mine))
    st, d = cf("GET", PROJECT)
    if st != 200 or live_id(d) != live: out("The live version changed meanwhile, so no copy was deleted. Run this again: %s" % _py.cmd(ME)); return 2
    left = [r["id"] for r in old if cf("DELETE", f"{PROJECT}/deployments/{r['id']}?force=true")[0] not in (200, 404)]
    out("Older copies deleted: %d of %d." % (len(old) - len(left), len(old)))
    code = ask(url)
    if code != 404: out("The live console did not answer as expected (HTTP %s). Open %s/console and look; tell the inspector if it does not load." % (code, url)); return 2
    if left: out("%d copies could not be deleted. Run this again: %s" % (len(left), _py.cmd(ME))); return 2
    out("Done. The live console works as before. Undo of the local file: copy the backed-up console.json back to %s. The deleted copies cannot be brought back." % conf)
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))

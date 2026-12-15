#!/usr/bin/env python3
"""Owner script (#3730): give the console its OWN Cloudflare Pages site (project sw-factory, address sw-factory.pages.dev) and its own D1 database, off the game site. Agents never run it (it sets secrets).
It: makes the Pages project and the D1 database (an existing one is reused), makes every machine key itself (push, read for scripts, answer, factory read, journal read and add, sign, VAPID; never printed),
binds the database, sets the keys as Pages secrets, starts the console deploy (.github/workflows/console-deploy.yml), waits until the new address answers, and ONLY THEN writes the new url and keys into your
local console.json (the old url and keys stay there as old_url / old_read_key / old_push_key; the watchdog then pushes to the new site and still relays answers given on the old one). It then prints the Hebrew steps that are left for you: open the new address on the phone, add it to the home screen, turn notifications on there (the old subscription cannot move: new keys, new database), and point the Claude chat connector at the new address. Last, it copies the old questions, to-dos and updates over once
(tools/runner/console_copy.py; a second run copies nothing twice). The old site keeps working (it is removed in a later task). Login and the GitHub hook secret are NOT set here (next tasks).
A project name that is taken: the Pages address then gets a short suffix; the real address is printed and written, nothing else changes.
  --check = dry run: only READS (the Pages project, the database, console.json); changes NOTHING (no project, no secret, no file) and prints what it would do.
  --undo  = put the backed-up console.json back (the watchdog pushes to the old site again). The new project and database are left in place (deleting them is irreversible: do it in the Cloudflare dashboard if you want).
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit, D1:Edit) in the environment or in <repo>/.env, and a GitHub login (gh auth login) to start the deploy.
Run from the repo root: python3 tools/owner_scripts/3730_console_project.py [--check | --undo]"""
import argparse, base64, importlib.util, json, os, secrets, shutil, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner2091", HERE / "2091_dot_read_key.py")
K = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(K)     # the same Cloudflare helpers (token, http, redeploy)

NAME = "sw-factory"
ME = "tools/owner_scripts/3730_console_project.py"
ACC = K.ACC
CF = f"https://api.cloudflare.com/client/v4/accounts/{ACC}"
CONF = Path(os.environ.get("OREN_CONSOLE_JSON") or "~/.oren/console.json").expanduser()
# secret name -> console.json field (None = only a secret on the site, not kept locally)
KEYS = {"CONSOLE_PUSH_KEY": "push_key", "CONSOLE_READ_KEY": "read_key", "CONSOLE_ANSWER_KEY": "answer_key", "FACTORY_READ_KEY": "factory_key",
        "JOURNAL_READ_KEY": "journal_read_key", "JOURNAL_ADD_KEY": "journal_add_key", "CONSOLE_SIGN_KEY": None}
VAPID = ("VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY")

def keypair():
    """-> {"VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"} (needs the python package `cryptography`; ImportError if it is missing)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1()); n = k.public_key().public_numbers()
    u = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    return {"VAPID_PUBLIC_KEY": u(b"\x04" + n.x.to_bytes(32, "big") + n.y.to_bytes(32, "big")), "VAPID_PRIVATE_KEY": u(k.private_numbers().private_value.to_bytes(32, "big"))}

def load_conf(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def switched(c): return bool(c and c.get("old_url") and c.get("url") and c["old_url"].rstrip("/") != c["url"].rstrip("/"))

def backup(home, conf_path, c, note):
    bk = Path(home or K.HOME) / "backups" / "3730_console_project" / time.strftime("%Y%m%d-%H%M%S")
    bk.mkdir(parents=True, exist_ok=True)
    if Path(conf_path).is_file(): shutil.copy2(conf_path, bk / "console.json")
    (bk / "note.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "note": note}), encoding="utf-8")
    return bk

def save_conf(path, c):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
    try: os.chmod(tmp, 0o600)
    except OSError: pass
    os.replace(tmp, p)

def latest_backup(home):
    d = Path(home or K.HOME) / "backups" / "3730_console_project"
    runs = sorted(x for x in d.glob("*") if (x / "console.json").is_file()) if d.is_dir() else []
    return runs[-1] / "console.json" if runs else None

def main(check=False, undo=False, call=None, probe=None, dispatch=None, gen=None, vapid=None, copy=None, home=None, tok=None, conf=None, wait=10, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed).
    call(method, path, body) -> (status, json) is the Cloudflare API (path after /accounts/<id>), probe(url, key) -> status the new address, copy(conf) -> (rc, text) the one-time copy."""
    conf = Path(conf or CONF)
    c = load_conf(conf)
    if undo:
        bk = latest_backup(home)
        if not bk: out("No backup of console.json found: nothing to restore. Nothing changed."); return 1
        if check: out("CHECK: would put %s back as console.json (the watchdog pushes to the old site again). Nothing changed." % bk); return 0
        shutil.copy2(bk, conf); out("console.json is back as before (from %s). The new project and database are left in place. Run the script again to switch again." % bk); return 0
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    if not c or not c.get("url") or not c.get("read_key"): out("console.json has no url / read_key (the old console): nothing to copy from and nothing to keep. Nothing changed."); return 1
    cf = call or (lambda m, p, b=None: K.http(m, CF + p, {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, b))
    st, pj = cf("GET", f"/pages/projects/{NAME}")
    if st not in (200, 404): out("Cannot read the Pages projects (HTTP %s: token or access). Nothing changed." % st); return 1
    st2, dbl = cf("GET", f"/d1/database?name={NAME}")
    if st2 != 200: out("Cannot read the D1 databases (HTTP %s: the token needs D1:Edit). Nothing changed." % st2); return 1
    dbs = [x for x in (dbl.get("result") or []) if x.get("name") == NAME]
    have_proj = st == 200
    if switched(c) and have_proj and dbs: out("Already done: console.json points to %s (old site kept as old_url). Nothing changed." % c["url"]); return 0
    if check:
        out("CHECK: the Pages project %s is %s, the database %s is %s, console.json is the old console (%s)." % (NAME, "there" if have_proj else "missing", NAME, "there" if dbs else "missing", "not yet switched"))
        out("CHECK: would back up console.json, %s, make the keys (not shown), bind the database, set the secrets, start the console deploy, wait for the new address, "
            "write the new url and keys into console.json (old url and read key kept), and copy the old questions, to-dos and updates once. Nothing changed." % ("create the project and the database" if not (have_proj or dbs) else "reuse what exists and create what is missing")); return 0
    try: pair = (vapid or keypair)()
    except ImportError: out("The python package 'cryptography' is missing (pip install cryptography): needed for the notification keys. Nothing changed."); return 1
    bk = backup(home, conf, c, "console.json before the switch to the console's own site"); out("Backup (console.json): %s" % bk)
    if not have_proj:
        st, d = cf("POST", "/pages/projects", {"name": NAME, "production_branch": "main"})
        if st != 200: out("Could not create the Pages project (HTTP %s%s). Nothing else was changed." % (st, K.err_text(d))); return 1
        pj = d
    sub = (((pj or {}).get("result") or {}).get("subdomain") or "").strip()
    if not sub: out("The Pages project has no address (subdomain). Nothing more was done; run again."); return 1
    url = "https://" + sub
    if not dbs:
        st, d = cf("POST", "/d1/database", {"name": NAME})
        if st != 200 or not (d.get("result") or {}).get("uuid"): out("Could not create the database (HTTP %s%s). The Pages project %s exists; run again." % (st, K.err_text(d), NAME)); return 1
        dbs = [d["result"]]
    dbid = dbs[0].get("uuid") or dbs[0].get("id")
    new = {n: "ck_" + secrets.token_urlsafe(36) for n in KEYS} if gen is None else gen()
    env = {n: {"type": "secret_text", "value": v} for n, v in {**new, **pair}.items()}
    st, d = cf("PATCH", f"/pages/projects/{NAME}", {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": dbid}}, "env_vars": env}}}); env = None
    if st != 200: out("Could not bind the database / set the secrets (HTTP %s%s). console.json is unchanged (the old site still works); run again." % (st, K.err_text(d))); return 1
    live = probe or (lambda u, k: K.http("GET", u.rstrip("/") + "/api/console/cmds?queued=1", {"x-console-key": k, "User-Agent": "owner-script-3730"})[0])
    if not K.redeploy(dispatch or dispatch_console_deploy, lambda: live(url, new["CONSOLE_READ_KEY"]) == 200, wait, tries, out):
        out("The new site is not up yet; console.json is unchanged (the old site still works). Run the script again (it reuses the project and database)."); return 2
    c2 = dict(c); c2.setdefault("old_url", c["url"]); c2.setdefault("old_read_key", c["read_key"])
    if c.get("push_key"): c2.setdefault("old_push_key", c["push_key"])     # the watchdog still relays answers given on the old site and posts their merge receipts there
    c2["url"] = url
    for n, f in KEYS.items():
        if f: c2[f] = new[n]
    save_conf(conf, c2); new = None
    out("The new console site is live at %s and console.json now points to it (the watchdog pushes there from its next tick)." % url)
    rc, text = (copy or default_copy)(c2)
    out(text)
    if rc: out("The one-time copy did not finish: run %s again (a second run copies nothing twice)." % _py.cmd("tools/runner/console_copy.py"))
    out("מה נשאר לעשות אצלך (כרטיס ברשימת המשימות נסגר לבד כשההתראות פועלות באתר החדש):")
    out("  1. בטלפון: לפתוח את %s, להוסיף למסך הבית וללחוץ על כפתור ההתראות (ההתראות הישנות לא עוברות לאתר החדש)." % url)
    out("  2. בצ'אט של Claude: להחליף את מחבר הקונסולה לכתובת %s/mcp." % url)
    out("  עד אז תשובות שניתנו באתר הישן עדיין מגיעות (המערכת קוראת גם אותו), אבל שאלות חדשות והתראות מופיעות רק באתר החדש.")
    out("Check later: %s  (the new address answers /api/console/now with fresh data, the old one still answers)." % _py.cmd("tools/runner/console_copy.py --live"))
    out("Done. Undo: " + _py.cmd(ME + " --undo") + " (puts the old console.json back).")
    return 0 if not rc else 2

def default_copy(c):
    sys.path.insert(0, str(HERE.parent / "runner")); sys.path.insert(0, str(HERE.parent))
    import console_copy as CC
    rc, r = CC.copy(c)
    return rc, ("Copied once: %d questions, %d updates, %d to-dos." % (r["questions"], r["notices"], r["todos"])) if rc == 0 else ("Not copied: " + r)

def dispatch_console_deploy():
    """Start .github/workflows/console-deploy.yml on main (the one GitHub write; body is only the ref, #2230). -> (status, json)."""
    sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
    import _deploy_dispatch
    return _deploy_dispatch.dispatch_deploy(K.http, workflow="console-deploy.yml", project="infra")

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="put the backed-up console.json back")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

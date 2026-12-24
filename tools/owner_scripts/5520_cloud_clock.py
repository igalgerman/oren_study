#!/usr/bin/env python3
"""Owner script (#5520): give the "factory machine is silent" alarm its own clock outside every machine. Agents never run it (it sets secrets).
It makes one free Cloudflare Worker, factory-clock (tools/console/clock_worker.js), with a cron trigger every 5 minutes that calls the console route
/api/console/pc-watch: when the factory pushed nothing for 30 min the owner gets one phone notification, and one more when it is back. The key between them
is random, made here, set as a secret on both sides and never printed. Backup first: the variable NAMES before the change, outside the repo.
  --check = dry run: only reads (the Pages project names, the Workers list), changes NOTHING and prints what it would do.
  --undo  = delete the Worker and the secret, and redeploy the console.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages:Edit, Workers Scripts:Edit) in the environment or in <repo>/.env,
and a GitHub login (gh auth login) to start the console deploy.
Run from the repo root: python3 tools/owner_scripts/5520_cloud_clock.py [--check | --undo]"""
import argparse, importlib.util, json, secrets, sys, time, urllib.error, urllib.request, uuid
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print
_spec = importlib.util.spec_from_file_location("owner2091", HERE / "2091_dot_read_key.py")
K = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(K)     # the same Cloudflare helpers (token, names_of, redeploy)

_spec = importlib.util.spec_from_file_location("owner3730", HERE / "3730_console_project.py")
S = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(S)
PROJECT = S.NAME      # the console's own Pages project, named in the one script that made it
WORKER = "factory-clock"
NAME = "CONSOLE_CLOCK_KEY"
CRON = "*/5 * * * *"
ME = "tools/owner_scripts/5520_cloud_clock.py"
MANUAL = "GitHub > Actions > console-deploy > Run workflow on main"

def api(tok):
    base = f"https://api.cloudflare.com/client/v4/accounts/{K.ACC}"
    def call(method, path, body=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request(base + path, method=method, data=data, headers={"Authorization": "Bearer " + tok, "Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            try: return e.code, json.loads(e.read().decode() or "{}")
            except ValueError: return e.code, {}
        except Exception: return 0, {}
    return call

def ring(url, key):
    """One call of the route as the Worker makes it -> HTTP status (0 = no answer)."""
    req = urllib.request.Request(url, method="POST", headers={"x-console-key": key, "User-Agent": "owner-script-5520"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception: return 0

def upload(url, key):
    """-> (body, content type) of the Worker upload: the module plus its two bindings."""
    meta = {"main_module": "clock_worker.js", "compatibility_date": "2026-01-01", "compatibility_flags": ["global_fetch_strictly_public"],
            "bindings": [{"type": "plain_text", "name": "URL", "text": url}, {"type": "secret_text", "name": "CLOCK_KEY", "text": key}]}
    js = (HERE.parent / "console" / "clock_worker.js").read_bytes()
    b = "----clock" + uuid.uuid4().hex; out = b""
    for name, fn, ct, data in (("metadata", None, "application/json", json.dumps(meta).encode()), ("clock_worker.js", "clock_worker.js", "application/javascript+module", js)):
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{name}\"".encode() + (f"; filename=\"{fn}\"".encode() if fn else b"")
        out += f"\r\nContent-Type: {ct}\r\n\r\n".encode() + data + b"\r\n"
    return out + f"--{b}--\r\n".encode(), "multipart/form-data; boundary=" + b

def dispatch_console():
    import _deploy_dispatch
    return _deploy_dispatch.dispatch_deploy(K.http, workflow="console-deploy.yml", project="infra")

def deploy(dispatch, ready, wait, tries, out):
    """A Pages secret is live only after a new deployment. ready() -> True when live (None = do not wait). -> bool."""
    st, _ = dispatch()
    if st != 204: out("Could not start the console deploy. Do ONE step by hand: %s." % MANUAL); return False
    if ready is None: return True
    out("Console deploy started; waiting for it to go live (about 3 minutes).")
    for _i in range(tries):
        if ready(): return True
        time.sleep(wait)
    out("The deploy did not go live in time. Check %s." % MANUAL); return False

def backup(home, have):
    bk = Path(home or K.HOME) / "backups" / "5520_cloud_clock" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "variable_names_before": sorted(have)}), encoding="utf-8")
    return bk

def main(check=False, undo=False, call=None, probe=None, dispatch=None, gen=None, home=None, tok=None, wait=10, tries=60, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    tok = K.token() if tok is None else tok
    if not tok: out("No CLOUDFLARE_API_TOKEN (environment or .env). Nothing changed."); return 1
    cf = call or api(tok)
    st, pj = cf("GET", f"/pages/projects/{PROJECT}")
    have = K.names_of(pj) if st == 200 else None
    if have is None: out("Cannot read the Pages project %s (token or access). Nothing changed." % PROJECT); return 1
    st, d = cf("GET", "/workers/scripts")
    if st != 200: out("The token cannot read Workers (HTTP %s): add the permission 'Workers Scripts: Edit' to it, then run again. Nothing changed." % st); return 1
    made = any(x.get("id") == WORKER for x in (d or {}).get("result") or [])
    url = "https://%s/api/console/pc-watch" % ((pj.get("result") or {}).get("subdomain") or PROJECT + ".pages.dev")
    undo_cmd = _py.cmd(ME + " --undo")
    if undo and not made and NAME not in have: out("Nothing is set up: already off. Nothing changed."); return 0
    if not undo and made and NAME in have: out("The clock is already set up (to renew its key: --undo, then run again). Nothing changed."); return 0
    if check:
        out("CHECK: would %s and redeploy the console. Nothing changed." % ("delete the Worker %s and the secret %s" % (WORKER, NAME) if undo else
            "set the secret %s (random, not shown) and make the Worker %s with a timer (%s)" % (NAME, WORKER, CRON))); return 0
    out("Backup (variable names): %s" % backup(home, have))
    def secret(value): return cf("PATCH", f"/pages/projects/{PROJECT}", {"deployment_configs": {"production": {"env_vars": {NAME: value}}}})[0]
    if undo:
        if made and cf("DELETE", f"/workers/scripts/{WORKER}")[0] != 200: out("Could not delete the Worker. Nothing changed."); return 1
        if NAME in have and secret(None) != 200: out("The Worker is deleted, the secret is not: run --undo again."); return 2
        if not deploy(dispatch or dispatch_console, None, wait, tries, out): return 2
        out("Done: the outside clock is off."); return 0
    key = (gen or (lambda: "clk5520_" + secrets.token_urlsafe(48)))()
    if secret({"type": "secret_text", "value": key}) != 200: out("Could not set the secret. Nothing changed."); return 1
    body, ctype = upload(url, key)
    if cf("PUT", f"/workers/scripts/{WORKER}", raw=body, ctype=ctype)[0] != 200: out("Could not make the Worker. Undo: " + undo_cmd); return 2
    if cf("PUT", f"/workers/scripts/{WORKER}/schedules", [{"cron": CRON}])[0] != 200: out("Could not set the Worker's timer. Undo: " + undo_cmd); return 2
    live = probe or ring
    if not deploy(dispatch or dispatch_console, lambda: live(url, key) == 200, wait, tries, out):
        out("Set, but not proven: the console did not accept the key yet. Undo: " + undo_cmd); return 2
    out("Done: the console is checked every 5 minutes from outside. Undo: " + undo_cmd)
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="delete the Worker and the secret")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

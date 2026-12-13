#!/usr/bin/env python3
"""#3730 deploy the console's own Pages site (project sw-factory, D1 database sw-factory). Separate from the game deploy (the game folder's own deploy script).
Steps: build the console worker (make_console_worker.py) -> apply the console migrations to ITS database (CREATE ... IF NOT EXISTS, safe each time)
-> upload the worker as a Pages deployment. The project and the database are made once by the owner script (tools/owner_scripts/3730_console_project.py);
until then this is a green no-op ("not set up yet"). It never touches the game project or the game database: the names come from CONSOLE_PROJECT / CONSOLE_DB
(default sw-factory) and a name that is the game's (oren-game) is refused. Env: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (optional), DEPLOY_ENABLED (repo switch, must be 1).
Prints one line, never a key. Exit 0 = deployed or nothing to do, 1 = failed."""
import json, os, sys, urllib.error, urllib.request, uuid
from pathlib import Path
HERE = Path(__file__).resolve().parent
ACC_DEFAULT = "4c3b50ff49c164a76d735099e5d0e932"
GAME = {"oren-game", "oren-game-db"}

def api(token, account):
    base = f"https://api.cloudflare.com/client/v4/accounts/{account}"
    def call(method, path, body=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request(base + path, method=method, data=data, headers={"Authorization": "Bearer " + token, "Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            try: return e.code, json.loads(e.read().decode() or "{}")
            except ValueError: return e.code, {}
        except Exception: return 0, {}
    return call

def multipart(parts):
    """parts: [(name, filename|None, content-type|None, bytes)] -> (body, content-type)."""
    b = "----console" + uuid.uuid4().hex; out = b""
    for name, fn, ct, data in parts:
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{name}\"".encode() + (f"; filename=\"{fn}\"".encode() if fn else b"") + b"\r\n"
        if ct: out += f"Content-Type: {ct}\r\n".encode()
        out += b"\r\n" + data + b"\r\n"
    return out + f"--{b}--\r\n".encode(), "multipart/form-data; boundary=" + b

def build_worker():
    """-> the bytes of the console worker (make_console_worker.py, read in this process)."""
    sys.path.insert(0, str(HERE))
    import make_console_worker
    return make_console_worker.build().encode("utf-8")

def main(env=None, call=None, build=None, out=print):
    env = os.environ if env is None else env
    project, dbname = env.get("CONSOLE_PROJECT") or "sw-factory", env.get("CONSOLE_DB") or "sw-factory"
    if project in GAME or dbname in GAME: out("STOPPED: that is the game's project or database, never the console's"); return 1
    if env.get("DEPLOY_ENABLED") != "1": out("STOPPED: deploy is off in this repo (DEPLOY_ENABLED is not 1), nothing deployed"); return 0
    tok = (env.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if not tok and call is None: out("no CLOUDFLARE_API_TOKEN: nothing deployed"); return 0
    cf = call or api(tok, env.get("CLOUDFLARE_ACCOUNT_ID") or ACC_DEFAULT)
    st, pd = cf("GET", f"/pages/projects/{project}")
    if st == 404: out(f"console site not set up yet (project {project} does not exist): nothing to deploy. The owner script 3730_console_project.py makes it."); return 0
    if st != 200: out(f"STOPPED: cannot read the project {project} (HTTP {st}), nothing deployed"); return 1
    st, d = cf("GET", f"/d1/database?name={dbname}")
    dbs = [x for x in ((d or {}).get("result") or []) if x.get("name") == dbname] if st == 200 else []
    if not dbs: out(f"STOPPED: database {dbname} not found, nothing deployed"); return 1
    dbid = dbs[0]["uuid"]
    bound = (((pd or {}).get("result") or {}).get("deployment_configs") or {}).get("production", {}).get("d1_databases", {}).get("DB", {}).get("id")
    if bound != dbid: out(f"STOPPED: the project {project} is not bound to its own database {dbname}, nothing deployed"); return 1
    js = (build or build_worker)()
    for m in sorted((HERE / "migrations").glob("*.sql")):     # every migration is CREATE ... IF NOT EXISTS (#869)
        st, _ = cf("POST", f"/d1/database/{dbid}/query", {"sql": m.read_text(encoding="utf-8")})
        if st != 200: out(f"STOPPED: migration {m.name} failed (HTTP {st}), nothing deployed"); return 1
    body, ct = multipart([("manifest", None, None, b"{}"), ("branch", None, None, b"main"), ("_worker.js", "_worker.js", "application/javascript+module", js)])
    st, d = cf("POST", f"/pages/projects/{project}/deployments", raw=body, ctype=ct)
    if st != 200 or not (d or {}).get("success"): out(f"STOPPED: the upload failed (HTTP {st}): {((d or {}).get('errors') or [{}])[0].get('message', '')[:150]}"); return 1
    out("ok " + str((d.get("result") or {}).get("url") or project)); return 0

if __name__ == "__main__": sys.exit(main())

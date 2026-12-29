#!/usr/bin/env python3
"""#1374 (#796 part C): the database export and the row counts around the repo switch. ONE command, run it before the flip and again after:
  python3 tools/split/db_export.py        needs env CLOUDFLARE_API_TOKEN (read access is enough); CLOUDFLARE_ACCOUNT_ID optional
The first run writes the export and a record of the row counts of EVERY table (saves, voice and the rest) to the private data folder
(OREN_HOME, default ~/.oren, as tools/playlog.py): <home>/dbexport/<utc time>/export.sql + counts.json. Never inside a repo (refused).
Every later run compares with the newest record: a table with FEWER rows (or gone), or a different database (the one found by name is not the
one bound to the Pages project, or not the one of the record) = failed, nothing new is recorded. More rows is fine (the kid keeps playing).
Read only towards the database: only GETs, SELECT queries and the Cloudflare export call (which does not change anything). Nothing is posted
anywhere; it prints ONE line: `OK`, or `FAILED <table>` (also `FAILED database`, `FAILED folder`, `FAILED api`). Never an id, never a number.
Restoring or changing the database is not done here."""
import json, os, sys, time, urllib.request
from pathlib import Path

UA = {"user-agent": "oren-deploy-smoke"}                 # #1378: own copy of the game CI's call, INFRA never imports the game's deploy_ci.py (#797)

def _cf(path, token, method="GET", body=None, env=None):
    """The Cloudflare account API (env CF_API, CLOUDFLARE_ACCOUNT_ID of the env given, else os.environ); same call as the game's deploy_ci._cf."""
    env = os.environ if env is None else env
    h = dict(UA, **({"authorization": "Bearer " + token} if token else {}), **({"content-type": "application/json"} if body is not None else {}))
    base = env.get("CF_API", "https://api.cloudflare.com/client/v4")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}/accounts/{env.get('CLOUDFLARE_ACCOUNT_ID', '4c3b50ff49c164a76d735099e5d0e932')}{path}", data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

DB_NAME, PROJECT = "oren-game", "oren-game"

class Failed(Exception):
    """A failure with the one word to print."""

def default_cf(env):
    """-> cf(method, path, body): the Cloudflare account API (_cf: token, account id, 30 s timeout)."""
    def cf(method, path, body=None):
        return _cf(path, env.get("CLOUDFLARE_API_TOKEN", ""), method=method, body=body, env=env)
    return cf

def default_fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r: return r.read()

def private_dir(home):
    """<home>/dbexport; refused when it would be inside a git checkout (any existing parent holds a .git)."""
    d = Path(home).expanduser().resolve() / "dbexport"
    for p in [d, *d.parents]:
        if (p / ".git").exists(): raise Failed("folder")
    return d

def last_record(d):
    """-> (folder, record) of the newest recorded run, or (None, None)."""
    for f in sorted((p for p in d.glob("2*") if (p / "counts.json").is_file()), reverse=True):
        try: return f, json.loads((f / "counts.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): raise Failed("database")
    return None, None

def database(cf):
    """-> the id of the database found by exact name, only when it is the one the Pages project has bound (deploy.sh's rule, #815)."""
    found = next((x.get("uuid", "") for x in (cf("GET", "/d1/database?name=" + DB_NAME).get("result") or []) if x.get("name") == DB_NAME), "")
    cfg = ((cf("GET", "/pages/projects/" + PROJECT).get("result") or {}).get("deployment_configs") or {}).get("production") or {}
    bound = ((cfg.get("d1_databases") or {}).get("DB") or {}).get("id", "")
    if not found or found != bound: raise Failed("database")
    return found

def select(cf, db, sql):
    assert sql.lstrip().upper().startswith("SELECT")        # read only: nothing else is ever sent
    r = cf("POST", f"/d1/database/{db}/query", {"sql": sql}).get("result") or [{}]
    return r[0].get("results") or []

def counts(cf, db):
    names = [r["name"] for r in select(cf, db, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '\\_cf\\_%' ESCAPE '\\' ORDER BY name")
             if not r["name"].startswith(("_cf_", "sqlite_"))]
    return {n: int(select(cf, db, 'SELECT COUNT(*) AS n FROM "%s"' % n.replace('"', '""'))[0]["n"]) for n in names}

def all_counts(cf, db):
    """#5789: counts(db), with the clips of the voice databases (the project's VOICE1 / VOICE2 bindings) added to tts_audio: a moved clip is not a lost row."""
    out = counts(cf, db)
    cfg = ((cf("GET", "/pages/projects/" + PROJECT).get("result") or {}).get("deployment_configs") or {}).get("production") or {}
    for b in ("VOICE1", "VOICE2"):
        v = ((cfg.get("d1_databases") or {}).get(b) or {}).get("id", "")
        if v: out["tts_audio"] = out.get("tts_audio", 0) + counts(cf, v).get("tts_audio", 0)
    return out

def worse(old, new):
    """Pure: the tables of the old record that have fewer rows now (or are gone), sorted."""
    return sorted(t for t, n in (old or {}).items() if t not in new or new[t] < n)

def export(cf, db, fetch, tries=60, wait=2):
    """The Cloudflare export (polling): start, wait for the signed URL, download. -> the SQL dump bytes."""
    body = {"output_format": "polling"}
    for i in range(tries):
        r = (cf("POST", f"/d1/database/{db}/export", body).get("result") or {})
        if r.get("status") == "complete" and (r.get("result") or {}).get("signed_url"): return fetch(r["result"]["signed_url"])
        if r.get("status") == "error": break
        if r.get("at_bookmark"): body = {"output_format": "polling", "current_bookmark": r["at_bookmark"]}
        time.sleep(wait)
    raise Failed("api")

def main(argv, cf=None, fetch=None, home=None, env=None, now=None):
    env = os.environ if env is None else env
    try:
        if not env.get("CLOUDFLARE_API_TOKEN"): raise Failed("api")
        d = private_dir(home or env.get("OREN_HOME") or Path.home() / ".oren")
        cf = cf or default_cf(env)
        try:
            db = database(cf)
            _, old = last_record(d)
            if old and old.get("db") != db: raise Failed("database")
            now_counts = all_counts(cf, db)
            bad = worse((old or {}).get("tables"), now_counts)
            if bad: print("\n".join("FAILED " + t for t in bad)); return 1
            dump = export(cf, db, fetch or default_fetch)
        except Failed: raise
        except Exception: raise Failed("api")                # a network or API error: no traceback, no detail (it may carry an id)
        t = now or time.time()
        stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime(t)) + "%03dZ" % (int(t * 1000) % 1000)
        out = d / stamp
        while out.exists(): out = d / (out.name + "x")      # two runs in one millisecond: never overwrite a record
        out.mkdir(parents=True)
        try: os.chmod(d, 0o700)
        except OSError: pass
        (out / "export.sql").write_bytes(dump)
        (out / "counts.json").write_text(json.dumps({"db": db, "tables": now_counts}, indent=1), encoding="utf-8")   # written last: a record means a complete export
        print("OK"); return 0
    except Failed as e:
        print("FAILED " + str(e)); return 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

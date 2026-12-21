#!/usr/bin/env python3
"""Owner script (#4474): list the stored earlier versions of the family save (by date only) and bring one back. The same thing the parents' panel does ("שחזור שמירה קודמת").
  (no flags) / --list   = read only: the stored versions, newest first, a number and a date each. Never prints save content or play data.
  --restore N           = bring version N back: the CURRENT save is kept first (a new entry in the same list), then version N becomes the family save with a newer restore stamp (rst),
                          so a device that still holds the newer save takes it at its next sync and cannot write over it (the worker answers 409 to an older stamp).
  --check               = dry run (alone or with --restore N): only READS, changes NOTHING (no database row, no file) and prints what it would do.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages read + D1 edit) in the environment or in <repo>/.env.
Changes nothing when something looks wrong: a number that is not a stored version of the family save, a version that cannot be read (not JSON, not a v4 save), a database read error.
Backup = the kept current save (a history entry; the history keeps 14 days). A small note (numbers and times only, no save content) is written to <private folder>/backups/4474_restore_famsave/.
Undo = restore the kept entry: the last line printed says the exact command.
Run from the repo root: python3 tools/owner_scripts/4474_restore_famsave.py [--list | --restore N] [--check]"""
import argparse, importlib.util, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_s = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)      # the Cloudflare helpers (token, http, API): one tested copy
ME = "tools/owner_scripts/4474_restore_famsave.py"
FAM = "a0" * 16     # the family save id (MCP_FAM in the worker)

def make_db(tok):
    """-> db(sql, params) -> list of row dicts, or None on any error / no database id. The D1 query API of the database bound as DB to the Pages project."""
    h = {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}
    st, d = B.http("GET", B.API, h)
    try: dbid = d["result"]["deployment_configs"]["production"]["d1_databases"]["DB"]["id"]
    except Exception: return None
    url = B.API.split("/pages/")[0] + "/d1/database/" + dbid + "/query"
    def db(sql, params=()):
        st, d = B.http("POST", url, h, {"sql": sql, "params": list(params)})
        try:
            if st != 200 or not d.get("success"): return None
            return d["result"][0].get("results") or []
        except Exception: return None
    return db

def fmt(ms):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(ms) / 1000))

def versions(db):
    """-> [{hid, at}] newest first, or None when the read fails."""
    r = db("SELECT hid, at FROM save_hist WHERE src='famsave' AND id=? ORDER BY at DESC, hid DESC LIMIT 60", (FAM,))
    return None if r is None else [{"hid": int(x["hid"]), "at": int(x["at"])} for x in r]

def main(check=False, restore=None, db=None, home=None, tok=None, now=None, out=print):
    """-> 0 done / listed / dry run ok, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    if db is None:
        tok = B.token() if tok is None else tok
        db = make_db(tok) if tok else None
        if db is None: out("Cannot reach the database (no CLOUDFLARE_API_TOKEN in the environment or .env, or no access). Nothing changed."); return 1
    vs = versions(db)
    if vs is None: out("Cannot read the history (database read error). Nothing changed."); return 1
    if restore is None:
        out("Stored earlier versions of the family save: %d" % len(vs))
        for v in vs: out("  %d  %s" % (v["hid"], fmt(v["at"])))
        if vs: out("To bring one back: " + _py.cmd(ME + " --restore <number> [--check]"))
        out("Nothing changed."); return 0
    if restore not in [v["hid"] for v in vs]:
        out("Version %d is not a stored earlier version of the family save (see the list: %s). Nothing changed." % (restore, _py.cmd(ME + " --list"))); return 1
    row = db("SELECT data FROM save_hist WHERE hid=? AND src='famsave' AND id=?", (restore, FAM))
    cur = db("SELECT data FROM famsave WHERE id=?", (FAM,))
    enf = db("SELECT v FROM meta WHERE k='fam_enforce'")
    if not row or cur is None or enf is None: out("Cannot read the version or the current save (database read error or no such row). Nothing changed."); return 1
    try:
        o = json.loads(row[0]["data"]); assert isinstance(o, dict) and o.get("v") == 4
    except Exception: out("Version %d cannot be read as a save. Nothing changed." % restore); return 1
    try: cr = int(json.loads(cur[0]["data"]).get("rst") or 0) if cur else 0
    except Exception: cr = 0
    at = int((time.time() if now is None else now) * 1000); rst = max(at, cr + 1)
    mirror = (enf[0]["v"] if enf else None) != "1"      # the switch is off: the older saves table follows (the way back), as the worker does
    if check:
        out("CHECK: would keep the current save as a new history entry, then make version %d (%s) the family save with restore stamp %d%s. Nothing changed." % (restore, fmt(vs[[v["hid"] for v in vs].index(restore)]["at"]), rst, " (and in saves)" if mirror else "")); return 0
    o["rst"] = rst; new = json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    if cur:
        if db("INSERT INTO save_hist(src,id,data,at) SELECT 'famsave', id, data, ? FROM famsave WHERE id=?", (at, FAM)) is None: out("The write failed. Nothing was changed."); return 1
    kept = db("SELECT hid FROM save_hist WHERE src='famsave' AND id=? AND at=? ORDER BY hid DESC LIMIT 1", (FAM, at)) if cur else []
    keptid = int(kept[0]["hid"]) if kept else None
    home = Path(home or B.HOME); bk = home / "backups" / "4474_restore_famsave" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "restored": restore, "kept_current_as": keptid, "rst": rst, "note": "numbers only, no save content; undo = " + ME + " --restore " + str(keptid)}), encoding="utf-8")
    out("Backup note (numbers only): %s; the current save is kept as version %s." % (bk, keptid))
    ok = db("INSERT INTO famsave(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated=excluded.updated", (FAM, new, at)) is not None
    if ok and mirror: ok = db("INSERT INTO saves(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated=excluded.updated", (FAM, new, at)) is not None
    chk = db("SELECT data FROM famsave WHERE id=?", (FAM,)) if ok else None
    try: good = bool(chk) and json.loads(chk[0]["data"]).get("rst") == rst
    except Exception: good = False
    undo = (_py.cmd(ME + " --restore " + str(keptid)) if keptid else
            ("the kept copy could not be read back: find it with " + _py.cmd(ME + " --list") + " (the entry just before this restore)") if cur else "none (there was no current save)")   # #4492
    if not good: out("The restore did not complete. Check with: " + _py.cmd(ME + " --list") + ". Undo: " + undo); return 2
    out("Done: version %d is the family save. Other devices take it at their next sync. Undo: %s" % (restore, undo)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--list", action="store_true", help="list the stored earlier versions (the default)")
    ap.add_argument("--restore", type=int, metavar="N", help="bring version N back (the current save is kept first)")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:])
    if a.list and a.restore is not None: print("--list and --restore together: pick one. Nothing changed."); sys.exit(2)   # #4492
    sys.exit(main(check=a.check, restore=None if a.list else a.restore))

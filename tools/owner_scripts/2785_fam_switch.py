#!/usr/bin/env python3
"""Owner script (#2785): turn the family devices switch on (meta fam_enforce, see fam_part.js in the game repo, #1614). Agents never run it.
ON means: only connected parent devices read or write the family save, the play log and the sync reports. It is REFUSED while no parent device is connected (table famdev empty).
  --check   = dry run: only READS (the switch, fam_enforce_at, the NUMBER of connected devices); changes NOTHING (no database row, no file) and prints what it would do.
  (none)    = back up the previous values (a small json in <private folder>/backups/2785_fam_switch/, no secret, no save content), then switch on.
  --off     = the undo: switch off (fam_enforce = 0). Works with no device connected.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages read + D1 edit) in the environment or in <repo>/.env.
Notes: a database READ error counts as enforced on the site (nothing is served to a device that is not connected), so a failed read here changes nothing and says so.
  The family save stays in its own table famsave after the FIRST switch-on (meta fam_enforce_at is kept by --off): switching off does not bring the old saves table back as the family save.
Prints only flags and a device count: never a secret, a save or child data.
Run from the repo root: python3 tools/owner_scripts/2785_fam_switch.py [--check | --off]"""
import argparse, importlib.util, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_s = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)      # the Cloudflare helpers (token, http, API): one tested copy
ME = "tools/owner_scripts/2785_fam_switch.py"
MARKER = "fam_switch_on"      # in the private folder while the switch is on (the owner to-do done check)

def make_db(tok):
    """-> db(sql, params) -> list of row dicts, or None on any error / no database id. Uses the D1 query API of the database bound as DB to the Pages project."""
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

def read_state(db):
    """-> (enforce, at, devices) as strings / int, or None when any read fails."""
    out = []
    for k in ("fam_enforce", "fam_enforce_at"):
        r = db("SELECT v FROM meta WHERE k=?", (k,))
        if r is None: return None
        out.append(r[0]["v"] if r else None)
    n = db("SELECT COUNT(*) AS n FROM famdev")
    if n is None: return None
    return out[0], out[1], int(n[0]["n"])

def put(db, k, v): return db("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v)) is not None

def main(check=False, off=False, db=None, home=None, tok=None, now=None, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    if db is None:
        tok = B.token() if tok is None else tok
        db = make_db(tok) if tok else None
        if db is None: out("Cannot reach the database (no CLOUDFLARE_API_TOKEN in the environment or .env, or no access). Nothing changed."); return 1
    st = read_state(db)
    if st is None:
        out("Cannot read the switch (database read error). Note: on the site a read error counts as enforced (devices that are not connected get nothing). Nothing changed."); return 1
    enf, at, devs = st
    on = enf == "1"
    out("The family devices switch is %s; connected parent devices: %d; first switch-on %s." % ("ON" if on else "OFF", devs, "done" if at else "not yet"))
    if off:
        if not on: out("Already off. Nothing changed."); return 0
        if check: out("CHECK: would set fam_enforce = 0 (fam_enforce_at stays). Nothing changed."); return 0
    else:
        if on: out("Already on. Nothing changed."); return 0
        if devs < 1:
            out(("CHECK: would refuse: " if check else "Refused: ") + "no parent device is connected yet (connect one on /pair first), or the switch would lock you out. Nothing changed."); return 0 if check else 1
        if check: out("CHECK: would back up the previous values, then set fam_enforce = 1%s. Nothing changed." % ("" if at else " and fam_enforce_at (first switch-on)")); return 0
    home = Path(home or B.HOME)
    bk = home / "backups" / "2785_fam_switch" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "before": {"fam_enforce": enf, "fam_enforce_at": at}, "devices": devs,
                              "note": "flags only; undo = " + ME + " --off"}), encoding="utf-8")
    out("Backup (flags only): %s" % bk)
    if off:
        if not put(db, "fam_enforce", "0"): out("The write failed. Check with: " + _py.cmd(ME + " --check")); return 2
        (home / MARKER).unlink(missing_ok=True)
        out("Done: the switch is OFF. The family save stays in its own table famsave (it is not moved back). To turn on again: " + _py.cmd(ME)); return 0
    ok = put(db, "fam_enforce_at", str(int((time.time() if now is None else now) * 1000))) if not at else True
    ok = ok and put(db, "fam_enforce", "1")
    if not ok: out("The write failed. Undo / check: " + _py.cmd(ME + " --off")); return 2
    home.mkdir(parents=True, exist_ok=True); (home / MARKER).write_text("on\n", encoding="utf-8")
    out("Done: the switch is ON. The family save stays in its own table famsave from now on, also after an undo. Note: a database read error on the site counts as enforced. Undo: " + _py.cmd(ME + " --off"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--off", action="store_true", help="the undo: switch off")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, off=a.off))

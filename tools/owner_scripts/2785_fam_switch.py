#!/usr/bin/env python3
"""Owner script (#2785): turn the family devices switch on (meta fam_enforce, see fam_part.js in the game repo, #1614). Agents never run it.
ON means: only connected parent devices read or write the family save, the play log and the sync reports.
It is REFUSED (#6257) while: no parent device is connected (table famdev empty); the site has noted the devices for less than 7 days; or any device used in the
last 14 days (table famuse) is not connected with its play uploaded. Each such device is listed: connect it (parent panel, or <site>/pair) and open the game there.
  --check   = dry run: only READS (the switch, the NUMBER of connected devices, the devices in use); changes NOTHING (no database row, no file) and prints what it would do.
  (none)    = back up the previous values (a small json in <private folder>/backups/2785_fam_switch/, no secret, no save content); on the FIRST switch-on copy the newest
              family save into the family table (inside the database, nothing is read out), then switch on. The family row it replaces is kept in save_hist (src famsave).
  --off     = the undo: switch off (fam_enforce = 0). Works with no device connected.
  --forget ID = drop one device from the list of devices in use (not the family's, or gone). Its row is first written to the backup folder (no backup = nothing deleted)
              and the undo command is printed.
  --forget-unconnected = the same for every device on the list that is not connected, in one backup file; refused while no parent device is connected.
  --restore FILE = the undo of --forget: put the row of that backup file back.
  any other flag stops with exit code 2 BEFORE any change. Needs CLOUDFLARE_API_TOKEN (Pages read + D1 edit) in the environment or in <repo>/.env.
Notes: a database READ error counts as enforced on the site (nothing is served to a device that is not connected), so a failed read here changes nothing and says so.
  The family save stays in its own table famsave after the FIRST switch-on (meta fam_enforce_at is kept by --off): switching off does not bring the old saves table back as the family save.
Prints only flags, a device count and device ids with their kind and day of last use: never a secret, a save or child data.
Run from the repo root: python3 tools/owner_scripts/2785_fam_switch.py [--check] [--off | --forget ID | --forget-unconnected | --restore FILE]"""
import argparse, datetime, importlib.util, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
_s = importlib.util.spec_from_file_location("owner2091", Path(__file__).resolve().parent / "2091_dot_read_key.py")
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)      # the Cloudflare helpers (token, http, API): one tested copy
ME = "tools/owner_scripts/2785_fam_switch.py"
MARKER = "fam_switch_on"      # in the private folder while the switch is on (the owner to-do done check)
FAM = "a0" * 16              # the family save (MCP_FAM in the worker)
IN_USE_DAYS, WATCH_DAYS, DAY_MS = 14, 7, 86_400_000
# before the first switch-on saves is the family save and famsave only follows it (a refused copy leaves it behind): bring it up to date, inside the database
COPY = ("INSERT INTO famsave(id,data,updated) SELECT id,data,updated FROM saves WHERE id=? "
        "ON CONFLICT(id) DO UPDATE SET data=excluded.data,updated=excluded.updated WHERE famsave.data IS NOT excluded.data")

COLS = ("dev", "kind", "ua", "ok", "seen")   # a whole famuse row
SEL_ROW = "SELECT %s FROM famuse WHERE dev=?" % ",".join(COLS)
# the family row the first switch-on replaces goes to the history first: the history trigger skips when an entry is under an hour old
KEEP = ("INSERT INTO save_hist(src,id,data,at) SELECT 'famsave',f.id,f.data,CAST(strftime('%s','now') AS INTEGER)*1000 "
        "FROM famsave f JOIN saves s ON s.id=f.id WHERE f.id=? AND f.data IS NOT s.data")

def forget_device(db, dev, check, home, out):
    r = db(SEL_ROW, (dev,))
    if r is None: out("Cannot read the devices in use (database read error). Nothing changed."); return 1
    if not r: out("No device with that id is listed. Nothing changed."); return 1
    if check: out("CHECK: would back up the row of %s, then drop it from the devices in use. Nothing changed." % dev); return 0
    bk = home / "backups" / "2785_fam_switch" / ("forget-%s-%s.json" % (datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"), re.sub(r"[^A-Za-z0-9._-]", "_", dev)))
    try:
        bk.parent.mkdir(parents=True, exist_ok=True)
        with bk.open("x", encoding="utf-8") as f: json.dump({"famuse": r[0]}, f)
    except OSError as e: out("Cannot write the backup (%s). Nothing changed." % e); return 1
    out("Backup (the device's row): %s" % bk)
    undo = _py.cmd('%s --restore "%s"' % (ME, bk.as_posix()))
    if db("DELETE FROM famuse WHERE dev=?", (dev,)) is None: out("The write failed. Check / undo: " + undo); return 2
    out("Done: %s is off the list (it also comes back if it is used again). Undo: %s" % (dev, undo)); return 0

def forget_unconnected(db, check, home, out):
    """Every device on the list that is not connected goes off it, into ONE backup file. Refused while no parent device is connected."""
    st, rows = read_state(db), db("SELECT %s FROM famuse WHERE ok=0 AND dev<>'server' ORDER BY seen DESC" % ",".join(COLS))
    if st is None or rows is None: out("Cannot read the devices in use (database read error). Nothing changed."); return 1
    if st[2] < 1: out(("CHECK: would refuse: " if check else "Refused: ") + "no parent device is connected yet. Nothing changed."); return 0 if check else 1
    if not rows: out("No device on the list is without a connection. Nothing changed."); return 0
    for r in rows: out("  %s, last used %s, id %s" % (r["kind"] or "unknown kind", time.strftime("%d.%m", time.localtime(r["seen"] / 1000)), r["dev"]))
    out("Connected parent devices: %d. Is one of YOUR devices in the list above? Then connect it first." % st[2])
    if check: out("CHECK: would back up these %d rows in one file, then take them off the list. Nothing changed." % len(rows)); return 0
    bk = home / "backups" / "2785_fam_switch" / ("forget-all-%s.json" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    try:
        bk.parent.mkdir(parents=True, exist_ok=True)
        with bk.open("x", encoding="utf-8") as f: json.dump({"famuse_all": rows}, f)
    except OSError as e: out("Cannot write the backup (%s). Nothing changed." % e); return 1
    out("Backup (%d rows): %s" % (len(rows), bk))
    undo = _py.cmd('%s --restore "%s"' % (ME, bk.as_posix()))
    for r in rows:      # the very row that was read: one used or connected since then stays
        if db("DELETE FROM famuse WHERE dev=? AND ok=0 AND seen=?", (r["dev"], r["seen"])) is None: out("A write failed half-way. Run it again, or undo: " + undo); return 2
    out("Done: %d off the list (a device comes back if it is used again). Undo: %s" % (len(rows), undo)); return 0

def restore_device(db, path, check, out):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if "famuse_all" in d:
            rows = [[r[c] for c in COLS] for r in d["famuse_all"]]
            if check: out("CHECK: would put %d devices back on the list, each only if it is not there. Nothing changed." % len(rows)); return 0
            for v in rows:
                if db("INSERT OR IGNORE INTO famuse(%s) VALUES(?,?,?,?,?)" % ",".join(COLS), v) is None: out("A write failed half-way. Run the same command again."); return 2
            out("Done: %d devices are on the list again." % len(rows)); return 0
        row = d["famuse"]
        vals = [row[c] for c in COLS]
    except (OSError, ValueError, KeyError, TypeError): out("Not a --forget backup file: %s. Nothing changed." % path); return 1
    r = db(SEL_ROW, (row["dev"],))
    if r is None: out("Cannot read the devices in use (database read error). Nothing changed."); return 1
    if r:
        if r[0] == row: out("Already back. Nothing changed."); return 0
        out("That device is on the list again with newer values (it was used since). Nothing changed."); return 1
    if check: out("CHECK: would put %s back on the devices in use. Nothing changed." % row["dev"]); return 0
    if db("INSERT INTO famuse(%s) VALUES(?,?,?,?,?)" % ",".join(COLS), vals) is None: out("The write failed. Nothing changed."); return 1
    out("Done: %s is back on the list." % row["dev"]); return 0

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
    n = db("SELECT COUNT(*) AS n FROM famdev WHERE label<>'server'")   # the server copy's connection is no parent device
    if n is None: return None
    return out[0], out[1], int(n[0]["n"])

def not_ready(db, ms):
    """-> (why the devices in use are not all connected, as lines; [] = they are), or None when a read fails."""
    since = db("SELECT v FROM meta WHERE k=?", ("fam_use_at",))
    rows = db("SELECT dev,kind,seen FROM famuse WHERE ok=0 AND seen>? ORDER BY seen DESC", (ms - IN_USE_DAYS * DAY_MS,))
    if since is None or rows is None: return None
    why = []
    if not since or ms - int(since[0]["v"]) < WATCH_DAYS * DAY_MS:
        why.append("the site must note which devices are in use for %d days first (%s)." % (WATCH_DAYS, "it has not started" if not since else "%d so far" % ((ms - int(since[0]["v"])) // DAY_MS)))
    for r in rows:
        kind = "the server copy (on the server: python3 setup.py pair)" if r["dev"] == "server" else r["kind"] or "a page not reloaded yet"
        why.append("not connected, or its play not uploaded yet: %s, last used %s, id %s" % (kind, time.strftime("%d.%m", time.localtime(r["seen"] / 1000)), r["dev"]))
    return why

def put(db, k, v): return db("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v)) is not None

def main(check=False, off=False, db=None, home=None, tok=None, now=None, out=print, forget=None, restore=None, forget_all=False):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed) or a wrong value (nothing changed)."""
    if (forget is not None and not forget.strip()) or (restore is not None and not restore.strip()):
        out("An empty --forget or --restore is a mistake. Nothing changed."); return 2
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
    ms = int((time.time() if now is None else now) * 1000)
    if forget_all: return forget_unconnected(db, check, Path(home or B.HOME), out)
    if forget: return forget_device(db, forget, check, Path(home or B.HOME), out)
    if restore: return restore_device(db, restore, check, out)
    if off:
        if not on: out("Already off. Nothing changed."); return 0
        if check: out("CHECK: would set fam_enforce = 0 (fam_enforce_at stays). Nothing changed."); return 0
    else:
        if on: out("Already on. Nothing changed."); return 0
        if devs < 1:
            out(("CHECK: would refuse: " if check else "Refused: ") + "no parent device is connected yet (connect one on /pair first), or the switch would lock you out. Nothing changed."); return 0 if check else 1
        why = not_ready(db, ms)
        if why is None: out("Cannot read the devices in use (database read error). Nothing changed."); return 1
        if why:
            out(("CHECK: would refuse: " if check else "Refused: ") + "not every device in use is connected. Nothing changed.")
            for w in why: out("  " + w)
            out("  To connect: open the game there, parent panel, the connect button (or <site>/pair). A device that is not yours: --forget <id>.")
            return 0 if check else 1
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
    ok = True
    if not at: ok = db(KEEP, (FAM,)) is not None and db(COPY, (FAM,)) is not None and put(db, "fam_enforce_at", str(ms))
    ok = ok and put(db, "fam_enforce", "1")
    if not ok: out("The write failed. Undo / check: " + _py.cmd(ME + " --off")); return 2
    home.mkdir(parents=True, exist_ok=True); (home / MARKER).write_text("on\n", encoding="utf-8")
    out("Done: the switch is ON. The family save stays in its own table famsave from now on, also after an undo. Note: a database read error on the site counts as enforced. Undo: " + _py.cmd(ME + " --off"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--off", action="store_true", help="the undo: switch off")
    g.add_argument("--forget", metavar="ID", help="drop one device from the list of devices in use (backed up first)")
    g.add_argument("--forget-unconnected", action="store_true", dest="forget_all", help="drop every device that is not connected from the list (backed up first)")
    g.add_argument("--restore", metavar="FILE", help="the undo of --forget: put the backed up row back")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, off=a.off, forget=a.forget, restore=a.restore, forget_all=a.forget_all))

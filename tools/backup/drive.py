#!/usr/bin/env python3
"""#5321 (part of #5303) the daily encrypted backup of tools/backup/backup.py on the owner's Google Drive; the last 14 days are kept (#5490).
  python3 tools/backup/drive.py connect                 once: shows the backup size, asks, then signs in to Drive (a code typed on Google's page). Nothing is uploaded before this
  python3 tools/backup/drive.py upload                  makes, uploads and checks a backup now (the watchdog does this once a day by itself)
  python3 tools/backup/drive.py restore --key PRIVATE_KEY [--to DIR] [--overwrite] [--copy NAME]
        fetches the newest checked backup and restores it as `backup.py restore` does. On a fresh machine this one command also signs in (--to DIR: no settings file yet)
        When the newest copy is a held one (much smaller, see below) it stops and names both: --copy NAME takes the one you mean
  python3 tools/backup/drive.py test-restore --key PRIVATE_KEY     restores the newest backup to a temp folder, compares it with this machine, prints one line, removes the folder
A new archive is uploaded, read back, compared and only then marked as checked; only after that are the copies more than 14 days older than it removed, so any failure
removes nothing. Only files named the way this tool names them are removed.
A run whose file count or bytes are more than 30 % below the last checked run that was not held removes nothing and raises the BACKUP alarm with the counts (#5697).
The login (OAuth client id + secret from the owner's Google Cloud project, device flow, scope drive.file = only files this tool made) stays in the private folder.
No checked backup for over 26 h = one alarm (`tick`, run by the watchdog). The secrets are typed, never on a command line, never printed."""
import argparse, contextlib, getpass, io, json, os, re, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup, israel_time
from backup import Refused, scrub

TOKEN, STATE, PREFIX = "drive_token.json", "backup_drive.json", "factory-backup-"
MADE = re.compile(re.escape(PREFIX) + r"\d{8}T\d{6}Z\.bin")      # exactly the names `upload` gives
KEEP_S = 14 * 24 * 3600
HOLD_PCT = 70      # files or bytes below this part of the last run that was not held = nothing is pruned
SCOPE = "https://www.googleapis.com/auth/drive.file"
OAUTH = "https://oauth2.googleapis.com"
API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable"
EVERY_S, RETRY_S, LATE_S = 24 * 3600, 3600, 26 * 3600
HTTP_S = 600
NOT_SENT = (None, "deferred")     # alerts.raise_alarm: could not be sent / planned refresh, raise again
ask, ask_secret, sleep = input, getpass.getpass, time.sleep      # replaced in tests


def http(method, url, headers=None, data=None):
    """-> (status, {lower-case header: value}, body). The one way to Google; tests put a fake here."""
    if os.environ.get("OREN_TEST"): raise Refused("no network in a test")
    req = urllib.request.Request(url, method=method, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_S) as r: return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e: return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except OSError as e: raise Refused(f"Google could not be reached ({type(e).__name__})")

def _json(body):
    try: d = json.loads(body.decode("utf-8") or "{}")
    except ValueError: return {}
    return d if isinstance(d, dict) else {}

def _form(path, **fields):
    code, _, body = http("POST", OAUTH + path, {"Content-Type": "application/x-www-form-urlencoded"}, urllib.parse.urlencode(fields).encode())
    return code, _json(body)


# ---------- sign in ----------
def token_file(): return scrub.HOME / TOKEN

def connected():
    """True once `connect` turned the daily upload on; the login a restore saved does not."""
    return _load(token_file()).get("daily") is True

def login(daily=False):
    """Device flow: the owner types a code on Google's page. Saves client id, secret and refresh token for this user only.
    daily: turns the daily upload on; only `connect` passes it (it showed the size and got a yes)."""
    print("The OAuth client of type 'TVs and Limited Input devices' (Google Cloud Console > Credentials):")
    cid, secret = ask("client id: ").strip(), ask_secret("client secret (not shown): ").strip()
    code, d = _form("/device/code", client_id=cid, scope=SCOPE)
    if code != 200 or not d.get("device_code"): raise Refused(f"Google refused the client id (HTTP {code} {d.get('error', '')})")
    print(f"open {d.get('verification_url')} on any phone or computer and type the code {d.get('user_code')}", flush=True)
    wait, left = d.get("interval", 5), d.get("expires_in", 1800)
    while left > 0:
        sleep(wait); left -= max(wait, 1)
        code, t = _form("/token", client_id=cid, client_secret=secret, device_code=d["device_code"], grant_type="urn:ietf:params:oauth:grant-type:device_code")
        if code == 200 and t.get("refresh_token"): break
        if t.get("error") == "slow_down": wait += 5
        elif t.get("error") != "authorization_pending": raise Refused(f"Google did not give access (HTTP {code} {t.get('error', '')})")
    else: raise Refused("the code expired: run the command again")
    f = token_file(); f.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
        json.dump({"client_id": cid, "client_secret": secret, "refresh_token": t["refresh_token"], "daily": daily}, out)
    print(f"connected; the login is in {f}")

def access():
    """-> the Authorization header of a fresh access token."""
    try: t = json.loads(token_file().read_text(encoding="utf-8"))
    except (OSError, ValueError): raise Refused("Drive is not connected: run `python3 tools/backup/drive.py connect`")
    code, d = _form("/token", client_id=t["client_id"], client_secret=t["client_secret"], refresh_token=t["refresh_token"], grant_type="refresh_token")
    if code != 200 or not d.get("access_token"):
        raise Refused(f"Google refused the saved login (HTTP {code} {d.get('error', '')}): run `python3 tools/backup/drive.py connect` again")
    return {"Authorization": "Bearer " + d["access_token"]}


# ---------- Drive ----------
def _call(what, method, url, auth, data=None, kind="application/json"):
    code, headers, body = http(method, url, {**auth, **({"Content-Type": kind} if data is not None else {})}, data)
    if code not in (200, 201, 204): raise Refused(f"Drive could not {what} (HTTP {code})")
    return headers, body

def backups(auth):
    """-> the backups on Drive, newest first."""
    q = urllib.parse.urlencode({"q": f"name contains '{PREFIX}' and trashed = false", "orderBy": "createdTime desc", "pageSize": 1000, "fields": "files(id,name,createdTime,appProperties)"})
    return [f for f in _json(_call("list the backups", "GET", f"{API}?{q}", auth)[1]).get("files", []) if f.get("name", "").startswith(PREFIX)]

def download(auth, fid): return _call("read the backup", "GET", f"{API}/{fid}?alt=media", auth)[1]

def delete(auth, fid): _call("remove a backup", "DELETE", f"{API}/{fid}", auth)

def _created(f):
    """Drive's clock, not this machine's. None = Drive did not say: such a copy is not old, and the new one of that kind makes nothing old."""
    try: return datetime.fromisoformat(f["createdTime"]).timestamp()
    except (KeyError, TypeError, ValueError): return None

def checked_copies(auth): return [f for f in backups(auth) if (f.get("appProperties") or {}).get("checked") == "1"]

def shrunk(counts, last):
    """Pure: True when files or bytes are more than 30 % below `last`."""
    return bool(last) and any(counts[k] * 100 < last[k] * HOLD_PCT for k in ("files", "bytes"))

def upload(now, last=None):
    """A new archive: made, uploaded, read back, marked checked; only then the copies more than 14 days older are removed, unless it shrank against `last`
    (the counts of the last checked run that was not held). -> (its size in bytes, its counts, held: nothing was pruned)."""
    auth = access(); public, pack = backup.settings()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        out = Path(tmp) / "new"; counts = backup.make(out, pack, public); blob = out.read_bytes()
    name = PREFIX + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now)) + ".bin"
    headers, _ = _call("start the upload", "POST", UPLOAD, auth, json.dumps({"name": name}).encode())
    if not headers.get("location"): raise Refused("Drive gave no upload address")
    fid = _json(_call("upload the backup", "PUT", headers["location"], auth, blob, "application/octet-stream")[1]).get("id")
    if not fid: raise Refused("Drive did not say which file it made")
    held = shrunk(counts, last)
    try:
        if download(auth, fid) != blob: raise Refused("the copy read back from Drive differs from the one sent")
        _call("mark the backup as checked", "PATCH", f"{API}/{fid}", auth, json.dumps({"appProperties": {"checked": "1", **({"held": "1"} if held else {})}}).encode())
    except Refused:
        with contextlib.suppress(Refused): delete(auth, fid)
        raise
    if held: return len(blob), counts, True
    with contextlib.suppress(Refused):          # the new one counts already; a left-over goes with the next good one
        found = backups(auth)
        mine = next((_created(f) for f in found if f["id"] == fid), None) or 0      # not in the list: nothing is old enough
        for f in found:
            if MADE.fullmatch(f["name"]) and (at := _created(f)) is not None and at < mine - KEEP_S: delete(auth, f["id"])
    return len(blob), counts, False

def pick(found, copy=None):
    """Pure: the copy to restore. A held newest one (much smaller than the ones before it) is never taken without being named (#5260)."""
    if not found: raise Refused("no checked backup on Drive")
    if copy:
        f = next((f for f in found if f["name"] == copy), None)
        if not f: raise Refused(f"no checked backup {copy} on Drive; there are: {', '.join(f['name'] for f in found)}")
        return f
    full = next((f for f in found if not f["appProperties"].get("held")), None)
    if full and full is not found[0]:
        raise Refused(f"the newest backup {found[0]['name']} is much smaller than the last full one, {full['name']}: nothing was written; run again with --copy and the name of the one you mean")
    return found[0]

def restore(key, to=None, overwrite=False, copy=None, newest=False):
    """newest: the newest checked copy, also a held one (the test restore)."""
    if not token_file().exists(): login()
    try: public, pack = backup.settings(True)
    except Refused:
        if to is None: raise
        public, pack = scrub.HOME / backup.PUBLIC, {}
    auth = access()
    found = checked_copies(auth); one = pick(found[:1] if newest else found, copy)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "newest"; src.write_bytes(download(auth, one["id"]))
        backup.restore(src, pack, key, to, overwrite, (scrub.HOME / backup.SETTINGS, public, scrub.names_file(), token_file()))
    return one["name"]

def test_restore(key):
    """-> (ok, the one line). A file with the packed time but other bytes is a mismatch; one written since the backup is not."""
    try: pack = backup.settings()[1]
    except Refused: pack = {}
    if not token_file().exists(): login()       # before the output is hidden: the owner has to see Google's address and code
    with tempfile.TemporaryDirectory(prefix="test-restore-") as tmp:
        top = Path(tmp) / "r"
        with contextlib.redirect_stdout(io.StringIO()): name = restore(key, top, newest=True)
        same = changed = gone = bad = 0
        for f in (p for p in top.rglob("*") if p.is_file()):
            entry, *rest = f.relative_to(top).parts
            live = pack[entry].joinpath(*rest) if entry in pack else None
            if live is None or not live.is_file(): gone += 1
            elif live.read_bytes() == f.read_bytes(): same += 1
            elif int(live.stat().st_mtime) == int(f.stat().st_mtime): bad += 1
            else: changed += 1
    n = same + changed + gone + bad; ok = bool(n) and not bad
    if n == gone: return False, f"test restore: {name} opened with this key ({n} files), but this machine has none of its files: nothing to compare with"
    return ok, (f"test restore {'ok' if ok else 'FAILED'}: {n} files from {name}; {same} same as here, {changed} changed since, {gone} not here"
                + (f", {bad} DIFFER although not written since" if bad else ""))


# ---------- the daily step ----------
def state_file(): return scrub.RUNS / STATE

def _load(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(path, st):
    Path(path).parent.mkdir(parents=True, exist_ok=True); backup.atomic_io.write_text(Path(path), json.dumps(st))

def note(st, now, counts, held):
    """One checked run into the state. `counts` = the measure of the next run; a held run is kept apart, so it does not become the measure."""
    st.update(checked_at=now, error="", alarmed=False)
    if held: st["held"] = counts
    else:
        st["counts"] = counts; st.pop("held", None); st.pop("held_alarmed", None)

def checked(path, now, counts, held):
    st = _load(path); note(st, now, counts, held); _save(path, st)

def held_line(last, this):
    """Pure: the two runs in numbers. No file name: the left-out reasons are the fixed ones of backup.py."""
    def one(c): return f"{c['files']} files, {c['bytes']} bytes, left out: " + (", ".join(f"{w}: {n}" for w, n in c["left"].items()) or "none")
    return f"last run that was not held: {one(last)}. This run: {one(this)}"

def size_mb(say=lambda line: None):
    """-> MB of the listed files before packing, at most: from file sizes only, no file is read."""
    return backup.listed_bytes(backup.settings()[1], say) / 1e6

def card_item(mb, repo=None):
    import owner_todo as OT
    return OT.build("infra", repo or OT.repo_of("infra"), 5321, f"לחבר את Google Drive לגיבוי היומי (גודל הגיבוי: עד {mb:.1f} MB; את הפקודות מריצים מתיקיית ה-checkout)", [
        "ב-Google Cloud Console: להפעיל Drive API, להעביר את מסך ההסכמה ל-In production וליצור OAuth client מסוג TVs and Limited Input devices",
        "אם עוד אין מפתח: python tools/backup/backup.py new-key <קובץ חדש על דיסק-און-קי>",
        "להריץ python tools/backup/drive.py connect, להדביק client id ו-secret ולאשר בדף של Google"],
        "drive-connected", "step", "backup-drive-connect", why="הגיבוי צריך לשבת מחוץ למחשב", why_you="רק החשבון שלך יכול לאשר גישה ל-Drive")

def card(mb):
    """The ONE owner to-do item (#895). -> True when it is on the list."""
    import owner_todo as OT, console_mirror as CM
    c = CM.conf()
    return bool(c) and OT.add(c, card_item(mb), OT.Ctx()) in ("added", "exists", "done")

def tick(alarm, state=None, now=None, card=card, log=print):
    """The watchdog's step: the daily upload once `connect` turned it on, else the one to-do item; one alarm when no checked backup for over 26 h.
    alarm(rule, subject, text) -> None or "deferred" when it was not sent (tried again on the next tick)."""
    now, state = time.time() if now is None else now, state or state_file()
    st = _load(state)
    if connected():
        if st.get("carded", 0) >= st.get("connected_at", 0): st["connected_at"] = now      # since when; again after a new to-do item
        if now - st.get("checked_at", 0) >= EVERY_S and now - st.get("tried_at", 0) >= RETRY_S:
            st["tried_at"] = now; _save(state, st)
            try: n, counts, held = upload(now, st.get("counts"))
            except Exception as e:
                st["error"] = str(e) if isinstance(e, Refused) else type(e).__name__; log(f"backup to Drive failed: {st['error']}")
            else:
                note(st, now, counts, held); log(f"backup on Drive checked: {n / 1e6:.1f} MB" + (", much smaller: nothing was pruned" if held else ""))
    elif st.get("carded", 0) <= st.get("connected_at", 0) and now - st.get("card_at", 0) >= RETRY_S:
        st["card_at"] = now
        try: st["carded"] = now if card(size_mb()) else 0      # an item older than the last connect is used up: a restored machine gets its own (#5260)
        except Refused as e:       # the settings or the names list are missing: an agent's step, not the owner's
            if not st.get("setup_said") and alarm("BACKUP", "setup", f"BACKUP (#5321): the backup cannot be set up: {e}. Who must act: the orchestrator: copy tools/backup/backup.example.toml to the private folder and set this machine's paths.") not in NOT_SENT:
                st["setup_said"] = True
        except Exception as e: log(f"backup to-do item failed: {type(e).__name__}")
    told = st.get("held_alarmed")                   # the counts of the last alarm of this hold; True = said by an older version
    if told is True: told = st["held_alarmed"] = st.get("held")
    if st.get("held") and st.get("counts") and (not told or shrunk(st["held"], told)):      # again when it falls much further
        text = (f"BACKUP (#5697): the backup on Google Drive shrank by more than 30 %, so no old copy is removed. {held_line(st['counts'], st['held'])}. Who must act: the orchestrator: "
                "run `python3 tools/backup/backup.py size` to see what is left out and fix the list, the rights or the names list. Only if the smaller size is meant, "
                f"remove `counts` and `held` from {state}.")
        if alarm("BACKUP", "shrunk", text) not in NOT_SENT: st["held_alarmed"] = st["held"]
    since = st.get("checked_at") or st.get("connected_at")
    if since and now - since > LATE_S and not st.get("alarmed"):
        last = israel_time.fmt(st["checked_at"]) + " Israel time" if st.get("checked_at") else "never"
        do = ("run `python tools/backup/drive.py upload` to see the error; if Google refused the login, put `python tools/backup/drive.py connect` on the owner to-do list." if connected() else
              "the daily upload is not connected on this machine: put `python tools/backup/drive.py connect` on the owner to-do list.")
        text = (f"BACKUP (#5321): no checked backup on Google Drive for over 26 h (last: {last}; last error: {st.get('error') or 'none'}). Who must act: the orchestrator: {do}")
        if alarm("BACKUP", "drive", text) not in NOT_SENT: st["alarmed"] = True
    _save(state, st)


def main(argv):
    ap = argparse.ArgumentParser(prog="drive.py"); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("connect"); sub.add_parser("upload")
    for name in ("restore", "test-restore"):
        r = sub.add_parser(name); r.add_argument("--key", type=Path, required=True, help="the private key file made by backup.py new-key")
        if name == "restore": r.add_argument("--to", type=Path); r.add_argument("--overwrite", action="store_true"); r.add_argument("--copy", metavar="NAME", help="this backup on Drive, not the newest one")
    a = ap.parse_args(argv)
    os.umask(0o077)
    try:
        if a.cmd == "connect":
            public = backup.settings()[0]
            if not public.is_file(): raise Refused("no key yet: run `python3 tools/backup/backup.py new-key <new file off this machine>` first")
            say = lambda line: print(line, flush=True)
            say("adding up the size of the backup (file sizes only) ...")
            print(f"the backup is up to {size_mb(say):.1f} MB (before packing); your Drive keeps the copies of the last 14 days")
            if ask("connect Google Drive and upload it daily? [y/N] ").strip().lower() != "y": raise Refused("not connected: nothing was sent")
            login(daily=True)
        elif a.cmd == "upload":
            now = time.time(); last = _load(state_file()).get("counts"); n, counts, held = upload(now, last); checked(state_file(), now, counts, held)
            print(f"on Drive and checked: {n / 1e6:.1f} MB")
            if held: print(f"much smaller, nothing was pruned. {held_line(last, counts)}")
        elif a.cmd == "restore": print(f"from {restore(a.key, a.to, a.overwrite, a.copy)}")
        else:
            ok, line = test_restore(a.key); print(line); return 0 if ok else 1
    except Refused as e: print(f"backup: {e}", file=sys.stderr); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

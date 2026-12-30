#!/usr/bin/env python3
"""#5321 (part of #5303) the daily encrypted backup of tools/backup/backup.py on the owner's Google Drive; the last 14 days are kept (#5490).
  python3 tools/backup/drive.py connect                 once: shows the backup size, asks, then signs in to Drive (a code typed on Google's page). Nothing is uploaded before this
  python3 tools/backup/drive.py upload                  makes, uploads and checks a backup now (the watchdog starts this once a day, as its own process, #6017)
  python3 tools/backup/drive.py restore --key PRIVATE_KEY [--to DIR] [--overwrite] [--copy NAME]
        restores the newest checked backup eligible for restore. Held copies (much smaller, see below) are skipped with a line that names the one skipped;
        --copy NAME takes the one you mean, held or not. A copy without a held mark produces a warning.
        On a fresh machine this one command also signs in (--to DIR: no settings file yet).
  python tools/backup/drive.py test-restore --key KEY_FILE --from factory
        on the PC: fetches a sealed copy over SSH, opens it in memory, and checks its file and byte totals
  python3 tools/backup/drive.py accept --copy NAME      a hold (below) that was looked at and explained: NAME, the newest checked copy, counts as good, so a restore takes it
        and the next run is measured against it
A new archive is uploaded, read back, compared and only then marked as checked; only after that are the copies more than 14 days older than it removed, so any failure
removes nothing. Only files named the way this tool names them are removed.
A run whose file count or bytes are more than 30 % below the last checked run that was not held removes nothing and raises the BACKUP alarm with the counts (#5697).
The login (OAuth client id + secret from the owner's Google Cloud project, device flow, scope drive.file = only files this tool made) stays in the private folder.
No checked backup for over 26 h = one alarm (`tick`, run by the watchdog); the copy a restore would take more than 2 days old = one alarm with its date (#6460). Every upload, daily or by hand, writes a start line and a result line to watchdog.log, and only
one runs at a time. The secrets are typed, never on a command line, never printed."""
import argparse, contextlib, getpass, io, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
try: import fcntl
except ImportError: fcntl = None            # Windows PC: msvcrt lock below

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup, israel_time
from backup import Refused, scrub
import procs

TOKEN, STATE, PREFIX = "drive_token.json", "backup_drive.json", "factory-backup-"
MADE = re.compile(re.escape(PREFIX) + r"\d{8}T\d{6}Z\.bin")      # exactly the names `upload` gives
TEST_COMMAND = "python tools/backup/drive.py test-restore --key KEY_FILE --from factory"
EXPORT_COMMAND = "python3 -B factory/a/tools/backup/drive.py export-test-copy"
KEEP_S = 14 * 24 * 3600
HOLD_PCT = 70      # files or bytes below this part of the last run that was not held = nothing is pruned
OLD_S = 2 * 24 * 3600      # the copy a restore would take, older than this = alarm
SCOPE = "https://www.googleapis.com/auth/drive.file"
OAUTH = "https://oauth2.googleapis.com"
API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable"
EVERY_S, RETRY_S, LATE_S = 24 * 3600, 3600, 26 * 3600
HTTP_S = 600
GUARD, RUNNING, OUT = "backup_drive.guard", "backup_drive.running", "backup_drive.out"      # beside the state file. Not *.lock: recover.py removes those that hold no pid
WAIT_S, START_S = 5, 600          # an upload waits this long for the tick's short look at RUNNING; a started process has this long to take it
NOT_SENT = (None, "deferred")     # alerts.raise_alarm: could not be sent / planned refresh, raise again
ask, ask_secret, sleep = input, getpass.getpass, time.sleep      # replaced in tests


def http(method, url, headers=None, data=None):
    """-> (status, {lower-case header: value}, body). The one way to Google; tests put a fake here."""
    if os.environ.get("OREN_TEST"): raise Refused("no network in a test")
    req = urllib.request.Request(url, method=method, data=data, headers=headers or {})
    try:
        try:
            with urllib.request.urlopen(req, timeout=HTTP_S) as r: return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
        except urllib.error.HTTPError as e:
            with e: return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except (OSError, HTTPException) as e:
        raise Refused(f"Google could not be reached ({type(e).__name__})") from None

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

def eligible(found):
    """Pure: the newest of these checked copies (newest first) that is not held, or None: what a restore takes when none is named."""
    return next((f for f in found if f["appProperties"].get("held") != "1"), None)

def shrunk(counts, last):
    """Pure: True when files or bytes are more than 30 % below `last`."""
    return bool(last) and any(counts[k] * 100 < last[k] * HOLD_PCT for k in ("files", "bytes"))

def upload(now, last=None, seen=None):
    """A new archive: made, uploaded, read back, marked checked; only then the copies more than 14 days older are removed, unless it shrank against `last`
    (the counts of the last checked run that was not held). -> (its size in bytes, its counts, held: nothing was pruned).
    seen: gets `restore_at`, the time of the copy a restore would take now."""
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
        properties = {"checked": "1", "held": "1" if held else "0",
                      "files": str(counts["files"]), "bytes": str(counts["bytes"])}
        _call("mark the backup as checked", "PATCH", f"{API}/{fid}", auth, json.dumps({"appProperties": properties}).encode())
    except Refused:
        with contextlib.suppress(Refused): delete(auth, fid)
        raise
    with contextlib.suppress(Refused):          # the new one counts already; a left-over goes with the next good one
        found = backups(auth)
        one = eligible([f for f in found if (f.get("appProperties") or {}).get("checked") == "1"])
        if seen is not None and one and (at := _created(one)) is not None: seen["restore_at"] = at
        mine = next((_created(f) for f in found if f["id"] == fid), None) or 0      # not in the list: nothing is old enough
        for f in found:
            if not held and MADE.fullmatch(f["name"]) and (at := _created(f)) is not None and at < mine - KEEP_S: delete(auth, f["id"])
    return len(blob), counts, held

def pick(found, copy=None):
    """The copy to restore. A held one (much smaller than the ones before it) is never taken without being named (#5260, #6063)."""
    if not found: raise Refused("no checked backup on Drive")
    names = ", ".join(f["name"] for f in found)
    if copy:
        f = next((f for f in found if f["name"] == copy), None)
        if not f: raise Refused(f"no checked backup {copy} on Drive; there are: {names}")
        return f
    one = eligible(found)
    if not one: raise Refused(f"no checked backup on Drive eligible for restore (held copies are skipped); --copy takes one of: {names}")
    if one is not found[0]:
        print(f"backup: the newest backup {found[0]['name']} is much smaller and held: skipped; --copy and its name takes it", file=sys.stderr)
    if one["appProperties"].get("held") != "0":
        print("backup: the selected Drive copy has no held mark and may be incomplete", file=sys.stderr)
    return one

def restore(key, to=None, overwrite=False, copy=None):
    if not token_file().exists(): login()
    try: public, pack = backup.settings(True)
    except Refused:
        if to is None: raise
        public, pack = scrub.HOME / backup.PUBLIC, {}
    auth = access()
    one = pick(checked_copies(auth), copy)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "newest"; src.write_bytes(download(auth, one["id"]))
        backup.restore(src, pack, key, to, overwrite, (scrub.HOME / backup.SETTINGS, public, scrub.names_file(), token_file()))
    return one["name"]

def accept(copy, state):
    """#6460: a hold that was looked at and explained: the newest checked copy counts as good, on Drive and as the measure of the next run."""
    state = Path(state)
    with locked(state.with_name(RUNNING), WAIT_S) as mine:
        if not mine: raise Refused("an upload is running: try again when it has ended")
        held = _load(state).get("held")
        if not held: raise Refused("there is no hold to accept")
        auth = access(); found = checked_copies(auth)
        mark = found[0]["appProperties"].get("held") if found else None
        if not found or found[0]["name"] != copy or mark not in ("0", "1"):
            raise Refused(f"only the newest held copy can be accepted: {found[0]['name'] if found else 'there is none'}")
        # A previous accept may have marked the copy before the local state was saved.
        if mark == "1":
            _call("mark the backup as good", "PATCH", f"{API}/{found[0]['id']}", auth, json.dumps({"appProperties": {"held": "0"}}).encode())
        def good(st):
            st["counts"] = held; at = _created(found[0])
            if at is not None: st["restore_at"] = at
            for k in ("held", "held_alarmed"): st.pop(k, None)
        update(state, good)
        write_log(state, f"backup hold accepted: {copy} counts as good")

def export_test_copy(out):
    """Send one JSON header line followed by exactly sealed_bytes raw bytes."""
    auth = access()
    one = eligible(checked_copies(auth))
    if not one or not MADE.fullmatch(one["name"]):
        raise Refused("no checked backup on Drive eligible for the test")
    try:
        counts = {k: int(one["appProperties"][k]) for k in ("files", "bytes")}
    except (KeyError, TypeError, ValueError):
        raise Refused("the selected copy has no recorded totals yet; wait for the next eligible upload") from None
    blob = download(auth, one["id"])
    header = dict(counts, name=one["name"], sealed_bytes=len(blob))
    out.write(json.dumps(header).encode("ascii") + b"\n")
    out.write(blob)


def test_restore(key):
    try:
        fetched = subprocess.run(["ssh", "-T", "-a", "-x", "factory", EXPORT_COMMAND],
                                 stdin=subprocess.DEVNULL, capture_output=True,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        raise Refused("could not start SSH to factory") from None
    header, separator, blob = fetched.stdout.partition(b"\n")
    meta = _json(header)
    if not separator or type(meta.get("sealed_bytes")) is not int:
        raise Refused("no complete sealed copy received from factory; check SSH and that an eligible copy with recorded totals exists")
    if fetched.returncode or len(blob) != meta["sealed_bytes"]:
        raise Refused("sealed copy transfer was cut off or failed")
    name = meta.get("name")
    if (not isinstance(name, str) or not MADE.fullmatch(name)
            or any(type(meta.get(k)) is not int or meta[k] < 0 for k in ("files", "bytes"))):
        raise Refused("factory sent invalid backup metadata")
    files, size = backup.test_counts(key, blob)
    ok = (files, size) == (meta["files"], meta["bytes"])
    return ok, f"{name}: {files} files, {size} bytes read; {'match' if ok else 'do not match'} recorded totals"


# ---------- the daily step ----------
def state_file(): return scrub.RUNS / STATE

def _load(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(path, st):
    Path(path).parent.mkdir(parents=True, exist_ok=True); backup.atomic_io.write_text(Path(path), json.dumps(st))

def note(st, now, counts, held, seen=()):
    """One checked run into the state. `counts` = the measure of the next run; a held run is kept apart, so it does not become the measure."""
    st.update(seen, checked_at=now, error="", alarmed=False)
    if held: st["held"] = counts
    else:
        st["counts"] = counts; st.pop("held", None); st.pop("held_alarmed", None)

@contextlib.contextmanager
def locked(path, wait):
    """-> True when this process got the lock within `wait` seconds. The system drops it when the process ends, however it ends."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as fh:
        def take():
            try:
                if fcntl: fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
                    import msvcrt
                    fh.seek(1 << 30); msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)      # far past the end: the backup itself reads this file
                return True
            except OSError: return False
        end = time.monotonic() + wait
        while not (got := take()) and time.monotonic() < end: time.sleep(0.05)
        yield got

def update(path, change):
    """The one way to write the state (#6017): `change(state)` on the newest state, read and written under one lock. -> the new state."""
    path = Path(path)
    with locked(path.with_name(GUARD), 30) as got:
        if not got: raise Refused(f"{path} is locked by another process")
        st = _load(path); change(st); _save(path, st)
    return st

def write_log(state, line):
    """One line in the watchdog's log, beside the state file."""
    with open(Path(state).with_name("watchdog.log"), "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")

def cost(seconds, mb): return f"({max(0, seconds):.0f} s, peak memory {f'{mb:.0f} MB' if mb else 'not known'})"

def failed(state, error, log, seconds, mb):
    """The end of an attempt without a checked backup: the reason in the state and in the log."""
    update(state, lambda st: (st.update(error=error), st.pop("attempt", None)))
    log(f"backup to Drive failed: {error} {cost(seconds, mb)}")

def attempt(state, now=None, by="by hand"):
    """One upload, daily or by hand, with its start line, its result line and its result in the state (#6017). Never two at a time. -> what `upload` gives."""
    state, t0 = Path(state), time.monotonic(); now = time.time() if now is None else now
    log = lambda line: write_log(state, line)
    with locked(state.with_name(RUNNING), WAIT_S) as mine:
        if not mine: raise Refused("another upload is running: nothing was started")
        last = update(state, lambda st: st.update(tried_at=now, attempt={"at": now, "pid": os.getpid()})).get("counts")
        log(f"backup to Drive started ({by}, process {os.getpid()})")
        seen = {}
        try: n, counts, held = upload(now, last, seen)
        except BaseException as e:
            failed(state, str(e) if isinstance(e, Refused) else type(e).__name__, log, time.monotonic() - t0, procs.peak_mb()); raise
        update(state, lambda st: (note(st, now, counts, held, seen), st.pop("attempt", None)))
        log(f"backup on Drive checked ({by}): {n / 1e6:.1f} MB {cost(time.monotonic() - t0, procs.peak_mb())}" + (", much smaller: nothing was pruned" if held else ""))
    return n, counts, held

def start_upload(state):
    """The daily upload as its own process: it goes on when the watchdog exits, and its memory is not the watchdog's (#6017). -> its pid."""
    import slack_io
    with open(Path(state).with_name(OUT), "wb") as out: return slack_io.spawn_detached([sys.executable, str(Path(__file__).resolve()), "upload", "--state", str(state)], out).pid

def settle(state, now, log):
    """An attempt that died without a result gets one. One that still runs: its peak memory is noted, for when it dies."""
    with locked(state.with_name(RUNNING), 0) as free:
        a = _load(state).get("attempt")
        if not a: return
        pid, seconds = a.get("pid"), now - a["at"]
        if not free or (pid and seconds < START_S and procs.alive(pid)):
            mb = procs.peak_mb(pid) if pid else None
            if mb: update(state, lambda st: st["attempt"].update(peak_mb=mb) if (st.get("attempt") or {}).get("pid") == pid else None)
            return
        failed(state, f"the upload process died without a result (its output: {OUT})", log, seconds, a.get("peak_mb"))      # still under the lock: no attempt starts or ends here

def held_line(last, this):
    """Pure: the two runs in numbers. No file name: the left-out reasons are the fixed ones of backup.py."""
    def one(c): return f"{c['files']} files, {c['bytes']} bytes, left out: " + (", ".join(f"{w}: {n}" for w, n in c["left"].items()) or "none")
    return f"last run that was not held: {one(last)}. This run: {one(this)}"

def size_mb(say=lambda line: None):
    """-> MB of the listed files before packing, at most: from file sizes only, no file is read."""
    return backup.listed_bytes(backup.settings()[1], say) / 1e6

def card_item(mb, repo=None, since=0):
    """Key the reconnect item to the last connection time (0 means never connected)."""
    import owner_todo as OT
    slug = "backup-drive-connect" + (f"-{int(since)}" if since else "")
    return OT.build("infra", repo or OT.repo_of("infra"), 5321, f"לחבר את Google Drive לגיבוי היומי (גודל הגיבוי: עד {mb:.1f} MB; את הפקודות מריצים מתיקיית ה-checkout)", [
        "ב-Google Cloud Console: להפעיל Drive API, להעביר את מסך ההסכמה ל-In production וליצור OAuth client מסוג TVs and Limited Input devices",
        "אם עוד אין מפתח: python tools/backup/backup.py new-key <קובץ חדש על דיסק-און-קי>",
        "להריץ python tools/backup/drive.py connect, להדביק client id ו-secret ולאשר בדף של Google"],
        "drive-connected", "step", slug, why="הגיבוי צריך לשבת מחוץ למחשב", why_you="רק החשבון שלך יכול לאשר גישה ל-Drive", keep="account-click", waits_for="הגיבוי היומי מחוץ למחשב")

def card(mb, since=0):
    """The ONE owner to-do item (#895). -> True when it is on the list."""
    import owner_todo as OT, console_mirror as CM
    c = CM.conf()
    return bool(c) and OT.add(c, card_item(mb, since=since), OT.Ctx()) in ("added", "exists", "done")

def tick(alarm, state=None, now=None, card=card, log=print, start=start_upload):
    """The watchdog's step: starts the daily upload once `connect` turned it on, else the one to-do item; one alarm when no checked backup for over 26 h.
    It never waits for the upload; `start(state)` -> the pid of the process it runs in.
    alarm(rule, subject, text) -> None or "deferred" when it was not sent (tried again on the next tick)."""
    now, state = time.time() if now is None else now, Path(state or state_file())
    settle(state, now, log)
    st = _load(state)
    if connected():
        due = []
        def claim(st):
            if st.get("carded", 0) >= st.get("connected_at", 0): st["connected_at"] = now      # since when; again after a new to-do item
            if "attempt" not in st and now - st.get("checked_at", 0) >= EVERY_S and now - st.get("tried_at", 0) >= RETRY_S:
                st.update(tried_at=now, attempt={"at": now}); due.append(1)
        update(state, claim)
        if due:
            try: pid = start(state)
            except Exception as e: failed(state, f"the upload process could not be started ({type(e).__name__})", log, 0, None)
            else: update(state, lambda st: st["attempt"].update(pid=pid) if st.get("attempt") == {"at": now} else None)
        st = _load(state)
    elif st.get("carded", 0) <= st.get("connected_at", 0) and now - st.get("card_at", 0) >= RETRY_S:
        mine = {"card_at": now}
        try: mine["carded"] = now if card(size_mb(), st.get("connected_at", 0)) else 0
        except Refused as e:       # the settings or the names list are missing: an agent's step, not the owner's
            if not st.get("setup_said") and alarm("BACKUP", "setup", f"BACKUP (#5321): the backup cannot be set up: {e}. Who must act: the orchestrator: copy tools/backup/backup.example.toml to the private folder and set this machine's paths.") not in NOT_SENT:
                mine["setup_said"] = True
        except Exception as e: log(f"backup to-do item failed: {type(e).__name__}")
        st = update(state, lambda st: st.update(mine))
    told = st.get("held_alarmed")                   # the counts of the last alarm of this hold; True = said by an older version
    if told is True:
        told = st.get("held")
        update(state, lambda new: new.update(held_alarmed=new["held"]) if new.get("held") and new.get("held_alarmed") is True else None)
    if st.get("held") and st.get("counts") and (not told or shrunk(st["held"], told)):      # again when it falls much further
        text = (f"BACKUP (#5697): the backup on Google Drive shrank by more than 30 %, so no old copy is removed. {held_line(st['counts'], st['held'])}. Who must act: the orchestrator: "
                "run `python3 tools/backup/backup.py size` to see what is left out and fix the list, the rights or the names list. Only if the smaller size is meant "
                "(looked at and explained), run `python3 tools/backup/drive.py accept --copy NAME` with the newest copy (a wrong name is answered with the right one).")
        said = st["held"]
        if alarm("BACKUP", "shrunk", text) not in NOT_SENT: update(state, lambda st: st.update(held_alarmed=said) if st.get("held") else None)
    old = st.get("restore_at")
    if old and now - old > OLD_S and st.get("old_alarmed") != old:      # once per copy
        text = (f"BACKUP (#6460): the copy a restore from Google Drive takes is from {israel_time.fmt(old)} Israel time, more than 2 days old: what changed since would be lost. "
                "Who must act: the orchestrator: run `python3 tools/backup/drive.py upload`; an error is the cause, else newer copies are held as much smaller: explain that, then `drive.py accept --copy NAME`.")
        if alarm("BACKUP", "old", text) not in NOT_SENT: update(state, lambda new: new.update(old_alarmed=old))
    since = st.get("checked_at") or st.get("connected_at")
    runs_s = now - st["attempt"]["at"] if st.get("attempt") else None       # a fresh attempt gets an hour to end the outage; a hung one does not
    if since and now - since > LATE_S and not st.get("alarmed") and (runs_s is None or runs_s >= RETRY_S):
        last = israel_time.fmt(st["checked_at"]) + " Israel time" if st.get("checked_at") else "never"
        do = ("run `python tools/backup/drive.py upload` to see the error; if Google refused the login, put `python tools/backup/drive.py connect` on the owner to-do list." if connected() else
              "the daily upload is not connected on this machine: put `python tools/backup/drive.py connect` on the owner to-do list.")
        text = (f"BACKUP (#5321): no checked backup on Google Drive for over 26 h (last: {last}; last error: {st.get('error') or 'none'}{'; an upload is still running' if runs_s else ''}). Who must act: the orchestrator: {do}")
        if alarm("BACKUP", "drive", text) not in NOT_SENT:
            update(state, lambda new: new.update(alarmed=True) if new.get("checked_at") == st.get("checked_at") else None)      # a backup checked meanwhile ended this outage


def main(argv):
    ap = argparse.ArgumentParser(prog="drive.py"); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("connect"); sub.add_parser("upload").add_argument("--state", type=Path, help="the state file to write (the watchdog passes its own)")
    acc = sub.add_parser("accept"); acc.add_argument("--copy", metavar="NAME", required=True, help="the newest checked backup on Drive, after its smaller size was explained")
    for name in ("restore", "test-restore"):
        r = sub.add_parser(name); r.add_argument("--key", type=Path, required=True, help="the private key file made by backup.py new-key")
        if name == "restore": r.add_argument("--to", type=Path); r.add_argument("--overwrite", action="store_true"); r.add_argument("--copy", metavar="NAME", help="this backup on Drive, not the newest one")
        else: r.add_argument("--from", dest="source", choices=("factory",), help="fetch the sealed copy over SSH")
    sub.add_parser("export-test-copy")
    a = ap.parse_args(argv)
    os.umask(0o077)
    try:
        if str(getattr(a, "key", "")) == "-":
            raise Refused(f"use a local key file on the PC: {TEST_COMMAND}")
        if a.cmd == "connect":
            public = backup.settings()[0]
            if not public.is_file(): raise Refused("no key yet: run `python3 tools/backup/backup.py new-key <new file off this machine>` first")
            say = lambda line: print(line, flush=True)
            say("adding up the size of the backup (file sizes only) ...")
            print(f"the backup is up to {size_mb(say):.1f} MB (before packing); your Drive keeps the copies of the last 14 days")
            if ask("connect Google Drive and upload it daily? [y/N] ").strip().lower() != "y": raise Refused("not connected: nothing was sent")
            login(daily=True)
        elif a.cmd == "upload":
            state = a.state or state_file(); n, counts, held = attempt(state, by="daily" if a.state else "by hand")
            print(f"on Drive and checked: {n / 1e6:.1f} MB")
            if held: print(f"much smaller, nothing was pruned. {held_line(_load(state)['counts'], counts)}")
        elif a.cmd == "restore": print(f"from {restore(a.key, a.to, a.overwrite, a.copy)}")
        elif a.cmd == "accept": accept(a.copy, state_file()); print(f"accepted: {a.copy} counts as good, a restore takes it")
        elif a.cmd == "export-test-copy": export_test_copy(sys.stdout.buffer)
        else:
            if a.source != "factory": raise Refused(f"run on the PC: {TEST_COMMAND}")
            ok, line = test_restore(a.key)
            print(line); return 0 if ok else 1
    except Refused as e: print(f"backup: {e}", file=sys.stderr); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

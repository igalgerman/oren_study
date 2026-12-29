"""#5321 tools/backup/drive.py on a fake Google (sign-in + Drive) and made-up folders only; no network, no real private folder.
Run: python3 tools/test_backup_drive.py"""
import calendar, contextlib, http.client, io, json, os, re, signal, subprocess, sys, tempfile, time, urllib.parse
from pathlib import Path
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp(prefix="backup-drive-test-"))
os.environ.update(OREN_TEST="1", RUNNER_RUNS=str(TMP / "runs-guard"), OREN_HOME=str(TMP / "pc/private"))
for k in [k for k in os.environ if k.startswith("PRIVATE_")]: del os.environ[k]
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "backup"))
import drive, backup, scrub

H = 3600
NOW = 1_800_000_000


def rfc(t): return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))     # Drive's createdTime


class Fake:
    """Google sign-in and Drive v3, as far as drive.py uses them. `fail` = which calls go wrong."""
    def __init__(self): self.files, self.n, self.log, self.fail, self.pending = {}, 0, [], set(), {}
    before_list = None     # run once, before the next list: a second upload between the check and the clean-up
    def __call__(self, method, url, headers=None, data=None):
        u = urllib.parse.urlsplit(url); q = dict(urllib.parse.parse_qsl(u.query)); path = u.path
        self.log.append((method, path))
        def j(code, d, h=None): return code, h or {}, json.dumps(d).encode()
        if "network" in self.fail: raise backup.Refused("no network")
        if path == "/device/code": return j(200, {"device_code": "dc", "user_code": "ABCD-EFGH", "verification_url": "https://example.test/device", "interval": 0, "expires_in": 60})
        if path == "/token":
            form = dict(urllib.parse.parse_qsl(data.decode()))
            assert form["client_id"] == "cid" and form["client_secret"] == "csecret", form
            if form["grant_type"] == "refresh_token":
                return j(400, {"error": "invalid_grant"}) if "revoked" in self.fail else j(200, {"access_token": "at"})
            if "slow" not in self.pending: self.pending["slow"] = 1; return j(428, {"error": "authorization_pending"})
            return j(200, {"access_token": "at", "refresh_token": "rt-secret"})
        assert headers["Authorization"] == "Bearer at", (method, url)
        if path == "/upload/drive/v3/files" and method == "POST":
            if "upload" in self.fail: return j(500, {})
            self.n += 1; self.pending[f"s{self.n}"] = json.loads(data); return j(200, {}, {"location": f"https://www.googleapis.com/session/s{self.n}"})
        if path.startswith("/session/"):
            if "put" in self.fail: return j(503, {})
            fid = f"f{self.n}"; meta = self.pending[path.rsplit("/", 1)[1]]
            self.files[fid] = {"name": meta["name"], "appProperties": {}, "data": data[:-1] if "corrupt" in self.fail else data, "createdTime": rfc(calendar.timegm(time.strptime(meta["name"], "factory-backup-%Y%m%dT%H%M%SZ.bin")))}
            return j(200, {"id": fid})
        if path == "/drive/v3/files":
            assert "trashed" in q["q"]
            if self.before_list: hook, self.before_list = self.before_list, None; hook()
            rows = [{"id": i, **{k: v for k, v in f.items() if k != "data"}} for i, f in self.files.items()]
            return j(200, {"files": sorted(rows, key=lambda r: r["createdTime"], reverse=True)})
        fid = path.rsplit("/", 1)[1]
        if method == "GET": return (500, {}, b"") if "read" in self.fail else (200, {}, self.files[fid]["data"])
        if method == "PATCH":
            if "mark" in self.fail: return j(500, {})
            self.files[fid]["appProperties"].update(json.loads(data)["appProperties"]); return j(200, {})
        if method == "DELETE":
            if "delete" in self.fail: return j(500, {})
            del self.files[fid]; return 204, {}, b""
        raise AssertionError((method, url))


def put(p, text):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); return p

def machine(name):
    """One made-up PC; OREN_HOME and the tool point at it. -> {entry: path}."""
    d = TMP / name; home = d / "private"; home.mkdir(parents=True, exist_ok=True)
    scrub.HOME = home; os.environ["OREN_HOME"] = str(home)
    return {"runs": d / "checkout/.runs", "private": home}

def fill(places):
    put(places["private"] / "private_names.txt", "Dummykid\n")
    put(places["private"] / "backup.toml", "[pack]\n" + "\n".join(f"{k} = {json.dumps(v.as_posix())}" for k, v in places.items()))
    put(places["runs"] / "owner_q.json", '{"open": 2}'); put(places["private"] / "notes.md", "check the lanes\n")

def cli(*args, answers=()):
    """-> (rc, stdout, stderr). `answers` = what is typed, in order."""
    typed = iter(answers); drive.ask = drive.ask_secret = lambda prompt: (print(prompt, end=""), next(typed))[1]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try: rc = drive.main(list(map(str, args)))
        except SystemExit as e: rc = e.code
    return rc, out.getvalue(), err.getvalue()


g = Fake(); real_http = drive.http; drive.http = g; drive.sleep = lambda s: None
# no network in tests, whatever the folders hold
try: real_http("GET", "https://www.googleapis.com/drive/v3/files"); raise SystemExit("real network in a test")
except backup.Refused: pass

pc = machine("pc"); fill(pc); key = TMP / "usb/pc.pem"
STATE = TMP / "state.json"
alarms, cards, olds = [], [], []      # olds: the "restore would take an old copy" alarm (#6460, section 9b), kept apart from the others
def here(now):
    """The attempt of a tick, run in this process at the tick's time (section 10 starts the real one)."""
    def start(state):
        with contextlib.suppress(backup.Refused): drive.attempt(state, now)
        return os.getpid()
    return start
def tick(now, card_ok=True):
    drive.tick(state=STATE, now=now, start=here(now), alarm=lambda *a: (olds if a[1] == "old" else alarms).append(a) or "told", card=lambda mb, since=0: cards.append(mb) or card_ok, log=lambda m: None)
    return json.loads(STATE.read_text(encoding="utf-8"))

# 1. not connected: nothing goes to Google; ONE owner to-do item that carries the size; a failed card is tried again
tick(NOW, card_ok=False); tick(NOW + 300); tick(NOW + H + 1); tick(NOW + 100 * H)
assert g.log == [] and alarms == [] and len(cards) == 2 and cards[0] > 0, (g.log, alarms, cards)
item = drive.card_item(12.34, repo="o/a")
assert item["key"] == "infra:o.a:backup-drive-connect", item
assert drive.card_item(12.34, repo="o/a", since=NOW)["key"] == "infra:o.a:backup-drive-connect-1800000000"
assert len(item["steps_he"]) == 3 and all(len(s) <= 200 for s in item["steps_he"]) and "12.3" in item["title_he"] and "checkout" in item["title_he"] and item["check"] == "drive-connected", item
rc, out, err = cli("upload"); assert rc == 1 and "connect" in err and g.log == [], (rc, out, err)

# 2. connect: needs the key pair first, shows the size before it asks; "no" sends nothing
rc, out, err = cli("connect", answers=["y"]); assert rc == 1 and "new-key" in err and g.log == [], (out, err)
assert backup.main(["new-key", str(key)]) == 0
rc, out, err = cli("connect", answers=["n"]); assert rc == 1 and "MB" in out and g.log == [] and not drive.token_file().exists(), (out, err)
# 2b. #5493: the first line comes before the files are walked, progress follows, and the size is from file sizes only: no file is scanned
for i in range(1500): put(pc["runs"] / f"many/{i}.txt", "x" * 1000)
put(pc["runs"] / "77/worker1.log", "x" * 5_000_000)          # left out by its path: not counted
def no_read(*a, **k): raise AssertionError("file content read for a size")
said, at_walk, real = io.StringIO(), [], (backup.by_content, Path.read_bytes, os.walk)
def walk(*a, **k): at_walk.append(said.getvalue()); return real[2](*a, **k)
backup.by_content, Path.read_bytes, os.walk = no_read, no_read, walk
drive.ask = lambda prompt: "n"
try:
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()): assert drive.main(["connect"]) == 1
finally: backup.by_content, Path.read_bytes, os.walk = real
lines = said.getvalue().splitlines()
assert at_walk and at_walk[0].strip(), "something is printed before the first folder is walked"
assert [x for x in lines if "1000 files" in x] and all(any(x.strip().startswith(f"{n}:") for x in lines) for n in pc), lines
assert "up to 1.5 MB" in said.getvalue(), said.getvalue()
import shutil; shutil.rmtree(pc["runs"] / "many"); shutil.rmtree(pc["runs"] / "77")
import owner_todo as OT
ctx = OT.Ctx(now=NOW, cfg={})
assert OT.run_check("drive-connected", "o/a", ctx) is False
rc, out, err = cli("connect", answers=["y", "cid", "csecret"])
assert rc == 0 and out.index("MB") < out.index("ABCD-EFGH") and "csecret" not in out + err and "rt-secret" not in out + err, (rc, out, err)
assert json.loads(drive.token_file().read_text())["refresh_token"] == "rt-secret" and OT.run_check("drive-connected", "o/a", ctx) is True
if os.name != "nt": assert drive.token_file().stat().st_mode & 0o077 == 0

# 3. upload: encrypted, read back, marked
g.log.clear(); st = tick(NOW)
assert st["checked_at"] == NOW and len(g.files) == 1 and alarms == [], (st, g.files, alarms)
(first,) = g.files; f = g.files[first]
assert f["appProperties"] == {"checked": "1", "held": "0"} and f["data"].startswith(backup.MAGIC) and b"owner_q" not in f["data"]
# A client exception while starting the upload produces a CLI error and a failure record.
class TokenResponse(io.BytesIO):
    status, headers = 200, {}

def broken_upload(req, **kwargs):
    if req.full_url.endswith("/token"):
        return TokenResponse(b'{"access_token": "at"}')
    assert req.full_url == drive.UPLOAD
    raise http.client.IncompleteRead(b"partial response")

error_state = TMP / "http-error.json"
with (patch.dict(os.environ, {"OREN_TEST": ""}),
      patch.object(drive, "http", real_http),
      patch.object(urllib.request, "urlopen", broken_upload)):
    rc, out, err = cli("upload", "--state", error_state)
error = "Google could not be reached (IncompleteRead)"
assert rc == 1 and error in err, (rc, out, err)
assert json.loads(error_state.read_text())["error"] == error
assert f"backup to Drive failed: {error}" in (TMP / "watchdog.log").read_text()

n = len(g.log); tick(NOW + 23 * H); assert len(g.log) == n, "once a day"
g.log.clear(); tick(NOW + 24 * H)
assert len(g.files) == 2 and first in g.files, "the copy of yesterday stays (#5490)"

# 3b. #5490: the copies of the last 14 days stay; only older ones go, and only after the new one was read back and marked
def ages(now): return sorted(round((now - calendar.timegm(time.strptime(f["createdTime"], "%Y-%m-%dT%H:%M:%S.000Z"))) / (24 * H), 2) for f in g.files.values())
for day in range(2, 14): tick(NOW + day * 24 * H)
assert ages(NOW + 13 * 24 * H) == list(range(14)) and first in g.files, ages(NOW + 13 * 24 * H)
# what the tool did not name this way is never removed, however old
others = ["factory-backup-99.bin", "factory-backup-notes.txt", "factory-backup-20200101T000000Z.bin (1)", "factory-backup-20200101T000000Z.zip", "old factory-backup-20200101T000000Z.bin"]
for i, name in enumerate(others): g.files[f"other{i}"] = {"name": name, "appProperties": {}, "data": b"not ours", "createdTime": rfc(NOW - 1000 * 24 * H)}
g.log.clear(); tick(NOW + 16 * 24 * H)
assert first not in g.files and all(f"other{i}" in g.files for i in range(len(others))), g.files
for i in range(len(others)): del g.files[f"other{i}"]
assert ages(NOW + 16 * 24 * H) == [0] + list(range(3, 15)), ages(NOW + 16 * 24 * H)
order = [m for m, p in g.log if (m, p) != ("POST", "/token")]
assert order.index("GET") < order.index("PATCH") < order.index("DELETE"), g.log

# 3c. two uploads at once: neither removes the other's copy
g.before_list = lambda: drive.upload(NOW + 16 * 24 * H + 60)
drive.upload(NOW + 16 * 24 * H + 30)
both = {"factory-backup-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(NOW + 16 * 24 * H + t)) + ".bin" for t in (30, 60)}
assert both <= {f["name"] for f in g.files.values()} and all(f["appProperties"] == {"checked": "1", "held": "0"} for f in g.files.values()), sorted(f["name"] for f in g.files.values())

# 4. a failed or partial upload removes nothing, also when the copies are older than 14 days; ONE alarm with a named action after 26 h; success ends it
base = NOW + 17 * 24 * H; tick(base); late = base + 30 * 24 * H; good = dict(g.files)
STATE.write_text(json.dumps({**json.loads(STATE.read_text()), "checked_at": late}))
for i, why in enumerate(("network", "revoked", "upload", "put", "corrupt", "read", "mark")):
    g.fail = {why}; st = tick(late + 24 * H + i * 600)
    assert st["checked_at"] == late and g.files == good, (why, g.files)
    st["tried_at"] = 0; STATE.write_text(json.dumps(st))
g.fail = {"upload"}; alarms.clear()
tick(late + 26 * H - 60); assert alarms == [], "26 h is still fine"
tick(late + 26 * H + 60); tick(late + 27 * H); tick(late + 40 * H)
import israel_time; assert f"last: {israel_time.fmt(late)} Israel time" in alarms[0][2], alarms      # #5260
assert len(alarms) == 1 and alarms[0][0] == "BACKUP" and "drive.py upload" in alarms[0][2] and "Who must act" in alarms[0][2], alarms
g.fail = {"delete"}; st = tick(late + 41 * H)
assert st["checked_at"] == late + 41 * H and len(g.files) == len(good) + 1 and not st.get("alarmed"), "a checked copy counts even when the old ones could not be removed"
g.fail = set(); tick(late + 66 * H); assert len(g.files) == 2, "left-overs go with the next good one"
g.fail = {"upload"}; alarms.clear(); tick(late + 93 * H); assert len(alarms) == 1, "a new outage alarms again"
g.fail = set()

# 4b. connected, never one good copy: the alarm comes 26 h after the connect was first seen
STATE.unlink(); alarms.clear(); g.fail = {"upload"}; tick(NOW); tick(NOW + 25 * H); assert alarms == []
tick(NOW + 27 * H); assert len(alarms) == 1 and "never" in alarms[0][2], alarms
g.fail = set()
# 4c. the login file is gone after a good backup: still alarmed, nothing sent
tick(NOW + 30 * H); token = drive.token_file().read_text(); drive.token_file().unlink(); alarms.clear(); g.log.clear()
tick(NOW + 60 * H); assert len(alarms) == 1 and g.log == [], (alarms, g.log)
put(drive.token_file(), token)

# 4d. an alarm answered "deferred" was not sent: raised again on the next tick, for both alarms
def deferred_once(first, second):
    answers = iter(["deferred", "told", "told"]); got = []
    for t in (first, second, second + H):
        drive.tick(state=STATE, now=t, start=here(t), alarm=lambda *a: got.append(a) or next(answers), card=lambda mb, since=0: True, log=lambda m: None)
    return got
STATE.unlink(); g.fail = {"upload"}; tick(NOW)
assert len(deferred_once(NOW + 27 * H, NOW + 28 * H)) == 2
g.fail = set()

# 5. test restore: one line, the temp folder is gone, a broken archive fails
rc, out, err = cli("upload"); assert rc == 0, (out, err)
put(pc["runs"] / "new.json", "x"); put(pc["private"] / "notes.md", "changed later\n"); os.utime(pc["private"] / "notes.md", (NOW, NOW))
before = sorted(Path(tempfile.gettempdir()).glob("test-restore-*"))
rc, out, err = cli("test-restore", "--key", key)
assert rc == 0 and len(out.strip().splitlines()) == 1 and "test restore ok" in out and "1 changed since" in out, (rc, out, err)
assert sorted(Path(tempfile.gettempdir()).glob("test-restore-*")) == before
# same time, other bytes = not what was packed
st0 = (pc["runs"] / "owner_q.json").stat(); put(pc["runs"] / "owner_q.json", '{"open": 3}'); os.utime(pc["runs"] / "owner_q.json", (st0.st_atime, st0.st_mtime))
rc, out, err = cli("test-restore", "--key", key); assert rc == 1 and "FAILED" in out and len(out.strip().splitlines()) == 1, (rc, out, err)
put(pc["runs"] / "owner_q.json", '{"open": 2}')
# written while it was being packed: the old bytes keep the old time, so it is "changed since", not a failure
real_read = Path.read_bytes
def read_then_write(p):
    data = real_read(p)
    if p.name == "new.json": p.write_text("y", encoding="utf-8"); os.utime(p, (NOW + 5, NOW + 5))
    return data
put(pc["private"] / "notes.md", "check the lanes\n"); os.utime(pc["runs"] / "new.json", (NOW, NOW)); Path.read_bytes = read_then_write
try: rc, out, err = cli("upload")
finally: Path.read_bytes = real_read
assert rc == 0, (out, err)
rc, out, err = cli("test-restore", "--key", key); assert rc == 0 and "test restore ok" in out, (rc, out, err)

# 6. a fresh machine: one command signs in, fetches the newest checked backup and restores it
g.files["junk"] = {"name": "factory-backup-99.bin", "appProperties": {}, "data": b"half an upload", "createdTime": rfc(NOW + 999 * 24 * H)}
g.pending.pop("slow", None); srv = machine("srv"); there = TMP / "there"
rc, out, err = cli("test-restore", "--key", key, answers=["cid", "csecret"])      # nothing here yet: it opens, but it was compared with nothing (#5260)
assert rc == 1 and "nothing to compare with" in out and "test restore ok" not in out, (rc, out, err)
drive.token_file().unlink(); g.pending.pop("slow", None)
rc, out, err = cli("restore", "--key", key, "--to", there, answers=["cid", "csecret"])
assert rc == 0 and (there / "runs/owner_q.json").read_text() == '{"open": 2}' and (there / "private/notes.md").read_text() == "check the lanes\n", (rc, out, err)
# the restore's login turns nothing on: the new machine is set up afterwards, ticks, nothing is uploaded or removed
fill(srv); assert backup.main(["new-key", str(TMP / "usb/srv.pem")]) == 0
assert drive.token_file().exists() and OT.run_check("drive-connected", "o/a", ctx) is False
STATE.unlink(); g.log.clear(); left = set(g.files); tick(NOW); tick(NOW + 30 * H)
assert g.log == [] and set(g.files) == left, (g.log, g.files)
# test-restore with no saved login shows Google's address and code
drive.token_file().unlink(); g.pending.pop("slow", None)
rc, out, err = cli("test-restore", "--key", key, answers=["cid", "csecret"]); assert "ABCD-EFGH" in out, (rc, out, err)
g.files.clear(); rc, out, err = cli("restore", "--key", key, "--to", TMP / "none"); assert rc == 1 and "no checked backup" in err and not (TMP / "none").exists(), (out, err)

# 6b. #5260: a disaster restore put the old state back (an item was made, a copy checked) but the login is not the daily one: a new to-do item, and the alarm names `connect`
for old in ({"carded": True}, {"carded": NOW - 50 * H}):
    STATE.write_text(json.dumps({**old, "connected_at": NOW - 40 * H, "checked_at": NOW - 30 * H})); cards.clear(); alarms.clear()
    for t in range(0, 80, 2): tick(NOW + t * H)
    assert len(cards) == 1 and len(alarms) == 1 and "drive.py connect" in alarms[0][2] and "drive.py upload" not in alarms[0][2], (cards, alarms)
# A finished first-connect item must not absorb the reconnect request.
import console_mirror as CM
first = dict(drive.card_item(1), status="done")
rows = {first["key"]: first.copy()}
connected_at = NOW - 40 * H
STATE.write_text(json.dumps({"carded": NOW - 50 * H, "connected_at": connected_at, "checked_at": NOW - 30 * H}))
with patch.object(CM, "conf", return_value={"url": "x"}), \
     patch.object(OT, "fetch", side_effect=lambda c, what: list(rows.values())), \
     patch.object(OT, "push", side_effect=lambda c, item: rows.__setitem__(item["key"], dict(item)) or True) as push:
    drive.tick(state=STATE, now=NOW, alarm=lambda *a: "told")
    assert push.call_count == 1, "the restored machine needs one new open item"
    assert rows[first["key"]] == first
    _, reconnect = rows.values()
    assert reconnect.get("status", "open") == "open", reconnect
    assert drive.card(drive.size_mb(), connected_at) is True
    assert push.call_count == 1 and list(rows.values()) == [first, reconnect], rows
# connected again, then lost again: again one item
drive.token_file().write_text(json.dumps({**json.loads(token), "daily": True})); tick(NOW + 90 * H); tick(NOW + 91 * H)
drive.token_file().unlink(); cards.clear(); tick(NOW + 92 * H); tick(NOW + 94 * H); assert len(cards) == 1, cards
put(drive.token_file(), token)

# 7. a machine with no settings file: one alarm that names the step, no card, nothing sent
bare = machine("bare"); STATE.unlink()
assert len(deferred_once(NOW, NOW + 300)) == 2
STATE.unlink(); alarms.clear(); cards.clear(); g.log.clear()
tick(NOW); tick(NOW + 30 * H)
assert len(alarms) == 1 and "backup.example.toml" in alarms[0][2] and cards == [] and g.log == [], (alarms, cards)

# 8. the watchdog runs the step in its own thread, with the real start of the upload (no `start` passed)
src = (ROOT / "tools/runner/watchdog.py").read_text(encoding="utf-8")
assert 'bg_run("backup_tick", backup_tick)' in src and "def backup_tick" in src and "drive.tick(" in src
assert "start=" not in src[src.index("drive.tick("):].split("\n", 1)[0]
# #5260: a changed backup.py works from the next tick on, not after the watchdog's next restart
import ast, importlib, types
body = next(ast.get_source_segment(src, f) for f in ast.parse(src).body if isinstance(f, ast.FunctionDef) and f.name == "backup_tick"); fresh, lines = [], []
env = {"sys": sys, "Path": Path, "__file__": str(ROOT / "tools/runner/watchdog.py"), "R": types.SimpleNamespace(RUNS=TMP / "wd"), "alarm": lambda *a, **k: "told", "log": lines.append,
       "importlib": types.SimpleNamespace(reload=lambda m: fresh.append(m.__name__))}
real_tick, drive.tick = drive.tick, lambda **k: fresh.append("tick")
try: exec(body, env); env["backup_tick"]()
finally: drive.tick = real_tick
assert fresh == ["backup", "drive", "tick"] and not lines, (fresh, lines)

# 8b. #5260: a copy whose time Drive does not say is never removed, and the new copy still counts
fill(machine("odd")); assert backup.main(["new-key", str(TMP / "usb/odd.pem")]) == 0; put(drive.token_file(), token)
for odd in ({}, {"createdTime": "soon"}, {"createdTime": None}):
    g.files.clear(); name = "factory-backup-20200101T000000Z.bin"
    g.files["old"] = {"name": name, "appProperties": {"checked": "1"}, "data": b"full", **odd}
    real_g, drive.http = drive.http, lambda m, u, h=None, d=None: g(m, u, h, d) if not u.startswith(drive.API + "?") else (200, {}, json.dumps({"files": [{"id": i, **{k: v for k, v in f.items() if k != "data"}} for i, f in g.files.items()]}).encode())
    try: assert drive.upload(NOW + 300 * 24 * H)[2] is False and set(g.files) >= {"old"} and len(g.files) == 2, (odd, g.files)
    finally: drive.http = real_g
# the new copy's own time is odd: nothing is old enough, nothing is removed
g.before_list = lambda: [f.update(createdTime="soon") for i, f in g.files.items() if i != "old"]; g.files["old"]["createdTime"] = rfc(0)
drive.upload(NOW + 301 * 24 * H); assert "old" in g.files, g.files

# 9. #5697: the counts of a run are kept; files or bytes down by more than 30 % against the last checked run = nothing is pruned, ONE alarm with the counts
shr = machine("shrink"); fill(shr); STATE.unlink(missing_ok=True); g.files.clear(); g.fail = set(); alarms.clear()
assert backup.main(["new-key", str(TMP / "usb/shrink.pem")]) == 0
put(drive.token_file(), json.dumps({"client_id": "cid", "client_secret": "csecret", "refresh_token": "rt-secret", "daily": True}))
for i in range(10): put(shr["runs"] / f"secretname{i}.txt", "x" * 1000)
put(shr["runs"] / "77/worker1.log", "printed")
with contextlib.redirect_stdout(io.StringIO()): made = backup.make(TMP / "made.bin", backup.settings()[1], backup.settings()[0])
# runs: owner_q.json (11 bytes) + 10 x 1000; private: notes.md (16), backup.toml, backup.pub, the Drive login; left out: the session log and the names list
own = sum((shr["private"] / n).stat().st_size for n in ("backup.toml", "backup.pub", drive.TOKEN))
assert made == {"files": 15, "bytes": 11 + 10_000 + 16 + own, "left": {backup.TALK: 1, backup.ABOUT_CHILD: 1}}, made
T = NOW + 100 * 24 * H
assert tick(T)["counts"] == made
def old_copy(days): g.files[f"old{days}"] = {"name": "factory-backup-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(T - days * 24 * H)) + ".bin", "appProperties": {"checked": "1"}, "data": b"full", "createdTime": rfc(T - days * 24 * H)}
# a fall of less than 30 % prunes as before
for i in range(2): (shr["runs"] / f"secretname{i}.txt").unlink()
old_copy(20); st = tick(T + 24 * H)
assert "old20" not in g.files and st["counts"]["files"] == 13 and alarms == [], (st, alarms)
# bytes down by more than 30 % (the file count is not): held
for i in range(2, 6): put(shr["runs"] / f"secretname{i}.txt", "x")
old_copy(21); full = st["counts"]; st = tick(T + 48 * H)
assert "old21" in g.files and st["counts"] == full and st["held"]["files"] == 13 and st["checked_at"] == T + 48 * H, (st, g.files)
assert len(alarms) == 1 and alarms[0][0] == "BACKUP", alarms
assert g.files[max((i for i in g.files if i.startswith("f")), key=lambda i: g.files[i]["createdTime"])]["appProperties"] == {"checked": "1", "held": "1"}, "a held copy is marked on Drive"
text = alarms[0][2]; assert "last run that was not held" in text, text
assert all(str(n) in text for n in (full["bytes"], st["held"]["bytes"], 13)) and f"{backup.TALK}: 1" in text and "secretname" not in text and "Who must act" in text, text
# A marked held copy is skipped. A legacy copy without the mark is reported.
latest = max(g.files.values(), key=lambda f: f["createdTime"])
assert latest["appProperties"] == {"checked": "1", "held": "1"}
restore_key = TMP / "usb/shrink.pem"
rc, out, err = cli("restore", "--key", restore_key, "--to", TMP / "before-hold")
assert rc == 0 and latest["name"] not in out, (rc, out, err)
assert (TMP / "before-hold/runs/secretname2.txt").read_text() == "x" * 1000
del latest["appProperties"]["held"]
rc, out, err = cli("restore", "--key", restore_key, "--to", TMP / "legacy-hold")
assert rc == 0 and latest["name"] in out and "no held mark" in err, (rc, out, err)
latest["appProperties"]["held"] = "1"
# the next day is still held (the shrunk run is not the new measure), by the CLI too; no second alarm
st = tick(T + 72 * H); assert "old21" in g.files and len(alarms) == 1, (alarms, g.files)
drive._save(drive.state_file(), json.loads(STATE.read_text()))
rc, out, err = cli("upload"); assert rc == 0 and "nothing was pruned" in out and "old21" in g.files, (out, err)
# #5260: a restore during a hold does not silently take the small copy: it stops, writes nothing and names both; --copy takes the one that is meant
copies = sorted((f["createdTime"], f["name"]) for f in g.files.values()); small = copies[-1][1]
whole = max((f["createdTime"], f["name"]) for f in g.files.values() if f["appProperties"].get("held") != "1")[1]; to = TMP / "during"; k = TMP / "usb/shrink.pem"
rc, out, err = cli("restore", "--key", k, "--to", to); assert rc == 0 and whole in out and small not in out and small in err and "--copy" in err and len(err.strip().splitlines()) == 1, (rc, out, err)
rc, out, err = cli("restore", "--key", k, "--to", TMP / "whole", "--copy", whole); assert rc == 0 and whole in out and (TMP / "whole/runs/secretname2.txt").stat().st_size == 1000, (rc, out, err)
rc, out, err = cli("restore", "--key", k, "--to", TMP / "small", "--copy", small); assert rc == 0 and (TMP / "small/runs/secretname2.txt").stat().st_size == 1, (rc, out, err)
rc, out, err = cli("restore", "--key", k, "--to", TMP / "none", "--copy", "no-such"); assert rc == 1 and "no checked backup no-such" in err and not (TMP / "none").exists(), err
for f in shr["runs"].glob("secretname*"): os.utime(f, (time.time() + 60,) * 2)      # written since the full copy, also within the same second
rc, out, err = cli("test-restore", "--key", k); assert rc == 0 and whole in out and small not in out, (rc, out, err)      # the drill takes what restore takes (#6063)
# one alarm per hold, and a new one when the archive falls much further (#5260)
for i in range(6, 10): put(shr["runs"] / f"secretname{i}.txt", "x")
st = tick(T + 73 * H + 23 * H); assert len(alarms) == 2 and str(st["held"]["bytes"]) in alarms[1][2] and "old21" in g.files, alarms
st = tick(T + 73 * H + 47 * H); assert len(alarms) == 2, alarms
# the flag of an older version (True) stays quiet; the counts removed by hand while an alarm still waits: no crash, and the 26 h check still runs
STATE.write_text(json.dumps({**st, "held_alarmed": True})); tick(T + 121 * H); assert len(alarms) == 2, alarms
STATE.write_text(json.dumps({k0: v for k0, v in st.items() if k0 not in ("counts", "held_alarmed")})); g.fail = {"upload"}
tick(T + 160 * H); assert len(alarms) == 3 and "over 26 h" in alarms[2][2], alarms
g.fail = set(); del alarms[1:]; T += 96 * H; STATE.write_text(json.dumps(st | {"checked_at": T - 24 * H, "tried_at": 0}))
for i in range(6, 10): put(shr["runs"] / f"secretname{i}.txt", "x" * 1000)
# the files are back: pruned again, the hold is gone
for i in range(6): put(shr["runs"] / f"secretname{i}.txt", "x" * 1000)
st = tick(T + 96 * H); assert "old21" not in g.files and "held" not in st and not st.get("held_alarmed"), st
# the file count down by more than 30 % (the bytes are not): held; a deferred alarm is raised again; the CLI says so
put(shr["runs"] / "big.txt", "x" * 100_000); st = tick(T + 120 * H)
for i in range(10): (shr["runs"] / f"secretname{i}.txt").unlink(missing_ok=True)
old_copy(22); answers = iter(["deferred", "told"]); got = []
for t in (T + 144 * H, T + 144 * H + 300, T + 144 * H + 600):
    drive.tick(state=STATE, now=t, start=here(t), alarm=lambda *a: got.append(a) or next(answers), card=lambda mb, since=0: True, log=lambda m: None)
assert len(got) == 2 and "old22" in g.files, got
drive._save(drive.state_file(), json.loads(STATE.read_text()))
rc, out, err = cli("upload"); assert rc == 0 and "nothing was pruned" in out and "old22" in g.files, (out, err)

# 9b. #6460: the copy a restore would take is more than 2 days old = one BACKUP alarm with its date; a looked-at hold is accepted by name, an unexplained one stays held
acc = machine("accept"); fill(acc); STATE.unlink(missing_ok=True); g.files.clear(); g.fail = set(); alarms.clear(); olds.clear()
assert backup.main(["new-key", str(TMP / "usb/acc.pem")]) == 0
put(drive.token_file(), token)
for i in range(10): put(acc["runs"] / f"{i}.txt", "x" * 1000)
A = NOW + 200 * 24 * H
assert tick(A)["restore_at"] == A
for i in range(10): (acc["runs"] / f"{i}.txt").unlink()
st = tick(A + 24 * H); assert st["held"] and st["restore_at"] == A and olds == [], st
tick(A + 48 * H); assert olds == [], "2 days is not more than 2 days"
st = tick(A + 72 * H); tick(A + 72 * H + 300)
assert len(olds) == 1 and olds[0][0] == "BACKUP" and israel_time.fmt(A) in olds[0][2] and "Who must act" in olds[0][2], olds
(shrunk_alarm,) = alarms; assert "drive.py accept --copy" in shrunk_alarm[2], shrunk_alarm
# unexplained: it stays held, the next run too; a wrong or an older copy is not accepted
newest, older = [f["name"] for f in drive.checked_copies(drive.access())][:2]
drive._save(drive.state_file(), st)
for wrong in ("no-such", older):
    rc, out, err = cli("accept", "--copy", wrong); assert rc == 1 and newest in err and json.loads(drive.state_file().read_text()) == st, (rc, out, err)
assert drive.pick(drive.checked_copies(drive.access()))["name"] != newest
g.fail = {"mark"}; rc, out, err = cli("accept", "--copy", newest); g.fail = set()
assert rc == 1 and json.loads(drive.state_file().read_text()) == st, "Drive did not take the mark: nothing changes here"
# looked at and accepted: a normal restore takes it, and the next run is measured against it
rc, out, err = cli("accept", "--copy", newest); assert rc == 0 and newest in out, (rc, out, err)
new = json.loads(drive.state_file().read_text())
assert new["counts"] == st["held"] and "held" not in new and "held_alarmed" not in new and new["restore_at"] == A + 72 * H, new
rc, out, err = cli("restore", "--key", TMP / "usb/acc.pem", "--to", TMP / "accepted"); assert rc == 0 and newest in out and not err, (rc, out, err)
STATE.write_text(json.dumps(new)); st = tick(A + 96 * H); assert "held" not in st and st["restore_at"] == A + 96 * H, st
rc, out, err = cli("accept", "--copy", newest); assert rc == 1 and "no hold" in err, (rc, out, err)

# 9c. #6460: `test-restore --key -` takes the private key from stdin and never writes it to a file
def with_stdin(data, *args):
    with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(data))): return cli(*args)
if hasattr(os, "memfd_create"):
    pem = (TMP / "usb/acc.pem").read_bytes()
    def holders(): return [f for f in TMP.rglob("*") if f.is_file() and f.read_bytes() == pem]
    before = holders()
    rc, out, err = with_stdin(pem, "test-restore", "--key", "-"); assert rc == 0 and "test restore ok" in out and holders() == before and "PRIVATE" not in out + err, (rc, out, err)
    rc, out, err = with_stdin(b"", "test-restore", "--key", "-"); assert rc == 1 and "no key" in err, (rc, out, err)
    drive.token_file().unlink(); g.log.clear()
    rc, out, err = with_stdin(pem, "test-restore", "--key", "-"); assert rc == 1 and "connect" in err and g.log == [], "stdin is the key: it cannot also answer a sign-in"
    put(drive.token_file(), token)

# 10. #6017: the upload is its own process. PROC is a real child process: `tick` = a watchdog that ticks and exits, else the upload it starts, held at Google until a `go` file
import procs
PROC, GO = put(TMP / "proc.py", f"""
import os, subprocess, sys, time
from pathlib import Path
sys.path[:0] = [{str(ROOT / "tools/backup")!r}, {str(ROOT / "tools/runner")!r}]
import drive
STATE, GO = Path(sys.argv[2]), Path(sys.argv[3])
Real = subprocess.Popen
def popen(cmd, **kw):
    assert Path(cmd[1]) == Path(drive.__file__) and cmd[2:] == ["upload", "--state", str(STATE)], cmd
    return Real([cmd[0], __file__, "upload", str(STATE), str(GO)], **kw)
if sys.argv[1] == "tick":
    subprocess.Popen = popen
    t0 = time.time(); drive.tick(state=STATE, alarm=lambda *a: "told")
    print(os.getpid(), time.time() - t0, flush=True); os._exit(3)
def google(*a):
    while not GO.exists(): time.sleep(0.02)
    raise drive.Refused("no network")
drive.http = google
sys.exit(drive.main(["upload", "--state", str(STATE)]))
"""), TMP / "go"
D = TMP / "proc-runs"; PST = D / "backup_drive.json"; LOG = D / "watchdog.log"
def state(): return json.loads(PST.read_text(encoding="utf-8")) if PST.exists() else {}
def log_lines(): return [x.split(" ", 2)[2] for x in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []
def until(what, ok):
    end = time.time() + 60
    while not ok():
        assert time.time() < end, (what, state(), log_lines(), [f.read_text() for f in D.glob("*.out")]); time.sleep(0.02)
def watchdog():
    p = subprocess.run([sys.executable, str(PROC), "tick", str(PST), str(GO)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert p.returncode == 3, p.stderr
    return int(p.stdout.split()[0])
def started(): return [x for x in log_lines() if "started" in x]
no_start = lambda s: (_ for _ in ()).throw(AssertionError("a second upload was started"))
def look(now, start=no_start):
    got = []; drive.tick(state=PST, now=now, start=start, alarm=lambda *a: got.append(a[2]) or "told", log=lambda m: drive.write_log(PST, m)); return got
RESULT = re.compile(r"backup to Drive failed: .+ \(\d+ s, peak memory \d+ MB\)")

# 10a. the step returns while the upload is held, the watchdog exits, the upload goes on and says how it ended: a start line and a result line
dog = watchdog(); until("the start line", started)
child = state()["attempt"]["pid"]
assert "(daily, " in started()[0] and child != dog and procs.alive(child) and not procs.alive(dog) and "error" not in state(), state()
if os.name != "nt": assert os.getsid(child) == child != os.getsid(0), "in the watchdog's session it would die with it"
# 10b. no second one while it runs: after a restart, past the hourly wait, by hand; the late alarm still comes for an upload that hangs
t = time.time()
watchdog(); assert look(t + H + 60) == [] and look(t + 27 * H), "an hour without a result is late"
assert procs.alive(child) and len(started()) == 1, log_lines()
real_wait, drive.WAIT_S = drive.WAIT_S, 0
try: drive.attempt(PST); raise SystemExit("a second upload by hand ran")
except backup.Refused as e: assert "running" in str(e), e
finally: drive.WAIT_S = real_wait
GO.write_text(""); until("the result", lambda: "attempt" not in state())
until("the result line", lambda: len(log_lines()) == 2)
assert state()["error"] == "no network" and RESULT.fullmatch(log_lines()[1]), (state(), log_lines())

# 10c. killed midway: the next tick names it, the 26 h alarm carries it, and it is tried again after the hourly wait, not before
GO.unlink(); PST.unlink(); LOG.unlink(); watchdog(); until("the start line", started)
child = state()["attempt"]["pid"]; t = time.time(); look(t)
os.kill(child, getattr(signal, "SIGKILL", signal.SIGTERM)); until("the end", lambda: not procs.alive(child))
assert look(t + 60) == [] and "died" in state()["error"] and "attempt" not in state(), state()
assert len(log_lines()) == 2 and RESULT.fullmatch(log_lines()[1]), log_lines()
text = look(t + 27 * H, start=lambda s: 1 << 30)       # tried again: this start dies before it says anything
assert text == [] and state()["attempt"]["pid"] == 1 << 30, (text, state())
(text,) = look(t + 27 * H + 60); assert "died" in text and "none" not in text, text

# 10d. a start that fails is an error too, and so is a watchdog that ended before it could note the process
PST.unlink(); LOG.unlink()
def no_process(s): raise OSError("no processes")
look(t, start=no_process); assert "OSError" in state()["error"] and "attempt" not in state() and "failed" in log_lines()[-1], (state(), log_lines())
PST.write_text(json.dumps({"connected_at": t, "tried_at": t, "attempt": {"at": t}})); look(t + 60); assert "died" in state()["error"], state()

# 10e. the lines of a good attempt; the watchdog log has nothing of the packed files
g.fail = set(); PST.unlink(); LOG.unlink(); look(t, start=here(t))
a, b = log_lines(); assert "started" in a and re.fullmatch(r"backup on Drive checked \(by hand\): \d+\.\d MB \(\d+ s, peak memory \d+ MB\)", b), (a, b)
assert state()["checked_at"] == t and state()["error"] == ""

# 10f. a result that lands while the step works (here: while it sends the alarm) is kept, and does not switch the next alarm off
def by_hand(rule, subject, text): drive.attempt(PST, t + 28 * H); return "told"
g.fail = {"upload"}; look(t + 25 * H, start=here(t + 25 * H)); g.fail = set()
drive.tick(state=PST, now=t + 27 * H - 1, start=lambda s: None, alarm=lambda *a: None, log=lambda m: None)
drive.update(PST, lambda s: s.pop("attempt", None))
drive.tick(state=PST, now=t + 27 * H, start=no_start, alarm=by_hand, log=lambda m: None)
st = state(); assert st["checked_at"] == t + 28 * H and st["error"] == "" and st["tried_at"] == t + 28 * H and not st["alarmed"], st
# ... and one that lands between the read and the write of the step's own change waits for it: the write is one locked step
import threading
order, inside = [], threading.Event()
def slow(s): inside.set(); time.sleep(0.3); order.append("step"); s["carded"] = True
th = threading.Thread(target=drive.update, args=(PST, slow)); th.start(); inside.wait()
drive.attempt(PST, t + 60 * H); order.append("result"); th.join()
st = state(); assert order == ["step", "result"] and st["checked_at"] == t + 60 * H and st["carded"] is True, (order, st)

print("test_backup_drive: ok")

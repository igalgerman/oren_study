#!/usr/bin/env python3
"""#6816 Only a file that the manager's own system user wrote is an instruction. Made-up files. Run: python3 tools/runner/test_manager_orders.py"""
import contextlib, io, json, os, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
RUNS = Path(tempfile.mkdtemp(prefix="runs-test-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"
import manager_orders as O, msg
if not hasattr(os, "getuid"): print("skip: no system users here"); sys.exit(0)

NOW = 1_800_000_000; BOX = Path(tempfile.mkdtemp()); BOX.chmod(0o755); MANAGER = 4242
def made_by(uid=MANAGER, folder=None):
    """The test cannot create files of another user: the owner is made up, everything else is what the system says."""
    def f(fd):
        st = os.fstat(fd); owner = folder if folder is not None and os.path.isdir(f"/proc/self/fd/{fd}") else uid
        return SimpleNamespace(st_uid=owner, st_mode=st.st_mode, st_nlink=st.st_nlink)
    return f
def put(oid, box=BOX, **kw):
    d = {"id": oid, "at": NOW - 60, "kind": "stop", "task": 7, "reason": "waits for 8", "until": NOW + 3600, **kw}
    p = box / f"{oid}.json"; p.write_text(json.dumps({k: v for k, v in d.items() if v is not ...})); p.chmod(0o644); return p
def why(oid, d=BOX, now=NOW, fstat=None):
    """'' = accepted, else why it is only a request."""
    try: O.take(oid, now=now, d=str(d), fstat=fstat or made_by(), uid=MANAGER); return ""
    except O.Request as e: return str(e)
def ids(): p = RUNS / O.STATE; return set(json.loads(p.read_text())) if p.exists() else set()

# good: accepted once, and the id is on disk before the caller gets it
put("a1"); assert why("a1") == "" and ids() == {"a1"}
assert "already" in why("a1")
put("a2", kind="order", place=1); put("a3", kind="restart", place=None); assert why("a2") == why("a3") == ""

# each of these is a request, and leaves no record
before = ids()
put("b1", at=NOW - 7200, until=NOW - 1); assert "expired" in why("b1")
put("b2", until=NOW - 60 + O.MAX_S + 1); assert "24 hours" in why("b2")
put("b3", at=NOW + 1); assert "future" in why("b3")
put("b4", until=NOW - 60); assert "24 hours" in why("b4")
for k in ("id", "at", "kind", "task", "reason", "until"): put("b5", **{k: ...}); assert why("b5"), k
put("b6", kind="order"); assert "place" in why("b6")
put("b7", place=2); assert "place" in why("b7")
for k in ("merge", "approve", "", None, ["stop"]): put("b8", kind=k); assert why("b8"), k
put("b9", id="a9"); assert "name" in why("b9")
for kw in (dict(task="7"), dict(task=True), dict(task=0), dict(reason=" "), dict(at=str(NOW)), dict(until=float(NOW + 9)), dict(kind="order", place="first"), dict(kind="order", place=0), dict(extra=1)):
    put("c1", **kw); assert why("c1"), kw
(BOX / "c2.json").write_text("{"); (BOX / "c3.json").write_text("[]"); (BOX / "c4.json").write_bytes(b"\xff"); (BOX / "c5.json").write_text("[" * 15000)
for i in ("c2", "c3", "c4", "c5"): assert "JSON" in why(i), i
put("c6", reason="x" * O.MAX_BYTES); assert "long" in why("c6")

# a link (also a hard one), another folder, a folder that is a link, something that is not a file
other = Path(tempfile.mkdtemp()); real = put("d1", box=other); (BOX / "d1.json").symlink_to(real); assert "link" in why("d1")
os.link(put("d2", box=other), BOX / "d2.json"); assert "plain file" in why("d2")
for i in (str(real), f"../{other.name}/d1", "d1.json", "", ".", "-x"): assert "id" in why(i), i
put("d3", box=other); assert "no such" in why("d3")
ln = other / "box"; ln.symlink_to(BOX); put("d4"); assert "folder" in why("d4", d=ln)
(BOX / "d5.json").mkdir(); os.mkfifo(BOX / "d6.json"); assert "plain file" in why("d5") and "plain file" in why("d6")

# only the one user counts: another ordinary user's folder and file, root's, our own, or a mix; one that others may write to
put("e1")
for u in (4343, MANAGER - 1, MANAGER + 1, 0, os.getuid()):
    assert "folder" in why("e1", fstat=made_by(uid=u)), u
    assert "file is not" in why("e1", fstat=made_by(uid=u, folder=MANAGER)), u
    assert "folder" in why("e1", fstat=made_by(uid=MANAGER, folder=u)), u
assert "folder" in why("e1", fstat=os.fstat)
# which user that is comes from the system, by the exact name; no such user, root, or we ourselves = a request
import pwd; real_pw = pwd.getpwnam; names = []
def users(uid):
    def f(n):
        names.append(n)
        if uid is None: raise KeyError(n)
        return SimpleNamespace(pw_uid=uid)
    return f
def who():
    try: return O.manager_uid()
    except O.Request as e: return str(e)
pwd.getpwnam = users(MANAGER); assert who() == MANAGER and names == ["manager"]
pwd.getpwnam = users(None); assert "no such user" in who()
for u in (0, os.getuid()): pwd.getpwnam = users(u); assert "of his own" in who(), u
pwd.getpwnam = users(None)
try: O.take("e1", now=NOW, d=str(BOX)); raise AssertionError("accepted without the user")
except O.Request as e: assert "no such user" in str(e)
pwd.getpwnam = users(MANAGER)
(BOX / "e1.json").chmod(0o664); assert "own" in why("e1"); (BOX / "e1.json").chmod(0o644)
BOX.chmod(0o777); assert "folder" in why("e1"); BOX.chmod(0o755)
assert ids() == before, "a request is never recorded"

# a record that cannot be read or written accepts nothing
(RUNS / O.STATE).write_text("broken"); assert "record" in why("e1"); (RUNS / O.STATE).unlink()
import atomic_io; w = atomic_io.write_text
def full(*a, **k): raise OSError("disk full")
atomic_io.write_text = full; assert "recorded" in why("e1"); atomic_io.write_text = w; assert why("e1") == ""

# the folder comes only from config.local.toml; none = a request
cfg = Path(tempfile.mkdtemp()); msg.shared_runs = lambda here: cfg / ".runs"
def cli(*a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): rc = O.main(list(a))
    return rc, out.getvalue()
assert cli("take", "e1")[0] == 1 and "no folder" in cli("take", "e1")[1]
(cfg / "config.toml").write_text(f'manager_orders_dir = "{BOX}"\n'); assert "no folder" in cli("take", "e1")[1], "never from the tracked file"
(cfg / "config.local.toml").write_text('manager_orders_dir = "orders"\n'); assert "no folder" in cli("take", "e1")[1]
(cfg / "config.local.toml").write_text(f'manager_orders_dir = "{BOX}"\n'); rc, out = cli("take", "e1"); assert rc == 1 and "not the manager's own" in out and str(BOX) not in out, out
assert cli("check", "e1")[0] == 2 and cli("take")[0] == 2
import time; t = int(time.time()); put("f1", at=t - 5, until=t + 600); keep = O.read.__defaults__; O.read.__defaults__ = (None, made_by())
rc, out = cli("take", "f1"); O.read.__defaults__ = keep
assert rc == 0 and json.loads(out)["task"] == 7 and "f1" in ids(), out
print("ok #6816 manager orders")

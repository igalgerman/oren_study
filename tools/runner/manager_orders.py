#!/usr/bin/env python3
"""#6816 Proof that an order, stop or restart comes from the manager (MANAGER.md, 'Proof of sender').
  python3 tools/runner/manager_orders.py take <id>   exit 0 + one JSON line = accepted, carry it out now; exit 1 + `request: <why>` = only a request
Accepted once: the id is recorded before the line is printed, so the same instruction is never carried out twice.
The folder comes only from `manager_orders_dir` in the main checkout's config.local.toml (never config.toml, never this repo). The proof is the system's file
rights, not that setting: folder and file must belong to exactly the system user `manager` and nobody else may write to them.
No such user, or we are that user = every instruction is a request. The folder and the file are opened once, never through a link, and the open file is what is checked.
It proves the sender only. The limits under 'Refuse' in MANAGER.md still hold, and it is never the owner's word.
State: .runs/manager_orders.json {id: until}; unreadable = nothing is accepted."""
import json, os, re, stat, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))

OWNER = "manager"
KINDS, STATE, LOCK = ("order", "stop", "restart"), "manager_orders.json", "manager_orders.lock"
MAX_S, MAX_BYTES, KEEP_S = 24 * 3600, 16384, 7 * 24 * 3600
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
FIELDS = {"id", "at", "kind", "task", "place", "reason", "until"}

class Request(Exception):
    """Not proven: the text says why."""

def folder():
    import localcfg, msg
    try: d = localcfg._read(msg.shared_runs(HERE).parent / localcfg.LOCAL).get("manager_orders_dir")
    except (OSError, ValueError): d = None
    if not isinstance(d, str) or not os.path.isabs(d): raise Request("no folder is set (manager_orders_dir)")
    return d

def manager_uid():
    """The uid of exactly that user. A process of his own, or root, proves nothing about the sender."""
    try:
        import pwd
        uid = pwd.getpwnam(OWNER).pw_uid
    except (ImportError, KeyError): raise Request("this system has no such user as the manager") from None
    if uid in (0, os.getuid()): raise Request("the manager is not a user of his own here")
    return uid

def _his(st, uid):
    """Belongs to him, and only he can write to it."""
    return st.st_uid == uid and not st.st_mode & 0o022

def read(oid, d, uid=None, fstat=os.fstat):
    """-> the file's bytes. Everything is checked on what was opened, so a swap between check and read changes nothing."""
    if not ID_RE.fullmatch(oid): raise Request("not an instruction id")
    uid = manager_uid() if uid is None else uid
    try: dfd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError: raise Request("the folder cannot be opened") from None
    try:
        if not _his(fstat(dfd), uid): raise Request("the folder is not the manager's own")
        try: fd = os.open(f"{oid}.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        except OSError: raise Request("no such instruction file, or it is a link") from None
        try:
            st = fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1: raise Request("not a plain file")
            if not _his(st, uid): raise Request("the file is not the manager's own")
            raw = os.read(fd, MAX_BYTES + 1)
        finally: os.close(fd)
    finally: os.close(dfd)
    if len(raw) > MAX_BYTES: raise Request("the file is too long")
    return raw

def _int(v): return type(v) is int
def check(raw, oid, now):
    """Pure: -> the instruction, or Request."""
    try: d = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError): raise Request("not readable JSON") from None
    if not isinstance(d, dict): raise Request("not readable JSON")
    if d.get("place", 0) is None: d.pop("place")
    want = FIELDS if d.get("kind") == "order" else FIELDS - {"place"}
    if set(d) != want: raise Request("fields missing or not known: " + ", ".join(sorted(map(str, set(d) ^ want)))[:200])
    if d["kind"] not in KINDS: raise Request("another kind")
    if d["id"] != oid: raise Request("the id is not the file's name")
    if not _int(d["task"]) or d["task"] < 1 or not isinstance(d["reason"], str) or not d["reason"].strip(): raise Request("no task or no reason")
    if "place" in d and (not _int(d["place"]) or d["place"] < 1): raise Request("place is not a number from 1")
    if not (_int(d["at"]) and _int(d["until"])): raise Request("at and until are whole seconds")
    if not 0 < d["until"] - d["at"] <= MAX_S: raise Request("until is not within 24 hours after at")
    if now < d["at"]: raise Request("at is in the future")
    if now > d["until"]: raise Request("it has expired")
    return d

def _record(d, runs, now):
    """The id, before anything is done. One taker at a time."""
    import atomic_io, fcntl
    runs.mkdir(parents=True, exist_ok=True); p = runs / STATE
    with open(runs / LOCK, "a+b") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try: seen = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except (OSError, ValueError): seen = None
        if not isinstance(seen, dict) or not all(type(v) in (int, float) for v in seen.values()): raise Request(f"the record of ids cannot be read ({STATE})")
        if d["id"] in seen: raise Request("this id was already carried out")
        seen = {k: v for k, v in seen.items() if now - v < KEEP_S}      # past its `until` an id fails anyway
        try: atomic_io.write_text(p, json.dumps({**seen, d["id"]: d["until"]}))
        except OSError: raise Request("the id could not be recorded") from None

def take(oid, runs=None, now=None, d=None, **kw):
    """-> the instruction, accepted and recorded. Raises Request."""
    import msg
    now = time.time() if now is None else now
    got = check(read(oid, folder() if d is None else d, **kw), oid, now)
    _record(got, msg._runs(runs), now)
    return got

def main(argv):
    if len(argv) != 2 or argv[0] != "take": print("usage: manager_orders.py take <id>", file=sys.stderr); return 2
    try: got = take(argv[1])
    except Request as e: print(f"request: {e}"); return 1
    print(json.dumps(got, ensure_ascii=False)); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

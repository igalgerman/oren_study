#!/usr/bin/env python3
"""#5316 (part of #5303) one command packs what the factory needs and GitHub does not hold into ONE encrypted file, one command restores it.
  python3 tools/backup/backup.py new-key                   once: makes the key file. Keep a copy of it OFF this machine: without it no archive opens
  python3 tools/backup/backup.py size                      file count, size and what is left out; writes nothing
  python3 tools/backup/backup.py make FILE                 packs the list into FILE (a new file)
  python3 tools/backup/backup.py restore FILE [--to DIR] [--overwrite]
        every entry goes back to its place in the settings file, or under DIR/<entry name> with --to; a target that holds files is refused without --overwrite
The list: backup.toml in the private folder (OREN_HOME, default ~/.oren/); copy tools/backup/backup.example.toml there.
Archive = MAGIC + HMAC-SHA256 + ciphertext (a tar.gz through `openssl enc` AES-256-CTR, the openssl CLI the factory already uses, so a fresh machine needs
no package). The HMAC is checked before anything is decrypted, so a wrong key or a damaged file writes nothing. No plain copy ever touches the disk;
the key goes to openssl in its environment, never on a command line, and is never printed."""
import argparse, hashlib, hmac, io, os, re, secrets, subprocess, sys, tarfile, tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import atomic_io, ghauth, scrub

SETTINGS, KEY = "backup.toml", "backup.key"
MAGIC = b"factory-backup-1\n"
SHOW = 30                     # left-out files printed per reason


class Refused(Exception):
    """A failure with the one line to print."""


# ---------- settings and key ----------
def settings():
    """-> (key file, {entry name: path})."""
    p = scrub.HOME / SETTINGS
    try: d = tomllib.loads(p.read_text(encoding="utf-8-sig"))
    except OSError: raise Refused(f"no settings file {p}: copy tools/backup/backup.example.toml there and edit it")
    except ValueError as e: raise Refused(f"{p} is not valid TOML ({e})")
    pack = d.get("pack")
    if not isinstance(pack, dict) or not pack or not all(isinstance(v, str) and v and re.fullmatch(r"[\w-]+", k) for k, v in pack.items()):
        raise Refused(f"{p} needs a [pack] table of name = \"path\" lines")
    return Path(d.get("key") or scrub.HOME / KEY).expanduser(), {k: Path(v).expanduser() for k, v in pack.items()}

def outside_git(path):
    if any((d / ".git").exists() for d in path.resolve().parents): raise Refused(f"the key file {path} is inside a git checkout: keep it outside")

def read_key(path):
    outside_git(path)
    try: k = path.read_text(encoding="utf-8").strip()
    except (OSError, ValueError): raise Refused(f"no readable key file {path}: put your saved copy there (or `new-key` on a first run)")
    if not re.fullmatch(r"[0-9a-f]{64}", k): raise Refused(f"{path} is not a key made by `new-key`")
    return k

def new_key(path):
    outside_git(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f: f.write(secrets.token_hex(32) + "\n")
    except FileExistsError: raise Refused(f"{path} is already there: a new key would not open the old archives")
    except OSError as e: raise Refused(f"cannot write {path} ({e.strerror})")


# ---------- the seal ----------
def _part(key, what): return hmac.new(bytes.fromhex(key), what, hashlib.sha256).digest()     # two keys from one: encryption and HMAC never share

def _openssl(key, data, *mode):
    cmd = [ghauth._openssl(), "enc", *mode, "-aes-256-ctr", "-pbkdf2", "-pass", "env:BACKUP_PASS"]       # a random salt per archive (openssl's default)
    try: p = subprocess.run(cmd, input=data, capture_output=True, env={**os.environ, "BACKUP_PASS": _part(key, b"encrypt").hex()},
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError: raise Refused("the openssl program is missing (it comes with Git for Windows and with Linux)")
    if p.returncode: raise Refused(f"openssl failed (exit {p.returncode})")
    return p.stdout

def _tag(key, body): return hmac.new(_part(key, b"check"), MAGIC + body, hashlib.sha256).digest()

def seal(key, data):
    body = _openssl(key, data, "-e"); return MAGIC + _tag(key, body) + body

def unseal(key, blob):
    n = len(MAGIC); tag, body = blob[n:n + 32], blob[n + 32:]
    if not blob.startswith(MAGIC) or not hmac.compare_digest(tag, _tag(key, body)): raise Refused("wrong key or damaged archive: nothing was written")
    return _openssl(key, body, "-d")


# ---------- what goes in ----------
# never packed, whatever the list says (owner rule: the play log, anything about the child, session transcripts); matched on every folder and file name of the real path
CHILD = re.compile(r"playlog|private_names|dbexport|^diag\.key|^digest$|^shots|^recordings?$|^game[-_ ]?(health|retro|canary)|(^|[-_. ])(play|kid|child|children|family)([-_. ]|$)", re.I)
TRANSCRIPT = re.compile(r"transcript|\.screen\.txt$", re.I)
SESSION_LOG = re.compile(r"/\d+/(?!run\.log$)[^/]+\.log$")                    # .runs/<issue>/worker1.log, review2.log: what a session printed
CLAUDE_OK = re.compile(r"(settings[^/]*\.json|CLAUDE\.md|keybindings\.json|plugins/[^/]+\.json|(agents|commands|skills|hooks|rules|output-styles)/.+|projects/[^/]+/memory/.+)$")
PLAY_TEXT = (re.compile(r'"sid"\s*:'), re.compile(r'"(k|kd|dur_s)"\s*:\s*["\d]'))                                          # the shape of a play event / session row
TALK_TEXT = (re.compile(r'"(sessionId|session_id)"\s*:'), re.compile(r'"type"\s*:\s*"(user|assistant)"'), re.compile(r'"message"\s*:'))
CODEX_TALK = re.compile(r'"type"\s*:\s*"(session_meta|response_item)"')
NIKUD = re.compile(r"[\u0591-\u05c7]")
ABOUT_CHILD, TALK, NOT_TEXT = "play data or about the child", "session transcripts and session data", "not text, so it cannot be checked"
# left out on purpose: how to get each one on a new machine (the rest: docs/setup-secrets.he.md)
MAKE_NEW = ("private_names.txt: write the names again by hand (the factory's own privacy checks need it)", "diag.key: the read key, from the Pages secrets",
            ".env of the checkout, unless the list has it: the tokens named in it",
            "Claude login: `claude /login`", "GitHub login: `gh auth login`", "the backup key: your own saved copy; lost = `new-key`, old archives stay closed")

def by_path(f):
    """Pure: why this real path is never packed, or ''."""
    parts = f.parts[1:] if f.anchor else f.parts
    if any(CHILD.search(x) for x in parts): return ABOUT_CHILD
    if any(TRANSCRIPT.search(x) for x in parts) or SESSION_LOG.search(f.as_posix()) or (".codex" in parts and "sessions" in parts): return TALK
    if ".claude" in parts:
        tail = "/".join(parts[len(parts) - parts[::-1].index(".claude"):])
        if tail == ".credentials.json": return "Claude login"
        if not CLAUDE_OK.match(tail): return TALK
    return ""

# the project carries the child's name in Latin letters, so its own uses of it (window, task and folder names) are not about the child; a Hebrew name always is.
# {n} = the name as listed: `{n} lanes`, `the {n} game`, `space {n}` in any case; alone in quotes or `"{n} / tab"` only in lower case (a person's name has a capital)
PROJECT = r"\b(?i:{n}) (?i:lanes|control|workers|recover|beatcheck|AI observer|nightly)\b|\b[Tt]he (?i:{n}) (?i:game|study)\b(?= (?:backlog|multi|automat|flow|lanes))|\b[Ss]pace [\"'`(]?(?i:{n})\b|(?<=[\"'`]){l}(?=[\"'`]| / )"
PROJECT_PATH = r"^\.?{l}$|^(?i:{n})[-_](?i:study|lanes|model|console|workers|control)(?![^\W_])"

def _less_project(text, names, pattern):
    """Pure: text without the project's own uses of its name."""
    for n in names:
        if n.isascii(): text = re.sub(pattern.format(n=re.escape(n), l=re.escape(n.lower())), " ", text)
    return text

def names_child(text, names):
    text = re.sub(r"\\+u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)       # JSON writes Hebrew as \uXXXX
    text = _less_project(re.sub(r'\\+[nrtbf/]', " ", text).replace('\\"', '"'), names, PROJECT)
    return any(scrub.scrub(t, names) != t for t in (text, NIKUD.sub("", text)))

def path_names_child(rel, names):
    return any(names_child(re.sub(r"[-_.]+", " ", _less_project(x, names, PROJECT_PATH)), names) for x in rel.split("/"))

def by_content(data, key, names):
    """Pure: why a file with these bytes is never packed, or ''."""
    try: text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError: return NOT_TEXT
    if "\0" in text: return NOT_TEXT
    if key and key in text: return "holds the backup key"
    if all(r.search(text) for r in PLAY_TEXT) or names_child(text, names): return ABOUT_CHILD
    if all(r.search(text) for r in TALK_TEXT) or CODEX_TALK.search(text): return TALK
    return ""

def linked(d): return d.is_symlink() or getattr(d, "is_junction", bool)()         # os.walk does not go into these

def collect(pack, key=""):
    """-> ([(archive name, file, bytes)], [(why left out, archive name)]) for every file of the list."""
    names = scrub.names()
    if not names: raise Refused("the names list (private_names.txt in the private folder) is empty: files about the child cannot be told apart, nothing was packed")
    files, left = [], []
    for name, top in pack.items():
        if not top.exists(): raise Refused(f"{name}: {top} does not exist (see {scrub.HOME / SETTINGS})")
        for f in [top] if top.is_file() else sorted(p for d, ds, fs in os.walk(top) for p in [Path(d) / x for x in fs] + [Path(d) / x for x in ds if linked(Path(d) / x)]):
            rel = "" if f == top else f.relative_to(top).as_posix()
            why, data = "a link to another folder (give that folder its own entry)" if rel and f.is_dir() else by_path(f.resolve()), b""
            if not why and path_names_child(rel or f.name, names): why = ABOUT_CHILD
            if not why:
                try: data = f.read_bytes(); why = by_content(data, key, names)
                except OSError as e: why = f"could not be read ({e.strerror})"
            arc = f"{name}/{rel}" if rel else name
            if why: left.append((why, arc))
            else: files.append((arc, f, data))
    return files, left

def report(files, left):
    print(f"{len(files)} files, {sum(len(d) for _, _, d in files) / 1e6:.1f} MB before packing")
    for why in dict.fromkeys(w for w, _ in left):
        arcs = [a for w, a in left if w == why]; print(f"left out, {why}: {len(arcs)} files")
        for a in arcs[:SHOW]: print("  " + ("(a file name with the child's name)" if path_names_child(a, scrub.names()) else a))
        if len(arcs) > SHOW: print(f"  and {len(arcs) - SHOW} more")
    print("not in the archive, make new ones on a new machine:"); [print("  " + x) for x in MAKE_NEW]

def make(out, pack, key):
    if out.exists(): raise Refused(f"{out} is already there: choose a new file name")
    buf = io.BytesIO(); files, left = collect(pack, key)
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for arc, f, data in files:
            st = f.stat(); i = tarfile.TarInfo(arc); i.size, i.mtime, i.mode = len(data), int(st.st_mtime), st.st_mode & 0o777
            t.addfile(i, io.BytesIO(data))
    blob = seal(key, buf.getvalue()); tmp = atomic_io.tmp_name(out)
    try: tmp.write_bytes(blob); atomic_io.replace(tmp, out)
    except OSError as e: atomic_io.replace_failed(tmp); raise Refused(f"cannot write {out} ({e.strerror})")
    print(f"made {out}: {len(blob) / 1e6:.1f} MB"); report(files, left)


# ---------- restore ----------
def holds_files(top, mine=()):
    """True when there is a file at or under top, apart from `mine`. Folders without files are an empty tree."""
    return top.is_file() or any(Path(d) / f not in mine for d, _, fs in os.walk(top) for f in fs)

def restore(src, places, key, to=None, overwrite=False, mine=()):
    """mine = the settings, key and names files of this machine: they have to be there first, so they do not count as `holds files` and are never replaced."""
    try: blob = src.read_bytes()
    except OSError as e: raise Refused(f"cannot read {src} ({e.strerror})")
    with tarfile.open(fileobj=io.BytesIO(unseal(key, blob)), mode="r:gz") as t: items = [(i, t.extractfile(i).read()) for i in t.getmembers()]
    todo, tops = [], {}
    for i, data in items:
        name, _, rel = i.name.partition("/")
        if ".." in i.name.split("/"): raise Refused(f"unsafe path in the archive: {i.name}")
        if to is None and name not in places: raise Refused(f"no place for `{name}` in {scrub.HOME / SETTINGS}: add it, or use --to DIR")
        top = tops[name] = to / name if to else places[name]
        todo.append((top / rel if rel else top, i, data))
    for top in [to] if to else tops.values():
        if not overwrite and holds_files(top, mine):
            raise Refused(f"{top} already holds files: nothing was written (--overwrite replaces the files that are in the archive)")
    todo = [x for x in todo if x[0] not in mine or not x[0].exists()]
    for n, (p, i, data) in enumerate(todo):
        try: p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); os.chmod(p, i.mode); os.utime(p, (i.mtime, i.mtime))
        except OSError as e: raise Refused(f"stopped after {n} of {len(todo)} files: cannot write {p} ({e.strerror}); fix it and run again with --overwrite")
    print(f"restored {len(todo)} files")
    print("not in the archive, make new ones:"); [print("  " + x) for x in MAKE_NEW]


def main(argv):
    ap = argparse.ArgumentParser(prog="backup.py"); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new-key"); sub.add_parser("size"); sub.add_parser("make").add_argument("file", type=Path)
    r = sub.add_parser("restore"); r.add_argument("file", type=Path); r.add_argument("--to", type=Path); r.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    os.umask(0o077)              # what is written (key, archive, restored secrets) is for this user only
    try:
        key_file, pack = settings()
        if a.cmd == "new-key": new_key(key_file); print(f"key written to {key_file}: keep a copy off this machine, without it no archive opens")
        elif a.cmd == "make": make(a.file, pack, read_key(key_file))
        elif a.cmd == "size": report(*collect(pack, read_key(key_file) if key_file.exists() else ""))
        else: restore(a.file, pack, read_key(key_file), a.to, a.overwrite, (scrub.HOME / SETTINGS, key_file, scrub.names_file()))
    except Refused as e: print(f"backup: {e}", file=sys.stderr); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

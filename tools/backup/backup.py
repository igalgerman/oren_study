#!/usr/bin/env python3
"""#5316 (part of #5303) one command packs what the factory needs and GitHub does not hold into ONE encrypted file, one command restores it.
  python3 tools/backup/backup.py new-key PRIVATE_KEY       once: makes a key pair. PRIVATE_KEY (a new file) goes OFF this machine, for example on a USB stick: it is the only
        thing that opens an archive. The public key stays in the private folder (backup.pub); it can only lock
  python3 tools/backup/backup.py size                      file count, size, what is left out, and packed files to look at; writes nothing. While it works it says
        where it is (stderr): each entry, every few seconds the file it is at, and each large file before it is searched
  python3 tools/backup/backup.py size --counts             only numbers: files and bytes per entry of the list, packed and per reason left out; no file name (#6460)
  python3 tools/backup/backup.py make FILE                 packs the list into FILE (a new file); needs only the public key
  python3 tools/backup/backup.py restore FILE --key PRIVATE_KEY [--to DIR] [--overwrite]
        every entry goes back to its place in the settings file, or under DIR/<entry name> with --to; a target that holds files is refused without --overwrite
The list: backup.toml in the private folder (OREN_HOME, default ~/.oren/); copy tools/backup/backup.example.toml there.
Left out whatever the list says: play data, session transcripts, a file that speaks of the child by name (not the exact keys of NAME_OK, #5604).
Archive = MAGIC + locked key (2 bytes length first) + HMAC-SHA256 + ciphertext. A new random key per archive does the AES-256-CTR (`openssl enc`, over a tar.gz) and
the HMAC; it is stored only locked to the public key (RSA-OAEP). All of it is the openssl CLI the factory already uses, so a fresh machine needs no package.
The HMAC is checked before anything is decrypted, so a wrong key or a damaged file writes nothing. It does not say who made the archive (anyone with the public key can
make one), so restore refuses paths that leave their place. No plain copy ever touches the disk; no key is ever on a command line or printed."""
import argparse, base64, contextlib, gzip, hashlib, hmac, io, os, re, secrets, shutil, subprocess, sys, tarfile, time, tomllib, zlib
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import atomic_io, ghauth, localcfg, scrub

SETTINGS, PUBLIC = "backup.toml", "backup.pub"
MAGIC = b"factory-backup-1\n"
SHOW = 30                     # left-out files printed per reason
NOT_LISTED = "a folder that could not be listed"
QUEUE = "executor_queue"      # the entry that is there also without a line in the settings file (config.toml: executor_queue)
EVERY_S, BIG_B = 10, 20e6     # `size`: a progress line at most this often; a file above this size gets its own line first
STEP = 1000                   # listed_bytes: a line per this many files


class Refused(Exception):
    """A failure with the one line to print."""


# ---------- settings and keys ----------
def settings(restoring=False):
    """-> (public key file, {entry name: path}). restoring: a queue that is not there yet has its place too."""
    p = scrub.HOME / SETTINGS
    try: d = tomllib.loads(p.read_text(encoding="utf-8-sig"))
    except OSError: raise Refused(f"no settings file {p}: copy tools/backup/backup.example.toml there and edit it")
    except ValueError as e: raise Refused(f"{p} is not valid TOML ({e})")
    pack = d.get("pack")
    if isinstance(pack, dict) and "public_key" in pack:
        del pack["public_key"]
        print(f"backup: ignoring public_key under [pack]: the public key is always {scrub.HOME / PUBLIC}", file=sys.stderr)
    if not isinstance(pack, dict) or not pack or not all(isinstance(v, str) and v and re.fullmatch(r"[\w-]+", k) for k, v in pack.items()):
        raise Refused(f"{p} needs a [pack] table of name = \"path\" lines")
    pack = {k: Path(v).expanduser() for k, v in pack.items()}
    queue = Path(runner_config(pack).get(QUEUE) or "")
    if queue.is_absolute() and (restoring or queue.exists()): pack.setdefault(QUEUE, queue)      # #5604; no queue yet: nothing to pack
    return scrub.HOME / PUBLIC, pack

def runner_config(pack):
    """-> the runner's settings beside the `config` entry of the list (this checkout's without one); {} when they cannot be read."""
    try: return localcfg.load(pack["config"].parent if "config" in pack else localcfg.HERE)
    except (OSError, ValueError): return {}

def _openssl(*args, data=b"", env=None):
    """-> stdout, or None when openssl says no."""
    program = ghauth._openssl()
    if os.name == "nt" and program == "openssl" and (git := shutil.which("git.exe")):
        root = Path(git).resolve().parents[1]
        program = next((p for subdir in ("usr", "mingw64") if (p := root / subdir / "bin" / "openssl.exe").is_file()), program)
    try: p = subprocess.run([program, *map(str, args)], input=data, capture_output=True, env={**os.environ, **(env or {})},
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError: raise Refused("the openssl program is missing (it comes with Git for Windows and with Linux)")
    return None if p.returncode else p.stdout

def _must(out, what):
    if not out: raise Refused(f"openssl could not {what}")
    return out

def new_key(private, public):
    here = private.resolve().parents
    if any((d / ".git").exists() for d in here): raise Refused(f"the private key {private} is inside a git checkout: keep it outside")
    if scrub.HOME.resolve() in here: raise Refused(f"{private} is in the private folder of this machine: give a path off the machine (a USB stick, a password manager)")
    if public.exists(): raise Refused(f"{public} is already there: remove it first to change keys (the old archives still open only with the old private key)")
    pem = _must(_openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072"), "make a key")
    pub = _must(_openssl("pkey", "-pubout", data=pem), "make the public key")
    for path, text in ((private, pem), (public, pub)):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as f: f.write(text)
        except OSError as e:
            if path == public: private.unlink(missing_ok=True)       # half a pair is of no use
            raise Refused(f"{path} is already there: choose a new file" if isinstance(e, FileExistsError) else f"cannot write {path} ({e.strerror})")

def private_mark(public):
    """-> bytes that only the private half of this public key holds: the end of the public key goes on with the secret number there."""
    if not public.is_file(): raise Refused(f"no public key {public}: run `new-key` once")
    der = _openssl("pkey", "-pubin", "-in", public, "-outform", "DER")
    if not der or not der.endswith(b"\x02\x03\x01\x00\x01"): raise Refused(f"{public} is not a public key made by `new-key`")
    return der[-69:] + b"\x02\x82"

def holds_private_key(text, mark):
    """Pure: the private key is in the text, also without its BEGIN line, in one line or inside JSON."""
    b = re.sub(r"\\+[nrt]|[^A-Za-z0-9+/]+", "", text)
    return any(mark in base64.b64decode(b[i:i + (len(b) - i) // 4 * 4]) for i in range(4))


# ---------- the seal ----------
OAEP = ("-pkeyopt", "rsa_padding_mode:oaep", "-pkeyopt", "rsa_oaep_md:sha256")
BAD = "wrong key or damaged archive: nothing was written"

def _part(key, what): return hmac.new(key, what, hashlib.sha256).digest()     # two keys from one: encryption and HMAC never share

def _aes(key, data, mode):       # a random salt per archive (openssl's default)
    return _openssl("enc", mode, "-aes-256-ctr", "-pbkdf2", "-pass", "env:BACKUP_PASS", data=data, env={"BACKUP_PASS": _part(key, b"encrypt").hex()})

def _tag(key, head, body): return hmac.new(_part(key, b"check"), head + body, hashlib.sha256).digest()

def seal(public, data):
    key = secrets.token_bytes(32)
    locked = _must(_openssl("pkeyutl", "-encrypt", "-pubin", "-inkey", public, *OAEP, data=key), f"use the public key {public}")
    head = MAGIC + len(locked).to_bytes(2, "big") + locked; body = _must(_aes(key, data, "-e"), "encrypt")
    return head + _tag(key, head, body) + body

def unseal(private, blob):
    try:
        with open(private, "rb"): pass
    except OSError as e: raise Refused(f"cannot read the private key {private} ({e.strerror})")
    n = len(MAGIC) + 2; n += int.from_bytes(blob[n - 2:n], "big"); head, tag, body = blob[:n], blob[n:n + 32], blob[n + 32:]
    if not blob.startswith(MAGIC): raise Refused(BAD)
    key = _openssl("pkeyutl", "-decrypt", "-inkey", private, "-passin", "pass:", *OAEP, data=head[len(MAGIC) + 2:])     # -passin: never stop to ask for a password
    if not key or not hmac.compare_digest(tag, _tag(key, head, body)): raise Refused(BAD)
    return _must(_aes(key, body, "-d"), "decrypt")


# ---------- what goes in ----------
# #5604, the owner's decision (24 Dec): working files that the name check wrongly marks may go to his own server (tools/move/switch.py) and into his
# encrypted backup. These exact keys skip the name check and no other one. No folder or pattern; a new entry needs his word.
# ("work/executor_queue.md" = the queue on a machine whose settings do not name it.)
NAME_OK = frozenset((QUEUE, "work/executor_queue.md", "runs/owner_todo.json", "memory/@-a/no-remotetrigger.md", "memory/@-a/recover-open-duplicates-inspector.md",
                     *(f"memory/@/{n}.md" for n in """MEMORY dot-channels-factory-prefix executor-sonnet-default infra-no-redesign inspector-delegates inspector-no-timers
                       one-pr-path plan-table-replies quality-over-usage talk-in-english""".split())))
SECRET = re.compile(r"\bgh[opsur]_\w{20}|\bgithub_pat_\w{20}|\bxox[a-z]-[\w-]{10}|\bxapp-[\w-]{10}|\bsk-ant-[\w-]{10}|\bAKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY")

_TOKEN = re.compile(f"(?:{SECRET.pattern})[\\w-]*")      # a SECRET match with the rest of the token after it

def blank_secrets(text):
    """Pure (#5661): text with every token that looks like a secret replaced -> (text, how many). A private key header is left: its
    body follows it, so the SECRET check must go on refusing that text."""
    n = 0
    def one(m):
        nonlocal n
        if m[0].startswith("-----"): return m[0]
        n += 1; return "[secret removed]"
    return _TOKEN.sub(one, text), n

def slug(work):
    """Pure: the start of the name of Claude's memory folders for the checkouts in the work folder: the path with - for every other sign."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(work)) if work else ""

def name_ok(arc, start):
    """Pure: the archive name is a file of NAME_OK. start = slug(work folder): claude/projects/<start><suffix>/memory/X is the key memory/@<suffix>/X."""
    m = re.fullmatch(r"claude/projects/([^/]+)/memory/(.+)", arc)
    if m and start and m[1].startswith(start) and m[1][len(start):][:1] in ("", "-"): arc = f"memory/@{m[1][len(start):]}/{m[2]}"
    return arc in NAME_OK
# never packed, whatever the list says (owner rule: the play log, anything about the child, session transcripts); matched on the folder and file names of the real path, from the listed entry down
CHILD = re.compile(r"playlog|private_names|dbexport|^diag\.key|^digest$|^shots|^recordings?$|^game[-_ ]?(health|retro|canary)|(^|[-_. ])(play|kid|child|children|family)([-_. ]|$)", re.I)
TRANSCRIPT = re.compile(r"transcript|\.screen\.txt$", re.I)
# what a session printed: .runs/<issue>/worker1.log, review2.out (run.log is the runner's own), and the record of one Codex run, .runs/codex/<issue>-<time>/
SESSION_LOG = re.compile(r"/(\d+/(?!run\.log$)[^/]+\.(log|out)|codex/\d+-[^/]+/.+)$")
CLAUDE_OK = re.compile(r"(settings[^/]*\.json|CLAUDE\.md|keybindings\.json|plugins/[^/]+\.json|(agents|commands|skills|hooks|rules|output-styles)/.+|projects/[^/]+/memory/.+)$")
PLAY_TEXT = (re.compile(r'"sid"\s*:'), re.compile(r'"(k|kd|dur_s)"\s*:\s*["\d]'))                                          # the shape of a play event / session row
TALK_TEXT = (re.compile(r'"(sessionId|session_id)"\s*:'), re.compile(r'"type"\s*:\s*"(user|assistant)"'), re.compile(r'"message"\s*:'))
CODEX_TALK = re.compile(r'"type"\s*:\s*"(session_meta|response_item|thread\.started|(turn|item)\.(started|updated|completed|failed))"')      # its own session file, and `codex exec --json`
NIKUD = re.compile(r"[\u0591-\u05c7]")
KID_WORD = re.compile(r"\b(?:the|my|our) (?:kid|child)\b|(?<!\w)[ולבכמש]{0,2}ה?ילד(?!\w)", re.I)      # sessions write this and not the name: only a person can tell
ABOUT_CHILD, TALK, NOT_TEXT = "play data or about the child", "session transcripts and session data", "not text, so it cannot be checked"
CACHE = "a cache of GitHub answers, it fills itself again"      # #5758: .runs/gh_etag, up to 5000 files (~275 MB)
# left out on purpose: how to get each one on a new machine (the rest: docs/setup-secrets.he.md)
MAKE_NEW = ("private_names.txt: write the names again by hand (the factory's own privacy checks need it)", "diag.key: the read key, from the Pages secrets",
            ".env of the checkout, unless the list has it: the tokens named in it",
            "Claude login: `claude /login`", "GitHub login: `gh auth login`", "the backup's private key: your own copy, off this machine; lost = remove backup.pub and run `new-key`, the old archives stay closed")

def own_parts(f, top):
    """Pure: the names of real path f from the listed entry (or from the private folder, when that is higher) down; the folders above are the machine's, not ours.
    A link that leads out of both counts with its whole path."""
    bases = [b for b in (top.parent, scrub.HOME.resolve()) if b in f.parents]
    return f.relative_to(min(bases, key=lambda b: len(b.parts))).parts if bases else f.parts

def by_path(f, top):
    """Pure: why this real path is never packed, or ''. top = the real path of the listed entry."""
    parts = f.parts[1:] if f.anchor else f.parts
    if any(CHILD.search(x) for x in own_parts(f, top)): return ABOUT_CHILD
    if any(TRANSCRIPT.search(x) for x in parts) or SESSION_LOG.search(f.as_posix()) or (".codex" in parts and "sessions" in parts): return TALK
    if ".runs" in parts and "gh_etag" in parts: return CACHE
    if ".claude" in parts:
        tail = "/".join(parts[len(parts) - parts[::-1].index(".claude"):])
        if tail == ".credentials.json": return "Claude login"
        if not CLAUDE_OK.match(tail): return TALK
    return ""

# the factory's own window, task and folder names ({n} = a listed name, {l} = in lower case) are not about a person
# #6460: since #6353 the public scrub replaces a name before a hyphen; these hyphenated factory names stay in the backup (scrub.py itself is unchanged)
FACTORY_WORDS = ("study", "game", "lanes", "pregen", "workers", "voicecheck", "model", "inspector", "inbox", "orchestrator", "dayq", "executor", "console",
                 "audio", "tasks", "runner", "questions", "page", "deploy", "world", "logkey", "home",
                 "news", "dot", "skipped", "question", "merges", "todo", "alarms")
PROJECT = rf"(?<!\w)(?i:{{n}})-(?i:{'|'.join(FACTORY_WORDS)})(?!\w)|" r"\b(?i:{n}) (?i:lanes|control|workers|recover|beatcheck|AI observer|nightly)\b|\b[Tt]he (?i:{n}) (?i:game|study)\b(?= (?:backlog|multi|automat|flow|lanes))|\b[Ss]pace [\"'`(]?(?i:{n})\b|(?<=[\"'`]){l}(?=[\"'`]| / )"
PROJECT_PATH = r"^\.?{l}$|^(?i:{n})[-_](?i:study|lanes|model|console|workers|control)(?![^\W_])"
# Keep separators intact when recognizing log tokens, before unescaping prose.
# A separator between components counts, so sentence-final punctuation does not.
# Hyphenated prose and hyphenated identifiers have the same shape and both count as tokens.
# In a drive path, an escape after a file extension ends the path.
LOG_WORD = r"[\w\u0591-\u05c7]+"
LOG_TOKEN = re.compile(
    rf"(?<!\w)(?:[A-Za-z]:[/\\]+{LOG_WORD}(?:(?!\.{LOG_WORD}\\+[nrtbf])[-_./\\]+{LOG_WORD})*"
    rf"|{LOG_WORD}(?:(?:[-_./]+|\\+/|\\+(?![nrtbf\\])){LOG_WORD})+)"
)

def _less_project(text, names, pattern):
    """Pure: text without the project's own uses of its name."""
    for n in names:
        if n.isascii(): text = re.sub(pattern.format(n=re.escape(n), l=re.escape(n.lower())), " ", text)
    return text

def plain(text): return re.sub(r"\\+u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)       # JSON writes Hebrew as \uXXXX

def named_lines(text, names):
    """Pure: the lines of the text where a name stands, also between nikud. The slow name patterns get only these: over the whole
    list of files they take minutes (#5493), and none of them goes over a line end. A name of two words counts by its first."""
    bare = text if text.isascii() else NIKUD.sub("", text)
    at = re.compile("|".join(re.escape(NIKUD.sub("", n).split()[0]) for n in names), re.I)
    hit, n, pos = [], 0, 0
    for m in at.finditer(bare):                  # one pass over the text, not a search per line
        n += bare.count("\n", pos, m.start()); pos = m.start()
        if not hit or hit[-1] != n: hit.append(n)
    if not hit: return ""
    lines = text.split("\n")
    return "\n".join(lines[i] for i in hit)

def names_child(text, names, *, run_log=False):
    if not names: return False
    text = plain(text)
    if run_log:
        # Scan only candidate lines and leave escaped prose (such as JSON's
        # newline before a name) for the normal name check.
        text = LOG_TOKEN.sub(" ", named_lines(text, names))
    text = named_lines(re.sub(r'\\+[nrtbf/]', " ", text).replace('\\"', '"'), names)
    text = _less_project(text, names, PROJECT)
    return any(scrub.scrub(t, names) != t for t in (text, NIKUD.sub("", text)))

def path_names_child(rel, names):
    return any(names_child(re.sub(r"[-_.]+", " ", _less_project(x, names, PROJECT_PATH)), names) for x in rel.split("/"))

def less_claude_folder(f, rel):
    """Pure: rel (the end of the path f) without the one folder name right after .claude/projects/: Claude makes it from the checkout's path, so it says nothing about the files in it."""
    parts, r = f.parts, rel.split("/"); first = len(parts) - len(r)
    return "/".join(x for i, x in enumerate(r, first) if i < 2 or parts[i - 2:i] != (".claude", "projects") or i == len(parts) - 1)

def shown(arc, names):
    """Pure: the archive name as it may be printed: never with the child's name."""
    for x in (arc, re.sub(r"(^|/)projects/[^/]+/", r"\1projects/*/", arc)):
        if not path_names_child(x, names): return x
    return "(a file name with the child's name)"

def decode(data): return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")

def by_content(data, mark, names, *, run_log=False):
    """Pure: why a file with these bytes is never packed, or ''."""
    try: text = decode(data)
    except UnicodeDecodeError: return NOT_TEXT
    if "\0" in text: return NOT_TEXT
    if mark and holds_private_key(text, mark): return "holds the backup's private key"
    if all(r.search(text) for r in PLAY_TEXT) or names_child(text, names, run_log=run_log): return ABOUT_CHILD
    if all(r.search(text) for r in TALK_TEXT) or CODEX_TALK.search(text): return TALK
    return ""

def by_rules(data, mark, names, listed, *, run_log=False):
    """Pure: by_content, and for a file of NAME_OK (listed): no name check, but nothing that looks like a secret."""
    return by_content(data, mark, [] if listed else names, run_log=run_log) or ("looks like a secret" if listed and SECRET.search(decode(data)) else "")

def linked(d): return d.is_symlink() or getattr(d, "is_junction", bool)()         # os.walk does not go into these

def listing(top, found):
    """-> every file (and linked folder, and folder that cannot be listed) under top, sorted. found: gets the count so far after every folder."""
    out = []
    for d, ds, fs in os.walk(top, onerror=lambda e: out.append(Path(e.filename))):
        out += [Path(d) / x for x in fs] + [Path(d) / x for x in ds if linked(Path(d) / x)]
        found(len(out))
    return sorted(out)

def walk(pack, names, found=lambda n: None):
    """-> (archive name, file, why its path is never packed, or '') for every file of the list; no file is opened."""
    for name, top in pack.items():
        if not top.exists():
            if name == QUEUE:
                print(f"backup: {QUEUE}: missing file, skipped", file=sys.stderr)
                continue
            raise Refused(f"{name}: {top} does not exist (see {scrub.HOME / SETTINGS})")
        real = top.resolve()
        for f in [top] if top.is_file() else listing(top, found):
            rel = "" if f == top else f.relative_to(top).as_posix()
            why = by_path(f.resolve(), real) if not os.path.isdir(f) else "a link to another folder (give that folder its own entry)" if rel and linked(f) else NOT_LISTED
            if not why and path_names_child(less_claude_folder(f, rel or f.name), names): why = ABOUT_CHILD
            yield f"{name}/{rel}" if rel else name, f, why

def child_names():
    names = scrub.names()
    if not names: raise Refused("the names list (private_names.txt in the private folder) is empty: files about the child cannot be told apart, nothing was packed")
    return names

def listed_bytes(pack, say):
    """-> bytes of the files the list takes by their paths, from file sizes only: at least as much as gets packed. say: progress lines."""
    total, names = 0, child_names()
    for name, top in pack.items():
        part = told = 0
        def found(n):
            nonlocal told
            if n - told >= STEP: told = n; say(f"  {name}: listing, {n} files so far")
        for n, (_, f, why) in enumerate(walk({name: top}, names, found), 1):
            if not why:
                with contextlib.suppress(OSError): part += f.stat().st_size      # gone or unreadable: `make` says so
            if n % STEP == 0: say(f"  {name}: {n} files ...")
        say(f"  {name}: {part / 1e6:.1f} MB"); total += part
    return total

def summary(data):
    """-> (size, whether the text speaks of the kid): all that the report needs of a packed file."""
    return len(data), bool(KID_WORD.search(NIKUD.sub("", plain(decode(data)))))

def collect(pack, mark=b"", stats=None, say=None, keep=lambda data: data):
    """-> ([(archive name, file, keep(bytes))], [(why left out, archive name)]) for every file of the list.
    stats: filled with archive name -> stat, taken before the bytes are read (a write in between then shows as changed since).
    say: gets lines that tell where the scan is and why it takes long."""
    names = child_names()
    main = runner_config(pack).get("main_checkout"); start = slug(Path(main).parent if main else None)
    files, left, last = [], [], time.monotonic()
    def tell(line, now=False):
        nonlocal last
        if say and (now or time.monotonic() - last >= EVERY_S): say("size: " + line()); last = time.monotonic()
    for name, top in pack.items():
        began, total, read = time.monotonic(), 0, 0
        def found(n):
            nonlocal total
            total = n; tell(lambda: f"{name}: listing, {n} files so far")
        tell(lambda: f"{name}: listing ...", True)
        done = 0
        for done, (arc, f, why) in enumerate(walk({name: top}, names, found), 1):
            tell(lambda: f"{name}: {done - 1} of {max(total, done)} files checked, {read / 1e6:.1f} MB read, {time.monotonic() - began:.0f} s; at {shown(arc, names)}")
            data = b""
            if not why:
                try:
                    st = f.stat()
                    if stats is not None: stats[arc] = st
                    if st.st_size > BIG_B: tell(lambda: f"{shown(arc, names)} is {st.st_size / 1e6:.1f} MB: it is read whole and searched for the names and for play data, so it is slow", True)
                    data = f.read_bytes(); read += len(data)
                    why = by_rules(data, mark, names, name_ok(arc, start), run_log=f.name == "run.log")
                except OSError as e: why = f"could not be read ({e.strerror})"
            if why: left.append((why, arc))
            else: files.append((arc, f, keep(data)))
        tell(lambda: f"{name}: {done} files, {read / 1e6:.1f} MB read, {time.monotonic() - began:.0f} s", True)
    return files, left

def breakdown(pack, mark):
    """#6460: the lines of `size --counts`: files and bytes per entry of the list, packed and per reason left out. No file name, no content."""
    stats = {}
    files, left = collect(pack, mark, stats, keep=len)
    count, size = Counter(), Counter()
    def add(entry, what, n): count[entry, what] += 1; size[entry, what] += n
    for arc, _, n in files: add(arc.partition("/")[0], "", n)
    for why, arc in left:
        entry, _, rel = arc.partition("/"); f = pack[entry] / rel if rel else pack[entry]
        n = 0
        with contextlib.suppress(OSError):
            if f.is_file(): n = f.stat().st_size
        add(entry, why, n)
    return [f"{e}: {'left out, ' + w if w else 'packed'}{':' if w else ''} {count[e, w]} files, {size[e, w]} bytes" for e in pack for w in sorted({w for x, w in count if x == e})]

def make_again(): print("not in the archive, make new ones on a new machine:"); [print("  " + x) for x in MAKE_NEW]

def some(title, arcs, names):
    print(f"{title}: {len(arcs)} files"); [print("  " + shown(a, names)) for a in arcs[:SHOW]]      # only what is printed: the check of one name is slow
    if len(arcs) > SHOW: print(f"  and {len(arcs) - SHOW} more")

def report(files, left):
    """files: [(archive name, size, speaks of the kid)]."""
    names = scrub.names()
    print(f"{len(files)} files, {sum(n for _, n, _ in files) / 1e6:.1f} MB before packing")
    for why in dict.fromkeys(w for w, _ in left):
        some(f"left out, {why}", [a for w, a in left if w == why], names)
    ask = [a for a, _, kid in files if kid]
    if ask: some("PACKED, but the text speaks of the kid: look at these; to leave one out, list narrower folders in the settings file", ask, names)
    make_again()

def make(out, pack, public):
    """-> {"files": n, "bytes": before packing, "left": {why left out: n}}: numbers only, no file name."""
    if out.exists(): raise Refused(f"{out} is already there: choose a new file name")
    buf = io.BytesIO(); stats = {}; files, left = collect(pack, private_mark(public), stats)
    if not files: raise Refused("every file of the list is left out, so there is nothing to pack: `size` shows why")
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for arc, _, data in files:
            st = stats[arc]; i = tarfile.TarInfo(arc); i.size, i.mtime, i.mode = len(data), int(st.st_mtime), st.st_mode & 0o777
            t.addfile(i, io.BytesIO(data))
    blob = seal(public, buf.getvalue()); tmp = atomic_io.tmp_name(out)
    try: tmp.write_bytes(blob); atomic_io.replace(tmp, out)
    except OSError as e: atomic_io.replace_failed(tmp); raise Refused(f"cannot write {out} ({e.strerror})")
    print(f"made {out}: {len(blob) / 1e6:.1f} MB"); report([(a, *summary(d)) for a, _, d in files], left)
    return {"files": len(files), "bytes": sum(len(d) for _, _, d in files), "left": dict(Counter(why for why, _ in left))}


# ---------- restore ----------
def test_counts(private, blob):
    """Open a sealed backup and count its file payloads without extracting them."""
    plain_tar = io.BytesIO(unseal(private, blob))
    files = size = 0
    try:
        with gzip.GzipFile(fileobj=plain_tar) as tar_stream:
            with tarfile.open(fileobj=tar_stream, mode="r|") as archive:
                for item in archive:
                    if not item.isfile():
                        raise tarfile.ReadError("expected a regular file")
                    with archive.extractfile(item) as data:
                        while chunk := data.read(1024 * 1024):
                            size += len(chunk)
                    files += 1
            while tar_stream.read(1024 * 1024):
                pass  # Check the gzip trailer, also when the final tar block was already read.
    except (tarfile.TarError, OSError, EOFError, zlib.error):
        raise Refused("damaged backup contents: nothing was written") from None
    return files, size


def holds_files(top, mine=()):
    """True when there is a file at or under top, apart from `mine`. Folders without files are an empty tree."""
    return top.is_file() or any(Path(d) / f not in mine for d, _, fs in os.walk(top) for f in fs)

def restore(src, places, private, to=None, overwrite=False, mine=()):
    """mine = the settings, public key and names files of this machine: they have to be there first, so they do not count as `holds files` and are never replaced."""
    try: blob = src.read_bytes()
    except OSError as e: raise Refused(f"cannot read {src} ({e.strerror})")
    plain_tar = io.BytesIO(unseal(private, blob))
    try:
        with tarfile.open(fileobj=plain_tar, mode="r:gz") as t: items = [(i, t.extractfile(i).read() if i.isfile() else None) for i in t.getmembers()]
    except (tarfile.TarError, OSError, EOFError, zlib.error): raise Refused(f"{src} opened with this key, but what is inside is not a backup: nothing was written")
    todo, tops = [], {}
    for i, data in items:
        name, _, rel = i.name.partition("/")
        if data is None or not re.fullmatch(r"[\w-]+", name) or Path(rel).anchor or ".." in Path(rel).parts: raise Refused(f"unsafe path in the archive: {i.name}")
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
    make_again()


def main(argv):
    ap = argparse.ArgumentParser(prog="backup.py"); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new-key").add_argument("private_key", type=Path, help="a new file OFF this machine")
    sub.add_parser("size").add_argument("--counts", action="store_true", help="numbers per entry and per reason left out, no file name")
    sub.add_parser("make").add_argument("file", type=Path)
    r = sub.add_parser("restore"); r.add_argument("file", type=Path); r.add_argument("--key", type=Path, required=True, help="the private key file made by new-key")
    r.add_argument("--to", type=Path); r.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    os.umask(0o077)              # what is written (keys, archive, restored secrets) is for this user only
    try:
        if a.cmd == "new-key":       # the owner's first command: it needs no settings file (#5260)
            public = scrub.HOME / PUBLIC; new_key(a.private_key, public)
            print(f"private key: {a.private_key} (keep it in your Google Drive, never left on this machine or in the repo; without it no archive opens)\npublic key: {public} (stays here)")
            return 0
        public, pack = settings(a.cmd == "restore")
        if a.cmd == "make": make(a.file, pack, public)
        elif a.cmd == "size" and a.counts: print("\n".join(breakdown(pack, private_mark(public) if public.exists() else b"")))
        elif a.cmd == "size":
            files, left = collect(pack, private_mark(public) if public.exists() else b"", say=lambda line: print(line, file=sys.stderr, flush=True), keep=summary)
            report([(arc, *s) for arc, _, s in files], left)
        else: restore(a.file, pack, a.key, a.to, a.overwrite, (scrub.HOME / SETTINGS, public, scrub.names_file()))
    except Refused as e: print(f"backup: {e}", file=sys.stderr); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

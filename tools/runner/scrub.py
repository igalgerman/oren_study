"""#783 privacy step 0: ONE central scrub for every GitHub write the bots make (runner.run is the single gh entry point).
The kid's real name never lives in the repo: the list is read from `private_names.txt` in the private data folder
(`OREN_HOME`, default ~/.oren, same as tools/playlog.py) or env PRIVATE_NAMES_FILE; env PRIVATE_NAMES (comma list) also works.
Hebrew word -> הילד, Latin word -> the kid (possessive: the kid's); Hebrew one-letter prefixes keep working.
Protected: a name inside a longer word, path, URL, or identifier marked with "/", "_" or ".".
A name at the start of a bare hyphenated word is replaced (#5921).
No names: nothing changes, ONE warning per day, the dashboard shows an ALARM line."""
import calendar, json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import ghcache

HOME = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")
RUNS = ghcache.RUNS
STATE = RUNS / "privacy_scrub.json"      # {"warned": "YYYY-MM-DD", "fixes": n, "sweep_at": ts}
WARNING = "privacy scrub: no names file"
HEB, LAT = "הילד", "the kid"
PROJECT_WORD = "the private project"
_HEB_RE = re.compile(r"[֐-׿]")
_NIKUD = "֑-ׇ"
_CACHE = {}

def names_file():
    return Path(os.environ.get("PRIVATE_NAMES_FILE") or HOME / "private_names.txt")

def names():
    """The configured names (file lines + env list), stripped, no blanks, no duplicates."""
    out = []
    try: out += names_file().read_text(encoding="utf-8").splitlines()
    except OSError: pass
    out += (os.environ.get("PRIVATE_NAMES") or "").split(",")
    seen, res = set(), []
    for n in (x.strip() for x in out):
        if n and not n.startswith("#") and n.lower() not in seen: seen.add(n.lower()); res.append(n)
    return res

def project_names_file():
    return Path(os.environ.get("PRIVATE_PROJECT_NAMES_FILE") or HOME / "private_projects.txt")

def project_names():
    """#3710: the private PROJECT names (file `private_projects.txt` in the private home + env PRIVATE_PROJECT_NAMES, comma list).
    A separate list from the kid names: they are replaced by PROJECT_WORD, anywhere in the text, and refused by the pre-push guard."""
    out = []
    try: out += project_names_file().read_text(encoding="utf-8").splitlines()
    except OSError: pass
    out += (os.environ.get("PRIVATE_PROJECT_NAMES") or "").split(",")
    seen, res = set(), []
    for n in (x.strip() for x in out):
        if n and not n.startswith("#") and n.lower() not in seen: seen.add(n.lower()); res.append(n)
    return res

MISSING = ("privacy scrub: the names list is empty (#876): set env PRIVATE_NAMES (comma list; a GitHub Actions secret, a cloud "
           "environment variable) or the private_names.txt file")

def require(ns=None):
    """#876: loud when no names are configured (the scrub would silently replace nothing). Raises RuntimeError with a clear
    message; never prints or includes the names. -> the number of names."""
    ns = names() if ns is None else ns
    if not ns: raise RuntimeError(MISSING)
    return len(ns)

# Allow bare hyphenated words, but check for path and URL markers after their suffixes.
_BEFORE = r"(?<![\w/\\@#~.\-])"
_AFTER = r"(?![\w" + _NIKUD + r"]|(?:-\w+)*(?:[/\\_.]\w|://))"
_HEB_PREFIX = r"(?:של|[ולבכמהש]{1,2})?"

def _compile(ns):
    key = tuple(ns)
    if key in _CACHE: return _CACHE[key]
    heb = [n for n in ns if _HEB_RE.search(n)]
    lat = [n for n in ns if not _HEB_RE.search(n)]
    pats = []
    if heb:
        alt = "|".join(re.escape(n) for n in sorted(heb, key=len, reverse=True))
        pats.append(("h", re.compile(_BEFORE + "(?P<p>" + _HEB_PREFIX + ")(?P<n>" + alt + ")" + _AFTER)))
    if lat:
        alt = "|".join(re.escape(n) for n in sorted(lat, key=len, reverse=True))
        pats.append(("l", re.compile(_BEFORE + "(?P<n>" + alt + ")(?P<s>['’]s)?" + _AFTER, re.I)))
    _CACHE[key] = pats
    return pats

def _heb(m):
    p = m.group("p") or ""
    if p == "של": return "של " + HEB
    if not p: return HEB
    return p + ("ילד" if p[-1] in "לבכה" else HEB)

def _lat(m): return LAT + ("'s" if m.group("s") else "")

def scrub(text, ns=None):
    """Pure: text with every configured name replaced. `ns` = the name list (default: read from the file / env)."""
    if not text: return text
    ns = names() if ns is None else ns
    if not ns: return text
    for kind, pat in _compile(ns):
        text = pat.sub(_heb if kind == "h" else _lat, text)
    return text

def scrub_projects(text, pns=None):
    """#3710 pure: every private project name -> PROJECT_WORD, case-insensitive, also inside a word, path or URL (a project name must
    not appear in the public repo at all, so no boundary rules)."""
    if not text: return text
    pns = project_names() if pns is None else pns
    if not pns: return text
    alt = "|".join(re.escape(n) for n in sorted(pns, key=len, reverse=True))
    return re.sub(alt, PROJECT_WORD, text, flags=re.I)

def scrub_all(text, ns=None, pns=None):
    return scrub_projects(scrub(text, ns), pns)

# ---------- the gh command ----------
_TEXT_FLAGS = {"--title", "-t", "--body", "-b", "--comment", "--description", "-d", "--message", "-m", "--subject"}
_FILE_FLAGS = {"--body-file", "--input"}
_KEYS = {"title", "body", "description", "message", "commit_title", "commit_message"}
_FIELD = ("-f", "-F", "--field", "--raw-field")

def _content(text, ns, pns=None):
    """A file or stdin body. #5925: JSON with \\u escapes hides a Hebrew name from the text match, so its strings are read and scrubbed."""
    s = scrub_all(text, ns, pns)
    if "\\u" not in s: return s
    def walk(v):
        if isinstance(v, str): return scrub_all(v, ns, pns)
        if isinstance(v, list): return [walk(x) for x in v]
        return {k: walk(x) for k, x in v.items()} if isinstance(v, dict) else v
    try: d = json.loads(s)
    except ValueError: return s
    w = walk(d)
    return s if w == d else json.dumps(w, ensure_ascii=False)

def _file(path, ns, tmpdir, pns=None):
    """--body-file / -F body=@file: scrub the file's text into a temp copy; -> its path (the original when missing or clean).
    A file that is not UTF-8 raises (#5925): the names in it cannot be found, so nothing is posted."""
    try: t = Path(path).read_text(encoding="utf-8")
    except OSError: return path
    s = _content(t, ns, pns)
    if s == t: return path
    tmpdir.mkdir(parents=True, exist_ok=True)
    p = tmpdir / f"scrub-{os.getpid()}-{time.time_ns()}.txt"
    p.write_text(s, encoding="utf-8")
    return str(p)

def scrub_cmd(cmd, input=None, ns=None, tmpdir=None, pns=None):
    """Every text argument of a gh WRITE command (and stdin for `--body-file -` / `--input -`) scrubbed. Reads pass unchanged.
    -> (cmd, input)."""
    cmd = [str(c) for c in cmd]
    if not ghcache.is_write(cmd): return cmd, input
    try:                                                  # #3957: a created issue with no `area:` tag gets one (this is the one door of every gh write)
        import mission
        cmd, input = mission.tag_cmd(cmd, input)
    except Exception: pass
    ns = names() if ns is None else ns
    pns = project_names() if pns is None else pns       # #3710: the private project names, a separate list
    if not ns and not pns: return cmd, input
    tmpdir = tmpdir or RUNS / "scrub_tmp"
    api = cmd[1] == "api"
    files = _FILE_FLAGS if api else _FILE_FLAGS | {"-F"}      # #5925: outside `gh api`, -F is --body-file
    def body_file(path):
        nonlocal input
        if path != "-": return _file(path, ns, tmpdir, pns)
        if isinstance(input, str): input = _content(input, ns, pns)
        return path
    def field(flag, kv):
        k, sep, v = kv.partition("=")
        if not sep or re.sub(r".*\[(\w+)\]$", r"\1", k) not in _KEYS: return kv      # #5925: comments[][body] too
        if flag in ("-F", "--field") and v.startswith("@"): return f"{k}=@{body_file(v[1:])}"
        return f"{k}={scrub_all(v, ns, pns)}"
    out, i = [], 0
    while i < len(cmd):
        a = cmd[i]
        nxt = cmd[i + 1] if i + 1 < len(cmd) else None
        flag, eq, val = a.partition("=")
        if a in _TEXT_FLAGS and nxt is not None: out += [a, scrub_all(nxt, ns, pns)]; i += 2
        elif a in files and nxt is not None: out += [a, body_file(nxt)]; i += 2
        elif api and a in _FIELD and nxt is not None: out += [a, field(a, nxt)]; i += 2
        elif eq and a.startswith("--") and flag in _TEXT_FLAGS: out.append(f"{flag}={scrub_all(val, ns, pns)}"); i += 1
        elif eq and flag in _FILE_FLAGS: out.append(f"{flag}={body_file(val)}"); i += 1
        elif eq and api and flag in ("--field", "--raw-field"): out.append(f"{flag}={field(flag, val)}"); i += 1
        elif api and a[:2] in ("-f", "-F") and "=" in a: out.append(a[:2] + field(a[:2], a[2:])); i += 1
        else: out.append(a); i += 1
    return out, input

# ---------- state, warning, dashboard ----------
def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception: return {}

def _save(d):
    try: RUNS.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def warn_once(now=None, say=None):
    """No names: ONE warning per hour (log line + say). -> True when it warned."""
    now = time.time() if now is None else now
    st = _load()
    if now - st.get("warned_at", 0) < 3600: return False                      # #876: once per hour
    st["warned_at"] = now; _save(st)
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        with open(RUNS / "privacy_scrub.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))} {WARNING}\n")
    except OSError: pass
    if say: say(WARNING)
    return True

NO_PROJECTS = "privacy scrub: no private project names file (private_projects.txt in the private folder): project names are not removed from GitHub text"

def warn_projects_once(now=None, say=None):
    """#5710: no private project names: ONE warning a day. -> True when it warned."""
    now = time.time() if now is None else now
    st = _load()
    if now - st.get("projects_warned_at", 0) < 86400: return False
    st["projects_warned_at"] = now; _save(st)
    if say: say(NO_PROJECTS)
    return True

def status_line(ns=None, pns=None):
    """Dashboard line: the counts, never the names."""
    ns = names() if ns is None else ns
    pns = project_names() if pns is None else pns
    st = _load()
    fixed = f" · sweep fixed {st['fixes']}" if st.get("fixes") else ""
    proj = f" · {len(pns)} private project name{'s' if len(pns) != 1 else ''}" if pns else ""
    return (f"privacy scrub: on ({len(ns)} names){fixed}" if ns else "privacy scrub: no names file · ALARM") + proj

# ---------- the sweep (cloud sessions write with their own gh) ----------
SWEEP_WINDOW_S = 30 * 60
SWEEP_EVERY_S = 10 * 60

def _epoch(iso):
    try: return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError): return 0

def _comment_id(url):
    m = re.search(r"issuecomment-(\d+)", url or "")
    return m[1] if m else None

def sweep(cache, edit_title, edit_comment, now=None, ns=None, edit_body=None, pns=None):
    """Issues/PRs touched in the last 30 min (from the ghcache read, no extra calls): a title or a new comment with a name is
    rewritten through the scrub (#1568: also the issue/PR body, and a comment edited later; an edit bumps updatedAt, so it is in the window). edit_title(kind, number, text) / edit_comment(id, text) -> True when the edit worked; a failed edit is
    tried again at the next sweep (the text still holds the name). -> number of fixes."""
    now = time.time() if now is None else now
    ns = names() if ns is None else ns
    pns = project_names() if pns is None else pns
    if not (ns or pns) or not cache: return 0
    fixes = 0
    recent = lambda it: now - _epoch(it.get("updatedAt") or it.get("createdAt")) <= SWEEP_WINDOW_S
    for kind, items in (("issue", (cache.get("open") or []) + (cache.get("closed") or [])), ("pr", cache.get("prs") or [])):
        for it in items:
            if not recent(it): continue
            t = it.get("title") or ""
            s = scrub_all(t, ns, pns)
            if s != t and edit_title(kind, it["number"], s): fixes += 1
            b = it.get("body") or ""
            sb = scrub_all(b, ns, pns)
            if edit_body and sb != b and edit_body(kind, it["number"], sb): fixes += 1      # #1568: bodies, new or edited
            for c in it.get("comments") or []:
                if now - max(_epoch(c.get("createdAt")), _epoch(c.get("updatedAt"))) > SWEEP_WINDOW_S: continue
                b, cid = c.get("body") or "", _comment_id(c.get("url"))
                sb = scrub_all(b, ns, pns)
                if sb != b and cid and edit_comment(cid, sb): fixes += 1
    return fixes

def sweep_due(now=None):
    now = time.time() if now is None else now
    st = _load()
    if now - st.get("sweep_at", 0) < SWEEP_EVERY_S: return False
    st["sweep_at"] = now; _save(st)
    return True

def add_fixes(n):
    if n: st = _load(); st["fixes"] = st.get("fixes", 0) + n; _save(st)

if __name__ == "__main__" and sys.argv[1:] == ["require"]:     # python3 tools/runner/scrub.py require  (CI steps, setup checks)
    try: print(f"privacy scrub: {require()} names ok")
    except RuntimeError as e: print(e, file=sys.stderr); sys.exit(1)

"""The manager's OWN approval of a PR that is otherwise the owner's (his order, 30 Dec 2026: it approves alone and asks him only when that is really needed).
It never counts as the owner's words: no owner record is written, and only merge_ok.gate_record reads it (never owner_q.gate, `--yes` gates, owner_apply or owner_auto).

OFF unless root wrote SWITCH, so no agent of the factory and not the manager itself can turn it on or widen it:
  {"enabled": true, "user": "<the manager's Linux user>", "kinds": ["tool-fix"], "daily_max": 3}
Off = delete the file, or "enabled": false. Read on every decision, so it counts at once.

A decision is one file per PR head, DIR/<pr>-<head>.json, written by the manager's Linux user:
  {"pr": 7, "head": "<40 hex>", "kind": "tool-fix", "decision": "approve", "power": "no", "checker": "<who checked>", "why": "..."}
"power" is the answer of a separate check of this head to "does it let any agent do more than today?": only "no" counts ("yes", "unclear" or nothing = the owner).
"decision": "ask" = the owner's card goes up now; it may replace an approval that is not merged yet (one rename), and counts up to the merge call itself. The file's owner in the kernel is the proof of who wrote it: another user cannot create a file owned by the manager.

The only kind, 'tool-fix', is read from the parsed code before and after, not from words in the diff: a python file of the owner's list (approver.APPROVAL_PATHS, never this file) where only comments
or layout changed, or where only the bodies of the REPORT functions (what a reminder lists and says) changed and use nothing but plain values and SAFE names. Nothing else in the PR is the owner's or the approver's.
Everything else stays the owner's: the command guard, trust, sign-in, settings and permission files, the script gates, the merge system, this file, secrets, money, privacy, deletes, renames,
a task or PR marked for him, a head the approver rejected, a PR whose card is already up, and any question of the task he has not answered with yes. An Opus review PASS of the head and green CI are needed as before.
Run the tests: python3 tools/runner/test_manager_answer.py"""
import ast, builtins, json, os, re, stat, time
from pathlib import Path

SWITCH = Path("/etc/factory-manager/switch.json")
DIR = Path("/var/lib/factory-manager/decisions")
KINDS = ("tool-fix",)
REPORT = {"tools/owner_run.py": ("stale_pending", "alarm_text", "todo_lines", "table", "use_colour")}
SAFE = frozenset("len str int bool float sorted sum any all min max set list dict tuple range enumerate zip round isinstance reversed epoch effective private_jobs pc_only True False None".split())
SAFE_ATTR = frozenset("get append extend join items keys values sort strip lower upper startswith endswith split ljust rjust count index on_pc".split())
MAX_DAY = 10              # the switch cannot ask for more
WAIT_S = 20 * 60          # the owner's card waits this long for the manager's decision, then it goes up as always
MAX_WAITS = 3             # heads of one PR that wait: a head that keeps moving cannot hold his card for ever
REGISTRY_LINE = re.compile(r'\s*(?:"(?:note|added)"\s*:\s*"(?:[^"\\]|\\.)*"|"optional"\s*:\s*true)\s*,?\s*')
REGISTRY_WAS, REGISTRY_NOW = re.compile(r'\s*"status"\s*:\s*"pending"\s*,?\s*'), re.compile(r'\s*"status"\s*:\s*"(?:standing|done|retired)"\s*,?\s*')      # a script only leaves the list of waiting ones
ODD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]|Subproject commit")
HOLD_LABELS = {"owner-merge", "keep-owner", "no-automerge"}
MAX_BYTES = 4096
HEAD = re.compile(r"[0-9a-f]{40}")

def _read(path, uid):
    """(text, ctime) of a small regular file owned by `uid`, that nobody else can write and that has one name only; None otherwise. Never follows a link."""
    try: fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError: return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != uid or st.st_nlink != 1 or st.st_mode & 0o022 or st.st_size > MAX_BYTES: return None
        try: return f.read(MAX_BYTES + 1).decode("utf-8"), st.st_ctime      # ctime: the writer cannot set it back
        except (OSError, UnicodeDecodeError): return None

def _json(path, uid):
    got = _read(path, uid)
    try: d = json.loads(got[0]) if got else None
    except ValueError: d = None
    return (d, got[1]) if isinstance(d, dict) else (None, 0)

def _uid_of(name):
    import pwd; return pwd.getpwnam(name).pw_uid      # here, not above: the runner also starts where there is no pwd (Windows), and there this is off

def switch(path=None, root=0, was=False):
    """{'uid', 'kinds', 'daily_max'} when root switched it on with a valid file, else None (= off). `was`: also when it says "enabled": false (the look back at a merged PR)."""
    d, _ = _json(path or SWITCH, root)
    if not d or not (d.get("enabled") is True or was and d.get("enabled") is False): return None
    kinds, most = d.get("kinds"), d.get("daily_max")
    if not isinstance(kinds, list) or not kinds or any(k not in KINDS for k in kinds): return None
    if type(most) is not int or not 1 <= most <= MAX_DAY: return None
    try: uid = _uid_of(d.get("user"))
    except (KeyError, TypeError, ImportError): return None
    if uid in (root, os.getuid()): return None      # the factory's own user or root would prove nothing
    return {"uid": uid, "kinds": tuple(kinds), "daily_max": most}

def _registry_only(f, patches):
    """Pure: a file of the owner-script registry where only the note, the date or `optional` changed, or a waiting script left the list (never what a script is, does or who runs it, never a hold lifted)."""
    import approver
    got = approver._changed(patches.get(f["path"]))
    if not (f["path"].startswith(approver.REGISTRY_DIR) and f["path"].endswith(".json") and f["status"] == "modified" and got): return False
    return all(REGISTRY_LINE.fullmatch(l) or REGISTRY_NOW.fullmatch(l) for l in got[0]) and all(REGISTRY_LINE.fullmatch(l) or REGISTRY_WAS.fullmatch(l) for l in got[1])

def _module_names(src):
    """Every name of the module scope: what a function would reach when a name is not its own."""
    import symtable; return set(symtable.symtable(src.decode("utf-8"), "x", "exec").get_identifiers())

def _plain(new, old, taken):
    """Pure: the new body of a REPORT function only computes a value: names it had, its own variables and SAFE names, no import, no attribute outside SAFE_ATTR and its old ones, nothing assigned but a variable.
    Its own names must not be a builtin or one of `taken` (the module's names): the name of a comprehension or a lambda argument is the global one again outside of it."""
    had = {n.id for n in ast.walk(old) if isinstance(n, ast.Name)}; had_attr = {n.attr for n in ast.walk(old) if isinstance(n, ast.Attribute)}
    own = {n.id for n in ast.walk(new) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {n.arg for n in ast.walk(new) if isinstance(n, ast.arg)}
    if own & (taken | set(dir(builtins))) or any(n.startswith("__") for n in own): return False      # __builtins__ is in neither list
    for n in ast.walk(new):
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Delete, ast.ClassDef, ast.AsyncFunctionDef, ast.Await, ast.With, ast.Try, ast.Raise, ast.NamedExpr, ast.While, ast.Yield, ast.YieldFrom)): return False
        if isinstance(n, (ast.Attribute, ast.Subscript)) and not isinstance(n.ctx, ast.Load): return False
        if isinstance(n, ast.Attribute) and n.attr not in SAFE_ATTR | had_attr: return False
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in SAFE | had | own: return False
    return True

def same_power(path, old, new):
    """Pure: the python file does the same before (`old` bytes) and after (`new`), but for comments, layout and REPORT functions that only compute a value."""
    if old is None or new is None or old.split(b"\n", 1)[0] != new.split(b"\n", 1)[0]: return False      # the first line names the interpreter
    try: a, b, taken = ast.parse(old), ast.parse(new), _module_names(old) | _module_names(new)
    except (SyntaxError, ValueError): return False
    names = REPORT.get(path, ())
    fa, fb = ({n.name: n for n in m.body if isinstance(n, ast.FunctionDef) and n.name in names} for m in (a, b))
    if set(fa) != set(fb) or any(sum(isinstance(n, ast.FunctionDef) and n.name == k for n in m.body) != 1 for m in (a, b) for k in fa): return False
    for k in fa:
        if ast.dump(fa[k]) != ast.dump(fb[k]) and not _plain(fb[k], fa[k], taken): return False
        fa[k].body = fb[k].body = []
    return ast.dump(a) == ast.dump(b)

def tool_files(files):
    """Pure: the files of the PR that only the owner decides and that the manager may look at: python files of approver.APPROVAL_PATHS, never this one."""
    import approver
    return [f["path"] for f in files or [] if approver.approval_path(f.get("path")) and f["path"].endswith(".py") and f["path"] != "tools/runner/manager_answer.py"]

def kind_of(files, labels=(), patches=None, texts=None):
    """Pure: 'tool-fix', or '' = not the manager's. files = [{path, previous?, status?}], patches = {path: patch text} (a file with no readable patch = ''), texts = {tool file: (bytes before, bytes after)}."""
    import approver
    names = {l.get("name") if isinstance(l, dict) else l for l in labels or []}
    patches, texts, tools = patches or {}, texts or {}, tool_files(files)
    if not tools or names & {"keep-owner", "no-automerge"}: return ""
    for f in files:
        p, name = f["path"], f["path"].rpartition("/")[2]
        test = name.startswith("test_") and name.endswith(".py") or ".test." in name
        if f.get("previous") not in (None, "", p) or not (f.get("status") == "modified" or f.get("status") == "added" and test) or name.startswith("test_guard"): return ""
        if approver._changed(patches.get(p)) is None or ODD.search(patches[p]): return ""
        if p in tools and (f["status"] != "modified" or not same_power(p, *texts.get(p, (None, None))) or any(approver._secret_like(l) for l in approver._changed(patches[p])[0])): return ""
    rest = [f for f in files if f["path"] not in tools]
    if rest and (approver.card_only(rest, patches) or any(f["path"].startswith((".github/", ".githooks/", ".claude/")) for f in rest)): return ""
    judged = [f for f in rest if not _registry_only(f, patches)]
    return "" if judged and approver.approver_kinds(judged, (), patches) else "tool-fix"

def _within_cap(sw, name, at, folder):
    """The day's (UTC) first `daily_max` approvals count; a later one waits for the owner. An unreadable folder = no."""
    day, before = int(at // 86400), 0
    try:
        for p in os.scandir(folder):
            st = p.stat(follow_symlinks=False)
            if p.name == name or st.st_uid != sw["uid"] or int(st.st_ctime // 86400) != day or (st.st_ctime, p.name) >= (at, name): continue
            d, _ = _json(p.path, sw["uid"])
            if not d or d.get("decision") != "ask": before += 1      # an unreadable file counts as an approval
    except OSError: return False
    return before < sw["daily_max"]

def decision(pr, head, sw, folder=None, now=None, was=False):
    """The manager's valid approval of exactly this PR head, or None. A decision older than two days (not looked at with `was`) or from the future does not count."""
    if not HEAD.fullmatch(head or ""): return None
    folder, name = folder or DIR, f"{int(pr)}-{head}.json"
    d, at = _json(Path(folder) / name, sw["uid"])
    if not d or d.get("pr") != int(pr) or d.get("head") != head or d.get("decision") != "approve" or d.get("power") != "no": return None
    if d.get("kind") not in sw["kinds"] or not all(str(d.get(k) or "").strip() for k in ("why", "checker")): return None
    age = (now or time.time()) - at
    if age < -60 or age > 2 * 86400 and not was: return None
    return {**d, "at": at} if _within_cap(sw, name, at, folder) else None

class Unread(Exception): pass

def _gh(R, *a):
    rc, out = R.gh(*a)
    if rc: raise Unread(a[1])
    return out

def _texts(R, paths, head):
    """{path: (bytes at the commit the PR started from, bytes at the head)}."""
    import base64
    repo = R.cur_repo()
    base = json.loads(_gh(R, "api", f"repos/{repo}/compare/{R.BRANCH}...{head}?per_page=1", "--jq", "{sha: .merge_base_commit.sha}"))["sha"]
    def text(p, ref):      # -> (mode, bytes) from the git tree itself, which never follows a link
        folder, _, name = p.rpartition("/")
        row = [x for x in json.loads(_gh(R, "api", f"repos/{repo}/git/trees/{ref}:{folder}"))["tree"] if x["path"] == name]
        if len(row) != 1 or row[0]["mode"] not in ("100644", "100755"): return "", None
        d = json.loads(_gh(R, "api", f"repos/{repo}/git/blobs/{row[0]['sha']}"))
        if d.get("encoding") != "base64": raise Unread(p)
        return row[0]["mode"], base64.b64decode(d["content"])
    out = {}
    for p in paths:
        a, b = (text(p, base), text(p, head)) if re.fullmatch(r"[\w-][\w.-]*/[\w./-]+|\.claude/hooks/[\w.-]+", p) else (("", None), ("", None))
        out[p] = (a[1], b[1]) if a[0] == b[0] else (None, None)      # a link, a changed file mode or an odd name = the owner's
    return out

def _live_kind(R, pr, head, issues):
    """The kind of the PR as GitHub shows it now, '' when it is the owner's. Raises Unread when something could not be read."""
    now = json.loads(_gh(R, "pr", "view", str(pr), "--json", "headRefOid,labels"))
    if now.get("headRefOid") != head or not issues: return ""
    for n in issues:
        got = R.ISSUE_LABELS(int(n))
        if got is None: raise Unread(n)
        if R._MO.has_task_gate(got) or {l.get("name") if isinstance(l, dict) else l for l in got} & HOLD_LABELS: return ""
    files, patches, state = R._approver_files_read(pr)
    if state == "failed": raise Unread(pr)
    tools = tool_files(files) if state == "ok" else []
    if not tools or R.approver_head_rejected_why(pr, head, issues) or not R.REVIEW_OK(pr, head): return ""      # a REJECT is beaten only by the owner's own yes
    return kind_of(files, now.get("labels"), patches, _texts(R, tools, head))

def approves(pr, head, issues, was=False):
    """The manager's valid decision for this head, None, or "error" (there is one, but GitHub could not be read now: asked again, no card). `was`: asked after the merge.
    The caller (merge_ok.gate_record) checks that no card is up and that the owner refused nothing."""
    try:
        sw = switch(was=was)
        d = decision(pr, head, sw, was=was) if sw else None
        if not d: return None
        import runner as R
        if _live_kind(R, pr, head, issues) != d["kind"]: return None
        _note(R, pr, head, d)
        return d
    except (Unread, ValueError, KeyError): return "error"
    except Exception: return None

def taken_back(pr, head):
    """'' or why this head must not merge now: the manager's approval opened its gate earlier (_note's mark) and no longer stands (replaced by "ask", switched off, too old), and the owner has not approved it either.
    Asked right before the merge call, because the gate was read minutes before. Costs one local file read for every other PR."""
    import runner as R
    if not (Path(R.RUNS) / "manager_approved" / f"{int(pr)}-{head}").exists(): return ""
    try:
        sw = switch()
        if sw and decision(pr, head, sw): return ""
        body = json.loads(_gh(R, "pr", "view", str(pr), "--json", "body")).get("body")
        if R.MERGE_OK(pr, head, R.pr_issues(body)) == "open": return ""
    except Exception: pass
    return f"PR #{pr} head {head[:7]}: the manager's approval was taken back before the merge"

def stopped_after(pr, head, merged_at, folder=None):
    """True when the manager approved this head, it merged, and only then a stop turned the file into "ask" with "taken_back": true: the daily check raises no alarm. Our own mark must be from before the merge,
    the manager's file from after it. Anything unreadable = False (the alarm)."""
    try:
        import runner as R
        sw = switch(was=True)
        d, at = _json(Path(folder or DIR) / f"{int(pr)}-{head}.json", sw["uid"]) if sw else (None, 0)
        if not d or d.get("pr") != int(pr) or d.get("head") != head or d.get("decision") != "ask" or d.get("taken_back") is not True: return False
        return 0 < merged_at <= at and (Path(R.RUNS) / "manager_approved" / f"{int(pr)}-{head}").stat().st_mtime <= merged_at
    except (OSError, ValueError, TypeError): return False

def card_waits(pr, head, issues, now=None):
    """What the owner's card of this head does: False = it goes up, "" = never (the manager approved: the gate is open), None = not now. It waits for a kind the switch names with no decision file yet,
    at most WAIT_S from the first look (then it goes up, also when the manager is down) and for at most MAX_WAITS heads of a PR. RUNS/manager_ask.json is the list the manager reads. Never raises."""
    try:
        sw = switch()
        if not sw: return False
        import runner as R, atomic_io, merge_ok as M
        if os.path.lexists(DIR / f"{int(pr)}-{head}.json"):      # decided: "ask", over the cap or not valid = his card
            if not decision(pr, head, sw): return False
            return {"open": "", "error": None}.get(M.gate_state(pr, head, issues), False)
        f, now, key = Path(R.RUNS) / "manager_ask.json", now or time.time(), str(int(pr))
        try: st = {k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items() if now - v["at"] < 7 * 86400}
        except (OSError, ValueError, KeyError, TypeError, AttributeError): st = {}      # a broken list is written anew
        old = st.get(key) or {}
        if old.get("head") == head: return None if 0 <= now - old["at"] < WAIT_S else False
        if old.get("heads", 0) >= MAX_WAITS or not M.manager_may(pr, head, issues): return False
        kind = _live_kind(R, pr, head, issues)
        if kind not in sw["kinds"]: return False
        st[key] = {"pr": int(pr), "head": head, "kind": kind, "at": now, "heads": old.get("heads", 0) + 1}
        atomic_io.write_text(f, json.dumps(st)); return None
    except Exception: return False

def _note(R, pr, head, d):
    """One private line per approved head, for the owner's daily summary."""
    mark = Path(R.RUNS) / "manager_approved" / f"{int(pr)}-{head}"
    if mark.exists(): return
    mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    R.log_line(f"MANAGER approved PR #{pr} head {head[:7]} (kind {d['kind']}); not an owner answer")

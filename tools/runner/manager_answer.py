"""The manager's OWN approval of a PR that is otherwise the owner's (his order, 30 Dec 2026: it approves alone and asks him only when that is really needed).
It never counts as the owner's words: no owner record is written, and only merge_ok.gate_record reads it (never owner_q.gate, `--yes` gates, owner_apply or owner_auto).

OFF unless root wrote SWITCH, so no agent of the factory and not the manager itself can turn it on or widen it:
  {"enabled": true, "user": "<the manager's Linux user>", "kinds": ["tool-fix"], "daily_max": 3}
Off = delete the file, or "enabled": false. Read on every decision, so it counts at once.

A decision is one file per PR head, DIR/<pr>-<head>.json, written by the manager's Linux user:
  {"pr": 7, "head": "<40 hex>", "kind": "tool-fix", "decision": "approve", "power": "no", "checker": "<who checked>", "why": "..."}
"power" is the answer of a separate check of this head to "does it let any agent do more than today?": only "no" counts ("yes", "unclear" or nothing = the owner).
"decision": "ask" = the owner's card goes up now. The file's owner in the kernel is the proof of who wrote it: another user cannot create a file owned by the manager.

The only kind, 'tool-fix': a small edit of a file in TOOLS, whose changed lines name nothing of POWER, with nothing else in the PR that the owner or the Opus approver decides.
Everything else stays the owner's: the command guard, trust, sign-in, settings and permission files, the script gates, the merge system, this file, secrets, money, privacy, deletes, renames,
a task or PR marked for him, a head the approver rejected, a PR whose card is already up, and any question of the task he has not answered with yes. An Opus review PASS of the head and green CI are needed as before.
Run the tests: python3 tools/runner/test_manager_answer.py"""
import json, os, pwd, re, stat, time
from pathlib import Path

SWITCH = Path("/etc/factory-manager/switch.json")
DIR = Path("/var/lib/factory-manager/decisions")
KINDS = ("tool-fix",)
TOOLS = (".claude/hooks/ask_gate.py", "tools/owner_run.py")
MAX_LINES = 40            # changed lines in the TOOLS files together
MAX_DAY = 10              # the switch cannot ask for more
WAIT_S = 20 * 60          # the owner's card waits this long for the manager's decision, then it goes up as always
POWER = re.compile(r"approv|permission|allow|\bagent|\bkind\b|gate\b|sudo|getuid|subprocess|Popen|os\.system|\bexec|\beval|secret|password|token|credential|https?:|unlink|rmtree|\bremove\(", re.I)
REGISTRY_LINE = re.compile(r'\s*(?:"(?:status|note|added)"\s*:\s*"(?:[^"\\]|\\.)*"|"optional"\s*:\s*(?:true|false))\s*,?\s*')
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

def switch(path=None, root=0, was=False):
    """{'uid', 'kinds', 'daily_max'} when root switched it on with a valid file, else None (= off). `was`: also when it says "enabled": false (the look back at a merged PR)."""
    d, _ = _json(path or SWITCH, root)
    if not d or not (d.get("enabled") is True or was and d.get("enabled") is False): return None
    kinds, most = d.get("kinds"), d.get("daily_max")
    if not isinstance(kinds, list) or not kinds or any(k not in KINDS for k in kinds): return None
    if type(most) is not int or not 1 <= most <= MAX_DAY: return None
    try: uid = pwd.getpwnam(d.get("user")).pw_uid
    except (KeyError, TypeError): return None
    if uid in (root, os.getuid()): return None      # the factory's own user or root would prove nothing
    return {"uid": uid, "kinds": tuple(kinds), "daily_max": most}

def _registry_only(f, patches):
    """Pure: a file of the owner-script registry of which only the status, the note, the date or `optional` changed (never what a script is, does or who runs it)."""
    import approver
    got = approver._changed(patches.get(f["path"]))
    return f["path"].startswith(approver.REGISTRY_DIR) and f["path"].endswith(".json") and got is not None and all(REGISTRY_LINE.fullmatch(l) for l in got[0] + got[1])

def kind_of(files, labels=(), patches=None):
    """Pure: 'tool-fix', or '' = not the manager's. files = [{path, previous?, status?}], patches = {path: patch text}; a file without a readable patch = ''."""
    import approver
    names = {l.get("name") if isinstance(l, dict) else l for l in labels or []}
    patches = patches or {}
    if not files or names & {"keep-owner", "no-automerge"}: return ""
    for f in files:
        if f.get("status") not in ("modified", "added") or f.get("previous") not in (None, "", f.get("path")) or approver._changed(patches.get(f.get("path"))) is None: return ""
    tools = [f for f in files if f["path"] in TOOLS]
    rest = [f for f in files if f["path"] not in TOOLS]
    lines = [l for f in tools for side in approver._changed(patches[f["path"]])[:2] for l in side]
    if not tools or any(f["status"] != "modified" for f in tools) or len(lines) > MAX_LINES or any(POWER.search(l) or approver._secret_like(l) for l in lines): return ""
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

def _live_kind(R, pr, head, issues):
    """The kind of the PR as GitHub shows it now, '' when it is the owner's or anything could not be read."""
    rc, js = R.gh("pr", "view", str(pr), "--json", "headRefOid,labels")
    now = json.loads(js) if rc == 0 else {}
    if now.get("headRefOid") != head or not issues: return ""
    for n in issues:
        got = R.ISSUE_LABELS(int(n))
        if got is None or R._MO.has_task_gate(got) or {l.get("name") if isinstance(l, dict) else l for l in got} & HOLD_LABELS: return ""
    files, patches, state = R._approver_files_read(pr)
    if state != "ok" or R.approver_head_rejected_why(pr, head, issues) or not R.REVIEW_OK(pr, head): return ""      # a REJECT is beaten only by the owner's own yes
    return kind_of(files, now.get("labels"), patches)

def approves(pr, head, issues, was=False):
    """The manager's valid decision for this head, or None. Any doubt or failed read = None: the card goes to the owner. `was`: asked after the merge.
    The caller (merge_ok.gate_record) checks that no card is up and that the owner refused nothing."""
    try:
        sw = switch(was=was)
        d = decision(pr, head, sw, was=was) if sw else None
        if not d: return None
        import runner as R
        if _live_kind(R, pr, head, issues) != d["kind"]: return None
        _note(R, pr, head, d)
        return d
    except Exception: return None

def holds_card(pr, head, issues, now=None):
    """True while the owner's card of this head waits for the manager: a kind the switch names and no decision file yet, for at most WAIT_S from the first look (then the card goes up,
    also when the manager is down). The list of heads it waits for is what the manager reads: RUNS/manager_ask.json. Never raises."""
    try:
        sw = switch()
        if not sw: return False
        if os.path.lexists(DIR / f"{int(pr)}-{head}.json"): return False      # decided: approved = the gate is open; "ask", over the cap or not valid = his card
        import runner as R, atomic_io
        f, now, key = Path(R.RUNS) / "manager_ask.json", now or time.time(), f"{int(pr)}:{head}"
        try: st = json.loads(f.read_text(encoding="utf-8"))
        except FileNotFoundError: st = {}
        if key in st: return 0 <= now - st[key]["at"] < WAIT_S
        kind = _live_kind(R, pr, head, issues)
        if kind not in sw["kinds"]: return False
        st = {k: v for k, v in st.items() if now - v["at"] < 7 * 86400}
        st[key] = {"pr": int(pr), "head": head, "kind": kind, "at": now}
        atomic_io.write_text(f, json.dumps(st)); return True
    except Exception: return False

def _note(R, pr, head, d):
    """One private line per approved head, for the owner's daily summary."""
    mark = Path(R.RUNS) / "manager_approved" / f"{int(pr)}-{head}"
    if mark.exists(): return
    mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    R.log_line(f"MANAGER approved PR #{pr} head {head[:7]} (kind {d['kind']}); not an owner answer")

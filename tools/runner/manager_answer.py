"""The manager's OWN approval of a merge card. It never counts as the owner's words: no owner record is written, and only merge_ok._standing reads it
(never owner_q.gate, `--yes` gates, owner_apply or owner_auto).

OFF unless root wrote SWITCH, so no agent of the factory and not the manager itself can turn it on or widen it:
  {"enabled": true, "user": "<the manager's Linux user>", "kinds": ["game", "text", "code"], "daily_max": 10}
Off = delete the file, or "enabled": false. Read on every decision, so it counts at once.

A decision is one file per PR head, DIR/<pr>-<head>.json, written by the manager's Linux user:
  {"pr": 7, "head": "<40 hex>", "kind": "game", "decision": "approve", "why": "..."}
The file's owner in the kernel is the proof of who wrote it: another user cannot create a file owned by the manager.

Never the manager's: what approver.needs_owner or approver.approver_kinds names (permissions, secrets, money, privacy, hooks, settings, instruction files),
the merge system itself, a deleted file, an owner label, and a head the Opus approver rejected. The owner's 'no' or 'not now' always wins (merge_ok._standing). Review and CI are checked as before.
Run the tests: python3 tools/runner/test_manager_answer.py"""
import json, os, pwd, re, stat, time
from pathlib import Path

SWITCH = Path("/etc/factory-manager/switch.json")
DIR = Path("/var/lib/factory-manager/decisions")
KINDS = ("game", "text", "code")
MAX_BYTES = 4096
HEAD = re.compile(r"[0-9a-f]{40}")

def _read(path, uid):
    """(text, mtime) of a small regular file owned by `uid`, that nobody else can write and that has one name only; None otherwise. Never follows a link."""
    try: fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError: return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != uid or st.st_nlink != 1 or st.st_mode & 0o022 or st.st_size > MAX_BYTES: return None
        try: return f.read(MAX_BYTES + 1).decode("utf-8"), st.st_mtime
        except (OSError, UnicodeDecodeError): return None

def _json(path, uid):
    got = _read(path, uid)
    try: d = json.loads(got[0]) if got else None
    except ValueError: d = None
    return (d, got[1]) if isinstance(d, dict) else (None, 0)

def switch(path=None, root=0):
    """{'uid', 'kinds', 'daily_max'} when root switched it on with a valid file, else None (= off)."""
    d, _ = _json(path or SWITCH, root)
    if not d or d.get("enabled") is not True: return None
    kinds, most = d.get("kinds"), d.get("daily_max")
    if not isinstance(kinds, list) or not kinds or any(k not in KINDS for k in kinds): return None
    if type(most) is not int or most < 1: return None
    try: uid = pwd.getpwnam(d.get("user")).pw_uid
    except (KeyError, TypeError): return None
    if uid in (root, os.getuid()): return None      # the factory's own user or root would prove nothing
    return {"uid": uid, "kinds": tuple(kinds), "daily_max": most}

def kind_of(files, labels=(), patches=None):
    """Pure: 'game' | 'text' | 'code' of a PR the manager may be allowed to approve; '' = the owner's. files = [{path, previous?, status?}]."""
    import approver
    names = [l.get("name") if isinstance(l, dict) else l for l in labels or []]
    if "owner-merge" in names or approver.needs_owner(files, labels, patches): return ""
    if approver.approver_kinds(files, labels, patches): return ""      # privacy, owner scripts, instruction files, sensitive names: the Opus approver or the owner
    paths = []
    for f in files:
        if f.get("status") in ("removed", "deleted"): return ""
        paths += [p for p in (f.get("path"), f.get("previous")) if p]
    if any(p.startswith(approver.MERGE_SYSTEM) for p in paths): return ""
    if all(p.startswith("oren2/") for p in paths): return "game"      # game-tree-ok: only compares path names, reads no game file
    if all(p.startswith("docs/") and p.endswith(".md") for p in paths): return "text"
    return "code"

def _within_cap(sw, name, mtime, folder):
    """The day's (UTC) first `daily_max` decision files count; a later one waits for the owner. An unreadable folder = no."""
    day, before = int(mtime // 86400), 0
    try:
        for p in os.scandir(folder):
            st = p.stat(follow_symlinks=False)
            if p.name != name and st.st_uid == sw["uid"] and int(st.st_mtime // 86400) == day and (st.st_mtime, p.name) < (mtime, name): before += 1
    except OSError: return False
    return before < sw["daily_max"]

def decision(pr, head, sw, folder=None, now=None):
    """The manager's valid approval of exactly this PR head, or None. A decision older than two days or from the future does not count."""
    if not HEAD.fullmatch(head or ""): return None
    folder, name = folder or DIR, f"{int(pr)}-{head}.json"
    d, at = _json(Path(folder) / name, sw["uid"])
    if not d or d.get("pr") != int(pr) or d.get("head") != head or d.get("decision") != "approve": return None
    if d.get("kind") not in sw["kinds"] or not str(d.get("why") or "").strip(): return None
    if not -60 <= (now or time.time()) - at <= 2 * 86400: return None
    return d if _within_cap(sw, name, at, folder) else None

def approves(pr, head, issues):
    """True when the manager's own decision approves this head. Any doubt or failed read = False: the card waits for the owner. The caller (merge_ok._standing)
    still checks that the head's card exists and that the owner refused nothing."""
    try:
        sw = switch()
        d = decision(pr, head, sw) if sw else None
        if not d: return False
        import runner as R
        rc, js = R.gh("pr", "view", str(pr), "--json", "headRefOid,labels")
        now = json.loads(js) if rc == 0 else {}
        files, patches = R._approver_files(pr)
        if now.get("headRefOid") != head or not files or kind_of(files, now.get("labels"), patches) != d["kind"]: return False
        if R.approver_head_rejected_why(pr, head, issues): return False      # an approver REJECT is beaten only by the owner's own yes
        _note(R, pr, head, d)
        return True
    except Exception: return False

def _note(R, pr, head, d):
    """One private line per approved head, for the owner's daily summary."""
    mark = Path(R.RUNS) / "manager_approved" / f"{int(pr)}-{head}"
    if mark.exists(): return
    mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    R.log_line(f"MANAGER approved PR #{pr} head {head[:7]} (kind {d['kind']}); not an owner answer")

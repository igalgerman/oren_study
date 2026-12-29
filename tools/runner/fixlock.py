"""#1473: one fix session per PR head. Cause (retro #1449, lane/1434 on 19:39 and 19:43, three sessions on one P0 fix): every path that
starts a fix round started its own cloud session and none knew of the others: the issue's run (`runner.remote_fix`, a FIX verdict or a
failed tester), an auto-resume of the same issue (#264, a new run that re-reads the same FIX verdict) and a fix started by hand
(`runner.py <n> --cloud-fix=...`, `runner.cloud_job`). Now every one of them takes this lock first: one file per (issue, PR head) in
.runs/fixlock/, created atomically. A second start is refused and logged (.runs/fixlock.log) and does not start a session; the run waits
for the first round's RESULT instead. The lock is freed when the round ends (release), when the fix is pushed (a new head = a new key) or
after LIMIT_S (a dead round never keeps a PR locked; the wait of a round is 3 h, the lock 2 h).
#5913: a PR that fixes several issues also has ONE fix round per head across them: a claim per (PR, head) in .runs/fixlock/pr/. The holder
issue may go again; the others get no round on that head, nor while the holder's round is running. A round that never started drops its claim."""
import json, os, time

import runner as R

LIMIT_S = int(R.CFG.get("fix_lock_minutes", 120)) * 60

def _dir(): return R.RUNS / "fixlock"
def _path(n, head): return _dir() / f"{n}-{(head or 'nohead')[:12]}.json"
def log_path(): return R.RUNS / "fixlock.log"

def _log(line):
    try:
        log_path().parent.mkdir(parents=True, exist_ok=True)
        with open(log_path(), "a", encoding="utf-8", newline="\n") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError: pass

def log_text():
    try: return log_path().read_text(encoding="utf-8")
    except OSError: return ""

def _claims(pr, head="*"):
    """#5913: [(file, data)] of the claims on PR `pr` (all heads, or one)."""
    out = []
    for f in (_dir() / "pr").glob(f"{pr}-{head}.json"):
        try: out.append((f, json.loads(f.read_text(encoding="utf-8"))))
        except (OSError, ValueError): continue
    return out

def holder(pr, head, n, now=None):
    """#5913: the issue that bars issue n from a fix round on this PR head: another issue's claim on the head, or its running round. None = free."""
    now = time.time() if now is None else now
    for f, c in _claims(pr):
        if c.get("n") != n and (f.stem.split("-", 1)[1] == (head or "nohead")[:12] or (c.get("open") and now - float(c.get("at", 0) or 0) <= LIMIT_S)):
            return c.get("n")
    return None

def claim(pr, head, n, now=None):
    """#5913: take (PR, head) for issue n's fix round, atomically -> None, else the issue that holds it (see holder)."""
    now = time.time() if now is None else now
    other = holder(pr, head, n, now)
    if other is not None: return other
    p = _dir() / "pr" / f"{pr}-{(head or 'nohead')[:12]}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(p, "x", encoding="utf-8") as f: f.write(json.dumps({"n": n, "at": now, "open": True}))
    except FileExistsError:
        other = holder(pr, head, n, now)                    # another process created it first
        if other is not None: return other
        try: old = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): old = {}
        ran = bool(old.get("ran") or old.get("open") is False)     # a closed claim = a round ran on this head: a later refused start keeps it
        p.write_text(json.dumps({"n": n, "at": now, "open": True, "ran": ran}), encoding="utf-8")
    return None

def end(pr, n, drop=False, head="*"):
    """#5913: issue n's round on PR `pr` is over (the claim stays: that head had its run); drop = no model ran, the head is free again."""
    for f, c in _claims(pr, head):
        if c.get("n") != n: continue
        try:
            if drop and not c.get("ran"): f.unlink(missing_ok=True)
            else: f.write_text(json.dumps({**c, "open": False}), encoding="utf-8")
        except OSError: pass

def take(n, head, who, now=None, pr=None):
    """-> (True, '') when `who` now holds the fix round of issue n for this head, else (False, why: the holder and since when)."""
    now = time.time() if now is None else now
    if pr and (other := claim(pr, head, n, now)) is not None:        # #5913
        why = f"PR #{pr} head {(head or '?')[:7]} is held by the fix round of #{other} (one fix run per head)"
        _log(f"#{n} head {(head or '?')[:7]}: {who} refused: " + why)
        return False, why
    p = _path(n, head)
    p.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, json.dumps({"who": who, "at": now, "started": False}).encode()); os.close(fd)
            _log(f"#{n} head {(head or '?')[:7]}: {who} took the fix lock")
            return True, ""
        except FileExistsError:
            try: cur = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError): cur = {}
            if now - float(cur.get("at", 0) or 0) <= LIMIT_S:
                why = f"a fix round for #{n} on head {(head or '?')[:7]} is already running ({cur.get('who', '?')}, {int((now - float(cur.get('at', now))) / 60)} min)"
                _log(f"#{n} head {(head or '?')[:7]}: {who} refused: " + why)
                return False, why
            p.unlink(missing_ok=True)                                   # past the limit: the round is dead, take over
    return False, f"fix lock for #{n} busy"

def alive(n, head, pr=None, now=None):
    """#6057: read whether a lock refusal is backed by a round that can still produce a result (unlike running(): a PR claim counts, an unreadable lock too)."""
    now = time.time() if now is None else now
    other = holder(pr, head, n, now) if pr else None
    if other is not None:
        return any(c.get("n") == other and c.get("open") and now - c.get("at", 0) <= LIMIT_S
                   for _, c in _claims(pr))
    try:
        current = json.loads(_path(n, head).read_text(encoding="utf-8"))
        return now - float(current["at"]) <= LIMIT_S
    except FileNotFoundError:
        return False
    except (OSError, ValueError, KeyError, TypeError):
        return True  # A failed read does not prove that the holder has left.


def release(n, head, who, pr=None):
    """Frees the lock, only for the one who holds it."""
    p = _path(n, head)
    try:
        cur = json.loads(p.read_text(encoding="utf-8"))
        if cur.get("who") == who:
            p.unlink(missing_ok=True)
            if pr: end(pr, n, drop=cur.get("started") is False)      # #5913
    except (OSError, ValueError): pass

def running(n, head, now=None):
    """#6546: a fix round of issue n is going on this PR head (its lock is younger than LIMIT_S)."""
    try: cur = json.loads(_path(n, head).read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    return (time.time() if now is None else now) - float(cur.get("at", 0) or 0) <= LIMIT_S

UNSTARTED_S = 300                # #3137: a lock whose cloud session did not start within this is a phantom (a refused start), never a lane

def mark_started(n, head, who, pr=None, now=None):
    """#3137: the cloud session of this round started (or the points were sent to the running one): the lock is now a real round.
    #6057: now (+ pr) = a silent session was replaced: the round's time (LIMIT_S) counts from the new session, in the lock and in the PR claim."""
    p = _path(n, head)
    try:
        cur = json.loads(p.read_text(encoding="utf-8"))
        if cur.get("who") != who: return
        cur["started"] = True
        if now is not None: cur["at"] = now
        p.write_text(json.dumps(cur), encoding="utf-8")
        if pr and now is not None:
            for f, c in _claims(pr, (head or "nohead")[:12]):
                if c.get("n") == n and c.get("open"): f.write_text(json.dumps({**c, "at": now}), encoding="utf-8")
    except (OSError, ValueError): pass

def sweep(now=None):
    """#3137: drop every lock marked started:false (written by take, never marked) older than UNSTARTED_S. The watchdog calls it each tick. -> list of dropped file names."""
    now = time.time() if now is None else now
    out = []
    try:
        for f in _dir().glob("*.json"):
            try: cur = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError): continue
            if cur.get("started") is False and now - float(cur.get("at", 0) or 0) > UNSTARTED_S:
                f.unlink(missing_ok=True); out.append(f.name); _log(f"{f.stem}: dropped, its cloud session never started")
                num, head = f.stem.split("-", 1)
                for c in (_dir() / "pr").glob(f"*-{head}.json"): end(c.stem.split("-", 1)[0], int(num), drop=True, head=head)      # #5913
    except OSError: pass
    return out

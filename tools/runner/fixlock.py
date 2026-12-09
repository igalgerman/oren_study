"""#1473: one fix session per PR head. Cause (retro #1449, lane/1434 on 19:39 and 19:43, three sessions on one P0 fix): every path that
starts a fix round started its own cloud session and none knew of the others: the issue's run (`runner.remote_fix`, a FIX verdict or a
failed tester), an auto-resume of the same issue (#264, a new run that re-reads the same FIX verdict) and a fix started by hand
(`runner.py <n> --cloud-fix=...`, `runner.cloud_job`). Now every one of them takes this lock first: one file per (issue, PR head) in
.runs/fixlock/, created atomically. A second start is refused and logged (.runs/fixlock.log) and does not start a session; the run waits
for the first round's RESULT instead. The lock is freed when the round ends (release), when the fix is pushed (a new head = a new key) or
after LIMIT_S (a dead round never keeps a PR locked; the wait of a round is 3 h, the lock 2 h)."""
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

def take(n, head, who, now=None):
    """-> (True, '') when `who` now holds the fix round of issue n for this head, else (False, why: the holder and since when)."""
    now = time.time() if now is None else now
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

def release(n, head, who):
    """Frees the lock, only for the one who holds it."""
    p = _path(n, head)
    try:
        if json.loads(p.read_text(encoding="utf-8")).get("who") == who: p.unlink(missing_ok=True)
    except (OSError, ValueError): pass

UNSTARTED_S = 300                  # #3137: a lock whose cloud session did not start within this is a phantom (a refused start), never a lane

def mark_started(n, head, who):
    """#3137: the cloud session of this round started (or the points were sent to the running one): the lock is now a real round."""
    p = _path(n, head)
    try:
        cur = json.loads(p.read_text(encoding="utf-8"))
        if cur.get("who") == who:
            cur["started"] = True; p.write_text(json.dumps(cur), encoding="utf-8")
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
    except OSError: pass
    return out

"""#1863 disk-free watch (no model). Free space of the drive that holds the lane worktrees, from the watchdog tick:
  below disk_warn_gb (10)  -> one warning line in watchdog.log (each change into it);
  below disk_alarm_gb (5)  -> ONE owner alarm (console notice, else phone push) with the top consumers and the cleanup command;
                              again only after the free space went back above the alarm limit in between;
  below disk_stop_gb (2)   -> no new lanes start (runner.stop_lanes_now reads .runs/disk.json) and the runner logs why.
Also the worktree cleanup: right after a merge the runner removes its wt-* and local branch (clean, merged PR, no open PR);
a daily sweep removes wt-* of merged/closed PRs older than a day. Never one with uncommitted work or an open PR. Logged.
#5229: the same tick rotates the runner logs (rotate_logs): above log_rotate_mb (10) the lines older than 72 h go to <name>.<time>.gz (nothing deleted)."""
import gzip, json, os, re, shutil, subprocess, time
from pathlib import Path
import atomic_io as AW

HERE = Path(__file__).parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")   # no runner import: the runner imports this file
STATE = "disk.json"
STOPS = "disk_stops.jsonl"
DAY = 86400
ROTATE = ("runner.log", "watchdog.log", "gh_stale.log", "gh_miss.log", "file-timing.jsonl")
ROTATE_KEEP = 3 * DAY       # the live tail: the longest readers look back 48 h
_STAMP = re.compile(rb"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d|\d{9,}(?=[ .])")   # runner/watchdog lines | gh_*.log epoch lines
CLEAN_CMD = "python3 tools/runner/diskwatch.py --sweep   (removes wt-* of merged/closed PRs now; then empty the pip/npm caches by hand)"

def _lim(cfg):
    return (float(cfg.get("disk_warn_gb", 10)), float(cfg.get("disk_alarm_gb", 5)), float(cfg.get("disk_stop_gb", 2)))

def level(free_gb, cfg):
    """Pure: 'ok' | 'warn' | 'alarm' | 'stop' (a limit itself counts as the better side)."""
    warn, alarm, stop = _lim(cfg)
    if free_gb < stop: return "stop"
    if free_gb < alarm: return "alarm"
    if free_gb < warn: return "warn"
    return "ok"

def stop_text(free_gb, cfg):
    return f"disk free {free_gb:.1f} GB (below {_lim(cfg)[2]:g} GB): no new LOCAL work is started until it recovers (cloud dispatch goes on)"

def free_gb_now(path=None):
    p = path or os.environ.get("DISKWATCH_PATH") or str(HERE)
    return shutil.disk_usage(p).free / 1024 ** 3

WALK_BUDGET_S = 15      # #4587: walking every worktree took over 120 s on a busy PC (disk_tick was abandoned)

def _size(p, deadline, clock):
    """-> (bytes, whole): the walk stops at `deadline`, then the bytes are a lower bound."""
    if p.is_file(): return p.stat().st_size, True
    n = 0
    for root, _, files in os.walk(p):
        if clock() > deadline: return n, False
        for f in files:
            try: n += os.lstat(os.path.join(root, f)).st_size
            except OSError: pass
    return n, True

def top_consumers(dirs, n=3, budget_s=WALK_BUDGET_S, clock=time.monotonic):
    """Biggest entries under dirs, as 'name 3.0 GB' ('name over 3.0 GB' when the time budget cut its walk). The pagefile is never listed (not ours to clean)."""
    rows, deadline = [], clock() + budget_s
    for d in dirs:
        try: entries = list(Path(d).iterdir())
        except OSError: continue
        for e in entries:
            if "pagefile" in e.name.lower() or e.name.lower() in ("swapfile.sys", "hiberfil.sys"): continue
            sz, whole = _size(e, deadline, clock); rows.append((sz, e.name, whole))
    rows.sort(reverse=True)
    return [f"{name} {'' if whole else 'over '}" + (f"{sz / 1024 ** 3:.1f} GB" if sz >= 1024 ** 3 // 10 else f"{sz / 1024 ** 2:.0f} MB") for sz, name, whole in rows[:n]]

def _load(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _cut(lines, since):
    """Pure: the bytes before the first line stamped at/after `since` (a line without a stamp stays with the one above it)."""
    text = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(since)).encode(); n = 0
    for line in lines:
        timing = re.match(rb'^\{"at": (\d+(?:\.\d+)?),', line)
        if timing and float(timing[1]) >= since: break
        m = _STAMP.match(line)
        if m and (m[0] >= text if b"-" in m[0] else int(m[0]) >= since): break
        n += len(line)
    return n

def rotate_log(p, limit, now=None):
    """One log above `limit` bytes: its old part to a new .gz, the last ROTATE_KEEP stays live. -> the archive, or None (nothing to do, or a
    writer appended meanwhile: next tick). Raises OSError when the file is in use; the log is then as it was."""
    now = now or time.time()
    if not p.exists() or p.stat().st_size <= limit: return None
    data = p.read_bytes(); cut = _cut(data.splitlines(keepends=True), now - ROTATE_KEEP)
    if cut < limit / 4: return None             # almost all of it is recent: no archive on every tick
    stem = p.name + "." + time.strftime("%Y%m%d-%H%M%S", time.localtime(now)); gz, i = p.with_name(stem + ".gz"), 1
    while gz.exists(): gz, i = p.with_name(f"{stem}-{i}.gz"), i + 1
    tmp = p.with_name(p.name + ".tmp"); done = False
    try:
        gz.write_bytes(gzip.compress(data[:cut])); tmp.write_bytes(data[cut:])
        if p.stat().st_size != len(data): return None
        AW.replace(tmp, p); done = True
        return gz
    finally:
        for f in (tmp,) if done else (tmp, gz):         # our own half-made copies only; the log itself is untouched
            try: f.unlink()
            except OSError: pass

def rotate_logs(runs, cfg, log):
    limit = float(cfg.get("log_rotate_mb", 10)) * 1024 ** 2
    for name in ROTATE:
        try:
            gz = rotate_log(Path(runs) / name, limit)
            if gz: log(f"log rotated: {name} -> {gz.name}")
        except Exception as e:                  # never stops the tick
            log(f"log rotation of {name} failed, left as it was: {e}")

def tick(free_gb=None, cfg=None, path=None, notify=None, log=None, consumers=None, cmd=CLEAN_CMD, rotate=True):
    """One check. -> {level, free_gb, stop_lanes}. Writes .runs/disk.json. The owner alarm goes once per drop below the alarm limit."""
    cfg = cfg or {}; path = Path(path or RUNS / STATE); log = log or (lambda m: None)
    free = free_gb_now() if free_gb is None else free_gb
    lv = level(free, cfg); st = _load(path); prev = st.get("level", "ok")
    low = lv in ("alarm", "stop"); was_low = prev in ("alarm", "stop")
    if lv == "warn" and prev != "warn":
        log(f"disk free {free:.1f} GB (below {_lim(cfg)[0]:g} GB): warning")
    if low and not was_low:
        top = (consumers or (lambda: top_consumers(_consumer_dirs())))()
        text = (f"Disk free {free:.1f} GB: the factory stops soon. Top consumers: " + ("; ".join(top) or "unknown")
                + f". Cleanup: {cmd}")
        (notify or _notify)(text); log("disk alarm sent to the owner: " + text[:200])
    if lv == "stop" and prev != "stop":
        log(stop_text(free, cfg))
        try:        # #3038: explicit evidence of each disk stop (one line per stop), read by the SOS
            with open(path.parent / STOPS, "a", encoding="utf-8") as f: f.write(json.dumps({"at": time.time(), "free_gb": round(free, 2), "stop_gb": _lim(cfg)[2]}) + "\n")
        except OSError: pass
    out = {"level": lv, "free_gb": round(free, 2), "stop_lanes": lv == "stop", "at": time.time()}
    try: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(out), encoding="utf-8")
    except OSError: pass
    if rotate: rotate_logs(path.parent, cfg, log)
    return out

def stop_lanes_now(path=None, max_age=1800):
    """True when the last tick said stop (a stale file, watchdog off for 30 min, never blocks)."""
    p = Path(path or RUNS / STATE)
    if p.is_dir(): p = p / STATE            # #3038: callers pass the .runs folder; the state file is disk.json in it
    d = _load(p)
    return bool(d.get("stop_lanes")) and time.time() - d.get("at", 0) < max_age

def stop_evidence(runs=None, max_age=1800):
    """#3038: the SOS blocker text while a disk stop holds (local work only), else None."""
    runs = Path(runs or RUNS); d = _load(runs / STATE)
    if not (d.get("stop_lanes") and time.time() - d.get("at", 0) < max_age): return None
    return (f"disk stop: free space {d.get('free_gb')} GB is below the stop limit; no new LOCAL work starts (cloud dispatch goes on). "
            f"Free space (python3 tools/runner/diskwatch.py --sweep); evidence in .runs/{STOPS}")

def _notify(text):
    import owner_push
    try:
        if owner_push.console_notice(text): return
    except Exception: pass
    try: owner_push.phone_push(text)
    except Exception: pass

def _consumer_dirs():
    try:
        import runner as R
        return [Path(R.CFG["worktree_prefix"]).parent, Path(R.ROOT)]
    except Exception: return [HERE.parent.parent]

# ---------- worktree cleanup ----------
def removable_after_merge(row, prs):
    """Pure: a clean worktree whose branch has PRs that are ALL merged/closed (at least one). Never dirty, never an open PR."""
    if row.get("dirty"): return False
    mine = [p for p in prs if p.get("headRefName") == row.get("branch")]
    return bool(mine) and not any(p.get("state") == "OPEN" for p in mine)

def sweep_candidates(rows, prs, now):
    """Pure: wt-* rows removable_after_merge and untouched for a day."""
    return [w for w in rows if now - w.get("mtime", now) >= DAY and removable_after_merge(w, prs)]

def wt_rows(git):
    """git(args, cwd=None) -> (rc, out). The wt-* worktrees of this repo: path, branch, dirty, mtime."""
    rc, out = git(["worktree", "list", "--porcelain"])
    rows, cur = [], {}
    for line in (out or "").splitlines() + [""]:
        if not line.strip():
            if cur.get("path") and Path(cur["path"]).name.startswith("wt-") and cur.get("branch"):
                p = Path(cur["path"])
                rc2, st = git(["status", "--porcelain"], cwd=str(p))
                try: mt = p.stat().st_mtime
                except OSError: mt = time.time()
                rows.append({"path": str(p), "branch": cur["branch"], "dirty": bool(rc2 or st.strip()), "mtime": mt})
            cur = {}
        elif line.startswith("worktree "): cur["path"] = line[9:]
        elif line.startswith("branch "): cur["branch"] = line[7:].replace("refs/heads/", "")
    return rows

def sweep(git, prs, remove, log, now=None):
    """Remove the swept worktrees + their local branch. remove(path) removes a worktree. -> list of paths."""
    now = now or time.time(); gone = []
    for w in sweep_candidates(wt_rows(git), prs, now):
        remove(w["path"]); git(["branch", "-D", w["branch"]]); gone.append(w["path"])
    if gone: log(f"disk sweep: removed {len(gone)} worktree(s) of merged/closed PRs: " + " ".join(Path(g).name for g in gone))
    return gone

def remove_merged(n, wt, git, prs, remove, log):
    """Right after the merge of lane/<n>: remove its worktree and local branch when removable_after_merge. -> True when removed."""
    row = {"branch": f"lane/{n}", "dirty": False}
    p = Path(wt)
    if p.exists():
        rc, st = git(["status", "--porcelain"], cwd=str(p)); row["dirty"] = bool(rc or st.strip())
    if not removable_after_merge(row, prs):
        log(f"#{n}: worktree kept (open PR or uncommitted work)"); return False
    remove(wt); git(["branch", "-D", row["branch"]]); log(f"#{n}: worktree and local branch removed after merge")
    return True

if __name__ == "__main__":
    import sys
    import runner as R
    if sys.argv[1:] == ["--sweep"]:
        rc, out = R.gh("pr", "list", "--state", "all", "--limit", "500", "--json", "headRefName,state")
        if rc: print("gh failed"); sys.exit(1)
        git = lambda a, cwd=None: R.run(["git", *a], cwd=cwd or R.ROOT)
        print(sweep(git, json.loads(out), R.remove_worktree, print))
    elif sys.argv[1:] in ([], ["--check"]):
        print(tick(cfg=R.CFG, path=RUNS / "disk_check.json", notify=print, log=print, rotate=False))
    else: sys.exit(2)

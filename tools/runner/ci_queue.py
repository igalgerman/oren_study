"""#5915: while the repo's queued workflow runs are over `ci_queue_limit` (config.toml, 0 = off) the runner starts no new task and merges no main into a PR
(each such start or merge only queues one more run and the queue holds back PR tests). Said once per pause (orchestrator, at most once per TELL_S) and logged.
#6427: urgent tasks (runner_tests_hold.ci_urgent) go on.
The count is read once per TTL_S and kept in .runs/ci_queue.json; a failed read keeps a count for STALE_S, after that nothing is held."""
import json, os, time

TTL_S, STALE_S, TELL_S = 300, 1800, 3600

def github(R):
    """-> read(): the number of queued workflow runs of the runner's repo, None when unreadable."""
    def read():
        try:
            rc, out = R.run(["gh", "api", f"repos/{R.REPO}/actions/runs?status=queued&per_page=1", "--jq", ".total_count"])[:2]
            return int(out.strip()) if rc == 0 else None
        except Exception: return None
    return read

def why(R, now=None, read=None):
    """-> '' (go on) or the sentence that says why new starts and main-into-PR merges are paused."""
    limit = int(R.CFG.get("ci_queue_limit", 30))
    if limit <= 0: return ""
    if read is None:
        if os.environ.get("OREN_TEST") == "1": return ""      # a test without its own read asks GitHub nothing
        read = github(R)
    now = time.time() if now is None else now
    f = R.RUNS / "ci_queue.json"
    try: st = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    if not isinstance(st, dict): st = {}
    if now - st.get("at", 0) >= TTL_S:
        st["at"] = now
        n = read()
        if n is not None: st.update(count=n, count_at=now)
    n = st.get("count") if now - st.get("count_at", 0) <= STALE_S else None
    over, was = n is not None and n > limit, st.get("paused", False)
    text = f"CI queue: {n} queued runs (limit {limit}): no new start and no main into a PR until it is shorter (urgent tasks go on)"
    if over and not was:
        R.log_line(text)
        if not R.DRY and now - st.get("told_at", 0) >= TELL_S:
            R.tell_orchestrator(text); st["told_at"] = now
    elif was and not over:
        R.log_line(f"CI queue: no longer over the limit of {limit} ({'count not readable' if n is None else f'{n} queued'}): new starts and main merges resume")
    st["paused"] = over
    try: R.RUNS.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return text if over else ""

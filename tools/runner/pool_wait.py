"""#2468 Runner pool watch: job wait p90 over `pool_wait_p90_min` (5) minutes for `pool_wait_for_min` (30) minutes -> ONE alarm (Slack dot, no owner mention + orchestrator).
Why: since main runs are never cancelled (#2343) the 20-job pool filled up and jobs waited 16-27 min; nothing said so. Zero model tokens.
Wait of a job = started_at - created_at; a job that has not started yet waits `now - created_at` (so a stuck queue shows at once, not after it drains).
Samples = jobs of the newest tests.yml runs created in the last `sample_min` minutes. State (.runs/pool_wait.json): `since` (first breach of the current streak),
`alarmed` (this streak already alarmed), `checked` (read gate). A green sample clears the streak; an unreadable read changes nothing."""
import json, os, time, calendar
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
MIN_GAP_S = 300
SAMPLE_MIN = 20

def _ts(s):
    try: return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError): return None

def waits(jobs, now, sample_min=SAMPLE_MIN):
    """Pure. jobs = REST job rows (created_at, started_at) -> list of waits in seconds of the jobs created in the last sample_min minutes."""
    out = []
    for j in jobs or []:
        c = _ts(j.get("created_at"))
        if c is None or now - c > sample_min * 60: continue
        s = _ts(j.get("started_at"))
        out.append(max(0, (s if s is not None else now) - c))
    return out

def p90(xs):
    """Pure. Nearest-rank 90th percentile; None for no samples."""
    if not xs: return None
    xs = sorted(xs); return xs[max(0, -(-9 * len(xs) // 10) - 1)]

def decide(st, now, jobs, limit_min=5, for_min=30, sample_min=SAMPLE_MIN):
    """Pure. st = saved state, jobs = job rows or None (unreadable). -> (kind, new state). kind: 'unreadable' | 'nodata' | 'ok' | 'breach' (streak running) | 'alarm' (streak reached for_min, first time) | 'again'."""
    st = dict(st or {})
    if jobs is None: return "unreadable", st
    w = waits(jobs, now, sample_min)
    v = p90(w)
    if v is None: return "nodata", st
    if v <= limit_min * 60:
        st.pop("since", None); st.pop("alarmed", None); st.pop("p90", None); return "ok", st
    st.setdefault("since", now)
    if now - st["since"] < for_min * 60: return "breach", st
    if st.get("alarmed"): return "again", st
    st["alarmed"] = now; st["p90"] = v; return "alarm", st

def text(p90_s, limit_min, for_min):
    return (f"Runner pool is full: job wait p90 is {round(p90_s / 60)} min (limit {limit_min}) for {for_min}+ min, so tests and deploy are late (#2468). "
            "Check queued runs: gh run list --workflow tests.yml --status queued")

def tick(now, read, post, tell, state_file, limit_min=5, for_min=30, log=print):
    """One check. read() -> job rows; post(text) -> Slack dot channel; tell(text) -> orchestrator. -> the decide() kind."""
    try: jobs = read()
    except Exception as e: log(f"pool_wait: read failed {e!r}"); return "unreadable"
    try: st = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    k, st2 = decide(st, now, jobs, limit_min, for_min)
    if k == "alarm":
        t = text(st2["p90"], limit_min, for_min)
        for f in (post, tell):
            try: f(t)
            except Exception as e: log(f"pool_wait: send failed {e!r}")
        log("pool_wait: alarm")
    if k != "unreadable":
        try: Path(state_file).parent.mkdir(parents=True, exist_ok=True); Path(state_file).write_text(json.dumps(st2), encoding="utf-8")
        except OSError: pass
    return k

def default_read(R, limit=12):
    """Jobs of the newest tests.yml runs (any event), queued and running ones included."""
    def gh(path):
        rc, out = R.run(["gh", "api", path])
        if rc: raise OSError(path)
        return json.loads(out)
    runs = gh(f"repos/{R.REPO}/actions/workflows/tests.yml/runs?per_page={limit}").get("workflow_runs") or []
    jobs = []
    for r in runs:
        c = _ts(r.get("created_at"))
        if c is None or time.time() - c > 3 * 3600: continue       # an old run cannot hold a recent job
        jobs += gh(f"repos/{R.REPO}/actions/runs/{r['id']}/jobs?per_page=100").get("jobs") or []
    return jobs

def run(R, log, tell, now=None, state_file=None, read=None, post=None):
    """Watchdog entry: one read per MIN_GAP_S (gate time in the state file's sibling, so decide() state stays pure)."""
    if read is None and os.environ.get("OREN_TEST") == "1": return None
    now = now or time.time(); state_file = Path(state_file or RUNS / "pool_wait.json"); gate = state_file.with_suffix(".gate")
    try: last = float(gate.read_text(encoding="utf-8"))
    except (OSError, ValueError): last = 0
    if now - last < MIN_GAP_S: return None
    try: gate.parent.mkdir(parents=True, exist_ok=True); gate.write_text(str(now), encoding="utf-8")
    except OSError: pass
    if post is None:
        import dot_digest; post = lambda t: dot_digest.slack_post(R.run, t)
    return tick(now, read or (lambda: default_read(R)), post, tell, state_file,
                float(R.CFG.get("pool_wait_p90_min", 5)), float(R.CFG.get("pool_wait_for_min", 30)), log)

"""#2328 Main has no FINISHED `tests` run for `main_idle_min` minutes -> ONE alarm per head sha: the orchestrator (never Slack, #5270).
Why: deploy.yml needs a finished push run on main; a queued run that GitHub cancels (concurrency) leaves main with no run, silently. Zero model tokens.
Before an alarm the runs are asked once more by head_sha (#5302: the branch list once came back without a finished run).
Finished = a `tests` push run on the head sha with status completed and conclusion success/failure/timed_out (a cancelled or skipped run does not count).
An unreadable read changes nothing. State (.runs/main_idle.json) keeps the sha already alarmed, so a watchdog reload never repeats it."""
import json, os, sys, time, calendar
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
MIN_GAP_S = 300
FINISHED = ("success", "failure", "timed_out")

def _ts(s):
    try: return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError): return None

def decide(now, head, runs, idle_min):
    """Pure. head = {"sha", "date"} of main's head commit (ISO, UTC) or None; runs = workflow runs of tests.yml on main (REST rows) or None.
    -> 'unreadable' | 'young' (head under idle_min old) | 'ok' (a finished run on the head sha) | 'idle'."""
    if not head or runs is None: return "unreadable"
    t = _ts(head.get("date"))
    if t is None: return "unreadable"
    if now - t < idle_min * 60: return "young"
    if any(r.get("head_sha") == head["sha"] and r.get("status") == "completed" and r.get("conclusion") in FINISHED for r in runs): return "ok"
    return "idle"

def text(head, idle_min):
    return f"Main has no finished tests run for {idle_min}+ min (head {head['sha'][:7]}): the run was cancelled, lost or never started, so deploy waits (#2328). Re-run tests on main."

def tick(now, read, tell, state_file, idle_min=40, log=print, again=None):
    """One check. read() -> (head, runs); again(sha) -> that sha's runs, asked only before an alarm; tell(text) -> orchestrator. -> the decide() kind, or 'alarmed' / 'again' (idle, already alarmed for this sha)."""
    try: head, runs = read()
    except Exception as e: log(f"main_idle: read failed {e!r}"); return "unreadable"
    k = decide(now, head, runs, idle_min)
    if k != "idle": return k
    try: st = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    if st.get("sha") == head["sha"]: return "again"
    if again:
        try: k = decide(now, head, again(head["sha"]), idle_min)
        except Exception as e: log(f"main_idle: read failed {e!r}"); return "unreadable"
        if k != "idle": return k
    t = text(head, idle_min)
    try: tell(t)
    except Exception as e: log(f"main_idle: send failed {e!r}")
    try: Path(state_file).parent.mkdir(parents=True, exist_ok=True); Path(state_file).write_text(json.dumps({"sha": head["sha"], "at": now}), encoding="utf-8")
    except OSError: pass
    log(f"main_idle: alarm for {head['sha'][:7]}")
    return "alarmed"

def _gh(R, path):
    rc, out = R.run(["gh", "api", path])
    if rc: raise OSError(path)
    return json.loads(out)

def sha_runs(R, sha):
    return _gh(R, f"repos/{R.REPO}/actions/workflows/tests.yml/runs?head_sha={sha}&event=push&per_page=30").get("workflow_runs") or []

def default_read(R):
    gh = lambda path: _gh(R, path)
    c = gh(f"repos/{R.REPO}/commits/{R.CFG.get('branch', 'main')}")
    w = gh(f"repos/{R.REPO}/actions/workflows/tests.yml/runs?branch={R.CFG.get('branch', 'main')}&event=push&per_page=30")
    return {"sha": c["sha"], "date": ((c.get("commit") or {}).get("committer") or {}).get("date")}, w.get("workflow_runs") or []

def run(R, log, tell, now=None, state_file=None, read=None):
    """Watchdog entry: one read per MIN_GAP_S (gate time in the state file)."""
    if read is None and os.environ.get("OREN_TEST") == "1": return None
    now = now or time.time(); state_file = state_file or RUNS / "main_idle.json"
    try: last = float(json.loads(Path(state_file).read_text(encoding="utf-8")).get("checked") or 0)
    except (OSError, ValueError): last = 0
    if now - last < MIN_GAP_S: return None
    again = None
    if read is None: read, again = (lambda: default_read(R)), (lambda sha: sha_runs(R, sha))
    r = tick(now, read, tell, state_file, float(R.CFG.get("main_idle_min", 40)), log, again)
    try: st = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    st["checked"] = now
    try: Path(state_file).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return r

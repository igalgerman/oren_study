#!/usr/bin/env python3
"""#5283 The local queue of writes: file.py (issue, pr, comment), msg.py send and the journal notes save a job here and return "queued <id>"; the watchdog (fast pass) posts the jobs in order.
- Jobs are queued only while the watchdog drains them (.runs/jobq.beat fresh); else (cloud session, watchdog down) the caller posts itself, as before. `--wait` always does.
- A job is marked `running` before its post: found so again (restart in the middle) it is never posted again. A job that fails twice stays in the queue. Both raise ONE alarm with the id.
- State: .runs/jobq/<time>-<id>.json (the job, with its text: local only, deleted once posted), .runs/jobq/filed.json (titles filed here, newer than the GitHub cache), .runs/jobq/done.log.
  python3 tools/runner/jobq.py list | retry <id> | drop <id>"""
import calendar, json, os, secrets, subprocess, sys, threading, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import atomic_io as AW
import msg as M

ALIVE_S = 120      # the fast pass writes the beat every 20 s
RETRY_S = 60       # after the first failure
BUDGET_S = 60      # one drain pass; the next kick goes on
FILED_S = 3600
_lock = globals().get("_lock") or threading.Lock()      # one drain at a time; kept across a watchdog reload (its thread guard is not)

class Unknown(Exception):
    """The post may or may not have happened: never tried again by itself."""

class Later(Exception):
    """Nothing was sent (herdr is skipped for this tick): the job stays queued, no failure counted."""

def _root(runs=None): return M._runs(runs)
def _dir(runs=None): return _root(runs) / "jobq"
def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True); AW.write_text(path, json.dumps(data, ensure_ascii=False))
def _read(path, default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def beat(runs=None, now=None):
    p = _root(runs) / "jobq.beat"; p.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(p, str(int(time.time() if now is None else now)))

def alive(runs=None, now=None):
    """True when the watchdog drains the queue now. A test without its own run folder never queues into the real one."""
    if runs is None and os.environ.get("OREN_TEST") == "1" and not os.environ.get("RUNNER_RUNS"): return False
    try: at = int((_root(runs) / "jobq.beat").read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    return (time.time() if now is None else now) - at <= ALIVE_S

def enqueue(kind, payload, runs=None, jid=None, now=None):
    jid = jid or "j" + secrets.token_hex(3)
    _write(_dir(runs) / f"{time.time_ns():020d}-{jid}.json",
           {"id": jid, "kind": kind, "payload": payload, "at": time.time() if now is None else now, "state": "queued", "fails": 0, "alarmed": False})
    return jid

def jobs(runs=None):
    """[(path, job)] oldest first."""
    out = [(p, _read(p, None)) for p in sorted(_dir(runs).glob("[0-9]*.json"))]
    return [(p, j) for p, j in out if isinstance(j, dict) and j.get("id")]

def known_issues(repo, since, runs=None):
    """Issues the GitHub list may not show yet: still in the queue, or filed here after `since`."""
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    out = [{"number": j["id"], "title": j["payload"]["title"], "state": "OPEN", "created_at": iso(j["at"]), "body": "", "labels": []}
           for _, j in jobs(runs) if j.get("kind") == "gh" and j["payload"].get("repo") == repo and j["payload"].get("title") and not j["payload"].get("pr") and not j["payload"].get("rolling_list")]
    return out + [{"number": e["number"], "title": e["title"], "state": "OPEN", "created_at": iso(e["at"]), "body": e.get("body", ""), "labels": []}
                  for e in _read(_dir(runs) / "filed.json", []) if e.get("repo") == repo and e.get("at", 0) >= since]

def record_filed(repo, number, title, body="", runs=None, now=None):
    if runs is None and os.environ.get("OREN_TEST") == "1" and not os.environ.get("RUNNER_RUNS"): return
    now = time.time() if now is None else now
    try:
        p = _dir(runs) / "filed.json"
        _write(p, [e for e in _read(p, []) if now - e.get("at", 0) < FILED_S] + [{"repo": repo, "number": number, "title": title, "body": body, "at": now}])
    except OSError: pass

def _posted_already(job, F):
    """A second try of an issue or a comment: did the first one reach GitHub? An unreadable list raises (nothing is posted)."""
    p, since = job["payload"], job["at"] - 60
    c = p.get("comment")
    if not c and not (p.get("title") and not p.get("pr")): return False
    url = f"repos/{p['repo']}/issues/{int(c['n'])}/comments?per_page=100&since={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(since))}" if c else f"repos/{p['repo']}/issues?state=all&per_page=100"
    r = F.gh(["api", url], capture_output=True, text=True, timeout=F.QUEUED_POST_S)
    if r.returncode: raise RuntimeError("list unreadable")
    got = json.loads(r.stdout or "")
    if c: return any((i.get("body") or "").strip() == F.scrub.scrub_all(c["body"]).strip() for i in got)
    want = F.scrub.scrub_all(p["title"]).strip()
    return any(i.get("title", "").strip() == want and calendar.timegm(time.strptime(i["created_at"], "%Y-%m-%dT%H:%M:%SZ")) >= since for i in got if "pull_request" not in i)

def _open_pr(p, F):
    """#5309: the open PR of the job's branch (gh may report an error after creating it), or None. An unreadable list raises (nothing is posted)."""
    head = next((a[5:] for a in p["args"] if a.startswith("head=")), "")
    if not head: return None
    if ":" not in head: head = f"{p['repo'].split('/')[0]}:{head}"
    r = F.gh(["api", f"repos/{p['repo']}/pulls?state=open&head={head}"], capture_output=True, text=True, timeout=F.QUEUED_POST_S)
    if r.returncode: raise RuntimeError("list unreadable")
    return next(iter(json.loads(r.stdout or "")), None)

def _rolling_list(job, F):
    """Append once, or let the caller file the saved non-ready issue."""
    import intake_cap

    p = job["payload"]
    repo, item = p["repo"], p["rolling_list"]
    creator, line = item["creator"], item["line"]
    marker = f"<!-- file-job:{job['id']} -->"

    attempted_write = False

    def run(args, **kw):
        nonlocal attempted_write
        attempted_write |= args[:3] == ["api", "-X", "POST"]
        return F.gh(args, timeout=F.QUEUED_POST_S, **kw)

    ref = intake_cap.find_list_line(repo, run, creator, marker) if job["fails"] else None
    timed_out = False
    if not ref:
        try:
            ref = intake_cap.gh_append_line(repo, run)(creator, f"{line}\n\n{marker}")
        except subprocess.TimeoutExpired:
            timed_out = attempted_write
        except (OSError, ValueError, RuntimeError):
            ref = None
    if not ref and attempted_write:
        # A failed response may follow a successful write. Verify that before falling back.
        # If verification fails, the queue keeps the job for retry.
        ref = intake_cap.find_list_line(repo, run, creator, marker)
    if timed_out and not ref:
        raise RuntimeError("rolling-list write timed out; check the marker on retry")
    if ref and item["cap_reason"]:
        intake_cap.log_list(ref, creator, p["title"], p["body"], line, item["cap_reason"])
    return ref


def post(job, runs=None, hc=None):
    """Post one job -> (ok, short reason). Raises Unknown when it may have been posted."""
    p = job["payload"]
    if job["kind"] == "msg":
        r = M.send(p["from"], p["to"], p["kind"], p["text"], re=p.get("re"), runs=runs, hc=hc, mid=job["id"], now=job["at"], origin=p.get("origin"))
        if r.get("not_sent"): raise Later()
        if r["rc"] == 124: raise Unknown("the send timed out: it may have arrived")
        return r["rc"] == 0, f"hc rc {r['rc']}"
    if job["kind"] == "note":
        import journal_events as E
        return bool(E.note(_root(runs), p["source"], "note", detail={"note": p["text"]}, ts=job["at"])), "journal refused it"
    import file as F
    body, got = p.get("body"), None
    if job["fails"]:
        if p.get("pr"): got = _open_pr(p, F)      # found = posted: only its labels are left
        elif _posted_already(job, F): return True, "already posted"
    if p.get("rolling_list"):
        ref = _rolling_list(job, F)
        if ref: return True, ref
    if got is None:
        try: r = F.gh(p["args"], capture_output=True, text=True, timeout=F.QUEUED_POST_S)
        except subprocess.TimeoutExpired: raise Unknown(f"gh was cut after {F.QUEUED_POST_S} s: it may have been posted")
        if r.returncode: return False, f"gh exit {r.returncode}"
        try: got = json.loads(r.stdout)
        except (ValueError, TypeError): got = {}
    n = got.get("number") if isinstance(got, dict) else None
    if p.get("pr") and p.get("labels"):
        if n is None: raise Unknown("the PR was created but its number is unreadable: labels not added")
        enqueue("gh", {"args": F.label_args(p["repo"], n, p["labels"]), "repo": p["repo"]}, runs=runs)
    elif not p.get("pr") and p.get("title") and n is not None: record_filed(p["repo"], n, p["title"], body or "", runs=runs)
    return True, (got.get("html_url") if isinstance(got, dict) else "") or ""

def drain(run_job, alarm, runs=None, now=None):
    """One pass, oldest first -> the ids posted. run_job(job) -> (ok, reason); alarm(job) -> True when delivered. A first failure ends the pass (order).
    While another pass runs: nothing is done."""
    if not _lock.acquire(blocking=False): return []
    try: return _drain(run_job, alarm, runs, now)
    finally: _lock.release()

def _drain(run_job, alarm, runs, now):
    done, t0 = [], time.monotonic()
    seen = set()
    while time.monotonic() - t0 < BUDGET_S:
        nxt = next(((p, j) for p, j in jobs(runs) if p not in seen), None)      # read again each time: a post may add a follow-up job
        if not nxt: break
        path, job = nxt; seen.add(path)
        t = time.time() if now is None else now
        if job["state"] == "running": job.update(state="stuck", why="the post was interrupted: it may already be posted")
        if job["state"] != "stuck":
            if t < job.get("retry_at", 0): break
            job["state"] = "running"; _write(path, job)
            try: ok, why = run_job(job)
            except Later: job["state"] = "queued"; _write(path, job); break
            except Unknown as e: ok, why, job["fails"] = False, str(e), 1
            except Exception as e: ok, why = False, type(e).__name__
            if ok:
                try:
                    with open(_dir(runs) / "done.log", "a", encoding="utf-8") as f: f.write(f"{int(t)} {job['id']} {why}\n")
                except OSError: pass
                path.unlink(); done.append(job["id"]); continue
            job["fails"] += 1; job["why"] = why
            job["state"] = "stuck" if job["fails"] >= 2 else "queued"
            if job["state"] == "queued": job["retry_at"] = t + RETRY_S; _write(path, job); break
        if not job.get("alarmed"):
            try: job["alarmed"] = bool(alarm(job))
            except Exception: pass
        _write(path, job)
    return done

def alarm_text(job):
    return (f"WATCHDOG (#5283): queued job {job['id']} ({job['kind']}) was not posted and stays in the queue: {job.get('why', '')}. "
            f"Check, then: python3 tools/runner/jobq.py retry {job['id']} (or drop {job['id']}).")

def retry(jid, runs=None):
    for p, j in jobs(runs):
        if j["id"] == jid:
            j.update(state="queued", fails=1, alarmed=False, retry_at=0); _write(p, j); return True      # fails=1: an issue or comment is looked up first
    return False

def drop(jid, runs=None):
    for p, j in jobs(runs):
        if j["id"] == jid: p.unlink(); return True
    return False

def main(argv):
    if argv == ["list"]:
        for _, j in jobs(): print(f"{j['id']} {j['kind']} {j['state']} fails={j['fails']} {j.get('why', '')}")
        import link
        for l in link.lines(): print(l)      # #5322: stored for another machine
        return 0
    if len(argv) == 2 and argv[0] in ("retry", "drop"):
        ok = (retry if argv[0] == "retry" else drop)(argv[1])
        print("ok" if ok else "no such job"); return 0 if ok else 1
    print("usage: jobq.py list | retry <id> | drop <id>", file=sys.stderr); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

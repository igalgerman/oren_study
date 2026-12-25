#!/usr/bin/env python3
"""#5715 the machine the factory moved away from (the PC) keeps its own code and tools current, without the watchdog. beatcheck.py (every
5 min) calls run(): the code is fast-forwarded at most once an hour (first one cheap question to GitHub; only when main moved
runner.sync_main fetches: local changes are never overwritten) and
tool_update.py runs once a day. Each is one short child process: hidden, below-normal priority, never two at once, a hard time limit that
ends its child processes too. No model, no runner pass, nothing stays running. Alarms go to the orchestrator (msg.py carries them across).
Log with run time and CPU seconds: .runs/away_care.log. Usage: away_care.py measure (run both now, print time, CPU and processes left)."""
import json, os, signal, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atomic_io
sys.path.insert(0, str(HERE.parent))
import utf8run

EVERY = {"code": 3600, "tools": 86400}
LIMITS = {"code": 180, "tools": 1800}          # seconds, hard
NET_FAILS = 3                                  # an offline PC is normal: alarm only when this many checks in a row cannot reach GitHub
LOCK, STATE, LOG, MARK = "away-care", "away_care.json", "away_care.log", "CARE "

def spawn_flags(os_name=None):
    """Windows: no console window + BELOW_NORMAL_PRIORITY_CLASS (git, npm and the tools inherit it). Linux: own process group, nice 10."""
    if (os_name or os.name) == "nt": return {"creationflags": 0x08000000 | 0x00004000}
    return {"creationflags": 0, "start_new_session": True, "preexec_fn": lambda: os.nice(10)}

class Job:
    """Windows job object: ends every process of the child, also orphans, and counts their CPU time."""
    def __init__(self, proc):
        import ctypes
        from ctypes import wintypes as W
        self.c, self.k = ctypes, ctypes.WinDLL("kernel32", use_last_error=True)
        class Acct(ctypes.Structure):
            _fields_ = [(n, ctypes.c_longlong) for n in ("user", "kernel", "period_user", "period_kernel")] + [(n, W.DWORD) for n in ("faults", "total", "active", "ended")]
        self.Acct = Acct
        self.k.CreateJobObjectW.restype, self.k.CreateJobObjectW.argtypes = W.HANDLE, [ctypes.c_void_p, W.LPCWSTR]
        self.k.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
        self.k.QueryInformationJobObject.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.c_void_p]
        self.k.TerminateJobObject.argtypes = [W.HANDLE, W.UINT]
        self.k.CloseHandle.argtypes = [W.HANDLE]
        self.h = self.k.CreateJobObjectW(None, None)
        self.ok = bool(self.h and self.k.AssignProcessToJobObject(self.h, int(proc._handle)))
    def end(self):
        """-> (CPU seconds, processes that were still running) and everything in the job is ended."""
        a = self.Acct(); read = self.ok and self.k.QueryInformationJobObject(self.h, 1, self.c.byref(a), self.c.sizeof(a), None)
        if self.ok: self.k.TerminateJobObject(self.h, 1)
        if self.h: self.k.CloseHandle(self.h)
        return ((a.user + a.kernel) / 1e7, a.active) if read else (None, None)

def _group(pgid):
    """Linux: the live processes of the group."""
    n = 0
    for p in Path("/proc").glob("[0-9]*/stat"):
        try: f = p.read_text().rsplit(") ", 1)[1].split()
        except (OSError, IndexError): continue
        n += f[2] == str(pgid) and f[0] != "Z"
    return n

def run_job(argv, limit):
    """One child to its end or the limit; then nothing of it is left. -> {rc (124 = limit), out (the CARE line's JSON), s, cpu, left}."""
    win = os.name == "nt"
    if not win: import resource
    used = lambda: 0 if win else sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2])
    env = {**os.environ, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",     # no git housekeeping left behind
           "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false"}
    t, cpu0 = time.monotonic(), used()
    with tempfile.TemporaryFile() as out:          # a file, not a pipe: a grandchild holding it open cannot stall the wait
        flags = spawn_flags()
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL, env=env, creationflags=flags.pop("creationflags"), **flags)
        job = Job(p) if win else None
        try: rc = p.wait(timeout=limit)
        except subprocess.TimeoutExpired: rc = 124
        if win:
            if rc == 124 and not job.ok: subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=30, creationflags=0x08000000)
            cpu, left = job.end()
        else:
            left = _group(p.pid)
            try: os.killpg(p.pid, signal.SIGKILL)
            except OSError: pass
        p.wait(timeout=30)
        if not win: cpu = used() - cpu0
        out.seek(0); text = out.read().decode("utf-8", "replace")
    got = None
    for line in text.splitlines():
        if line.startswith(MARK):
            try: got = json.loads(line[len(MARK):])
            except ValueError: pass
    return {"rc": rc, "out": got, "s": time.monotonic() - t, "cpu": cpu, "left": left}

def unchanged(checkout, remote, branch):
    """True = the checkout is on `branch` at the very commit GitHub has: nothing to do. Under 5 CPU seconds is the owner's limit, and importing
    runner.py plus a fetch of every branch cost 7: this asks for the one branch only. Anything else, also no answer: False (the full check decides)."""
    try:
        git = lambda *a: utf8run.run(["git", "-C", str(checkout), *a], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        here = git("rev-parse", "HEAD", "--abbrev-ref", "HEAD")
        there = git("ls-remote", remote, f"refs/heads/{branch}")
    except (OSError, subprocess.TimeoutExpired): return False
    return here.returncode == there.returncode == 0 and here.stdout.split() == [*there.stdout.split()[:1], branch]

def code_job(R, checkout=None):
    info = {}; msg = R.sync_main(info=info, checkout=checkout)
    if info.get("act") == "net": info["why"] = msg
    return info

def tools_job():
    import tool_update as T
    alarms = []
    T.tick(time.time(), T.Sys(), lambda rule, subject, text: alarms.append([rule, subject, text]), lambda m: print(m, file=sys.stderr), force=True,
           idle_check=False)          # a PC that was off for days is normal; a check that does not finish has its own alarm
    return {"alarms": alarms}

def _problem(st, kind, r):
    """-> the alarm text this result asks for, or None. One per episode: cleared by the next good run."""
    out = r.get("out") if r.get("rc") == 0 else None
    if kind == "tools":
        if out is not None: st.pop("tools_alarm", None); return None
        why = f"the daily tool check did not finish (rc {r.get('rc')})"
    else:
        act = (out or {}).get("act")
        st["net_fails"] = st.get("net_fails", 0) + 1 if act == "net" else 0
        if act in ("none", "pull"): st.pop("code_alarm", None); return None
        if act == "net" and st["net_fails"] < NET_FAILS: return None
        why = ("its code cannot be updated: " + ((out or {}).get("why") or f"the check did not finish (rc {r.get('rc')})")
               + (f"; {out['behind']} commits behind main" if (out or {}).get("behind") else "")
               + (f"; local changes: {', '.join(out['dirty'][:5])}" if (out or {}).get("dirty") else ""))
    if st.get(f"{kind}_alarm"): return None
    st[f"{kind}_alarm"] = True
    return f"PC CARE (#5715): on the PC {why}. Nothing was overwritten. The orchestrator checks it. No owner step."

def load_state(path):
    """{code_at, tools_at, net_fails, code_alarm, tools_alarm, queue}; {} when missing or torn."""
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(runs, now, job, send, log, force=False):
    """job(kind) -> run_job's answer; send(alarm) -> rc (not 0: kept and sent at a later run). An alarm is a text, or the tool job's [rule, subject, text]."""
    path = Path(runs) / STATE
    st = load_state(path)
    save = lambda: atomic_io.write_text(path, json.dumps(st), retries=3)
    for kind, every in EVERY.items():
        if not force and now - st.get(f"{kind}_at", 0) < every: continue
        st[f"{kind}_at"] = now; save()          # before the run: one that hangs or dies is not repeated every 5 minutes
        r = job(kind)
        line = (f"{kind}: rc {r.get('rc')}, {r.get('s') or 0:.1f} s, {'?' if r.get('cpu') is None else format(r['cpu'], '.1f')} CPU s, "
                f"{r.get('left')} left running (ended); {json.dumps(r.get('out'))[:300]}")
        log(line)
        with open(Path(runs) / LOG, "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
        said = _problem(st, kind, r)
        st.setdefault("queue", []).extend([*((r.get("out") or {}).get("alarms", [])), *([said] if said else [])])
        save()
    st["queue"] = [t for t in st.get("queue", []) if send(t) != 0][-20:]
    save()

def child(R):
    """The real job of tick(). The code check gets the checkout, remote and branch from here, so its process need not import runner.py."""
    more = {"code": [str(R.MAIN_CHECKOUT), R.REMOTE, R.BRANCH]}
    return lambda kind: run_job([sys.executable, str(Path(__file__).resolve()), kind, *more.get(kind, [])], LIMITS[kind])

def deliver(alarm, msg_send):
    """One queued alarm to the orchestrator. A tool alarm keeps its rule (#3374: the removed-rules list and the per-rule counts). -> rc."""
    say = lambda t: msg_send("watchdog", "orchestrator", "ALARM", t)["rc"]
    if isinstance(alarm, str): return say(alarm)
    import alerts
    rule, subject, text = alarm
    rc = []
    def tell(t):
        rc.append(say(t)); return rc[-1]
    # the orchestrator is on the other machine: no local state to read, no local inspector or push fallback, no 3 h digest (nothing here sends it)
    out = alerts.raise_alarm(rule, subject, text, tell=tell, orch_state="live", health={}, digest_h=0, inspector=lambda t: 1, push=lambda t, s=False: None)
    if out == "deferred": return 1          # the orchestrator is being refreshed: keep it
    if rc and rc[-1] != 0:                  # not delivered: forget the raise, or the next try is held back as a repeat
        st = alerts.load(); st.get("items", {}).pop(f"{rule}|{subject}", None); alerts._save(st)
    return rc[-1] if rc else 0              # not told = a removed rule or a repeat: nothing left to send

def locked(R, job, send, log=lambda m: None):
    try:
        with R.FileLock(LOCK): tick(R.RUNS, time.time(), job, send, log)
    except R.Blocked: pass          # another copy is at it

def sender():
    import msg
    return lambda alarm: deliver(alarm, msg.send)

def run(R):
    locked(R, child(R), sender())

def main(argv):
    if argv[:1] == ["code"]:
        if len(argv) == 4 and unchanged(*argv[1:]): print(MARK + json.dumps({"act": "none", "behind": 0})); return 0
        import runner as R
        print(MARK + json.dumps(code_job(R))); return 0
    if argv[:1] == ["tools"]:
        print(MARK + json.dumps(tools_job())); return 0
    if argv[:1] == ["measure"]:
        import runner as R
        try:
            with R.FileLock(LOCK): tick(R.RUNS, time.time(), child(R), sender(), print, force=True)      # the same path as a timed run: no alarm is lost
        except R.Blocked: print("a check is running right now: try again in a minute"); return 1
        return 0
    print("usage: away_care.py measure | code | tools"); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))

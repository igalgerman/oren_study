"""#5318: processes by their id, one copy for the runner, the watchdog and the lane poller: is it running, stop it, when did it start, list them.
Windows asks tasklist / taskkill / PowerShell (os.kill there ENDS a process, also with signal 0, #2982); Linux reads /proc and sends SIGTERM.
Nothing is ever stopped by name. No import of the runner: the poller and the load watch use this file alone."""
import faulthandler, os, signal, subprocess, sys, time
from pathlib import Path

PROC = Path("/proc")

def _win(cmd, timeout=20):
    """One hidden Windows command -> the finished process, or None when it cannot run or hangs."""
    try: return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=0x08000000)      # no console window
    except (OSError, subprocess.SubprocessError): return None

def _pid(pid):
    """A usable process id, else 0. 0 and negative ids mean a whole process group to os.kill: never passed on."""
    try: return max(0, int(pid))
    except (TypeError, ValueError): return 0

def _stat(pid):
    """Linux: the fields of /proc/<pid>/stat after the name (state, ppid, group, session, ...), with the name first; None = no such process."""
    try: head, _, rest = (PROC / str(pid) / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")
    except OSError: return None
    return [head.partition("(")[2], *rest.split()] if rest else None

def alive(pid):
    """Is a process with this id running. An ended child that nobody waited for (a Linux zombie) is not."""
    pid = _pid(pid)
    if not pid: return False
    if os.name == "nt":
        p = _win(["tasklist", "/FI", f"PID eq {pid}", "/NH"])
        return bool(p) and f" {pid} " in p.stdout
    try: os.kill(pid, 0)
    except PermissionError: pass      # another user's process: it runs
    except (OSError, OverflowError, SystemError): return False
    st = _stat(pid)
    return not (st and st[1] in ("Z", "X"))

def stop(pid, tree=False):
    """End this process; tree = its children too (Linux: not the ones started in their own session, they were detached on purpose).
    Never our own process or the system's first. -> True when it was told to stop."""
    pid = _pid(pid)
    if pid <= 1 or pid == os.getpid(): return False
    if os.name == "nt":
        p = _win(["taskkill", "/F", *(["/T"] if tree else []), "/PID", str(pid)], 30)
        return bool(p) and p.returncode == 0
    kids = _children(pid) if tree else []      # read before the stop: an orphan gets another parent
    ok = False
    for x in [pid, *kids]:
        try: os.kill(x, signal.SIGTERM)
        except OSError: continue
        ok = ok or x == pid
    return ok

def _children(pid):
    rows = table(); found = {pid: next((r["session"] for r in rows if r["pid"] == pid), None)}
    while new := {r["pid"]: r["session"] for r in rows if r["pid"] not in found and r["ppid"] in found and r["session"] == found[r["ppid"]]}: found.update(new)
    return [x for x in found if x not in (pid, os.getpid())]

def table():
    """Linux: [{pid, ppid, session, name, rss, cmd, start (seconds since boot)}] of every process; [] where there is no /proc."""
    try: pids = [int(d) for d in os.listdir(PROC) if d.isdigit()]
    except OSError: return []
    return [r for r in map(row, pids) if r]

def row(pid):
    """Linux: one row of table(), None when the process is gone."""
    st = _stat(pid)
    if not st or len(st) < 23: return None
    try: argv = (PROC / str(pid) / "cmdline").read_bytes().decode("utf-8", "replace").rstrip("\0").split("\0")
    except OSError: argv = [""]
    full = argv[0].rsplit("/", 1)[-1]      # the system keeps 15 letters of a name; the command line has all of it
    return {"pid": pid, "ppid": int(st[2]), "session": int(st[4]), "name": full if len(st[0]) >= 15 and full.startswith(st[0]) else st[0],
            "rss": int(st[22]) * os.sysconf("SC_PAGE_SIZE"), "cmd": " ".join(argv), "start": int(st[20]) / os.sysconf("SC_CLK_TCK")}

def started(pid):
    """The epoch this process started, None when unknown."""
    pid = _pid(pid)
    if not pid: return None
    if os.name == "nt":
        p = _win(["powershell", "-NoProfile", "-Command", f"[DateTimeOffset]::new((Get-Process -Id {pid}).StartTime).ToUnixTimeSeconds()"])
        try: return float(p.stdout.strip()) if p and p.returncode == 0 else None
        except ValueError: return None
    r = row(pid)
    try: return time.time() - float((PROC / "uptime").read_text().split()[0]) + r["start"] if r else None
    except (OSError, ValueError, IndexError): return None

def rss_mb(pid=None):
    """#5847: resident memory of a process (ours) in MB; None where there is no /proc."""
    r = row(pid or os.getpid())
    return r["rss"] / 1024 ** 2 if r else None

def peak_mb(pid=None):
    """#6017: the most resident memory a process (ours) ever held, in MB; None where there is no /proc. (Not getrusage: that starts at the peak of the parent.)"""
    try: text = (PROC / str(pid or os.getpid()) / "status").read_text(encoding="utf-8", errors="replace")
    except OSError: return None
    kb = next((l.split()[1] for l in text.splitlines() if l.startswith("VmHWM:")), None)
    return int(kb) / 1024 if kb else None

def limit_arenas(n=2, libc=None):
    """#5847: at most n malloc arenas (glibc M_ARENA_MAX, the same limit as MALLOC_ARENA_MAX=n, set from inside: every way of starting the
    process gets it). Call before the threads start. -> True when glibc took it."""
    if libc is None:
        if not sys.platform.startswith("linux"): return False
        try: import ctypes; libc = ctypes.CDLL(None)
        except OSError: return False
    try: return libc.mallopt(-8, n) == 1      # -8 = M_ARENA_MAX
    except AttributeError: return False

_STACKS = globals().get("_STACKS") or [None]      # the open file, kept over a module reload (faulthandler writes to its descriptor)

def dump_stacks_on_signal(runs):
    """#5847: `kill -USR1 <pid>` writes every thread's stack to <runs>/stacks-<pid>.log and the process goes on. -> the file; None where there is no SIGUSR1."""
    if not hasattr(signal, "SIGUSR1"): return None
    path = Path(runs) / f"stacks-{os.getpid()}.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _STACKS[0] = open(path, "a", encoding="utf-8")
    except OSError: return None
    faulthandler.register(signal.SIGUSR1, file=_STACKS[0], all_threads=True)
    return path

def long_running(runs):
    """#5847: what the watchdog and the lanes poller do once at their start."""
    limit_arenas(); dump_stacks_on_signal(runs)

def load(wait=1.0):
    """Linux: {cpu %, ram_total, ram_avail in bytes} from /proc, None when it cannot be read."""
    def ticks():
        v = [int(x) for x in (PROC / "stat").read_text().split("\n", 1)[0].split()[1:9]]
        return sum(v), v[3] + v[4]      # all, idle + waiting for the disk
    try:
        a = ticks(); time.sleep(wait); b = ticks()
        mem = {k: int(v.split()[0]) * 1024 for k, _, v in (l.partition(":") for l in (PROC / "meminfo").read_text().splitlines()) if k in ("MemTotal", "MemAvailable")}
        total = b[0] - a[0]
        return {"cpu": max(0.0, min(100.0, 100 * (1 - (b[1] - a[1]) / total))) if total > 0 else 0.0, "ram_total": mem["MemTotal"], "ram_avail": mem["MemAvailable"]}
    except (OSError, ValueError, IndexError, KeyError): return None

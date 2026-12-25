"""PC load watch (#293, quiet since #1144): every EVERY_S (2 min), from the watchdog tick: CPU %, free RAM %, and how many
chrome-headless-shell / node / claude / python / gh / conhost processes run (psutil when installed, else ONE powershell call with
Get-CimInstance Win32_Process, no console window; on Linux /proc, #5318).
.runs/pc.json {text 'PC: CPU x% · RAM y% free', busy, causes, alarm, ram_since, at, counts} is the ONE quiet line of the panel and the dashboard.
busy (CPU > 85% for 4 min, free RAM < 15%, chrome-headless-shell > 5, claude > live control sessions + 1, #688; a claude started by another claude is never counted, #567): the runner starts no
new LOCAL work and a cloud start that failed with no output sets no cloud pause (pc_not_cloud). Nothing is said about it.
alarm (red): free RAM < 15% for more than 30 min AND local work failed in that time and in the last 30 min (local_failure,
.runs/pc_fail.json). Then, at most once per 60 min: one watchdog.log line with the top 3 processes by RAM and their owner, and one
console notice. No PC load message is ever typed into a session. It never kills anything (owner rule)."""
import json, os, re, subprocess, time
from pathlib import Path

HERE = Path(__file__).parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")   # same as runner.RUNS (no runner import: the runner imports this file)
EVERY_S, CPU_MAX, CPU_FOR_S, RAM_MIN, CHROME_MAX, CLAUDE_EXTRA = 120, 85, 240, 15, 5, 1
ALARM_EVERY_S = 3600      # the alarm at most once per 60 min
RAM_LOW_S = 1800          # #1144: RAM low for more than this AND local work failing = the alarm
FRESH_S = 600             # pc.json older than this (watchdog not running) counts as not busy
STAMP_RE = re.compile(r"-\d{4}-\d{4}$")   # #3554: same as recover.STAMP_RE (a variable: no backslash inside an f-string before Python 3.12)
PC_FAIL_RE = re.compile(r"MemoryError|not enough memory|paging file|WinError (?:8|1450|1455)\b|TimeoutExpired", re.I)
WATCH = ("chrome-headless-shell", "node", "claude", "python", "gh", "conhost")
CONTROL = ("orchestrator", "inbox", "inspector", "executor")   # #688: recover.CONTROL + the executor (EXECUTOR.md): expected Claude sessions

def kind(name):
    """'Python3.12.exe' -> 'python'; a name we do not count -> None."""
    n = re.sub(r"\.exe$", "", (name or "").lower())
    if n.startswith("python"): return "python"
    return n if n in WATCH else None

def _helper(p, by):
    """#567: a claude process with a claude ancestor is a helper/child of that session, not a session of its own."""
    pid, seen = p.get("ppid"), {p.get("pid")}
    while pid and pid not in seen:
        seen.add(pid)
        q = by.get(pid)
        if not q: return False
        if kind(q.get("name")) == "claude": return True
        pid = q.get("ppid")
    return False

def counts(procs):
    c, by = dict.fromkeys(WATCH, 0), {p.get("pid"): p for p in procs}
    for p in procs:
        k = kind(p.get("name"))
        if k == "claude" and _helper(p, by): continue
        if k: c[k] += 1
    return c

def term_pids(ts):
    """hc ls terminals -> {pid: 'name (address)'} for the ones that report a pid."""
    out = {}
    for t in ts or []:
        pid = t.get("pid") or t.get("pane_pid") or t.get("shell_pid")
        if pid: out[int(pid)] = f"{t.get('name') or '?'} ({t.get('address') or '?'})"
    return out

def owner(pid, procs, terms):
    """Walk parent pids up: the first herdr terminal wins; else the nearest Claude session (its --remote-control name or pid); else 'unknown'."""
    by = {p["pid"]: p for p in procs}
    seen, claude = set(), None
    while pid and pid not in seen:
        seen.add(pid)
        if pid in terms: return terms[pid]
        p = by.get(pid)
        if not p: break
        if claude is None and kind(p.get("name")) == "claude":
            m = re.search(r"--remote-control\s+(?:oren-)?(\S+)", p.get("cmd") or "")
            claude = f"claude session {STAMP_RE.sub('', m[1])}" if m else f"claude session pid {pid}"
        pid = p.get("ppid")
    return claude or "unknown"

def control_count(ts):
    """#688: live terminals that are a control session, matched like recover.control_role (name, label name=, --remote-control, tab)."""
    import recover
    return sum(t.get("state") == "live" and recover.control_role(t, CONTROL) is not None for t in ts or [])

def top3(procs, terms):
    """#1095: only a claude process gets a role ('claude session executor'); every other process is named by its own name
    (a parent-pid walk labelled MsMpEng.exe as a claude session). A claude process inside a herdr terminal still names that terminal."""
    big = sorted(procs, key=lambda p: -(p.get("rss") or 0))[:3]
    out = []
    for p in big:
        gb = f"{p.get('name')} {(p.get('rss') or 0) / 1024 ** 3:.1f} GB"
        if kind(p.get("name")) != "claude": out.append(gb); continue
        out.append(f"{gb} ({owner(p['pid'], [q for q in procs if q is p or kind(q.get('name')) != 'claude' or q.get('pid') == p['pid']], terms)})")
    return out

def causes(sample, st, now, control, c=None):
    """Pure but for st['cpu_since'] (first time CPU was seen > CPU_MAX). -> [(cause, text)]."""
    out, c = [], c or counts(sample.get("procs") or [])
    cpu, free = float(sample.get("cpu") or 0), float(100 if sample.get("ram_free") is None else sample["ram_free"])
    if cpu > CPU_MAX:
        since = st.setdefault("cpu_since", now)
        if now - since >= CPU_FOR_S: out.append(("cpu", f"CPU {cpu:.0f}% for {int((now - since) / 60)} min"))
    else: st.pop("cpu_since", None)
    if free < RAM_MIN: out.append(("ram", f"RAM {free:.0f}% free"))
    if c["chrome-headless-shell"] > CHROME_MAX: out.append(("chrome", f"{c['chrome-headless-shell']} chrome-headless-shell (max {CHROME_MAX})"))
    if c["claude"] > control + CLAUDE_EXTRA: out.append(("claude", f"{c['claude']} claude processes ({control} control sessions + {CLAUDE_EXTRA} allowed)"))
    return out

def line(sample):
    return f"PC: CPU {float(sample.get('cpu') or 0):.0f}% · RAM {float(sample.get('ram_free') or 0):.0f}% free"

def load(runs=None):
    try: return json.loads((Path(runs or RUNS) / "pc.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def busy(runs=None, now=None):
    """The runner's check: the watchdog's last sample (fresh) had an overload cause."""
    d = load(runs)
    return bool(d.get("busy")) and (now or time.time()) - float(d.get("at", 0)) < FRESH_S

def codex_block(runs=None, now=None, ram_min=None):
    """#5346: why a LOCAL Codex run may not start now ('' = it may), from the watchdog's fresh sample. The free-RAM floor is Codex's own
    (config [codex_limits] ram_min_pct, owner 22 Dec: 10); CPU and chrome counts refuse as for all local work, each one named.
    #5399 (owner 23 Dec): the claude process count does not refuse Codex (one Codex task at a time still holds)."""
    d, ram_min = load(runs), RAM_MIN if ram_min is None else ram_min
    if (now or time.time()) - float(d.get("at", 0)) >= FRESH_S: return ""
    why, free = d.get("why") or {}, d.get("ram_free")
    out = [why.get(k) or f"{k} busy" for k in d.get("causes") or [] if k not in ("ram", "claude")]
    if free is not None and float(free) < ram_min: out.insert(0, f"RAM {float(free):.0f}% free (floor {ram_min:g}%)")
    return "; ".join(out)

def pc_not_cloud(error, is_busy):
    """#293 (14:52): a cloud start that failed with NO output while the PC is overloaded was the PC, not the cloud: no cloud pause."""
    return bool(is_busy) and (error or "").strip().lower() in ("", "no output", "?")

def is_pc_failure(error):
    """#1144: True when an error means local work failed on this PC (memory, a local process timed out or gave no output)."""
    e = (error or "").strip()
    return e.lower() in ("", "no output", "?") or bool(PC_FAIL_RE.search(e))

def _read(path):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def local_failure(error, runs=None, now=None):
    """#1144: remember the last local failure (the second half of the alarm). Other errors are ignored."""
    if not is_pc_failure(error): return
    runs = Path(runs or RUNS)
    try:
        runs.mkdir(parents=True, exist_ok=True)
        (runs / "pc_fail.json").write_text(json.dumps({"at": now or time.time(), "what": (error or "no output")[:200]}), encoding="utf-8")
    except OSError: pass

PS = ("$o=Get-CimInstance Win32_OperatingSystem;$c=(Get-CimInstance Win32_Processor|Measure-Object LoadPercentage -Average).Average;"
      "$p=Get-CimInstance Win32_Process|Select-Object ProcessId,ParentProcessId,Name,WorkingSetSize,CommandLine;"
      "@{cpu=$c;free=$o.FreePhysicalMemory;total=$o.TotalVisibleMemorySize;procs=@($p)}|ConvertTo-Json -Depth 3 -Compress")

def _cut(cmd): return (cmd if isinstance(cmd, str) else " ".join(cmd or []))[:300]

def collect():
    """One sample {cpu, ram_free, procs [{pid, ppid, name, rss, cmd}]} or None (nothing to read it with)."""
    try:
        import psutil
        vm, procs = psutil.virtual_memory(), []
        for p in psutil.process_iter(["pid", "ppid", "name", "memory_info", "cmdline"]):
            i = p.info
            procs.append({"pid": i["pid"], "ppid": i.get("ppid"), "name": i.get("name") or "",
                          "rss": getattr(i.get("memory_info"), "rss", 0) or 0, "cmd": _cut(i.get("cmdline"))})
        return {"cpu": psutil.cpu_percent(interval=1), "ram_free": 100 * vm.available / vm.total, "ram_total": vm.total, "ram_avail": vm.available, "procs": procs}
    except ImportError: pass
    except Exception: return None
    if os.name != "nt":      # #5318: Linux: /proc, no command started
        import procs
        m = procs.load()
        if not m: return None
        rows = [{"pid": r["pid"], "ppid": r["ppid"], "name": r["name"], "rss": r["rss"], "cmd": _cut(r["cmd"])} for r in procs.table()]
        return {**m, "ram_free": 100 * m["ram_avail"] / m["ram_total"], "procs": rows}
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=15, creationflags=0x08000000)   # no window
        d = json.loads(p.stdout)
        procs = [{"pid": x.get("ProcessId"), "ppid": x.get("ParentProcessId"), "name": x.get("Name") or "",
                  "rss": x.get("WorkingSetSize") or 0, "cmd": _cut(x.get("CommandLine") or "")} for x in d.get("procs") or []]
        return {"cpu": float(d.get("cpu") or 0), "ram_free": 100 * float(d["free"]) / float(d["total"]),
                "ram_total": float(d["total"]) * 1024, "ram_avail": float(d["free"]) * 1024, "procs": procs}   # Win32_OperatingSystem is in KB
    except Exception: return None

MEM_KEEP, MEM_NAMES, MEM_MAX_BYTES = 720, 40, 400_000   # #2762: rows kept (~1 day at 2 min), names per row, file size cap

def mem_row(s, now):
    """#2762: total/free RAM + MB per process NAME (names and MB only: never command lines, titles or paths). factory_mb = the names we watch."""
    mb, fac = {}, 0
    for p in s.get("procs") or []:
        n = re.sub(r"\.exe$", "", str(p.get("name") or "?").lower())[:40]
        m = (p.get("rss") or 0) / 1024 ** 2
        mb[n] = mb.get(n, 0) + m
        if kind(p.get("name")): fac += m
    top = sorted(mb.items(), key=lambda kv: -kv[1])
    by = {k: round(v) for k, v in top[:MEM_NAMES]}
    if len(top) > MEM_NAMES: by["(other)"] = round(sum(v for _, v in top[MEM_NAMES:]))
    return {"ts": now, "total_mb": round((s.get("ram_total") or 0) / 1024 ** 2), "free_mb": round((s.get("ram_avail") or 0) / 1024 ** 2),
            "factory_mb": round(fac), "by_name": by}

def record_mem(s, now, runs):
    """#2762: append one row to the LOCAL health store .runs/health/pc_mem.jsonl (never GitHub or Slack); capped by rows and bytes."""
    if not s.get("ram_total"): return
    f = Path(runs) / "health" / "pc_mem.jsonl"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        rows = (f.read_text(encoding="utf-8").splitlines() if f.exists() else [])[-(MEM_KEEP - 1):] + [json.dumps(mem_row(s, now))]
        while len(rows) > 1 and sum(len(r) + 1 for r in rows) > MEM_MAX_BYTES: rows.pop(0)
        f.write_text("\n".join(rows) + "\n", encoding="utf-8")
    except OSError: pass

_st = {"at": None}

LOAD_FOR_S, ABANDONED_MAX, MAX_RSS = 600, 5, {"watchdog": 800, "poller": 600}      # #5847

def overload(procs, st, now, load, cpus, abandoned, restarts, watchdog_pid, limits, terms=None):
    """#5847: the overload alarm's text, or None. load over 2x the processors for LOAD_FOR_S, the watchdog or a lanes poller over its memory limit,
    or more than ABANDONED_MAX abandoned watchdog steps in the last hour. Names and numbers only, never a command line."""
    limits, why = {**MAX_RSS, **limits}, []
    if load is not None and load > 2 * cpus:
        since = st.setdefault("load_since", now)
        if now - since >= LOAD_FOR_S: why.append(f"load {load:.1f} on {cpus} processors for {int((now - since) / 60)} min")
    else: st.pop("load_since", None)
    for p in procs:
        cmd = p.get("cmd") or ""
        kind_ = "watchdog" if p.get("pid") == watchdog_pid else "poller" if "runner.py" in cmd and "--lanes" in cmd else None
        mb = (p.get("rss") or 0) / 1024 ** 2
        if kind_ and mb > limits[kind_]: why.append(f"{kind_} pid {p.get('pid')} holds {mb:.0f} MB (limit {limits[kind_]} MB)")
    if abandoned > ABANDONED_MAX: why.append(f"{abandoned} abandoned steps in the last hour")
    if not why: return None
    return (f"WATCHDOG (#5847): the server is overloaded: {'; '.join(why)}. Top 3 processes: {'; '.join(top3(procs, terms or {}))}. "
            f"Watchdog memory restarts: {restarts} today. Nothing was killed. Who must act: the orchestrator.")

def tick(ts, log, notify, now=None, sample=None, runs=None, collect=collect, st=None, watch=None):
    """Every EVERY_S: sample and write pc.json; alarm (log line + console notice) only for a real failure.
    -> True when the alarm was raised now. Never kills anything, never talks to a session."""
    now, st, runs = now or time.time(), _st if st is None else st, Path(runs or RUNS)
    if st.get("at") is not None and now - st["at"] < EVERY_S: return False
    st["at"] = now
    s = sample if sample is not None else collect()
    if not s: return False
    cnt = counts(s.get("procs") or [])
    found = causes(s, st, now, control_count(ts), cnt)
    record_mem(s, now, runs)      # #2762: same tick, no extra read
    keys = [k for k, _ in found]
    old, since = load(runs), None
    if "ram" in keys:          # on disk, so a module reload keeps it; a gap in the samples starts the 30 min again
        since = (old.get("ram_since") if now - float(old.get("at", 0)) < FRESH_S else None) or now
    fail = _read(runs / "pc_fail.json")
    at = float(fail.get("at", 0))
    alarm = since is not None and now - since > RAM_LOW_S and at >= since and now - at <= RAM_LOW_S
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "pc.json").write_text(json.dumps({"text": line(s), "busy": bool(found), "causes": keys, "why": dict(found), "alarm": alarm, "ram_since": since,
                                              "at": now, "counts": cnt, "cpu": s.get("cpu"), "ram_free": s.get("ram_free")}), encoding="utf-8")   # #1222: cpu + ram_free are read by health I4
    if watch: watch(s, now)      # #5847: the watchdog's overload alarm reads the same sample
    if not alarm or now - float(_read(runs / "pc_alarm.json").get("at", -ALARM_EVERY_S)) < ALARM_EVERY_S: return False
    try: (runs / "pc_alarm.json").write_text(json.dumps({"at": now}), encoding="utf-8")
    except OSError: pass
    minutes = int((now - since) / 60)
    log(f"PC LOAD ALARM (watchdog #293): RAM low for {minutes} min and local work failed ({fail.get('what')}). {line(s)}. "
        f"Top RAM: {'; '.join(top3(s.get('procs') or [], term_pids(ts)))}. Nothing was killed.")
    notify(f"המחשב: הזיכרון (RAM) נמוך כבר {minutes} דקות ועבודה מקומית נכשלה (פנוי: {float(s.get('ram_free') or 0):.0f}%).")
    return True

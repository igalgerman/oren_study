"""#5665: the SERVER section of the factory board: is the server up, its services, and the owner's running tasks, each with a heartbeat.
snapshot() -> {"rows": [...], "tasks": [...]}; every entry has `at` (epoch s it was last seen alive, None = never), `max_s` (older = red) and `bad`.
An entry that is down keeps the `at` of the previous snapshot, so the view says how long ago it was last seen. Read only; only on a Linux server
(this_machine set and not "pc"). The view (board.js) computes the ages, so a board that stops being written turns red by itself."""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path

sys.path += [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "runner")]
import utf8run

WATCH_S, LANES_S, BEATCHECK_S, TERM_S, CLOUD_S, BACKUP_S = 300, 1800, 900, 300, 3600, 26 * 3600
WEEKLY_S = 8 * 86400     # the weekly play-data job: red only after a missed week
CMD_TIMEOUT_S = 5
WD_MEM_MAX = 800 * 1024 ** 2     # #5849: the watchdog's memory, over = red (the number of the #5847 plan)
WD_GAVEUP_MAX = 5                # steps given up in the last hour, more = red (#5847 plan)
LOG_TAIL = 1024 ** 2             # only the end of watchdog.log is read: far more than an hour
GAVEUP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) step \S+ abandoned after ")
SERVICES = (("ssh", "SSH"), ("cron", "cron"), ("tailscaled", "Tailscale"), ("systemd-timesyncd", "סנכרון שעון"))
ROLES = (("orchestrator", "מתזמר"), ("inbox", "תיבת משימות"), ("inspector", "מפקח"), ("executor", "מבצע"))
STATUS_HE = {"working": "עובד", "done": "ממתין", "idle": "ממתין", "blocked": "תקוע"}
TASK_HE = {"running": "רץ", "waiting": "מחכה לתשובה שלך"}
GB = 1024 ** 3

def enabled(runs):
    """Only a Linux factory machine that is not the PC. The settings are the ones next to the runs folder (a test folder has none)."""
    here = Path(runs).parent
    if not sys.platform.startswith("linux"): return False
    try:
        import localcfg
        if not (here / localcfg.CONFIG.name).is_file(): return False
        me = str(localcfg.load(here).get("this_machine") or "pc")
    except (ImportError, OSError, ValueError): return False
    return me != "pc"

def _run(argv):
    try: p = utf8run.run(argv, capture_output=True, timeout=CMD_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError): return 1, ""
    return p.returncode, p.stdout

class Probe:
    """What is read from the machine itself; the tests replace it."""
    run = staticmethod(_run)
    def uptime(self): return float(Path("/proc/uptime").read_text().split()[0])
    def load(self): return os.getloadavg()
    def cores(self): return os.cpu_count() or 1
    def mem(self):
        kb = {l.split(":")[0]: int(l.split()[1]) for l in Path("/proc/meminfo").read_text().splitlines() if len(l.split()) > 1}
        return kb["MemAvailable"] * 1024, kb["MemTotal"] * 1024
    def disk(self):
        u = shutil.disk_usage("/"); return u.free, u.total
    def rss(self, pid):
        for l in Path(f"/proc/{pid}/status").read_text().splitlines():
            if l.startswith("VmRSS:"): return int(l.split()[1]) * 1024
        raise OSError(f"no memory figure for {pid}")

def _json(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) else None

def _mtime(path):
    try: return Path(path).stat().st_mtime
    except OSError: return None

def _beat(path):
    try: return float(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError): return None

def _span(s):
    d, h, m = int(s // 86400), int(s % 86400 // 3600), int(s % 3600 // 60)
    return f"{d} ימים {h} שעות" if d else f"{h} שעות {m} דקות" if h else f"{m} דקות"

def _row(key, name, value, at, max_s=WATCH_S, bad=False):
    return {"key": key, "name": name, "value": value, "at": None if at is None else int(at), "max_s": max_s, "bad": bool(bad)}

def _host_rows(probe, now, seen):
    out = []
    def read(key, name, fn):
        try: value, bad = fn(); out.append(_row(key, name, value, now, bad=bad))
        except (OSError, ValueError, KeyError, IndexError): out.append(_row(key, name, "לא נקרא", seen.get(key), bad=True))
    def load():
        one, five, fifteen = probe.load(); n = probe.cores()
        return f"{one:.1f} · {five:.1f} · {fifteen:.1f} ({n} ליבות)", five > 1.5 * n
    def share(pair):
        free, total = pair
        return f"פנוי {round(100 * free / total)}% מתוך {total / GB:.0f} GB", free < total / 10
    read("up", "השרת", lambda: (f"פועל {_span(probe.uptime())}", False))
    read("load", "עומס", load)
    read("mem", "זיכרון", lambda: share(probe.mem()))
    read("disk", "דיסק", lambda: share(probe.disk()))
    return out

def _gaveup(log, now):
    with open(log, "rb") as f:
        f.seek(max(0, os.fstat(f.fileno()).st_size - LOG_TAIL))
        lines = f.read().decode("utf-8", "replace").splitlines()
    found = (GAVEUP.match(l) for l in lines)
    return sum(1 for m in found if m and now - time.mktime(time.strptime(m[1], "%Y-%m-%d %H:%M:%S")) <= 3600)

def _watchdog_rows(runs, now, probe, seen):
    """#5849: two files and one /proc entry, no command: the board step stays quick."""
    out = []
    def read(key, name, fn):
        try: value, bad = fn(); out.append(_row(key, name, value, now, bad=bad))
        except (OSError, ValueError, IndexError): out.append(_row(key, name, "לא נקרא", seen.get(key), bad=True))
    def mem():
        used = probe.rss(int((runs / "watchdog.lock").read_text(encoding="utf-8").split("\n")[0]))
        return f"{used / 1024 ** 2:.0f} MB", used > WD_MEM_MAX
    def gaveup():
        n = _gaveup(runs / "watchdog.log", now)
        return str(n), n > WD_GAVEUP_MAX
    read("wd-mem", "זיכרון כלב השמירה", mem)
    read("wd-gaveup", "צעדים שננטשו בשעה האחרונה", gaveup)
    return out

def _factory_rows(runs, now, windows, seen):
    out = []
    def beat(key, name, at, max_s):
        out.append(_row(key, name, "אין אות" if at is None else "פועם" if now - at <= max_s else "שקט", at if at is not None else seen.get(key), max_s, at is None))
    beat("watchdog", "כלב השמירה", _beat(runs / "watchdog.beat"), WATCH_S)
    passes = [t for t in (_mtime(runs / "pass.json"), _mtime(runs / "pass_start.json")) if t is not None]
    beat("lanes", "מריץ המסלולים", max(passes) if passes else None, LANES_S)
    beat("jobq", "תור הכתיבות", _beat(runs / "jobq.beat"), WATCH_S)
    # watchdog.windows() is [] when `hc ls` fails, and a server with no window at all is down too: empty is never green
    out.append(_row("hc", "מנהל החלונות", f"{len(windows)} חלונות" if windows else "לא עונה" if windows is None else "אין חלונות או לא עונה",
                    now if windows else seen.get("hc"), bad=not windows))
    live = {w.get("name"): w for w in windows or [] if isinstance(w, dict) and w.get("state") == "live"}
    for key, name in ROLES:
        w = live.get(key)
        out.append(_row(f"role-{key}", name, STATUS_HE.get(w.get("status"), "פתוח") if w else "אין חלון",
                        now if w else seen.get(f"role-{key}"), TERM_S, w is None))
    return out

def _unit_rows(runs, now, probe, seen):
    out = []
    timers = {}
    for scope in ([], ["--user"]):      # the play-data timers are system units (tools/move/data_user.py), the factory's are user units
        rc, text = probe.run(["systemctl", *scope, "list-timers", "--all", "--output=json", "--no-pager"])
        try: timers.update({t["unit"]: (t.get("last") or 0) / 1e6 for t in json.loads(text)})
        except (ValueError, KeyError, TypeError): pass
    last = timers.get("factory-beatcheck.timer") or None
    out.append(_row("beatcheck", "טיימר בדיקת הדופק", "לא נמצא" if last is None else "רץ" if now - last <= BEATCHECK_S else "לא רץ בזמן",
                    last or seen.get("beatcheck"), BEATCHECK_S, last is None))
    ok = probe.run(["systemctl", "--user", "is-enabled", "factory-recover.timer"])[1].strip() == "enabled"
    out.append(_row("recover", "טיימר התאוששות אחרי אתחול", "מופעל" if ok else "כבוי", now if ok else seen.get("recover"), bad=not ok))
    for unit, at in sorted(timers.items()):
        if unit.startswith("play-data"):
            out.append(_row(unit, f"טיימר {unit.removesuffix('.timer')}", "רץ" if at else "עוד לא רץ", at or None,
                            WEEKLY_S if unit == "play-data-weekly.timer" else BACKUP_S))
    for unit, name in SERVICES:
        ok = probe.run(["systemctl", "is-active", unit])[1].strip() == "active"
        out.append(_row(f"svc-{unit}", name, "פועל" if ok else "לא פועל", now if ok else seen.get(f"svc-{unit}"), bad=not ok))
    failed, read = [], True
    for scope in ([], ["--user"]):
        rc, text = probe.run(["systemctl", *scope, "--failed", "--output=json", "--no-pager"])
        try: failed += [str(u["unit"]) for u in json.loads(text)]
        except (ValueError, KeyError, TypeError): read = False
    out.append(_row("failed", "שירותים שנכשלו", ", ".join(failed)[:80] if failed else "אין" if read else "לא נקרא",
                    now if read else seen.get("failed"), bad=bool(failed) or not read))
    b = _json(runs / "backup_drive.json") or {}
    at, err = b.get("checked_at"), b.get("error")
    word = "לא מחובר" if not b.get("connected_at") else "שגיאה" if err else "תקין"
    out.append(_row("backup", "גיבוי", word, at if isinstance(at, (int, float)) else None, BACKUP_S, word != "תקין"))
    at, fails = _mtime(runs / "harden_watch.json"), (_json(runs / "harden_watch.json") or {}).get("fails")
    out.append(_row("logins", "שמירה על כניסות", "יומן הכניסות לא נקרא" if fails else "אין אות" if at is None else "פועלת",
                    at if at is not None else seen.get("logins"), WATCH_S, bool(fails) or at is None))
    return out

def _tasks(runs, now, windows, workers, seen):
    """The owner's running workers (owner_task.json rows). Local: the live herdr tab is the heartbeat; cloud: the newest file of its run folder."""
    from board import OVER_STATES, OWN_STATES     # here: board.py imports this module when it writes
    live = {w.get("name"): w for w in windows or [] if isinstance(w, dict) and w.get("state") == "live"}
    out = []
    for r in workers or []:
        n, state = r.get("issue"), r.get("state")
        if r.get("still_on") and state in OVER_STATES: state = "running"     # #5090: the same rule as "Working now"
        if not isinstance(n, int) or state not in OWN_STATES or r.get("reported_done"): continue
        where = "cloud" if r.get("where") == "cloud" else "local"
        if r.get("where") not in (None, "cloud", "local"):      # #5325: on another machine: its last look is the heartbeat, none while it does not answer
            at = None if r.get("unreachable") else r.get("at")
        elif where == "local":
            w = live.get(f"owner-task-{n}")
            at = now - (w.get("idle_s") or 0) if w else None
        else:
            times = [t for t in map(_mtime, (runs / str(n)).glob("*")) if t is not None]
            at = max(times) if times else None
        title = str(r.get("title") or "").removeprefix("Owner task:").strip()
        out.append({"n": n, "title": title[:80], "where": where, "value": TASK_HE[state], "at": int(at) if at is not None else seen.get(n),
                    "max_s": TERM_S if where == "local" else CLOUD_S, "bad": at is None})
    return out

def snapshot(runs, now=None, windows=None, prev=None, workers=None, probe=None):
    """prev = the "server" block of the previous board (or None): where the last-seen times of what is down come from."""
    runs, now, probe = Path(runs), time.time() if now is None else now, probe or Probe()
    prev = prev if isinstance(prev, dict) else {}
    seen = {r["key"]: r.get("at") for r in prev.get("rows") or [] if isinstance(r, dict) and "key" in r}
    seen_task = {r["n"]: r.get("at") for r in prev.get("tasks") or [] if isinstance(r, dict) and "n" in r}
    rows = _host_rows(probe, now, seen) + _watchdog_rows(runs, now, probe, seen) + _factory_rows(runs, now, windows, seen) + _unit_rows(runs, now, probe, seen)
    return {"rows": rows, "tasks": _tasks(runs, now, windows, workers, seen_task)}

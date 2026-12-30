#!/usr/bin/env python3
"""#5520: the factory server checks itself. The watchdog calls tick() (step server_tick); it does nothing on a machine that
harden.py did not harden (no /etc/factory-harden), so the PC stays as it is.
Every 15 min: disk, memory, failed services, pending security updates, a restart waiting over 48 h (#6504), the login watch, open
ports, backup age and the weekly security report (`harden.py --drift`, root's cron). Once a week: is a new system version offered
(`do-release-upgrade -c`, a look only; prepare it with upgrade_prep.py). ONE alarm per problem (rule SERVER-CHECK), again only after
it was gone.
`python3 tools/move/selfcheck.py --read` prints the three readings (updates, restart, new version) and changes nothing.
Safe fixes only, as the factory user: sweep old worktrees when the disk is low, restart a failed user service once. Security
updates install by themselves (unattended-upgrades). A check that cannot run changes nothing.
Test with fakes: tools/move/test_selfcheck.py"""
import argparse, hashlib, json, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "runner"))
import atomic_io

STATE = "selfcheck.json"
EVERY_S = 15 * 60
MARK = "etc/factory-harden"
WATCH_LATE_S = 15 * 60          # the login watch writes its state every minute
UPDATES_LATE_S = 48 * 3600      # unattended-upgrades runs daily
BACKUP_LATE_S = 48 * 3600       # the backup step itself alarms at 26 h; this is the net under it
DRIFT_LATE_S = 8 * 86400        # the re-check is weekly
RESTART_LATE_S = 48 * 3600
RELEASE_EVERY_S = 7 * 86400     # how often a new system version is looked for; after no clear answer: the next day
REBOOT = "var/run/reboot-required"
MEM_LOW_PCT = 10
CMD_S = 120
TAILNET, TAILSCALED = "tailscale0", "tailscaled.service"
TAILSCALE_UDP = "41641"
OUTGOING = re.compile(r'\("(?:cloudflared|tailscaled)",pid=')

def _run(argv, timeout=CMD_S):
    """-> (rc, output)."""
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout.decode("utf-8", "replace")

def _json(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _mtime(path):
    try: return Path(path).stat().st_mtime
    except OSError: return None

# every check: -> {subject: what is wrong} ({} = fine), or None = could not look. `st` is its memory between runs.
def disk(c, st):
    cfg = c["cfg"]; warn, low = float(cfg.get("disk_warn_gb", 10)), float(cfg.get("disk_alarm_gb", 5))
    free = c["free_gb"]()
    if free >= warn: st.pop("swept", None); return {}
    if not st.get("swept"):
        st["swept"] = True; c["run"]([sys.executable, str(HERE.parent / "runner" / "diskwatch.py"), "--sweep"]); free = c["free_gb"]()
    if free >= warn: return {}
    if free < low: return None      # diskwatch.py alarms this one; what was told stays told (one episode)
    return {"disk": f"only {free:.1f} GB free on the disk, after removing old worktrees"}

def memory(c, st):
    try: m = dict(l.split(":", 1) for l in (c["root"] / "proc/meminfo").read_text().splitlines())
    except (OSError, ValueError): return None
    pct = 100 * int(m["MemAvailable"].split()[0]) / int(m["MemTotal"].split()[0])
    st["low"] = st.get("low", 0) + 1 if pct < MEM_LOW_PCT else 0
    return {"memory": f"less than {MEM_LOW_PCT}% of the memory is free"} if st["low"] >= 2 else {}

def services(c, st):
    def failed(*scope):
        rc, out = c["run"](["systemctl", *scope, "--failed", "--plain", "--no-legend", "--no-pager"])
        return None if rc else [l.split()[0] for l in out.splitlines() if l.split()]
    system = failed()
    if system is None: return None
    user = failed("--user") or []                   # no user bus: the system services are still checked
    tried = [u for u in st.get("tried", []) if u in user]
    for unit in user:
        if unit not in tried: c["run"](["systemctl", "--user", "restart", unit]); tried.append(unit)
        else: system.append(unit)                   # the restart did not help
    st["tried"] = tried
    return {f"service-{u}": f"the service {u} has failed" for u in system}

def pending(run):
    """-> the packages with a security update that is not installed, or None = could not look."""
    rc, out = run(["apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade"])
    if rc: return None
    return [l.split()[1] for l in out.splitlines() if l.startswith("Inst ") and ("-security" in l.lower() or "Debian-Security" in l)]

def auto_updates(run):
    """-> True when apt's settings and its timer install updates by themselves, or None = could not look."""
    rc, out = run(["apt-config", "dump"])
    if rc: return None
    lines = out.splitlines()
    on = all(f'APT::Periodic::{k} "1";' in lines for k in ("Update-Package-Lists", "Unattended-Upgrade"))
    return on and run(["systemctl", "is-enabled", "apt-daily-upgrade.timer"])[1].strip() == "enabled"

def offered(run):
    """-> the new system version Ubuntu offers, "" = none, None = no clear answer. `-c` only looks: it never upgrades."""
    out = run(["env", "LC_ALL=C", "do-release-upgrade", "-c"])[1]
    m = re.search(r"^New release '([^']+)' available\.", out, re.M)
    if m: return m[1]
    return "" if re.search(r"^No new release found", out, re.M) else None

def restart(c, st):
    at = _mtime(c["root"] / REBOOT)
    if at is None: st.pop("since", None); return {}
    # the first time seen is kept: every further update writes the file again
    if c["now"] - st.setdefault("since", min(at, c["now"])) <= RESTART_LATE_S: return {}
    return {"restart": "a restart has waited over 48 hours: installed updates do not work until the server restarts"}

def release(c, st):
    if c["now"] >= st.get("next", 0):
        name = offered(c["run"])
        st["next"] = c["now"] + (86400 if name is None else RELEASE_EVERY_S)
        if name is not None: st["offered"] = name
    name = st.get("offered")
    if name is None: return None
    if not name: return {}
    return {f"release-{name.split()[0]}": f"the server offers a new system version, {name}. Nothing upgrades by itself; "
                                          "prepare with `python3 tools/move/upgrade_prep.py --check`"}

def updates(c, st):
    names = pending(c["run"])
    if names is None: return None
    if not names: st.pop("since", None); return {}
    if c["now"] - st.setdefault("since", c["now"]) < UPDATES_LATE_S: return {}
    return {"updates": f"{len(names)} security updates have waited over two days and did not install: {' '.join(names[:5])}"}

def logins(c, st):
    at = _mtime(c["runs"] / "harden_watch.json") or _mtime(c["root"] / MARK / "expected_logins") or 0
    found = {}      # the logins themselves are told by the watch (harden.py, #5605)
    if c["now"] - at > WATCH_LATE_S: found["login-watch"] = "the login watch is not running, so unexpected logins are not seen"
    return found

def _cloudflared_group(root, group):
    """Look up the process name when ss cannot see another user's socket owner."""
    if not group.startswith("/") or group == "/" or ".." in Path(group).parts:
        return False
    try:
        pids = (root / "sys/fs/cgroup" / group.lstrip("/") / "cgroup.procs").read_text().split()
    except OSError:
        return False
    for pid in pids:
        if not pid.isdecimal():
            continue
        try:
            if (root / "proc" / pid / "comm").read_text(errors="replace").strip() == "cloudflared":
                return True
        except OSError:
            continue  # the process may have exited
    return False

def ports(c, st):
    try: lines = (c["root"] / MARK / "open_ports").read_text(encoding="utf-8").splitlines()
    except OSError: lines = ["22"]
    known = [(int(w.split(":")[0]), int(w.split(":")[-1])) for l in lines if not l.startswith("#") for w in l.split()]
    bad, udp = {}, []
    try:
        low, high = map(int, (c["root"] / "proc/sys/net/ipv4/ip_local_port_range").read_text().split())
    except (OSError, ValueError):
        low, high = 1, 0
    tunnel_groups = {}
    rc, out = c["run"](["ip", "-o", "addr", "show", "dev", TAILNET])
    tailnet = set() if rc else {w[3].split("/")[0] for w in (l.split() for l in out.splitlines()) if len(w) > 3}
    for proto, flag in (("tcp", "-ltn"), ("udp", "-lun")):
        rc, out = c["run"](["ss", "-H", "-p", "--cgroup", flag])
        if rc: return None
        for line in out.splitlines():
            w = line.split()
            if len(w) < 4: continue
            host, port = w[3].rsplit(":", 1)
            addr, _, dev = host.replace("[", "").replace("]", "").partition("%")
            if dev == "lo" or addr.startswith("127.") or addr == "::1" or any(a <= int(port) <= b for a, b in known): continue
            # #6441: Tailscale's own sockets (its ports change on every restart). Another program there, or it on another address, is still told
            if addr in tailnet and any(x.startswith("cgroup:") and x.endswith("/" + TAILSCALED) for x in w[4:]): continue
            # #6441: UDP of the outgoing tunnel and of Tailscale: new port numbers on every restart. ss names only this user's programs, so the system tailscaled shows by its port
            if proto == "udp" and (port == TAILSCALE_UDP or any(OUTGOING.search(x) for x in w[4:])): continue
            key = f"port-{port}"
            if proto == "udp":
                if port in ("68", "546"): continue          # the DHCP client
                # #6670: infer hidden tunnel ownership only for ephemeral UDP sockets.
                if low <= int(port) <= high and not any(x.startswith("users:") for x in w[5:]):
                    group = next((x.removeprefix("cgroup:") for x in w[5:] if x.startswith("cgroup:")), "")
                    if group not in tunnel_groups:
                        tunnel_groups[group] = _cloudflared_group(c["root"], group)
                    if tunnel_groups[group]:
                        continue
                udp.append(port); key = f"port-udp-{port}"
                if port not in st.get("udp", []): continue   # a program's short-lived socket: told when it is there twice
            bad[key] = f"something listens on {proto} port {port} to the outside, which the hardening did not record"
    st["udp"] = udp
    return bad

def backup(c, st):
    b = _json(c["runs"] / "backup_drive.json")
    since = b.get("checked_at") or b.get("connected_at")
    if not since: return {"backup": "no backup of this server is set up (tools/backup/drive.py connect)"}
    if b.get("alarmed") or c["now"] - since <= BACKUP_LATE_S: return {}
    return {"backup": "the newest checked backup is over two days old"}

def drift(c, st):
    path = c["root"] / MARK / "drift"
    at = _mtime(path)
    if c["now"] - (at or _mtime(c["root"] / MARK / "expected_logins") or c["now"]) > DRIFT_LATE_S:
        return {"drift-late": "the weekly security re-check did not run"}
    if at is None: return {}
    bad = [l for l in path.read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith(("WOULD ", "FAILED", "NOTE unexpected"))]
    # one key per report line: a new finding is told while an older one still stands
    return {"drift-" + hashlib.sha256(l.encode()).hexdigest()[:10]: "the weekly security re-check found drift: " + l for l in bad}

CHECKS = (disk, memory, services, updates, restart, release, logins, ports, backup, drift)

def tick(alarm, run=_run, root="/", runs=None, now=None, cfg=None, free_gb=None, log=print):
    """alarm(rule, subject, text) -> None or "deferred" when it was not sent (tried again on the next run)."""
    root = Path(root)
    if not (root / MARK).is_dir(): return
    runs = Path(runs or HERE.parent / "runner" / ".runs"); now = time.time() if now is None else now
    state = runs / STATE; st = _json(state)
    if now - st.get("at", 0) < EVERY_S: return
    st["at"] = now
    c = {"run": run, "root": root, "runs": runs, "now": now, "cfg": cfg or {}, "free_gb": free_gb or (lambda: shutil.disk_usage(root).free / 1024 ** 3)}
    for check in CHECKS:
        mine = st.setdefault(check.__name__, {})
        try: found = check(c, mine)
        except Exception as e: log(f"selfcheck {check.__name__}: {type(e).__name__}: {e}"); continue
        if found is None: continue
        told = {k: t for k, t in mine.get("told", {}).items() if k in found}
        for key, what in found.items():
            if key in told: continue
            text = (f"SERVER-CHECK (#5520): {' '.join(what.split())}. Who must act: the orchestrator: fix it on the server; "
                    f"what needs root or the owner goes to him. (since #{int(now)})")
            if alarm("SERVER-CHECK", key, text) not in (None, "deferred"): told[key] = int(now)
        mine["told"] = told
    state.parent.mkdir(parents=True, exist_ok=True); atomic_io.write_text(state, json.dumps(st), retries=3)

def readings(run=_run, root="/", now=None):
    """#6504: the three readings, one line each. Read only."""
    now = time.time() if now is None else now
    auto, waiting, name, at = auto_updates(run), pending(run), offered(run), _mtime(Path(root) / REBOOT)
    count = "the pending ones could not be counted" if waiting is None else f"{len(waiting)} pending"
    return [f"security updates install by themselves: {'not known' if auto is None else 'yes' if auto else 'NO'} ({count})",
            "restart waiting: " + ("no" if at is None else f"yes, waiting for {max(0, now - at) / 3600:.0f} h (since the last update that asked for it)"),
            f"new system version offered: {'not known' if name is None else name or 'none'}"]

def main(argv, run=_run, root="/", now=None):
    ap = argparse.ArgumentParser(prog="selfcheck.py", allow_abbrev=False, description="the server's readings (the checks run from the watchdog)")
    ap.add_argument("--read", action="store_true", required=True, help="print the readings; changes nothing")
    try: ap.parse_args(argv)
    except SystemExit as e: return e.code
    print("\n".join(readings(run, root, now)))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

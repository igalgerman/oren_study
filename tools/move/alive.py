#!/usr/bin/env python3
"""#5336 (server move, #5303): tell the PC when a factory server is down or a login on it expired.

The PC asks, the server answers: the PC can then learn of an expired GitHub login too, which the server could not post itself.
- Server: `python3 tools/move/alive.py --report` prints one JSON line: the age of its watchdog beat and the state of each login.
- PC: the watchdog calls tick() (step alive_tick). Which machines are asked is a setting, one line per machine, in
  tools/runner/config.local.toml of the PC; no line = nothing happens:
      [alive.machines]
      server = ["ssh", "factory", "python3", "CHECKOUT/tools/move/alive.py", "--report"]
  No report (command failed, or the server's watchdog beat is old) for `[alive] quiet_min` -> ONE alarm; the next report -> ONE more.
  A login that expired -> ONE alarm naming it, again only after it was seen working for `quiet_min`."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "runner"
sys.path.insert(0, str(RUNNER))
import atomic_io, login_watch

RUNS = Path(os.environ.get("RUNNER_RUNS") or RUNNER / ".runs")
STATE = "alive.json"
QUIET_MIN = 10          # no report for this long = down (a single failed connection is not)
GAP_S = 15 * 60         # a pause this long between two asks means this PC was off: the outage is counted from now
CMD_S = 60

def _run(argv):
    """-> (rc, output). rc None = the command could not run or did not end in time."""
    exe = shutil.which(argv[0]) or shutil.which(argv[0], path=str(Path.home() / ".local" / "bin")) or argv[0]   # ssh gives a short PATH
    try:
        p = subprocess.run([exe, *argv[1:]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=CMD_S,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return None, ""
    return p.returncode, p.stdout.decode("utf-8", "replace")

# ---------- server side ----------
def _claude(run, runs):
    if login_watch.active(runs / "login_revoked.json"): return "expired"       # #2749: a start was refused; `auth status` may not know
    rc, out = run(["claude", "auth", "status"])
    try: logged_in = json.loads(out)["loggedIn"]
    except (ValueError, KeyError, TypeError): logged_in = None
    if logged_in is False or login_watch.is_login_error(out): return "expired"
    return "ok" if rc == 0 and logged_in else "unknown"

def _github(run):
    rc, out = run(["gh", "api", "user", "--jq", ".login"])
    if rc == 0: return "ok"
    return "expired" if any(w in out for w in ("HTTP 401", "Bad credentials", "gh auth login")) else "unknown"   # else: no network, rate limit

def report(run=_run, runs=None, now=None):
    """No names, keys or text: a number and ok / expired / unknown per tool."""
    runs = Path(runs or RUNS); now = time.time() if now is None else now
    try: beat = int(now - int((runs / "watchdog.beat").read_text(encoding="utf-8").strip()))
    except (OSError, ValueError): beat = None
    return {"beat_age": beat, "tools": {"Claude": _claude(run, runs), "GitHub": _github(run)}}

# ---------- PC side ----------
def probe(argv):
    """-> the server's report, or None."""
    rc, out = _run(argv)
    if rc != 0: return None
    for line in reversed(out.strip().splitlines()):
        try: d = json.loads(line)
        except ValueError: continue
        if isinstance(d, dict) and isinstance(d.get("tools"), dict): return d
    return None

def check(name, st, rep, now, quiet_s, alarm):
    """One machine. `st` is changed in place; a mark is set only when the alarm left (alarm() -> None / 'deferred' = try again)."""
    def sent(*a): return alarm(*a) not in (None, "deferred")      # #3695: 'deferred' = the orchestrator is being refreshed, nothing left
    if now - st.get("asked", now) > GAP_S: st.pop("since", None)
    st["asked"] = now
    age = rep.get("beat_age") if rep else None
    if age is None or age > quiet_s:
        st["since"] = min(st.get("since", now), now if age is None else now - age)     # a stopped loop: quiet since its last beat
        if not st.get("down") and now - st["since"] >= quiet_s:
            why = "it does not answer" if not rep else "it answers, but its factory loop stopped"
            if sent("SERVER-DOWN", name, f"NEEDS YOU (#5336): the server '{name}' stopped reporting: {why}. Work there has stopped. (outage #{int(st['since'])})"):
                st["down"] = int(st["since"])
    else:
        st.pop("since", None)
        if st.get("down") and sent("SERVER-UP", name, f"(#5336) the server '{name}' reports again. (outage #{st['down']})"):
            del st["down"]
    if not rep: return
    told, ok_since = st.setdefault("expired", {}), st.setdefault("ok_since", {})
    for tool, state in rep["tools"].items():
        if state == "ok":                          # one "ok" may be a false one (login_watch._kept): forget only after quiet_s of them
            if now - ok_since.setdefault(tool, now) >= quiet_s: told.pop(tool, None)
            continue
        ok_since.pop(tool, None)
        if state == "expired" and tool not in told:
            if sent("SERVER-LOGIN", f"{name}-{tool}", f"NEEDS YOU (#5336): the {tool} login on the server '{name}' has expired. Log in to {tool} there again. (expiry #{int(now)})"):
                told[tool] = int(now)

def tick(cfg, now=None, probe=probe, alarm=None, state=None):
    """Ask every machine in [alive.machines] and alarm on what changed."""
    conf = cfg.get("alive") or {}; machines = conf.get("machines") or {}
    if not machines: return
    path = Path(state or RUNS / STATE)
    try: st = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    quiet_s = float(conf.get("quiet_min", QUIET_MIN)) * 60
    for name, argv in machines.items():
        rep = probe(argv)
        check(name, st.setdefault(name, {}), rep, time.time() if now is None else now, quiet_s, alarm)
        path.parent.mkdir(parents=True, exist_ok=True); atomic_io.write_text(path, json.dumps(st), retries=3)

def main(argv):
    if argv != ["--report"]:
        print("usage: alive.py --report"); return 2
    print(json.dumps(report())); return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

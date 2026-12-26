"""#365: who watches the watchdog. A Windows scheduled task ('Oren beatcheck', every 5 min; recover.py installs it at logon) runs this.
On Linux the user timer factory-beatcheck runs it (#5317, linux_units.py).
watchdog.beat older than STALE_S (5 min) -> once per stale beat (again: #5689 below): the hung watchdog line is stopped (its herdr terminal by address, then
its pid), ONE new watchdog is started (recover.start_control, never `recover --open`), and the orchestrator is told to push the owner
(orchestrator unreachable -> a comment on the owner questions issue). Nothing else is touched.
#5689: still stale 15 min after that restart -> restart again and push the owner directly (owner_push), then at most once per hour.
Log: .runs/beatcheck.log
#5715: on a machine the factory moved away from it runs away_care.py instead (code fast-forward hourly, tool check daily).
Usage: python beatcheck.py [--install [--write-only] | --remove]   (Linux only: --write-only writes the timer without switching it on, --remove takes it away)"""
import json, os, sys, time
import linux_units as LU, pc_down as PD
from pathlib import Path

STALE_S = 300
HEALTH_STALE_S = 900            # #1223 (H5): health.beat older than this while the watchdog is alive = the health job is silent
AGAIN_S = 900                   # #5689: the beat is still stale this long after the restart: restart again and push the owner
REPEAT_S = 3600                 # #5689: after that, at most once per hour
TASK = "Oren beatcheck"
UNIT = "factory-beatcheck"            # #5317: its Linux name

def decide(beat, now, st):
    """Pure: -> (actions, new state). One alarm + one restart per stale beat value; a fresh beat (or none yet) resets.
    #5689: the same beat still stale AGAIN_S after that restart (the new watchdog died or hung) -> push + restart, then every REPEAT_S."""
    if beat is None or now - beat <= STALE_S: return [], {}
    if st.get("beat") == beat:
        if now - st.get("at", 0) < (REPEAT_S if st.get("again") else AGAIN_S): return [], st
        return ["push", "restart"], {"beat": beat, "at": now, "again": True}
    if st.get("seen") != beat: return [], {"seen": beat}      # #2033: first stale read (maybe sleep/wake): wait for the next run; a healthy watchdog writes a new beat meanwhile
    return ["alarm", "restart"], {"beat": beat, "at": now}

def decide_health(hbeat, wbeat, now, st):
    """Pure (#1223, H5): -> (actions, new state). health.beat silent for 15 min while watchdog.beat is fresh = ONE alarm per stale beat value.
    A dead or hung watchdog explains a silent health job: the #365 path runs first and this stays quiet."""
    if hbeat is None: return [], {}
    if now - hbeat <= HEALTH_STALE_S: return [], {}
    if wbeat is None or now - wbeat > STALE_S: return [], st
    if st.get("beat") == hbeat: return [], st
    return ["alarm"], {"beat": hbeat, "at": now}

def load_state(sf):
    """#2566: .runs/beatcheck.json ({beat, at} of the last alarm); {} when missing or torn."""
    try: return json.loads(Path(sf).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def parse_step(text):
    """#1871: watchdog.step holds '<step name> <epoch>' while a tick step runs, '' between steps -> the name or None."""
    parts = (text or "").split()
    return parts[0] if parts else None

def check(d):
    """d = callables (fakes in tests): beat() -> int|None, now(), state (dict, updated in place), terminals(), kill(addr), rm(addr),
    lock_pid() -> int|None, stop_pid(pid), start() -> rc, tell(text) -> rc, push(text) -> 1 when delivered, comment(text), log(msg)."""
    beat, now = d["beat"](), d["now"]()
    _g = PD.load()      # #3564: the PC-off hours are not silence: an age restarts at the end of the gap
    _eff = lambda t: t if t is None else now - PD.up_age(t, now, _g)
    beat = _eff(beat)
    hst = d["state"].pop("health", {}) if d.get("health_beat") else {}
    if d.get("health_beat"):
        hb = _eff(d["health_beat"]()); hacts, hst = decide_health(hb, beat, now, hst)
        if hacts:
            mins = int((now - hb) / 60)
            text = (f"HEALTH JOB SILENT (#1223, beatcheck): health.beat is {mins} min old while the watchdog is alive. The health_tick step "
                    f"is failing or stuck: look at .runs/health/state.json (error) and the watchdog log. No owner push needed.")
            began = d.get("health_running", lambda: None)()
            if began and began > hb and now - began <= HEALTH_STALE_S:      # #5527: a tick is under way on a loaded PC
                text += f" A health pass began {int((now - began) / 60)} min ago and has not finished: slow, not dead."
            d["log"](f"health.beat is {mins} min old")
            if d["tell"](text) != 0: d["comment"](f"ALARM (beatcheck #1223): health.beat is {mins} min old. The orchestrator could not be told.")
    acts, st = decide(beat, now, dict(d["state"]))      # a copy: decide may hand its input back, and the clear below would wipe it
    d["state"].clear(); d["state"].update(st)
    if hst: d["state"]["health"] = hst
    if not acts: return []
    mins = int((now - beat) / 60)
    terms = d["terminals"]()
    for t in terms:
        if t.get("name") == "watchdog" and t.get("address"):
            if t.get("state") == "live": d["kill"](t["address"])
            d["rm"](t["address"])
    pid = d["lock_pid"]()
    if pid: d["stop_pid"](pid)
    rc = d["start"]()
    step = d["step"]() if d.get("step") else None
    what = f"watchdog.beat is {mins} min old (the watchdog loop hung" + (f" in step {step}" if step else "") + "); " + ("restarted it once" if rc == 0 else f"restart FAILED (rc {rc})")
    d["log"](what)
    if "push" in acts:      # #5689: the first restart did not help: straight to the owner, no session in between
        if not d["push"](f"שומר המערכת (watchdog) לא חזר לעבוד: כבר {mins} דקות בלי סימן חיים, גם אחרי הפעלה מחדש. " +
                         ("הופעל שוב, צריך לבדוק." if rc == 0 else "ההפעלה מחדש נכשלה, צריך לבדוק.")):
            d["comment"](f"ALARM (beatcheck #5689): {what}; still stale after the earlier restart. The owner push was not delivered.")
        return acts
    text = (f"WATCHDOG STALE (#365, beatcheck): {what}. Send ONE PushNotification to the owner now: "
            f"'שומר המערכת (watchdog) נתקע {mins} דקות; " + ("הופעל מחדש.'" if rc == 0 else "ההפעלה מחדש נכשלה, צריך לבדוק.'")
            + " Then check that watchdog.beat moves again.")
    orch_live = d.get("orch_away") or any(t.get("name") == "orchestrator" and t.get("state") == "live" for t in terms)
    if d["tell"](text) != 0 or not orch_live:   # #2033: the push needs a live orchestrator: no live one = the owner issue comment too, not only when `hc send` fails
        d["comment"](f"ALARM (beatcheck #365): {what}. The orchestrator could not be told.")
    return acts

def install_cmd(python, script, user):
    """schtasks line: every 5 minutes, windowless python, this file."""
    return ["schtasks", "/Create", "/F", "/TN", TASK, "/SC", "MINUTE", "/MO", "5", "/RL", "LIMITED", "/RU", user, "/IT",
            "/TR", f'"{python}" "{script}"']

def pythonw():
    w = Path(sys.executable).with_name("pythonw.exe")
    return str(w if w.exists() else sys.executable)

def install(R, os_name=None, unit_dir=None, env=None, write_only=False, remove=False):
    """Idempotent. Windows: the scheduled task (/F). Linux (#5317): a user service + timer, on from now. Returns rc (2 = a Linux-only switch on Windows)."""
    script = str(Path(__file__).resolve())
    if (os_name or os.name) != "nt":
        d = Path(unit_dir or LU.unit_dir(env))
        if remove: return LU.remove(R.run, d, UNIT)
        LU.write(d, UNIT, "Factory: is the watchdog alive (every 5 minutes)", sys.executable, script, "OnCalendar=*:0/5", env)
        return 0 if write_only else LU.enable(R.run, UNIT, now=True)
    if write_only or remove: return 2
    user = (os.environ.get("USERDOMAIN", "") + "\\" if os.environ.get("USERDOMAIN") else "") + os.environ.get("USERNAME", "")
    return R.run(install_cmd(pythonw(), script, user), timeout=60)[0]

def stop_pid(R, pid):
    if not R.pid_alive(pid): return
    if os.name == "nt": R.run(["taskkill", "/F", "/T", "/PID", str(pid)], timeout=30)
    else:
        try: os.kill(int(pid), 15)
        except OSError: pass

def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runner as R, recover, owner_push
    if "--install" in sys.argv or "--remove" in sys.argv:
        fl = LU.flags(sys.argv); rc = install(R, **fl)
        done = f"removed: '{TASK}'" if fl["remove"] else f"written, not switched on: '{TASK}'" if fl["write_only"] else f"installed: '{TASK}' every 5 min"
        print(done if rc == 0 else f"{'remove' if fl['remove'] else 'install'} failed (rc {rc})"); return rc
    import freeze, msg, placement
    if freeze.moved(R.RUNS):      # #5326: a stopped watchdog is right
        print(freeze.why_off(R.RUNS))
        try:      # #5327: the board here keeps showing the other machine, also after a restart of this one
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "herdr" / "factory-board")); import away_view
            away_view.ensure(R.RUNS, R.CFG)
        except Exception as e: print(f"the board's mirror did not start: {e!r}")
        try:      # #5715: with the watchdog stopped, this machine's code (hourly) and tools (daily) are kept current from here
            import away_care; away_care.run(R)
        except Exception as e: print(f"the code and tool check failed: {e!r}")
        return 0
    stf = R.RUNS / "watchdog.step"
    def step():
        try: return parse_step(stf.read_text(encoding="utf-8"))
        except OSError: return None
    sf, bf, hf = R.RUNS / "beatcheck.json", R.RUNS / "watchdog.beat", R.RUNS / "health" / "health.beat"
    state = load_state(sf)
    def beat():
        try: return int(bf.read_text(encoding="utf-8").strip())
        except (OSError, ValueError): return None
    def health_beat():
        try: return int(hf.read_text(encoding="utf-8").strip())
        except (OSError, ValueError): return None
    def health_running():
        try: return int(hf.with_name("health.running").read_text(encoding="utf-8").strip())
        except (OSError, ValueError): return None
    def log(m):
        with open(R.RUNS / "beatcheck.log", "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + m + "\n")
    place = placement.status("control")[0]; away = place == "away"      # #5323: the orchestrator and the health job are on another machine, not gone
    with R.tick_mode():                               # bounded calls: a hung herdr/gh never holds this check either
        check(dict(step=step, beat=beat, health_beat=health_beat if place == "here" else (lambda: None), health_running=health_running, now=time.time, state=state, terminals=lambda: R.hc_json("ls", "--all", "--json").get("terminals", []),
                   kill=lambda a: R.hc("kill", a, timeout=30), rm=lambda a: R.hc("rm", a, timeout=30),
                   lock_pid=lambda: (R.FileLock("watchdog").info() or (None,))[0], stop_pid=lambda p: stop_pid(R, p),
                   start=lambda: recover.start_control(R, "watchdog"), tell=lambda t: msg.send("watchdog", "orchestrator", "ALARM", t)["rc"] if away else R.hc("send", "orchestrator", t, timeout=30)[0],
                   orch_away=away, push=owner_push.send,
                   comment=lambda t: R.gh("issue", "comment", str(R.CFG.get("owner_questions_issue", 205)), "--body", t), log=log))
    try: sf.write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    return 0

if __name__ == "__main__":
    __import__("israel_time").use_il_clock()      # #5688
    sys.exit(main())

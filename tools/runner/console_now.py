"""#880 owner console, screens 'עכשיו' (now), 'משימות' (tasks) and 'שליטה' (control). A plain script, NO model, run by the watchdog tick.
PUSH: ONE small json (about 10 KB at most) built from `dashboard.model` (lanes, the governor line, running / blocked / waiting issues, the last
deploy, the stop flag and the lane mode) goes to the console API (the state endpoint of #888, project `now`, the push key) through the SAME writer as
#888 (`console_state.post`): when something changed and at least every PUSH_EVERY_S. The model itself is rebuilt at most every BUILD_EVERY_S
(one gh read of the issue list); the cheap local parts (stop flag, mode, governor line) are looked at every tick so a tap shows within a minute.
COMMANDS: the owner's taps on 'שליטה' are queued in D1 (the answer key only). The watchdog PULLS them here (GET /api/console/cmds, read key; nothing
connects into the PC; `?queued=1` = the queued rows only), runs each ONCE (the ids run are kept on disk, so a lost ack never runs it twice) and acknowledges
(POST /cmd-done, push key; ok:false = looked at, nothing done, the page shows 'לא בוצעה'). An undo the orchestrator did not get stays queued and is tried
again next tick; a command older than MAX_AGE_S (the PC was off) does nothing.
  mode fast|normal|save  -> .runs/override.json (the same record `runner.py --lanes-mode` writes, 3 h)
  freeze / unfreeze      -> `runner.py --freeze` (started windowless, once) / freeze.unfreeze
  undo                   -> ONE line to the orchestrator: the owner confirmed twice on the page, run /undo (last merge on main) now
There is no release command: an unknown command does nothing. Only titles and counts, scrubbed (#783/#876); never play data (#786)."""
import hashlib, json, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM
import console_state as CS
import runner as R
import scrub as SC

PROJECT = "now"               # the console_state row of this push (like `health`)
PUSH_EVERY_S = 600
BUILD_EVERY_S = 600
MAX_BYTES = CS.MAX_BYTES      # 10240: the API refuses more with 413
MAX_TASKS, MAX_RUNNING, MAX_BLOCKED = 30, 12, 10
SHOWN = ("needs_you", "ready", "waiting")        # running and blocked have their own lists
STATE = R.RUNS / "console_now.json"
MODES = ("fast", "normal", "save")
CMDS = ("mode", "freeze", "unfreeze", "undo")
KEEP_DONE = 200
MAX_AGE_S = 600               # a command older than this (the PC was off) does nothing: an old 'undo' could revert another merge

def log(m): CM.log("now: " + m)
def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def _save(st):
    st["done"] = st.get("done", [])[-KEEP_DONE:]
    st["res"] = {k: v for k, v in (st.get("res") or {}).items() if k in st["done"]}
    try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

# ---------- pure: model -> the pushed json ----------
def payload(repo, m, gov, frozen, mode, scrub=None, dot_sync="", mission=""):
    """-> {"project", "repo", "state"}; the lists are cut (tasks first, then blocked, then running) until it fits MAX_BYTES."""
    scrub = scrub or SC.scrub
    rows = m.get("rows") or []
    by = lambda k: [r for r in rows if r.get("state") == k]
    steps = {r["n"]: r.get("step") for r in (m.get("running") or [])}
    mins = {r["n"]: r.get("for_s") for r in (m.get("running") or [])}
    t = lambda r, n=100: CS.cut(scrub(r.get("title") or ""), n)
    running = [{"n": r["n"], "t": t(r), "step": steps.get(r["n"]) or "cloud", "min": None if mins.get(r["n"]) is None else int(mins[r["n"]] // 60)} for r in by("running")]
    blocked = [{"n": r["n"], "t": t(r)} for r in by("blocked")]
    tasks = []
    for k in SHOWN: tasks += [{"n": r["n"], "t": t(r, 80), "s": k, "p": r.get("prio") or "-"} for r in by(k)]
    ld = m.get("last_deploy")
    s = {"lanes": CS.cut(scrub(m.get("lanes") or ""), 300), "governor": CS.cut(scrub(gov or ""), 300), "mode": CS.cut(scrub(mode or ""), 60), "frozen": bool(frozen),
         "dot_sync": CS.cut(scrub(dot_sync or ""), 160),      # #1982 one neutral line: last sync age + sent/acked/answered, STALE when it is
         "mission": CS.cut(scrub(mission or ""), 500),      # #2019 one status line per owner topic (mission.py)
         "counts": {k: len(by(k)) for k in ("running", "needs_you", "blocked", "waiting", "ready")},
         "running": running[:MAX_RUNNING], "blocked": blocked[:MAX_BLOCKED], "tasks": tasks[:MAX_TASKS],
         "deploy": {"at": int(ld["ts"]), "ok": bool(ld.get("ok"))} if ld and ld.get("ts") else None}
    while len(json.dumps(s, ensure_ascii=False).encode("utf-8")) > MAX_BYTES:
        for k in ("tasks", "blocked", "running"):
            if s[k]: s[k] = s[k][:-1]; break
        else: break
    return {"project": PROJECT, "repo": repo, "state": s}

# ---------- local, cheap parts ----------
def mode_text(now):
    """'FAST until 21:05' while the owner's lane mode is on, '' when none or expired."""
    try: ov = json.loads((R.RUNS / "override.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return ""
    if not isinstance(ov, dict) or not ov.get("mode") or (ov.get("until") and ov["until"] < now): return ""
    try: return R.override_text(ov)
    except Exception: return ""

def dot_sync_text(now):
    """#1982 the ONE console line of the factory-dot sync, from the bridge's saved state ('' when there is none or it cannot be read)."""
    try:
        st = json.loads((R.RUNS / "slack_state.json").read_text(encoding="utf-8"))
        import dot_factory as DF
        return DF.sync_line_of(st, now) if isinstance(st, dict) and st.get("dot_sync") else ""
    except Exception: return ""

def mission_text():
    try:
        import mission, goal
        return " | ".join(x for x in (mission.console_text(), goal.console_text()) if x)      # #2601: the owner goals (N of M children done) share the mission line
    except Exception: return ""

def is_frozen():
    import freeze
    return freeze.is_frozen(R.RUNS)

def governor():
    try: return json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8")).get("text", "")
    except (OSError, ValueError): return ""

class Ctl:
    """The local side of the commands (replaced by a fake in tests)."""
    @property
    def frozen(self): return is_frozen()
    def spawn_freeze(self):
        """`runner.py --freeze` takes minutes (it waits for the windows): started detached and windowless, never waited for."""
        __import__("testguard").popen("console_now.spawn_freeze")   # #2802
        with open(R.RUNS / "freeze.out", "a", encoding="utf-8") as out:
            subprocess.Popen([R.pythonw(), str(HERE / "runner.py"), "--freeze"], cwd=str(HERE.parent.parent),
                             stdout=out, stderr=subprocess.STDOUT, creationflags=R.no_window())
    def unfreeze(self):
        import freeze; freeze.unfreeze(R.RUNS)
    def hc(self, *a, **k): return R.hc(*a, **k)

def console_rule(mode, now):
    """#2873/#2875: the automatic lanes ignore override.json, so the owner's tap is also an owner rule (3 h, obeyed): fast = up to the ceiling,
    save = at most 60% of the lanes now, normal = the console's rules are gone."""
    import gov_rules
    st = gov_rules.load(R.RUNS)
    for r in [r for r in st["rules"] if str(r.get("reason", "")).startswith("console:")]:
        st = gov_rules.remove_rule(st, r["id"], gov_rules.OWNER, now, "console tap: " + mode)[0]
    if mode != "normal":
        try: cur = int(json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))["lanes"])
        except (OSError, ValueError, KeyError, TypeError): cur = 0
        floor, ceil = R.GOV["floor"], R.GOV["ceiling"]
        kind, n = ("boost", ceil) if mode == "fast" else ("cap", max(floor, min(ceil, int(round(0.6 * cur)))))
        st = gov_rules.add_rule(st, kind, n, 3, "console: " + mode, gov_rules.OWNER, now, None, floor, ceil, 3, "console tap: " + mode)[0]
    gov_rules.save(st, R.RUNS)

NOT_SENT = None               # run_cmd's result when it must be retried next tick (not run, not acknowledged)

def run_cmd(c, ctl, now):
    """One pulled command. -> (ok, a short result line), or NOT_SENT to retry it next tick. Never raises; a bad one changes nothing."""
    k = c.get("cmd")
    ca = c.get("created_at")
    if isinstance(ca, (int, float)) and now - ca / 1000 > MAX_AGE_S: return False, "too old, nothing done"
    if k == "freeze": ctl.spawn_freeze(); return True, "freeze started"
    if k == "unfreeze": ctl.unfreeze(); return True, "continued"
    if k == "mode":
        ov = R.override_make(c.get("arg") or "", now) if c.get("arg") in MODES else None
        if not ov: return False, "bad mode, nothing changed"
        R.RUNS.mkdir(parents=True, exist_ok=True)
        (R.RUNS / "override.json").write_text(json.dumps(ov), encoding="utf-8")
        if R.auto_on(): console_rule(c["arg"], now)
        return True, "mode " + c["arg"]
    if k == "undo":
        if c.get("confirm") is not True: return False, "undo needs the double confirm, nothing done"
        rc, _ = ctl.hc("send", "orchestrator", f"UNDO from the console (cmd {c.get('id')}): the owner confirmed twice on the page. Run /undo now for the last merge on main "
                       "(revert, build, push, reopen the issue); no further yes is needed. One line back when done.", timeout=30)
        return (True, "undo sent") if rc == 0 else NOT_SENT       # orchestrator unreachable: stays queued, tried again next tick (until too old)
    return False, "unknown command, nothing done"

def pull(c, st, now, http, ctl):
    """GET the queued commands, run each once, acknowledge. -> True when something failed (the caller's backoff counts it).
    Only QUEUED rows count: the plain list also holds done ones (the page shows them), so `?queued=1` and the filter below."""
    base = c["url"].rstrip("/") + "/api/console/"
    code, d = http("GET", base + "cmds?queued=1", c.get("read_key") or "")
    if code != 200: log(f"commands not read (HTTP {code})"); return True
    failed = False
    for cmd in [x for x in (d.get("cmds") or []) if x.get("status") == "queued"][:5]:
        key = f"{cmd.get('id')}:{cmd.get('created_at')}"
        if key not in st.setdefault("done", []):
            r = run_cmd(cmd, ctl, now) if cmd.get("cmd") in CMDS else (False, "unknown command, nothing done")
            if r is NOT_SENT: log(f"cmd {cmd.get('id')} {cmd.get('cmd')}: not sent, retried next tick"); failed = True; continue
            st["done"].append(key); st.setdefault("res", {})[key] = list(r); _save(st)   # BEFORE the ack: a lost ack never runs it twice
            log(f"cmd {cmd.get('id')} {cmd.get('cmd')}: {r[1]}")
        ok, res = st.get("res", {}).get(key) or (True, "already run")
        if http("POST", base + "cmd-done", c["push_key"], {"id": cmd.get("id"), "ok": bool(ok), "result": res[:120]})[0] != 200: failed = True
    return failed

def tick(now=None, c=None, http=None, model_fn=None, gov_fn=None, repo=None, ctl=None):
    """One watchdog pass. -> True when something failed. Never raises, never calls a model."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    http = http or CM.http
    try:
        SC.require()                                              # #876: no names list, nothing is sent
        st = _load(); ctl = ctl or Ctl(); failed = False
        if now - st.get("built", 0) >= BUILD_EVERY_S or "model" not in st:
            try:
                import dashboard
                m = (model_fn or dashboard.gather)()
                st["model"] = {k: m.get(k) for k in ("rows", "running", "lanes", "last_deploy", "plan")}; st["built"] = now   # #2760: `plan` (the scheduler's ETAs) is read by journal_view.py's forecast
            except BaseException as e:                            # gather() exits on a gh error: keep the last model, try next tick
                log(f"model not built: {type(e).__name__}: {e}"); failed = failed or "model" not in st
        if "model" in st:
            if repo is None:
                import ghcache; repo = ghcache.REPO
            body = payload(repo, st["model"], (gov_fn or governor)(), ctl.frozen, mode_text(now), dot_sync=dot_sync_text(now), mission=mission_text())
            digest = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
            if digest != st.get("digest") or now - st.get("pushed", 0) >= PUSH_EVERY_S:
                code, _ = http("POST", c["url"].rstrip("/") + CS.STATE_PATH, c["push_key"], body)
                if code == 200: st["digest"], st["pushed"] = digest, now
                else: log(f"state not pushed (HTTP {code}); retried next tick"); failed = True
        _save(st)
        return bool(pull(c, st, now, http, ctl) or failed)
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); return True

if __name__ == "__main__":
    print(json.dumps(_load().get("model") and payload(CS.ghcache.REPO, _load()["model"], governor(), is_frozen(), mode_text(time.time())), ensure_ascii=False)[:2000])

"""#326: the main checkout's sync health and the reloads a sync makes necessary. The watchdog's sync_tick calls it.
  - alarm (orchestrator; the inspector only via the alerts.py fallback, #3356) when the main checkout is behind origin/main for BEHIND_MIN+ minutes or the sync is
    skipped SKIPS times in a row; the alarm names the dirty files; again at most once an hour while it lasts
  - a sync that changed tools/mods/oren-lanes/** -> '/reload-plugins' to the orchestrator (the mod API has no hot reload)
  - a sync that changed CLAUDE.md / ORCHESTRATOR.md / the inbox prompt (INBOX_PROMPT in recover.py) -> ONE message to that
    session to re-read it
Sends wait until the session is idle (done/idle, never into an open menu) and live in .runs/mainsync.json, so a watchdog
reload after the same merge never loses them."""
import ast, json, re, time
import runner as R
import repos

STATE = R.RUNS / "mainsync.json"
BEHIND_MIN, SKIPS, AGAIN_MIN = 15, 2, 60     # #1877: behind main more than 15 min = alarm
CONFIG = "tools/runner/config.toml"
FIX_AGAIN_MIN = 24 * 60     # #1837: the known cause (the owner's edit of config.toml) is alarmed ONE time a day, not hourly
FIX_CMD = ("git fetch origin && git show origin/main:tools/owner_scripts/1837_config_local.py > ../1837.py && python3 ../1837.py --check"
           " (then without --check)")   # the ready owner script, fetched OUT of the tree (the checkout is behind; a copy inside would block the fast-forward)
IDLE = ("done", "idle")
PANEL = "tools/mods/oren-lanes/"
RECOVER = "tools/runner/recover.py"
READS = {"CLAUDE.md": ("orchestrator", "inbox"), "ORCHESTRATOR.md": ("orchestrator",)}   # file -> sessions that read it at start

# ---------- pure ----------
def health(st, info, now, path=None):
    """Pure: -> (new state, alarm text or None). info from R.sync_main: act pull|none|skip|fail|net, behind (None = unknown), why, dirty.
    #1877: alarm AT ONCE when the fast-forward fails or the tree is dirty (any tracked file except config.local.toml); behind main
    more than BEHIND_MIN minutes alarms too. Each alarm again at most once an hour (the known config.toml case once a day)."""
    st, act, behind = dict(st), info.get("act"), info.get("behind")
    dirty = info.get("dirty") or []
    caught_up = act in ("pull", "none") or behind == 0
    if caught_up and not dirty:
        return {"skips": 0}, None
    if caught_up:                      # up to date but the tree is dirty: no behind clock, the dirty alarm still runs
        st.update(skips=0, behind=0, dirty=dirty); st.pop("since", None)
    else:
        if act in ("skip", "fail"):
            st["skips"] = st.get("skips", 0) + 1
            st["why"], st["dirty"] = info.get("why", ""), dirty
        if behind: st["behind"] = behind
        st.setdefault("since", now)
    late = "since" in st and now - st["since"] >= BEHIND_MIN * 60
    known = (st.get("dirty") or []) == [CONFIG]    # #1837: ONLY config.toml dirty = the owner overrides that belong in config.local.toml; mixed = the old hourly alarm + advice
    urgent = act == "fail" or bool(dirty)
    if not (late or urgent or st.get("skips", 0) >= SKIPS) or now - st.get("alarmed", -1e18) < (FIX_AGAIN_MIN if known else AGAIN_MIN) * 60:
        return st, None
    st["alarmed"] = now
    where = f"the {'game' if path else 'main'} checkout {path or R.MAIN_CHECKOUT}"
    if "since" in st:
        parts = [f"MAIN SYNC (#326): {where} is " + (f"{st['behind']} commits behind origin/main" if st.get("behind") else "not synced with origin/main")
                 + f" for {int((now - st['since']) / 60)} min"]
    else:
        parts = [f"MAIN SYNC (#1877): {where} is up to date but the tree is dirty"]
    if act == "fail": parts.append(f"the fast-forward failed: {st.get('why') or '?'}")
    elif st.get("skips"): parts.append(f"sync skipped {st['skips']} times in a row: {st.get('why') or '?'}")
    if st.get("dirty"): parts.append("dirty files: " + ", ".join(st["dirty"][:20]) + (" ..." if len(st["dirty"]) > 20 else ""))
    if known and not path:
        parts.append(f"the owner's overrides sit in the tracked {CONFIG}. Fix = owner to-do item config-local-move (the owner runs it in the repo folder): {FIX_CMD}. "
                     f"It moves them to the untracked tools/runner/config.local.toml; the watchdog then fast-forwards by itself")
    elif dirty:
        parts.append(f"commit, stash or revert them in the {'game' if path else 'main'} checkout; the watchdog then fast-forwards it by itself")
    return st, ". ".join(parts) + "."

COALESCE_MIN = 30                   # #2031: self-restarts at most one per 30 min, unless a change is marked bug-fix
STALE_MIN, RETRY_MIN = COALESCE_MIN + 15, 5    # #2031: the CODE OLD alarm must outlast the on-purpose 30 min hold
BUGFIX_RE = re.compile(r"bug-?fix", re.I)
BOOT_ENV = "ORENSYNC_BOOT_HEAD"      # survives importlib.reload of this module and watchdog.py (a global would not)

def code_age(st, files, now):
    """Pure (#1877): files = the restart_files that differ between the code this watchdog started on and origin/main.
    -> (state, alarm or None). No files = running code is current. The alarm comes after STALE_MIN min, again hourly."""
    if not files: return {}, None
    st = dict(st); st.setdefault("since", now)
    if now - st["since"] < STALE_MIN * 60 or now - st.get("alarmed", -1e18) < AGAIN_MIN * 60: return st, None
    st["alarmed"] = now
    return st, (f"CODE OLD (#1877): the running watchdog/runner code is older than main for {int((now - st['since']) / 60)} min "
                f"({', '.join(f.rsplit('/', 1)[1] for f in files[:10])}); the restart on the new code did not happen. Check the watchdog window.")

def is_bugfix(subjects):
    """Pure (#2031): a change counts as a bug-fix when a commit subject says bug-fix / bugfix (it may restart the watchdog at once)."""
    return any(BUGFIX_RE.search(x or "") for x in subjects)

def restart_due(st, files_on_disk, now, last_restart=None, bugfix=False):
    """Pure (#1877, #2031): True when the checkout on disk holds newer runner code than this process started on, the last try is RETRY_MIN old
    and the last real restart is COALESCE_MIN old: one restart per 30 minutes, not four in 15."""
    if not files_on_disk or now - (st or {}).get("tried", -1e18) < RETRY_MIN * 60: return False
    return now - (last_restart if last_restart is not None else -1e18) >= COALESCE_MIN * 60      # #2270: bug-fix no longer bypasses the gap (66 restarts a day were possible)

def _subjects(a, b):
    rc, out = R.run(["git", "-C", str(R.MAIN_CHECKOUT), "log", "--format=%s", f"{a}..{b}"], timeout=60)
    return [l.strip() for l in out.splitlines() if l.strip()] if rc == 0 else []

def _diff(a, b):
    rc, out = R.run(["git", "-C", str(R.MAIN_CHECKOUT), "diff", "--name-only", a, b], timeout=60)
    return [l.strip() for l in out.splitlines() if l.strip()] if rc == 0 else []

def boot_head():
    rc, out = R.run(["git", "-C", str(R.MAIN_CHECKOUT), "rev-parse", "HEAD"], timeout=60)
    return out.strip() if rc == 0 else ""

def code_tick(now, say, log, restart):
    """#1877, every sync: compare the code this watchdog started on (BOOT_ENV head) with the checkout and origin/main. Newer runner code on disk
    -> restart() (spawns the new watchdog, returns True when it did; the caller then exits). Older than origin/main for STALE_MIN -> ONE alarm. -> True when restarting."""
    import os
    boot = os.environ.get(BOOT_ENV, "")
    if not boot: return False
    st = load()
    disk = restart_files(_diff(boot, "HEAD"))
    if (st.get("code") or {}).get("boot") != boot:     # #2919: a new boot head = the restart worked: the age starts again
        st["code"] = {"boot": boot}
    st["code"], alarm = code_age(st.get("code") or {}, restart_files(_diff(boot, f"{R.REMOTE}/{R.BRANCH}")), now)
    if st["code"]: st["code"]["boot"] = boot
    if alarm: say(alarm); log(alarm)
    fix = False                  # #2270: bug-fix commits wait the 30 min too (bugfix arg of restart_due is kept for callers/tests, ignored)
    go = restart_due(st["code"], disk, now, st.get("last_restart"), fix)
    if go:
        st["code"].setdefault("since", now); st["code"]["tried"] = now
        log(f"restart (#1877): main checkout holds newer runner code ({', '.join(f.rsplit('/', 1)[1] for f in disk[:10])}); "
            f"the watchdog restarts itself on it; reason: {'marked bug-fix, restarts at once' if fix else 'first restart in ' + str(COALESCE_MIN) + ' min'} (#2031)")
        prev_last, st["last_restart"] = st.get("last_restart"), now
    elif disk and not fix and now - st.get("last_restart", -1e18) < COALESCE_MIN * 60 and not st.get("held_logged"):
        log(f"restart (#2031): newer runner code waits; the last restart was under {COALESCE_MIN} min ago and the change is not marked bug-fix")
        st["held_logged"] = True
    if go: st.pop("held_logged", None)
    save(st)
    if not go: return False
    ok = bool(restart())
    if not ok:                                          # #2270: a spawn that failed is no restart: it must not hold the next real one for 30 min
        if prev_last is None: st.pop("last_restart", None)
        else: st["last_restart"] = prev_last
        save(st)
    return ok

def restart_files(files):
    """Pure (#1837): the changed files that make the watchdog / runner run new code: tools/runner/*.py (not tests) and config.toml."""
    return [f for f in files if f.startswith("tools/runner/") and f.count("/") == 2
            and ((f.endswith(".py") and not f.rsplit("/", 1)[1].startswith("test_")) or f == CONFIG)]

def reload_plan(files, old_inbox, new_inbox):
    """Pure: changed files (+ old/new inbox prompt) -> {session: [messages in order]}; at most ONE re-read message per session."""
    plan, reread = {}, {}
    if any(f.startswith(PANEL) for f in files): plan["orchestrator"] = ["/reload-plugins"]
    for f, who in READS.items():
        if f in files:
            for w in who: reread.setdefault(w, []).append(f)
    for w, what in reread.items():
        plan.setdefault(w, []).append(f"WATCHDOG (#326): main changed {', '.join(what)}. Re-read {' and '.join(what)} now "
                                      f"(the file in the main checkout) and follow the new version from here on.")
    if old_inbox != new_inbox:
        text = f"WATCHDOG (#326): your inbox prompt changed. From here on follow this one: {new_inbox}"
        if plan.get("inbox"): plan["inbox"][-1] += " " + text
        else: plan["inbox"] = [text]
    return plan

def _ev(node, env=None):
    """Pure: evaluate a string expression made of literals, '+', repos.<NAME> and names of earlier module-level strings (`env`, #3205 FREE_RULE)
    (the only forms INBOX_PROMPT uses); anything else raises ValueError."""
    env = env or {}
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add): return _ev(node.left, env) + _ev(node.right, env)
    if isinstance(node, ast.Name) and node.id in env: return env[node.id]
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "repos"
            and node.attr in ("INFRA", "GAME", "DATA")):
        return str(getattr(repos, node.attr))
    if isinstance(node, ast.JoinedStr):
        return "".join(_ev(v.value, env) if isinstance(v, ast.FormattedValue) and v.format_spec is None and v.conversion == -1 else _ev(v, env) for v in node.values)
    raise ValueError("not evaluable")

def inbox_prompt(src):
    """Pure: the INBOX_PROMPT of a recover.py source, rendered as a fresh inbox gets it (repo name filled in).
    '' = no INBOX_PROMPT in the source; None = cannot be evaluated (never fall back to the source text)."""
    try: tree = ast.parse(src)
    except (SyntaxError, ValueError): return None
    env, bad = {}, set()                 # module-level names -> their string; a later `INBOX_PROMPT += X` is part of the prompt (#3205)
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            n = node.targets[0].id
            try: env[n] = _ev(node.value, env); bad.discard(n)
            except ValueError: env.pop(n, None); bad.add(n)
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add) and isinstance(node.target, ast.Name) and node.target.id in env:
            try: env[node.target.id] += _ev(node.value, env)
            except ValueError: env.pop(node.target.id); bad.add(node.target.id)
    if "INBOX_PROMPT" in bad: return None
    return env.get("INBOX_PROMPT", "")

def deliver(pending, status_of, send):
    """-> pending left. Per session at most ONE message per call, only while it is idle; a failed send stays."""
    left = {}
    for name, msgs in pending.items():
        msgs = list(msgs)
        if msgs and status_of(name) in IDLE and send(name, msgs[0]) == 0: msgs.pop(0)
        if msgs: left[name] = msgs
    return left

# ---------- side effects ----------
def load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def save(st):
    try:
        R.RUNS.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st), encoding="utf-8", newline="\n")
    except OSError: pass

def show(rev, path):
    rc, out = R.run(["git", "-C", str(R.MAIN_CHECKOUT), "show", f"{rev}:{path}"], timeout=60)
    return out if rc == 0 else ""

def status_of(name):
    d = R.hc_json("get", name, "--json") or {}
    if d.get("state") != "live": return ""
    s = d.get("status") or {}
    return s.get("state") if isinstance(s, dict) else s

def after_game(info, now, say, log, path):
    """#793: the GAME checkout (config `game_checkout`) gets the same behind / dirty alarm; no reloads (nothing reads its prompts)."""
    st = load()
    st["game_health"], alarm = health(st.get("game_health") or {}, info, now, path=path)
    if alarm: say(alarm); log(alarm)
    save(st)

def after_sync(info, now, say, log):
    """After one sync: health alarm (say = alerts.py: orchestrator, inspector only as fallback) and, after a pull, the reload sends to queue."""
    st = load()
    st["health"], alarm = health(st.get("health") or {}, info, now)
    if alarm: say(alarm); log(alarm)
    if info.get("act") == "pull" and info.get("changed"):
        files = info["changed"]
        rf = restart_files(files)
        if rf:      # #1837: ONE restart line. Nothing is killed: the watchdog's #300 stamps reload every changed tools/runner/*.py on its next tick; each runner pass is a fresh process (reads config.toml + config.local.toml anew)
            st["restart"] = {"new": info.get("new"), "files": rf, "at": now}
            log(f"restart (#1837): main fast-forwarded to {str(info.get('new'))[:8]}, tools/runner changed ({', '.join(f.rsplit('/', 1)[1] for f in rf)}): the watchdog reloads changed .py modules on its next tick and the next runner pass starts on the new code"
                + ("; config.toml is read again at that runner pass and at the next watchdog restart" if CONFIG in rf else ""))
        old = new = ""
        if RECOVER in files:
            old, new = inbox_prompt(show(info["old"], RECOVER)), inbox_prompt(show(info["new"], RECOVER))
            if new is None:      # cannot be evaluated: ONE alarm, never the source text
                msg = "MAIN SYNC (#326): INBOX_PROMPT in tools/runner/recover.py cannot be evaluated; the inbox got no re-read message. Fix the prompt expression."
                say(msg); log(msg)
                new = old
            elif old is None: old = ""
        pend = st.get("pending") or {}
        for name, msgs in reload_plan(files, old, new).items():
            pend[name] = pend.get(name, []) + [m for m in msgs if m not in pend.get(name, [])]
            log(f"after sync: queued for {name} (when idle): " + " | ".join(m[:60] for m in msgs))
        st["pending"] = pend
    save(st)

def deliver_tick(log):
    """Every watchdog tick: send the queued messages to sessions that are idle now."""
    st = load()
    if not st.get("pending"): return
    def send(name, text):
        rc = R.hc("send", name, text, timeout=30)[0]
        log(f"after sync: sent to {name} (rc {rc}): {text[:80]}")
        return rc
    st["pending"] = deliver(st["pending"], status_of, send)
    save(st)

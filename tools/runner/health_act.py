"""#1223 System health build 2 (H5-H8 of docs/design/1068-system-health.md): the red alarm, the healing ladder, the missing A actions, the
'system OK' card and the daily line. Zero Claude tokens, no LLM, no play data (#786). It only reads what health.py already measured
(.runs/health/state.json) and acts through ONE ladder per red metric (design section 6):
  1. red and an A action exists -> run it once (1 per rule per hour), look again after verify_min (10; 30 for deploys);
  2. still red -> ONE retry after 1 hour; failed twice -> stop, ONE notice naming both attempts, silent until green;
  3. red and no A action -> ONE express issue (open and closed searched first, at most 3 new a day, no play data).
Never: bypass a check, kill a process by pattern, edit permissions, merge anything (only the runner merges, #636), touch game code.
State: .runs/health/act.json (ladder, last actions, self-fixes, caps); .runs/health/actions.log (`time metric action result`);
.runs/health/card.json (<= 10 KB, the Hebrew card); .runs/health/daily.txt (the 08:00 Israel line). Called by watchdog `health_tick` after each health pass."""
import base64, hashlib, json, re, statistics, subprocess, sys, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import health as H
import israel_time as IT

HOUR, DAY = 3600, 86400
VERIFY_S, SLOW_VERIFY_S, SLOW = 600, 1800, {"Q8", "G1", "G2", "G3"}
RETRY_S, ACTION_EVERY_S = HOUR, HOUR              # one retry 1 hour after the first attempt; one auto-fix per rule per hour
NEW_ISSUES_PER_DAY = 3
LADDER_SKIP = {"O1", "O2", "C4", "C5", "Q7", "I5", "T2"}    # owner-only, shown-only, or with their own alarm/mechanism (design section 3): never a second one
QUIET = ("acted", "retry_wait", "retried", "filed")         # an action is working or an issue is filed: no notice
PUSH_EVERY_S, STALE_S, CARD_MAX = 600, 1800, 10 * 1024
STALE_TEXT = "ישן: אולי המחשב כבוי"
QUARANTINE_FILE, GENERIC_JOBS = "oren2/tests/quarantine.txt", {"tests", "test", "build", "tools", "plan", "deploy"}

ACTION_NAME = {"Q3": "rerun-tests", "Q2": "rerun-tests", "Q8": "rerun-deploy", "G1": "rerun-deploy", "G2": "dispatch-deploy", "G3": "dispatch-deploy",
               "Q6": "quarantine", "I2": "start-pass", "C3": "pass_lock_tick", "S1": "cloud-nudge", "S2": "review_gap_tick",
               "S3": "conflicts_tick", "I1": "beatcheck", "I3": "control_health"}

def adir(runs=None): return H.hdir(runs)

def load_act(d):
    try: a = json.loads((Path(d) / "act.json").read_text(encoding="utf-8")); return a if isinstance(a, dict) else {}
    except (OSError, ValueError): return {}

def save_act(d, a): (Path(d) / "act.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")

def actions_log(d, now, id, name, result):
    """actions.log: one line per automatic action (`time metric action result`)."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))} {id} {name} {' '.join(str(result).split())[:200]}\n"
    with open(Path(d) / "actions.log", "a", encoding="utf-8", newline="\n") as f: f.write(line)

def _label(id): return (H.SPECS.get(id) or {}).get("label", "")
def _unit(id): return (H.SPECS.get(id) or {}).get("unit", "")

# ---------- H5: the red alarm (one console notice, de-duplicated) ----------
def alarm_reds(st, ms, now, alarm, repeat_min=180):
    """Red metrics only (yellow is on the card, grey never). No notice while a ladder action is working or an issue is filed; only when the
    ladder ended (failed twice, or could not file). The same red is sent at most once per `repeat_min`, the next one carries a count.
    Back to green is not an alarm. `alarm(rule, subject, text)` = watchdog.alarm (rule HEALTH goes the console-notice path, #872)."""
    al = st.setdefault("alarmed", {})
    for id, m in ms.items():
        if m.get("c") != "r":
            if m.get("c") in ("g", "y"): al.pop(id, None)
            continue
        if id in LADDER_SKIP: continue
        l = (st.get("ladder") or {}).get(id) or {}
        if l.get("stage") in QUIET: continue
        e = al.setdefault(id, {"at": 0, "n": 0}); e["n"] += 1
        if e["at"] and now - e["at"] < repeat_min * 60: continue
        what = ""
        if l.get("tries"): what = "; the automatic fix failed twice: " + " / ".join(f"{t.get('action')}: {t.get('result')}" for t in l["tries"])
        elif l.get("stage") == "unfiled": what = "; the express issue could not be filed"
        alarm("HEALTH", id, f"HEALTH RED {id} {_label(id)}: {m.get('v')} {_unit(id)}{what}" + (f" (x{e['n']})" if e["n"] > 1 else ""))
        e["at"], e["n"] = now, 0

# ---------- H6: the healing ladder ----------
def file_express(id, title, body, gh, repo):
    """The `trends.act` rule: search open AND closed first; open -> comment, closed -> reopen + comment, none -> create. -> (how, number)."""
    q = urllib.parse.quote(f'repo:{repo} is:issue in:title "Health: {id} "')
    found = [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if str(i.get("title", "")).startswith(f"Health: {id} ")]
    found.sort(key=lambda i: (str(i.get("state", "")).lower() != "open", -int(i.get("number", 0))))      # an open one wins, else the newest closed
    if found:
        i = found[0]; n = i["number"]; closed = str(i.get("state", "")).lower() != "open"
        if closed: gh(f"repos/{repo}/issues/{n}", "PATCH", {"state": "open"})
        gh(f"repos/{repo}/issues/{n}/comments", "POST", {"body": body})
        return ("reopened" if closed else "commented"), n
    r = gh(f"repos/{repo}/issues", "POST", {"title": title, "body": body, "labels[]": ["express", "P1", "pack"]}) or {}
    return "created", r.get("number", 0)

def _body(id, m, now):
    since = m.get("since") or now
    return (f"System health (#1068): metric {id} ({_label(id)}) is red: {m.get('v')} {_unit(id)}, red since {IT.fmt(since)} Israel time. "
            f"No automatic fix exists for it (or it ran and did not help). Find the cause and fix it once. Evidence: the local health store "
            f"(.runs/health/metrics.jsonl); no play data.")

def _verify_s(id): return SLOW_VERIFY_S if id in SLOW else VERIFY_S

def _try(st, id, actions, env, now, log):
    """Run the A action of `id` if the rule is allowed now. -> ('ran', (ok, text)) | ('wait', None) | ('none', None)."""
    fn = actions.get(id)
    if not fn: return "none", None
    rule = ACTION_NAME.get(id, id); la = st.setdefault("last_action", {})
    if now - la.get(rule, 0) < ACTION_EVERY_S: return "wait", None
    try: ok, text = fn({**env, "st": st.setdefault("env", {}), "now": now})
    except Exception as e: ok, text = False, f"error {e!r}"[:150]
    la[rule] = now
    if ok: log(id, rule, text)
    return "ran", (ok, text)

def ladder(st, ms, now, actions, filer, env=None, log=lambda *a: None, **_):
    """One pass over the metrics. st = act.json; ms = state.json `metrics`; actions = {id: fn(env) -> (ok, text)}; filer(id, title, body) -> (how, n)."""
    env = env or {}; L = st.setdefault("ladder", {}); st["issues_new"] = [t for t in st.get("issues_new") or [] if now - t < DAY]
    def logger(id, rule, text): log(id, rule, text)
    for id, m in ms.items():
        l = L.get(id); c = m.get("c")
        if c in ("g", "y"):
            if l and l.get("stage") in ("acted", "retry_wait", "retried") and l.get("tries"):
                st.setdefault("fixed", []).append({"id": id, "ts": now, "action": l["tries"][-1].get("action")}); st["fixed"] = [f for f in st["fixed"] if now - f["ts"] < 7 * DAY]
            L.pop(id, None); continue
        if c != "r" or id in LADDER_SKIP: continue
        if l is None:
            kind, res = _try(st, id, actions, env, now, logger)
            if kind == "wait": continue
            if kind == "ran" and res[0]:
                L[id] = {"stage": "acted", "tries": [{"at": now, "action": ACTION_NAME.get(id, id), "result": res[1]}], "verify_at": now + _verify_s(id)}; continue
            L[id] = l = {"stage": "none", "tries": []}
            if res: l["note"] = res[1]
        elif l["stage"] == "acted" and now >= l["verify_at"]:
            l["stage"], l["retry_at"] = "retry_wait", l["tries"][0]["at"] + RETRY_S; continue
        elif l["stage"] == "retry_wait" and now >= l["retry_at"]:
            kind, res = _try(st, id, actions, env, now, logger)
            if kind == "ran":
                l["tries"].append({"at": now, "action": ACTION_NAME.get(id, id), "result": res[1]})
                l["stage"], l["verify_at"] = ("retried", now + _verify_s(id)) if res[0] else ("failed", now)
            continue
        elif l["stage"] == "retried" and now >= l["verify_at"]:
            l["stage"] = "failed"; continue
        if l["stage"] in ("none", "unfiled"):                         # no A path (or none worked here): ONE express issue
            if len(st["issues_new"]) >= NEW_ISSUES_PER_DAY: l["stage"] = "unfiled"; continue
            try:
                how, n = filer(id, f"Health: {id} {_label(id)}"[:90], _body(id, m, now))
                if how in ("created", "reopened"): st["issues_new"].append(now)
                l["stage"], l["issue"] = "filed", n
            except Exception as e: l["stage"] = "unfiled"; l["error"] = repr(e)[:120]
    return st

# ---------- H7: the missing A actions (each: once per hour by the ladder, logged, never on a Tier R path) ----------
def _runs(env, name, **want):
    return [r for r in env.get("runs") or [] if r.get("name") == name and all(r.get(k) == v for k, v in want.items())]

def _once(env, key, now_s=None):
    done = env["st"].setdefault("reran", {})
    if key in done: return False
    done[key] = env["now"]; env["st"]["reran"] = dict(list(done.items())[-200:]); return True

def _tier_r_branches(env):
    return {p.get("headRefName") for p in (env.get("cache") or {}).get("prs") or [] if H.labels(p) & H.OWNER_ONLY}

def a_rerun_main(env):
    """Q3: the newest `tests` run on main failed -> rerun its failed jobs ONCE (attempt 1 only)."""
    r = next((r for r in _runs(env, H.TEST_WORKFLOW, head_branch="main") if r.get("conclusion") == "failure"), None)
    if not r or (r.get("run_attempt") or 1) >= 2: return False, "no first-attempt failed run on main"
    if not _once(env, f"run:{r['id']}"): return False, f"run {r['id']} was already re-run"
    env["gh"](f"repos/{env['repo']}/actions/runs/{r['id']}/rerun-failed-jobs", "POST"); return True, f"rerun-failed-jobs of run {r['id']}"

def a_rerun_pr(env):
    """Q2: a failed `tests` run of a PR -> rerun its failed jobs once per PR; never a PR held for the owner (Tier R) or one we cannot place."""
    known = {p.get("headRefName") for p in (env.get("cache") or {}).get("prs") or []}; tier = _tier_r_branches(env)
    for r in _runs(env, H.TEST_WORKFLOW, event="pull_request"):
        b = r.get("head_branch")
        if r.get("conclusion") != "failure" or (r.get("run_attempt") or 1) >= 2 or b in tier or b not in known: continue
        if _once(env, f"run:{r['id']}"):
            env["gh"](f"repos/{env['repo']}/actions/runs/{r['id']}/rerun-failed-jobs", "POST"); return True, f"rerun-failed-jobs of run {r['id']} ({b})"
    return False, "no re-runnable failed PR run"

def a_rerun_deploy(env, green=False):
    """Q8: the newest failed or cancelled deploy run -> rerun once. G1 (site down): rerun the newest green deploy once."""
    want = ("success",) if green else ("failure", "cancelled")
    r = next((r for r in _runs(env, H.DEPLOY_WORKFLOW) if r.get("conclusion") in want and (green or (r.get("run_attempt") or 1) < 2)), None)
    if not r: return False, "no deploy run to re-run"
    if not _once(env, f"run:{r['id']}"): return False, f"deploy run {r['id']} was already re-run"
    env["gh"](f"repos/{env['repo']}/actions/runs/{r['id']}/rerun", "POST"); return True, f"rerun of deploy run {r['id']}"

def a_dispatch_deploy(env):
    """G2 (game commit not deployed) and G3 (audio missing): dispatch the deploy workflow once; its `pregen` job is the voice pregen."""
    if env["now"] - env["st"].get("dispatch_at", 0) < HOUR: return False, "deploy workflow already dispatched this hour"
    env["st"]["dispatch_at"] = env["now"]
    env["gh"](f"repos/{env['repo']}/actions/workflows/{H.DEPLOY_WORKFLOW}.yml/dispatches", "POST", {"ref": "main"}); return True, "dispatched the deploy workflow"

def a_start_pass(env):
    """I2: no runner pass for too long while work is ready -> start ONE pass through the normal entry (it takes the pass lock; never kills)."""
    return True, "started one runner pass: " + str((env.get("start_pass") or _start_pass)())

def _start_pass():
    subprocess.Popen([sys.executable, str(HERE / "runner.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
    return "started"

def a_quarantine(env):
    """Q6: a flaky suite (failed on attempt 1, passed on attempt 2) -> ONE PR (1 per day) that adds its name to quarantine.txt, with a showstopper
    issue. Touches only that file; never edits the test."""
    if env["now"] - env["st"].get("quarantine_at", 0) < DAY: return False, "1 quarantine PR per day"
    gh, repo = env["gh"], env["repo"]
    run = next((r for r in _runs(env, H.TEST_WORKFLOW) if (r.get("run_attempt") or 1) >= 2 and r.get("conclusion") == "success"), None)
    if not run: return False, "no flaky run found"
    jobs = (gh(f"repos/{repo}/actions/runs/{run['id']}/attempts/1/jobs") or {}).get("jobs") or []
    names = [re.sub(r"^.*: ", "", j.get("name", "")).strip() for j in jobs if j.get("conclusion") == "failure"]
    suite = next((n for n in names if n and n.lower() not in GENERIC_JOBS and re.fullmatch(r"[\w.\-]+", n)), None)
    if not suite: return False, "the flaky suite cannot be named from the failed jobs"
    cur = gh(f"repos/{repo}/contents/{QUARANTINE_FILE}") or {}
    text = base64.b64decode(cur.get("content", "") or "").decode("utf-8")
    if suite in text.split(): return False, f"{suite} is already quarantined"
    sha = ((gh(f"repos/{repo}/git/ref/heads/main") or {}).get("object") or {}).get("sha")
    br = "health/quarantine-" + re.sub(r"[^\w\-]", "-", suite)
    iss = gh(f"repos/{repo}/issues", "POST", {"title": f"Flaky suite {suite}: quarantined by system health (Q6)", "labels[]": ["P1", "pack"],
             "body": f"Suite {suite} failed on attempt 1 and passed on attempt 2 of the same commit. System health proposes to quarantine it (it then does not block a merge) until this issue is fixed. The test itself is not edited."}) or {}
    gh(f"repos/{repo}/git/refs", "POST", {"ref": f"refs/heads/{br}", "sha": sha})
    gh(f"repos/{repo}/contents/{QUARANTINE_FILE}", "PUT", {"message": f"Quarantine flaky suite {suite} (health Q6)", "branch": br, "sha": cur.get("sha", ""),
       "content": base64.b64encode((text + ("" if text.endswith("\n") or not text else "\n") + suite + "\n").encode("utf-8")).decode("ascii")})
    gh(f"repos/{repo}/pulls", "POST", {"title": f"Quarantine flaky suite {suite} (health Q6)", "head": br, "base": "main",
       "body": f"Adds `{suite}` to {QUARANTINE_FILE} (only that file).\n\nFixes #{iss.get('number', 0)}"})
    env["st"]["quarantine_at"] = env["now"]; return True, f"quarantine PR for {suite}"

def _observe(name):
    return lambda env: (True, f"handled by its own mechanism ({name})")

def default_actions():
    """{metric: fn(env) -> (ok, text)}. The ones that already exist act by themselves (#1067, #1057, #365, #890, `conflicts_tick`, `review_gap_tick`):
    here they are only wired into the ladder as observers, so a fix that does not work is retried once and then reported."""
    a = {"Q3": a_rerun_main, "Q2": a_rerun_pr, "Q8": a_rerun_deploy, "G1": lambda e: a_rerun_deploy(e, green=True), "G2": a_dispatch_deploy,
         "G3": a_dispatch_deploy, "Q6": a_quarantine, "I2": a_start_pass}
    for id in ("C3", "S1", "S2", "S3", "I1", "I3"): a[id] = _observe(ACTION_NAME[id])
    return a

# ---------- H8: the card ----------
def ago_he(s):
    s = max(0, int(s))
    if s < 60: return "פחות מדקה"
    if s < 120: return "דקה"
    if s < HOUR: return f"{s // 60} דקות"
    if s < 2 * HOUR: return "שעה"
    if s < DAY: return f"{s // HOUR} שעות"
    return "יום" if s < 2 * DAY else f"{s // DAY} ימים"

def stale_line(at, now): return STALE_TEXT if now - at > STALE_S else None

def build_card(ms, st, now):
    """health.json for the console card: one big word, 'N מתוך M תקינים', the red list with the action state, self-fixes in 24 h. <= 10 KB."""
    real = {k: m for k, m in ms.items() if m.get("c") in ("g", "y", "r")}
    ov = H.overall([m["c"] for m in real.values()])
    word = "יש בעיות" if ov in ("y", "r") else "הכל תקין" if ov == "g" else "אין נתונים"
    L = st.get("ladder") or {}
    state = lambda id: "מתקן" if (L.get(id) or {}).get("stage") in ("acted", "retry_wait", "retried") else "נפתחה משימה" if (L.get(id) or {}).get("stage") == "filed" else "צריך אותך"
    reds = [{"id": k, "label": _label(k), "v": m.get("v"), "state": state(k)} for k, m in sorted(real.items()) if m["c"] == "r"]
    card = {"project": "health", "word": word, "overall": ov, "counts": f"{sum(1 for m in real.values() if m['c'] == 'g')} מתוך {len(real)} תקינים",
            "yellow": sum(1 for m in real.values() if m["c"] == "y"), "fixes_24h": sum(1 for f in st.get("fixed") or [] if now - f["ts"] < DAY),
            "at": int(now), "stale_after_s": STALE_S, "stale_text": STALE_TEXT, "reds": reds}
    while len(json.dumps(card, ensure_ascii=False).encode("utf-8")) > CARD_MAX and card["reds"]:
        card["reds"] = card["reds"][:max(0, len(card["reds"]) * 3 // 4 - 1)]; card["more_reds"] = len(reds) - len(card["reds"])
    return card

def push_card(card, now, cs, conf, http, enabled=False, repo=""):
    """Push through the console state push (#888 part A): only when the card changed or every 10 min, with the push key. -> None (off / no console),
    True (pushed), False (failed: retried next tick). Off by default (`health_card_push`) until the Worker side of #888 exists."""
    if not enabled or not conf or not conf.get("url") or not conf.get("push_key"): return None
    digest = hashlib.sha1(json.dumps({k: v for k, v in card.items() if k != "at"}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    if digest == cs.get("digest") and now - cs.get("pushed_at", 0) < PUSH_EVERY_S: return None
    code, _ = http("POST", conf["url"].rstrip("/") + "/api/console/state", conf["push_key"], {"project": "health", "repo": repo, "json": card, "at": int(now) * 1000})
    if code != 200: return False
    cs["digest"], cs["pushed_at"] = digest, now
    return True

# ---------- H8: the daily line (08:00 Israel) ----------
def il_offset(t): return IT.offset_hours(t)
def il_day(t): return IT.now_il(t).strftime("%Y-%m-%d")
def daily_due(now, st):
    n = IT.now_il(now)
    return n.hour >= 8 and st.get("daily_day") != il_day(now)

def _med_window(rows, id, lo, hi):
    xs = [r["p50"] for r in rows if r.get("id") == id and lo <= r.get("hour", 0) < hi]
    return statistics.median(xs) if xs else None

def daily_line(ms, st, now, d):
    """ONE paragraph: overall colour, merges per hour and issue-to-merge time vs yesterday, what fixed itself, what is red now. No play data."""
    real = {k: m for k, m in ms.items() if m.get("c") in ("g", "y", "r")}
    ov = H.overall([m["c"] for m in real.values()])
    parts = ["בריאות המערכת: " + ("יש בעיות" if ov in ("y", "r") else "הכל תקין" if ov == "g" else "אין נתונים")]
    rows = H.read_rows(Path(d) / "rollup.jsonl")
    for id, name, unit in (("T1", "מיזוגים לשעה", ""), ("F4", "משימה עד מיזוג", " דק'")):
        a, b = _med_window(rows, id, now - DAY, now + HOUR), _med_window(rows, id, now - 2 * DAY, now - DAY)
        if a is not None: parts.append(f"{id} {name}: {a:.1f}{unit}" + (f" (אתמול {b:.1f}{unit})" if b is not None else ""))
    fx = [f for f in st.get("fixed") or [] if now - f["ts"] < DAY]
    parts.append(f"תוקנו לבד: {len(fx)}" + (" (" + ", ".join(f"{f['id']} {f.get('action')}" for f in fx[-5:]) + ")" if fx else ""))
    reds = sorted(k for k, m in real.items() if m["c"] == "r")
    parts.append("אדום עכשיו: " + (", ".join(reds) if reds else "אין"))
    return ". ".join(parts) + "."

# ---------- the entry the watchdog calls ----------
def _gh_rest(path, method="GET", fields=None):
    import runner as R
    cmd = ["gh", "api"] + (["-X", method] if method != "GET" else []) + [path]
    for k, v in (fields or {}).items():
        for x in (v if isinstance(v, list) else [v]): cmd += ["-f", f"{k}={x}"]
    rc, out = R.run(cmd, timeout=60)
    if rc: raise RuntimeError((out or "")[:150])
    return json.loads(out) if (out or "").strip() else {}

def run(now=None, runs=None, gh=None, alarm=None, http=None, conf=None, cache=None, start_pass=None, filer=None, daily=None, push_enabled=None, repo=None):
    """One pass after a health tick. Never raises; each part is isolated (a failing alarm or push never stops the ladder or the card)."""
    now = int(time.time() if now is None else now)
    d = adir(runs); hs = H.load_state(d); ms = hs.get("metrics") or {}
    if not ms: return None
    st = load_act(d); out = {}
    def part(name, fn):
        try: out[name] = fn()
        except Exception as e: out[name] = "error " + repr(e)[:100]
    if repo is None:
        try: import runner as R; repo = R.REPO
        except Exception: repo = ""
    if cache is None:
        try: import ghcache; cache = ghcache.load()
        except Exception: cache = None
    gh = gh or _gh_rest
    if alarm is None:
        import alerts
        alarm = lambda rule, subject, text, **kw: alerts.raise_alarm(rule, subject, text)
    def p_ladder():
        if st.get("seen") == hs.get("last"): return "same tick"
        st["seen"] = hs.get("last")
        env = {"gh": gh, "runs": (hs.get("track") or {}).get("runs") or [], "cache": cache or {}, "repo": repo, "start_pass": start_pass}
        ladder(st, ms, now, default_actions(), filer or (lambda id, title, body: file_express(id, title, body, gh, repo)), env,
               log=lambda id, rule, text: actions_log(d, now, id, rule, text))
        return "ok"
    def p_alarm(): alarm_reds(st, ms, now, alarm); return "ok"
    def p_card():
        card = build_card(ms, st, now); (d / "card.json").write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
        if push_enabled is None:
            try: import runner as R; en = bool(R.CFG.get("health_card_push", False))
            except Exception: en = False
        else: en = push_enabled
        if conf is None:
            try: import console_mirror as CM; c = CM.conf()
            except Exception: c = None
        else: c = conf
        r = push_card(card, now, st.setdefault("card_push", {}), c, http or __import__("console_mirror").http, en, repo)
        return "ok" if r in (None, True) else "push failed"
    def p_daily():
        if not daily_due(now, st): return "not due"
        text = daily_line(ms, st, now, d)
        (d / "daily.txt").write_text(text + "\n", encoding="utf-8")
        (daily or (lambda t: alarm("HEALTH-DAILY", il_day(now), t, info=True)))(text)
        st["daily_day"] = il_day(now); return "sent"
    for name, fn in (("ladder", p_ladder), ("alarm", p_alarm), ("card", p_card), ("daily", p_daily)): part(name, fn)
    try: save_act(d, st)
    except OSError: pass
    return out

if __name__ == "__main__":
    print(__doc__.splitlines()[0]); sys.exit(2)

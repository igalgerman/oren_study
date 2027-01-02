"""#1223 System health build 2 (H5-H8 of docs/design/1068-system-health.md): the red alarm, the healing ladder, the missing A actions, the
'system OK' card and the daily line. Zero Claude tokens, no LLM, no play data (#786). It only reads what health.py already measured
(.runs/health/state.json) and acts through ONE ladder per red metric (design section 6):
  1. red and an A action exists -> run it once (1 per rule per hour), look again after verify_min (10; 30 for deploys);
  2. still red -> ONE retry after 1 hour; failed twice -> stop, ONE notice naming both attempts, silent until green;
  3. red and no A action -> ONE express issue (open and closed searched first, at most 3 new a day, no play data).
Never: bypass a check, kill a process by pattern, edit permissions, merge anything (only the runner merges, #636), touch game code.
State: .runs/health/act.json (ladder, last actions, self-fixes, caps); .runs/health/actions.log (`time metric action result`);
.runs/health/card.json (<= 10 KB, the Hebrew card); .runs/health/daily.txt (the 08:00 Israel line). Called by watchdog `health_tick` after each health pass."""
import hashlib, json, re, statistics, subprocess, sys, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import no_lane as NL
import console_mirror as CM
import console_state as CS
import health as H
import israel_time as IT
import hygiene_flags as HF      # #4343 part 1B: flag `health` ("off" = today's behaviour)
import still_true as ST

HOUR, DAY = 3600, 86400
VERIFY_S, SLOW_VERIFY_S, SLOW = 600, 1800, {"Q8", "G1", "G2", "G3"}
RETRY_S, ACTION_EVERY_S = HOUR, HOUR              # one retry 1 hour after the first attempt; one auto-fix per rule per hour
NEW_ISSUES_PER_DAY = 3
LADDER_SKIP = {"O1", "O2", "C4", "C5", "Q7", "I5", "T2"}    # owner-only, shown-only, or with their own alarm/mechanism (design section 3): never a second one
QUIET = ("acted", "retry_wait", "retried", "filed", "waiting")         # an action is working, an issue is filed, or a closed one waits out its window (#4037): no notice
PUSH_EVERY_S, STALE_S, CARD_MAX = 600, 1800, 10 * 1024
STALE_TEXT = "ישן: אולי המחשב כבוי"
OBSERVERS = ("C3", "S1", "S2", "S3", "I1", "I3")          # their own mechanism acts and alarms (#1067, #1057, #365, #890 ...): never a HEALTH notice (design section 10)
NOTICE_SILENT_S = DAY                                     # one notice per ladder episode, then silent 24 h unless green and red again (design 6.3)

ACTION_NAME = {"Q3": "rerun-tests", "Q2": "rerun-tests", "Q8": "rerun-deploy", "G1": "rerun-deploy", "G2": "dispatch-deploy", "G3": "dispatch-deploy",
               "I2": "start-pass", "C3": "pass_lock_tick", "S1": "cloud-nudge", "S2": "review_gap_tick",
               "S3": "conflicts_tick", "I1": "beatcheck", "I3": "control_health"}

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

# ---------- H5: the red alarm (one console notice per episode) ----------
def alarm_reds(st, ms, now, alarm):
    """Red metrics only (yellow is on the card, grey never). No notice while a ladder action is working or an issue is filed; only when the
    ladder ended (failed twice, or could not file), except G1, which alarms as soon as it turns red. ONE notice per red episode, then silent for 24 h (design 6.3); green (or yellow) and red
    again is a new episode. Never for metrics with their own alarm (LADDER_SKIP) or own mechanism (OBSERVERS, design section 10).
    `alarm(rule, subject, text)` = watchdog.alarm (rule HEALTH goes the console-notice path, #872)."""
    al = st.setdefault("alarmed", {})
    for id, m in ms.items():
        if m.get("c") != "r":
            if m.get("c") in ("g", "y"): al.pop(id, None)
            continue
        if id in LADDER_SKIP or id in OBSERVERS: continue
        # #6240: the outage cleared at the 00:00 UTC reset, consistent with the daily Workers request limit.
        # Cloudflare analytics did not confirm the cause. Alert even if a deploy rerun or a closed issue delays the ladder.
        l = {} if id == "G1" else (st.get("ladder") or {}).get(id) or {}
        if l.get("stage") in QUIET: continue
        e = al.setdefault(id, {"at": 0})
        if e["at"] and now - e["at"] < NOTICE_SILENT_S: continue
        what = ""
        if l.get("tries"): what = "; the automatic fix failed twice: " + " / ".join(f"{t.get('action')}: {t.get('result')}" for t in l["tries"])
        elif l.get("stage") == "unfiled": what = "; the express issue could not be filed: " + (l.get("error") or "reason unknown")
        alarm("HEALTH", id, f"HEALTH RED {id} {_label(id)}: {m.get('v')} {_unit(id)}{what}" + ("; still red after 24 h" if e["at"] else ""))
        e["at"] = now

# ---------- #6750: the open task that handles a red check which never files its own ----------
NEVER_FILED = LADDER_SKIP | set(OBSERVERS)

def handling_task(id, ca, now, *, s2_ages=None):
    """-> the open task that handles the red check `id`. S2 prefers the task of the oldest PR it counts. Otherwise, use an open task whose title names the check
    ('(C5)' or 'Health: C5 '), never a `later` one or a rolling list. None = no open task."""
    opened = {i.get("number"): i for i in ca.get("open") or [] if not H.labels(i) & {"later", NL.LIST}}
    if id == "S2":
        import conflicts
        ages = H.s2_ages(ca, now) if s2_ages is None else s2_ages
        n = conflicts.issue_of(max(ages, key=lambda a: a[0])[1]) if ages else None
        if n in opened: return n
    named = re.compile(rf"\({id}\)|^Health( regression)?: {id} ")
    return min((n for n, i in opened.items() if named.search(str(i.get("title") or ""))), default=None)

def name_handlers(st, ms, ca, now, alarm):
    """st['handlers'] = {id: task | None} for the red never-filed checks (the card shows it). No open task = ONE alarm per red episode, to the orchestrator.
    A list that is missing, old or cut short says nothing about 'no task': the last answer stays, nobody is told."""
    tasks = st.setdefault("handlers", {}); told = st.setdefault("no_task_told", {})
    for id, m in ms.items():
        if id not in NEVER_FILED: continue
        if m.get("c") in ("g", "y"): tasks.pop(id, None); told.pop(id, None)
        if m.get("c") != "r" or not ca.get("open") or H.cache_stale(ca, now): continue
        s2_ages = H.s2_ages(ca, now) if id == "S2" else None
        n = handling_task(id, ca, now, s2_ages=s2_ages)
        if n is None and s2_ages == []:
            # The current PR list can reflect a merge before the health reading does.
            tasks.pop(id, None)
            told.pop(id, None)
            continue
        if n is None and not ca.get("open_complete", True): continue
        tasks[id] = n
        if n is not None: told.pop(id, None)
        elif id not in told:
            from alerts import ACTED
            outcome = alarm("HEALTH-NO-TASK", id, f"HEALTH-NO-TASK {id} {_label(id)}: red and no open task handles it. Who must act: the orchestrator: open one (title with '({id})') or fix the cause.")
            if outcome in (*ACTED, "digested"): told[id] = now

# ---------- H6: the healing ladder ----------
def window_s(id):
    """#4037: the metric's own window in seconds, read from its label ('median 24 h', 'last 6 h', '7 days'); a label with no window = 1 hour."""
    m = re.search(r"(\d+)\s*(h|days?)\b", _label(id))
    return int(m[1]) * (HOUR if m[2] == "h" else DAY) if m else HOUR

ROLL_TITLE = "Health: rolling list of answered readings"

def reopen_rule(closed_at, since, reopened):
    """#4343 row 6, pure: a closed health issue and a metric that is red again -> 'reopen' | 'wait' | 'line'. 'line': it was reopened once already, so one line goes
    to the rolling health list instead. 'wait': the red started before the answer (closed_at), so it is the reading that was already answered; only evidence dated after the answer reopens."""
    if int(reopened or 0) >= 1: return "line"
    if closed_at is not None and since is not None and since <= closed_at: return "wait"
    return "reopen"

def rolling_line(gh, repo, id, n, text):
    """One dated line on the ONE rolling health list (created `rolling-list`, never worked). -> its number or 0."""
    q = urllib.parse.quote(f'repo:{repo} is:issue is:open in:title "{ROLL_TITLE}"')
    f = [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if i.get("title") == ROLL_TITLE]
    num = f[0]["number"] if f else (gh(f"repos/{repo}/issues", "POST", {"title": ROLL_TITLE, "labels[]": [NL.LIST, "creator:health"],
            "body": "Rolling list of health readings that were answered and came back (#4343): one line each, no reopen. Not a task."}) or {}).get("number", 0)
    if num: gh(f"repos/{repo}/issues/{num}/comments", "POST", {"body": f"- {IT.day()} {id}: red again after #{n} was answered ({str(text)[:120]})"})
    return num

def _titled(gh, repo, key, id):
    """Open and closed issues whose title starts with `<key><id> `."""
    q = urllib.parse.quote(f'repo:{repo} is:issue in:title "{key}{id} "')
    return [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if str(i.get("title", "")).startswith(f"{key}{id} ")]

def _reopen(gh, repo, n, now):
    """#5276: reopen, and drop every past `Due:` line (due.py reads it as overdue at once). A future one stays."""
    import due
    body = (gh(f"repos/{repo}/issues/{n}") or {}).get("body") or ""
    kept = "\n".join(l for l in body.split("\n") if not ((d := due.due_of(l)) and d[1] <= now))
    gh(f"repos/{repo}/issues/{n}", "PATCH", {"state": "open", **({"body": kept} if kept != body else {})})

def file_express(id, title, body, gh, repo, key="Health: ", labels=("express", "P1", "pack"), now=None, rule=None):
    """The `trends.act` rule: search open AND closed first; open -> comment, closed -> reopen + comment, none -> create. -> (how, number).
    #4037: a closed one is reopened only after the metric's own window has passed since it closed (the merged change cannot show in the metric earlier): -> ('wait', number).
    #4343 row 6: rule = {"since", "reopened": {issue: count}, "line": fn(id, n, text)} (production only; flag `health`): an answered reading does not reopen (-> 'wait'), one
    automatic reopen per issue, after that one line a day per metric in the rolling health list (-> 'line').
    #5276: one card per red metric: with an open `Health:` card, a `Health regression:` finding is a comment there.
    #5388: and the other way round: with an open `Health regression:` card, a red reading is a comment there (made express P1)."""
    now = time.time() if now is None else now
    if key != "Health: ":
        card = next((i for i in _titled(gh, repo, "Health: ", id) if str(i.get("state", "")).lower() == "open"), None)
        if card:
            gh(f"repos/{repo}/issues/{card['number']}/comments", "POST", {"body": body})
            return "commented", card["number"]
    found = _titled(gh, repo, key, id)
    if key == "Health: " and not any(str(i.get("state", "")).lower() == "open" for i in found):      # #5388: an open regression card takes the red reading
        card = next((i for i in _titled(gh, repo, "Health regression: ", id) if str(i.get("state", "")).lower() == "open"), None)
        if card:
            gh(f"repos/{repo}/issues/{card['number']}/labels", "POST", {"labels[]": ["express", "P1"]})     # red is as urgent as its own card would be
            gh(f"repos/{repo}/issues/{card['number']}/comments", "POST", {"body": body})
            return "commented", card["number"]
    found.sort(key=lambda i: (str(i.get("state", "")).lower() != "open", -int(i.get("number", 0))))      # an open one wins, else the newest closed
    if found:
        i = found[0]; n = i["number"]; closed = str(i.get("state", "")).lower() != "open"
        if closed and i.get("closed_at") and now - H.iso(i["closed_at"]) < window_s(id): return "wait", n
        if closed and rule and HF.on("health"):
            cnt = int((rule.get("reopened") or {}).get(str(n), 0)); act = reopen_rule(H.iso(i["closed_at"]) if i.get("closed_at") else None, rule.get("since"), cnt)
            if act == "wait": return "wait", n
            if act == "line":
                lined = rule.setdefault("lined", {})
                if lined.get(id) == IT.day(now): return "line", n      # one line per metric per day: the ladder comes back here on every health tick while the metric is red
                rule["line"](id, n, body); lined[id] = IT.day(now)
                import hygiene_log; hygiene_log.log_action("fold", n, "health_act", f"{id}: red again after an answer; one line in the rolling health list, no second reopen", {"issue": n, "metric": id})
                return "line", n
            rule.setdefault("reopened", {})[str(n)] = cnt + 1
        if closed: _reopen(gh, repo, n, now)
        gh(f"repos/{repo}/issues/{n}/comments", "POST", {"body": body})
        return ("reopened" if closed else "commented"), n
    labels = [*labels, *(l for l in ("ready-for-agent", "model:sonnet", "effort:medium") if l not in labels)]   # #3845: filed complete: lane (in `labels`), model, effort, ready
    if not re.search(r"^#{2,3}\s*Acceptance\b", body, re.M): body += "\n\n## Acceptance\n- The cause of the red metric is found and fixed, with a test or a check that shows it.\n- The metric turns green on its next reading."
    r = gh(f"repos/{repo}/issues", "POST", {"title": title, "body": body, "labels[]": [*labels, "creator:health"]}) or {}   # #4315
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
    try: ok, text = fn({**env, "st": st.setdefault("env", {}), "now": now, "log": log, "metric": id})
    except Exception as e: ok, text = False, f"error {e!r}"[:150]
    la[rule] = now
    if ok: log(id, rule, text)
    return "ran", (ok, text)

FILE_RETRY_S = 20                                                    # #1995: wait before the one retry of a failed filing

def ladder(st, ms, now, actions, filer, env=None, log=lambda *a: None, sleep=time.sleep):
    """One pass over the metrics. st = act.json; ms = state.json `metrics`; actions = {id: fn(env) -> (ok, text)}; filer(id, title, body) -> (how, n)."""
    env = env or {}; L = st.setdefault("ladder", {}); st["issues_new"] = [t for t in st.get("issues_new") or [] if now - t < DAY]
    for id, m in ms.items():
        l = L.get(id); c = m.get("c")
        if c in ("g", "y"):                                          # green = done (design 6.2); only green counts as fixed by itself
            if c == "g" and l and l.get("stage") in ("acted", "retry_wait", "retried") and l.get("tries"):
                st.setdefault("fixed", []).append({"id": id, "ts": now, "action": l["tries"][-1].get("action")}); st["fixed"] = [f for f in st["fixed"] if now - f["ts"] < 7 * DAY]
            L.pop(id, None); continue
        if c != "r" or id in LADDER_SKIP: continue
        if l is None:
            kind, res = _try(st, id, actions, env, now, log)
            if kind == "wait": continue
            if kind == "ran" and res[0]:
                L[id] = {"stage": "acted", "tries": [{"at": now, "action": ACTION_NAME.get(id, id), "result": res[1]}], "verify_at": now + _verify_s(id)}; continue
            L[id] = l = {"stage": "none", "tries": []}
            if res: l["note"] = res[1]
        elif l["stage"] == "acted" and now >= l["verify_at"]:
            l["stage"], l["retry_at"] = "retry_wait", l["tries"][0]["at"] + RETRY_S; continue
        elif l["stage"] == "retry_wait" and now >= l["retry_at"]:
            kind, res = _try(st, id, actions, env, now, log)
            if kind == "ran":
                l["tries"].append({"at": now, "action": ACTION_NAME.get(id, id), "result": res[1]})
                l["stage"], l["verify_at"] = ("retried", now + _verify_s(id)) if res[0] else ("failed", now)
            continue
        elif l["stage"] == "retried" and now >= l["verify_at"]:
            l["stage"] = "failed"; continue
        if l["stage"] == "filed" and l.get("issue") and env.get("issue_closed"):     # #3868: the filed issue was closed but the metric is still red -> back to the filer (search-first, window, daily cap)
            try:
                if env["issue_closed"](l["issue"]): l["stage"] = "waiting"
            except Exception: pass
        if l["stage"] in ("none", "unfiled", "waiting"):              # no A path (or none worked here): ONE express issue; #4037: waiting = a closed one inside its window, tried again next tick
            if env.get("still_true") and not ST.ready_after("health", {"c": c, "id": id}, passes=l.setdefault("sr", {}), key=id): continue   # #4343 row 6: not ready until the reading is still bad on a second read
            if len(st["issues_new"]) >= NEW_ISSUES_PER_DAY:
                l["stage"] = "unfiled"; l["error"] = f"daily cap of {NEW_ISSUES_PER_DAY} new health issues reached"; continue
            for attempt in (1, 2):                                   # #1995: one retry after a delay, then the next tick; the title search runs again, so no second issue
                try:
                    how, n = filer(id, f"Health: {id} {_label(id)}"[:90], _body(id, m, now))
                    if how in ("created", "reopened"): st["issues_new"].append(now)
                    l["stage"], l["issue"] = ("waiting" if how == "wait" else "filed"), n; l.pop("error", None); break
                except Exception as e:
                    if l["stage"] == "waiting": break                # #3657: a failed title search keeps a waiting metric waiting: no 'could not be filed' notice, next tick tries again
                    l["stage"] = "unfiled"; l["error"] = (str(e).strip().splitlines() or [repr(e)])[0][:200] or repr(e)[:200]
                    if attempt == 1: sleep(FILE_RETRY_S)
    return st

# ---------- H7: the missing A actions (each: once per hour by the ladder, logged, never on a Tier R path) ----------
def _runs(env, name, **want):
    return [r for r in env.get("runs") or [] if r.get("name") == name and all(r.get(k) == v for k, v in want.items())]

def _once(env, key):
    done = env["st"].setdefault("reran", {})
    if key in done: return False
    done[key] = env["now"]; env["st"]["reran"] = dict(list(done.items())[-200:]); return True

def _post_rerun(env, run_id, path, key):
    """#3914: send a rerun request. A refusal is logged (metric, run id, GitHub's reason) and NOT remembered as done; if the App token was
    refused, the same request is sent once more as the owner login (ghauth.OWNER). Raises when both are refused."""
    log = env.get("log") or (lambda *a: None); metric = env.get("metric", "?"); rule = ACTION_NAME.get(metric, "rerun")
    err = None
    for owner in (False, True):
        try:
            env["gh"](path, "POST", None, owner=True) if owner else env["gh"](path, "POST")
            return
        except Exception as e:
            err = e; why = (str(e).strip().splitlines() or [repr(e)])[0][:200]
            try: log(metric, rule, f"refused rerun of run {run_id}" + (" (as owner)" if owner else "") + f": {why}")
            except Exception: pass
    env["st"].get("reran", {}).pop(key, None)                    # a refused rerun is not done: the next allowed try sends it again
    raise err

def _tier_r_branches(env):
    return {p.get("headRefName") for p in (env.get("cache") or {}).get("prs") or [] if H.labels(p) & H.OWNER_ONLY}

def a_rerun_main(env):
    """Q3: the newest `tests` run on main failed -> rerun its failed jobs ONCE (attempt 1 only)."""
    r = next((r for r in _runs(env, H.TEST_WORKFLOW, head_branch="main") if r.get("conclusion") == "failure"), None)
    if not r or (r.get("run_attempt") or 1) >= 2: return False, "no first-attempt failed run on main"
    if not _once(env, f"run:{r['id']}"): return False, f"run {r['id']} was already re-run"
    _post_rerun(env, r["id"], f"repos/{env['repo']}/actions/runs/{r['id']}/rerun-failed-jobs", f"run:{r['id']}"); return True, f"rerun-failed-jobs of run {r['id']}"

def _pr_head(env, number):
    """#6547: the PR's current head sha, read now ('' = unreadable)."""
    try: return (env["gh"](f"repos/{env['repo']}/pulls/{number}") or {}).get("head", {}).get("sha") or ""
    except Exception: return ""

def a_rerun_pr(env):
    """Q2: a failed `tests` run of a PR's CURRENT head -> rerun its failed jobs once; never a PR held for the owner (Tier R) or one we cannot place.
    A run of an older commit is never run again (#6547: it cancels the new commit's run)."""
    known = {p.get("headRefName"): p.get("number") for p in (env.get("cache") or {}).get("prs") or []}; tier = _tier_r_branches(env); heads = {}
    for r in _runs(env, H.TEST_WORKFLOW, event="pull_request"):
        b = r.get("head_branch")
        if r.get("conclusion") != "failure" or (r.get("run_attempt") or 1) >= 2 or b in tier or b not in known: continue
        if f"run:{r['id']}" in env["st"].get("reran", {}): continue
        if b not in heads: heads[b] = _pr_head(env, known[b])
        if r.get("head_sha") != heads[b]: continue
        if _once(env, f"run:{r['id']}"):
            _post_rerun(env, r["id"], f"repos/{env['repo']}/actions/runs/{r['id']}/rerun-failed-jobs", f"run:{r['id']}"); return True, f"rerun-failed-jobs of run {r['id']} ({b})"
    return False, "no re-runnable failed PR run"

def a_rerun_deploy(env, green=False):
    """Q8: the newest failed or cancelled deploy run -> rerun once. G1 (site down): rerun the newest green deploy once."""
    want = ("success",) if green else ("failure", "cancelled")
    r = next((r for r in _runs(env, H.DEPLOY_WORKFLOW) if r.get("conclusion") in want and (green or (r.get("run_attempt") or 1) < 2)), None)
    if not r: return False, "no deploy run to re-run"
    if not _once(env, f"run:{r['id']}"): return False, f"deploy run {r['id']} was already re-run"
    _post_rerun(env, r["id"], f"repos/{env['repo']}/actions/runs/{r['id']}/rerun", f"run:{r['id']}"); return True, f"rerun of deploy run {r['id']}"

def a_dispatch_deploy(env):
    """G2 (game commit not deployed) and G3 (audio missing): dispatch the deploy workflow once; its `pregen` job is the voice pregen."""
    if env["now"] - env["st"].get("dispatch_at", 0) < HOUR: return False, "deploy workflow already dispatched this hour"
    env["st"]["dispatch_at"] = env["now"]
    env["gh"](f"repos/{env['repo']}/actions/workflows/{H.DEPLOY_WORKFLOW}.yml/dispatches", "POST", {"ref": "main"}); return True, "dispatched the deploy workflow"

SCREENS_WORKFLOW = "screens-nightly.yml"      # #1069 G8: the every-screen walk of the game (workflow_dispatch)

def a_rerun_screens(env):
    """#1069 game health S5: a screen that failed the every-screen walk -> dispatch the walk workflow once (the ladder allows one per hour)."""
    if env["now"] - env["st"].get("screens_at", 0) < HOUR: return False, "the screen walk was already dispatched this hour"
    if __import__("d1_meter_tick").cf_tests_resume_at(now=env["now"]): return False, "no screen walk: Cloudflare tests are stopped until the daily reset (#6247)"
    env["st"]["screens_at"] = env["now"]
    env["gh"](f"repos/{env['repo']}/actions/workflows/{SCREENS_WORKFLOW}/dispatches", "POST", {"ref": "main"}); return True, "dispatched the every-screen walk"

def a_start_pass(env):
    """I2: no runner pass for too long while work is ready -> start ONE pass through the normal entry (it takes the pass lock; never kills)."""
    return True, "started one runner pass: " + str((env.get("start_pass") or _start_pass)())

def _start_pass(runs=None, now=None, popen=None):
    """#3534: the start is recorded in pass_start.json (by 'health', no ready key), like the watchdog's own start: the pass it started counts for I2
    (before, only check_lanes wrote the record, so a fix that worked left I2 red). key [] = the watchdog's same-issues backoff never holds its next start."""
    if popen is None:
        __import__("testguard").popen("health_act._start_pass")   # #2802
        popen = subprocess.Popen
    popen([sys.executable, str(HERE / "runner.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True, creationflags=_runner().no_window())
    try:
        d = Path(runs) if runs else _runner().RUNS; d.mkdir(parents=True, exist_ok=True)
        (d / "pass_start.json").write_text(json.dumps({"ts": time.time() if now is None else now, "key": [], "by": "health"}), encoding="utf-8")
    except OSError: pass
    return "started"

def _observe(name):
    return lambda env: (True, f"handled by its own mechanism ({name})")

def default_actions():
    """{metric: fn(env) -> (ok, text)}. The ones that already exist act by themselves (#1067, #1057, #365, #890, `conflicts_tick`, `review_gap_tick`):
    here they are only wired into the ladder as observers, so a fix that does not work is retried once and then reported."""
    a = {"Q3": a_rerun_main, "Q2": a_rerun_pr, "Q8": a_rerun_deploy, "G1": lambda e: a_rerun_deploy(e, green=True), "G2": a_dispatch_deploy,
         "G3": a_dispatch_deploy, "I2": a_start_pass}           # Q6 (flaky suite) has no A here: it takes the express-issue path
    for id in OBSERVERS: a[id] = _observe(ACTION_NAME[id])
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
    state = lambda id: "מתקן" if (L.get(id) or {}).get("stage") in ("acted", "retry_wait", "retried") else "נפתחה משימה" if (L.get(id) or {}).get("stage") in ("filed", "waiting") else "צריך אותך"
    tasks = st.get("handlers") or {}      # #6750: `task` only when known; null = no open task
    reds = [{"id": k, "label": _label(k), "v": m.get("v"), "state": state(k), **({"task": tasks[k]} if k in tasks else {})} for k, m in sorted(real.items()) if m["c"] == "r"]
    card = {"project": "health", "word": word, "overall": ov, "counts": f"{sum(1 for m in real.values() if m['c'] == 'g')} מתוך {len(real)} תקינים",
            "yellow": sum(1 for m in real.values() if m["c"] == "y"), "fixes_24h": sum(1 for f in st.get("fixed") or [] if now - f["ts"] < DAY),
            "at": int(now), "stale_after_s": STALE_S, "stale_text": STALE_TEXT, "reds": reds}
    while len(json.dumps(card, ensure_ascii=False).encode("utf-8")) > CARD_MAX and card["reds"]:
        card["reds"] = card["reds"][:max(0, len(card["reds"]) * 3 // 4 - 1)]; card["more_reds"] = len(reds) - len(card["reds"])
    return card

def _runner():
    import runner as R      # lazy: runner imports this module's siblings
    return R

def push_card(card, now, cs, conf, http, enabled=False, repo=""):
    """Push through the console state push (#888 part A): only when the card changed or every 10 min, with the push key. -> None (off / no console),
    True (pushed), False (failed: retried next tick). Off by default (`health_card_push`) until the Worker side of #888 exists."""
    if not enabled or not conf or not conf.get("url") or not conf.get("push_key") or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""): return None   # #2709: the watchdog always passes the real repo; no fallback name
    digest = hashlib.sha1(json.dumps({k: v for k, v in card.items() if k != "at"}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    if digest == cs.get("digest") and now - cs.get("pushed_at", 0) < PUSH_EVERY_S: return None
    # the Worker reads the card from `state`, wants `repo` as owner/name and stamps the push time itself ('ישן' after 30 min, #1726)
    code, _ = CS.post(conf, {"project": "health", "repo": repo, "state": card}, http)
    if code != 200: return False
    cs["digest"], cs["pushed_at"] = digest, now
    return True

# ---------- H8: the daily line (08:00 Israel) ----------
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
    try:      # #2654: the owner workers' daily and weekly usage (owner_task.py keeps the line), numbers only
        import owner_task; ul = owner_task._load(owner_task.RUNS).get("usage_line")
        if ul: parts.append(ul)
    except Exception: pass
    try: parts.append(__import__("d1_meter_tick").health_line(now))      # #6442 rows read and written, percent of the daily limit
    except Exception: pass
    reds = sorted(k for k, m in real.items() if m["c"] == "r")
    parts.append("אדום עכשיו: " + (", ".join(reds) if reds else "אין"))
    try:
        import health_regress as HR
        parts.append("מגמות מאתמול: " + HR.daily_moves(rows, HR.default_dirs(), now))      # #1224 (H10, design 7.4)
    except Exception: pass
    try:
        import dot_noise, slack_io
        ss = slack_io._load_state(); parts.append(dot_noise.daily_line(ss, now))      # #2641 Dot chat: delivered vs suppressed lines today
        q = (ss.get("rt") or {}); parts.append(dot_noise.queue_status(q, now)["text"])
    except Exception: pass
    return ". ".join(parts) + "."

# ---------- the entry the watchdog calls ----------
def _gh_rest(path, method="GET", fields=None, owner=False):
    import runner as R, ghauth
    cmd = ["gh", "api"] + (["-X", method] if method != "GET" else []) + [path]
    for k, v in (fields or {}).items():
        for x in (v if isinstance(v, list) else [v]): cmd += ["-f", f"{k}={x}"]
    rc, out = R.run(cmd, timeout=60, env={ghauth.OWNER: "1"} if owner else None)
    if rc: raise RuntimeError(f"{' '.join(cmd[:4])} {path.split('?')[0]} rc={rc}: " + ((out or "").strip().splitlines() or ["no output"])[0][:150])
    return json.loads(out) if (out or "").strip() else {}

def run(now=None, runs=None, gh=None, alarm=None, http=None, conf=None, cache=None, start_pass=None, filer=None, daily=None, push_enabled=None, repo=None):
    """One pass after a health tick. Never raises; each part is isolated (a failing alarm or push never stops the ladder or the card)."""
    now = int(time.time() if now is None else now)
    d = H.hdir(runs); hs = H.load_state(d); ms = hs.get("metrics") or {}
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
        env = {"gh": gh, "runs": (hs.get("track") or {}).get("runs") or [], "cache": cache or {}, "repo": repo, "start_pass": start_pass,
               "issue_closed": lambda n: str((gh(f"repos/{repo}/issues/{n}") or {}).get("state", "open")).lower() == "closed", "still_true": filer is None}
        rule = lambda id: {"since": (ms.get(id) or {}).get("since") or now, "reopened": st.setdefault("reopened", {}), "lined": st.setdefault("lined", {}), "line": lambda i, n, t: rolling_line(gh, repo, i, n, t)}   # #4343 row 6
        ladder(st, ms, now, default_actions(), filer or (lambda id, title, body: file_express(id, title, body, gh, repo, rule=rule(id))), env,
               log=lambda id, rule, text: actions_log(d, now, id, rule, text))
        return "ok"
    def p_alarm(): alarm_reds(st, ms, now, alarm); return "ok"
    def p_handlers(): name_handlers(st, ms, cache or {}, now, alarm); return "ok"
    def p_card():
        card = build_card(ms, st, now); (d / "card.json").write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
        if push_enabled is None:
            try: import runner as R; en = bool(R.CFG.get("health_card_push", False))
            except Exception: en = False
        else: en = push_enabled
        if conf is None:
            try: c = CM.conf()
            except Exception: c = None
        else: c = conf
        r = push_card(card, now, st.setdefault("card_push", {}), c, http or CM.http, en, repo)
        return "ok" if r in (None, True) else "push failed"
    def p_daily():
        if not daily_due(now, st): return "not due"
        text = daily_line(ms, st, now, d)
        (d / "daily.txt").write_text(text + "\n", encoding="utf-8")
        (daily or (lambda t: alarm("HEALTH-DAILY", il_day(now), t, info=True)))(text)
        st["daily_day"] = il_day(now); return "sent"
    def p_regress():
        """#1224 (H9, H10, H12): hourly drift + step change; the revert of a bad merge is /undo."""
        import health_regress as HR
        rg = st.setdefault("regress_state", {})
        sha, cfg = HR.read_config()                                                         # fresh each tick (runner.CFG is read only at import)
        HR.track_config(rg, cfg, now, sha=sha)                                              # every call: a change is kept 24 h
        if rg.get("regress", {}).get("hour") == int(now - now % HOUR): return "same hour"
        prs = HR.merged_prs(H._git, cache, now)
        rd_ = Path(d).parent
        lv = None
        try: import budget; lv = budget.level(None, now)
        except Exception: pass
        info = {"budget": lv, "budget_prev": rg.get("budget_seen"), "plan_changed": "PLAN CHANGED" in json.dumps(hs.get("track", {}).get("usage_alarms") or H._json(rd_ / "usage_alarms.json") or {})}
        rg["budget_seen"] = lv or rg.get("budget_seen")
        ctx = {"config_changes": rg.get("cfg_changes") or [], "outside": HR.outside_signals(info, H.stats.read_events(rd_ / "stats.jsonl"), now),
               "load": (ms.get("I4") or {}).get("c") in ("y", "r")}
        out_ = HR.run(d, ms, rg, now, prs=prs, ctx=ctx, filer=HR.make_filer(gh, repo))
        return "ok" if not out_.get("errors") else "errors " + json.dumps(out_["errors"])[:100]
    def p_weekly():
        """#1224 (H13): the Sunday component line, after the daily line."""
        import health_score as HS
        line = HS.weekly(now, st.setdefault("weekly", {}), ms, H.read_rows(Path(d) / "rollup.jsonl"), HS.load_extra(runs))
        if not line: return "not due"
        (d / "weekly.txt").write_text(line + "\n", encoding="utf-8")
        (daily or (lambda t: alarm("HEALTH-WEEKLY", il_day(now), t, info=True)))(line)
        return "sent"
    for name, fn in (("ladder", p_ladder), ("alarm", p_alarm), ("handlers", p_handlers), ("card", p_card), ("daily", p_daily), ("regress", p_regress), ("weekly", p_weekly)): part(name, fn)
    try: save_act(d, st)
    except OSError: pass
    return out

if __name__ == "__main__":
    print(__doc__.splitlines()[0]); sys.exit(2)

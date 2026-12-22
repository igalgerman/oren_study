#!/usr/bin/env python3
"""#1069 game health (G11): the red alarm, the healing ladder and the filer wiring. ZERO tokens. Called by the watchdog step `game_health_tick` after the engine.
It reads ONLY ids and colours from HOME/game_health/state.json (`reds`: [{id, area, kind}], `since`): never an event, a number or a word from play (#786).
Same ladder and limits as #1068 (docs/design/1069-game-health.md section 6), one ladder per red (check id + area id):
  1. a red with an A action -> run it once (1 per rule per hour, logged), look again after 10 min (30 for slow checks);
  2. still red -> ONE retry after an hour; failed twice -> stop, ONE owner notice (check id, area id, both attempts), and the neutral issue is filed;
  3. a red with no A action -> ONE issue from the closed template (tools/game_health_file.py; tools/file.py searches open and closed first:
     open -> ONE neutral comment `<check> red again` (ids only) per red episode, closed -> reopen it + the same comment, anything else -> 'could not be filed');
     at most 3 new game-health issues a day and 3 confusion issues (K1-K4) a week: the rest wait (the weekly page shows them), nobody is alarmed;
  4. the owner is told only when it cannot be filed or there is nothing to file (a red with no area or kind).
Mirrors (S1 S2 N2: #1068 acts), the twin C3 (filed under S5) and E5 (shown only) never act. Back to green is not an alarm.
Never (tested): a force, a bypass of a check or gate, killing a process, settings or permissions, a merge, game code, main, a mission's difficulty or content."""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import health_act as HA
import stats

HOUR, DAY = 3600, 86400
VERIFY_S, SLOW_VERIFY_S, RETRY_S = 600, 1800, HOUR
SLOW = {"E3"}                                    # a deploy / pregen takes longer to show
SKIP = {"S1", "S2", "N2", "E5", "C3"}            # mirrors of #1068, shown only, and the twin of S5
CONFUSION = {"K1", "K2", "K3", "K4"}
CAP_DAY, CAP_CONF_WEEK = 3, 3
RULE = {"S5": "rerun-screens", "E3": "dispatch-pregen"}
HOME = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")

def default_actions():
    """The A actions of design section 6 (all reuse the #1068 mechanisms): rerun the screen walk once (S5), dispatch the deploy workflow's pregen job once (E3).
    Rerunning the last green deploy for a site that is down (S1) belongs to #1068 G1."""
    return {"S5": HA.a_rerun_screens, "E3": HA.a_dispatch_deploy}

def _verify_s(id): return SLOW_VERIFY_S if id in SLOW else VERIFY_S

def alarm_text(id, area, what):
    return f"game health {id} red" + (f" on {area}" if area else "") + (f"; {what}" if what else "")

def _file(c, st, now, filer, earlier=None, log=lambda *a: None):
    """-> 'filed' | 'waiting' (a cap) | 'held' (#3757) | 'error'. filer -> ('created' | 'reopened' | 'commented', number). An open duplicate gets a comment there, not
    a new issue, so it never uses the cap; a reopened one (a regression after a fix) counts like a new one (as #1068).
    #3757: a confusion red first looks for the earlier game-health issue of the same check and area, however old (`earlier(c)` -> None | {state, number, verdict, act}):
    closed and no / too little play since, or not red on the play since -> nothing is filed or reopened (one log line); closed and still red -> that issue is reopened, no new one."""
    conf = c["check"] in CONFUSION
    st["issues_new"] = [t for t in st.get("issues_new") or [] if now - t < DAY]
    st["conf_new"] = [t for t in st.get("conf_new") or [] if now - t < 7 * DAY]
    e = None
    if conf and earlier:
        try: e = earlier(c)
        except Exception: e = None                       # unreadable: as before (the filer's own duplicate check)
        if e and e["state"] == "closed" and e["verdict"] in ("none", "few", "ok"):
            log(c["check"], "held", f"earlier #{e['number']} closed, {e['verdict']} play since: nothing filed"); return "held"
    if len(st["issues_new"]) >= CAP_DAY or (conf and len(st["conf_new"]) >= CAP_CONF_WEEK): return "waiting"
    try: how, _ = e["act"]() if e else filer(c)
    except Exception: return "error"
    if how not in ("created", "reopened", "commented"): return "error"
    if how in ("created", "reopened"):
        st["issues_new"].append(now)
        if conf: st["conf_new"].append(now)
    return "filed"

def _notice(st, key, now, alarm, id, area, what):
    """ONE owner notice per red episode (green and red again is a new one)."""
    al = st.setdefault("alarmed", {})
    if key in al: return
    al[key] = now
    alarm("HEALTH", f"game:{key}", alarm_text(id, area, what))

def ladder(st, reds, now, actions, filer, alarm, since=None, env=None, log=lambda *a: None, earlier=None):
    """One pass. st = act.json; reds = [{id, area?, kind?}]; actions = {check id: fn(env) -> (ok, text)}; filer(conclusion) -> (how, ref); alarm = watchdog.alarm."""
    L, since, env = st.setdefault("ladder", {}), since or {}, env or {}
    now = int(now)
    live = {}
    for r in reds:
        if r["id"] not in SKIP: live[f"{r['id']}|{r.get('area') or '-'}"] = r
    for key in [k for k in L if k not in live]:                    # green (or yellow) = done; only an acted-on one counts as fixed
        l = L.pop(key); st.get("alarmed", {}).pop(key, None)
        if l.get("stage") in ("acted", "retry_wait", "retried") and l.get("tries"):
            st["fixed"] = [f for f in (st.get("fixed") or []) if now - f["ts"] < 7 * DAY] + [{"id": key.split("|")[0], "ts": now, "action": l["tries"][-1]["action"]}]
    for key, r in sorted(live.items()):
        id, area, kind = r["id"], r.get("area"), r.get("kind")
        l = L.get(key); fn = actions.get(id)
        def attempt():
            rule = RULE.get(id, id); la = st.setdefault("last_action", {})
            if now - la.get(rule, 0) < HOUR: return "wait", None
            try: ok, text = fn({**env, "st": st.setdefault("env", {}), "now": now})
            except Exception as e: ok, text = False, f"error {type(e).__name__}"
            la[rule] = now
            if ok: log(id, rule, text)
            return "ran", (ok, text)
        if l is None:
            if fn:
                k, res = attempt()
                if k == "wait": continue
                if res[0]: L[key] = {"stage": "acted", "tries": [{"at": now, "action": RULE.get(id, id), "result": res[1]}], "verify_at": now + _verify_s(id)}; continue
            L[key] = l = {"stage": "none", "tries": []}
        elif l["stage"] == "acted":
            if now >= l["verify_at"]: l["stage"], l["retry_at"] = "retry_wait", l["tries"][0]["at"] + RETRY_S
            continue
        elif l["stage"] == "retry_wait":
            if now >= l["retry_at"]:
                k, res = attempt()
                if k == "ran":
                    l["tries"].append({"at": now, "action": RULE.get(id, id), "result": res[1]})
                    l["stage"], l["verify_at"] = ("retried", now + _verify_s(id)) if res[0] else ("failed", now)
            if l["stage"] != "failed": continue
        elif l["stage"] == "retried":
            if now < l["verify_at"]: continue
            l["stage"] = "failed"
        if l["stage"] == "failed" and not l.get("done"):
            l["done"] = 1                                           # stop: the notice, then the neutral issue below
            _notice(st, key, now, alarm, id, area, "the automatic fix failed twice")
            l["stage"] = "none"
        if l["stage"] == "held" and now < l.get("recheck_at", 0): continue      # #3757: judged again after a day (more play may have come)
        if l["stage"] in ("none", "waiting", "unfiled", "held"):
            if not (area and kind):
                _notice(st, key, now, alarm, id, area, "no automatic action and nothing to file"); l["stage"] = "unfiled_noarea"; continue
            out = _file({"check": id, "area_id": area, "kind": kind, "since": since.get(key) or "0000-W00"}, st, now, filer, earlier, log)
            if out == "filed": l["stage"] = "filed"
            elif out == "held": l["stage"], l["recheck_at"] = "held", now + DAY
            elif out == "waiting": l["stage"] = "waiting"
            else: l["stage"] = "unfiled"; _notice(st, key, now, alarm, id, area, "the issue could not be filed")
    return st

def _load(p, default):
    try: v = json.loads(Path(p).read_text(encoding="utf-8")); return v if isinstance(v, type(default)) else default
    except (OSError, ValueError): return default

DUP = re.compile(r"duplicate of #(\d+) \((OPEN|CLOSED)\) in ([\w.\-]+/[\w.\-]+)")

def again_text(check, area):
    """The neutral comment on an existing game-health issue (ids only, #786)."""
    return f"Game health (#1069): {check} red again" + (f" on {area}" if area else "") + "."

def _reopen(gh, repo, n, c, closed):
    """Comment on (and when `closed`, reopen) the game-health issue n; ids only (#786)."""
    if closed:
        cur = gh(f"repos/{repo}/issues/{n}", "PATCH", {"state": "open"})      # the PATCH answer is the issue: its labels
        stats.mark_reopen(n)                                                  # #4213: red again is the filer's own reopen, not a regression for Q5
        names = {(x.get("name") if isinstance(x, dict) else x) for x in (cur.get("labels") or [])} if isinstance(cur, dict) else set()
        if "needs-triage" not in names:                                     # #4217: an issue still waiting for triage stays there, no skip to a worker
            gh(f"repos/{repo}/issues/{n}/labels", "POST", {"labels": ["ready-for-agent"]})   # #2028: back in the flow, not a regression for Q5
    gh(f"repos/{repo}/issues/{n}/comments", "POST", {"body": again_text(c["check"], c.get("area_id"))})
    return ("reopened" if closed else "commented"), n

def on_duplicate(c, err, gh):
    """tools/file.py rc 2 -> (how, number). Its stderr names the duplicate (`duplicate of #N (OPEN|CLOSED) in owner/repo`); anything else
    (argparse or a usage error also exit 2) raises, so the ladder reports 'could not be filed' instead of counting it as filed."""
    m = DUP.search(err or "")
    if not m: raise RuntimeError("tools/file.py exit 2 without a duplicate line")
    return _reopen(gh, m[3], int(m[1]), c, m[2] == "CLOSED")

MAX_PAGES = 100      # 10 000 issues: "however old" (#3757), the file.py duplicate check reads only the last 200

def find_earlier(gh, repo, check, area, pages=MAX_PAGES):
    """#3757: the newest game-health issue (open or closed, any age) for this check and area -> {number, state, closed_ms} or None.
    Any kind: the title is `Game health: <check> <area>: <task>`. Reads the issue list page by page by REST; a read that fails raises."""
    import datetime
    prefix = f"game health: {check} {area}:".lower(); best = None
    for page in range(1, pages + 1):
        got = gh(f"repos/{repo}/issues?state=all&per_page=100&page={page}")
        if not isinstance(got, list): raise RuntimeError("issue list unreadable")
        for i in got:
            if "pull_request" in i or not str(i.get("title", "")).strip().lower().startswith(prefix): continue
            if best is None or i["number"] > best["number"]:
                ms = None
                if i.get("closed_at"): ms = int(datetime.datetime.fromisoformat(i["closed_at"].replace("Z", "+00:00")).timestamp() * 1000)
                best = {"number": i["number"], "state": "closed" if str(i.get("state")).lower() == "closed" else "open", "closed_ms": ms}
        if len(got) < 100: break
    return best

def default_earlier(gh, repo, roll, now_ms, cfg=None):
    """#3757: earlier(c) for _file: finds the earlier issue and, when closed, judges the area on play since it closed (game_health.judge_since)."""
    import game_health as GH
    def earlier(c):
        if not repo: return None
        e = find_earlier(gh, repo, c["check"], c["area_id"])
        if not e: return None
        if e["state"] == "open": return {**e, "verdict": "open", "act": lambda: _reopen(gh, repo, e["number"], c, False)}
        v = GH.judge_since(roll, c["check"], c["area_id"], e["closed_ms"] or 0, now_ms, cfg)
        return {**e, "verdict": v, "act": lambda: _reopen(gh, repo, e["number"], c, True)}
    return earlier

def default_filer(gh=None):
    import game_health_file as F
    uni = F.load_universe(); gh = gh or HA._gh_rest
    def filer(c):
        out = F.file_all([c], uni, dry=False)
        if not out["issues"]: raise RuntimeError("not valid for the filer")
        f = out["filed"][0]
        if f["rc"] == 0: return "created", None
        if f["rc"] == 2: return on_duplicate(c, f.get("err", ""), gh)
        raise RuntimeError("filer failed")
    return filer

def run(now=None, home=None, alarm=None, filer=None, actions=None, gh=None, repo=None):
    """One ladder pass on the state the engine just wrote. Never raises. -> {ok, ...}."""
    now = int(time.time() if now is None else now)
    d = Path(home or HOME) / "game_health"
    try:
        state = _load(d / "state.json", {})
        if "reds" not in state: return {"ok": False, "skipped": "no state"}
        st = _load(d / "act.json", {})
        if alarm is None:
            import alerts
            alarm = lambda rule, subject, text, **kw: alerts.raise_alarm(rule, subject, text)
        if repo is None:
            try: import health; repo = health._game_repo() or ""
            except Exception: repo = ""
        if gh is None: gh = HA._gh_rest
        def log(id, rule, text):
            with open(d / "actions.log", "a", encoding="utf-8", newline="\n") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))} {id} {rule} {' '.join(str(text).split())[:200]}\n")
        earlier = None
        try:
            import game_health as GH, game_health_sessions as GS
            earlier = default_earlier(gh, repo, GS.read_rows(d / "rollup.jsonl"), now * 1000, GH.load_cfg())      # #3757
        except Exception: earlier = None
        ladder(st, state["reds"], now, default_actions() if actions is None else actions, filer or default_filer(gh), alarm,
               since=state.get("since") or {}, env={"gh": gh, "repo": repo}, log=log, earlier=earlier)
        (d / "act.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "reds": len(state["reds"])}
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}

if __name__ == "__main__":
    print(__doc__.splitlines()[0]); sys.exit(2)

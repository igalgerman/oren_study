#!/usr/bin/env python3
"""#3364 (part of #3315): the GO line before the deploy flip. Read-only: nothing here writes to GitHub or flips anything.
  python3 tools/split/deploy_flip.py --check [--game DIR]   prints every precondition and ends with `GO` or `NO-GO: <list>`; changes no switch (#6849: that command then asks a closed owner gate once)
Preconditions (the existing functions of deploy_flip.py, #1372, plus three): mirror lag 0; `tests` green on main in both repos; the last preview
comparison green for GAME's main; GAME's main passes the production deploy path (status `deploy-path`, #6803); no deploy running; DEPLOY_ENABLED readable in both repos, and the repo role allows write, for the login the flip uses (#5128);
no open cutover-blocking P0 issue in INFRA (#6270); no FAIL among the `cutover_watch.py` items of the last 24 h
(two items are left out: `merges`, GAME has no merges before the flip; and `budget`, a GitHub stall that ended says nothing about this hour, #6829);
enough GitHub calls left NOW for the flip and its way back, on both logins it uses, and no stall running (#6829; the flip itself checks this too).
The 24 h watch AFTER the flip keeps its own rule: there any stall since the flip still fails and restarts the day (cutover_watch.budget).
The watchdog step tick() records since when GO / NO-GO holds (.runs/deploy_go.json; `three_repos.py line` shows it) and, when GO has held
8 h with at least 3 mirrored merges (the owner's proof rule of 4 Dec), asks ONE owner question (Hebrew, one recommended slot) through owner_q.
No question while NO-GO, never a second one in the same GO period or while one is open. Running the flip and picking a date stay with the owner.
#4984: a NO-GO made only of passing states (deploy_flip.is_wait: tests still running for a new head, a deploy running, a mirror PR in flight,
one unreadable read) does not reset the GO clock for up to WAIT_MAX_S in a row (no question meanwhile); with merges every ~10 min and tests of
~9 min an hourly look almost always saw one, so the 8 h never filled. A real failure, or waiting longer than that, resets it as before."""
import json, logging, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guards as G

STATE = "deploy_go.json"
GO_HOLD_S, MIN_MERGES, DAY = 8 * 3600, 3, 24 * 3600
WAIT_MAX_S = 3 * 3600      # #4984: passing states longer than this in a row are a real NO-GO (each has its own shorter alarm: mirror lag 30 min, deploy 35 min)
WINDOW = "deploy-go"
# #6829: GitHub calls one flip can need at most, counted in deploy_flip.py: waiting 20 min (60 looks, about 14 App and 4 owner-login reads each), the deploy
# 30 min (90 looks, 2 App reads each), the switches and the way back about 20. So about 1,050 on the App and 260 on the owner login; the floor is twice the larger.
ROOM_MIN = 2100
CUTOVER_P0_ISSUES = (5314, 6260, 6240)  # #6270: end-to-end canary and live site outage

def state_path(runs=None): return Path(runs or G.runs_dir()) / STATE

def load(runs=None):
    try: d = json.loads(state_path(runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def record(go, now, runs=None):
    """Write the state: `since` moves only when GO / NO-GO changes. -> the state."""
    st = load(runs)
    if st.get("go") is not go or not st.get("since"): st = {"go": go, "since": now, "asked": st.get("asked", 0) if go is st.get("go") else 0}
    st.pop("wait_since", None); st.pop("wait", None)
    p = state_path(runs); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")
    return st

def open_p0(infra, run):
    """-> '' or the open cutover-blocking P0 issues and any read failures."""
    import deploy_flip as F
    blockers = []
    read_failures = []
    for number in CUTOVER_P0_ISSUES:
        issue = F._api(run, f"repos/{infra}/issues/{number}")
        if not isinstance(issue, dict) or issue.get("state") not in ("open", "closed") or not isinstance(issue.get("labels"), list):
            read_failures.append(f"cutover P0 issue #{number} in {infra} could not be read")
            continue
        if issue["state"] == "open" and any(label.get("name") == "P0" for label in issue["labels"]):
            blockers.append(f"#{number}")
    page = 1
    while True:
        issues = F._api(run, f"repos/{infra}/issues?state=open&labels=P0,creator%3Acanary&per_page=100&page={page}")
        if not isinstance(issues, list) or any(
            not isinstance(issue, dict) or type(issue.get("number")) is not int for issue in issues
        ):
            read_failures.append(f"open canary P0 issues in {infra} could not be read")
            break
        for issue in issues:
            number = f"#{issue['number']}"
            if "pull_request" not in issue and number not in blockers:
                blockers.append(number)
        if len(issues) < 100:
            break
        page += 1
    reasons = ["open P0 issue " + ", ".join(blockers)] if blockers else []
    return "; ".join(reasons + read_failures)


def read_rooms():
    """#6829: -> {login: calls left this hour | None unreadable} of the two logins the flip uses. `gh api rate_limit` is free."""
    import runner as R, ghauth, budget
    out = {}
    for who, env in (("App", None), ("owner login", {ghauth.OWNER: "1"})):
        core = (budget.login_reading(*R.run(["gh", "api", "rate_limit"], env=env)) or {}).get("core")
        out[who] = core[1] - core[0] if core else None
    return out

def github_room(rooms=None, now=None, runs=None):
    """#6829: -> '' or why GitHub cannot carry a flip now: a stall still running, or fewer than ROOM_MIN calls left on a login."""
    import cutover_watch as W
    now = time.time() if now is None else now
    try: st = json.loads((Path(runs or G.runs_dir()) / "gh_budget_watch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): st = None                      # the alarm never ran: the counts below decide
    bad = ["a GitHub budget stall is running"] if W.budget(st, now)[0] == W.FAIL else []
    try: left = (rooms or read_rooms)()
    except Exception as e: return f"the GitHub calls left could not be read ({type(e).__name__})"
    for who, n in left.items():
        if n is None: bad.append(f"the GitHub calls left of the {who} could not be read")
        elif n < ROOM_MIN: bad.append(f"only {n} GitHub calls left this hour on the {who}, the flip needs {ROOM_MIN}")
    return "; ".join(bad)

def watch_fails(watch, now):
    """-> '' or why: a FAIL among the cutover_watch items of the last 24 h, except `merges` and `budget` (github_room looks at now). `watch(start, now, final)` -> {item: (status, detail)}."""
    try: res = watch(now - DAY, now, False)
    except Exception as e: return f"the cutover watch items could not be read ({type(e).__name__})"
    bad = [f"{i} ({d})" for i, (s, d) in res.items() if s == "FAIL" and i not in ("merges", "budget")]
    return ("cutover watch FAIL: " + ", ".join(bad)) if bad else ""

def precondition_rows(infra, game, lag0, run, watch, now):
    """Read each precondition once. Rows carry its name, owning issue and current failure detail."""
    import deploy_flip as F
    return [
        ("mirror lag 0", "#854", "" if lag0() else "the mirror is not at lag 0 (#854)"),
        (f"tests green on main ({infra})", "#1372", F.tests_green(infra, run)),
        (f"tests green on main ({game})", "#1372", F.tests_green(game, run)),
        ("last preview comparison green", "#1372", F.preview_green(game, run)),
        ("the game's main can pass the production deploy path", "#6803", F.path_green(game, run)),
        ("no deploy running", "#1372", F.deploy_running(infra, run) or F.deploy_running(game, run)),
        ("deploy switch readable, and the role allows write, in both repos", "#5128",
         "; ".join(w for w in (F.switch_access(infra, run), F.switch_access(game, run)) if w)),
        ("no open cutover-blocking P0 issue", "#6270", open_p0(infra, run)),
        ("cutover watch, last 24 h", "#1380", watch_fails(watch, now)),
        ("GitHub calls left for the flip and its way back", "#6829", github_room(now=now)),
    ]

def _go_status(rows):
    bad = [detail for _, _, detail in rows if detail]
    return not bad, bad

def check(infra, game, lag0, run, watch, now=None):
    """-> (go, [failed preconditions], [printed lines ending with GO | NO-GO: ...]). Pure reads."""
    now = time.time() if now is None else now
    rows = precondition_rows(infra, game, lag0, run, watch, now)
    go, bad = _go_status(rows)
    lines = [f"{'ok  ' if not w else 'FAIL'} {n}" + (f": {w}" if w else "") for n, _, w in rows]
    return go, bad, lines + ["GO" if go else "NO-GO: " + "; ".join(bad)]

def main_check(infra, game, lag0, run, watch, now=None):
    go, _, lines = check(infra, game, lag0, run, watch, now); print("\n".join(lines)); return 0 if go else 1

def mirrored_since(game, since, run):
    """Mirror PRs (label `mirror`) merged in GAME since `since`. -> int, None when unreadable."""
    import deploy_flip as F, cutover_watch as W
    d = F._api(run, f"repos/{game}/pulls?state=closed&sort=updated&direction=desc&per_page=100")
    if not isinstance(d, list): return None
    return sum(1 for p in d if (W._t(p.get("merged_at")) or 0) >= since and any(l.get("name") == "mirror" for l in p.get("labels") or []))

def question(now):
    import israel_time as I
    from datetime import timedelta
    slot = (I.now_il(now) + timedelta(days=1)).strftime("%d.%m")
    return (f"QUESTION: ההעתקה מתנהלת תקין כבר 8 שעות לפחות (3 מיזוגים או יותר, כל הבדיקות ירוקות), ואפשר לעבור לאתר החדש בכל רגע. מתי להפעיל את המעבר? "
            f"אפשרויות: א) מחר {slot} בשעה 21:00 (מומלץ: הילד ישן, כמה דקות בלבד); ב) מועד אחר שתציין. Recommended: tomorrow {slot} 21:00. (#3364)")

def tick(infra, game, lag0, run, watch, ask, open_q, now=None, *, alarm=None):
    """Watchdog step. Records GO / NO-GO and asks the ONE owner question (see the module doc). Never raises. -> the state."""
    now = time.time() if now is None else now
    try:
        rows = precondition_rows(infra, game, lag0, run, watch, now)
        go, bad = _go_status(rows)
        if alarm is not None:
            import cutover_stall
            try:
                pending_rows = rows if not go and not G.load(now=now)["flipped"] else []
                cutover_stall.tick(G.runs_dir(), now, pending_rows, alarm)
            except Exception:
                logging.getLogger(__name__).exception("Cutover stall check failed")
        import deploy_flip as F
        st = load()
        if not go and st.get("go") and st.get("since") and all(F.is_wait(w) for w in bad):     # #4984: passing states keep the clock
            ws = st.get("wait_since") or now
            if now - ws < WAIT_MAX_S:
                st.update(wait_since=ws, wait="; ".join(bad)[:300]); state_path().write_text(json.dumps(st), encoding="utf-8")
                return st
        st = record(go, now)
        if not go or now - st["since"] < GO_HOLD_S or st.get("asked") == st["since"]: return st
        n = mirrored_since(game, st["since"], run)
        if n is None or n < MIN_MERGES or open_q(): return st
        ask(WINDOW, question(now))
        st["asked"] = st["since"]; state_path().write_text(json.dumps(st), encoding="utf-8")
        return st
    except Exception: return load()

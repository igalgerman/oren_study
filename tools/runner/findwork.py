"""#2005 find-work: the usage alarms (usage_alarms.py, #710) and the credit pace (credit_pace.py, #1868) only ALARM; this is what then looks for more work.
Trigger (pure, decide()): UNDERUSE, IDLE or BEHIND is active while fewer issues are ready than lanes are free (groom the backlog), OR the real credit spend of 24 h is
under 70 percent of the needed daily spend (balance / days to renewal, credit_pace.compute) (credit-lane jobs).
Action (tick(), watchdog `findwork_tick`): ONE grooming issue (ready-for-agent, filed by the caller through tools/file.py; none while an earlier one is still open) and, on the
credit path, the next credit-lane job is STARTED now through the caller's start function (credit_jobs.tick: read-only, inside its own per-run cap, a no-op when jobs are off,
the lane is busy or a job runs). ONE owner push says only what really happened (an issue filed, a job started, the USD estimate); nothing started = no push, never "queued".
At most once per 3 h (state .runs/findwork.json); a failed filing or a job that did not start retries after 15 min.
It only queues work: it sets no lane count and no spending cap, and the estimate never goes above the needed daily spend."""
import json, os, re, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
EVERY_S = 3 * 3600          # at most one find-work per 3 h
RETRY_S = 15 * 60           # a filing that failed is tried again after this
RULES = ("UNDERUSE", "IDLE", "BEHIND")
CREDIT_UNDER = 0.7          # credit spend of 24 h under this share of the needed daily spend = find credit-lane work
STATE = "findwork.json"

def usd_estimate(credit):
    """pure: the extra USD a day the credit lane may add = the gap to the needed daily spend (never above it, never negative)."""
    return round(max(0.0, float(credit.get("need_per_day") or 0) - float(credit.get("spent_24h") or 0)), 2)

GROOM_QUIET_S = 24 * 3600   # #4314: ticket_groom ran and found nothing within this time = no groom issue

def groom_skip(runs, now):
    """#4314: True when ticket_groom.py ran in the last 24 h and found nothing (its state file says `nothing`)."""
    try: d = json.loads((Path(runs or RUNS) / "ticket_groom.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    return isinstance(d, dict) and bool(d.get("nothing")) and 0 <= now - float(d.get("at", 0)) < GROOM_QUIET_S

def groom_close_ok(comments):
    """#4314: pure. A groom issue may close only when a comment has a line that names `ready` and lists issue numbers (`#123`); the runner's still-check refuses the close without it."""
    return any(re.search(r"(?i)ready", ln) and re.search(r"(?<![\w/&])#\d+\b", ln) for c in comments or [] for ln in str(c or "").splitlines())

def decide(alarms, live, credit, groom_open=False, owner_held=0):
    """pure: -> {'groom': bool, 'credit': bool, 'why': [...]} or None when there is nothing to find. live = (ready, busy, lanes) or None; credit = credit_pace.compute()."""
    why, groom, cred = [], False, False
    hit = [r for r in RULES if r in (alarms or ())]
    if owner_held > 0 and live and not groom_open and not hit:      # #3294: startable work is 0 only because owner cards hold the rest -> refill the backlog now, no usage alarm needed
        ready, busy, lanes = live
        if ready == 0 and lanes - busy > 0: groom = True; why.append(f"0 startable issues, {owner_held} held by owner cards, {lanes - busy} free lane(s)")
    if hit and live:
        ready, busy, lanes = live; free = max(0, lanes - busy)
        if ready < free and not groom_open: groom = True; why.append(f"{hit[0]} with {ready} ready issue(s) and {free} free lane(s)")
    need, spent = float(credit.get("need_per_day") or 0), float(credit.get("spent_24h") or 0)
    if credit.get("status") not in ("unknown", "expired", None) and need > 0 and spent < CREDIT_UNDER * need:
        cred = True; why.append(f"credit spend {spent:.2f} USD in 24 h is under {CREDIT_UNDER * 100:.0f}% of the {need:.2f} USD/day needed")
    return {"groom": groom, "credit": cred, "why": why} if groom or cred else None

def _state(runs):
    try: d = json.loads((Path(runs) / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(runs, st):
    try: Path(runs).mkdir(parents=True, exist_ok=True); (Path(runs) / STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

GROOM_PREFIX = "Find work: groom"

def is_groom_title(title):
    """#2734: True for the grooming task this module files (labels and comments only, no code, so DONE without a PR is a normal end)."""
    return str(title or "").startswith(GROOM_PREFIX)

HEALTH_PREFIX = "Health regression:"

def is_health_regression_with_finding(title, res):
    """#2738: True for a health-regression issue whose worker ended `RESULT: DONE <finding>` (a written reason) with no PR: the finding says the metric
    is as expected, so the orchestrator checks and closes it. The runner never closes it itself; a bare DONE has no finding and still blocks."""
    t = str(res or "").strip()
    if not str(title or "").startswith(HEALTH_PREFIX) or not t.startswith("RESULT: DONE"): return False
    return bool(t[len("RESULT: DONE"):].strip(" :-\t"))

def is_health_expected_no_pr(title, res):
    """#3657: a `Health:` issue whose worker ended `RESULT: DONE EXPECTED ...` (the reading is as designed) with no PR: the runner closes it, no STUCK line."""
    t = str(res or "").strip()
    return str(title or "").startswith("Health: ") and t.startswith("RESULT: DONE") and bool(re.match(r"[\s:-]*expected\b", t[len("RESULT: DONE"):], re.I))

NO_CHANGE = re.compile(r"[\s:,-]*(?:no\s+changes?\s+(?:is\s+|are\s+)?(?:needed|required|necessary)|nothing\s+(?:left\s+)?to\s+(?:change|do))\b[\s:.,;-]*", re.I)

def no_change_reason(res):
    """#4016: a worker that ended `RESULT: DONE no change needed: <reason per point>` opened no PR because there is nothing to change. -> the reason text, or "" when the
    result is not that statement or states no real reason (a bare 'no change needed' stays blocked: 20+ characters with a space in them)."""
    t = str(res or "").strip()
    if not t.startswith("RESULT: DONE"): return ""
    m = NO_CHANGE.match(t[len("RESULT: DONE"):])
    why = t[len("RESULT: DONE") + m.end():].strip() if m else ""
    return why if len(why) >= 20 and " " in why else ""

def is_normal_end_without_pr(title, res):
    """#6430: True when a run that opened no PR still finished the task: grooming, a health regression with a finding, a `Health:` EXPECTED, or no change needed with a
    reason. The runner closes or hands over each of these, so hold_rules does not count it as a run without progress."""
    if not str(res or "").startswith("RESULT: DONE"): return False
    return bool(is_groom_title(title) or is_health_regression_with_finding(title, res) or is_health_expected_no_pr(title, res) or no_change_reason(res))

BODY = ("Find work (filed by the watchdog, #2005): the usage alarms say budget is going unused while fewer issues are ready than lanes are free.\n\n"
        "Do: groom the backlog so more issues are ready-for-agent. Read the open issues that are not ready (needs-triage, needs-info, no Acceptance, no lane) and for each "
        "give a P-level, an Acceptance list and a lane yourself, and write each Acceptance list in the issue BODY under '## Acceptance' (a comment is not read: the runner refuses the issue); batch small ones (/batch); mark what is ready `ready-for-agent`. Also look for polish notes, review-lane "
        "and credit-lane jobs the backlog is missing. Never raise lanes or paid caps and never touch a hard stop; ask the owner nothing that a written rule decides.\n\n"
        "## Acceptance\n- Every open issue not ready has a label saying why, or was made ready-for-agent.\n- One comment here lists what was groomed (issue numbers only).\n"
        "Privacy: no play data, no kid's words, never the kid's name.")

def tick(now, runs, cfg, send, file_issue, alarms, live, credit, start_credit_job=None, log=print, groom_open=False, owner_held=0):
    """Watchdog hook. -> the decision dict (with only what was really done) when something happened (and ONE push sent), else None.
    file_issue(title, body) -> (rc, output); start_credit_job() -> the name of the job started now, or None."""
    runs = Path(runs or RUNS); st = _state(runs)
    if now - float(st.get("at", 0)) < EVERY_S or now - float(st.get("tried_at", 0)) < RETRY_S: return None
    d = decide(alarms, live, credit, groom_open or groom_skip(runs, now), owner_held)
    if not d: return None
    done, why = [], []
    if d["groom"]:
        rc, out = file_issue(f"{GROOM_PREFIX} the backlog ({time.strftime('%Y-%m-%d %H:%M', time.localtime(now))})", BODY)
        if rc == 0: done.append("filed one grooming issue (ready-for-agent)"); why.append(d["why"][0])
        else: log(f"findwork: the grooming issue was not filed (rc {rc}): {str(out)[-120:]}")
    if d["credit"]:
        job = None
        try: job = start_credit_job() if start_credit_job else None
        except Exception as e: log(f"findwork: credit job start failed: {e!r}")
        if job: done.append(f"started credit-lane job {job}, about {usd_estimate(credit):.2f} USD a day more, up to the needed {float(credit['need_per_day']):.2f}"); why.append(d["why"][-1])
        else: log("findwork: credit spend is low but no credit-lane job could start now (jobs off, lane busy, or one is running)")
    if not done: st["tried_at"] = now; _save(runs, st); return None
    st["at"] = now; _save(runs, st)
    try: send("Find-work: " + "; ".join(done) + ". Why: " + "; ".join(why) + ". (חיפוש עבודה: בוצע בפועל, פרטים באנגלית.)")
    except Exception as e: log(f"findwork push failed: {e!r}")
    return {**d, "groom": d["groom"] and any("grooming" in x for x in done), "credit": any("credit-lane" in x for x in done), "why": why}

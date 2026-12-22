"""#5068 (b) a failed or missed groomer run is never silent (owner 21 Dec 2026). On 21 Dec 12:22 `groom intake` ended `proposer failed: claude exit 1` and nobody was told: groom.py counted that run
as FINISHED (so the 26 h idle alarm never saw it) and ask() threw the reason away. The rule, for each groomer (ticket_groom daily; groom intake / prestart / nightly / weekly):
  state = ok | failed(reason) | missed(its hour) | waiting (budget zero, a stopped governor, the week/day token cap, the ladder: on purpose, never a failure).
  failed or missed -> ONE automatic re-run (groom: on the fallback model, see groom.RETRY_MODEL; ticket_groom: forced, it has no model) -> still failed -> ONE alarm GROOM-FAILED to the inspector
  (reason, since when, next action). The entry clears itself, with one log line, on the next good run; a later failure is a new episode and alarms again.
Pure: status(), stage_state(), ticket_state(), night_missed(), step() (the re-run and the alarm are passed in). State .runs/groom_health.json {name: {first, tries, alarmed}}; unreadable = no episode
open (at worst one more re-run and one more alarm). Test: tools/runner/test_5068_groom_failed.py."""
import json, os, time
from pathlib import Path

RUNS = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
STATE = "groom_health.json"
FAIL_S = 86400                    # a failed record counts for 24 h; after that, with no newer run of its stage, it is history
MISSED_AFTER_H = 2                # a daily run (the night run, ticket_groom) is missed this many hours after its hour
RETRY_S = 3600                    # the ONE re-run comes this long after the failure was seen (= ticket_groom.RETRY_S): a short GitHub outage must not alarm
FAIL_LINES = ("proposer failed", "failed:")      # the run record's `line` (groom.run): the proposer's session failed / the run raised
NAMES = ("ticket_groom", "groom:intake", "groom:prestart", "groom:nightly", "groom:weekly")
STAGES = ("intake", "prestart", "nightly", "weekly")

def failed_line(line): return str(line or "").startswith(FAIL_LINES)

def stage_state(now, stage, recs, wait=""):
    """pure: -> (state, reason) of one groom stage from its run records (newest wins). `wait` = why model runs wait on purpose ('' = they do not)."""
    last = max((r for r in recs or [] if r.get("stage") == stage), key=lambda r: r.get("ts", 0), default=None)
    if not last or now - last.get("ts", 0) > FAIL_S: return "ok", ""
    if str(last.get("line") or "").startswith("skipped"): return "waiting", str(last["line"])[:160]      # skipped on purpose (week budget, the ladder): waiting, never a failure and not a recovery
    if not (last.get("failed") or failed_line(last.get("line"))): return "ok", ""
    return ("waiting", wait) if wait else ("failed", str(last.get("failed") or last.get("line"))[:160])

def night_missed(now, lr, il, wait="", at=(2, 0), after_h=MISSED_AFTER_H, weekly_dow=5):
    """pure: -> (name, state, reason) of today's night run when it has not run `after_h` hours after its time (state waiting while model runs wait on purpose), else None. lr = groom_state's last_run, il(now) = the Israel datetime.
    A run that was skipped on purpose (budget, ladder) still sets last_run, so it counts as run (it shows as waiting in its own record)."""
    d = il(now)
    if d.hour < at[0] + after_h: return None
    today = d.strftime("%Y-%m-%d"); big = "weekly" if d.weekday() == weekly_dow else "nightly"
    ran = lambda k: il(lr.get(k, 0)).strftime("%Y-%m-%d") == today if lr.get(k) else False
    if ran(big) or (big == "nightly" and ran("weekly")): return None
    return (f"groom:{big}", "waiting", wait) if wait else (f"groom:{big}", "missed", f"the {big} run did not happen today (due {at[0]:02d}:{at[1]:02d})")

def ticket_state(now, tg, hour, after_h=MISSED_AFTER_H):
    """pure: -> (state, reason) of the daily ticket_groom from its state file {day, error: {at, why}}; hour 0 = off."""
    if not hour or time.localtime(now).tm_hour < hour: return "ok", ""
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    if (tg or {}).get("day") == today: return "ok", ""
    e = (tg or {}).get("error") or {}
    if e.get("at") and time.strftime("%Y-%m-%d", time.localtime(e["at"])) == today: return "failed", str(e.get("why") or "unknown")[:160]
    if time.localtime(now).tm_hour >= hour + after_h: return "missed", f"no daily run on {today} (last good day: {(tg or {}).get('day') or 'never'})"
    return "ok", ""

def status(now, tg, recs, lr, il, hour, mode_on, wait=""):
    """pure: {name: (state, reason)} for every groomer (the table the test prints). `tg` = ticket_groom.json, `recs` = groom run records of the last 2 days, `lr` = groom_state last_run."""
    out = {"ticket_groom": ticket_state(now, tg, hour)}
    for s in STAGES: out[f"groom:{s}"] = stage_state(now, s, recs, wait) if mode_on else ("ok", "")
    m = night_missed(now, lr or {}, il, wait) if mode_on else None
    if m and out[m[0]][0] == "ok": out[m[0]] = m[1:]
    return out

def load(runs=None):
    try: d = json.loads((Path(runs or RUNS) / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(st, runs=None):
    try: p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True); (p / STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def alarm_text(name, state, reason, first, now, how):
    hm = lambda t: time.strftime("%H:%M", time.localtime(t))
    return (f"GROOM-FAILED: {name} {state} since {hm(first)} ({int((now - first) / 60)} min): {reason}. Re-run once ({how}): still {state}. "
            "Next action: the orchestrator reads the reason (watchdog.log, .runs/groom_runs.jsonl / ticket_groom.json), fixes the cause (login, limit, GitHub); the next good run clears this by itself. Never the owner.")

def step(now, names, evaluate, rerun, alarm, runs=None, log=print, how="fallback model", wait_s=RETRY_S):
    """The ladder for the groomers in `names`. evaluate(name) -> (state, reason); rerun(name) -> (state, reason) after ONE forced run; alarm(name, text). Each name: ok/waiting = the episode closes
    (one log line when it was open); failed/missed with no episode = the episode opens (noted, no re-run yet); `wait_s` later, if it is still bad = ONE re-run (logged); still bad = ONE alarm;
    a re-run that lands on a wait (skipped on purpose) closes it as waiting, not as recovered; an open episode never re-runs or alarms again. -> {name: action}."""
    st = load(runs); acts = {}
    keep = lambda name: _save({**load(runs), name: st[name]}, runs)      # one name only: another caller's names are never overwritten
    for name in names:
        try:
            state, reason = evaluate(name); e = st.get(name)
            if state in ("ok", "waiting"):
                if e: log(f"groom_health: {name} {'recovered' if state == 'ok' else 'waiting'} after {e.get('tries', 0)} re-run(s){', alarm clears' if e.get('alarmed') else ''}"); st.pop(name, None); acts[name] = "cleared"
                continue
            if not e:
                st[name] = {"first": now, "tries": 0, "alarmed": 0}; keep(name); acts[name] = "noted"
                log(f"groom_health: {name} {state} ({reason[:100]}): re-run in {wait_s // 60} min if it is still {state}"); continue
            if e.get("tries") or now - e.get("first", now) < wait_s: acts[name] = "open"; continue
            e["tries"] = 1; keep(name)       # saved BEFORE the re-run: a crash in it can never loop
            try: state2, reason2 = rerun(name)
            except Exception as ex: state2, reason2 = state, f"the re-run raised {type(ex).__name__}: {ex}"[:160]      # a re-run that raises is still bad: it alarms
            log(f"groom_health: {name} {state} ({reason[:100]}): re-run once ({how}) -> {state2}")
            if state2 in ("ok", "waiting"): st.pop(name, None); acts[name] = "recovered" if state2 == "ok" else "waiting"; continue
            e["alarmed"] = now; acts[name] = "alarmed"
            alarm(name, alarm_text(name, state2, reason2 or reason, e["first"], now, how))
        except Exception as ex: log(f"groom_health: {name} failed {ex!r}"[:200])
    _save({**{k: v for k, v in load(runs).items() if k not in names}, **{k: v for k, v in st.items() if k in names}}, runs)      # another caller's names are never overwritten
    return acts

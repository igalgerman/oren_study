"""#5907 "is this factory rule still needed": once a month ONE low-risk rule is switched off for 7 days (the pattern of effort_trial.py, no model).
Run: python3 tools/runner/rule_trial.py  -> every switchable rule (hygiene flags, rule switches of config.toml; SETTINGS are not rules) with how often it acted in 30 days.
Counts start when the rule's trace started (rule_acts.jsonl: with #5907).
"not recorded" = the rule leaves no trace; "unknown" = no act yet and rule_acts.jsonl is younger than 30 days. Neither is shown as 0.
The trial (tick(), from watchdog.rule_trial_tick): only a rule of LOW_RISK (never privacy, secrets, money, the merge gate, the guard, kid safety: a rule
is added there only after that check), not set by hand; the one that acted least, not tried yet first. It is off through `_trial` {rule, until} in
.runs/hygiene_flags.json, which hygiene_flags.state() lets expire: the rule goes back on by itself even if nothing runs. After 7 days: fix rate, escapes
and merges per hour against the 7 days before. Worse, or too little data = it stays on. Not worse = a task to delete its code; off until then.
State: .runs/rule_trial.json {month, trial: {rule, start, until, before, reasons}, done: {rule: ts}}."""
import fnmatch, json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atomic_io as AW
import causes, eta, hygiene_flags as HF, hygiene_log, localcfg, rundir, stats

LOW_RISK = ("batch", "polish", "bug-reports")     # tidying of the backlog only: with one off, the factory does what it did before #4343
DAY = 86400
TRIAL_S, ACTS_S = 7 * DAY, 30 * DAY
FIX_POINTS = 5            # fix rate up by more than this many points = worse (the margin of review_effort.guard)
MIN_MPH = 0.8             # merges per hour under this share of before = worse (effort_trial.MIN_RATIO)
STATE = "rule_trial.json"

SOURCES = {"alarm_text": "alarm-text", "crash_issue": "bug-reports", "diagnosis_rule": "diagnosis", "health_act": "health", "intake_cap": "intake-cap",
           "start_gate": "start-gate", "loop_gate": "loop-gate", "groomer": "groom", "skeptic": "skeptic"}      # hygiene_log source -> flag (`parked`: batch or polish, by its text)
OWN_LOGS = {"unblock-priority": "unblock_priority.jsonl", "prestart-rules": "prestart_rules_log.jsonl"}
RECORDED = ("tester-hold", "owner-summary", "still-true", "main-red", "auto-batch", "measured", "value-gate", "intake-rules",      # they call hygiene_flags.acted()
            "canary", "flag-holds", "done-lines", "severity-levels", "owner-rules", "repair", "learning", "split-blocked", "guess-files", "board-rules",
            "free_lane_at_pass", "flaky_rerun", "merge_ok_hold", "fix_narrow", "orch_notes_batch", "control_health", "handoff_auto", "handoff_owner_task_restart",
            "handoff_overdue_force", "handoff_never_idle", "stuck.act", "stuck.stops", "budget_zero", "credit_cap.enabled", "small_review")
# Not rules, so not listed: a plain setting = which feature, report, tool, formula or machine is used; it holds back, forces or changes no single action.
# A new true/false key is listed until it is named here or in RECORDED (test_rule_trial.py fails on it). `marking` is a flag no code reads.
UNWIRED = ("marking",)
SETTINGS = ("route_to_game", "inspector_off", "governor_inputs_fix", "freeze_usage_sample", "auto_lanes", "usage_review", "usage_report", "usage_cuts_3", "cloud_archive", "pregen",
            "deploy_in_ci", "ci_merge", "herdr_update_live", "review_one_context", "console_answers", "ask_page", "console_msgs", "usage_attribution", "health_card_push", "owner_weekly_push", "gh_copy",
            "review_effort.tiered", "credit_review.*", "credit_cap.pace_to_expiry", "credit_cap.plan_first", "credit_jobs.*", "governor_agent.enabled",
            "owner_margin.enabled", "credit_cap_normal.*", "mission.*", "providers.*")
STAT_RULES = {"review_cut": lambda e: e.get("event") == "review_skip", "fix_fresh_session": lambda e: e.get("event") == "fix_done" and e.get("fix_session") == "fresh"}

def acts(runs, now):
    """-> {rule: times it acted in the last 30 days}, only for the rules that leave a trace."""
    runs, lo = Path(runs), now - ACTS_S
    n = dict.fromkeys([*SOURCES.values(), "batch", "polish", *OWN_LOGS, *RECORDED, *STAT_RULES], 0)
    def rows(name): return [r for r in stats.read_events(runs / name) if isinstance(r, dict) and r.get("ts", 0) >= lo]
    for r in rows(hygiene_log.NAME):
        src = r.get("source")
        rule = ("batch" if str(r.get("why", "")).startswith("batch") else "polish") if src == "parked" else SOURCES.get(src)
        if rule: n[rule] += 1
    for rule, name in OWN_LOGS.items(): n[rule] += len(rows(name))
    for r in rows(HF.ACTS):
        if r.get("rule") in n: n[r["rule"]] += 1
    for e in rows("stats.jsonl"):
        for rule, hit in STAT_RULES.items():
            if hit(e): n[rule] += 1
    return n

def switches(cfg, head=""):
    """The true/false keys of config.toml, tables as `table.key`."""
    for k, v in cfg.items():
        if isinstance(v, bool): yield head + k, v
        elif isinstance(v, dict): yield from switches(v, head + k + ".")

def listing(runs, now, cfg):
    """-> [{kind, name, state, acted (int | "unknown" | None = not recorded)}]."""
    n = acts(runs, now)
    out = [{"kind": "flag", "name": f, "state": HF.state(f, Path(runs) / "hygiene_flags.json", now=now)} for f in HF.FLAGS if f not in UNWIRED]
    out += [{"kind": "config", "name": k, "state": "on" if v else "off"} for k, v in switches(cfg) if not any(fnmatch.fnmatchcase(k, s) for s in SETTINGS)]
    first = min((r["ts"] for r in stats.read_events(Path(runs) / HF.ACTS) if isinstance(r, dict) and "ts" in r), default=now)
    young = first > now - ACTS_S      # the trace does not cover the 30 days: 0 would claim "never acted"
    for r in out:
        r["acted"] = n.get(r["name"])      # None = no trace; never 0, off or on
        if young and r["acted"] == 0 and r["name"] in RECORDED: r["acted"] = "unknown"
    return out

def text(rows):
    return "\n".join(["rule | where | state | acted in 30 days | on the monthly trial"] +
                     [f"{r['name']} | {r['kind']} | {r['state']} | {'not recorded' if r['acted'] is None else r['acted']} | {'yes' if r['name'] in LOW_RISK else 'no'}" for r in rows])

def metrics(events, lo, hi):
    """fix = % of review verdicts that sent the work back; escapes = causes.escapes over the merges that had their 24 h; mph = merged issues per hour. None = no data."""
    ev = [e for e in events if lo <= e.get("ts", 0) < hi]
    fixes = sum(e.get("event") == "review_fix" for e in ev); n = fixes + sum(e.get("event") == "review_pass" for e in ev)
    merged = len(eta.merged_events(ev))
    return {"fix": 100 * fixes / n if n else None, "escapes": causes.escapes([e for e in events if e.get("ts", 0) < hi], lo, hi - DAY)["rate"],
            "mph": merged / ((hi - lo) / 3600) if merged else None}

def worse(before, after):
    """-> why the rule goes back on; [] = nothing got worse."""
    if None in before.values() or None in after.values(): return ["not enough data"]
    return [why for why, bad in (("fix rate", after["fix"] > before["fix"] + FIX_POINTS), ("escapes", after["escapes"] > before["escapes"]),
                                 ("merges per hour", after["mph"] < MIN_MPH * before["mph"])) if bad]

def _numbers(m):
    f = lambda x, u="": "n/a" if x is None else f"{x:.2f}{u}"
    return f"fix rate {f(m['fix'], '%')}, escapes {f(m['escapes'], '%')}, merges per hour {f(m['mph'])}"

def task_text(rule, tr):
    title = f"Rule trial: delete the code of the rule `{rule}`"
    body = (f"Problem: the factory carries a rule that may not be needed.\nGain: speed (less code to run and to keep).\n"
            f"Measured: 7 days with `{rule}` off. Before: {_numbers(tr['before'])}. Off: {_numbers(tr['after'])} (#5907).\n\n"
            f"The rule stays off (.runs/hygiene_flags.json) until its code is gone.\n\n## Acceptance\n"
            f"- [ ] The code, the flag in tools/runner/hygiene_flags.py and the tests of `{rule}` are deleted; `{rule}` leaves rule_trial.LOW_RISK.\n"
            f"- [ ] `python3 tools/run_tool_tests.py` is green.\n")
    return title, body

def _load(path):
    try: d = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError: return {}
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) else None

def _write(path, d):
    path.parent.mkdir(parents=True, exist_ok=True); AW.write_text(path, json.dumps(d))

def tick(now, runs, file_task, say):
    """One look: start this month's trial, or end the running one. file_task(title, body) -> True when the task exists; say(line) tells the orchestrator."""
    runs = Path(runs)
    flags_path, state_path = runs / "hygiene_flags.json", runs / STATE
    flags = _load(flags_path)
    if flags is None: return                                    # unreadable: somebody's switches, not ours to rewrite
    st = _load(state_path) or {}
    tr, done = st.get("trial"), st.setdefault("done", {})
    events = stats.read_events(runs / "stats.jsonl")

    def end(line, off=False):
        rule = tr["rule"]
        cur = _load(flags_path)                                # read again: the filing takes up to 2 minutes and somebody may set a switch meanwhile
        if cur is not None:
            cur.pop("_trial", None)
            if off: cur.setdefault(rule, "off")
            _write(flags_path, cur)
        done[rule] = now; st.pop("trial"); _write(state_path, st)
        say(f"RULE-TRIAL (#5907) {rule}: {line}")

    if tr:
        rule = tr["rule"]
        if rule in flags or (now < tr["until"] and (flags.get("_trial") or {}).get("rule") != rule):
            return end("trial ended early: the switch was changed by hand")
        if now < tr["until"]: return
        if "reasons" not in tr:                                 # judged once; a retry of the filing keeps the verdict
            tr["after"] = metrics(events, tr["start"], tr["until"]); tr["reasons"] = worse(tr["before"], tr["after"]); _write(state_path, st)
        if tr["reasons"]: return end(f"back on, worse or unproven: {', '.join(tr['reasons'])}")
        if not file_task(*task_text(rule, tr)): return          # the rule is on meanwhile (`until` passed); next tick again
        return end("nothing got worse in 7 days off: a task to delete its code is filed, off until then", off=True)

    month = time.strftime("%Y-%m", time.gmtime(now))
    if st.get("month") == month: return
    free = [r for r in LOW_RISK if r not in flags and HF.FLAGS.get(r, "off") != "off" and not os.environ.get("HYGIENE_" + r.upper().replace("-", "_"))]
    if not free: return
    n = acts(runs, now)
    rule = min(free, key=lambda r: (done.get(r, 0), n[r], r))
    st.update(month=month, trial={"rule": rule, "start": now, "until": now + TRIAL_S, "before": metrics(events, now - TRIAL_S, now)})
    _write(state_path, st)                                      # state first: a crash here leaves the rule on
    _write(flags_path, {**flags, "_trial": {"rule": rule, "until": now + TRIAL_S}})
    say(f"RULE-TRIAL (#5907) {rule}: off for 7 days (acted {n[rule]} times in 30 days). It goes back on by itself.")

if __name__ == "__main__":
    print(text(listing(rundir.runs(), time.time(), localcfg.load())))

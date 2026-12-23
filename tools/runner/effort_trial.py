"""#4788 effort trial check. The orchestrator and the inbox were switched to effort "medium" ([control_models] in config.toml). The first tick that sees that
records the start and a baseline (merges per hour of the 48 h before, alarm counters); 48 h later ONE line to the orchestrator and the inspector compares merges per hour
and the acted-alarm rate before and after and says KEEP or REVERT (REVERT = effort "" for both roles in config.toml). Changes nothing itself.
Pure: step(now, st, medium, merged_ts, counts, acted) -> (new state, message or None). State: .runs/effort_trial.json (a watchdog tick calls it; watchdog.effort_trial_tick)."""
import json, os
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
H = 3600.0
TRIAL_H = 48.0
MIN_RATIO = 0.8          # merges per hour after < 80 % of before = a drop
MIN_ACTED = 0.8          # acted share after < 80 % of before = alarms acted on less

def _rate(counts, acted):
    n = sum(counts.values()); return (sum(acted.values()) / n) if n else None

def per_hour(merged_ts, a, b): return sum(1 for t in merged_ts if a < t <= b) / ((b - a) / H)

def step(now, st, medium, merged_ts, counts, acted):
    """-> (state, message|None). medium: True while orchestrator AND inbox are on effort medium in config.toml."""
    st = dict(st or {})
    if not medium: return ({} if not st.get("done") else st), None     # switched back (or never on): no trial
    if not st.get("start"):
        st.update(start=now, before=per_hour(merged_ts, now - TRIAL_H * H, now), counts=dict(counts), acted=dict(acted),
                  acted_rate_before=_rate(counts, acted)); return st, None
    if st.get("done") or now - st["start"] < TRIAL_H * H: return st, None
    after = per_hour(merged_ts, st["start"], now); before = st.get("before") or 0.0
    dc = {k: max(0, counts.get(k, 0) - st["counts"].get(k, 0)) for k in counts}
    da = {k: max(0, acted.get(k, 0) - st["acted"].get(k, 0)) for k in acted}
    ra, rb = _rate(dc, da), st.get("acted_rate_before")
    bad = []
    if before > 0 and after < MIN_RATIO * before: bad.append("merges per hour dropped")
    if ra is not None and rb and ra < MIN_ACTED * rb: bad.append("alarms are acted on less")
    f = lambda x: "n/a" if x is None else f"{x:.2f}"
    verdict = ("REVERT: " + " and ".join(bad) + '. Set effort = "" for orchestrator and inbox in tools/runner/config.toml [control_models] (a PR; restart picks it up)') if bad else "KEEP: effort medium stays"
    st["done"] = now
    return st, (f"EFFORT-TRIAL 48 h (#4788, orchestrator + inbox on effort medium): merges per hour before {before:.2f} -> after {after:.2f}; "
                f"acted-alarm share before {f(rb)} -> after {f(ra)}. {verdict}")

def medium_now(models):
    return all((models.get(r) or {}).get("effort") == "medium" for r in ("orchestrator", "inbox"))

def path(): return RUNS / "effort_trial.json"

def load():
    try: return json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def save(st):
    try: RUNS.mkdir(parents=True, exist_ok=True); path().write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

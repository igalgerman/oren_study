"""#3311 usage and capacity warnings go to the GOVERNOR, never to the owner or the inspector chat.
Kinds: LANES-SHORT (#5529), OVERUSE, UNDERUSE, STOPPED (zero lanes / nothing runs), IDLE, BEHIND, PACE, PROJECTION (too many or too few runs for the week budget).
route(found, st, now, wake, alarm): a kind is first seen -> wake(kind, text) (usage_alarms.json `active` + the gov_agent hook `usage_alarm` start the governor's
short Opus run, which acts by written rules: lanes, order, holding expensive planning until after the weekly reset; never a weaker model or lower effort, never below the floor of 1 lane);
still true after RECHECK_H -> ONE alarm per hour to the orchestrator path (alerts.py rule GOV-UNFIXED-<kind>), never the owner. The owner sees one line (owner_line())
and is asked only for a decision that spends money (a KEEP item, not a usage warning). State in .runs/gov_route.json: {kind: {first, last_alarm}}."""
import json, os
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
KINDS = ("LANES-SHORT", "OVERUSE", "UNDERUSE", "STOPPED", "IDLE", "BEHIND", "PACE", "PROJECTION")
RECHECK_H = 1.0
FILE = "gov_route.json"

def is_governor_kind(rule): return rule in KINDS

def load(runs=None):
    try: return json.loads((Path(runs or RUNS) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def route(found, st, now, wake, alarm, runs=None, every_h=RECHECK_H):
    """pure apart from the injected wake/alarm and the state file -> new state."""
    st = dict(st or {}); seen = set()
    for rule, text, info in found:
        if info or not is_governor_kind(rule): continue
        seen.add(rule); e = st.get(rule)
        if not e:
            st[rule] = {"first": now, "last_alarm": 0, "text": text[:300]}
            if wake: wake(rule, text)
        elif now - max(e.get("last_alarm") or 0, e["first"]) >= every_h * 3600:
            e["last_alarm"] = now
            alarm(f"GOV-UNFIXED-{rule}", "", f"The governor has not fixed {rule} within {every_h:g} h (since {int((now - e['first']) / 60)} min ago): {e.get('text', '')} "
                  "Fix: read governor.py status and gov_decisions; the orchestrator checks the cause (never ask the owner, never a weaker model or effort)")
    for rule in [r for r in st if r not in seen]: st.pop(rule)
    try: (Path(runs or RUNS)).mkdir(exist_ok=True); (Path(runs or RUNS) / FILE).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return st

def owner_line(st=None):
    """the ONE line the owner may see about what the governor is handling ('' when nothing)."""
    st = load() if st is None else st
    return ("Governor is handling: " + ", ".join(sorted(st))) if st else ""

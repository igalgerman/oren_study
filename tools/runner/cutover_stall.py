"""#6265: alert once per 24-hour stall in the pre-flip GO line."""
import json
import math
from pathlib import Path

import atomic_io

STALL_S = 24 * 3600


def _load(path):
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if (isinstance(state, dict)
            and isinstance(state.get("blockers"), list)
            and all(isinstance(name, str) for name in state["blockers"])
            and type(state.get("since")) in (int, float)
            and -math.inf < state["since"] < math.inf
            and isinstance(state.get("alarmed"), bool)):
        return state
    return {}


def tick(runs, now, rows, alarm):
    path = Path(runs) / "cutover_stall.json"
    previous = _load(path)

    failures = {name: (issue, detail) for name, issue, detail in rows if detail}
    blockers = set(failures)
    state = {}
    if blockers:
        # Keep the blockers from the start of this observation window.
        baseline = set(previous.get("blockers", []))
        since = previous.get("since", now)
        alarmed = previous.get("alarmed", False)
        if not baseline or blockers < baseline or (alarmed and blockers.isdisjoint(baseline)):
            baseline, since, alarmed = blockers, now, False
        elif blockers.isdisjoint(baseline):
            baseline = blockers      # replaced before any alarm: no progress, the clock keeps running
        if not alarmed and now - since >= STALL_S:
            details = "; ".join(f"{name} ({issue}): {detail}"
                                for name, (issue, detail) in sorted(failures.items()))
            alarm("THREE-REPOS-STALLED", "#796",
                  f"Cutover #796 is still NO-GO after 24 h without a smaller blocker set. {details}")
            alarmed = True
        state = {"blockers": sorted(baseline), "since": since, "alarmed": alarmed}

    if state != previous:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(path, json.dumps(state))

"""#6265: alert once per 24-hour stall in the pre-flip GO line."""
import json
from pathlib import Path

import atomic_io

STALL_S = 24 * 3600


def tick(runs, now, rows, alarm):
    path = Path(runs) / "cutover_stall.json"
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    if not isinstance(previous, dict):
        previous = {}

    failures = {name: (issue, detail) for name, issue, detail in rows if detail}
    blockers = set(failures)
    state = {}
    if blockers:
        prior_blockers = set(previous.get("blockers", []))
        since = previous.get("since", now)
        alarmed = previous.get("alarmed", False)
        if not prior_blockers or blockers < prior_blockers:
            since, alarmed = now, False
        if not alarmed and now - since >= STALL_S:
            details = "; ".join(f"{name} ({issue}): {detail}"
                                for name, (issue, detail) in sorted(failures.items()))
            alarm("THREE-REPOS-STALLED", "#796",
                  f"Cutover #796 is still NO-GO after 24 h without a smaller blocker set. {details}")
            alarmed = True
        state = {"blockers": sorted(blockers), "since": since, "alarmed": alarmed}

    if state != previous:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(path, json.dumps(state))

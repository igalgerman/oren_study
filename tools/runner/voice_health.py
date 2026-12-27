"""Poll the game's aggregate pronunciation report for the board and watchdog (#5768)."""
import json
from pathlib import Path
import time
import urllib.request

import atomic_io as AW

URL = "https://oren-game.pages.dev/api/tts/health"
FILE = "voice_health.json"
UA = "factory-voice-health"  # Cloudflare answers the default Python-urllib User-Agent with 403
POLL_S = 600
DAY_S = 86400
FIELDS = ("missing", "unchecked", "bad", "waiting", "uncheckedSince", "waitingSince")


def _load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _valid(report):
    return isinstance(report, dict) and all(type(report.get(k)) is int and report[k] >= 0 for k in FIELDS)


def latest(path, now=None):
    """The last report while the watchdog can still reach it."""
    now = time.time() if now is None else now
    state = _load(Path(path))
    report = state.get("report")
    if _valid(report) and now - state.get("received", 0) <= 3 * POLL_S:
        return report
    return None


def fetch_report():
    try:
        with urllib.request.urlopen(urllib.request.Request(URL, headers={"user-agent": UA}), timeout=5) as response:
            return json.loads(response.read(4096))
    except (OSError, ValueError):
        return None


def tick(path, alarm, *, now=None, fetch=fetch_report):
    now = time.time() if now is None else now
    path = Path(path)
    state = _load(path)
    if "polled" in state and now - state["polled"] < POLL_S:
        return
    state["polled"] = now
    report = fetch()
    if _valid(report):
        state.update(report={k: report[k] for k in FIELDS}, received=now)
        overdue = []
        for key, days, label, action in (
            ("unchecked", 3, "recordings have been unchecked", "run the pronunciation check and review its backlog"),
            ("waiting", 7, "pronunciation choices have waited for a person", "review the listening queue and arrange the pending choices"),
        ):
            since = report[key + "Since"]
            if report[key] and since and now - since > days * DAY_S:
                overdue.append(key)
                if key not in state.get("overdue", []):
                    alarm("VOICE-HEALTH", key, f"The oldest of {report[key]} items is over {days} days old "
                          f"({label}). Orchestrator, {action}.", every=0)
        state["overdue"] = overdue
    AW.write_text(path, json.dumps(state))

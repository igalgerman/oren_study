"""#2453: a failing nightly CI run (.github/workflows/tests-nightly.yml: phone twins, test_bench, weekly full infra run) raises ONE alarm
to the orchestrator (never Slack, #5270). Pure part: check(); the watchdog calls tick() every pass (it reads GitHub once an hour)."""
import json, time

WORKFLOW = "tests-nightly.yml"
EVERY_S = 3600

def check(runs, seen):
    """runs: workflow_runs (newest first). -> (alarm text or None, seen run id). One alarm per failed run; a green or running run alarms nothing."""
    for r in runs or []:
        if r.get("status") != "completed": continue
        rid = r.get("id")
        if r.get("conclusion") in ("failure", "timed_out") and rid != seen:
            return f"NIGHTLY CI FAILED: {r.get('name') or WORKFLOW} run {rid} ({r.get('conclusion')}) {r.get('html_url') or ''}".strip(), rid
        return None, seen          # the newest finished run decides
    return None, seen

def tick(state, get, alarm, now=None):
    """state: dict {last, seen}. get(path) -> parsed REST JSON or None. alarm(text). Never raises. -> the alarm text or None."""
    now = time.time() if now is None else now
    try:
        if now - state.get("last", 0) < EVERY_S: return None
        state["last"] = now
        d = get(f"actions/workflows/{WORKFLOW}/runs?per_page=5") or {}
        txt, state["seen"] = check(d.get("workflow_runs"), state.get("seen"))
        if txt: alarm(txt)
        return txt
    except Exception: return None

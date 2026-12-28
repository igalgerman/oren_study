"""#2453: a failing nightly CI run (.github/workflows/tests-nightly.yml: phone twins, test_bench, weekly full infra run) raises ONE alarm
to the orchestrator (never Slack, #5270). Pure part: check(); the watchdog calls tick() every pass (it reads GitHub once an hour).
#6465: the `moved-clock` jobs of that run name the date-bound tests in a `date-bound` notice; dated() files a task for each (never a second while
one is open; more than GROUP files = one task for all). Such a finding leaves the run green, so the task is its only signal."""
import json, re, time
from pathlib import Path

WORKFLOW = "tests-nightly.yml"
EVERY_S = 3600
JOB = "moved-clock"
NOTICE = re.compile(r"offset=(\d+) files=([\w./,-]*)")
MARK = "date-bound-file: "          # one line per file in the task body: how an open task is found again
LABELS = ("ready-for-agent", "pack", "P1")
GROUP = 5

def check(runs, seen):
    """runs: workflow_runs (newest first). -> (alarm text or None, seen run id). One alarm per failed run; a green or running run alarms nothing."""
    for r in runs or []:
        if r.get("status") != "completed": continue
        rid = r.get("id")
        if r.get("conclusion") in ("failure", "timed_out") and rid != seen:
            return f"NIGHTLY CI FAILED: {r.get('name') or WORKFLOW} run {rid} ({r.get('conclusion')}) {r.get('html_url') or ''}".strip(), rid
        return None, seen          # the newest finished run decides
    return None, seen

def results(get, rid):
    """The date-bound files of run `rid` -> {file: [offsets]}; None = not readable, read again. A moved-clock job that did not succeed and gave no
    notice is skipped: its run is red and alarms."""
    jobs = get(f"actions/runs/{rid}/jobs?per_page=100")
    if jobs is None: return None
    found = {}
    for j in jobs.get("jobs") or []:
        if not str(j.get("name", "")).startswith(JOB): continue
        notes = get(f"check-runs/{j['id']}/annotations?per_page=100")
        if notes is None: return None
        hits = [m for n in notes if n.get("title") == "date-bound" for m in [NOTICE.fullmatch(str(n.get("message", "")).strip())] if m]
        if not hits and j.get("conclusion") == "success": return None
        for m in hits:
            for f in filter(None, m[2].split(",")): found.setdefault(f, set()).add(int(m[1]))
    return {f: sorted(days) for f, days in sorted(found.items())}

def open_files(get):
    """The files that have an open task -> set; None = not readable."""
    out = set()
    for page in range(1, 21):
        rows = get(f"issues?state=open&per_page=100&page={page}")
        if rows is None: return None
        for i in rows:
            if "pull_request" not in i: out.update(l[len(MARK):].strip() for l in str(i.get("body") or "").splitlines() if l.startswith(MARK))
        if len(rows) < 100: return out
    return None

def task(files, rid, link):
    """(title, body) of the task for `files` ({file: [offsets]}). The run number keeps a later task's title apart from a closed one."""
    title = f"Date-bound test: {next(iter(files))} (run {rid})" if len(files) == 1 else f"Date-bound tests: {len(files)} files (run {rid})"
    each = [f"- `{f}`: fails with the clock moved {', '.join(f'+{d}' for d in days)} days" for f, days in files.items()]
    accept = [f"- [ ] `{f}` passes with the clock moved {' and '.join(f'+{d}' for d in days)} days (`python3 tools/run_tool_tests.py --all --moved {days[0]}` does not name it) and without the move."
              for f, days in files.items()]
    body = "\n".join(["Problem: a tool test passes today and fails on a later date: it would turn main red with no code change.", "Gain: quality; fixed before it holds every merge.",
                      f"Run: {link}", "", *each, "", *(MARK + f for f in files), "", "If never done: main turns red on a later date with no change to blame.", "",
                      *LABELS, "", "## Acceptance", *accept])
    return title, body

def dated(get, file, state_file):
    """The newest finished run -> its tasks. file(title, body, labels) -> issue number or None. The state on disk: `done` = the run fully handled.
    Anything unreadable or not filed leaves the run open: the next pass reads it again (the open tasks keep it from doubling)."""
    runs = (get(f"actions/workflows/{WORKFLOW}/runs?per_page=5") or {}).get("workflow_runs") or []
    run = next((r for r in runs if r.get("status") == "completed"), None)
    if not run: return
    try: done = json.loads(Path(state_file).read_text(encoding="utf-8")).get("done")
    except (OSError, ValueError): done = None
    if run["id"] == done: return
    found = results(get, run["id"])
    if found is None: return
    ok = True
    if found:
        covered = open_files(get)
        if covered is None: return
        new = {f: days for f, days in found.items() if f not in covered}
        for group in ([new] if len(new) > GROUP else [{f: days} for f, days in new.items()]):
            title, body = task(group, run["id"], run.get("html_url") or "")
            n = file(title, body, list(LABELS))
            if not n or (get(f"issues/{n}") or {}).get("title") != title: ok = False      # not filed (or the intake cap answered with its list)
    if ok:
        Path(state_file).parent.mkdir(parents=True, exist_ok=True)
        Path(state_file).write_text(json.dumps({"done": run["id"]}), encoding="utf-8")

def tick(state, get, alarm, now=None, file=None, state_file=None):
    """state: dict {last, seen}. get(path) -> parsed REST JSON or None. alarm(text). file + state_file: the date-bound tasks. Never raises. -> the alarm text or None."""
    now = time.time() if now is None else now
    try:
        if now - state.get("last", 0) < EVERY_S: return None
        state["last"] = now
        d = get(f"actions/workflows/{WORKFLOW}/runs?per_page=5") or {}
        txt, state["seen"] = check(d.get("workflow_runs"), state.get("seen"))
        if txt: alarm(txt)
        if file: dated(get, file, state_file)
        return txt
    except Exception: return None

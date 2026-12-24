"""#5340: GitHub bodies of the follow-up writes go through a file: a long command-line body fails on Windows (WinError 206).
New code beside runner.py (#4912), which re-exports every name here (`from runner_followup import *`); runner's names are read through _R() at call time."""
import contextlib, os, sys, tempfile
from pathlib import Path

def _R(): return sys.modules["runner"]

__all__ = ['body_file', 'followup_write', 'followup_create']

@contextlib.contextmanager
def body_file(text):
    """The path of a UTF-8 file holding `text` (secrets redacted), for gh --body-file; removed after the block."""
    R = _R(); R.RUNS.mkdir(parents=True, exist_ok=True)
    fd, p = tempfile.mkstemp(prefix="body-", suffix=".md", dir=R.RUNS)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f: f.write(R.redact(text))
        yield p
    finally: Path(p).unlink(missing_ok=True)

def followup_write(pr, lines, *args, body):
    """One `gh <args> --body-file` of the follow-up writers; a refused write is logged with the finding lines, never silent."""
    R = _R()
    with body_file(body) as path: rc, out = R.gh(*args, "--body-file", path)
    if rc: R.log_line(f"follow-up write for PR #{pr}: gh {args[0]} {args[1]} failed (rc {rc}), lines not filed: {str(out)[:200]}: " + " | ".join(lines))

def followup_create(write, title, area, lines):
    """A new rolling follow-up issue for `area`, holding `lines`; `write` is the caller's body-file writer."""
    R = _R(); sev = R.severity
    R.gh("label", "create", sev.FOLLOWUP_LABEL, "--color", "ededed", "--force")
    own = R.creator.label("followup")
    R.gh("label", "create", own, "--color", "ededed", "--force")
    lane = "core" if area == "game" else "pack"      # #3988: filed already triaged (lane, model, effort, ready-for-agent): no needs-triage, no owner intake window
    write("issue", "create", "--title", title, "--label", ",".join([sev.FOLLOWUP_LABEL, "P3", lane, "model:sonnet", "effort:medium", "ready-for-agent", own]),
          body=(f"Rolling list of low-priority review findings (levels 3-5) for the {area} area, one line per finding with its PR. One issue per area; it never spawns another. It runs only on a budget surplus. Lines older than {sev.FOLLOWUP_DAYS} days that were never started are dropped by the daily cleanup.\n\n## Acceptance\n- Each line below is fixed or deliberately dropped, with the tests that prove it.\n\n" + "\n".join(lines)))

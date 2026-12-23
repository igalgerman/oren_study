"""#5340: GitHub bodies of the follow-up writes go through a file: a long command-line body fails on Windows (WinError 206).
New code beside runner.py (#4912), which re-exports every name here (`from runner_followup import *`); runner's names are read through _R() at call time."""
import contextlib, os, sys, tempfile
from pathlib import Path

def _R(): return sys.modules["runner"]

__all__ = ['body_file', 'followup_write']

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

"""#6441: why a play-data job failed, as one of a closed list, so the journal can name it and never holds a word or a number from play (#786).
A job's script prints it with say(); tools/move/data_jobs.py picks it out of the job's output with read()."""
import builtins, re, sys

MARK = "play-data-reason: "
# error types that may be named: Python's own exceptions and the few others the jobs can meet
ERRORS = frozenset(n for n, v in vars(builtins).items() if isinstance(v, type) and issubclass(v, BaseException)) | {
    "URLError", "HTTPError", "TimeoutExpired", "JSONDecodeError", "UnicodeDecodeError", "PlayReadBlocked", "NoReport"}
REASONS = frozenset({"no key", "read failed", "delivery failed"}) | {f"error type {n}" for n in ERRORS}

def say(reason):
    """On stderr: the stdout of a report job is the report."""
    print(MARK + reason, file=sys.stderr)

def read(rc, out):
    """-> the reason in a failed job's output: its own marker line, else the type of an uncaught exception, else unknown with the exit code. Only listed words come back."""
    lines = out.splitlines()
    for l in reversed(lines):
        if l.startswith(MARK) and l[len(MARK):] in REASONS: return l[len(MARK):]
    if "Traceback (most recent call last):" in lines:
        for l in reversed(lines):
            m = re.match(r"(?:\w+\.)*(\w+)(?::|$)", l)
            if m and m[1] in ERRORS: return f"error type {m[1]}"
    if rc == 124: return "error type TimeoutExpired"
    return f"error type unknown, exit {rc}"

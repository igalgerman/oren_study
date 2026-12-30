"""#1161: a fake `gh` for tests, so no test ever reaches the real gh (it wrote junk issues/comments to the live repo on Windows).
install(record=None, reply, delay) puts a fake gh in a temp dir at the front of PATH and returns the dir. It prints 'ok' (or `reply`), first sleeps `delay` seconds (a hanging gh), and, with
record=<file>, appends one JSON line {argv, stdin} per call. Works on every OS: a gh.cmd on Windows, a shebang script elsewhere."""
import json, os, stat, sys, tempfile
from pathlib import Path

def install(record=None, reply="ok", delay=0):
    d = Path(tempfile.mkdtemp(prefix="fake-gh-"))
    py = d / "gh_fake.py"
    py.write_text("import json, sys, time\n"
                  "stdin = sys.stdin.read() if '-' in sys.argv[1:] else ''\n"
                  f"rec = {str(record) if record else None!r}\n"
                  "if rec: open(rec, 'a', encoding='utf-8').write(json.dumps({'argv': sys.argv[1:], 'stdin': stdin}, ensure_ascii=False) + '\\n')\n"
                  f"time.sleep({float(delay)!r})\n"
                  f"print({reply!r})\n", encoding="utf-8")
    if os.name == "nt":
        (d / "gh.cmd").write_text(f'@"{sys.executable}" "{py}" %*\r\n')
    else:
        g = d / "gh"
        g.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{py}' \"$@\"\n")
        g.chmod(g.stat().st_mode | stat.S_IEXEC)
    os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    return d


def main_ci_reply(args, conclusion="success"):
    """Fake the REST reads that classify the current main head."""
    if len(args) >= 2 and args[0] == "api":
        if "/check-runs?" in args[1]:
            return 0, json.dumps({"check_runs": [{"name": "tests", "head_sha": "a" * 40,
                                                "conclusion": conclusion,
                                                "status": "completed" if conclusion else "in_progress",
                                                "check_suite": {"id": 1}}]})
        if "/actions/runs?head_sha=" in args[1]:
            return 0, json.dumps({"workflow_runs": [{"name": "tests", "check_suite_id": 1}]})
    return None

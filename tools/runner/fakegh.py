"""#1161: a fake `gh` for tests, so no test ever reaches the real gh (it wrote junk issues/comments to the live repo on Windows).
install(record=None) puts a fake gh in a temp dir at the front of PATH and returns the dir. It prints 'ok' (or `reply`) and, with
record=<file>, appends one JSON line {argv, stdin} per call. Works on every OS: a gh.cmd on Windows, a shebang script elsewhere."""
import json, os, stat, sys, tempfile
from pathlib import Path

def install(record=None, reply="ok"):
    d = Path(tempfile.mkdtemp(prefix="fake-gh-"))
    py = d / "gh_fake.py"
    py.write_text("import json, sys\n"
                  "stdin = sys.stdin.read() if '-' in sys.argv[1:] else ''\n"
                  f"rec = {str(record) if record else None!r}\n"
                  "if rec: open(rec, 'a', encoding='utf-8').write(json.dumps({'argv': sys.argv[1:], 'stdin': stdin}, ensure_ascii=False) + '\\n')\n"
                  f"print({reply!r})\n", encoding="utf-8")
    if os.name == "nt":
        (d / "gh.cmd").write_text(f'@"{sys.executable}" "{py}" %*\r\n')
    else:
        g = d / "gh"
        g.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{py}' \"$@\"\n")
        g.chmod(g.stat().st_mode | stat.S_IEXEC)
    os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    return d

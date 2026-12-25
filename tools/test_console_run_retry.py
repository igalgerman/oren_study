#!/usr/bin/env python3
"""#2293: tools/console/tests/run.sh runs a CRASHED suite once more, alone, and never a suite that ran and has a failing check.
The suites' own crash handler prints 'FAIL crashed' AND a 'RESULT <name> 0 1' line, so the old test 'no RESULT line' never saw a crash (CI: 'fetch failed', a locator timeout).
The real run.sh runs here in a small copy of the tree with stub suites. python3 tools/test_console_run_retry.py"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools/console/tests"
if not sys.platform.startswith("linux"): print("skipped: Linux only"); sys.exit(0)
# the crash lines are the ones console.test.js / diary.test.js print
CRASH = "console.log('FAIL crashed — TypeError: fetch failed'); console.log('RESULT s 0 1'); process.exit(1);"
PASS, CHECK = "console.log('RESULT s 3 0');", "console.log('FAIL a check\\nRESULT s 2 1'); process.exit(1);"


def run(**suites):
    """suites: name -> [js of run 1, js of run 2]; every other suite passes. -> (exit code, output, {name: runs})"""
    with tempfile.TemporaryDirectory() as d:
        t = Path(d) / "tools/console/tests"; t.mkdir(parents=True)
        game = Path(d) / "oren2/cf/tools"; game.mkdir(parents=True); (game / "make_worker.py").write_text("")  # game-tree-ok: a stub in a temp tree
        (t.parent / "make_console_worker.py").write_text("")
        for f in ("run.sh", "crash_where.sh"): shutil.copy(SRC / f, t / f)
        for s in ("api", "login", "diary", "console"):
            js = suites.get(s, [PASS, PASS])
            (t / f"{s}.test.js").write_text(
                f"const fs = require('fs'), f = __dirname + '/{s}' + (process.argv[2] || '') + '.n'; const n = fs.existsSync(f) ? +fs.readFileSync(f, 'utf8') : 0; fs.writeFileSync(f, String(n + 1));\n"
                f"if (n === 0) {{ {js[0]} }} else {{ {js[1]} }}\n")
        p = subprocess.run([shutil.which("bash") or "bash", str(t / "run.sh")], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "CI": "true"}, timeout=60)
        return p.returncode, p.stdout + p.stderr, {f.stem: int(f.read_text()) for f in t.glob("*.n")}


rc, out, n = run(login=[CRASH, PASS])
assert rc == 0 and n["login"] == 2 and "retrying crashed suite login (once)" in out, (rc, n, out)
assert n["api"] == 1 and n["consolephone"] == 1, n
rc, out, n = run(login=[CRASH, CRASH]); assert rc == 1 and n["login"] == 2, ("a suite that crashes twice is red", rc, n, out)
rc, out, n = run(login=[CHECK, PASS]); assert rc == 1 and n["login"] == 1, ("a failing check is never retried", rc, n, out)
rc, out, n = run(login=["process.exit(1);", PASS]); assert rc == 0 and n["login"] == 2, ("no RESULT line at all is still a crash", rc, n, out)

# the servers of the suites never close an idle connection: a loaded test process answered after node's 5 s limit, and the next fetch() got ECONNRESET ('fetch failed')
if (ROOT / "oren2/tests/lib.js").exists():  # game-tree-ok: skipped without the game tree
    js = "require('./lib'); const s = require('http').createServer(() => {}); console.log('idle', s.keepAliveTimeout);"
    out = subprocess.run(["node", "-e", js], cwd=SRC, capture_output=True, text=True, encoding="utf-8", env={**os.environ, "CI": "true"}, timeout=60)
    assert "idle 0" in out.stdout, out.stdout + out.stderr
print("ok test_console_run_retry")

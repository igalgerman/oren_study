#!/usr/bin/env python3
"""#4395: a crashed console suite shows the test file and line in the CI summary (not only 'locator.innerText: Timeout 30000ms')."""
import shutil
import os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tools", "console", "tests")
d = tempfile.mkdtemp()
# a real forced crash, the same catch as the suites use (console.test.js last line), thrown from a known line of a file called forced.test.js
open(os.path.join(d, "forced.test.js"), "w").write(
    "(async () => {\n  await null;\n  throw new Error('locator.innerText: Timeout 30000ms exceeded.');\n"
    "})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT forced 0 1'); process.exit(1); });\n")
log = os.path.join(d, "forced.log")
with open(log, "w") as f:
    subprocess.run(["node", "forced.test.js"], cwd=d, stdout=f, stderr=subprocess.STDOUT)
out = subprocess.run([shutil.which("bash") or "bash", os.path.join(TESTS, "crash_where.sh"), log], capture_output=True, text=True).stdout
assert "Timeout 30000ms" in out, out
assert "forced.test.js:3" in out, "summary has no test file:line: %r" % out
# no crash in the log -> nothing printed
open(log, "w").write("PASS a\nRESULT x 1 0\n")
assert subprocess.run([shutil.which("bash") or "bash", os.path.join(TESTS, "crash_where.sh"), log], capture_output=True, text=True).stdout == ""
# run.sh really uses it for both the retry line and the FAILED lines
rs = open(os.path.join(TESTS, "run.sh")).read()
assert rs.count("crash_where.sh") >= 2, "run.sh does not print the stop line"
print("ok test_console_crash_where")

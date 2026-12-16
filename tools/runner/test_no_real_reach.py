"""#4343 CI check: no test can reach the real issue filer (tools/file.py) or the real owner channel (owner_push). Run: python3 tools/runner/test_no_real_reach.py
1. runtime: under OREN_TEST a real gh write through file.gh and a real owner_push.send raise (a test must pass its own fake);
2. static: a test file that calls the filer or the owner push must say OREN_TEST (or carry a `# real-reach-ok: <why>` line) and pass --dry-run / a fake; the list of offenders is printed."""
import os, re, sys
os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent; TOOLS = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(TOOLS))
fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

import file as F, owner_push as OP
try: F.gh(["api", "-X", "POST", "repos/x/y/issues", "-f", "title=t"], capture_output=True); check("real filer blocked under test", False)
except RuntimeError as e: check("real filer blocked under test", "BLOCKED" in str(e), e)
try: OP.send("x"); check("real owner channel blocked under test", False)
except RuntimeError as e: check("real owner channel blocked under test", "BLOCKED" in str(e), e)
check("an injected fake is allowed", OP.send("x", console=lambda t: True) == 1)
OP_CALL = re.compile(r"owner_push\.send\(|\bconsole_notice\(|\bphone_push\(")
FILE_CALL = re.compile(r"\b(?:F|file)\.main\(|tools/file\.py[\"'], *[\"']issue")
def offenders():
    bad = []
    for p in sorted([*HERE.glob("test_*.py"), *TOOLS.glob("test_*.py")]):
        if p.name == Path(__file__).name: continue
        t = p.read_text(encoding="utf-8")
        calls = [m for m in (OP_CALL.search(t), FILE_CALL.search(t)) if m]
        if calls and "OREN_TEST" not in t and "real-reach-ok" not in t: bad.append(p.name)
    return bad
check("tests that call the filer or the owner push without OREN_TEST", not offenders(), offenders())
if fails: print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")

"""#6257: CI runs the server copy's own test (tools/gamefront/test_front.js, the front against the game's real worker), also with the family devices switch on.
Run: python3 tools/test_gamefront.py"""
import shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TEST = ROOT / "tools" / "gamefront" / "test_front.js"
if not (ROOT / "oren2" / "cf" / "tools" / "make_worker.py").is_file(): print("skip: no game tree"); sys.exit(0)   # game-tree-ok: skipped with no game tree
node = shutil.which("node")
assert node, "node is needed"
r = subprocess.run([node, str(TEST)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=280, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
print((r.stdout + r.stderr)[-6000:])
sys.exit(r.returncode)

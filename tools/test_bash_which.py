#!/usr/bin/env python3
"""#4507: tests start bash found on PATH (Git Bash on the PC), never the bare name (Windows CreateProcess finds the WSL stub in System32 first).
Fails with the list of test files that start a literal "bash". Run: python3 tools/test_bash_which.py"""
import os, re, shutil, stat, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
BAD = re.compile(r"""subprocess\.\w+\(\s*\[\s*["']bash["']""")
bad = []
for p in list((ROOT / "tools").rglob("test_*.py")) + (list((ROOT / "oren2").rglob("test_*.py")) if (ROOT / "oren2").is_dir() else []):  # game-tree-ok: guarded by is_dir(), a missing game tree passes
    if p.name == Path(__file__).name: continue
    try: txt = p.read_text(encoding="utf-8")
    except OSError: continue
    if BAD.search(txt): bad.append(str(p.relative_to(ROOT)))
assert not bad, 'tests start a literal "bash" (use shutil.which("bash")): ' + ", ".join(bad)

# the first bash on PATH is the one that gets started
d = tempfile.mkdtemp()
fake = Path(d) / ("bash.bat" if os.name == "nt" else "bash")
fake.write_text("@echo FAKEBASH\n" if os.name == "nt" else "#!/bin/sh\necho FAKEBASH\n")
fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
old = os.environ["PATH"]; os.environ["PATH"] = d + os.pathsep + old
try:
    found = shutil.which("bash"); assert found and Path(found).parent == Path(d), found
    if os.name != "nt":
        out = subprocess.run([shutil.which("bash"), "-c", "x"], capture_output=True, text=True).stdout
        assert "FAKEBASH" in out, out
finally: os.environ["PATH"] = old
print("ok")

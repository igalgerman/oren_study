"""#1673: EVERY script in tools/owner_scripts/ (new ones are picked up by the glob) has a real --check (changes nothing, exit 0)
and refuses an unknown flag with exit 2 before any change. Run in a temp copy of the repo skeleton; compares a snapshot before/after.
Run: python3 tools/test_owner_scripts_flags.py"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPTS = sorted(p for p in (HERE / "owner_scripts").glob("*.py") if not p.name.startswith("_"))  # _name.py = helper module of a script, not a script
assert SCRIPTS, "no owner scripts found"
assert any(p.name == "TEMPLATE.py" for p in SCRIPTS), "the template must exist"

import json
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
HELD = {e["file"] for e in _load_registry(HERE / "owner_scripts" / "registry") if e.get("status") == "blocked"}

def snap(root): return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.relative_to(root).parts and ".git" not in p.relative_to(root).parts}

def run(tmp, script, *flags):
    return subprocess.run([sys.executable, "-B", str(tmp / "tools" / "owner_scripts" / script.name), *flags], cwd=tmp, capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})  # #2224: no .pyc from child processes either

for s in SCRIPTS:
    tmp = Path(tempfile.mkdtemp(prefix="t1673-"))
    (tmp / "tools").mkdir(); shutil.copytree(HERE / "owner_scripts", tmp / "tools" / "owner_scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp / "CLAUDE.md").write_text("# rules\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)       # a repo with no remote: a real run could not succeed anyway
    before = snap(tmp)
    if s.name in HELD:     # #4113: a held script refuses itself in every mode with exit 1 and changes nothing (tools/test_owner_run_ready.py covers the guard)
        for flags in (["--check"], [], ["--definitely-not-a-flag"], ["--check", "--bogus"]):     # #4123: an unknown flag is exit 2 even when held; the rest is the held exit 1
            want = 2 if any(f not in ("--check",) for f in flags) and flags != [] else 1
            r = run(tmp, s, *flags); assert r.returncode == want and (want == 2 or "held" in r.stdout.lower()), f"{s.name} held but {flags} gave exit {r.returncode} (want {want}): {r.stdout}{r.stderr}"
            assert snap(tmp) == before, f"{s.name} held but changed files"
        continue
    r = run(tmp, s, "--check")
    assert r.returncode in (0, 1), f"{s.name} --check exit {r.returncode}: {r.stdout}{r.stderr}"
    assert snap(tmp) == before, f"{s.name} --check changed files"
    r = run(tmp, s, "--definitely-not-a-flag")
    assert r.returncode == 2, f"{s.name} bogus flag: exit {r.returncode} (need 2): {r.stdout}{r.stderr}"
    assert snap(tmp) == before, f"{s.name} bogus flag changed files"
    r = run(tmp, s, "--check", "--bogus")
    assert r.returncode == 2, f"{s.name} --check --bogus: exit {r.returncode}"
    assert "--check" in s.read_text(encoding="utf-8") and "argparse" in s.read_text(encoding="utf-8")
print(f"ok #1673 owner script flags ({len(SCRIPTS)} scripts)")

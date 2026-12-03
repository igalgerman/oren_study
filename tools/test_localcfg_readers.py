"""#1837: every read of tools/runner/config.toml goes through tools/runner/localcfg (load / load_file), so the owner's untracked
config.local.toml wins everywhere (runner, watchdog, board, health, ...), not only in some readers.
Fails on any non-test .py under tools/ that names the file "config.toml" in code (a string constant that is the file name or a path
ending in it), outside the short list below of files that name it without reading the runner's settings.
Run: python3 tools/test_localcfg_readers.py"""
import ast, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ALLOWED = {
    "runner/localcfg.py": "the one reader",
    "runner/mainsync.py": "git path of the dirty file in the sync alarm",
    "runner/approver.py": "git path in the owner-merge list",
    "runner/owner_todo.py": "git path in the local-config done check (git status)",
    "runner/health_revert.py": "git path in the auto-revert refusal (no config PR is reverted)",
    "runner/sounds.py": "herdr's own config.toml, not the runner's",
    "split/common.py": "git rename map of the split",
    "owner_scripts/862_merge_secrets.py": "owner script, edits the tracked file itself",
    "owner_scripts/1837_config_local.py": "owner script, moves the overrides out of the tracked file",
}

def names_config(value):
    return value == "config.toml" or value.endswith("/config.toml")

def offenders(root=TOOLS):
    bad = []
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root).as_posix()
        if p.name.startswith("test_") or "/node_modules/" in f"/{rel}" or rel in ALLOWED: continue
        try: tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError): continue
        bad += [f"tools/{rel}:{ln}" for ln in sorted({n.lineno for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and names_config(n.value)})]
    return bad

# the rule catches the shapes the old readers had (self-test on a temp tree)
import tempfile
t = Path(tempfile.mkdtemp(prefix="lcr-")); (t / "runner").mkdir()
(t / "runner" / "x.py").write_text('import tomllib\nC = tomllib.loads((HERE / "config.toml").read_text())\n', encoding="utf-8")
(t / "y.py").write_text('p = str(R / "runner" / "config.toml")\nq = "tools/runner/config.toml"\n# config.toml in a comment is fine\n"""and in a docstring: config.toml"""\n', encoding="utf-8")
(t / "runner" / "localcfg.py").write_text('B = "config.toml"\n', encoding="utf-8")
(t / "runner" / "test_z.py").write_text('B = "config.toml"\n', encoding="utf-8")
got = offenders(t)
assert got == ["tools/runner/x.py:2", "tools/y.py:1", "tools/y.py:2"], got

bad = offenders()
if bad:
    sys.exit("config.toml read without localcfg (#1837: use localcfg.load(dir) or localcfg.load_file(path), so the owner's "
             "config.local.toml wins): " + ", ".join(bad))
missing = [k for k in ALLOWED if not (TOOLS / k).is_file()]
assert not missing, f"stale ALLOWED entries: {missing}"
print("test_localcfg_readers: ok")

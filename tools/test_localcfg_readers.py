"""#1837: every read of tools/runner/config.toml goes through tools/runner/localcfg (load / load_file), so the owner's untracked
config.local.toml wins everywhere (runner, watchdog, board, health, ...), not only in some readers.
Fails on any non-test .py under tools/ that names the file "config.toml" in code (a string constant that is the file name or a path
ending in it), outside the short list below of files that name it without reading the runner's settings.
Non-Python readers (.ts/.tsx/.js/.mjs under tools/, e.g. the oren-lanes panel) cannot import localcfg: a string literal naming the file
there must come with config.local.toml read over it (the same file names it too), else fail (reviewed exceptions: ALLOWED_JS).
Run: python3 tools/test_localcfg_readers.py"""
import ast, re, sys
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
    "owner_scripts/796_game_checkout.py": "owner script, edits the tracked file itself (uncomments one line)",
    "runner/runner.py": "git path of the dirty file in sync_main (#2067), not a read",
    "owner_scripts/2067_game_checkout_key.py": "owner script, moves one key out of the tracked file",
    "owner_scripts/2251_week_stop.py": "owner script, edits only the untracked config.local.toml",
    "owner_scripts/run_all_night.py": "owner script, only saves a copy of the file before the scripts run (no settings read)",
    "owner_scripts/1837_config_local.py": "owner script, moves the overrides out of the tracked file",
}

ALLOWED_JS = {}   # "path": "why" for a reviewed non-Python file that names config.toml without reading the runner's settings
JS_EXT = {".ts", ".tsx", ".js", ".mjs"}
JS_LIT = re.compile(r"""(['"`])[^'"`\n]*(?<![\w.])config\.toml\1""")

def js_offenders(root=TOOLS):
    """Non-test JS/TS files that name config.toml in a string literal but never config.local.toml."""
    bad = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.suffix not in JS_EXT or ".test." in p.name or "/node_modules/" in f"/{rel}" or rel in ALLOWED_JS: continue
        try: text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError): continue
        if "config.local.toml" in text: continue
        bad += [f"tools/{rel}:{i}" for i, l in enumerate(text.splitlines(), 1) if JS_LIT.search(l)]
    return bad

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
(t / "mods").mkdir()
(t / "mods" / "old.tsx").write_text("const CONFIG = 'C:/x/tools/runner/config.toml'\n// config.toml in a comment\n", encoding="utf-8")
(t / "mods" / "new.ts").write_text("const C = 'C:/x/config.toml'\nconst L = C.replace(/config\\.toml$/, 'config.local.toml')\n", encoding="utf-8")
(t / "mods" / "p.test.tsx").write_text("const C = 'config.toml'\n", encoding="utf-8")
(t / "mods" / "q.mjs").write_text('const C = "config.toml"\n', encoding="utf-8")
got = js_offenders(t)
assert got == ["tools/mods/old.tsx:1", "tools/mods/q.mjs:1"], got

bad = offenders() + js_offenders()
if bad:
    sys.exit("config.toml read without localcfg (#1837: use localcfg.load(dir) or localcfg.load_file(path), so the owner's "
             "config.local.toml wins): " + ", ".join(bad))
missing = [k for k in {**ALLOWED, **ALLOWED_JS} if not (TOOLS / k).is_file()]
assert not missing, f"stale ALLOWED entries: {missing}"
print("test_localcfg_readers: ok")

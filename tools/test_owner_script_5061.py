"""#5061 the role routing switch: check changes nothing, on / off, the other keys stay, a broken file is refused, a backup is made."""
import importlib, subprocess, sys, tempfile, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "owner_scripts"))
S = importlib.import_module("5061_role_routing")

root = Path(tempfile.mkdtemp()); run = root / "tools" / "runner"; run.mkdir(parents=True); bak = root / "bak"
loc = run / "config.local.toml"
read = lambda: loc.read_text(encoding="utf-8")
go = lambda **k: S.main(root=root, backup_dir=bak, **k)

assert go() == 1 and not loc.exists(), "not the runner folder: refused"
(run / "localcfg.py").write_text("", encoding="utf-8")
assert go(check=True) == 0 and not loc.exists() and not bak.exists(), "--check changes nothing"

START = 'a = 1   # keep\n\n[role_routing]\nworker = "claude"\n\n[other]\nb = "c"\n'
loc.write_text(START, encoding="utf-8")
assert go() == 0
text = read(); got = tomllib.loads(text)
assert got == {"a": 1, "other": {"b": "c"}, "role_routing": {"worker": "router", "reviewer": "claude", "tester": "claude"}} and "# keep" in text, got
assert (bak / "config.local.toml").read_text(encoding="utf-8") == START, "backup first"
assert go() == 0 and read() == text, "already done"
assert go(on=("worker", "tester")) == 0 and tomllib.loads(read())["role_routing"]["tester"] == "router"
assert go(on=()) == 0 and set(tomllib.loads(read())["role_routing"].values()) == {"claude"}, "--off"

loc.write_text("a = = 1", encoding="utf-8")
assert go() == 1 and read() == "a = = 1", "a broken file is left alone"
loc.write_text('role_routing = "x"\n', encoding="utf-8")
assert go() == 1 and read() == 'role_routing = "x"\n'

sys.path.insert(0, str(HERE / "runner")); import localcfg
assert S.OWNER_FILE == localcfg.OWNER_FILE, "#6177: one owner file"
S.OWNER_FILE = str(root / "owner.toml"); Path(S.OWNER_FILE).write_text("", encoding="utf-8"); loc.write_text(START, encoding="utf-8")
assert go() == 0 and go(on=()) == 0 and read() == START, "#6177: the owner's own file decides: nothing to change, and no failure for script 5755"

p = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "5061_role_routing.py"), "--bogus"], capture_output=True, text=True)
assert p.returncode == 2, p
print("test_owner_script_5061: OK")

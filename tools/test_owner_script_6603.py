"""Owner CLI modes against a fake Antigravity launcher."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import tomllib

if sys.platform == "win32":
    raise SystemExit(0)

src = Path(__file__).parent / "owner_scripts/6603_agy_enable.py"
spec = importlib.util.spec_from_file_location("agy_enable", src)
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)

root = Path(tempfile.mkdtemp(prefix="agy-enable-"))
path = root / "config.local.toml"
backup = root / "backup.json"
original = '# existing settings\n[providers.agy]\nenabled = false # keep this\n[providers.codex]\nenabled = false\n'
path.write_text(original)
calls = []
result = {"status": 1, "readiness": 1, "login": 0}

def launch(mode):
    calls.append(mode)
    return result[mode]

def go(*args):
    calls.clear()
    return owner.main(args, path=path, backup=backup, launch=launch)

assert go("--check") == 1 and calls == ["readiness"]
assert path.read_text() == original and not backup.exists()
assert go() == 1 and calls == ["status", "login", "readiness"]
assert path.read_text() == original and not backup.exists()
result.update(status=0, readiness=0)
assert go("--check") == 0 and calls == ["readiness"]
assert path.read_text() == original and not backup.exists()
assert go() == 0 and calls == ["status", "readiness"]
assert path.read_text() == original.replace("enabled = false #", "enabled = true #")
assert go() == 0 and calls == ["status", "readiness"]
assert go("--undo") == 0 and not calls and path.read_text() == original
result["status"] = 3
assert go() == 1 and calls == ["status"] and path.read_text() == original
absent = root / "absent.toml"
result["status"] = 1
assert owner.main([], path=absent, backup=root / "absent.json", launch=launch) == 0
assert tomllib.loads(absent.read_text()) == {"providers": {"agy": {"enabled": True}}}
assert owner.main(["--undo"], path=absent, backup=root / "absent.json", launch=launch) == 0
assert not absent.exists()
# Undo refuses to overwrite a later edit.
result["status"] = 0
assert go() == 0
edited = path.read_text() + "\n# later edit\n"
path.write_text(edited)
assert go("--undo") == 1 and path.read_text() == edited and not calls
registry = json.loads((src.parent / "registry/6603.json").read_text())
assert registry["file"] == src.name and registry["kind"] == "owner-only"
cards = json.loads((src.parents[1] / "runner/owner_todo_seed.json").read_text(encoding="utf-8"))
card = next(c for c in cards if c["slug"] == "agy-enable-6603")
assert card["issue"] == 6603 and card["project"] == "infra" and src.name in card["steps_he"][0]
print("ok #6603 owner enable and undo")

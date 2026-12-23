# #5281: the owner script registry is one small file per script, registry/<id>.json, so two new scripts never touch the same lines.
# The ONE reader (owner_run.load_registry, script_gate, _start). The leading _ keeps the flag test from running it as a script.
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent

def load(path=None):
    """-> the entries, oldest first. `path`: a registry folder, or a `<folder>/registry.json` path (the folder next to it when that file is
    not there; a single {"scripts": [...]} file, as the tests write, still reads). Raises OSError / ValueError / KeyError like one file did."""
    p = Path(path or HERE / "registry")
    if p.name == "registry.json" and not p.exists(): p = p.with_suffix("")
    if not p.is_dir(): return json.loads(p.read_text(encoding="utf-8"))["scripts"]
    reg = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(p.glob("*.json"))]
    return sorted(reg, key=lambda e: (str(e.get("added") or ""), str(e.get("id"))))

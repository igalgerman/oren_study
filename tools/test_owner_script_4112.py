"""#4112 owner script: replaces words only, fits the CLAUDE.md cap, prints its exact diff, refuses unknown flags, is registered; and the wording gate
refuses ITS OWN diff (it changes who may run what: owner-only). Run: python3 tools/test_owner_script_4112.py"""
import importlib.util, json, subprocess, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("s4112", R / "tools/owner_scripts/4112_wording_gate_rule.py"); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
sys.path.insert(0, str(R / "tools/runner")); import wording_gate as W
text = subprocess.run(["git", "show", "origin/main:CLAUDE.md"], cwd=R, capture_output=True, text=True, encoding="utf-8").stdout or (R / "CLAUDE.md").read_text(encoding="utf-8")
if S.MARK not in text:
    new, err = S.apply(text); assert not err, err
    assert len(new) <= 10500 and "wording_gate.py" in new and "never auto-run" in new
    assert new.count("hard stops allow") == text.count("hard stops allow")             # the hard-stop wording stays
    d = S.unified(text, new); assert d.startswith("--- a/CLAUDE.md") and "+wording-only" not in d[:0] and W.refusal(d), "its own diff is owner-only"
assert S.apply("nothing here")[1] and S.apply(text + text)[1] if S.MARK not in text else True        # a missing / doubled sentence = error
p = subprocess.run([sys.executable, str(R / "tools/owner_scripts/4112_wording_gate_rule.py"), "--bogus"], capture_output=True); assert p.returncode == 2
import sys as _sys; _sys.path.insert(0, str(R / "tools/owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
assert any(e["file"] == "4112_wording_gate_rule.py" and e["kind"] == "owner-only" for e in _load_registry(R / "tools/owner_scripts" / "registry"))
print("owner script 4112: ok")

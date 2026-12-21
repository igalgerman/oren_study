"""#2431: owner scripts must not print `python3` (the broken Store alias on the owner's PC) in their next-step / undo lines.
They print the python path from config (`owner_python`) through the one helper tools/owner_scripts/_py.py.
Fails with the list of scripts that print python3 in a print()/out() call. Run: python3 tools/test_owner_scripts_python.py"""
import ast, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
OS = HERE / "owner_scripts"
SCRIPTS = sorted(p for p in OS.glob("*.py") if not p.name.startswith("_"))
assert any(p.name == "TEMPLATE.py" for p in SCRIPTS)

def strings(node):
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str): yield n.value

def printers(tree):
    """Names bound to a string at module level that contain python3 (e.g. SELF = "python3 ...") are printed later: count them too."""
    bad_names = {t.id for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(x, str) and "python3" in x for x in strings(n.value))
                 for t in n.targets if isinstance(t, ast.Name) and t.id == "SELF"}
    return bad_names

offenders = []
for s in SCRIPTS:
    tree = ast.parse(s.read_text(encoding="utf-8"))
    names = printers(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("print", "out"):
            if any("python3" in t for a in n.args for t in strings(a)) or any(isinstance(x, ast.Name) and x.id in names for a in n.args for x in ast.walk(a)):
                offenders.append(f"{s.name}:{n.lineno}")
    if names: offenders.append(f"{s.name} (SELF holds python3)")
assert not offenders, "owner scripts print python3 (use _py.cmd(...) from owner_scripts/_py.py): " + ", ".join(offenders)

# the helper: config key wins, default is the miniforge path, command text is path + args
sys.path.insert(0, str(OS))
import _py
assert _py.DEFAULT == "C:/Users/97254/miniforge3/python.exe"
assert _py.cmd("tools/x.py --check", python="D:/p/python.exe") == f"D:/p/python.exe {_py.main_checkout()}/tools/x.py --check", "#4100: the printed command names the script by its full path"
assert _py.python({"owner_python": "E:/q/python.exe"}) == "E:/q/python.exe"
assert _py.python({}) == _py.DEFAULT
assert "python3" not in _py.cmd("a.py")
assert "TEMPLATE" and "_py" in (OS / "TEMPLATE.py").read_text(encoding="utf-8"), "TEMPLATE.py must use the helper"
print(f"ok #2431 owner scripts print the configured python ({len(SCRIPTS)} scripts)")

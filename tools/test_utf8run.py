"""#1111: every text-mode subprocess call in tools/ reads UTF-8 (never the console code page, cp1255 on the owner's PC).
Run: python3 tools/test_utf8run.py"""
import ast, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import utf8run

# 1. the helper: UTF-8 whatever the console code page (Hebrew survives; a bad byte is replaced, never raises)
code = "import sys; sys.stdout.buffer.write('שלום'.encode('utf-8') + b'\\x81!')"
env = {**os.environ, "PYTHONIOENCODING": "cp1255"}
r = utf8run.run([sys.executable, "-c", code], capture_output=True, env=env)
assert r.returncode == 0 and r.stdout.startswith("שלום") and r.stdout.endswith("!"), repr(r.stdout)
assert isinstance(r.stdout, str)
r = utf8run.run([sys.executable, "-c", "import sys; print(sys.stdin.read())"], capture_output=True, input="שלום")   # input too
assert r.stdout.strip() == "שלום", r.stdout

# 2. no text-mode subprocess call without an encoding anywhere in tools/ (test files excluded)
bad = []
for p in sorted(HERE.rglob("*.py")):
    if p.name.startswith("test_") or p.name.endswith("_test.py") or "__pycache__" in p.parts: continue
    try: tree = ast.parse(p.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError): continue
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("run", "Popen", "check_output", "check_call")): continue
        v = n.func.value
        if not (isinstance(v, ast.Name) and v.id in ("subprocess", "RUN")): continue
        kw = {k.arg for k in n.keywords}
        if kw & {"text", "universal_newlines"} and "encoding" not in kw: bad.append(f"{p.relative_to(HERE)}:{n.lineno}")
assert not bad, "text-mode subprocess call without encoding (use tools/utf8run.run): " + ", ".join(bad)
print("utf8run tests OK")

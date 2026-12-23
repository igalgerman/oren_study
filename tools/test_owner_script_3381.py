"""#3381: owner script 3381_delete_trigger_secrets.py with a fake gh: --check lists only the two NAMES and whether they exist and changes nothing;
it refuses (exit 1, nothing deleted) while cloud-trigger.yml is on main or a file still names them; a run deletes only after the owner types `yes`
(anything else = nothing deleted), says there is no backup and prints the undo line; a missing secret is skipped; an unknown flag exits 2.
Run: python3 tools/test_owner_script_3381.py"""
import importlib.util, io, contextlib, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner3381", HERE / "owner_scripts" / "3381_delete_trigger_secrets.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
A, B = "CLAUDE_TRIGGER_URL", "CLAUDE_TRIGGER_TOKEN"
assert S.NAMES == (A, B)

class Gh:
    def __init__(s, names): s.names = list(names); s.calls = []
    def __call__(s, *args):
        s.calls.append(args)
        if args[:2] == ("secret", "list"): return 0, "\n".join(s.names)
        if args[:2] == ("secret", "delete"): s.names.remove(args[2]); return 0, ""
        return 1, "?"
def run(gh, answer="yes", workflow=False, named=(), **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = S.main(gh=gh, ask=lambda q: answer, workflow_on_main=lambda: workflow, files_naming=lambda: list(named), **kw)
    return rc, out.getvalue()
dels = lambda g: [c for c in g.calls if c[:2] == ("secret", "delete")]

g = Gh([A, B, "OTHER"]); rc, o = run(g, check=True)
assert rc == 0 and not dels(g) and A in o and B in o and "OTHER" not in o and "exist" in o, o
g = Gh(["OTHER"]); rc, o = run(g, check=True); assert rc == 0 and "not set" in o and "OTHER" not in o, o
for kw in ({"workflow": True}, {"named": ["x.md"]}):
    g = Gh([A, B]); rc, o = run(g, check=True, **kw); assert rc == 1 and not dels(g) and "Nothing changed" in o, o
    g = Gh([A, B]); rc, o = run(g, **kw); assert rc == 1 and not dels(g), o
g = Gh([A, B, "OTHER"]); rc, o = run(g, answer="no"); assert rc == 1 and not dels(g) and g.names == [A, B, "OTHER"], o
g = Gh([A, B, "OTHER"]); rc, o = run(g)
assert rc == 0 and g.names == ["OTHER"] and "no backup" in o.lower() and "gh secret set " + A in o and "gh secret set " + B in o, o
g = Gh([B]); rc, o = run(g); assert rc == 0 and g.names == [] and len(dels(g)) == 1, o
g = Gh([]); rc, o = run(g); assert rc == 0 and not dels(g) and "already" in o.lower(), o
# unknown flag -> exit 2 before any change
r = subprocess.run([sys.executable, "-B", str(HERE / "owner_scripts" / "3381_delete_trigger_secrets.py"), "--nope"], capture_output=True, text=True)
assert r.returncode == 2, r.returncode
print("ok #3381 delete the two cloud-trigger secrets")

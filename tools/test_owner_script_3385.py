"""#3385: owner script 3319_signin_after_update.py, with a fake registry: --check changes nothing and says on/off/unset (+ a blocking policy),
a run saves the old value first and sets only OptOut=0, already on = nothing changed, no admin = nothing changed, --undo restores (absent = removed again),
a system with no registry prints the Settings path. Run: python3 tools/test_owner_script_3385.py"""
import importlib.util, io, contextlib, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner3385", HERE / "owner_scripts" / "3319_signin_after_update.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

class Fake:
    """dict (key, name) -> int; the same four calls the script uses."""
    def __init__(s, d=None): s.d = dict(d or {}); s.writes = 0
    def get(s, key, name): return s.d.get((key, name))
    def put(s, key, name, v): s.d[(key, name)] = v; s.writes += 1
    def drop(s, key, name): s.d.pop((key, name), None); s.writes += 1
SID = "S-1-5-21-1"
K = S.user_key(SID); P = (S.POLICY_KEY, S.POLICY_NAME)
def run(reg, bk, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = S.main(reg=reg, sid=SID, admin=kw.pop("admin", True), backup_dir=bk, **kw)
    return rc, out.getvalue()
bk = Path(tempfile.mkdtemp(prefix="t3385-"))

r = Fake(); rc, o = run(r, bk, check=True)
assert rc == 0 and r.writes == 0 and "unset" in o and not list(bk.iterdir()), o
r = Fake({(K, S.NAME): 1}); rc, o = run(r, bk, check=True); assert "off" in o and r.writes == 0
r = Fake({(K, S.NAME): 0}); rc, o = run(r, bk, check=True); assert " on" in o and r.writes == 0
r = Fake({P: 1}); rc, o = run(r, bk, check=True); assert "DisableAutomaticRestartSignOn" in o and r.writes == 0

r = Fake(); rc, o = run(r, bk, admin=False); assert rc == 1 and r.writes == 0 and "administrator" in o
r = Fake({P: 1}); rc, o = run(r, bk); assert rc == 1 and r.writes == 0, "a blocking policy: nothing changed"
r = Fake({(K, S.NAME): 0}); rc, o = run(r, bk); assert rc == 0 and r.writes == 0 and "Already" in o

r = Fake({(K, S.NAME): 1, ("other", "x"): 5}); rc, o = run(r, bk)
assert rc == 0 and r.d == {(K, S.NAME): 0, ("other", "x"): 5} and "Undo" in o and "--undo" in o, (r.d, o)
rc, o = run(r, bk, undo=True); assert rc == 0 and r.d[(K, S.NAME)] == 1 and r.d[("other", "x")] == 5, r.d

bk2 = Path(tempfile.mkdtemp(prefix="t3385-"))
r = Fake(); rc, o = run(r, bk2); assert rc == 0 and r.d == {(K, S.NAME): 0}
rc, o = run(r, bk2, undo=True); assert rc == 0 and r.d == {}, "absent before = removed again"
r = Fake(); rc, o = run(r, Path(tempfile.mkdtemp(prefix="t3385-")), undo=True); assert rc == 1 and r.writes == 0, "no backup: nothing changed"

out = io.StringIO()
with contextlib.redirect_stdout(out): rc = S.main(reg=None, check=False)
assert rc == 1 and "Sign-in options" in out.getvalue(), out.getvalue()
print("ok #3385 sign in after update")

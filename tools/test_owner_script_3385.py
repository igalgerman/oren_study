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
        kw.setdefault("elevated", ("PC\\user1", SID)); kw.setdefault("interactive", ("PC\\user1", SID))
        rc = S.main(reg=reg, admin=kw.pop("admin", True), backup_dir=bk, **kw)
    return rc, out.getvalue()
bk = Path(tempfile.mkdtemp(prefix="t3385-"))

r = Fake(); rc, o = run(r, bk, check=True)
assert rc == 0 and r.writes == 0 and "unset" in o and not list(bk.iterdir()), o
r = Fake({(K, S.NAME): 1}); rc, o = run(r, bk, check=True); assert "off" in o and r.writes == 0
r = Fake({(K, S.NAME): 0}); rc, o = run(r, bk, check=True); assert " on" in o and r.writes == 0
r = Fake({P: 1}); rc, o = run(r, bk, check=True); assert "DisableAutomaticRestartSignOn" in o and r.writes == 0

r = Fake(); rc, o = run(r, bk, admin=False); assert rc == 1 and r.writes == 0 and "administrator" in o
r = Fake({P: 1}); rc, o = run(r, bk); assert rc == 1 and r.writes == 0 and "Blocked by policy" in o and "Turn it on by hand" not in o, o
r = Fake({(K, S.NAME): 0}); rc, o = run(r, bk); assert rc == 0 and r.writes == 0 and "Already" in o

r = Fake({(K, S.NAME): 1, ("other", "x"): 5}); rc, o = run(r, bk)
assert rc == 0 and r.d == {(K, S.NAME): 0, ("other", "x"): 5} and "Undo" in o and "--undo" in o, (r.d, o)
rc, o = run(r, bk, undo=True); assert rc == 0 and r.d[(K, S.NAME)] == 1 and r.d[("other", "x")] == 5, r.d

bk2 = Path(tempfile.mkdtemp(prefix="t3385-"))
r = Fake(); rc, o = run(r, bk2); assert rc == 0 and r.d == {(K, S.NAME): 0}
rc, o = run(r, bk2, undo=True); assert rc == 0 and r.d == {}, "absent before = removed again"
r = Fake(); rc, o = run(r, Path(tempfile.mkdtemp(prefix="t3385-")), undo=True); assert rc == 1 and r.writes == 0, "no backup: nothing changed"

# #3385 fix round: account checks
r = Fake(); rc, o = run(r, bk, check=True); assert "PC\\user1" in o and SID in o and r.writes == 0, "--check prints the user name and SID"
r = Fake(); rc, o = run(r, bk, elevated=("PC\\otheradmin", "S-1-5-21-2"))
assert rc == 1 and r.d == {} and r.writes == 0 and "not the signed-in user" in o, o
r = Fake(); rc, o = run(r, bk, check=True, elevated=("PC\\otheradmin", "S-1-5-21-2")); assert rc == 1 and r.writes == 0
r = Fake(); rc, o = run(r, bk, interactive=None); assert rc == 1 and r.d == {} and "Cannot tell which user" in o
def boom(): raise OSError("no powershell")
r = Fake(); S.interactive_user = boom; rc, o = run(r, bk, interactive="lookup"); assert rc == 1 and r.d == {} and "Cannot read" in o, o
# --undo restores the saved account and key, never the current SID
bk3 = Path(tempfile.mkdtemp(prefix="t3385-")); OTHER = "S-1-5-21-9"
r = Fake({(K, S.NAME): 1}); rc, o = run(r, bk3); assert rc == 0
r.d[(S.user_key(OTHER), S.NAME)] = 1
rc, o = run(r, bk3, undo=True, elevated=("PC\\otheradmin", OTHER), interactive=("PC\\x", OTHER))
assert rc == 0 and r.d[(K, S.NAME)] == 1 and r.d[(S.user_key(OTHER), S.NAME)] == 1 and SID in o, (r.d, o)
import json
for bad in ("not json{", "[]", json.dumps({"key": K, "name": S.NAME, "old": 1}),
            json.dumps({"key": S.user_key(OTHER), "name": S.NAME, "old": 1, "sid": SID}),
            json.dumps({"key": K, "name": "Other", "old": 1, "sid": SID}), json.dumps({"key": K, "name": S.NAME, "old": 7, "sid": SID})):
    b = Path(tempfile.mkdtemp(prefix="t3385-")); (b / "3319_signin_after_update.json").write_text(bad, encoding="utf-8")
    r = Fake({(K, S.NAME): 0}); rc, o = run(r, b, undo=True); assert rc == 1 and r.writes == 0 and r.d == {(K, S.NAME): 0}, (bad, o)

out = io.StringIO()
with contextlib.redirect_stdout(out): rc = S.main(reg=None, check=False)
assert rc == 1 and "Sign-in options" in out.getvalue(), out.getvalue()
print("ok #3385 sign in after update")

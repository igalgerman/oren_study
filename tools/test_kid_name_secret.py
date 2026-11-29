# #791 tools/kid_name_secret.py with a fake gh and an invented name: the forms reach gh on stdin only, nothing prints them.
import contextlib, io, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kid_name_secret as K

NAMES = ["# the kid", "Zivo", "זיבו", "זִיבוֹ", "זִיבֵו"]       # invented; a second nikud spelling is ignored (first one wins)
calls = []
class R:
    def __init__(s, rc): s.returncode, s.stdout, s.stderr = rc, "", ""
def fake(rc):
    def run(cmd, **kw): calls.append((cmd, kw.get("input"))); return R(rc)
    return run

def out_of(*a, **kw):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = K.main(*a, **kw)
    return rc, b.getvalue()

f = K.forms([n for n in NAMES if not n.startswith("#")])
assert f == {"en": "Zivo", "he": "זיבו", "he_nikud": "זִיבוֹ"}, f

rc, out = out_of(["--set", "--repo", "o/r"], run=fake(0), names=NAMES[1:])
assert rc == 0 and len(calls) == 1, (rc, calls)
cmd, stdin = calls[0]
assert cmd == ["gh", "secret", "set", "KID_NAME", "--repo", "o/r"], cmd          # the value is never on the command line
assert json.loads(stdin) == f, stdin                                             # byte-exact forms, JSON on stdin
assert not any(x in out for x in ("Zivo", "זיבו", "זִיבוֹ")) and "KID_NAME set on o/r" in out, out

calls.clear(); rc, out = out_of(["--set", "--repo", "o/r"], run=fake(1), names=NAMES[1:])
assert rc == 1 and "failed" in out and "Zivo" not in out, out

calls.clear(); rc, out = out_of(["--check"], run=fake(0), names=NAMES[1:])
assert rc == 0 and not calls and "he_nikud" in out and "Zivo" not in out, out    # --check never calls gh

rc, out = out_of(["--set"], run=fake(0), names=["Zivo", "זיבו"])               # no nikud line: refuses, names the missing kind only
assert rc == 1 and "he_nikud" in out and "Zivo" not in out and not calls, out
rc, out = out_of(["--set"], run=fake(0), names=["Zivo", "זיבו", "דָּנִי"])        # a nikud line of another name: refuses
assert rc == 1 and "not the same name" in out and not calls, out
calls.clear(); rc, out = out_of(["--set", "--game"], run=fake(0), names=NAMES[1:])
assert rc == 0 and calls[0][0][-1] == (K.repos.GAME or K.repos.INFRA), calls                           # --game: the GAME repo (cutover)
print("ok: kid_name_secret sets KID_NAME from stdin, never prints a form")

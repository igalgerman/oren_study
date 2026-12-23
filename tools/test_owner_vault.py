"""#4117 tools/owner_scripts/_vault.py: save a secret in Bitwarden (confirm by name, then lock), clipboard, install of bw. A FAKE bw program: no test touches a real vault or the network.
Run: python3 tools/test_owner_vault.py"""
import hashlib, importlib.util, io, json, os, stat, sys, tempfile, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sp = importlib.util.spec_from_file_location("vault4117", HERE / "owner_scripts" / "_vault.py"); V = importlib.util.module_from_spec(sp); sp.loader.exec_module(V)

SECRET = "fk_Zq9XvT3mLw8RbN2cYd7HgPa5KsUe1JoFi4Ct6"      # a made-up value; every check below looks for it
SESSION = "sess-Qm4Tz9Lw2Xe7Rb8Vn3Cy5Hd1Kf6Ja0Pu"            # a made-up BW_SESSION

FAKE = r'''#!/usr/bin/env python3
import base64, json, os, sys
D = os.environ["FAKE_BW_DIR"]
def log(kind, text):
    with open(os.path.join(D, kind + ".log"), "a", encoding="utf-8") as f: f.write(text + "\n")
args = sys.argv[1:]; log("argv", json.dumps(args))
stdin = "" if sys.stdin.isatty() else sys.stdin.read()
if stdin: log("stdin", stdin)
items_f = os.path.join(D, "items.json")
items = json.load(open(items_f)) if os.path.exists(items_f) else []
cmd = args[0]
if cmd == "status":
    st = os.environ.get("FAKE_BW_STATUS") or ("unlocked" if os.environ.get("BW_SESSION") == os.environ["FAKE_BW_GOOD"] else "locked")
    print(json.dumps({"status": st})); sys.exit(0)
if cmd == "lock": open(os.path.join(D, "locked"), "w").write("1"); print("Your vault is locked."); sys.exit(0)
if cmd == "list": print(json.dumps([i for i in items if args[3].lower() in i["name"].lower()])); sys.exit(0)
if cmd in ("create", "edit"):
    if os.environ.get("FAKE_BW_FAIL"): print("boom " + base64.b64decode(stdin).decode(), file=sys.stderr); sys.exit(1)
    item = json.loads(base64.b64decode(stdin))
    if cmd == "create": item["id"] = "id-%d" % (len(items) + 1); items.append(item)
    else: items = [item if i["id"] == args[2] else i for i in items]
    json.dump(items, open(items_f, "w")); print(json.dumps(item)); sys.exit(0)
sys.exit(3)
'''

def world(items=None, status=None, session=SESSION, fail=False):
    T = Path(tempfile.mkdtemp(prefix="t4117-")); d, bindir, home = T / "state", T / "bin", T / "home"
    for p in (d, bindir, home): p.mkdir()
    (bindir / "bw").write_text(FAKE, encoding="utf-8"); (bindir / "bw").chmod(0o755)
    if items is not None: (d / "items.json").write_text(json.dumps(items))
    env = {"PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""), "FAKE_BW_DIR": str(d), "FAKE_BW_GOOD": SESSION}
    if session: env["BW_SESSION"] = session
    if status: env["FAKE_BW_STATUS"] = status
    if fail: env["FAKE_BW_FAIL"] = "1"
    return T, d, home, env

def answers(*a):
    it = iter(a)
    def ask(q):
        try: return next(it)
        except StopIteration: raise EOFError
    return ask

def go(env, home, ask, **k):
    lines = []; before = dict(os.environ)
    r = V.offer("FACTORY_READ_KEY", SECRET, ask=ask, out=lines.append, env=env, home=home, **k)
    assert dict(os.environ) == before, "offer changed the process environment"
    return r, "\n".join(lines)

def log(d, kind):
    f = d / (kind + ".log"); return f.read_text(encoding="utf-8") if f.exists() else ""

def tree_text(T):
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in T.rglob("*") if p.is_file() and p.name not in ("items.json", "stdin.log", "bw"))

def no_leak(T, d, out):
    """The value and the session key are in no output, no argv, no log and no file (except the item store, which is the vault itself, and the one stdin payload the vault receives)."""
    assert SECRET not in out and SESSION not in out, out
    assert SECRET not in log(d, "argv") and SESSION not in log(d, "argv"), "a secret was on a command line"
    assert SECRET not in tree_text(T) and SESSION not in tree_text(T), "a secret was written to a file"

# 1. create: saved, confirmed by NAME, locked at the end, value only on stdin, nothing leaked
T, d, home, env = world(items=[])
r, out = go(env, home, answers("y", "n"))
saved = json.loads((d / "items.json").read_text())
assert r == {"bitwarden": True, "clipboard": False}, r
assert len(saved) == 1 and saved[0]["name"] == "FACTORY_READ_KEY" and saved[0]["login"]["password"] == SECRET
assert "created and confirmed" in out and "FACTORY_READ_KEY" in out
assert (d / "locked").exists(), "bw lock did not run"
assert json.loads(log(d, "argv").splitlines()[-1])[0] == "lock", "lock is not the last bw call"
cmds = [json.loads(l)[:2] for l in log(d, "argv").splitlines()]
assert cmds.index(["list", "items"]) < cmds.index(["create", "item"]) and cmds.count(["list", "items"]) == 2, ("name is read back after the save", cmds)
no_leak(T, d, out)

# 2. update: an item with the same name is edited in place (no second item), other fields stay
T, d, home, env = world(items=[{"id": "id-9", "type": 1, "name": "FACTORY_READ_KEY", "notes": "old note", "login": {"username": "u", "password": "old"}}, {"id": "id-3", "type": 1, "name": "OTHER", "login": {"password": "x"}}])
r, out = go(env, home, answers("y", "n"))
saved = json.loads((d / "items.json").read_text())
assert r["bitwarden"] and len(saved) == 2 and "updated and confirmed" in out
mine = next(i for i in saved if i["id"] == "id-9"); assert mine["login"] == {"username": "u", "password": SECRET} and mine["notes"] == "old note"
assert next(i for i in saved if i["id"] == "id-3")["login"]["password"] == "x"
no_leak(T, d, out)

# 2b. two items with the same name: nothing is touched
T, d, home, env = world(items=[{"id": "a", "type": 1, "name": "FACTORY_READ_KEY"}, {"id": "b", "type": 1, "name": "FACTORY_READ_KEY"}])
r, out = go(env, home, answers("y", "n")); assert not r["bitwarden"] and "2 items" in out and "create" not in log(d, "argv") and "edit" not in log(d, "argv")

# 3. bw fails to save: carried on, the value is not echoed from bw's error text, and bw lock still ran
T, d, home, env = world(items=[], fail=True)
r, out = go(env, home, answers("y", "n"))
assert r["bitwarden"] is False and "refused" in out and (d / "locked").exists()
no_leak(T, d, out)

# 4. locked (no BW_SESSION): the ONE fix command is printed, nothing is saved, carried on, and the secret is not asked for again
T, d, home, env = world(items=[], session=None)
r, out = go(env, home, answers("y", "n"))
assert not r["bitwarden"] and "locked" in out and V.UNLOCK in out and "create" not in log(d, "argv"), out
assert (d / "locked").exists()
no_leak(T, d, out)
# 4b. not logged in: the login command is printed
T, d, home, env = world(items=[], status="unauthenticated")
r, out = go(env, home, answers("y", "n")); assert not r["bitwarden"] and V.LOGIN in out and "create" not in log(d, "argv")

# 5. the owner says no (or there is no terminal): no bw call at all
T, d, home, env = world(items=[])
r, out = go(env, home, answers("n", "n")); assert r == {"bitwarden": False, "clipboard": False} and log(d, "argv") == ""
r, out = go(env, home, answers()); assert r == {"bitwarden": False, "clipboard": False} and log(d, "argv") == ""      # EOF = no terminal

# 6. the clipboard: copied, then cleared after Enter; the value is never printed
calls = []
T, d, home, env = world(items=[])
r, out = go(env, home, answers("n", "y", ""), clipboard=lambda t: calls.append(t) or True)
assert calls == [SECRET, ""] and r["clipboard"] and "cleared" in out and SECRET not in out
# 6b. even if nobody presses Enter (stdin closed) the clipboard is cleared
calls.clear(); r, out = go(env, home, answers("n", "y"), clipboard=lambda t: calls.append(t) or True); assert calls == [SECRET, ""]
# 6c. no clipboard tool: said, nothing breaks
r, out = go(env, home, answers("n", "y"), clipboard=lambda t: False); assert not r["clipboard"] and "No clipboard tool" in out
# 6d. both offers in one run
calls.clear(); r, out = go(env, home, answers("y", "y", ""), clipboard=lambda t: calls.append(t) or True); assert r["bitwarden"] and r["clipboard"]

# 7. an unexpected crash inside never reaches the script (offer never raises) and never prints the value
def boom(*a, **k): raise RuntimeError("x " + SECRET)
T, d, home, env = world(items=[])
r, out = go(env, home, answers("n", "y"), clipboard=boom); assert "failed (RuntimeError)" in out and SECRET not in out

# 8. bw missing: installed from the pinned release after its SHA-256 file matches, then used; a mismatch installs nothing
NOBW = str(Path(sys.executable).resolve().parent)       # a PATH that holds python (the fake bw needs it) and no bw
assert not (Path(NOBW) / "bw").exists()
def zipped(plat):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z: z.writestr("bw.exe" if plat == "win32" else "bw", FAKE)
    return b.getvalue()
def releases(plat, good=True):
    zb = zipped(plat); name = V.platform_name(plat); v = V.BW_VERSION; asked = []
    sha = hashlib.sha256(zb if good else b"other").hexdigest()
    files = {f"bw-{name}-{v}.zip": zb, f"bw-{name}-sha256-{v}.txt": (sha + "\n").encode()}
    def get(url): asked.append(url); return files[url.rsplit("/", 1)[1]]
    return get, asked
T, d, home, env = world(items=[]); env["PATH"] = NOBW      # no bw on PATH
get, asked = releases("linux")
r, out = go(env, home, answers("y", "n"), get=get, plat="linux", run=lambda cmd, **k: __import__("subprocess").run(cmd, **k))
assert r["bitwarden"], out
assert (home / "bin" / "bw").is_file() and all(u.startswith("https://github.com/bitwarden/clients/releases/download/cli-v" + V.BW_VERSION + "/") for u in asked), asked
assert "pinned version" in out and V.LOGIN not in out.split("Installed")[0]
no_leak(T, d, out)
T, d, home, env = world(items=[]); env["PATH"] = NOBW
get, asked = releases("linux", good=False)
r, out = go(env, home, answers("y", "n"), get=get, plat="linux")
assert not r["bitwarden"] and "does not match" in out and not (home / "bin").exists() and log(d, "argv") == "", out
get, _ = releases("win32"); p = V.install(home, get, lambda *a: None, plat="win32"); assert p and p.endswith("bw.exe") and (home / "bin" / "bw.exe").is_file()
def offline(url): raise OSError("no network")
T, d, home, env = world(items=[]); env["PATH"] = NOBW
r, out = go(env, home, answers("y", "n"), get=offline, plat="linux"); assert not r["bitwarden"] and "by hand" in out and "Carrying on" in out
# 8b. the private bin folder is found next time without PATH
T, d, home, env = world(items=[]); env["PATH"] = NOBW; (home / "bin").mkdir(); (home / "bin" / "bw").write_text(FAKE); (home / "bin" / "bw").chmod(0o755)
assert V.find_bw(env, home, "linux") == str(home / "bin" / "bw")

# 8b. #4164: bw only in the private folder: every message that tells him to run it uses the FULL path in a form PowerShell runs; on PATH the short form stays
def private(status=None):
    T, d, home, env = world(items=[], status=status); env["PATH"] = NOBW
    home = T / "ho me's"; (home / "bin").mkdir(parents=True); (home / "bin" / "bw").write_text(FAKE); (home / "bin" / "bw").chmod(0o755)
    return T, d, home, env
q = lambda p: "'" + str(p).replace("'", "''") + "'"
for st, want in (("unauthenticated", "& {p} login"), ("locked", "$env:BW_SESSION = (& {p} unlock --raw)")):
    T, d, home, env = private(st); full = home / "bin" / "bw"
    r, out = go(env, home, answers("y", "n"), plat="linux")
    assert not r["bitwarden"] and want.format(p=q(full)) in out, out
    assert " bw login" not in out and "(bw unlock" not in out, out
    no_leak(T, d, out)
    assert json.loads(log(d, "argv").splitlines()[-1])[0] == "lock"
T, d, home, env = world(items=[], status="unauthenticated"); r, out = go(env, home, answers("y", "n"))
assert "run  bw login  then  $env:BW_SESSION = (bw unlock --raw)" in out and "&" not in out, out
T, d, home, env = world(items=[], status="locked"); r, out = go(env, home, answers("y", "n")); assert "$env:BW_SESSION = (bw unlock --raw)" in out and "&" not in out, out
T, d, home, env = world(items=[]); env["PATH"] = NOBW; get, asked = releases("linux"); home = T / "ho me's"
r, out = go(env, home, answers("y", "n"), get=get, plat="linux"); got = home / "bin" / "bw"
assert "run: & " + q(got) + " login" in out, out

# 9. the module never puts a value or a session on a command line by construction: the only bw arguments are fixed words, the name and an item id
src = (HERE / "owner_scripts" / "_vault.py").read_text(encoding="utf-8")
assert "--session" not in src.replace("never as an argument", ""), "BW_SESSION must reach bw through the environment, not --session"

# 10. the real owner script that shows a key hands it over (3445) and the flag test still sees no stray script
s3445 = (HERE / "owner_scripts" / "3445_factory_read_key.py").read_text(encoding="utf-8")
assert "_vault" in s3445 and "keep(NAME, key)" in s3445, "3445 does not offer to keep its key"
print("ok: test_owner_vault")

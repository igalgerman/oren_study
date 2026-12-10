"""#3390: the owner script that saves the canary test-device cookie (#3151): --check says only present / missing, never the value; an unknown flag exits 2; the value is never printed;
backup note first; undo = --revoke; registered in registry.json as owner-only + secret (never auto-run); the file is the one game_canary reads. Fake cookie only.
Run: python3 tools/test_owner_script_3390.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
def load(name, p):
    s = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
SCRIPT = HERE / "owner_scripts" / "3390_canary_cookie.py"
S = load("o3390", SCRIPT)
sys.path.insert(0, str(HERE / "runner")); sys.path.insert(0, str(HERE))
import game_canary as GC
COOKIE = "__Host-fam=v1." + "a" * 32 + "." + "b" * 64

def run(home, v=COOKIE, **kw):
    lines = []; asked = []
    rc = S.main(home=home, getkey=lambda p: (asked.append(p), v)[1], out=lines.append, **kw)
    return rc, "\n".join(lines), asked

h = Path(tempfile.mkdtemp()); f = h / "canary_cookie"
assert S.NAME == "canary_cookie"
rc, o, asked = run(h, check=True)                                  # --check, nothing saved: only 'missing', changes nothing
assert rc == 0 and o == "canary-cookie: missing" and not list(h.rglob("*")) and not asked, o
rc, o, asked = run(h)                                              # real run: backup note first, then saved, value never printed
assert rc == 0 and f.read_text().strip() == COOKIE and COOKIE not in o and o.index("Backup") < o.index("Done") and "--revoke" in o, o
if os.name == "posix": assert oct(f.stat().st_mode & 0o777) == "0o600"
assert [p for p in h.rglob("*") if p.is_file() and COOKIE in p.read_text()] == [f], "only the cookie file holds the value"
assert GC.read_cookie(h) == COOKIE, "the canary reads the file this script writes"
rc, o, asked = run(h, check=True); assert rc == 0 and o == "canary-cookie: present" and COOKIE not in o   # --check, saved: only 'present'
rc, o, asked = run(h); assert rc == 0 and "already holds" in o and not asked and COOKIE not in o
for label, v in (("not a cookie", "short"), ("empty", ""), ("wrong signature", "__Host-fam=v1." + "a" * 32 + ".zz")):
    h2 = Path(tempfile.mkdtemp()); rc, o, _ = run(h2, v=v)
    assert rc == 1 and "Nothing changed" in o and not list(h2.rglob("*")), (label, o)
h4 = Path(tempfile.mkdtemp()); rc, o, _ = run(h4, v=COOKIE[len("__Host-fam="):]); assert rc == 0 and (h4 / "canary_cookie").read_text().strip() == COOKIE   # the bare v1... value is accepted
h3 = Path(tempfile.mkdtemp()); (h3 / "canary_cookie").write_text("junk"); rc, o, asked = run(h3); assert rc == 1 and not asked and (h3 / "canary_cookie").read_text() == "junk"
rc, o, _ = run(h, check=True, revoke=True); assert rc == 0 and f.exists() and o == "canary-cookie: present" and "would delete" not in o   # --check says only present / missing, also with --revoke
n0 = len(list((h / "backups").rglob("*.json")))
rc, o, _ = run(h, revoke=True); assert rc == 0 and not f.exists() and "Deleted" in o and COOKIE not in o   # the undo
assert o.index("Backup note") < o.index("Deleted") and len(list((h / "backups").rglob("*.json"))) == n0 + 1 and not [p for p in h.rglob("*") if p.is_file() and COOKIE in p.read_text()], "revoke leaves a value-free backup note first"
rc, o, _ = run(h, revoke=True); assert rc == 0 and "already revoked" in o
# the real process: an unknown flag exits 2 before any change; --check prints only present/missing
env = {**os.environ, "OREN_HOME": str(Path(tempfile.mkdtemp()))}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2 and not list(Path(env["OREN_HOME"]).rglob("*")), r
r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env); assert r.returncode == 0 and r.stdout.strip() == "canary-cookie: missing" and not list(Path(env["OREN_HOME"]).rglob("*")), r
# registered, owner-only + secret: never auto-run
reg = json.loads((HERE / "owner_scripts" / "registry.json").read_text())["scripts"]; e = [x for x in reg if x["id"] == "3390"]
assert len(e) == 1 and e[0]["file"] == "3390_canary_cookie.py" and e[0]["kind"] == "owner-only" and e[0].get("secret") is True and e[0]["reason"] == "secret" and e[0]["status"] == "pending", e
# the owner to-do card: the script is its step, the done check is the existing canary-cookie check
seed = json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8")); c = [x for x in seed if x["slug"] == "canary-cookie"]
assert len(c) == 1 and c[0]["check"] == "canary-cookie" and any("3390_canary_cookie.py" in st for st in c[0]["steps_he"]) and len(c[0]["steps_he"]) <= 3, c
assert all(len(st) < 200 for st in c[0]["steps_he"])
print("ok: owner script 3390")

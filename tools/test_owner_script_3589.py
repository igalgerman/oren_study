"""#3589: the owner script that sets CONSOLE_ANSWER_KEY on the Pages project. Fake Cloudflare + fake live site, no network, no real key.
--check changes nothing; an unknown flag exits 2 before any change; the key never reaches the backup, the pending note or any output except the one shown line;
a failed deploy never shows the key; --revoke deletes the secret, and a rerun makes a new key.
Run: python3 tools/test_owner_script_3589.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "3589_console_answer_key.py"
spec = importlib.util.spec_from_file_location("owner3589", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "cona_FAKEKEY_" + "x" * 30
NAME = "CONSOLE_ANSWER_KEY"

def project(names): return {"result": {"deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text"} for n in names}}}}}
class Fake:
    """A fake Cloudflare Pages API: remembers secret names, counts calls."""
    def __init__(self, names=(), read_ok=True, patch_ok=True):
        self.names, self.read_ok, self.patch_ok, self.log, self.sent = set(names), read_ok, patch_ok, [], []
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if method == "GET" and path == "": return (200, project(self.names)) if self.read_ok else (403, None)
        if method == "PATCH":
            if not self.patch_ok: return 500, None
            self.sent.append(body)
            for k, v in body["deployment_configs"]["production"]["env_vars"].items(): (self.names.discard(k) if v is None else self.names.add(k))
            return 200, {}
        return 404, None
    def writes(self): return [x for x in self.log if x[0] in ("PATCH", "POST")]

def site(live_key=KEY):
    """Fake live site: wrong key 403; the key it knows -> 400 (passes the key check, empty body); none known -> 503."""
    seen = []
    def probe(method, path, headers=None):
        seen.append((method, path, dict(headers or {}))); k = (headers or {}).get("x-console-key")
        if live_key is None: return 503
        return 400 if k == live_key else 403
    probe.seen = seen; return probe

class Dispatch:
    def __init__(self, st=204, d=None): self.st, self.d, self.n = st, d, 0
    def __call__(self): self.n += 1; return self.st, self.d

def run(fake, probe=None, home=None, dispatch=None, key=KEY, **kw):
    home = home or Path(tempfile.mkdtemp(prefix="h3589-")); lines = []
    fake.disp = dispatch or Dispatch()
    rc = m.main(call=fake, dispatch=fake.disp, probe=probe or site(key), gen=lambda: key, home=home, tok=kw.pop("tok", "fake-token"), wait=0, tries=3, out=lines.append, **kw)
    return rc, "\n".join(lines), home
def files_with(home, s): return [p for p in home.rglob("*") if p.is_file() and s in p.read_text(errors="ignore")]

# ---- --check: reads only, nothing written, nothing on disk, no deploy, no key ----
f = Fake(); rc, o, home = run(f, check=True)
assert rc == 0 and not f.writes() and not list(home.rglob("*")) and f.disp.n == 0 and "Nothing changed" in o and KEY not in o, (rc, o)
f = Fake([NAME]); rc, o, home = run(f, check=True); assert rc == 0 and not f.writes() and not list(home.rglob("*")) and "already exists" in o
f = Fake([NAME]); rc, o, home = run(f, check=True, revoke=True); assert rc == 0 and not f.writes() and not list(home.rglob("*")) and f.disp.n == 0 and "would delete" in o
rc, o, _ = run(Fake(read_ok=False), check=True); assert rc == 1 and "Nothing changed" in o

# ---- a normal run: backup first, set, redeploy, verify, key shown once, never stored ----
f = Fake(["OTHER"]); rc, o, home = run(f)
assert rc == 0, o
bk = list((home / "backups" / "3589_console_answer_key").glob("*.json")); assert len(bk) == 1
assert json.loads(bk[0].read_text())["secret_names_before"] == ["OTHER"] and KEY not in bk[0].read_text(), "backup: names only"
assert f.names == {"OTHER", NAME} and f.sent[0]["deployment_configs"]["production"]["env_vars"][NAME] == {"type": "secret_text", "value": KEY}
assert f.writes() == [("PATCH", "")] and f.disp.n == 1
assert o.count(KEY) == 1 and "ONCE" in o and "--revoke" in o and o.index("Backup") < o.index(KEY), o
assert not files_with(home, KEY), "no file holds the key"
assert not list((home / "pending").glob("*.pending")), "pending note removed after success"

# ---- the pending note and logs never hold the key (deploy fails) ----
for label, d in (("dispatch refused", Dispatch(404, {"message": "Not Found"})), ("no token", Dispatch(0))):
    f = Fake(); rc, o, home = run(f, dispatch=d)
    assert rc == 2 and KEY not in o and "NOT shown" in o, (label, o)
    mk = list((home / "pending").glob("*.pending")); assert len(mk) == 1 and KEY not in mk[0].read_text(), "pending note holds no key"
    assert not files_with(home, KEY)
rc, o, home = run(Fake(), probe=site(None)); assert rc == 2 and KEY not in o, "never live: key not shown"
rc, o, home = run(Fake(), probe=site("other")); assert rc == 2 and KEY not in o and not files_with(home, KEY), "site does not accept the key"

# ---- unexpected = nothing changed, key never shown ----
for label, fk, want in (("unreadable project", Fake(read_ok=False), 1), ("key exists", Fake([NAME]), 0), ("set fails", Fake(patch_ok=False), 1)):
    rc, o, home = run(fk)
    assert rc == want and KEY not in o and "Nothing" in o and not fk.writes() == (label != "set fails") or label == "set fails", (label, rc, o)
    assert not files_with(home, KEY) and not list((home / "pending").glob("*.pending")), label
rc, o, _ = run(Fake(patch_ok=False)); assert rc == 1 and KEY not in o and "Nothing changed" in o
assert run(Fake(), tok="")[0] == 1, "no token: nothing changed"

# ---- the live check puts the key only in a header, never in a URL ----
p = site(); run(Fake(), probe=p)
assert not any(KEY in path for _, path, _h in p.seen) and p.seen[0][2]["x-console-key"] != KEY and p.seen[1][2]["x-console-key"] == KEY

# ---- --revoke, then a rerun ----
f = Fake([NAME, "OTHER"]); rc, o, home = run(f, revoke=True)
assert rc == 0 and f.names == {"OTHER"} and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {NAME: None} and f.disp.n == 1, o
assert len(list((home / "backups" / "3589_console_answer_key").glob("*.json"))) == 1 and o.index("Backup") < o.index("deleted") and KEY not in o
f = Fake(["OTHER"]); rc, o, _ = run(f, revoke=True); assert rc == 0 and not f.writes() and "already revoked" in o
rc, o, _ = run(Fake([NAME]), revoke=True, dispatch=Dispatch(0)); assert rc == 2 and "REDEPLOY FAILED" in o
# rerun after revoke: sets a NEW key, shown once
K2 = "cona_SECOND_" + "y" * 30
rc, o, home2 = run(f, home=home, key=K2); assert rc == 0 and o.count(K2) == 1 and NAME in f.names and not files_with(home, K2), o
# rerun after a failed deploy (secret exists + pending note): a new key, note cleared
f = Fake(); rc, o, home = run(f, dispatch=Dispatch(0)); assert rc == 2
rc, o, _ = run(f, home=home, key=K2, check=True); assert rc == 0 and "PENDING" in o
rc, o, _ = run(f, home=home, key=K2); assert rc == 0 and o.count(K2) == 1 and KEY not in o and not list((home / "pending").glob("*.pending")), o
assert f.sent[-1]["deployment_configs"]["production"]["env_vars"][NAME]["value"] == K2

# ---- flags: unknown = exit 2 before any change; no token = exit 1 ----
env = {**os.environ, "CLOUDFLARE_API_TOKEN": "", "OREN_ENV": str(Path(tempfile.mkdtemp()) / "none.env"), "OREN_HOME": tempfile.mkdtemp()}
for bad in (["--nope"], ["--check", "--nope"], ["--revoke=1x"]):
    r = subprocess.run([sys.executable, str(SCRIPT)] + bad, capture_output=True, text=True, env=env); assert r.returncode == 2, (bad, r)
    assert not list(Path(env["OREN_HOME"]).rglob("*")), "nothing written on a bad flag"
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env); assert r.returncode == 1 and "Nothing changed" in r.stdout, r
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = {"scripts": _load_registry(HERE / "owner_scripts" / "registry")}; assert "3589_console_answer_key" in json.dumps(reg)
print("ok #3589 owner script (console answer key)")

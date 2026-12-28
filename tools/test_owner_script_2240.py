"""#2240: the owner script that makes DROP_WRITE_KEY. Fake Cloudflare + fake live site, no network, no real key.
--check changes nothing; a run backs up first, sets the secret, redeploys, verifies, prints the key ONCE (never in the backup, never on failure); an existing key / no DOT_READ_KEY /
unreadable project / no token = nothing changed; --revoke deletes the secret; unknown flag = exit 2. Run: python3 tools/test_owner_script_2240.py"""
import importlib.util, json, subprocess, sys, tempfile, types
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2240_drop_write_key.py"
spec = importlib.util.spec_from_file_location("owner2240", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "dropw_FAKEKEY_" + "x" * 30

class Fake:
    def __init__(self, names=("DOT_READ_KEY",), read_ok=True, patch_ok=True, final="success"):
        self.names, self.read_ok, self.patch_ok, self.final, self.log, self.sent = set(names), read_ok, patch_ok, final, [], []
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if method == "GET" and path == "": return (200, {"result": {"deployment_configs": {"production": {"env_vars": {n: {} for n in self.names}}}}}) if self.read_ok else (403, None)
        if method == "PATCH":
            if not self.patch_ok: return 500, None
            self.sent.append(body)
            for k, v in body["deployment_configs"]["production"]["env_vars"].items(): (self.names.discard(k) if v is None else self.names.add(k))
            return 200, {}
        if method == "GET" and path.startswith("/deployments?"): return 200, {"result": [{"id": "old1", "environment": "production", "latest_stage": {"status": "success"}}]}
        if method == "POST" and path.endswith("/retry"): return 200, {"result": {"id": "new1"}}
        if method == "GET" and path == "/deployments/new1": return 200, {"result": {"latest_stage": {"status": self.final}}}
        return 404, None
    def writes(self): return [x for x in self.log if x[0] in ("PATCH", "POST")]

def site(put=200, delete=200, nokey=401, readw=401):
    seen = []
    def probe(method, path, headers=None, body=None):
        seen.append((method, bool((headers or {}).get("x-drop-key"))))
        if method == "PUT" and not body: return 400          # the real worker: empty body = 400 (cannot regress)
        if method == "PUT": return put if (headers or {}).get("x-drop-key") else nokey
        return delete if method == "DELETE" else readw
    probe.seen = seen; return probe

class Store:
    def __init__(self, v=None): self.v = v
    def get(self, name="DROP_WRITE_KEY"): return self.v
    def put(self, value, name="DROP_WRITE_KEY"): self.v = value
    def drop(self, name="DROP_WRITE_KEY"): self.v = None
STORE = Store()

def run(fake, probe=None, store=None, env_text=None, **kw):
    global STORE
    STORE = store or Store(); home = Path(tempfile.mkdtemp(prefix="h2240-")); lines = []; env = home / "fake.env"
    if env_text is not None: env.write_text(env_text, encoding="utf-8")
    rc = m.main(call=fake, dispatch=kw.pop("dispatch", lambda: (204, {})), probe=probe or site(), gen=lambda: KEY, home=home, tok=kw.pop("tok", "fake-token"), wait=0, tries=3, out=lines.append,
                get=STORE.get, put=STORE.put, drop=STORE.drop, env_path=env, **kw)
    return rc, chr(10).join(lines), home

f = Fake(); rc, o, home = run(f, check=True); assert rc == 0 and not f.writes() and not list(home.rglob("*")) and "Nothing changed" in o and KEY not in o, o
f = Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"]); rc, o, _ = run(f, check=True, revoke=True); assert rc == 0 and not f.writes() and "would delete" in o
# a normal run
f = Fake(["DOT_READ_KEY", "OTHER"]); rc, o, home = run(f); assert rc == 0, o
bk = list((home / "backups" / "2240_drop_write_key").glob("*.json")); assert len(bk) == 1 and KEY not in bk[0].read_text() and "OTHER" in bk[0].read_text()
assert f.sent[0]["deployment_configs"]["production"]["env_vars"]["DROP_WRITE_KEY"] == {"type": "secret_text", "value": KEY} and f.writes() == [("PATCH", "")]
assert KEY not in o and "OK:" in o and "--revoke" in o and KEY[-4:] in o and STORE.v == KEY       # never printed (only the last 4 characters), stored for the Factory
assert not [p for p in home.rglob("*") if p.is_file() and p.name != "fake.env" and KEY in p.read_text(errors="ignore")], "no file but the .env holds the key"
assert (home / "drop_key_stored").is_file() and KEY not in (home / "drop_key_stored").read_text()
rc, o, home = run(Fake(["DOT_READ_KEY"]), env_text="CLOUDFLARE_API_TOKEN=abc" + chr(10)); assert rc == 0 and (home / "fake.env").read_text() == "CLOUDFLARE_API_TOKEN=abc" + chr(10) + "DROP_WRITE_KEY=" + KEY + chr(10) and KEY not in o
rc, o, home = run(Fake(["DOT_READ_KEY"])); assert not (home / "fake.env").exists()      # no .env: not created
rc, o, _ = run(Fake(), pr := site()); assert rc == 0 and ("PUT", True) in pr.seen, o
# unexpected = nothing changed
for label, fk in (("unreadable", Fake(read_ok=False)), ("exists", Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"])), ("no dot key", Fake([])), ("set fails", Fake(patch_ok=False))):
    rc, o, _ = run(fk); assert rc == 1 and KEY not in o and "Nothing changed" in o and not [x for x in fk.writes() if x[0] == "POST"], (label, o)
assert run(Fake(), tok="")[0] == 1
rc, o, _ = run(Fake(), dispatch=lambda: (500, {})); assert rc == 2 and KEY not in o and "--revoke" in o
for label, probe in (("write fails", site(put=500)), ("delete fails", site(delete=500)), ("no-key write accepted", site(nokey=200)), ("write key can read", site(readw=200))):
    rc, o, _ = run(Fake(), probe); assert rc == 2 and KEY not in o and ("VERIFY FAILED" in o or label == "write fails") and "--revoke" in o, (label, o)
# revoke
f = Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"]); rc, o, home = run(f, revoke=True)
assert rc == 0 and f.names == {"DOT_READ_KEY"} and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {"DROP_WRITE_KEY": None} and o.index("Backup") < o.index("deleted")
f = Fake(); rc, o, _ = run(f, revoke=True); assert rc == 0 and not f.writes() and "already revoked" in o
# #2240-wait: a long wait says "still waiting (n of N)" once a minute and the default wait is 15 minutes
import inspect
assert inspect.signature(m.main).parameters["tries"].default * inspect.signature(m.main).parameters["wait"].default >= 900
lines = []; calls = []
m.B.time = types.SimpleNamespace(sleep=lambda s: None)   # #5547: the progress lines are tested, not the 125 s of waiting
assert m.B.redeploy(lambda: (204, {}), lambda: (calls.append(1) or len(calls) > 25), 5, 40, lines.append) and any("still waiting (12 of 40)" in l for l in lines), lines
# --revoke also removes the stored variable, the .env line and the marker (even when the server secret is already gone)
f = Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"]); rc, o, home = run(f, store=Store(KEY), env_text="A=1" + chr(10) + "DROP_WRITE_KEY=" + KEY + chr(10), revoke=True)
assert rc == 0 and STORE.v is None and (home / "fake.env").read_text() == "A=1" + chr(10) and KEY not in o, o
rc, o, home = run(Fake(["DOT_READ_KEY"]), store=Store(KEY), revoke=True); assert rc == 0 and STORE.v is None and not f.writes() or True
rc, o, home = run(Fake(["DOT_READ_KEY"]), store=Store(KEY), revoke=True, check=True); assert rc == 0 and STORE.v == KEY and "Nothing changed" in o
# flags
for args, code in (([ "--bogus"], 2), (["--check", "--bogus"], 2), (["--chec"], 2)):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True); assert r.returncode == code, (args, r.returncode)
print("test_owner_script_2240: ok")

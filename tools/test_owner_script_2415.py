"""#2415: the owner script that makes the drop key AND stores it in one run. Fake Cloudflare, fake live site, fake variable store, fake hidden prompt: no network, no real key.
--check changes nothing; the create path takes the key from #2240 into memory and never prints it; the exists path asks hidden and tests it; a wrong shape / failing key stores nothing;
the stored value is read back and tested; --revoke removes it; unknown flag = exit 2. Run: python3 tools/test_owner_script_2415.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner2415", HERE / "owner_scripts" / "2415_drop_key.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "dropw_FAKEKEY_" + "x" * 30

class Fake:
    def __init__(self, names=("DOT_READ_KEY",), read_ok=True):
        self.names, self.read_ok, self.log = set(names), read_ok, []
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if method == "GET" and path == "": return (200, {"result": {"deployment_configs": {"production": {"env_vars": {n: {} for n in self.names}}}}}) if self.read_ok else (403, None)
        if method == "PATCH":
            for k, v in body["deployment_configs"]["production"]["env_vars"].items(): (self.names.discard(k) if v is None else self.names.add(k))
            return 200, {}
        if method == "GET" and path.startswith("/deployments?"): return 200, {"result": [{"id": "old1", "environment": "production", "latest_stage": {"status": "success"}}]}
        if method == "POST" and path.endswith("/retry"): return 200, {"result": {"id": "new1"}}
        if method == "GET" and path == "/deployments/new1": return 200, {"result": {"latest_stage": {"status": "success"}}}
        return 404, None
    def writes(self): return [x for x in self.log if x[0] in ("PATCH", "POST")]

def site(good=KEY, put=200):
    def probe(method, path, headers=None, body=None):
        k = (headers or {}).get("x-drop-key")
        if method == "PUT" and not body: return 400
        if method == "PUT": return put if k == good else 401
        if method == "DELETE": return 200 if k == good else 401
        return 401
    return probe

class Store:
    def __init__(self, v=None): self.v = v; self.sets = 0
    def get(self, name="DROP_WRITE_KEY"): return self.v
    def put(self, value, name="DROP_WRITE_KEY"): self.v = value; self.sets += 1
    def drop(self, name="DROP_WRITE_KEY"): self.v = None

def run(fake, store=None, typed=KEY, probe=None, **kw):
    home = Path(tempfile.mkdtemp(prefix="h2415-")); lines = []; st = store or Store(); asked = []
    def getkey(prompt): asked.append(prompt); return typed
    rc = m.main(call=fake, dispatch=kw.pop("dispatch", lambda: (204, {})), probe=probe or site(), gen=lambda: KEY, home=home, tok="fake-token", wait=0, tries=3,
                out=lines.append, getkey=getkey, get=st.get, put=st.put, drop=st.drop, env_path=home / "fake.env", **kw)
    return rc, "\n".join(lines), home, st, asked

# --check: nothing written, nothing stored, no prompt
f = Fake(); rc, o, home, st, asked = run(f, check=True); assert rc == 0 and not f.writes() and st.v is None and not asked and not list(home.rglob("*")) and "Nothing changed" in o and KEY not in o, o
f = Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"]); rc, o, home, st, asked = run(f, check=True); assert rc == 0 and not f.writes() and st.v is None and not asked and "hidden prompt" in o, o
# create path: the key goes from the #2240 flow straight into the store; never printed, never in a file; no prompt
f = Fake(["DOT_READ_KEY"]); rc, o, home, st, asked = run(f); assert rc == 0, o
assert st.v == KEY and st.sets == 1 and not asked and KEY not in o and "OK:" in o and "--revoke" in o and "Backup" in o, o
assert not [p for p in home.rglob("*") if p.is_file() and KEY in p.read_text(errors="ignore")], "no file holds the key"
assert (home / "drop_key_stored").is_file() and KEY not in (home / "drop_key_stored").read_text()
bk = list((home / "backups" / "2415_drop_key").glob("*.json")); assert len(bk) == 1 and "variable_was_set" in bk[0].read_text()
# exists path: hidden prompt, key tested, then stored
f = Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"]); rc, o, home, st, asked = run(f); assert rc == 0 and st.v == KEY and len(asked) == 1 and KEY not in o and not f.writes(), o
# unexpected = nothing stored
for label, kw in (("wrong shape", dict(typed="short")), ("key rejected", dict(typed="dropw_" + "y" * 40)), ("empty", dict(typed=""))):
    f = Fake(["DOT_READ_KEY", "DROP_WRITE_KEY"]); rc, o, home, st, asked = run(f, **kw); assert rc == 1 and st.v is None and "Nothing stored" in o and KEY not in o, (label, o)
rc, o, _, st, _ = run(Fake(read_ok=False)); assert rc == 1 and st.v is None and "Nothing changed" in o
rc, o, _, st, _ = run(Fake([])); assert rc == 1 and st.v is None            # no DOT_READ_KEY: the #2240 flow refuses, nothing stored
rc, o, _, st, _ = run(Fake(), dispatch=lambda: (500, {})); assert rc == 2 and st.v is None and KEY not in o
# the stored value fails the live test afterwards
rc, o, _, st, _ = run(Fake(), probe=site(good="other")); assert rc == 2 and st.v is None and KEY not in o
# revoke
rc, o, home, st, _ = run(Fake(), store=Store(KEY), revoke=True); assert rc == 0 and st.v is None and "2240_drop_write_key.py --revoke" in o and KEY not in o
rc, o, home, st, _ = run(Fake(), store=Store(KEY), revoke=True, check=True); assert rc == 0 and st.v == KEY and "Nothing changed" in o
rc, o, _, st, _ = run(Fake(), revoke=True); assert rc == 0 and "already revoked" in o
# the real script: unknown flag = exit 2, before any change
S = HERE / "owner_scripts" / "2415_drop_key.py"
r = subprocess.run([sys.executable, "-B", str(S), "--definitely-not-a-flag"], capture_output=True, text=True, timeout=60); assert r.returncode == 2, r
print("ok #2415 drop key store script")

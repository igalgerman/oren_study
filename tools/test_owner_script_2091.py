"""#2091: the owner script that makes the dot's own DOT_READ_KEY. Fake Cloudflare + fake live site, no network, no real key.
--check changes nothing (reads only); a run backs up first, sets the secret, redeploys, verifies, prints the key ONCE (never in the backup, never when something fails);
an existing key / unreadable project / no token / failed set = nothing changed; --revoke deletes the secret and redeploys; unknown flag = exit 2.
Run: python3 tools/test_owner_script_2091.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2091_dot_read_key.py"
spec = importlib.util.spec_from_file_location("owner2091", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "dotk_FAKEKEY_" + "x" * 30

def project(names): return {"result": {"deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text"} for n in names}}}}}
class Fake:
    """A fake Cloudflare Pages API: remembers the secret names, counts calls."""
    def __init__(self, names=(), read_ok=True, patch_ok=True, retry_ok=True, final="success"):
        self.names, self.read_ok, self.patch_ok, self.retry_ok, self.final, self.log, self.sent = set(names), read_ok, patch_ok, retry_ok, final, [], []
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if method == "GET" and path == "": return (200, project(self.names)) if self.read_ok else (403, None)
        if method == "PATCH":
            if not self.patch_ok: return 500, None
            self.sent.append(body); ev = body["deployment_configs"]["production"]["env_vars"]
            for k, v in ev.items(): (self.names.discard(k) if v is None else self.names.add(k))
            return 200, {}
        if method == "GET" and path.startswith("/deployments?"): return 200, {"result": [{"id": "old1", "environment": "production", "latest_stage": {"status": "success"}}]}
        if method == "POST" and path.endswith("/retry"): return (200, {"result": {"id": "new1"}}) if self.retry_ok else (500, None)
        if method == "GET" and path == "/deployments/new1": return 200, {"result": {"latest_stage": {"status": self.final}}}
        return 404, None
    def writes(self): return [x for x in self.log if x[0] in ("PATCH", "POST")]

def site(read=200, write=403, mcp=403, url=401):
    seen = []
    def probe(method, path, headers=None):
        seen.append((method, path)); 
        if "key=" in path: return url
        return {"/api/log/raw?n=1": read, "/api/log/health": write, "/api/mcp": mcp}.get(path, 404)
    probe.seen = seen; return probe

def run(fake, probe=None, home=None, **kw):
    home = home or Path(tempfile.mkdtemp(prefix="h2091-")); lines = []
    rc = m.main(call=fake, probe=probe or site(), gen=lambda: KEY, home=home, tok=kw.pop("tok", "fake-token"), wait=0, tries=3, out=lines.append, **kw)
    return rc, "\n".join(lines), home

# ---- --check: reads only, nothing written, nothing on disk ----
f = Fake(); rc, o, home = run(f, check=True)
assert rc == 0 and not f.writes() and not list(home.rglob("*")) and "Nothing changed" in o and KEY not in o, (rc, o)
f = Fake(["DOT_READ_KEY"]); rc, o, home = run(f, check=True); assert rc == 1 and not f.writes() and "already exists" in o
f = Fake(["DOT_READ_KEY"]); rc, o, home = run(f, check=True, revoke=True); assert rc == 0 and not f.writes() and "would delete" in o

# ---- a normal run: backup first, set, redeploy, verify, the key shown once ----
f = Fake(["OTHER"]); rc, o, home = run(f)
assert rc == 0, o
bk = list((home / "backups" / "2091_dot_read_key").glob("*.json")); assert len(bk) == 1
assert json.loads(bk[0].read_text())["secret_names_before"] == ["OTHER"] and KEY not in bk[0].read_text(), "the backup holds names only, never the key"
assert f.names == {"OTHER", "DOT_READ_KEY"} and f.sent[0]["deployment_configs"]["production"]["env_vars"]["DOT_READ_KEY"] == {"type": "secret_text", "value": KEY}
assert [x for x in f.writes()] == [("PATCH", ""), ("POST", "/deployments/old1/retry")], f.writes()
assert o.count(KEY) == 1 and "ONCE" in o and "--revoke" in o and "Verified" in o, o
assert not [p for p in home.rglob("*") if p.is_file() and KEY in p.read_text(errors="ignore")], "no file holds the key"
assert o.index("Backup") < o.index(KEY), "backup first, key last"

# ---- unexpected = nothing changed / the key never shown ----
for label, fk, probe in (("unreadable project", Fake(read_ok=False), None), ("key exists", Fake(["DOT_READ_KEY"]), None), ("set fails", Fake(patch_ok=False), None)):
    rc, o, home = run(fk, probe)
    assert rc == 1 and KEY not in o and "Nothing changed" in o and not [x for x in fk.writes() if x[0] == "POST"], (label, rc, o)
assert run(Fake(), tok="")[0] == 1, "no token: nothing changed"
rc, o, _ = run(Fake(retry_ok=False)); assert rc == 2 and KEY not in o and "--revoke" in o and "deploy workflow" in o, o
rc, o, _ = run(Fake(final="failure")); assert rc == 2 and KEY not in o
for label, probe in (("read not 200", site(read=401)), ("write not refused", site(write=200)), ("mcp not refused", site(mcp=401)), ("key in url accepted", site(url=200))):
    rc, o, _ = run(Fake(), probe); assert rc == 2 and KEY not in o and "VERIFY FAILED" in o and "--revoke" in o, (label, o)
p = site(); run(Fake(), p)
assert [x[0] for x in p.seen] == ["GET", "PUT", "GET", "GET"] and p.seen[0][1] == "/api/log/raw?n=1", "verify: read, write, mcp, key-in-url"

# ---- --revoke: delete the secret, redeploy; already revoked = nothing to do ----
f = Fake(["DOT_READ_KEY", "OTHER"]); rc, o, home = run(f, revoke=True)
assert len(list((home / "backups" / "2091_dot_read_key").glob("*.json"))) == 1 and o.index("Backup") < o.index("deleted"), "revoke backs up the names first"
assert rc == 0 and f.names == {"OTHER"} and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {"DOT_READ_KEY": None} and ("POST", "/deployments/old1/retry") in f.log, o
f = Fake(["OTHER"]); rc, o, _ = run(f, revoke=True); assert rc == 0 and not f.writes() and "already revoked" in o
rc, o, _ = run(Fake(["DOT_READ_KEY"], retry_ok=False), revoke=True); assert rc == 2 and "REDEPLOY FAILED" in o

# ---- #2192: retry answers 4xx -> status + error text, no key, exit 2; marker holds no key; plain rerun recovers ----
class Refuse(Fake):
    fallback = False
    def __call__(self, method, path, body=None):
        if method == "POST" and path.endswith("/retry"): self.log.append((method, path)); return 403, {"errors": [{"message": "Authentication error 10000"}]}
        if method == "POST" and path == "/deployments": self.log.append((method, path)); return (200, {"result": {"id": "new1"}}) if self.fallback else (400, {"errors": [{"message": "no git source"}]})
        return super().__call__(method, path, body)
f = Refuse(); rc, o, home = run(f)
assert rc == 2 and "HTTP 403" in o and "Authentication error 10000" in o and "HTTP 400" in o and "no git source" in o and KEY not in o, (rc, o)
mk = list((home / "pending").glob("*.pending")); assert len(mk) == 1 and KEY not in mk[0].read_text(), "marker pending, holds no key"
assert not [p for p in home.rglob("*") if p.is_file() and KEY in p.read_text(errors="ignore")]
n = len(f.writes()); rc, o, _ = run(f, home=home, check=True); assert rc == 0 and "PENDING" in o and len(f.writes()) == n, o
# second run, no flags: the secret exists + marker pending -> new key, deploy, verify, printed once, marker gone
f2 = Fake(f.names); lines = []
rc = m.main(call=f2, probe=site(), gen=lambda: "dotk_SECOND_" + "y" * 30, home=home, tok="t", wait=0, tries=3, out=lines.append); o = "\n".join(lines)
assert rc == 0 and o.count("dotk_SECOND_") == 1 and "Verified" in o and not list((home / "pending").glob("*.pending")), o
assert f2.sent[0]["deployment_configs"]["production"]["env_vars"]["DOT_READ_KEY"]["value"].startswith("dotk_SECOND_")
# fallback path works when retry is refused but a new deployment is allowed
f = Refuse(); f.fallback = True; rc, o, home = run(f); assert rc == 0 and "refused" in o and o.count(KEY) == 1, o
# without the marker an existing key is still left alone
f = Fake(["DOT_READ_KEY"]); rc, o, _ = run(f); assert rc == 1 and not f.writes()

# ---- flags: unknown = exit 2 before any change; the file never prints a key by itself ----
env = {**os.environ, "CLOUDFLARE_API_TOKEN": "", "OREN_ENV": str(Path(tempfile.mkdtemp()) / "none.env"), "OREN_HOME": tempfile.mkdtemp()}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env); assert r.returncode == 1 and "Nothing changed" in r.stdout, r
src = SCRIPT.read_text(encoding="utf-8")
assert "agents never run" in src.lower() and "getpass" not in src
print("ok #2091 owner script (dot read key)")

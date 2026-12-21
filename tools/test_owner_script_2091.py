"""#2091: the owner script that makes the dot's own DOT_READ_KEY. Fake Cloudflare + fake live site, no network, no real key.
--check changes nothing (reads only); a run backs up first, sets the secret, redeploys, verifies, prints the key ONCE (never in the backup, never when something fails);
an existing key / unreadable project / no token / failed set = nothing changed (the token is read in owner_scripts/_deploy_dispatch.py, so the no-token check stubs gh_token there and records every http call: none may go out, #3467); --revoke deletes the secret and redeploys; unknown flag = exit 2.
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

class Dispatch:
    """A fake deploy-workflow dispatch: (status, json); 204 = started. Counts the calls."""
    def __init__(self, st=204, d=None): self.st, self.d, self.n = st, d, 0
    def __call__(self): self.n += 1; return self.st, self.d

def run(fake, probe=None, home=None, dispatch=None, **kw):
    home = home or Path(tempfile.mkdtemp(prefix="h2091-")); lines = []
    fake.disp = dispatch or Dispatch()
    rc = m.main(call=fake, dispatch=fake.disp, probe=probe or site(), gen=lambda: KEY, home=home, tok=kw.pop("tok", "fake-token"), wait=0, tries=3, out=lines.append, **kw)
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
assert [x for x in f.writes()] == [("PATCH", "")] and f.disp.n == 1, (f.writes(), f.disp.n)
assert o.count(KEY) == 1 and "ONCE" in o and "--revoke" in o and "Verified" in o, o
assert not [p for p in home.rglob("*") if p.is_file() and KEY in p.read_text(errors="ignore")], "no file holds the key"
assert o.index("Backup") < o.index(KEY), "backup first, key last"

# ---- unexpected = nothing changed / the key never shown ----
for label, fk, probe in (("unreadable project", Fake(read_ok=False), None), ("key exists", Fake(["DOT_READ_KEY"]), None), ("set fails", Fake(patch_ok=False), None)):
    rc, o, home = run(fk, probe)
    assert rc == 1 and KEY not in o and "Nothing changed" in o and not [x for x in fk.writes() if x[0] == "POST"], (label, rc, o)
assert run(Fake(), tok="")[0] == 1, "no token: nothing changed"
rc, o, _ = run(Fake(), dispatch=Dispatch(0)); assert rc == 2 and KEY not in o and "--revoke" in o and "deploy workflow" in o and "ONE step by hand" in o, o
rc, o, _ = run(Fake(), site(read=401)); assert rc == 2 and KEY not in o, "never live: the key is not shown"
for label, probe in (("write not refused", site(write=200)), ("mcp not refused", site(mcp=401)), ("key in url accepted", site(url=200))):
    rc, o, _ = run(Fake(), probe); assert rc == 2 and KEY not in o and "VERIFY FAILED" in o and "--revoke" in o, (label, o)
p = site(); run(Fake(), p)
assert [x[0] for x in p.seen] == ["GET", "GET", "PUT", "GET", "GET"] and p.seen[0][1] == "/api/log/raw?n=1", "verify: read, write, mcp, key-in-url"

# ---- --revoke: delete the secret, redeploy; already revoked = nothing to do ----
f = Fake(["DOT_READ_KEY", "OTHER"]); rc, o, home = run(f, revoke=True)
assert len(list((home / "backups" / "2091_dot_read_key").glob("*.json"))) == 1 and o.index("Backup") < o.index("deleted"), "revoke backs up the names first"
assert rc == 0 and f.names == {"OTHER"} and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {"DOT_READ_KEY": None} and f.disp.n == 1, o
f = Fake(["OTHER"]); rc, o, _ = run(f, revoke=True); assert rc == 0 and not f.writes() and "already revoked" in o
rc, o, _ = run(Fake(["DOT_READ_KEY"]), revoke=True, dispatch=Dispatch(0)); assert rc == 2 and "REDEPLOY FAILED" in o

# ---- #2230: Pages-API retry / new deployment are never called (they answer HTTP 400); dispatch refused = status + text, no key, exit 2; plain rerun recovers ----
f = Fake(); rc, o, home = run(f, dispatch=Dispatch(404, {"message": "Not Found"}))
assert rc == 2 and "HTTP 404" in o and "Not Found" in o and "ONE step by hand" in o and KEY not in o, (rc, o)
assert not [x for x in f.log if "deployments" in x[1] and x[0] == "POST"], "no Pages-API deployment call at all"
assert not [x for x in f.log if "/retry" in x[1] or x[1].startswith("/deployments")], f.log
mk = list((home / "pending").glob("*.pending")); assert len(mk) == 1 and KEY not in mk[0].read_text(), "marker pending, holds no key"
import json as _j; assert set(_j.loads(mk[0].read_text())) == {"at", "note"}, "marker holds only at + note"  # #4405
assert not [p for p in home.rglob("*") if p.is_file() and KEY in p.read_text(errors="ignore")]
n = len(f.writes()); rc, o, _ = run(f, home=home, check=True); assert rc == 0 and "PENDING" in o and len(f.writes()) == n, o
# second run, no flags: the secret exists + marker pending -> new key, dispatch, verify, printed once, marker gone
f2 = Fake(f.names); f2.disp = Dispatch(); lines = []
rc = m.main(call=f2, dispatch=f2.disp, probe=site(), gen=lambda: "dotk_SECOND_" + "y" * 30, home=home, tok="t", wait=0, tries=3, out=lines.append); o = "\n".join(lines)
assert rc == 0 and o.count("dotk_SECOND_") == 1 and "Verified" in o and not list((home / "pending").glob("*.pending")), o
assert f2.sent[0]["deployment_configs"]["production"]["env_vars"]["DOT_READ_KEY"]["value"].startswith("dotk_SECOND_")
# the real dispatch with no token: status 0, never a network call (#3467: gh_token is read in _deploy_dispatch, so it is stubbed THERE;
# a token in the environment (GH_TOKEN, as in a cloud session) must not make the check send a real request: m.http records, and fails the test if called)
sys.path.insert(0, str(HERE / "owner_scripts")); import _deploy_dispatch
_tok, _http, _sent = _deploy_dispatch.gh_token, m.http, []
os.environ["GH_TOKEN"] = "fake-env-token"; os.environ.pop("GITHUB_TOKEN", None)
_deploy_dispatch.gh_token = lambda: ""; m.http = lambda *a, **k: _sent.append(a) or (204, None)
try: assert m.dispatch_deploy() == (0, None) and not _sent, _sent
finally: _deploy_dispatch.gh_token, m.http = _tok, _http; os.environ.pop("GH_TOKEN", None)
# without the marker an existing key is still left alone
f = Fake(["DOT_READ_KEY"]); rc, o, _ = run(f); assert rc == 1 and not f.writes()

# ---- flags: unknown = exit 2 before any change; the file never prints a key by itself ----
env = {**os.environ, "CLOUDFLARE_API_TOKEN": "", "OREN_ENV": str(Path(tempfile.mkdtemp()) / "none.env"), "OREN_HOME": tempfile.mkdtemp()}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env); assert r.returncode == 1 and "Nothing changed" in r.stdout, r
src = SCRIPT.read_text(encoding="utf-8")
assert "agents never run" in src.lower() and "getpass" not in src
# #4405: the marker write is split over lines (not one long line), and the marker keeps its two fields
assert not [l for l in src.splitlines() if "pend.write_text" in l and "mkdir" in l], "marker write must not be one long line"
print("ok #2091 owner script (dot read key)")

"""#3445 / #3969: the owner script that gives Roy a FACTORY_READ_KEY on the console's own site. Fake Cloudflare + fake live site, no network, no real key.
--check changes nothing (reads only); a run backs up first, replaces the secret, deploys with console-deploy.yml, verifies, keeps console.json's factory_key, removes the unused secret of the
game project and prints the key ONCE (never in the backup, never when a check fails); every failed check says route, status and error text; --revoke deletes and deploys; unknown flag = exit 2.
Run: python3 tools/test_owner_script_3445.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "3445_factory_read_key.py"
spec = importlib.util.spec_from_file_location("owner3445", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "fk_FAKEKEY_" + "x" * 30
NAME = "FACTORY_READ_KEY"
OWN, GAME = "/pages/projects/sw-factory", "/pages/projects/" + m.GAME_PROJECT
OTHER_SECRET = "ck_OTHERSECRET_" + "z" * 30

def project(names, sub): return {"result": {"subdomain": sub, "deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text"} for n in names}}}}}
class Fake:
    """A fake Cloudflare Pages API with both projects: remembers the secret names, records every write."""
    def __init__(self, names=(NAME, "CONSOLE_READ_KEY"), game=(NAME, "OTHER"), read_ok=True, patch_ok=True, game_ok=True, game_patch_ok=True, sub="sw-factory.pages.dev"):
        self.p, self.log, self.sent, self.sub = {OWN: set(names), GAME: set(game)}, [], [], sub
        self.ok = {("GET", OWN): read_ok, ("PATCH", OWN): patch_ok, ("GET", GAME): game_ok, ("PATCH", GAME): game_patch_ok}
    def __call__(self, method, path, body=None):
        self.log.append((method, path))
        if not self.ok.get((method, path), False): return 403, {"errors": [{"message": "no access " + "t" * 40}]}
        if method == "GET": return 200, project(self.p[path], self.sub)
        self.sent.append((path, body))
        for k, v in body["deployment_configs"]["production"]["env_vars"].items(): (self.p[path].discard(k) if v is None else self.p[path].add(k))
        return 200, {}
    def writes(self): return [x for x in self.log if x[0] != "GET"]

NOKEY = {"error": "answer key not set on server"}
NO = {"error": "forbidden"}
def site(read=(200, {"state": "ok"}), answer=(403, NO), cmd=(403, NO), other=(403, NO), url=(403, NO)):
    seen = []
    def probe(method, path, headers=None):
        seen.append((method, path))
        if "key=" in path: return url
        return {("GET", "/api/console/factory"): read, ("POST", "/api/console/answer"): answer, ("POST", "/api/console/cmd"): cmd, ("GET", "/api/console/questions"): other}[(method, path)]
    probe.seen = seen; return probe

class Dispatch:
    """A fake deploy-workflow dispatch: (status, json); 204 = started. Counts the calls."""
    def __init__(self, st=204, d=None): self.st, self.d, self.n = st, d, 0
    def __call__(self): self.n += 1; return self.st, self.d

CONF = {"url": "https://sw-factory.pages.dev", "read_key": OTHER_SECRET, "factory_key": "fk_from_3730", "push_key": "ck_push"}
def newhome(conf=CONF):
    home = Path(tempfile.mkdtemp(prefix="h3445-"))
    if conf is not None: (home / "console.json").write_text(conf if isinstance(conf, str) else json.dumps(conf), encoding="utf-8")
    return home

def run(fake, probe=None, home=None, dispatch=None, key=KEY, **kw):
    home = home or newhome(); lines = []
    fake.disp = dispatch or Dispatch()
    rc = m.main(call=fake, dispatch=fake.disp, probe=probe or site(), gen=lambda: key, home=home, conf=home / "console.json", tok=kw.pop("tok", "fake-token"), wait=0, tries=3, out=lines.append, **kw)
    o = "\n".join(lines); assert OTHER_SECRET not in o and "ck_push" not in o, "no other key is ever printed"
    return rc, o, home

def conf(home): return json.loads((home / "console.json").read_text(encoding="utf-8"))
def files_with(home, text): return sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file() and text in p.read_text(errors="ignore"))
def backups(home): return list((home / "backups" / "3445_factory_read_key").glob("*"))

# ---- the console's own site and its own deploy, never the game's ----
assert m.PROJECT == "sw-factory" and m.SITE == "https://sw-factory.pages.dev"
src = SCRIPT.read_text(encoding="utf-8")
assert m.GAME_PROJECT + ".pages.dev" not in src and "deploy.yml" not in src.replace("console-deploy.yml", ""), "no game address, no game deploy"
sys.path.insert(0, str(HERE / "owner_scripts")); sys.path.insert(0, str(HERE)); import _deploy_dispatch, projects
_deploy_dispatch.gh_token = lambda: "t"; real, sent = m.http, []
m.http = lambda method, url, headers=None, body=None: (sent.append((method, url, body)), (204, None))[1]
assert m.dispatch_console_deploy() == (204, None) and sent == [("POST", "https://api.github.com/repos/%s/actions/workflows/console-deploy.yml/dispatches" % projects.repo_for("infra"), {"ref": "main"})], sent
m.http = real

# ---- --check: reads only, nothing written, nothing on disk, says what it would do (also with the secret 3730 set and the leftover) ----
f = Fake(); home = newhome(); before = conf(home); rc, o, _ = run(f, home=home, check=True)
assert rc == 0 and not f.writes() and conf(home) == before and [p.name for p in home.rglob("*")] == ["console.json"] and f.disp.n == 0 and "Nothing changed" in o and KEY not in o, (rc, o)
assert "REPLACES" in o and "would be removed" in o and "console-deploy.yml" in o, o
rc, o, _ = run(Fake(names=(), game=()), check=True); assert rc == 0 and "missing" in o and "is not there" in o, o
f = Fake(); rc, o, _ = run(f, check=True, revoke=True); assert rc == 0 and not f.writes() and "would delete" in o

# ---- a normal run with the secret already there (3730): backup, rotate, console.json, deploy, verify, leftover removed, the key shown once ----
f = Fake(); p = site(); rc, o, home = run(f, p)
assert rc == 0, o
assert f.writes() == [("PATCH", OWN), ("PATCH", GAME)] and f.disp.n == 1, (f.writes(), f.disp.n)
assert f.sent[0][1]["deployment_configs"]["production"]["env_vars"] == {NAME: {"type": "secret_text", "value": KEY}}
assert f.sent[1][1]["deployment_configs"]["production"]["env_vars"] == {NAME: None} and f.p[GAME] == {"OTHER"} and "Undo: none" in o, o
assert conf(home) == {**CONF, "factory_key": KEY}, "only factory_key changed"
bk = backups(home); assert len(bk) == 1
assert json.loads((bk[0] / "console.json").read_text()) == CONF
assert json.loads((bk[0] / "names.json").read_text())["secret_names_before"] == {"sw-factory": ["CONSOLE_READ_KEY", NAME], m.GAME_PROJECT: [NAME, "OTHER"]}
assert files_with(home, KEY) == ["console.json"], "only console.json holds the key: no backup, no marker"
assert o.count(KEY) == 1 and "ONCE" in o and "--revoke" in o and "Verified" in o and o.index("Backup") < o.index(KEY)
assert m.shown(home).is_file() and not m.marker(home).exists()
assert not any(KEY in path for _, path in p.seen), "the real key is never put in a URL: the URL check uses a dummy"
assert [x[0] for x in p.seen] == ["GET", "GET", "POST", "POST", "GET", "GET"], p.seen
# once shown, a plain run changes nothing (Roy's key stays)
n = len(f.writes()); rc, o, _ = run(f, home=home, key="fk_AGAIN_" + "a" * 30)
assert rc == 1 and len(f.writes()) == n and conf(home)["factory_key"] == KEY and "already" in o and "Nothing changed" in o, o
# no console.json: the key is still given, and it says so
rc, o, home = run(Fake(), home=newhome(None)); assert rc == 0 and o.count(KEY) == 1 and "No console.json" in o and not (home / "console.json").exists(), o

# ---- the write checks: 403, or 503 with exactly the no-answer-key text; anything else fails ----
rc, o, _ = run(Fake(), site(answer=(503, NOKEY), cmd=(503, NOKEY))); assert rc == 0 and o.count(KEY) == 1, o
for bad in ((200, {"ok": True}), (503, {"error": "database down"}), (503, {"error": "answer key not set on server."}), (503, None), (400, {"error": "bad request"}), (500, None), (401, NO), (0, None)):
    for route, probe in (("POST /api/console/answer", site(answer=bad)), ("POST /api/console/cmd", site(cmd=bad))):
        f = Fake(); rc, o, home = run(f, probe)
        assert rc == 2 and KEY not in o and ("VERIFY FAILED: %s answered HTTP %s" % (route, bad[0])) in o and "--revoke" in o, (bad, o)
        if bad[1] and "error" in bad[1]: assert '"%s"' % bad[1]["error"] in o, o
        assert f.p[GAME] == {NAME, "OTHER"} and not m.shown(home).exists() and m.marker(home).is_file(), "failed: leftover kept for the next run, not marked done"
# the read check: 200 AND state ok
for state in ("stale", "unknown", None):
    rc, o, _ = run(Fake(), site(read=(200, {"state": state}))); assert rc == 2 and KEY not in o and "VERIFY FAILED" in o and "not current" in o and "/api/console/factory" in o and "200" in o, o
# the other two doors
rc, o, _ = run(Fake(), site(other=(200, {}))); assert rc == 2 and KEY not in o and "GET /api/console/questions answered HTTP 200" in o, o
rc, o, _ = run(Fake(), site(url=(503, NOKEY))); assert rc == 2 and KEY not in o and "?key=<a dummy> answered HTTP 503" in o and NOKEY["error"] in o, o
# never live: the last answer is shown; the server's text is cut and a key in it is masked; no body
rc, o, _ = run(Fake(), site(read=(403, {"error": "bad key " + KEY + " " + "w " * 100, "secret_body": "BODYTEXT"})))
assert rc == 2 and KEY not in o and "BODYTEXT" not in o and "GET /api/console/factory answered HTTP 403" in o and "***" in o and "w " * 45 not in o, o
# the pending message after a failed check does not blame the deploy
f = Fake(); rc, o, home = run(f, site(answer=(200, None))); assert "did not finish" not in o and "redeploy" not in o.lower(), o
rc, o, _ = run(f, home=home, check=True); assert rc == 0 and "PENDING" in o and "stopped before its key was shown" in o and "redeploy" not in o.lower() and "failed" not in o.lower(), o
rc, o, _ = run(f, home=home, key="fk_SECOND_" + "y" * 30)
assert rc == 0 and o.count("fk_SECOND_") == 1 and conf(home)["factory_key"].startswith("fk_SECOND_") and not m.marker(home).exists(), o

# ---- unexpected = nothing changed ----
for label, fk, kw in (("unreadable project", Fake(read_ok=False), {}), ("set fails", Fake(patch_ok=False), {}), ("other address", Fake(sub="sw-factory-9x.pages.dev"), {}), ("broken console.json", Fake(), {"home": newhome("{not json")})):
    before = (kw["home"] / "console.json").read_text() if "home" in kw else json.dumps(CONF)
    rc, o, home = run(fk, **kw)
    assert rc == 1 and KEY not in o and "Nothing changed" in o and not fk.sent and fk.disp.n == 0 and (home / "console.json").read_text() == before, (label, rc, o)
    assert "t" * 40 not in o, "an API error text is masked and cut"
assert run(Fake(), tok="")[0] == 1, "no token: nothing changed"
# the deploy cannot be started: one manual step, no key
rc, o, _ = run(Fake(), dispatch=Dispatch(404, {"message": "Not Found"})); assert rc == 2 and KEY not in o and "HTTP 404" in o and "Not Found" in o and "console-deploy" in o and "--revoke" in o, o
rc, o, _ = run(Fake(), dispatch=Dispatch(0)); assert rc == 2 and KEY not in o and "gh auth login" in o
# the game project cannot be read or written: Roy still gets the key, and it says what is left
rc, o, _ = run(Fake(game_ok=False)); assert rc == 0 and o.count(KEY) == 1 and "check by hand" in o, o
rc, o, _ = run(Fake(game_patch_ok=False)); assert rc == 0 and o.count(KEY) == 1 and "NOT removed" in o and "by hand" in o, o
f = Fake(game=()); rc, o, _ = run(f); assert rc == 0 and f.writes() == [("PATCH", OWN)], o

# ---- after the key was shown: a plain run still retries the game secret; --check lists it while it is pending; Roy's key stays ----
f = Fake(game_patch_ok=False); rc, o, home = run(f); assert rc == 0 and o.count(KEY) == 1 and "Try again" in o and m.ME in o and f.p[GAME] == {NAME, "OTHER"}, o
n, d0 = len(f.writes()), f.p[OWN].copy()
rc, o, _ = run(f, home=home, check=True)
assert rc == 0 and len(f.writes()) == n and f.disp.n == 0 and "still there" in o and "would back up and remove" in o and "Nothing changed" in o and len(backups(home)) == 1, o
rc, o, _ = run(f, home=home, key="fk_AGAIN_" + "a" * 30)
assert rc == 1 and "NOT removed" in o and "fk_AGAIN" not in o and f.disp.n == 0, o
f.ok[("PATCH", GAME)] = True; del f.log[:], f.sent[:]
rc, o, _ = run(f, home=home, key="fk_AGAIN_" + "a" * 30)
assert rc == 0 and f.writes() == [("PATCH", GAME)] and f.p[GAME] == {"OTHER"} and f.p[OWN] == d0 and f.disp.n == 0 and conf(home)["factory_key"] == KEY and m.shown(home).is_file(), o
assert "is removed" in o and "fk_AGAIN" not in o and KEY not in o and o.index("Backup") < o.index("is removed"), o
rc, o, _ = run(f, home=home, check=True); assert rc == 1 and "already" in o and "still there" not in o, o
f.ok[("GET", GAME)] = False; rc, o, _ = run(f, home=home); assert rc == 1 and "could not be read" in o and "Nothing changed" in o, o

# ---- the real probe: the write checks send a body the server can never apply ----
calls = []
def fake_http(method, url, headers=None, body=None):
    calls.append((method, url, body))
    if url == m.SITE + "/api/console/factory": return 200, {"state": "ok"}
    return 403, {"error": "forbidden"}
real, m.http = m.http, fake_http
home, lines = newhome(), []
rc = m.main(call=Fake(), dispatch=Dispatch(), gen=lambda: KEY, home=home, conf=home / "console.json", tok="t", wait=0, tries=3, out=lines.append)
m.http = real
assert rc == 0, lines
assert [(u, b) for meth, u, b in calls if meth != "GET"] == [(m.SITE + "/api/console/answer", {}), (m.SITE + "/api/console/cmd", {})], calls
assert all(u.startswith(m.SITE + "/") for _, u, _ in calls) and m.PROBE_BODY == {}, "only the console site is asked, and the probe body is empty"

# ---- --revoke: delete on the console site, factory_key removed, console deploy ----
home = newhome(); f = Fake(); run(f, home=home)
rc, o, _ = run(f, home=home, revoke=True)
assert rc == 0 and NAME not in f.p[OWN] and f.disp.n == 1 and conf(home) == {k: v for k, v in CONF.items() if k != "factory_key"} and not m.shown(home).exists(), o
assert o.index("Backup") < o.index("deleted")
rc, o, _ = run(f, home=home); assert rc == 0 and o.count(KEY) == 1, "after --revoke a plain run makes a new key: " + o
f = Fake(names=("OTHER",)); rc, o, _ = run(f, revoke=True); assert rc == 0 and not f.writes() and "already revoked" in o
rc, o, _ = run(Fake(), revoke=True, dispatch=Dispatch(0)); assert rc == 2 and "NOT started" in o

# ---- #4117: after the key was shown it is offered to the vault helper once (name + value); never on a failed run, a check or a revoke ----
kept = []
f = Fake(); rc, o, _ = run(f, keep=lambda n, v: kept.append((n, v))); assert rc == 0 and kept == [(m.NAME, KEY)] and o.index(KEY) < len(o), (rc, kept)
kept.clear(); rc, o, _ = run(Fake(), site(read=(500, None)), keep=lambda n, v: kept.append((n, v))); assert rc == 2 and not kept, "a failed run offers nothing"
rc, o, _ = run(Fake(), check=True, keep=lambda n, v: kept.append((n, v))); assert not kept

# ---- flags: unknown = exit 2 before any change ----
env = {**os.environ, "CLOUDFLARE_API_TOKEN": "", "OREN_ENV": str(Path(tempfile.mkdtemp()) / "none.env"), "OREN_HOME": tempfile.mkdtemp()}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env); assert r.returncode == 1 and "Nothing changed" in r.stdout, r
assert "agents never run" in src.lower() and "getpass" not in src
print("ok #3445 / #3969 owner script (factory read key)")

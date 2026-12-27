"""#5728: owner script that makes the console's key-store token (its own narrow door, never printed), sets it on the console's own site and keeps the local copy for the agents. Fake Cloudflare, fake site, no network.
Run: python3 tools/test_owner_script_5728.py"""
import importlib.util, json, os, stat, subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "owner_scripts" / "5728_console_key_store.py"
spec = importlib.util.spec_from_file_location("owner5728", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
T, S = "CONSOLE_STORE_TOKEN", "CONSOLE_STORE_SEAL"
URL = "https://sw-factory.pages.dev"

class World:
    """Cloudflare (the secrets of the project) and the live site (what the last deploy made live)."""
    def __init__(self, env=None, patch=200, deploys=True, sub="sw-factory.pages.dev"):
        self.env, self.live, self.patch, self.deploys, self.sub, self.log, self.bodies, self.disp = dict(env or {"CONSOLE_READ_KEY": "x"}), dict(env or {}), patch, deploys, sub, [], [], 0
    def cf(self, method, path, body=None):
        assert path == "/pages/projects/sw-factory", "only the console's own project: " + path
        self.log.append(method)
        if method == "GET": return 200, {"result": {"subdomain": self.sub, "deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text"} for n in self.env}}}}}
        assert method == "PATCH" and list(body) == ["deployment_configs"], (method, body)
        if self.patch != 200: return self.patch, {"errors": [{"message": "bad value " + json.dumps(body)}]}      # the worst error text: it echoes the request
        self.bodies.append(body)
        for k, v in body["deployment_configs"]["production"]["env_vars"].items():
            if v is None: self.env.pop(k, None)
            else: assert v["type"] == "secret_text"; self.env[k] = v["value"]
        return 200, {}
    def dispatch(self):
        self.disp += 1
        if self.deploys: self.live = dict(self.env)
        return 204, None
    def probe(self, url, key):
        """The route's own order: not set up 503, a wrong token 403, the right token with an empty body 400."""
        assert url == self_url(self), url
        return 503 if not (self.live.get(T) and self.live.get(S)) else 400 if key == self.live[T] else 403
def self_url(w): return "https://" + w.sub

OUT = []
def run(w, home=None, **kw):
    home = home or Path(tempfile.mkdtemp(prefix="h5728-")); lines = []
    rc = m.main(call=w.cf, probe=w.probe, dispatch=w.dispatch, home=home, tok="fake", wait=0, tries=2, out=lines.append, **kw)
    OUT.append("\n".join(lines)); return rc, OUT[-1], home
def files(h): return sorted(str(p.relative_to(h)).replace(os.sep, "/") for p in h.rglob("*") if p.is_file())
def local(h): return json.loads((h / "console_key_store.json").read_text(encoding="utf-8"))
SECRETS = []

# --check changes nothing: no file, no secret, no deploy
w = World(); rc, o, h = run(w, check=True)
assert rc == 0 and w.log == ["GET"] and files(h) == [] and w.disp == 0 and "CHECK" in o and "Nothing changed" in o, (rc, o)
# the real run: backup first (names only), two new secrets, deploy, live proof, the local copy for this user only
w = World(); rc, o, h = run(w); d = local(h); SECRETS += [w.env[T], w.env[S]]
assert rc == 0 and w.disp == 1 and set(w.env) == {"CONSOLE_READ_KEY", T, S} and list(w.bodies[0]["deployment_configs"]["production"]["env_vars"]) == [T, S], (rc, o)
assert d == {"url": URL, "token": w.env[T]} and len(w.env[T]) >= 40 and len(w.env[S]) >= 40 and w.env[T] != w.env[S]
assert sys.platform == "win32" or stat.S_IMODE((h / "console_key_store.json").stat().st_mode) == 0o600
bk = list((h / "backups" / "5728_console_key_store").glob("*.json")); assert len(bk) == 1 and json.loads(bk[0].read_text(encoding="utf-8"))["secret_names_before"] == ["CONSOLE_READ_KEY"]
for p in h.rglob("*"):
    if p.is_file(): t = p.read_text(encoding="utf-8"); assert w.env[S] not in t and (w.env[T] not in t or p.name == "console_key_store.json"), p
assert "--undo" in o and "Done" in o
# again: already done, for a plain run and for --check (owner_run reads that line)
keep = dict(w.env)
for kw in ({}, {"check": True}): rc, o, _ = run(w, h, **kw); assert rc == 0 and o.lower().startswith("already done") and w.env == keep and w.disp == 1, (kw, o)
# --undo --check changes nothing; --undo takes the token off the site and this machine; the sealing secret stays, so keys that agents stored keep working
rc, o, _ = run(w, h, undo=True, check=True); assert rc == 0 and w.env == keep and (h / "console_key_store.json").is_file() and w.disp == 1 and "Nothing changed" in o, o
rc, o, _ = run(w, h, undo=True); assert rc == 0 and T not in w.env and w.env[S] == keep[S] and not (h / "console_key_store.json").exists() and w.disp == 2 and w.live.get(T) is None, o
rc, o, _ = run(w, h, undo=True); assert rc == 0 and w.disp == 2 and "Nothing changed" in o
# a new run after the undo: a new token, the same sealing secret
rc, o, _ = run(w, h); SECRETS += [w.env[T]]; assert rc == 0 and w.env[T] != keep[T] and w.env[S] == keep[S] and local(h)["token"] == w.env[T]
# a deploy that did not go live: exit 2; --check does not call it done; the next plain run only deploys again
w = World(deploys=False); rc, o, h = run(w); SECRETS += [w.env[T], w.env[S]]; first = dict(w.env); assert rc == 2 and "--undo" in o, (rc, o)
rc, o, _ = run(w, h, check=True); assert rc == 0 and "already done" not in o.lower() and "Nothing changed" in o and w.disp == 1, o
w.deploys = True; rc, o, _ = run(w, h); assert rc == 0 and w.env == first and w.disp == 2 and "Done" in o, o
# the site has a token this machine does not know: nothing changes, it names the undo
rc, o, h2 = run(w); assert rc == 1 and files(h2) == [] and w.env == first and "--undo" in o and "Nothing changed" in o, o
# Cloudflare refuses: nothing kept here, and its error text does not leak the values; no answer at all: said plainly, a rerun finishes it
w = World(patch=400); rc, o, h = run(w); assert rc == 1 and "Nothing changed" in o and not (h / "console_key_store.json").exists() and w.disp == 0 and "cst_" not in o and "css_" not in o, o
w = World(patch=0); rc, o, h = run(w); assert rc == 2 and "again" in o and w.disp == 0, o
w.patch = 200; rc, o, _ = run(w, h); assert rc == 0 and local(h)["token"] == w.env[T]; SECRETS += [w.env[T], w.env[S]]
# the project cannot be read / no token for Cloudflare: nothing changes
class NoRead(World):
    def cf(self, method, path, body=None): return 403, None
rc, o, h = run(NoRead()); assert rc == 1 and files(h) == [] and "Nothing changed" in o
lines = []; assert m.main(tok="", home=h, out=lines.append) == 1 and "Nothing changed" in lines[0]
# the project's real address is used (a taken name gets a suffix)
w = World(sub="sw-factory-abc.pages.dev"); rc, o, h = run(w); assert rc == 0 and local(h)["url"] == "https://sw-factory-abc.pages.dev"; SECRETS += [w.env[T], w.env[S]]
# the agent command reads the file this script writes
ks = importlib.util.spec_from_file_location("console_key", SCRIPT.parents[1] / "console_key.py"); K = importlib.util.module_from_spec(ks); ks.loader.exec_module(K)
assert K.load_token(h) == local(h) and K.OWNER == m.ME
# nothing it printed holds a value
for s in SECRETS: assert not any(s in o for o in OUT), "a secret was printed"
# registry: owner-only, reason secret; an unknown flag stops with exit 2
e = next(x for x in json.loads((SCRIPT.parent / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "5728")
assert e["file"] == SCRIPT.name and e["kind"] == "owner-only" and e["reason"] == "secret" and e["secret"] is True, e
c = next(x for x in json.loads((SCRIPT.parents[1] / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8")) if x["slug"] == "console-key-store-5728")
assert c["steps_he"][0] == "ONE_COMMAND:5728" and len(c["steps_he"]) <= 3 and c["check"] == "pages-secret:" + T, "his to-do card: one command, closes by itself"
r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--nope"], capture_output=True, text=True, encoding="utf-8"); assert r.returncode == 2
print("ok #5728 owner script")

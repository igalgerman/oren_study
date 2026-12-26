"""#5520: the owner script that gives the server-down alarm its own clock outside every machine (a free Cloudflare cron Worker). Fake Cloudflare, no network.
Run: python3 tools/test_owner_script_5520.py"""
import importlib.util, json, shutil, subprocess, sys, tempfile
from pathlib import Path
TOOLS = Path(__file__).resolve().parent
SCRIPT = TOOLS / "owner_scripts" / "5520_cloud_clock.py"
spec = importlib.util.spec_from_file_location("owner5520", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "KEY-" + "z" * 40

class Fake:
    def __init__(self, names=(), worker=False, fail=""):
        self.names, self.worker, self.fail, self.log, self.upload = set(names), worker, fail, [], b""
        self.cron = [{"cron": m.CRON}] if worker else []
    def __call__(self, method, path, body=None, raw=None, ctype=None):
        self.log.append(f"{method} {path}")
        if self.fail and f"{method} {path}".startswith(self.fail): return 403, {"errors": [{"message": "no"}]}
        if path == "/pages/projects/sw-factory":
            if method == "GET": return 200, {"result": {"subdomain": "sw-factory-x1.pages.dev", "deployment_configs": {"production": {"env_vars": {n: {} for n in self.names}}}}}
            self.body = body
            for k, v in body["deployment_configs"]["production"]["env_vars"].items(): (self.names.discard(k) if v is None else self.names.add(k))
            return 200, {}
        if path == "/workers/scripts": return 200, {"result": [{"id": m.WORKER}] if self.worker else []}
        if path == f"/workers/scripts/{m.WORKER}":
            self.worker = method == "PUT"; self.upload = raw or b""; return 200, {}
        if path == f"/workers/scripts/{m.WORKER}/schedules":
            if method == "GET": return 200, {"result": {"schedules": self.cron}}
            self.cron = body; return 200, {}
        raise AssertionError(path)

def run(f, probe=200, **kw):
    home, lines, disp, seen = Path(tempfile.mkdtemp(prefix="h5520-")), [], [], []
    def live(url, key): seen.append((url, key)); return probe
    rc = m.main(call=f, probe=live, dispatch=lambda: disp.append(1) or (204, None), home=home, tok="fake", wait=0, tries=1, out=lines.append, gen=lambda: KEY, **kw)
    return rc, "\n".join(lines), home, disp, seen

def writes(f): return [l for l in f.log if not l.startswith("GET")]

f = Fake(["OTHER"]); rc, o, home, d, _ = run(f, check=True)
assert rc == 0 and writes(f) == [] and not d and not list(home.rglob("*")) and "Nothing changed" in o, o
f = Fake(["OTHER"]); rc, o, home, d, seen = run(f)
assert rc == 0 and d == [1] and f.worker and f.names == {"OTHER", m.NAME}, (rc, o)
assert f.cron == [{"cron": "*/5 * * * *"}]
assert KEY.encode() in f.upload and b"https://sw-factory-x1.pages.dev/api/console/pc-watch" in f.upload and b"scheduled" in f.upload, "the Worker gets the key as a secret binding and the real address"
assert seen == [("https://sw-factory-x1.pages.dev/api/console/pc-watch", KEY)]
assert "zzzz" not in o and "--undo" in o
bk = list((home / "backups" / "5520_cloud_clock").glob("*.json")); assert len(bk) == 1 and "zzzz" not in bk[0].read_text()
f = Fake([m.NAME], worker=True); rc, o, *_ = run(f); assert rc == 0 and writes(f) == [] and "already" in o
f = Fake([m.NAME]); rc, o, *_ = run(f); assert rc == 0 and f.worker, "half set up: done again with a new key"
f = Fake(fail=f"PUT /workers/scripts/{m.WORKER}/schedules"); rc, o, *_ = run(f); assert rc == 2 and f.worker and m.NAME in f.names
f.fail = ""; rc, o, *_ = run(f); assert rc == 0 and f.cron == [{"cron": m.CRON}] and "already" not in o, "a failed timer step is done again"
f = Fake(fail="GET /workers/scripts"); rc, o, *_ = run(f); assert rc == 1 and writes(f) == [] and "Workers Scripts" in o and "Nothing changed" in o, o
f = Fake(fail="PUT /workers/scripts"); rc, o, home, d, _ = run(f); assert rc == 2 and not d and "--undo" in o, o
f = Fake(); rc, o, *_ = run(f, probe=403); assert rc == 2 and "--undo" in o, o
f = Fake([m.NAME, "OTHER"], worker=True); rc, o, home, d, _ = run(f, undo=True)
assert rc == 0 and not f.worker and f.names == {"OTHER"} and d == [1], o
f = Fake(); rc, o, *_ = run(f, undo=True); assert rc == 0 and writes(f) == []
r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--nope"], capture_output=True, text=True); assert r.returncode == 2

# the Worker itself: its timer POSTs the silent-machine route with its key; a refusal fails the run (visible in Cloudflare)
if shutil.which("node"):
    js = (TOOLS / "console" / "clock_worker.js").read_text(encoding="utf-8")
    test = js.replace("export default", "const W=") + """
const seen=[];globalThis.fetch=async(u,o)=>{seen.push([u,o.method,o.headers['x-console-key']]);return {ok:seen.length<2,status:403};};
(async()=>{const env={URL:'https://x/api/console/pc-watch',CLOCK_KEY:'k'};await W.scheduled({},env);let bad=false;try{await W.scheduled({},env);}catch(e){bad=true;}
console.log(JSON.stringify([seen[0],bad]));})();"""
    r = subprocess.run(["node", "-e", test], capture_output=True, text=True, timeout=60)
    assert json.loads(r.stdout) == [["https://x/api/console/pc-watch", "POST", "k"], True], r.stdout + r.stderr
print("ok #5520 owner script")

"""#3424: owner script that sets the Pages secret CONSOLE_SUBSCRIBE_KEY (random, never printed) and redeploys. Fake Cloudflare, no network.
Run: python3 tools/test_owner_script_3424.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "owner_scripts" / "3424_console_subscribe_key.py"
spec = importlib.util.spec_from_file_location("owner3424", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

class Fake:
    def __init__(self, names=(), db=True, patch_ok=True): self.names, self.db, self.patch_ok, self.log, self.sent = set(names), db, patch_ok, [], []
    def __call__(self, method, path, body=None):
        self.log.append(method)
        if method == "GET":
            return 200, {"result": {"deployment_configs": {"production": {"env_vars": {n: {} for n in self.names}, "d1_databases": {"DB": {"id": "x"}} if self.db else {}}}}}
        if not self.patch_ok: return 500, None
        self.sent.append(body); ev = body["deployment_configs"]["production"]["env_vars"]
        for k, v in ev.items(): (self.names.discard(k) if v is None else self.names.add(k))
        return 200, {}

def run(f, **kw):
    home, lines, disp = Path(tempfile.mkdtemp(prefix="h3424-")), [], []
    rc = m.main(call=f, dispatch=lambda: disp.append(1) or (204, None), home=home, tok="fake", wait=0, tries=1, out=lines.append, gen=lambda: "KEY-" + "z" * 40, **kw)
    return rc, "\n".join(lines), home, disp

f = Fake(["OTHER"]); rc, o, home, d = run(f, check=True)
assert rc == 0 and "PATCH" not in f.log and not d and not list(home.rglob("*")) and "Nothing changed" in o, o
f = Fake(["OTHER"]); rc, o, home, d = run(f)
assert rc == 0 and d == [1] and f.sent == [{"deployment_configs": {"production": {"env_vars": {"CONSOLE_SUBSCRIBE_KEY": {"type": "secret_text", "value": "KEY-" + "z" * 40}}}}}], (rc, o)
assert "zzzz" not in o and "--undo" in o
bk = list((home / "backups" / "3424_console_subscribe_key").glob("*.json")); assert len(bk) == 1 and "zzzz" not in bk[0].read_text() and json.loads(bk[0].read_text())["variable_names_before"] == ["OTHER"]
f = Fake(["CONSOLE_SUBSCRIBE_KEY"]); rc, o, home, d = run(f); assert rc == 0 and "PATCH" not in f.log and "already set" in o and not d
f = Fake(db=False); rc, o, home, d = run(f); assert rc == 1 and "PATCH" not in f.log and "DB" in o
f = Fake(patch_ok=False); rc, o, home, d = run(f); assert rc == 1 and not d and "Nothing changed" in o
f = Fake(["CONSOLE_SUBSCRIBE_KEY"]); rc, o, home, d = run(f, undo=True)
assert rc == 0 and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {"CONSOLE_SUBSCRIBE_KEY": None} and d == [1]
f = Fake(); rc, o, home, d = run(f, undo=True); assert rc == 0 and "PATCH" not in f.log
r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--nope"], capture_output=True, text=True); assert r.returncode == 2
print("ok #3424 owner script")

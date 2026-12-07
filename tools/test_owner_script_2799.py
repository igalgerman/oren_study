"""#2799: owner script that revokes / grants the Dot's TEST access (Pages variable MCP_TEST_OFF). Fake Cloudflare, no network.
--check changes nothing; revoke sets the plain variable, backs up first, redeploys; grant deletes it; already-done = nothing changed; failed set = nothing changed.
Run: python3 tools/test_owner_script_2799.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "owner_scripts" / "2799_mcp_test_access.py"
spec = importlib.util.spec_from_file_location("owner2799", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

class Fake:
    def __init__(self, names=(), patch_ok=True): self.names, self.patch_ok, self.log, self.sent = set(names), patch_ok, [], []
    def __call__(self, method, path, body=None):
        self.log.append(method)
        if method == "GET": return 200, {"result": {"deployment_configs": {"production": {"env_vars": {n: {} for n in self.names}}}}}
        if not self.patch_ok: return 500, None
        self.sent.append(body); ev = body["deployment_configs"]["production"]["env_vars"]
        for k, v in ev.items(): (self.names.discard(k) if v is None else self.names.add(k))
        return 200, {}

def run(f, **kw):
    home, lines, disp = Path(tempfile.mkdtemp(prefix="h2799-")), [], []
    rc = m.main(call=f, dispatch=lambda: disp.append(1) or (204, None), home=home, tok="fake", wait=0, tries=1, out=lines.append, **kw)
    return rc, "\n".join(lines), home, disp

f = Fake(["OTHER"]); rc, o, home, d = run(f, check=True)
assert rc == 0 and "PATCH" not in f.log and not d and not list(home.rglob("*")) and "Nothing changed" in o, o
f = Fake(["OTHER"]); rc, o, home, d = run(f)
assert rc == 0 and f.sent == [{"deployment_configs": {"production": {"env_vars": {"MCP_TEST_OFF": {"type": "plain_text", "value": "1"}}}}}] and d == [1], (rc, o)
bk = list((home / "backups" / "2799_mcp_test_access").glob("*.json")); assert len(bk) == 1 and json.loads(bk[0].read_text())["variable_names_before"] == ["OTHER"]
assert "REVOKED" in o and "--grant" in o
f = Fake(["MCP_TEST_OFF"]); rc, o, home, d = run(f); assert rc == 0 and "PATCH" not in f.log and "already revoked" in o and not d
f = Fake(["MCP_TEST_OFF"]); rc, o, home, d = run(f, grant=True)
assert rc == 0 and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {"MCP_TEST_OFF": None} and d == [1] and "MCP_TEST_OFF" not in f.names and "back ON" in o
f = Fake(); rc, o, home, d = run(f, grant=True); assert rc == 0 and "PATCH" not in f.log and "already on" in o
f = Fake(patch_ok=False); rc, o, home, d = run(f); assert rc == 1 and not d and "Nothing changed" in o
rc, o, home, d = run(Fake(), check=True, grant=True); assert rc == 0 and "already on" in o
r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--nope"], capture_output=True, text=True); assert r.returncode == 2
print("ok #2799 owner script")

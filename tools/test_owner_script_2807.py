"""#2807: owner script that wires / unwires the Dot's production route POST /api/dot/act (Pages variable DOT_ACT_ON). Fake Cloudflare, no network.
--check changes nothing; wiring needs the Dot key to exist, backs up first, sets the plain variable, redeploys; --undo deletes it (the live route is gone); already-done = nothing changed;
failed set = nothing changed; an unknown flag exits 2; no secret is printed or sent.
Run: python3 tools/test_owner_script_2807.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
SCRIPT = Path(__file__).resolve().parent / "owner_scripts" / "2807_dot_act_route.py"
spec = importlib.util.spec_from_file_location("owner2807", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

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
    home, lines, disp = Path(tempfile.mkdtemp(prefix="h2807-")), [], []
    rc = m.main(call=f, dispatch=lambda: disp.append(1) or (204, None), home=home, tok="fake-cf-token", wait=0, tries=1, out=lines.append, **kw)
    return rc, "\n".join(lines), home, disp

KEY = "DOT_READ_KEY"
f = Fake([KEY]); rc, o, home, d = run(f, check=True)
assert rc == 0 and "PATCH" not in f.log and not d and not list(home.rglob("*")) and "Nothing changed" in o, o            # --check changes nothing
f = Fake([KEY, "OTHER"]); rc, o, home, d = run(f)
assert rc == 0 and f.sent == [{"deployment_configs": {"production": {"env_vars": {"DOT_ACT_ON": {"type": "plain_text", "value": "1"}}}}}] and d == [1], (rc, o)   # one plain variable, no secret
bk = list((home / "backups" / "2807_dot_act_route").glob("*.json")); assert len(bk) == 1 and json.loads(bk[0].read_text())["variable_names_before"] == [KEY, "OTHER"]
assert "WIRED" in o and "--undo" in o and "fake-cf-token" not in o, o
f = Fake([KEY, "DOT_ACT_ON"]); rc, o, home, d = run(f); assert rc == 0 and "PATCH" not in f.log and "already wired" in o and not d
f = Fake([KEY, "DOT_ACT_ON"]); rc, o, home, d = run(f, undo=True)
assert rc == 0 and f.sent[0]["deployment_configs"]["production"]["env_vars"] == {"DOT_ACT_ON": None} and d == [1] and "DOT_ACT_ON" not in f.names and "REMOVED" in o     # undo = the live route is gone
f = Fake([KEY]); rc, o, home, d = run(f, undo=True); assert rc == 0 and "PATCH" not in f.log and "not wired" in o
f = Fake(["OTHER"]); rc, o, home, d = run(f); assert rc == 1 and "PATCH" not in f.log and not d and "DOT_READ_KEY" in o and "Nothing changed" in o      # no Dot key = nothing to wire
f = Fake(["OTHER"]); rc, o, home, d = run(f, undo=True); assert rc == 0 and "not wired" in o
f = Fake([KEY], patch_ok=False); rc, o, home, d = run(f); assert rc == 1 and not d and "Nothing changed" in o
rc, o, home, d = run(Fake([KEY, "DOT_ACT_ON"]), check=True, undo=True); assert rc == 0 and "Nothing changed" in o
rc2 = m.main(tok="", out=lambda s: None); assert rc2 == 1
for bad in (["--nope"], ["--check", "--grant"], ["--undo=1x"]):
    r = subprocess.run([sys.executable, "-B", str(SCRIPT), *bad], capture_output=True, text=True); assert r.returncode == 2, (bad, r.returncode)
print("ok #2807 owner script")

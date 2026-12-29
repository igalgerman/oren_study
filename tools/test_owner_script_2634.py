"""#2634: the App key owner script: --check changes nothing, backup first, not-a-key = nothing changed, --revoke restores, unknown flag = exit 2.
Run: python3 tools/test_owner_script_2634.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2634_app_token.py"
spec = importlib.util.spec_from_file_location("owner2634", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = "-----BEGIN RSA PRIVATE KEY-----\nFAKEFAKE\n-----END RSA PRIVATE KEY-----\n"
h = Path(tempfile.mkdtemp(prefix="h2634-")); src = Path(tempfile.mkdtemp(prefix="s2634-")) / "dl.pem"; src.write_text(KEY, encoding="utf-8")
msgs = []; ask = lambda _p: str(src); out = msgs.append
def tree(): return sorted(str(p) for p in h.rglob("*"))
assert m.main(check=True, home=h, ask=lambda p: 1 / 0, out=out) == 0 and tree() == [], "--check changes nothing and asks nothing"
bad = Path(tempfile.mkdtemp()) / "x.txt"; bad.write_text("not a key")
assert m.main(home=h, ask=lambda p: str(bad), out=out) == 1 and tree() == [], "not a key = nothing changed"
assert m.main(home=h, ask=lambda p: str(h / "missing.pem"), out=out) == 1 and tree() == []
assert m.main(home=h, ask=ask, out=out) == 0 and (h / "app.pem").read_text() == KEY, "key copied"
assert not any("FAKEFAKE" in x for x in msgs), "the key is never printed"
assert m.main(home=h, ask=lambda p: 1 / 0, out=out) == 0, "already there = nothing asked"
assert m.main(check=True, revoke=True, home=h, out=out) == 0 and (h / "app.pem").exists()
assert m.main(revoke=True, home=h, out=out) == 0 and not (h / "app.pem").exists(), "no backup before = revoke deletes"
(h / "app.pem").write_text("old, not a key")   # an unexpected old file is backed up, then replaced
assert m.main(home=h, ask=ask, out=out) == 0 and list((h / "backups" / "2634_app_token").glob("*.pem")), "backup first"
assert m.main(revoke=True, home=h, out=out) == 0 and (h / "app.pem").read_text() == "old, not a key", "revoke restores the backup"
r = subprocess.run([sys.executable, str(SCRIPT), "--force"], capture_output=True, text=True)
assert r.returncode == 2, "unknown flag = exit 2"
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = _load_registry(HERE / "owner_scripts" / "registry")
assert any(x["file"] == "2634_app_token.py" and x.get("secret") for x in reg), "registered as a secret script"
print("ok #2634 owner script")

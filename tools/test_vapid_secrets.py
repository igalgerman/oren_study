# #1586 vapid_secrets.py with a fake Cloudflare: backs up first, never overwrites, never prints a key, undo deletes both.
import contextlib, io, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import vapid_secrets as V

def proj(names): return {"result": {"deployment_configs": {"production": {"env_vars": {n: {"type": "secret_text"} for n in names}}}}}
def run(args, names, patch_ok=True):
    log = []
    def call(m, b):
        log.append((m, b)); return (proj(names) if m == "GET" else ({"success": True} if patch_ok is True else {"success": False} if patch_ok == "refused" else {} if patch_ok == "bare" else None)) if names is not None else None
    bk = Path(tempfile.mkdtemp()) / "b.json"; out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = V.main(args, call=call, gen=lambda: {"VAPID_PUBLIC_KEY": "PUBSECRET", "VAPID_PRIVATE_KEY": "PRIVSECRET"}, backup=bk)
    return rc, out.getvalue(), log, bk

rc, o, log, bk = run(["--check"], [])
assert rc == 0 and "VAPID_PUBLIC_KEY: missing" in o and [m for m, _ in log] == ["GET"]
rc, o, log, bk = run(["--set"], ["OTHER"])
assert rc == 0 and bk.exists() and json.loads(bk.read_text())["secret_names_before"] == ["OTHER"], o
sent = [b for m, b in log if m == "PATCH"][0]["deployment_configs"]["production"]["env_vars"]
assert sent["VAPID_PUBLIC_KEY"]["value"] == "PUBSECRET" and "PUBSECRET" not in o and "PRIVSECRET" not in o and "--undo" in o
rc, o, log, bk = run(["--set"], ["VAPID_PUBLIC_KEY"])            # one exists: nothing changes
assert rc == 1 and not bk.exists() and all(m == "GET" for m, _ in log)
rc, o, log, bk = run(["--set"], None)                            # unreadable: nothing changes
assert rc == 1 and not bk.exists() and "nothing changed" in o
rc, o, log, bk = run(["--set"], [], patch_ok=False); assert rc == 1 and "set failed" in o; assert not bk.exists()   # #3938 a failed PATCH leaves no backup behind
rc, o, log, bk = run(["--set"], [], patch_ok="refused"); assert rc == 1 and "set failed" in o   # #2710: success:false
rc, o, log, bk = run(["--set"], [], patch_ok="bare"); assert rc == 1 and "set failed" in o   # #2710: answer without success:true is a failure
def no_pkg(): raise ImportError("cryptography")
bk = Path(tempfile.mkdtemp()) / "b.json"; out = io.StringIO(); log = []
with contextlib.redirect_stdout(out): rc = V.main(["--set"], call=lambda m, b: (log.append(m), proj([]) if m == "GET" else {})[1], gen=no_pkg, backup=bk)
assert rc == 1 and "pip install cryptography" in out.getvalue() and not bk.exists() and log == ["GET"], (rc, out.getvalue(), log)   # no backup, no PATCH
# #1586: the token comes from the environment first, else from <repo>/.env (the owner keeps it there)
import os
envf = Path(tempfile.mkdtemp()) / ".env"; envf.write_text('X=1\nexport CLOUDFLARE_API_TOKEN = "tok-from-env-file"\n', encoding="utf-8")
old_env, old_tok = V.ENV, os.environ.pop("CLOUDFLARE_API_TOKEN", None)
V.ENV = envf; assert V.token() == "tok-from-env-file"
os.environ["CLOUDFLARE_API_TOKEN"] = "tok-from-process"; assert V.token() == "tok-from-process"
del os.environ["CLOUDFLARE_API_TOKEN"]; V.ENV = envf.parent / "missing.env"; assert V.token() == ""
V.ENV = old_env
if old_tok is not None: os.environ["CLOUDFLARE_API_TOKEN"] = old_tok
rc, o, log, bk = run(["--undo"], list(V.NAMES))
assert rc == 0 and [b for m, b in log if m == "PATCH"][0]["deployment_configs"]["production"]["env_vars"] == {n: None for n in V.NAMES}
k = V.keypair() if __import__("importlib.util").util.find_spec("cryptography") else None
assert k is None or (len(k["VAPID_PRIVATE_KEY"]) == 43 and len(k["VAPID_PUBLIC_KEY"]) == 87), k
print("vapid_secrets ok")

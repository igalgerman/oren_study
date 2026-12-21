#!/usr/bin/env python3
"""#1586 owner script: set the two Web Push keys (VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY) as Cloudflare Pages secrets of the console (#879).
Needs CLOUDFLARE_API_TOKEN (Pages:Edit): from the environment first, else from CLOUDFLARE_API_TOKEN= in <repo>/.env (HOWTO "put the Cloudflare token in .env").
Keys are generated here and never printed. Needs the python package `cryptography` (pip install cryptography).
  python3 tools/vapid_secrets.py --check   read only: which of the two secrets exist (names only)
  python3 tools/vapid_secrets.py --set     back up the secret NAMES to ~/.oren/vapid_backup.json (values cannot be read back), then set both;
                                           changes nothing if the project is unreadable or either secret already exists (never overwrites)
  python3 tools/vapid_secrets.py --undo    delete the two secrets (the console then shows no notification button)
The agents never run this."""
import argparse, base64, json, os, re, sys, time, urllib.request
from pathlib import Path

NAMES = ("VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY")
ACC = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "4c3b50ff49c164a76d735099e5d0e932")
PROJECT = "oren-game"
BACKUP = Path(os.environ.get("OREN_HOME", Path.home() / ".oren")) / "vapid_backup.json"
ENV = Path(os.environ.get("OREN_ENV") or Path(__file__).resolve().parents[1] / ".env")

def token():
    """CLOUDFLARE_API_TOKEN from the environment, else from the repo-root .env (same pattern as playlog.py read_token), else ''."""
    k = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if k: return k
    try: lines = ENV.read_text(encoding="utf-8").splitlines()
    except OSError: return ""
    for line in lines:
        m = re.match(r"\s*(?:export\s+)?CLOUDFLARE_API_TOKEN\s*=\s*(.*)$", line)
        if m: return m[1].strip().strip("\"'")
    return ""

def cf(method, body=None):
    """-> parsed JSON of /pages/projects/<project> or None on any error."""
    tok = token()
    if not tok: return None
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{ACC}/pages/projects/{PROJECT}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read().decode())
    except Exception: return None

def existing(d):
    """names of the production env vars of a project answer, or None when it cannot be read."""
    try: return set(d["result"]["deployment_configs"]["production"].get("env_vars") or {})
    except Exception: return None

def keypair():
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1()); n = k.public_key().public_numbers()
    b = lambda i, l: base64.urlsafe_b64encode(i.to_bytes(l, "big")).rstrip(b"=").decode()
    pub = base64.urlsafe_b64encode(b"\x04" + n.x.to_bytes(32, "big") + n.y.to_bytes(32, "big")).rstrip(b"=").decode()
    return {"VAPID_PUBLIC_KEY": pub, "VAPID_PRIVATE_KEY": b(k.private_numbers().private_value, 32)}

def patch(env):
    r = cf("PATCH", {"deployment_configs": {"production": {"env_vars": env}}})
    return isinstance(r, dict) and r.get("success") is True

def main(argv=None, call=None, gen=None, backup=None):
    global cf
    if call: cf = lambda m, b=None: call(m, b)
    ap = argparse.ArgumentParser(prog="vapid_secrets.py")
    ap.add_argument("--check", action="store_true"); ap.add_argument("--set", action="store_true"); ap.add_argument("--undo", action="store_true")
    a = ap.parse_args(argv); bk = Path(backup) if backup else BACKUP
    have = existing(cf("GET"))
    if have is None: print("vapid_secrets: cannot read the Pages project (token missing or no access); nothing changed"); return 1
    state = ", ".join(f"{n}: {'set' if n in have else 'missing'}" for n in NAMES)
    if a.undo:
        if not patch({n: None for n in NAMES}): print("vapid_secrets: undo failed; nothing else changed"); return 1
        print("vapid_secrets: both secrets deleted (undo done)"); return 0
    if not a.set: print("vapid_secrets: " + state + "; run with --set to create the missing pair"); return 0
    if any(n in have for n in NAMES): print("vapid_secrets: " + state + "; one already exists, nothing changed (use --undo first to replace)"); return 1
    try: k = (gen or keypair)()          # keys first: a missing package must not leave a backup behind or touch Cloudflare
    except ImportError: print("vapid_secrets: the python package 'cryptography' is missing (pip install cryptography); nothing changed"); return 1
    bk.parent.mkdir(parents=True, exist_ok=True)
    bk.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "secret_names_before": sorted(have)}), encoding="utf-8")
    if not patch({n: {"type": "secret_text", "value": k[n]} for n in NAMES}):
        bk.unlink(missing_ok=True)       # nothing was set, so no backup stays behind
        print("vapid_secrets: set failed; nothing changed"); return 1
    print(f"vapid_secrets: both secrets set (values not shown); backup of names: {bk}; undo: python3 tools/vapid_secrets.py --undo"); return 0

if __name__ == "__main__":
    sys.exit(main())

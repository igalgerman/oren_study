#!/usr/bin/env python3
"""Owner script (#796): store the Cloudflare API token for the GAME repo as the repo secret CLOUDFLARE_API_TOKEN. Agents never run it.
The token is typed into a hidden prompt and goes to gh through stdin only (never an argument, a log, a file or chat).
It does NOT set DEPLOY_ENABLED: that is the flip, done later by the executor after the preview proof.
  --check  = dry run: changes NOTHING, prints the dashboard steps and what it would do.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/796_cf_token.py [--check]"""
import argparse, getpass, json, os, subprocess, sys, time
SECRET = "CLOUDFLARE_API_TOKEN"
STEPS = """Dashboard steps (about 5 min):
 1. dash.cloudflare.com > My Profile > API Tokens > Create Token > Create Custom Token. Name: game deploy.
 2. Permissions: the same as the old token of the old repo (plan section 3, issue 796): Account / Cloudflare Pages / Edit,
    Account / D1 / Edit, Account / Account Settings / Read (and any other the old token has).
 3. Account Resources: Include > your account. Create Token, copy the value once.
 4. Paste it here when asked (nothing is shown while you paste)."""

def gh(*a, inp=None):
    r = subprocess.run(["gh", *a], input=inp, capture_output=True, text=True, encoding="utf-8"); return r.returncode, r.stdout

def main(check=False):
    """-> 0 done / already done, 1 nothing changed, 2 stopped half-way."""
    sys.path.insert(0, os.path.join("tools", "runner"))   # the repo name lives only in config.toml (game_repo); run from the repo root
    try: import repos
    except ImportError: print("Not in the repo root (tools/runner/repos.py missing). Nothing changed."); return 1
    REPO = repos.GAME
    if not REPO: print("No game_repo in config.toml. Nothing changed."); return 1
    rc, out = gh("api", f"repos/{REPO}/actions/secrets", "--jq", "[.secrets[].name]")
    if rc: print("Cannot read the secrets of %s (gh login or access). Nothing changed." % REPO); return 1
    had = SECRET in json.loads(out or "[]")
    print(STEPS)
    if check:
        print("CHECK: secret %s %s in %s; would store the pasted token. Nothing changed." % (SECRET, "exists (would be replaced)" if had else "is missing", REPO)); return 0
    print("Backup note (a secret value cannot be read back): the secret %s before this run, %s." % ("existed" if had else "did not exist", time.strftime("%Y-%m-%d %H:%M")))
    tok = getpass.getpass("Paste the token (hidden), Enter: ").strip()
    if len(tok) < 20 or " " in tok: print("That does not look like a token. Nothing changed."); return 1
    rc, _ = gh("secret", "set", SECRET, "--repo", REPO, inp=tok); tok = ""
    if rc: print("gh could not set the secret. Nothing changed."); return 1
    print("Done: %s is set in %s. DEPLOY_ENABLED stays off (the flip is later). Undo: gh secret delete %s --repo %s%s"
          % (SECRET, REPO, SECRET, REPO, " (the old value is lost: make a new token)" if had else ""))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))

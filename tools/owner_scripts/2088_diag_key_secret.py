#!/usr/bin/env python3
"""Owner script (#2088): store the parent key DIAG_KEY (the same value as the Cloudflare Pages secret DIAG_KEY) as a secret of the GAME repo, so the deploy voice check can bump the audio version. Agents never run it.
The key is typed into a hidden prompt and goes to gh through stdin only (never an argument, a log, a file or chat).
  --check  = dry run: changes NOTHING, prints the dashboard steps and what it would do.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/2088_diag_key_secret.py [--check]"""
import argparse, getpass, json, os, subprocess, sys, time
SECRET = "DIAG_KEY"
STEPS = """Where to find it: the DIAG_KEY value you set as a Pages secret (Cloudflare dashboard > Pages > oren-game > Settings > Variables; the value is not shown there, use your copy).
Paste it here when asked (nothing is shown while you paste)."""

def gh(*a, inp=None):
    """gh through the runner's R.run (privacy scrub, #783), as the owner login (not the App): the secret needs the owner's rights."""
    sys.path.insert(0, os.path.join("tools", "runner"))
    import runner as R, ghauth
    return R.run(["gh", *a], env={ghauth.OWNER: "1"}, input=inp)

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
        print("CHECK: secret %s %s in %s; would store the pasted key. Nothing changed." % (SECRET, "exists (would be replaced)" if had else "is missing", REPO)); return 0
    print("Backup note (a secret value cannot be read back): the secret %s before this run, %s." % ("existed" if had else "did not exist", time.strftime("%Y-%m-%d %H:%M")))
    tok = getpass.getpass("Paste the DIAG_KEY (hidden), Enter: ").strip()
    if len(tok) < 8 or " " in tok: print("That does not look like the key. Nothing changed."); return 1
    rc, _ = gh("secret", "set", SECRET, "--repo", REPO, inp=tok); tok = ""
    if rc: print("gh could not set the secret. Nothing changed."); return 1
    print("Done: %s is set in %s. Undo: gh secret delete %s --repo %s%s"
          % (SECRET, REPO, SECRET, REPO, " (the old value is lost)" if had else ""))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))

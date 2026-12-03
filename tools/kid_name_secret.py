#!/usr/bin/env python3
"""#791 set the GitHub Actions secret KID_NAME from the private names file, so nobody types the name and nothing prints it.
The forms (byte-exact, the first of each kind in file order): Latin -> "en", Hebrew without nikud -> "he", Hebrew with nikud
-> "he_nikud"; the secret is their JSON (the game's kidname.py reads it). The names file is the privacy scrub's one
(`private_names.txt` in OREN_HOME, default ~/.oren; env PRIVATE_NAMES_FILE), outside the repo.
Usage: python tools/kid_name_secret.py --check            what would be set (keys only, never a form)
       python tools/kid_name_secret.py --set [--game]      gh secret set KID_NAME (value from stdin) on the repo that deploys now
                                                            (INFRA until the cutover #796); --game: the GAME repo (at the cutover)"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "runner"))
import repos, scrub

HEB, NIKUD = re.compile(r"[א-ת]"), re.compile(r"[֑-ׇ]")

def forms(names):
    """-> {"he", "he_nikud", "en"} from the names list, or raise ValueError naming the missing kind (never a form)."""
    out = {}
    for n in names:
        k = ("he_nikud" if NIKUD.search(n) else "he") if HEB.search(n) else "en"
        out.setdefault(k, n)
    miss = [k for k in ("he", "he_nikud", "en") if k not in out]
    if miss: raise ValueError("the names file lacks: " + ", ".join(miss) + " (one line each: Latin, Hebrew, Hebrew with nikud)")
    if NIKUD.sub("", out["he_nikud"]) != out["he"]: raise ValueError("the Hebrew with nikud is not the same name as the Hebrew line")
    return out

def secret_set(value, repo, run=subprocess.run):
    """gh secret set KID_NAME --repo R, the value on stdin (never on the command line, never printed). -> (ok, line)."""
    r = run(["gh", "secret", "set", "KID_NAME", "--repo", repo], input=value, capture_output=True, text=True, encoding="utf-8", creationflags=(0x08000000 if os.name == "nt" else 0))
    return (r.returncode == 0, f"KID_NAME set on {repo}" if r.returncode == 0 else f"gh secret set failed on {repo} (rc {r.returncode})")

def main(argv=None, run=subprocess.run, names=None):
    ap = argparse.ArgumentParser(prog="kid_name_secret.py")
    ap.add_argument("--set", action="store_true"); ap.add_argument("--check", action="store_true")
    ap.add_argument("--repo", default=repos.INFRA); ap.add_argument("--game", action="store_true")
    a = ap.parse_args(argv)
    if a.game: a.repo = repos.GAME or repos.INFRA
    try: f = forms(scrub.names() if names is None else names)
    except ValueError as e: print("kid_name_secret: " + str(e) + f" ({scrub.names_file()})"); return 1
    if not a.set:
        print("kid_name_secret: ready, keys " + ", ".join(sorted(f)) + f"; run with --set to set KID_NAME on {a.repo}"); return 0
    ok, line = secret_set(json.dumps(f, ensure_ascii=False), a.repo, run)
    print("kid_name_secret: " + line + (" (keys " + ", ".join(sorted(f)) + ")" if ok else ""))
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())

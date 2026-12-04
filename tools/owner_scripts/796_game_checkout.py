#!/usr/bin/env python3
"""Owner script (#796, #854): turn the game mirror on: set game_checkout in tools/runner/config.toml. Agents never run it.
  --check  = dry run: changes NOTHING and prints what it would do.
  any other flag stops with exit code 2 BEFORE any change. Run from the repo root: python3 tools/owner_scripts/796_game_checkout.py [--check]"""
import argparse, os, shutil, subprocess, sys, time

CFG = os.path.join("tools", "runner", "config.toml")
OLD = '# game_checkout = "C:/work/Oren_study/game"'
NEW = 'game_checkout = "C:/work/Oren_study/game"'
GAME = "C:/work/Oren_study/game"

def main(check=False):
    """-> 0 done / already done, 1 nothing changed, 2 stopped half-way."""
    if not os.path.isfile(CFG): print("Not in the repo root (no %s). Nothing changed." % CFG); return 1
    text = open(CFG, encoding="utf-8").read()
    if NEW in text.replace(OLD, ""): print("Already on: game_checkout is set. Nothing changed."); return 0
    if text.count(OLD) != 1: print("Expected the commented game_checkout line once, found %d. Nothing changed." % text.count(OLD)); return 1
    if not os.path.isdir(os.path.join(GAME, ".git")): print("No game checkout at %s yet (the executor makes it at the first push). Nothing changed." % GAME); return 1
    if subprocess.run(["git", "-C", GAME, "rev-parse", "--verify", "HEAD"], capture_output=True).returncode != 0:
        print("The game checkout has no commit yet (first push not done). Nothing changed."); return 1
    if check: print("CHECK: would back up %s and uncomment game_checkout = %s. Nothing changed." % (CFG, GAME)); return 0
    bak = CFG + ".bak-796-" + time.strftime("%Y%m%d-%H%M%S"); shutil.copy2(CFG, bak); print("Backup:", bak)
    open(CFG, "w", encoding="utf-8", newline="").write(text.replace(OLD, NEW))
    print("Done: the mirror starts at the next watchdog tick. Undo: copy %s back over %s." % (bak, CFG)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))

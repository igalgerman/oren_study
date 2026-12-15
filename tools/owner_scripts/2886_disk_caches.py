#!/usr/bin/env python3
"""Owner script (#2886): free disk space by deleting download caches of this user. Agents never run it.
Deletes only: the two npm cache folders, the Playwright browser downloads and the Hugging Face model cache. Tools download them again when needed.
No backup (the disk is the problem and every file can be downloaded again). A target that is a link, or holds a link leading outside it,
stops the script before anything is deleted. A file in use is left in place and reported. Browser profiles and logins are not touched.
  --check  = dry run: changes NOTHING, lists what would be deleted.
  any other flag stops with an error and exit code 2 BEFORE any change.
Run from the repo root: python3 tools/owner_scripts/2886_disk_caches.py [--check]"""
import argparse, os, shutil, stat, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

BROWSERS = ("chromium-*", "chromium_headless_shell-*", "firefox-*", "webkit-*", "ffmpeg-*", "winldd-*")

def targets(home, local):
    """The folders to delete that exist now."""
    found = [local / "npm-cache", home / "npm-cache", home / ".cache" / "huggingface" / "hub", home / ".cache" / "huggingface" / "xet"]
    for pattern in BROWSERS: found += sorted((local / "ms-playwright").glob(pattern))
    return [p for p in found if os.path.lexists(p)]

def is_link(path):
    """Symlink or Windows junction."""
    st = os.lstat(path)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)

def unsafe(folder):
    """-> why this folder must not be deleted, or '' when it is fine."""
    if is_link(folder) or not folder.is_dir(): return f"{folder} is a link or not a folder"
    top = os.path.normcase(os.path.realpath(folder)) + os.sep
    stack = [str(folder)]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for e in entries:
                if is_link(e.path):
                    if not os.path.normcase(os.path.realpath(e.path)).startswith(top): return f"{e.path} is a link leading outside the cache"
                elif e.is_dir(follow_symlinks=False): stack.append(e.path)
    return ""

def free_gb(path): return shutil.disk_usage(path).free / 1024 ** 3

def main(check=False, home=None, local=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 some files could not be deleted."""
    home = Path(home or Path.home())
    local = Path(local or os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    found = targets(home, local)
    if not found:
        print("Nothing to delete: the caches are already gone."); return 0
    try: reasons = [r for r in map(unsafe, found) if r]
    except OSError as e: reasons = [f"cannot read a cache folder: {e}"]
    if reasons:
        print("\n".join(reasons) + "\nNothing changed."); return 1
    for p in found: print(("CHECK: would delete " if check else "Deleting ") + str(p))
    if check:
        print("Nothing changed."); return 0
    before = free_gb(home)
    left = []
    for p in found:
        shutil.rmtree(p, onerror=lambda _func, path, _info: left.append(path))
    print(f"Free space: {before:.1f} GB -> {free_gb(home):.1f} GB.")
    print("Undo: none needed, tools download these files again when they need them (test browsers: npx playwright install).")
    if left:
        print(f"{len(left)} items could not be deleted (probably in use), for example {left[0]}")
        print("Close the program that uses them and run again: " + _py.cmd("tools/owner_scripts/2886_disk_caches.py"))
        return 2
    print("Done.")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, list what would be deleted")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))

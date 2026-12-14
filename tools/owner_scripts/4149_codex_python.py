#!/usr/bin/env python3
"""Owner script (#4149; #1486, #1673). Gives the separate Codex Windows user its own Python, so a Codex run can run the repo's tests.
Puts the official embeddable Python (python.org, version pinned below) into <Codex work folder>\\python and sets "python" in the private codex.json.
The folder is inside the work folder the Codex user already reads and writes: it gets no access it does not have today.
Rules: nothing is trusted from the download alone: python.exe in it must carry a VALID Windows signature of the Python Software Foundation (checked before
anything is copied); an old python folder is moved aside to python.bak-<time> (backup), codex.json is backed up too (paths printed); changes nothing if
something is unexpected; safe to re-run (a Python that already runs the tiny test = "already done", nothing touched).
Needs admin only if the owner cannot write the work folder: then it prints the same command to run in an admin terminal.
Undo: delete the python folder (or move python.bak-* back) and remove the "python" line from codex.json; then `codex_launch.py check` fails and says so.
  --check   = dry run: changes NOTHING and prints what it would do.   any other flag stops with exit 2 BEFORE any change."""
import argparse, json, os, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

VERSION = "3.12.8"
URL = f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip"
SIGNER = "Python Software Foundation"

def settings_path():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner")); import scrub      # the private home folder, as the launcher reads it
    return Path(os.environ.get("CODEX_SETTINGS") or scrub.HOME / "codex.json")

def signed_by_psf(exe):
    """True when Windows says the file's signature is Valid and the signer is the Python Software Foundation."""
    ps = f"$s=Get-AuthenticodeSignature -LiteralPath '{exe}'; if($s.Status -eq 'Valid'){{$s.SignerCertificate.Subject}}"
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8")
    return p.returncode == 0 and SIGNER in p.stdout

def runs(exe):
    try: p = subprocess.run([str(exe), "-c", "print(6*7)"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    except (OSError, subprocess.SubprocessError): return False
    return p.returncode == 0 and p.stdout.strip() == "42"

def main(check=False, cfg_path=None, fetch=None, verify=signed_by_psf, works=runs):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    cfg_path = Path(cfg_path or settings_path())
    try: cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): print(f"The Codex settings ({cfg_path}) are missing or unreadable: run the Codex user setup first. Nothing changed."); return 1
    work = Path(str(cfg.get("work") or ""))
    if not work.is_absolute() or not work.is_dir(): print("The Codex work folder in the settings is missing. Nothing changed."); return 1
    exe = work / "python" / "python.exe"
    if cfg.get("python") == str(exe) and works(exe): print(f"Already done: {exe} runs. Nothing changed."); return 0
    if check:
        print(f"CHECK: would download {URL}, require a valid {SIGNER} signature on its python.exe, put it in {exe.parent} (an old folder moved aside), "
              f'set "python" in {cfg_path} (backed up). Nothing changed.'); return 0
    stamp = time.strftime("%Y%m%d-%H%M%S")
    tmp = Path(tempfile.mkdtemp(prefix="codexpy-"))
    try:
        data = (fetch or (lambda u: urllib.request.urlopen(u, timeout=120).read()))(URL)
        (tmp / "py.zip").write_bytes(data)
        with zipfile.ZipFile(tmp / "py.zip") as z: z.extractall(tmp / "py")
        if not (tmp / "py" / "python.exe").is_file() or not verify(tmp / "py" / "python.exe"):
            print(f"The download has no valid {SIGNER} signature: not used. Nothing changed."); return 1
        if not works(tmp / "py" / "python.exe"): print("The downloaded Python cannot run a tiny test here. Nothing changed."); return 1
        backup = None
        if exe.parent.exists(): backup = exe.parent.with_name(f"python.bak-{stamp}"); exe.parent.rename(backup)
        try: shutil.copytree(tmp / "py", exe.parent)
        except OSError as e:
            if backup: shutil.rmtree(exe.parent, ignore_errors=True); backup.rename(exe.parent)
            print(f"Could not write {exe.parent} ({e}). If it is a permission, run the same command in an admin terminal. Nothing changed."); return 1
        cfg_bak = cfg_path.with_name(f"{cfg_path.name}.bak-{stamp}"); shutil.copy2(cfg_path, cfg_bak)
        cfg["python"] = str(exe)
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        if not works(exe):
            shutil.copy2(cfg_bak, cfg_path); print(f"The installed Python does not run; settings restored from {cfg_bak}. Remove {exe.parent}."); return 2
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"Done: {exe}" + (f" (old folder kept at {backup})" if backup else "") + f". Settings backup: {cfg_bak}.")
    print("Undo: delete the python folder and the \"python\" line of codex.json. Verify: " + _py.cmd("tools/runner/codex_launch.py check"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)
    except ModuleNotFoundError: pass
    sys.exit(main(check=parse(sys.argv[1:]).check))

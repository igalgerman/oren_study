#!/usr/bin/env python3
"""Owner script (#4149; #1486, #1673). Gives the separate Codex Windows user its own Python, so a Codex run can run the repo's tests.
Puts the official embeddable Python (python.org, version pinned below) into <Codex work folder>\\python and sets "python" in the private codex.json.
The folder is inside the work folder the Codex user already reads and writes: it gets no access it does not have today.
Rules: nothing is trusted from the download alone: every .exe/.dll/.pyd in it must carry a VALID Windows signature (python* ones the Python Software Foundation's),
checked before anything is copied; nothing of it, and nothing in the Codex-writable folder, is ever run as the owner (the proof it runs is
`codex_launch.py check`, as the Codex user). The python.org page publishes no SHA-256 to pin (MD5 and signatures only). python*._pth is removed (isolated mode)
and python3.exe added; an old python folder is moved aside to python.bak-<time> (backup), codex.json is backed up too (paths printed); changes nothing if
something is unexpected, and puts everything back on a failure; safe to re-run (every file signed = "already done", nothing touched).
Needs admin only if the owner cannot write the work folder: then it prints the command to run in an admin terminal.
Undo: delete the python folder (or move python.bak-* back) and remove the "python" line from codex.json; then `codex_launch.py check` fails and says so.
  --check   = dry run: changes NOTHING and prints what it would do.   any other flag stops with exit 2 BEFORE any change."""
import argparse, json, os, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

VERSION = "3.12.8"
URL = f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip"
SIGNER = "Python Software Foundation"
ALIAS = "python3.exe"      # a copy of python.exe under the name the repo's commands call (a file name, not a printed command)

def settings_path():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner")); import scrub      # the private home folder, as the launcher reads it
    return Path(os.environ.get("CODEX_SETTINGS") or scrub.HOME / "codex.json")

def judge(rows):
    """rows = [(name, status, signer)] of every .exe/.dll/.pyd. -> the list of failing files as 'name: status, signer' (empty = all good).
    A file fails when its status is not Valid, or when it is a python*/.pyd file not signed by the Python Software Foundation (other files: any valid signer)."""
    bad = []
    for name, status, signer in rows:
        base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
        psf = base.startswith("python") or base.endswith(".pyd")
        if status != "Valid" or (psf and SIGNER.lower() not in (signer or "").lower()):
            bad.append(f"{name}: status {status or '?'}, signer {signer or 'none'}")
    return bad

def verify_all(folder):
    """True when EVERY .exe/.dll/.pyd in the folder has a Valid Windows signature, and python*.exe/python*.dll/.pyd are the Python Software Foundation's.
    It only reads the files: nothing of the download (or of the Codex-writable folder) is ever run as the owner. The failing files are left in verify_all.bad."""
    verify_all.bad = []; verify_all.error = ""
    lit = str(folder).replace("'", "''")      # a ' in the path, escaped for the PowerShell '...' literal
    ps = (f"$r='{lit}'; Get-ChildItem -LiteralPath $r -Recurse -File | Where-Object {{ $_.Extension -in '.exe','.dll','.pyd' }} | ForEach-Object "
          f"{{ $s=Get-AuthenticodeSignature -LiteralPath $_.FullName; $c=''; if($s.SignerCertificate){{ $c=$s.SignerCertificate.Subject }}; "
          f"'FILE|' + $_.FullName.Substring($r.Length).TrimStart([char]92) + '|' + $s.Status + '|' + $c }}")
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}      # started from PowerShell 7, Windows PowerShell 5.1 cannot load Microsoft.PowerShell.Security with the inherited PSModulePath
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", env=env)
    rows = [tuple((l.split("|", 3) + ["", ""])[1:4]) for l in p.stdout.splitlines() if l.startswith("FILE|")]
    if p.returncode != 0 or (rows and any(not r[1] for r in rows)):      # the signature command itself failed (an empty status): not "the files are bad"
        verify_all.error = f"the signature check could not run (exit {p.returncode}): {(p.stderr or '').strip()[:300] or 'empty signature status'}"; return False
    if not rows: verify_all.bad = ["no .exe/.dll/.pyd files found"]; return False
    verify_all.bad = judge(rows)
    return not verify_all.bad

def main(check=False, cfg_path=None, fetch=None, verify=verify_all):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    cfg_path = Path(cfg_path or settings_path())
    try: cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): print(f"The Codex settings ({cfg_path}) are missing or unreadable: run the Codex user setup first. Nothing changed."); return 1
    work = Path(str(cfg.get("work") or ""))
    if not work.is_absolute() or not work.is_dir(): print("The Codex work folder in the settings is missing. Nothing changed."); return 1
    exe = work / "python" / "python.exe"
    admin = "If it is a permission problem, run the same command in an admin terminal: " + _py.cmd("tools/owner_scripts/4149_codex_python.py")
    if cfg.get("python") == str(exe) and exe.is_file() and verify(exe.parent):      # signatures only: the Codex user can write this folder
        print(f"Already done: every file in {exe.parent} is signed. Nothing changed. To prove it runs: " + _py.cmd("tools/runner/codex_launch.py check")); return 0
    if check:
        print(f"CHECK: would download {URL}, require a valid signature on every .exe/.dll/.pyd (python* by {SIGNER}), delete python*._pth (isolated mode), add {ALIAS}, "
              f'put it in {exe.parent} (an old folder moved aside), set "python" in {cfg_path} (backed up). Nothing changed.'); return 0
    stamp = time.strftime("%Y%m%d-%H%M%S")
    tmp = Path(tempfile.mkdtemp(prefix="codexpy-"))
    backup = cfg_bak = None
    try:
        try:
            (tmp / "py.zip").write_bytes((fetch or (lambda u: urllib.request.urlopen(u, timeout=120).read()))(URL))
            with zipfile.ZipFile(tmp / "py.zip") as z: z.extractall(tmp / "py")
        except (OSError, zipfile.BadZipFile) as e: print(f"The download failed ({e}). Nothing changed."); return 1
        src = tmp / "py"
        if not (src / "python.exe").is_file() or not verify(src):
            bad = getattr(verify_all, "bad", None) if verify is verify_all else None
            err = getattr(verify_all, "error", "") if verify is verify_all else ""
            if err: print(f"Could not verify the download: {err}. Nothing changed."); return 1
            print(f"Not every file of the download has a valid signature ({SIGNER} for python*): not used. Nothing changed."
                  + ("".join("\n  FAILED " + b for b in bad) if bad else "")); return 1
        for pth in src.glob("python*._pth"): pth.unlink()      # the embeddable default is isolated mode (no script folder, no PYTHONPATH): repo tests break
        shutil.copy2(src / "python.exe", src / ALIAS)
        had_old = exe.parent.exists()
        try:
            if had_old:      # backup / cfg_bak are set only after their step worked: the undo never acts on a step that did not happen
                b = exe.parent.with_name(f"python.bak-{stamp}")
                while b.exists(): b = b.with_name(b.name + "x")
                exe.parent.rename(b); backup = b
            shutil.copytree(src, exe.parent)
            c = cfg_path.with_name(f"{cfg_path.name}.bak-{stamp}"); shutil.copy2(cfg_path, c); cfg_bak = c
            cfg["python"] = str(exe)
            cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        except OSError as e:
            try:
                if backup or not had_old: shutil.rmtree(exe.parent, ignore_errors=True)      # only a folder this run made; never the old one
                if backup: backup.rename(exe.parent)
                if cfg_bak: shutil.copy2(cfg_bak, cfg_path)
            except OSError as e2: print(f"Stopped half-way ({e}; undo failed: {e2}). Move {backup} back to {exe.parent} and copy {cfg_bak} over {cfg_path}."); return 2
            print(f"Could not write ({e}). Everything put back. Nothing changed. {admin}"); return 1
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"Done: {exe}" + (f" (old folder kept at {backup})" if backup else "") + f". Settings backup: {cfg_bak}.")
    print(f"Undo: delete {exe.parent} (move {backup or 'python.bak-*'} back if there is one) and copy {cfg_bak} over {cfg_path}. "
          "Prove it runs as the Codex user: " + _py.cmd("tools/runner/codex_launch.py check"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)
    except ModuleNotFoundError: pass
    sys.exit(main(check=parse(sys.argv[1:]).check))

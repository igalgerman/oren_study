#!/usr/bin/env python3
"""Owner script (#3385, part of #3319): turn on "Use my sign-in info to automatically finish setting up after an update" (Windows ARSO), so the PC signs in again after an update restart. Agents never run it.
Registry values (Microsoft, "Winlogon automatic restart sign-on (ARSO)": https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/component-updates/winlogon-automatic-restart-sign-on--arso-):
  per user  HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon\\UserARSO\\<SID>  OptOut (DWORD): 0 = on, 1 = off
  policy    HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System  DisableAutomaticRestartSignOn (DWORD): 1 = disabled by policy (this script never touches it)
No password is stored. --check = dry run (changes nothing). --undo = restore the saved old value for the saved account and key (absent = removed again; a missing or odd backup = refuses). Changes nothing unless the elevated account is the signed-in user. Needs administrator rights.
Run from the repo root: python3 tools/owner_scripts/3319_signin_after_update.py [--check|--undo]"""
import argparse, csv, json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431
NAME = "OptOut"
POLICY_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"; POLICY_NAME = "DisableAutomaticRestartSignOn"
SETTINGS = ["1. פותחים הגדרות ← חשבונות ← אפשרויות כניסה (Settings > Accounts > Sign-in options)",
            "2. מדליקים: ״השתמש בפרטי הכניסה שלי כדי לסיים אוטומטית את ההגדרה אחרי עדכון״",
            "3. מריצים שוב את הסקריפט עם ‎--check — צריך להראות on"]
def user_key(sid): return r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\UserARSO" + "\\" + sid

class Registry:
    """The real HKLM registry (Windows only); tests pass a fake with the same get/put/drop."""
    def __init__(s):
        import winreg; s.w = winreg
    def get(s, key, name):
        try:
            with s.w.OpenKey(s.w.HKEY_LOCAL_MACHINE, key) as k: return s.w.QueryValueEx(k, name)[0]
        except OSError: return None
    def put(s, key, name, v):
        with s.w.CreateKeyEx(s.w.HKEY_LOCAL_MACHINE, key, 0, s.w.KEY_SET_VALUE) as k: s.w.SetValueEx(k, name, 0, s.w.REG_DWORD, v)
    def drop(s, key, name):
        try:
            with s.w.OpenKey(s.w.HKEY_LOCAL_MACHINE, key, 0, s.w.KEY_SET_VALUE) as k: s.w.DeleteValue(k, name)
        except OSError: pass

def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout.strip()
def elevated_user():
    """-> (DOMAIN\\name, SID) of the process running this script (the elevated one)."""
    f = next(csv.reader([_run(["whoami", "/user", "/fo", "csv", "/nh"]).splitlines()[0]]))
    return f[0], f[1]
def interactive_user():
    """-> (DOMAIN\\name, SID) of the user signed in at the screen (Win32_ComputerSystem.UserName), or None if nobody / unknown."""
    ps = ("$n=(Get-CimInstance Win32_ComputerSystem).UserName; if($n){$n; (New-Object System.Security.Principal.NTAccount($n)).Translate([System.Security.Principal.SecurityIdentifier]).Value}")
    lines = _run(["powershell", "-NoProfile", "-Command", ps]).splitlines()
    return (lines[0].strip(), lines[1].strip()) if len(lines) >= 2 and lines[0].strip() else None
def is_admin():
    try:
        import ctypes; return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False
def settings_path():
    print("Nothing changed. Turn it on by hand:"); [print(x) for x in SETTINGS]; return 1
def who(lookup, what):
    try: return lookup()
    except Exception as e: print(f"Cannot read the {what} ({e})."); return None
def read_backup(bfile):
    """-> the saved dict, or None (a reason is printed) if it is missing, unreadable or does not fit."""
    if not bfile.is_file(): print("No saved backup. Nothing changed."); return None
    try: b = json.loads(bfile.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e: print(f"The backup cannot be read ({e}). Nothing changed."); return None
    ok = (isinstance(b, dict) and isinstance(b.get("sid"), str) and b["sid"].startswith("S-") and b.get("name") == NAME
          and b.get("key") == user_key(b["sid"]) and (b.get("old") is None or (type(b.get("old")) is int and b["old"] in (0, 1))))
    if not ok: print("The backup does not fit this script (account, key or value wrong). Nothing changed."); return None
    return b

def main(check=False, undo=False, reg="real", elevated=None, interactive="lookup", admin=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way.
    elevated / interactive = (name, sid) pairs; interactive None = nobody signed in. Default: read from Windows."""
    if reg == "real":
        try: reg = Registry()
        except ImportError: reg = None
    if reg is None: return settings_path()
    bdir = Path(backup_dir) if backup_dir else Path.home() / "owner_script_backups"; bfile = bdir / "3319_signin_after_update.json"
    cmd = _py.cmd("tools/owner_scripts/3319_signin_after_update.py")
    if undo and not check:
        if not (admin if admin is not None else is_admin()):
            print("Needs administrator rights: open the terminal as administrator and run it again. Nothing changed."); return 1
        b = read_backup(bfile)
        if b is None: return 1
        key = b["key"]
        reg.drop(key, NAME) if b["old"] is None else reg.put(key, NAME, b["old"])
        print(f"Restored the old value ({'absent, removed' if b['old'] is None else b['old']}) for the saved account {b.get('user', '?')} ({b['sid']})."); return 0
    elevated = elevated or who(elevated_user, "elevated user")
    if interactive == "lookup": interactive = who(interactive_user, "signed-in user")
    if not elevated: print("Cannot tell which account runs this script. Nothing changed."); return 1
    print(f"Elevated account: {elevated[0]} ({elevated[1]})")
    if not interactive: print("Cannot tell which user is signed in at the screen. Nothing changed."); return 1
    print(f"Signed-in account: {interactive[0]} ({interactive[1]})")
    if interactive[1] != elevated[1]:
        print("The elevated account is not the signed-in user: run it from the signed-in user's own terminal (as administrator). Nothing changed."); return 1
    sid = interactive[1]; key = user_key(sid); val = reg.get(key, NAME); pol = reg.get(POLICY_KEY, POLICY_NAME)
    if pol == 1:
        print(f"Blocked by policy: {POLICY_NAME}=1 (set by your admin or GPO; this script does not touch it). Nothing changed."); return 0 if check else 1
    state = "unset" if val is None else ("on" if val == 0 else "off")
    print(f"Sign-in after update for {interactive[0]} ({sid}): {state}")
    if check:
        if state == "on": print("Already on. Nothing changed.")
        else: print(f"Would save the old value, then set {NAME}=0. Nothing changed.")
        return 0
    if not (admin if admin is not None else is_admin()):
        print("Needs administrator rights: open the terminal as administrator and run it again. Nothing changed."); return 1
    if state == "on": print("Already on. Nothing changed."); return 0
    bdir.mkdir(parents=True, exist_ok=True); bfile.write_text(json.dumps({"key": key, "name": NAME, "old": val, "sid": sid, "user": interactive[0]}), encoding="utf-8")
    print(f"Backup saved: {bfile}")
    reg.put(key, NAME, 0)
    print(f"Done: {NAME}=0 (sign in again after an update restart; the screen stays locked). Undo: {cmd} --undo")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print the state")
    g.add_argument("--undo", action="store_true", help="restore the saved old value")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

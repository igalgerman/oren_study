#!/usr/bin/env python3
"""Owner script (#3385, part of #3319): turn on "Use my sign-in info to automatically finish setting up after an update" (Windows ARSO), so the PC signs in again after an update restart. Agents never run it.
Registry values (Microsoft, "Winlogon automatic restart sign-on (ARSO)": https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/component-updates/winlogon-automatic-restart-sign-on--arso-):
  per user  HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon\\UserARSO\\<SID>  OptOut (DWORD): 0 = on, 1 = off
  policy    HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System  DisableAutomaticRestartSignOn (DWORD): 1 = disabled by policy (this script never touches it)
No password is stored. --check = dry run (changes nothing). --undo = restore the saved old value (absent = removed again). Needs administrator rights.
Run from the repo root: python3 tools/owner_scripts/3319_signin_after_update.py [--check|--undo]"""
import argparse, json, subprocess, sys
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

def current_sid():
    out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    return out.strip().split(",")[-1].strip('"')
def is_admin():
    try:
        import ctypes; return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False
def settings_path():
    print("Nothing changed. Turn it on by hand:"); [print(x) for x in SETTINGS]; return 1

def main(check=False, undo=False, reg="real", sid=None, admin=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way."""
    if reg == "real":
        try: reg = Registry()
        except ImportError: reg = None
    if reg is None: return settings_path()
    try:
        sid = sid or current_sid()
    except Exception as e:
        print(f"Cannot read the user id ({e})."); return settings_path()
    key = user_key(sid); val = reg.get(key, NAME); pol = reg.get(POLICY_KEY, POLICY_NAME)
    state = "unset" if val is None else ("on" if val == 0 else "off")
    block = pol == 1
    bdir = Path(backup_dir) if backup_dir else Path.home() / "owner_script_backups"; bfile = bdir / "3319_signin_after_update.json"
    cmd = _py.cmd("tools/owner_scripts/3319_signin_after_update.py")
    print(f"Sign-in after update: {state}" + (f"; a policy disables it ({POLICY_NAME}=1, set by your admin or GPO; this script does not touch it)" if block else ""))
    if check:
        if block: print("It would stop: the policy blocks the setting.")
        elif state == "on": print("Already on. Nothing changed.")
        else: print(f"Would save the old value, then set {NAME}=0. Nothing changed.")
        return 0
    if not (admin if admin is not None else is_admin()):
        print("Needs administrator rights: open the terminal as administrator and run it again. Nothing changed."); return 1
    if undo:
        if not bfile.is_file(): print("No saved backup. Nothing changed."); return 1
        old = json.loads(bfile.read_text(encoding="utf-8")).get("old")
        reg.drop(key, NAME) if old is None else reg.put(key, NAME, old)
        print(f"Restored the old value ({'absent, removed' if old is None else old})."); return 0
    if block: print("Nothing changed."); settings_path(); return 1
    if state == "on": print("Already on. Nothing changed."); return 0
    bdir.mkdir(parents=True, exist_ok=True); bfile.write_text(json.dumps({"key": key, "name": NAME, "old": val}), encoding="utf-8")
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
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))

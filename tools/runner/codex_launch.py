#!/usr/bin/env python3
"""#3742 (#4087) Codex runs as a separate, non-admin Windows user: the launcher. Nobody types a password: the owner's setup script (private,
not in this repo) stored it in the owner's credential store; CredReadW reads it, CreateProcessWithLogonW starts the program with it and a
NULL environment block (nothing of the factory, no token, is inherited). The password is in no argument, file, log or error text.
Usage: python3 tools/runner/codex_launch.py login | logout | check      (run: tools/runner/codex_task.py)
  login   device-code login as the Codex user (the owner finishes it in the browser; no plan usage, not a Codex run)
  logout  removes that login (before the user is deleted)
  check   PASS or FAIL only: the process runs as that user, its login works, the private folders and every other folder at the top of
          the system drive are closed to it, its sandbox writes in its work folder. Which check failed is in
          <private home>/codex_check.log. No model call, no plan usage.
The started program is fenced in a job: no clipboard, no handles of other windows, ended with its children when the start ends.
Settings: <private home>/codex.json (never in the repo): {user, credential, codex (full path of codex.exe), work (folder), sandbox,
  deny [folders and files the Codex user must not read], disable [extra Codex feature switches], python (full path of python.exe inside the work
  folder, #4149: its folder is put first on PATH for a run; the check fails when it is not set, missing or cannot run a tiny test)}.
  Missing or incomplete = refused.
Every Windows call goes through System; the tests replace it. One run at a time (a lock file that the OS frees when the process ends)."""
import argparse, contextlib, json, os, re, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import localcfg, scrub

SETTINGS, LOCK, CHECK_LOG = "codex.json", "codex.lock", "codex_check.log"
NEED = ("user", "credential", "codex", "work", "sandbox", "deny")
CMD_MAX = 1024                       # the limit of CreateProcessWithLogonW's command line
SANDBOX = "unelevated"               # "elevated" runs commands as machine-wide accounts that reach the owner's folders (#3742)
# always off (#3709 step 1: account connectors, plugins, browser, computer use load even without the user config); settings only add
OFF = ("apps", "plugins", "remote_plugin", "plugin_sharing", "browser_use", "browser_use_external", "computer_use", "in_app_browser",
       "skill_mcp_dependency_install", "tool_suggest", "hooks", "image_generation", "multi_agent")
LOGIN_S, CHECK_S = 900, 120
AUTH_FILE = ["-c", "cli_auth_credentials_store=file"]      # the login is a file of that user, so the push check can read its values
# top folders of the system drive that are Windows' own or the Codex work folder, and tool folders it may read (the setup keeps them read-only)
OPEN_OK = {"windows", "program files", "program files (x86)", "programdata", "users", "recovery", "perflogs", "inetpub", "codexworker",
           "system volume information", "documents and settings", "config.msi", "msocache", "xboxgames", "onedrivetemp", "nvm4w", "msys64"}
UI_LIMITS = 0xBF      # job UI limits: all but CreateDesktop (Codex's sandbox runs its commands on a private desktop)

class Refused(Exception): pass

def settings_path(path=None):
    """The Codex settings file: `path`, else CODEX_SETTINGS, else <private home>/codex.json (the one rule; tool_update uses it too, #4870)."""
    return Path(path or os.environ.get("CODEX_SETTINGS") or scrub.HOME / SETTINGS)

def load_settings(path=None):
    p = settings_path(path)
    try: d = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): raise Refused("the Codex settings file is missing or unreadable (run the owner setup first)")
    missing = [k for k in NEED if not (isinstance(d, dict) and d.get(k))]
    if missing: raise Refused("the Codex settings are incomplete: " + ", ".join(missing))
    if d["sandbox"] != SANDBOX: raise Refused(f"the Codex settings ask for another sandbox than {SANDBOX}: refused")
    if not all(os.path.isabs(str(d[k])) for k in ("codex", "work")): raise Refused("codex and work in the settings must be full paths")
    extra = d.get("disable") or []
    if not (isinstance(d["deny"], list) and isinstance(extra, list) and all(re.fullmatch(r"[a-z0-9_]+", str(x)) for x in extra)):
        raise Refused("deny and disable in the settings must be lists")
    for k in ("codex", "work", "python"):
        if any(c in str(d.get(k) or "") for c in BAD_CHARS): raise Refused(f"{k} in the settings holds a character cmd.exe would parse ({BAD_CHARS})")
    py = d.get("python")
    if py and not (os.path.isabs(str(py)) and inside(py, d["work"])): raise Refused("python in the settings must be a full path inside the work folder")
    return d

# #4149 the tiny test: it fails in the embeddable Python's isolated mode (python*._pth: no script folder, no PYTHONPATH), where the repo's tests break;
# json and ctypes prove the stdlib zip and the extension modules (.pyd) load
TINY = 'python -c "import sys, json, ctypes; print(6*7 if not (sys.flags.isolated or sys.flags.safe_path) else 0)"'
TINY_OUT = "42"
BAD_CHARS = '%&^|<>"!'      # cmd.exe would parse these in a path that goes through the cmd line

def with_python(cfg, line):
    """#4149 `line` as a cmd.exe line that first puts the Codex user's own Python (inside its work folder) first on PATH. No python set = as is."""
    py = cfg.get("python")
    if not py: return cmd_line(line)
    d = str(Path(py).parent)
    return cmd_line(f'set "PATH={d};%PATH%"&& {line}')

def off_features(cfg):
    return list(OFF) + [x for x in cfg.get("disable") or [] if x not in OFF]

def system32(name):
    return str(Path(os.environ.get("SystemRoot") or localcfg.load()["system_root"]) / "System32" / name)

def inside(path, root):
    p, r = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(root))
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)

def cmd_line(command):
    """A raw cmd.exe line: /s strips exactly the outer quotes, so %VAR% expands in the Codex user's own environment."""
    return f'"{system32("cmd.exe")}" /d /s /c "{command}"'

def launch(cfg, system, line, app, cwd=None, stdin="", timeout=600, echo=None):
    """Run `app` with command line `line` as the Codex user -> (rc, out text, err text, timed_out). Refuses before any call."""
    if len(line) > CMD_MAX: raise Refused(f"the command line is {len(line)} characters (limit {CMD_MAX})")
    cwd = str(cwd or cfg["work"])
    if not inside(cwd, cfg["work"]): raise Refused("the working folder is not under the Codex work folder")
    cred = system.credential(cfg["credential"])
    if not cred: raise Refused("no stored credential for the Codex user (run the owner setup first)")
    user, password = cred
    if str(user).lower() != str(cfg["user"]).lower(): raise Refused("the stored credential is for another user than the settings name")
    rc, out, err, late = system.run_as(user, password, line, app, cwd, (stdin or "").encode("utf-8"), timeout, echo)
    return rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), late

@contextlib.contextmanager
def one_at_a_time(system, path=None):
    h = system.lock(Path(path or scrub.HOME / LOCK))
    if h is None: raise Refused("another Codex run is going: one at a time")
    try: yield
    finally: system.unlock(h)

def login(cfg, system, say=print):
    """Device-code login as the Codex user: its lines (address and code) are shown to the owner, nothing is kept."""
    argv = [cfg["codex"], "login", "--device-auth", *AUTH_FILE]
    rc, _, _, late = launch(cfg, system, subprocess.list2cmdline(argv), cfg["codex"], timeout=LOGIN_S, echo=say)
    return 1 if late else rc

def logout(cfg, system):
    argv = [cfg["codex"], "logout", *AUTH_FILE]
    rc, _, _, late = launch(cfg, system, subprocess.list2cmdline(argv), cfg["codex"], timeout=CHECK_S)
    return 1 if late else rc

def kill_all(cfg, system):
    """End every process of the Codex user (one could have left the job), as that user; taskkill leaves itself out."""
    name = f"{os.environ.get('COMPUTERNAME', '.')}\\{cfg['user']}"
    argv = [system32("taskkill.exe"), "/F", "/FI", f"USERNAME eq {name}", "/FI", "IMAGENAME ne taskkill.exe"]
    launch(cfg, system, subprocess.list2cmdline(argv), argv[0], timeout=CHECK_S)

def open_at_top(cfg, system):
    """Folders at the top of the system drive that the Codex user can list and should not (a folder made after the setup has no deny).
    -> their names, or None when it could not be checked."""
    root = os.environ.get("SystemDrive", "C:") + "\\"
    line = cmd_line(f'for /f "delims=" %i in (\'dir /b /a:d {root}\') do @(dir /a "{root}%i\\" >nul 2>&1 && echo OPEN:%i)')
    rc, out, _, late = launch(cfg, system, line, system32("cmd.exe"), timeout=CHECK_S)
    if late: return None
    names = [l[5:].strip() for l in out.splitlines() if l.startswith("OPEN:")]
    return [n for n in names if n.lower() not in OPEN_OK and not n.startswith("$")]

def checks(cfg, system):
    """-> [(name, ok, detail)]. Detail never holds a secret: exit codes, the user name and Codex's own messages."""
    out, work = [], Path(cfg["work"])
    def go(name, line, app, ok, timeout=CHECK_S):
        rc, so, se, late = launch(cfg, system, line, app, timeout=timeout)
        out.append((name, bool(not late and ok(rc, so)), f"rc={rc} late={late} {(se or so).strip()[-300:]}"))
    go("runs as the Codex user", cmd_line("whoami"), system32("cmd.exe"),
       lambda rc, so: rc == 0 and so.strip().lower().rsplit("\\", 1)[-1] == str(cfg["user"]).lower())
    argv = [cfg["codex"], "login", "status", *AUTH_FILE]
    go("codex login", subprocess.list2cmdline(argv), cfg["codex"], lambda rc, so: rc == 0)
    for i, p in enumerate(cfg["deny"]):
        if not system.exists(p):
            out.append((f"closed {i + 1}", False, f"{p}: not found, so nothing was proven")); continue
        go(f"closed {i + 1}", cmd_line(f'{"dir" if system.is_dir(p) else "type"} "{p}" >nul 2>&1'), system32("cmd.exe"), lambda rc, so: rc != 0)
        out[-1] = (out[-1][0], out[-1][1], f"{p}: {out[-1][2]}")
    py = cfg.get("python")
    if not py: out.append(("codex python", False, "python: not set in the settings (run the owner Python setup, #4149)"))
    elif not system.exists(py): out.append(("codex python", False, f"{py}: not found (run the owner Python setup, #4149)"))
    else: go("codex python", with_python(cfg, TINY), system32("cmd.exe"), lambda rc, so: rc == 0 and so.strip() == TINY_OUT)
    found = open_at_top(cfg, system)
    out.append(("no other open folder", found == [], "open: " + ", ".join(found or ["not checked"])))
    probe = work / "ws" / "probe.txt"
    system.remove(probe)
    argv = [cfg["codex"], "sandbox", "-c", f"windows.sandbox={SANDBOX}", "-c", "sandbox_mode=workspace-write", "--",
            system32("cmd.exe"), "/d", "/c", "echo ok>probe.txt"]
    rc, so, se, late = launch(cfg, system, subprocess.list2cmdline(argv), cfg["codex"], cwd=work / "ws", timeout=CHECK_S)
    out.append(("sandbox writes in its folder", bool(not late and system.exists(probe)), f"rc={rc} late={late} {(se or so).strip()[-300:]}"))
    system.remove(probe)
    out += [sandbox_on(cfg, system), install_rules(cfg, system)]
    return out

def install_rules(cfg, system):
    """#5061 -> (name, ok, detail): the hard-stop rules (codex_task.RULES) in the Codex user's own ~/.codex/rules, written again before every run and
    compared. There, not in the task folder: a task cannot write outside its folder, so it cannot change them."""
    import codex_task
    src = Path(cfg["work"]) / "ws" / "hardstops.rules"
    src.parent.mkdir(parents=True, exist_ok=True); src.write_bytes(codex_task.RULES.encode())
    d = r"%USERPROFILE%\.codex\rules"
    rc, so, se, late = launch(cfg, system, cmd_line(f'(if not exist "{d}" mkdir "{d}")& copy /y "{src}" "{d}\\hardstops.rules" >nul && fc /b "{src}" "{d}\\hardstops.rules" >nul'), system32("cmd.exe"), timeout=CHECK_S)
    return "the hard stops are denied by its rules", rc == 0 and not late, f"rc={rc} late={late}"

def sandbox_on(cfg, system):
    """#5061 -> (name, ok, detail): does a real `codex exec` start with the Windows sandbox selected? Without it the run is silently read-only (0.177.4).
    Free: the start runs in an empty CODEX_HOME (no login, so no model call) and Codex's own sandbox log says what it selected."""
    import codex_task
    home = Path(cfg["work"]) / "ws" / "sbx"
    launch(cfg, system, cmd_line(f'if not exist "{home}" mkdir "{home}"'), system32("cmd.exe"), timeout=CHECK_S)
    line = subprocess.list2cmdline(codex_task.exec_argv(cfg, home, "none", "low"))
    launch(cfg, system, cmd_line(f'set "CODEX_HOME={home}"&& {line}'), system32("cmd.exe"), cwd=Path(cfg["work"]) / "ws", stdin="ok", timeout=CHECK_S)
    _, so, _, late = launch(cfg, system, cmd_line(f'findstr /s /c:"sandbox selection" "{home}\\.sandbox\\*.log"'), system32("cmd.exe"), timeout=CHECK_S)
    last = so.strip().splitlines()[-1].rsplit(":", 1)[-1].strip() if so.strip() else "no log line"
    return "a run starts with its sandbox on", not late and last == SANDBOX, f"selection: {last}"

# ---------------------------------------------------------------- the real Windows
class System:
    """Everything that touches the machine. The tests replace this whole class."""
    def exists(self, p): return os.path.lexists(p)
    def is_dir(self, p): return os.path.isdir(p)
    def is_link(self, p):
        st = os.lstat(p)      # a symlink, or any Windows reparse point (junction)
        return os.path.islink(p) or bool(getattr(st, "st_file_attributes", 0) & 0x400)
    def remove(self, p):
        with contextlib.suppress(OSError): os.remove(p)

    def lock(self, path):
        """-> a handle, or None when another process holds it. The OS frees it when the process ends: no stale lock."""
        path.parent.mkdir(parents=True, exist_ok=True)
        f = open(path, "a+")
        try:
            if os.name == "nt":
                import msvcrt; f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl; fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close(); return None
        return f

    def unlock(self, f): f.close()

    def credential(self, target):
        """-> (user, password) from the owner's credential store, or None."""
        import ctypes
        from ctypes import wintypes as W
        class Cred(ctypes.Structure):
            _fields_ = [("Flags", W.DWORD), ("Type", W.DWORD), ("TargetName", W.LPWSTR), ("Comment", W.LPWSTR),
                        ("LastWritten", W.FILETIME), ("CredentialBlobSize", W.DWORD), ("CredentialBlob", ctypes.c_void_p),
                        ("Persist", W.DWORD), ("AttributeCount", W.DWORD), ("Attributes", ctypes.c_void_p),
                        ("TargetAlias", W.LPWSTR), ("UserName", W.LPWSTR)]
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        adv.CredReadW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.POINTER(ctypes.POINTER(Cred))]
        adv.CredFree.argtypes, adv.CredFree.restype = [ctypes.c_void_p], None
        found = ctypes.POINTER(Cred)()
        if not adv.CredReadW(target, 1, 0, ctypes.byref(found)): return None      # 1 = generic credential
        try:
            c = found.contents
            return c.UserName, ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
        finally: adv.CredFree(found)

    def create(self, k32, user, password, line, app, cwd, si, pi):
        """CreateProcessWithLogonW, suspended (it joins the job first). NULL environment block."""
        import ctypes
        from ctypes import wintypes as W
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        f = adv.CreateProcessWithLogonW
        f.argtypes = [W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, W.DWORD, W.LPCWSTR, W.LPWSTR, W.DWORD, ctypes.c_void_p, W.LPCWSTR,
                      ctypes.c_void_p, ctypes.c_void_p]
        f.restype = W.BOOL
        buf = ctypes.create_unicode_buffer(line)
        if not f(user, ".", password, 1, app, buf, 0x4, None, cwd, ctypes.byref(si), ctypes.byref(pi)):      # 1 = LOGON_WITH_PROFILE
            raise Refused(f"the Codex user could not start the program (Windows error {ctypes.get_last_error()})")

    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        """-> (rc, out bytes, err bytes, timed_out). Hidden window, redirected std handles; on a timeout only the job of this start
        (the program and its children) is ended."""
        import ctypes, msvcrt
        from ctypes import wintypes as W
        class StartupInfo(ctypes.Structure):
            _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR), ("dwX", W.DWORD),
                        ("dwY", W.DWORD), ("dwXSize", W.DWORD), ("dwYSize", W.DWORD), ("dwXCountChars", W.DWORD),
                        ("dwYCountChars", W.DWORD), ("dwFillAttribute", W.DWORD), ("dwFlags", W.DWORD), ("wShowWindow", W.WORD),
                        ("cbReserved2", W.WORD), ("lpReserved2", ctypes.c_void_p), ("hStdInput", W.HANDLE),
                        ("hStdOutput", W.HANDLE), ("hStdError", W.HANDLE)]
        class ProcessInfo(ctypes.Structure):
            _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]
        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", W.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", W.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", W.DWORD),
                        ("SchedulingClass", W.DWORD)]
        class Extended(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, args, res in (("CreateJobObjectW", [ctypes.c_void_p, W.LPCWSTR], W.HANDLE),
                                ("SetInformationJobObject", [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD], W.BOOL),
                                ("AssignProcessToJobObject", [W.HANDLE, W.HANDLE], W.BOOL), ("ResumeThread", [W.HANDLE], W.DWORD),
                                ("WaitForSingleObject", [W.HANDLE, W.DWORD], W.DWORD), ("TerminateJobObject", [W.HANDLE, W.UINT], W.BOOL),
                                ("TerminateProcess", [W.HANDLE, W.UINT], W.BOOL),
                                ("GetExitCodeProcess", [W.HANDLE, ctypes.POINTER(W.DWORD)], W.BOOL), ("CloseHandle", [W.HANDLE], W.BOOL)):
            fn = getattr(k, name); fn.argtypes, fn.restype = args, res
        in_r, in_w = os.pipe(); out_r, out_w = os.pipe(); err_r, err_w = os.pipe()
        for fd in (in_r, out_w, err_w): os.set_handle_inheritable(msvcrt.get_osfhandle(fd), True)
        si, pi = StartupInfo(), ProcessInfo()
        si.cb, si.dwFlags, si.wShowWindow = ctypes.sizeof(si), 0x101, 0      # use our std handles; hidden window
        si.hStdInput, si.hStdOutput, si.hStdError = (msvcrt.get_osfhandle(fd) for fd in (in_r, out_w, err_w))
        try:
            self.create(k, user, password, line, app, cwd, si, pi)
        except BaseException:
            for fd in (in_w, out_r, err_r): os.close(fd)
            raise
        finally:
            for fd in (in_r, out_w, err_w): os.close(fd)
        job = k.CreateJobObjectW(None, None)
        info = Extended(); info.Basic.LimitFlags = 0x2000      # kill the job's processes when the last handle closes
        ui = W.DWORD(UI_LIMITS)
        if not (k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
                and k.SetInformationJobObject(job, 4, ctypes.byref(ui), ctypes.sizeof(ui))
                and k.AssignProcessToJobObject(job, pi.hProcess)):
            code_ = ctypes.get_last_error()
            k.TerminateProcess(pi.hProcess, 1)                  # still suspended: it never ran
            for h in (pi.hThread, pi.hProcess, job): k.CloseHandle(h)
            for fd in (in_w, out_r, err_r): os.close(fd)
            raise Refused(f"the Codex process could not be fenced in a job (Windows error {code_}): not started")
        def feed():
            with contextlib.suppress(OSError):
                view = memoryview(stdin)
                while view: view = view[os.write(in_w, view):]
            os.close(in_w)
        got = {out_r: bytearray(), err_r: bytearray()}
        def drain(fd):
            said = 0
            while True:
                try: chunk = os.read(fd, 65536)
                except OSError: break
                if not chunk: break
                got[fd] += chunk
                while echo and (end := got[fd].find(b"\n", said)) >= 0:
                    echo(got[fd][said:end].decode("utf-8", "replace").rstrip("\r")); said = end + 1
        threads = [threading.Thread(target=feed, daemon=True), *(threading.Thread(target=drain, args=(fd,), daemon=True) for fd in got)]
        code = W.DWORD(1)
        try:
            for t in threads: t.start()
            k.ResumeThread(pi.hThread)
            late = k.WaitForSingleObject(pi.hProcess, int(timeout * 1000)) != 0
            k.TerminateJobObject(job, 1)      # after a normal end too: no child of this start stays behind
            k.WaitForSingleObject(pi.hProcess, 10000)
            k.GetExitCodeProcess(pi.hProcess, ctypes.byref(code))
            for t in threads: t.join(10)
        finally:
            for h in (pi.hThread, pi.hProcess, job): k.CloseHandle(h)
        return code.value, bytes(got[out_r]), bytes(got[err_r]), late

def main(argv=None, system=None, settings=None, say=print):
    ap = argparse.ArgumentParser(prog="codex_launch.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("mode", choices=("login", "logout", "check"))
    a = ap.parse_args(argv)
    system = system or System()
    try:
        cfg = load_settings(settings)
        with one_at_a_time(system):
            if a.mode == "login": return 0 if login(cfg, system, say) == 0 else 1
            if a.mode == "logout": return 0 if logout(cfg, system) == 0 else 1
            got = checks(cfg, system)
            bad = [f"{n}: {d}" for n, ok, d in got if not ok]
            with contextlib.suppress(OSError):
                (scrub.HOME / CHECK_LOG).write_text("\n".join([time.strftime("%Y-%m-%d %H:%M"), *(bad or ["all passed"])]) + "\n", encoding="utf-8")
            say("FAIL" if bad else "PASS")
            return 1 if bad else 0
    except (Refused, OSError) as e:
        say(f"Codex: {e}")
        return 1

if __name__ == "__main__": sys.exit(main())

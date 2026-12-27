"""#6182 The safety box: what every harness that is not Claude runs in (Codex today; docs/agents/providers.md, "The safety box"). One module, no copies:
- its own unprivileged OS user, a fixed empty environment, no token of the factory (System, LinuxSystem, launch), and the proof of it (user_checks);
- a plain copy of the files with no .git, and a copy back that refuses protected files, .git, links and paths outside (Box);
- the push checks: the name guard, known secrets, and .claude/hooks/guard.py on every git and gh command of the factory (push_checks, guarded).
A harness adds its own program: its login, its sandbox, its deny rules (codex_launch.py, codex_task.py). Which harness may start at all: harness.start."""
import contextlib, hashlib, json, os, re, shlex, shutil, subprocess, sys, tempfile, threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE.parent.parent / ".claude" / "hooks"), str(HERE.parent), str(HERE)) if p not in sys.path]
import localcfg

class Refused(Exception): pass
class Busy(Refused): """Its one run at a time is going: no fault, nothing was proven either way."""

# ================================================================ its own OS user
CHECK_S = 120
CMD_MAX = 1024                       # the limit of CreateProcessWithLogonW's command line
# top folders of the system drive that are Windows' own or the Codex work folder, and tool folders it may read (the setup keeps them read-only)
OPEN_OK = {"windows", "program files", "program files (x86)", "programdata", "users", "recovery", "perflogs", "inetpub", "codexworker",
           "system volume information", "documents and settings", "config.msi", "msocache", "xboxgames", "onedrivetemp", "nvm4w", "msys64"}
# ---- Linux (#5324)
SUDO, PKILL, LINUX_PATH = "/usr/bin/sudo", "/usr/bin/pkill", "/usr/local/bin:/usr/bin:/bin"
# the first words of every start: new files are open to the shared group (the factory reads the result), and the session's number goes out first, so a
# timeout can end the whole session. The start mark on stderr also proves that sudo let the program start.
WRAP = 'umask 007; echo "box-start $$" >&2; exec "$@"'
START_RE = re.compile(rb"^box-start ([1-9]\d*)\n", re.M)
READABLE = '[ -r "$1" ] || { [ -d "$1" ] && [ -x "$1" ]; }'
TOPS = ('for d in /* /home/* /srv/* /mnt/* /media/*; do [ -d "$d" ] || continue; if [ -r "$d" ]; then echo "OPEN:$d"; elif [ -x "$d" ]; then echo "PASS:$d"; fi; done; true')
LINUX_TOP = {"/" + n for n in ("bin boot cdrom dev etc home lib lib32 lib64 libx32 media mnt opt proc run sbin snap srv sys tmp usr var "
                               "bin.usr-is-merged lib.usr-is-merged sbin.usr-is-merged").split()}      # the system's own; what lies in them is checked by `deny`
ADMIN_GROUPS = {"root", "sudo", "wheel", "admin", "adm", "docker", "lxd", "incus", "libvirt", "disk", "shadow"}      # a member can become root or read everything
UI_LIMITS = 0xBF      # job UI limits: all but CreateDesktop (Codex's sandbox runs its commands on a private desktop)

def sh(script, *args):
    """A Linux command: a fixed script, its values as arguments, never pasted into the text."""
    return ["/bin/sh", "-c", script, "sh", *map(str, args)]

def system32(name):
    return str(Path(os.environ.get("SystemRoot") or localcfg.load()["system_root"]) / "System32" / name)

def inside(path, root):
    p, r = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(root))
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)

def cmd_line(command):
    """A raw cmd.exe line: /s strips exactly the outer quotes, so %VAR% expands in that user's own environment."""
    return f'"{system32("cmd.exe")}" /d /s /c "{command}"'

def launch(cfg, system, line, app, cwd=None, stdin="", timeout=600, echo=None):
    """Run `app` with command line `line` (on Linux: a list of arguments) as the harness's user -> (rc, out text, err text, timed_out). Refuses before any call."""
    if not cfg.get("linux") and len(line) > CMD_MAX: raise Refused(f"the command line is {len(line)} characters (limit {CMD_MAX})")
    cwd = str(cwd or cfg["work"])
    if not inside(cwd, cfg["work"]): raise Refused(f"the working folder is not under the {system.harness} work folder")
    cred = (cfg["user"], None) if cfg.get("linux") else system.credential(cfg["credential"])
    if not cred: raise Refused(f"no stored credential for the {system.harness} user (run the owner setup first)")
    user, password = cred
    if str(user).lower() != str(cfg["user"]).lower(): raise Refused("the stored credential is for another user than the settings name")
    rc, out, err, late = system.run_as(user, password, line, app, cwd, (stdin or "").encode("utf-8"), timeout, echo)
    return rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), late

@contextlib.contextmanager
def one_at_a_time(system, path, name=None):
    h = system.lock(Path(path))
    if h is None: raise Busy(f"another {name or system.harness} run is going: one at a time")
    old = os.umask(0o007) if system.linux else None      # #5324: the files handed in are open to the group shared with the harness's user, to nobody else
    try: yield
    finally:
        if old is not None: os.umask(old)
        system.unlock(h)

def kill_all(cfg, system):
    """End every process of the harness's user (one could have left the job), as that user; taskkill leaves itself out."""
    if cfg.get("linux"):
        if launch(cfg, system, [PKILL, "-KILL", "-u", cfg["user"]], PKILL, timeout=CHECK_S)[0] in (126, 127): raise Refused(f"pkill cannot run, so the {system.harness} user's processes may still be alive")
        return
    name = f"{os.environ.get('COMPUTERNAME', '.')}\\{cfg['user']}"
    argv = [system32("taskkill.exe"), "/F", "/FI", f"USERNAME eq {name}", "/FI", "IMAGENAME ne taskkill.exe"]
    launch(cfg, system, subprocess.list2cmdline(argv), argv[0], timeout=CHECK_S)

def settle(cfg, system, task):
    """#5324 Linux, after a run: end what is left of it (a child can leave the session; Windows ends the whole job) and open the files the harness closed to
    others (0600, as many tools write) to the shared group, as its user, so the factory can read and remove them."""
    if not cfg.get("linux"): return
    kill_all(cfg, system)
    launch(cfg, system, ["/bin/chmod", "-R", "g+rwX", "--", str(task)], "/bin/chmod", timeout=CHECK_S)

def open_at_top(cfg, system):
    """Folders at the top of the system drive that the harness's user can list and should not (a folder made after the setup has no deny).
    -> their names, or None when it could not be checked. Linux: also the folders in /home, /srv, /mnt and /media; one it can only pass through counts too,
    except on the way to its work folder."""
    if cfg.get("linux"):
        rc, out, _, late = launch(cfg, system, sh(TOPS), "/bin/sh", timeout=CHECK_S)
        own = [cfg["work"], system.home(cfg["user"])]
        rows = [l.split(":", 1) for l in out.splitlines() if l.startswith(("OPEN:", "PASS:"))]
        if rc != 0 or late or not rows: return None
        return [d for kind, d in rows if d not in LINUX_TOP and not any(inside(d, o) for o in own) and not (kind == "PASS" and any(inside(o, d) for o in own))]
    root = os.environ.get("SystemDrive", "C:") + "\\"
    line = cmd_line(f'for /f "delims=" %i in (\'dir /b /a:d {root}\') do @(dir /a "{root}%i\\" >nul 2>&1 && echo OPEN:%i)')
    rc, out, _, late = launch(cfg, system, line, system32("cmd.exe"), timeout=CHECK_S)
    if late: return None
    names = [l[5:].strip() for l in out.splitlines() if l.startswith("OPEN:")]
    return [n for n in names if n.lower() not in OPEN_OK and not n.startswith("$")]

def user_checks(cfg, system):
    """-> [(name, ok, detail)]: the user is unprivileged, its processes can be ended, every private path of `deny` and every other folder at the top is
    closed to it. All must hold before a run; a path that cannot be tested proves nothing, so it fails."""
    out, linux = [], cfg.get("linux")
    def go(name, line, app, ok):
        rc, so, se, late = launch(cfg, system, line, app, timeout=CHECK_S)
        out.append((name, bool(not late and ok(rc, so)), f"rc={rc} late={late} {(se or so).strip()[-300:]}"))
    def plain(rc, so):
        rows = so.splitlines()
        return rc == 0 and len(rows) == 2 and rows[0] == cfg["user"] and not ADMIN_GROUPS & set(rows[1].split())
    who = f"runs as the {system.harness} user"
    if linux:
        go(who, sh("id -un; id -Gn"), "/bin/sh", plain)
        go("its processes can be ended", [PKILL, "--version"], PKILL, lambda rc, so: rc == 0)
    else: go(who, cmd_line("whoami"), system32("cmd.exe"), lambda rc, so: rc == 0 and so.strip().lower().rsplit("\\", 1)[-1] == str(cfg["user"]).lower())
    if not cfg["deny"]: out.append(("closed", False, "the settings name no private folder, so nothing was proven"))
    for i, p in enumerate(cfg["deny"], 1):
        if not system.exists(p): out.append((f"closed {i}", False, f"{p}: not found, so nothing was proven")); continue
        if linux: go(f"closed {i}", sh(READABLE, p), "/bin/sh", lambda rc, so: rc == 1)
        else: go(f"closed {i}", cmd_line(f'{"dir" if system.is_dir(p) else "type"} "{p}" >nul 2>&1'), system32("cmd.exe"), lambda rc, so: rc != 0)
        out[-1] = (*out[-1][:2], f"{p}: {out[-1][2]}")
    found = open_at_top(cfg, system)
    out.append(("no other open folder", found == [], "open: " + ", ".join(["not checked"] if found is None else found)))
    return out

# ---------------------------------------------------------------- the real Windows
class System:
    """Everything that touches the machine. The tests replace this whole class."""
    linux, harness = False, "harness"      # harness = its name in every refusal; its own launcher sets it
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
            raise Refused(f"the {self.harness} user could not start the program (Windows error {ctypes.get_last_error()})")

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
            raise Refused(f"the {self.harness} process could not be fenced in a job (Windows error {code_}): not started")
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

# ---------------------------------------------------------------- the real Linux (#5324)
class LinuxSystem(System):
    """The same on Linux. The owner's setup lets the factory's user start programs as the harness's user (sudo, no password); nothing is stored here.
    The tests replace account() and popen()."""
    linux = True
    def account(self, user):
        """-> (user number, home folder), or None when there is no such user."""
        import pwd
        try: p = pwd.getpwnam(user)
        except KeyError: return None
        return p.pw_uid, p.pw_dir

    def home(self, user):
        """The home of the harness's user. Refuses a missing user, root, the factory's own user and a user with no home."""
        got = self.account(user)
        if not got: raise Refused(f"the {self.harness} user of the settings does not exist on this machine (run the owner setup first)")
        if got[0] in (0, os.getuid()): raise Refused(f"the {self.harness} user of the settings is root or the factory's own user: refused")
        if not os.path.isabs(got[1] or ""): raise Refused(f"the {self.harness} user has no home folder")
        return got[1]

    def popen(self, argv, cwd):
        """The one place that starts a process. Its own session (no terminal of the factory) and a fixed environment, for sudo too."""
        try: return subprocess.Popen(argv, cwd=cwd, env={"PATH": LINUX_PATH, "LANG": "C.UTF-8"}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     start_new_session=True, creationflags=0)
        except OSError as e: raise Refused(f"sudo could not be started in the work folder ({type(e).__name__})")

    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        """-> (rc, out bytes, err bytes, timed_out). `env -i`: the program gets these five values and nothing else. At the end, also a normal one,
        the session of this start is ended as the harness's user (the factory's user may not signal it)."""
        home, me = self.home(user), [SUDO, "-n", "-u", user, "--"]
        p = self.popen([*me, "/usr/bin/env", "-i", f"HOME={home}", f"USER={user}", f"LOGNAME={user}", f"PATH={LINUX_PATH}", "LANG=C.UTF-8",
                        "/usr/bin/setsid", "-w", "/bin/sh", "-c", WRAP, "sh", *line], cwd)
        out, err, marked = bytearray(), bytearray(), threading.Event()
        def feed():
            with contextlib.suppress(OSError):
                p.stdin.write(stdin); p.stdin.flush()
            with contextlib.suppress(OSError): p.stdin.close()
        def drain(pipe, buf):
            said = 0
            while chunk := os.read(pipe.fileno(), 65536):
                buf += chunk
                if buf is err and START_RE.search(buf): marked.set()
                while echo and (end := buf.find(b"\n", said)) >= 0:
                    if not START_RE.match(buf[said:end + 1]): echo(buf[said:end].decode("utf-8", "replace").rstrip("\r"))
                    said = end + 1
            if buf is err: marked.set()
        threads = [threading.Thread(target=t, args=a, daemon=True) for t, a in ((feed, ()), (drain, (p.stdout, out)), (drain, (p.stderr, err)))]
        for t in threads: t.start()
        late = False
        try: p.wait(timeout)
        except subprocess.TimeoutExpired: late = True
        marked.wait(10)
        mark = START_RE.search(err)
        if mark:
            k = self.popen([*me, PKILL, "-KILL", "-s", mark[1].decode()], cwd)
            with contextlib.suppress(subprocess.TimeoutExpired): k.communicate(timeout=10)
        try: p.wait(10)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError): p.kill()
        for t in threads: t.join(10)
        if not mark:
            why = bytes(err).decode("utf-8", "replace").strip().splitlines()
            raise Refused(f"the {self.harness} user could not start the program: {why[-1][:200] if why else 'no answer from sudo'}")
        return (1 if p.returncode is None else p.returncode), bytes(out), bytes(err[:mark.start()] + err[mark.end():]), late

# ================================================================ the files: a plain copy in, a checked copy back
NO_WRITE_DIRS = (".github/", ".githooks/", ".claude/")          # they act before a review can: no harness ever changes them
NO_WRITE_NAMES = ("claude.md", "agents.md")                     # rules: agents propose, the owner applies
JUNK_DIRS = ("__pycache__", ".pytest_cache", "node_modules")      # never copied back
NO_HOOKS = ["git", "-c", "core.hooksPath=" + os.devnull]        # a hook would run a script of the worktree, which the harness wrote

def _put(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data)

def _keep_x(src, dst):
    """#5324 Linux: a script stays a script on both sides (Windows has no such bit)."""
    if os.name != "nt" and os.stat(src).st_mode & 0o100: os.chmod(dst, os.stat(dst).st_mode | 0o110)

def _inside(rel):
    """A relative path that stays under the task folder: no absolute path, drive, `..` part or backslash tricks."""
    parts = str(rel).replace("\\", "/").split("/")
    if not rel or str(rel).startswith(("/", "\\")) or ":" in parts[0] or ".." in parts:
        raise Refused(f"a path outside the task folder: {rel}")
    return rel

_rmtree = shutil.rmtree      # the tests make a delete that leaves files behind through this
_scandir = os.scandir      # the tests close folders through this
TEMP_RE = re.compile(r"tmp[a-z0-9_]{8}")      # the name Python's temp-folder call makes

class Box:
    """The files and the known secrets of one harness's run. name = its word in every refusal; temp_dir = the folder at the top of the copy for its temp
    files; own_dirs = its own config folders (neither is ever copied back); settings = its own files in the private folder, which hold no secret;
    generated(src, files) -> {path: bytes} = the rules and skills, written into the copy where it looks for them and never copied back."""
    def __init__(self, name, temp_dir, own_dirs=(), settings=(), generated=lambda src, files: {}):
        self.name, self.temp_dir, self.settings, self.generated = name, temp_dir, settings, generated
        self.skip_dirs = {*JUNK_DIRS, *own_dirs}

    def made(self, src, files): return set(self.generated(src, files))

    def known_secrets(self, login, private, extra, token):
        """The values a push must never carry: the private folder, the `extra` files, the factory's token and the harness's own login (no login = no push)."""
        if not secret_values([login]): raise Refused(f"the {self.name} login could not be read for the secret check: nothing pushed")
        return secret_values(private_texts(private, extra, self.settings) + [login, token])

    def plain(self, src, rel):
        """A tracked file that goes to the harness. Exclude the reserved temp path, .git, and links."""
        p = Path(src) / rel
        parts = rel.split("/")
        return os.path.normcase(parts[0]) != self.temp_dir and ".git" not in parts and p.is_file() and not p.is_symlink()

    def clear_folder(self, task, system, files, say):
        """Clear the original session path before handing in fresh files."""
        task = Path(task)
        if not system.exists(task): return
        _rmtree(task, ignore_errors=True)
        if not system.exists(task): return
        try:
            skipped = []
            if not system.is_link(task) and not self._walk(system, task, files, skipped) and skipped:
                # The factory can move the outer directory even when it cannot delete contents owned by the harness's user.
                retired = Path(tempfile.mkdtemp(prefix=f"{task.name}-temp-", dir=task.parent))
                try: task.rename(retired / "workspace")
                finally: _rmtree(retired, ignore_errors=True)
                if retired.exists(): say(f"temp files left by the factory cleanup are in {retired}")
                return
        except (OSError, Refused):
            pass
        raise Refused(f"the run folder {task} could not be removed (files of the {self.name} user?): refused, nothing copied or pushed")

    def hand_in(self, src, task, files):
        """Copy the tracked files (never .git) into the new task folder -> manifest {path: sha256}. A path that leaves the folder is refused."""
        manifest = {}
        for rel in files:
            _inside(rel)
            if not self.plain(src, rel): continue
            data = (Path(src) / rel).read_bytes()
            _put(Path(task) / rel, data); _keep_x(Path(src) / rel, Path(task) / rel)
            manifest[rel] = hashlib.sha256(data).hexdigest()
        for rel, data in self.generated(src, manifest).items():
            _put(Path(task) / rel, data)
            manifest.pop(rel, None)
        (Path(task) / self.temp_dir).mkdir(parents=True)
        return manifest

    def _walk(self, system, task, files, skipped=None):
        """-> {path: file} of the task folder. A link, a .git entry, a strange name or a second name of a file refuses everything.
        Only the entries for the temp folders themselves are checked. Do not enter them."""
        found, stack = {}, [(Path(task), "")]
        tracked = tuple(os.path.normcase(r) for r in files)
        while stack:
            folder, prefix = stack.pop()
            with _scandir(folder) as it: entries = list(it)
            for e in entries:
                rel, name = prefix + e.name, e.name.lower()
                if system.is_link(e.path): raise Refused(f"a link in the task folder: {rel}")
                if name == ".git" or re.fullmatch(r"git~\d+", name) or ":" in name or name != name.rstrip(". "):
                    raise Refused(f"a .git entry or an unsafe name in the task folder: {rel}")
                reserved = not prefix and os.path.normcase(e.name) == self.temp_dir
                if e.is_dir(follow_symlinks=False):
                    sub = rel + "/"
                    normalized = os.path.normcase(sub)
                    stray = (e.name.startswith((".backup", ".tmp")) or TEMP_RE.fullmatch(e.name)) and not any(r.startswith(normalized) for r in tracked)
                    if reserved or stray:
                        if skipped is not None: skipped.append(rel)
                    else: stack.append((Path(e.path), sub))
                elif reserved: raise Refused(f"the reserved temp path is not a folder: {rel}")
                elif not e.is_file(follow_symlinks=False) or os.lstat(e.path).st_nlink > 1:
                    raise Refused(f"not a plain file in the task folder: {rel}")
                else: found[rel] = Path(e.path)
        return found

    def hand_back(self, system, task, dest, manifest, made, skipped=None, *, files=None):
        """Copy changed, new and deleted files back into the factory's worktree -> their paths. Everything is checked before the first write.
        `skipped` (a list) collects the temp folders that were left out."""
        try:      # everything is read into memory before the first write: a file the harness closed to the owner refuses the whole copy back
            found = self._walk(system, task, manifest if files is None else files, skipped)
            data = {rel: p.read_bytes() for rel, p in sorted(found.items())
                    if not (rel in made or self.skip_dirs & set(rel.split("/")[:-1]) or rel.endswith(".pyc"))}
        except OSError as e: raise Refused(f"the task folder cannot be read ({type(e).__name__})")
        for rel in manifest: _inside(rel)
        new = [r for r in data if r not in manifest]
        changed = [r for r, d in data.items() if r in manifest and hashlib.sha256(d).hexdigest() != manifest[r]]
        gone = sorted(r for r in manifest if r not in found)
        bad = [r for r in changed + new + gone if r.lower().startswith(NO_WRITE_DIRS) or r.rsplit("/", 1)[-1].lower() in NO_WRITE_NAMES]
        if bad: raise Refused(f"{self.name} changed files it may not change: " + ", ".join(bad[:5]))
        through = [r for r in changed + new + gone if any((Path(dest) / Path(*Path(r).parts[:i])).is_symlink() for i in range(1, len(Path(r).parts) + 1))]
        if through: raise Refused(f"{self.name} wrote over a link of the repo: " + ", ".join(through[:5]))      # #5324: the write would land where the link points
        for rel in changed + new: _put(Path(dest) / rel, data[rel])
        for rel in new: _keep_x(found[rel], Path(dest) / rel)
        for rel in gone: (Path(dest) / rel).unlink(missing_ok=True)
        return changed + new + gone

# ================================================================ the push: known secrets, the name guard, the guard hook
def _strings(value):
    if isinstance(value, str): yield value
    elif isinstance(value, dict):
        for v in value.values(): yield from _strings(v)
    elif isinstance(value, list):
        for v in value: yield from _strings(v)

def secret_values(texts):
    """-> the values that must never appear in a pushed line: whole lines, KEY=value values and JSON strings of 16+ characters
    with no space. Paths and web addresses are not secrets."""
    out = set()
    for text in texts:
        try: found = list(_strings(json.loads(text)))
        except ValueError: found = []
        for line in text.splitlines():
            found += [line, line.split("=", 1)[-1]]
        for v in found:
            v = v.strip().strip("\"',")
            if len(v) >= 16 and " " not in v and not v.startswith(("-----", "http", "#")) and not re.match(r"[A-Za-z]:\\|~|\.?/", v):
                out.add(v)
    return out

def private_texts(folder, extra=(), skip=()):
    """The small files of the private key folder (not its logs, notes and the names in `skip`) plus `extra` files: read into memory only."""
    out = []
    files = [p for p in Path(folder).rglob("*") if p.suffix.lower() not in (".log", ".jsonl", ".md")
             and p.name not in ("private_names.txt", *skip)] if Path(folder).is_dir() else []
    for p in [*files[:500], *map(Path, extra)]:
        try:
            if p.is_file() and p.stat().st_size < 65536: out.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError: pass
    return out

def leaks(diff, values):
    """-> the files whose added lines (or whose name) hold a known secret value. The value itself is never returned."""
    path, bad = "?", []
    for line in diff.splitlines():
        if line.startswith("diff --git "): path = line.split(" b/", 1)[-1]
        if line.startswith(("+", "diff --git ", "rename to ")) and any(v in line for v in values):
            name = "a file name" if any(v in path for v in values) else path
            if name not in bad: bad.append(name)
    return bad

def push_checks(sh, wt, values):
    """Before every push of a harness's commits in worktree `wt`: no name of the kid, no known secret. Refuses, else returns nothing."""
    import name_guard
    if name_guard.known_forms() is None: raise Refused("the name guard has no names to check: nothing pushed")
    if name_guard.main(["--strict", "origin/main..HEAD"], cwd=wt) != 0: raise Refused("the name guard found the kid's name or could not count: nothing pushed")
    bad = leaks(guarded(sh, ["git", "diff", "--text", "--no-color", "--no-ext-diff", "--no-textconv", "origin/main...HEAD"], wt), values)
    if bad: raise Refused("a known secret value is in: " + ", ".join(bad[:5]) + ": nothing pushed")

def guarded(sh, cmd, cwd=None):
    """Run one git or gh command of the factory for a harness, only when guard.py allows it -> its output."""
    chk = ["git", *cmd[len(NO_HOOKS):]] if list(cmd[:len(NO_HOOKS)]) == NO_HOOKS else list(cmd)   # #4493: the runner's own hooks-off (the harness wrote the hooks) is not checked; the rest still is
    import guard      # here, not at the top: the runner and the watchdog also load this file, and need no hook for that
    why = guard.check(" ".join(shlex.quote(str(c)) for c in chk))
    if why: raise Refused(f"the guard refuses a factory command: {why}")
    rc, out = sh([str(c) for c in cmd], cwd=cwd)
    if rc != 0: raise Refused(f"`{' '.join(map(str, cmd[:6]))}` failed: {out.strip()[-200:]}")
    return out

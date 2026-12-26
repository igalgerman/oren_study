#!/usr/bin/env python3
"""#3742 (#4087) Codex runs as a separate, non-admin Windows user: the launcher. Nobody types a password: the owner's setup script (private,
not in this repo) stored it in the owner's credential store; CredReadW reads it, CreateProcessWithLogonW starts the program with it and a
NULL environment block (nothing of the factory, no token, is inherited). The password is in no argument, file, log or error text.
Usage: python3 tools/runner/codex_launch.py login | logout | check | tools      (run: tools/runner/codex_task.py)
  login   device-code login as the Codex user (the owner finishes it in the browser; no plan usage, not a Codex run)
  logout  removes that login (before the user is deleted)
  check   PASS or FAIL only: the process runs as that user, its login works, the private folders and every other folder at the top of
          the system drive are closed to it, its sandbox writes in its work folder. Which check failed is in
          <private home>/codex_check.log. No model call, no plan usage.
  tools   #6174 Linux: git, Node, the browser and the preview site, as that user: one PASS or FAIL line each. A tester run needs them. No model call.
The started program is fenced in a job: no clipboard, no handles of other windows, ended with its children when the start ends.
Settings: <private home>/codex.json (never in the repo): {user, credential, codex (full path of codex.exe), work (folder), sandbox,
  deny [folders and files the Codex user must not read], disable [extra Codex feature switches], python (full path of python.exe inside the work
  folder, #4149: its folder is put first on PATH for a run; the check fails when it is not set, missing or cannot run a tiny test)}.
  Missing or incomplete = refused.
Every Windows call goes through System; the tests replace it. One run at a time (a lock file that the OS frees when the process ends).
On Linux (#5324) LinuxSystem starts the program with `sudo -n -u <user>` and an empty environment: no password, so the settings need no
credential, no sandbox and no python (docs/agents/codex.md, "On Linux"). `cfg["linux"]` picks the commands; the Windows ones are untouched."""
import argparse, contextlib, json, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import localcfg, scrub

SETTINGS, LOCK, CHECK_LOG = "codex.json", "codex.lock", "codex_check.log"
NEED = ("user", "credential", "codex", "work", "sandbox", "deny")
NEED_LINUX = ("user", "codex", "work", "deny")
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
# ---- Linux (#5324)
SUDO, PKILL, LINUX_PATH = "/usr/bin/sudo", "/usr/bin/pkill", "/usr/local/bin:/usr/bin:/bin"
# the first words of every start: new files are open to the shared group (the factory reads the result), and the session's number goes out first, so a
# timeout can end the whole session. The start mark on stderr also proves that sudo let the program start.
WRAP = 'umask 007; echo "codex-start $$" >&2; exec "$@"'
START_RE = re.compile(rb"^codex-start ([1-9]\d*)\n", re.M)
READABLE = '[ -r "$1" ] || { [ -d "$1" ] && [ -x "$1" ]; }'
TOPS = ('for d in /* /home/* /srv/* /mnt/* /media/*; do [ -d "$d" ] || continue; if [ -r "$d" ]; then echo "OPEN:$d"; elif [ -x "$d" ]; then echo "PASS:$d"; fi; done; true')
LINUX_TOP = {"/" + n for n in ("bin boot cdrom dev etc home lib lib32 lib64 libx32 media mnt opt proc run sbin snap srv sys tmp usr var "
                               "bin.usr-is-merged lib.usr-is-merged sbin.usr-is-merged").split()}      # the system's own; what lies in them is checked by `deny`
ADMIN_GROUPS = {"root", "sudo", "wheel", "admin", "adm", "docker", "lxd", "incus", "libvirt", "disk", "shadow"}      # a member can become root or read everything
UI_LIMITS = 0xBF      # job UI limits: all but CreateDesktop (Codex's sandbox runs its commands on a private desktop)

class Refused(Exception): pass

def settings_path(path=None):
    """The Codex settings file: `path`, else CODEX_SETTINGS, else <private home>/codex.json (the one rule; tool_update uses it too, #4870)."""
    return Path(path or os.environ.get("CODEX_SETTINGS") or scrub.HOME / SETTINGS)

def set_up(os_name=None):
    """#5324: may this machine use Codex at all? Windows: as before (always yes). Linux: only once the owner's setup wrote the settings file."""
    return (os_name or os.name) == "nt" or settings_path().is_file()

def load_settings(path=None, linux=False):
    p = settings_path(path)
    try: d = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): raise Refused("the Codex settings file is missing or unreadable (run the owner setup first)")
    missing = [k for k in (NEED_LINUX if linux else NEED) if not (isinstance(d, dict) and d.get(k))]
    if missing: raise Refused("the Codex settings are incomplete: " + ", ".join(missing))
    if linux and not re.fullmatch(r"[a-z_][a-z0-9_-]*", str(d["user"])): raise Refused("user in the Codex settings is not a plain user name")
    if not linux and d["sandbox"] != SANDBOX: raise Refused(f"the Codex settings ask for another sandbox than {SANDBOX}: refused")
    if not all(os.path.isabs(str(d[k])) for k in ("codex", "work")): raise Refused("codex and work in the settings must be full paths")
    extra = d.get("disable") or []
    if not (isinstance(d["deny"], list) and isinstance(extra, list) and all(re.fullmatch(r"[a-z0-9_]+", str(x)) for x in extra)):
        raise Refused("deny and disable in the settings must be lists")
    for k in ("codex", "work", "python"):
        if any(c in str(d.get(k) or "") for c in BAD_CHARS): raise Refused(f"{k} in the settings holds a character cmd.exe would parse ({BAD_CHARS})")
    py = d.get("python")
    if py and not (os.path.isabs(str(py)) and inside(py, d["work"])): raise Refused("python in the settings must be a full path inside the work folder")
    d["linux"] = linux
    return d

# #4149 the tiny test: it fails in the embeddable Python's isolated mode (python*._pth: no script folder, no PYTHONPATH), where the repo's tests break;
# json and ctypes prove the stdlib zip and the extension modules (.pyd) load
TINY = 'python -c "import sys, json, ctypes; print(6*7 if not (sys.flags.isolated or sys.flags.safe_path) else 0)"'
TINY_ARGS = ["-c", TINY.split('"')[1]]
TINY_OUT = "42"
# #5997 Linux: Codex starts this second program of the same release from the folder it lies in itself; without it no tool of a run works
MODE_HOST, HOST_CHECK = "codex-code-mode-host", "code mode host"
HOST_OK = '[ -f "$1" ] && [ -r "$1" ] && [ -x "$1" ] || exit 3'      # 3 = missing or closed; any other failure is the start itself
BAD_CHARS = '%&^|<>"!'      # cmd.exe would parse these in a path that goes through the cmd line

def with_python(cfg, line):
    """#4149 `line` as a cmd.exe line that first puts the Codex user's own Python (inside its work folder) first on PATH. No python set = as is."""
    py = cfg.get("python")
    if not py: return cmd_line(line)
    d = str(Path(py).parent)
    return cmd_line(f'set "PATH={d};%PATH%"&& {line}')

def sh(script, *args):
    """A Linux command: a fixed script, its values as arguments, never pasted into the text."""
    return ["/bin/sh", "-c", script, "sh", *map(str, args)]

def codex_cmd(cfg, argv):
    """-> (line, app) that starts `argv` with the Codex user's own Python (when the settings name one) first on PATH."""
    if not cfg.get("linux"): return with_python(cfg, subprocess.list2cmdline(argv)), system32("cmd.exe")
    if cfg.get("python"): argv = sh('PATH="$1:$PATH"; export PATH; shift; exec "$@"', Path(cfg["python"]).parent, *argv)
    return argv, argv[0]

def home_cmd(cfg, windows, script, *args):
    """-> (line, app): a read in the Codex user's own profile, as a cmd.exe line or as a Linux script."""
    if cfg.get("linux"): return sh(script, *args), "/bin/sh"
    return cmd_line(windows), system32("cmd.exe")

def direct(cfg, argv):
    """-> (line, app) that starts `argv` itself, no shell."""
    return (argv if cfg.get("linux") else subprocess.list2cmdline(argv)), argv[0]

def host_line(codex):
    """#5997 the command that asks, as the Codex user, whether the host next to that `codex` is there and can be run."""
    return sh(HOST_OK, Path(codex).with_name(MODE_HOST))

def need_host(cfg, system):
    """#5997 Linux: refuses when the host is missing. Called before every model call, also the small ones (ping, dry)."""
    if not cfg.get("linux"): return
    line = host_line(cfg["codex"])
    rc, _, _, late = launch(cfg, system, line, line[0], timeout=CHECK_S)
    if rc != 0 or late: raise Refused(f"the Codex user check fails: {HOST_CHECK} (not found next to codex, or closed to the Codex user)")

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
    """Run `app` with command line `line` (on Linux: a list of arguments) as the Codex user -> (rc, out text, err text, timed_out). Refuses before any call."""
    if not cfg.get("linux") and len(line) > CMD_MAX: raise Refused(f"the command line is {len(line)} characters (limit {CMD_MAX})")
    cwd = str(cwd or cfg["work"])
    if not inside(cwd, cfg["work"]): raise Refused("the working folder is not under the Codex work folder")
    cred = (cfg["user"], None) if cfg.get("linux") else system.credential(cfg["credential"])
    if not cred: raise Refused("no stored credential for the Codex user (run the owner setup first)")
    user, password = cred
    if str(user).lower() != str(cfg["user"]).lower(): raise Refused("the stored credential is for another user than the settings name")
    rc, out, err, late = system.run_as(user, password, line, app, cwd, (stdin or "").encode("utf-8"), timeout, echo)
    return rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), late

@contextlib.contextmanager
def one_at_a_time(system, path=None):
    h = system.lock(Path(path or scrub.HOME / LOCK))
    if h is None: raise Refused("another Codex run is going: one at a time")
    old = os.umask(0o007) if system.linux else None      # #5324: the files handed in are open to the group shared with the Codex user, to nobody else
    try: yield
    finally:
        if old is not None: os.umask(old)
        system.unlock(h)

def login(cfg, system, say=print):
    """Device-code login as the Codex user: its lines (address and code) are shown to the owner, nothing is kept."""
    argv = [cfg["codex"], "login", "--device-auth", *AUTH_FILE]
    rc, _, _, late = launch(cfg, system, *direct(cfg, argv), timeout=LOGIN_S, echo=say)
    return 1 if late else rc

def logout(cfg, system):
    argv = [cfg["codex"], "logout", *AUTH_FILE]
    rc, _, _, late = launch(cfg, system, *direct(cfg, argv), timeout=CHECK_S)
    return 1 if late else rc

def kill_all(cfg, system):
    """End every process of the Codex user (one could have left the job), as that user; taskkill leaves itself out."""
    if cfg.get("linux"):
        if launch(cfg, system, [PKILL, "-KILL", "-u", cfg["user"]], PKILL, timeout=CHECK_S)[0] in (126, 127): raise Refused("pkill cannot run, so the Codex user's processes may still be alive")
        return
    name = f"{os.environ.get('COMPUTERNAME', '.')}\\{cfg['user']}"
    argv = [system32("taskkill.exe"), "/F", "/FI", f"USERNAME eq {name}", "/FI", "IMAGENAME ne taskkill.exe"]
    launch(cfg, system, subprocess.list2cmdline(argv), argv[0], timeout=CHECK_S)

def settle(cfg, system, task):
    """#5324 Linux, after a run: end what is left of it (a child can leave the session; Windows ends the whole job) and open the files Codex closed to
    others (0600, as many tools write) to the shared group, as the Codex user, so the factory can read and remove them."""
    if not cfg.get("linux"): return
    kill_all(cfg, system)
    launch(cfg, system, ["/bin/chmod", "-R", "g+rwX", "--", str(task)], "/bin/chmod", timeout=CHECK_S)

def open_at_top(cfg, system):
    """Folders at the top of the system drive that the Codex user can list and should not (a folder made after the setup has no deny).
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

def checks(cfg, system):
    """-> [(name, ok, detail)]. Detail never holds a secret: exit codes, the user name and Codex's own messages."""
    if cfg.get("linux"): return linux_checks(cfg, system)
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

def linux_checks(cfg, system):
    """#5324 the same questions on Linux, and that the user is unprivileged. Codex has no line that says which sandbox a run selected here, so its own
    sandbox command is asked for both halves: it writes in the folder, and not outside it."""
    out, probe = [], Path(cfg["work"]) / "ws" / "probe"
    def go(name, line, ok, cwd=None):
        rc, so, se, late = launch(cfg, system, line, line[0], cwd=cwd, timeout=CHECK_S)
        out.append((name, bool(not late and ok(rc, so)), f"rc={rc} late={late} {(se or so).strip()[-300:]}"))
    def plain(rc, so):
        rows = so.splitlines()
        return rc == 0 and len(rows) == 2 and rows[0] == cfg["user"] and not ADMIN_GROUPS & set(rows[1].split())
    go("runs as the Codex user", sh("id -un; id -Gn"), plain)
    go("its processes can be ended", [PKILL, "--version"], lambda rc, so: rc == 0)
    go("codex login", [cfg["codex"], "login", "status", *AUTH_FILE], lambda rc, so: rc == 0)
    go(HOST_CHECK, host_line(cfg["codex"]), lambda rc, so: rc == 0)
    for i, p in enumerate(cfg["deny"]):
        if system.exists(p): go(f"closed {i + 1}", sh(READABLE, p), lambda rc, so: rc == 1); out[-1] = (*out[-1][:2], f"{p}: {out[-1][2]}")
        else: out.append((f"closed {i + 1}", False, f"{p}: not found, so nothing was proven"))
    go("codex python", codex_cmd(cfg, ["python3", *TINY_ARGS])[0], lambda rc, so: rc == 0 and so.strip() == TINY_OUT)
    found = open_at_top(cfg, system)
    out.append(("no other open folder", found == [], "open: " + ", ".join(["not checked"] if found is None else found)))
    shutil.rmtree(probe, ignore_errors=True); probe.mkdir(parents=True)      # made by the factory, written by Codex, read by the factory: the whole hand-off
    outside = Path(system.home(cfg["user"])) / ".sbx-probe"
    try:
        rc, so, se, late = launch(cfg, system, [cfg["codex"], "sandbox", "-c", "sandbox_mode=workspace-write", "--",
                                                *sh('echo ok >probe.txt; { echo x >"$1"; } 2>/dev/null && echo OUTSIDE; true', outside)], cfg["codex"], cwd=probe, timeout=CHECK_S)
        try: wrote = (probe / "probe.txt").read_text(encoding="utf-8").strip() == "ok"
        except OSError: wrote = False
        said = f"rc={rc} late={late} {(se or so).strip()[-300:]}"
        out.append(("sandbox writes in its folder", wrote and not late, said))
        out.append(("sandbox closes the rest", wrote and not late and "OUTSIDE" not in so, said))
        if "OUTSIDE" in so: launch(cfg, system, ["/bin/rm", "-f", str(outside)], "/bin/rm", timeout=CHECK_S)
    finally: shutil.rmtree(probe, ignore_errors=True)
    return [*out, install_rules(cfg, system)]

# #6174 what a tester run needs beside a worker's things. The owner script 5755 installs Playwright and its Chromium in this folder (root's, readable by all)
BROWSER_DIR, SITE = "/opt/codex-browser", "https://oren-game.pages.dev"
NET = "sandbox_workspace_write.network_access=true"      # the tester's sandbox only: it plays the PR's preview site
BROWSER_ENV = {"NODE_PATH": f"{BROWSER_DIR}/node_modules", "PLAYWRIGHT_BROWSERS_PATH": f"{BROWSER_DIR}/browsers"}
BROWSE = ("(async () => { const b = await require('playwright').chromium.launch(); const p = await b.newPage(); await p.setContent('<b id=x>42</b>'); "
          "console.log('browser ' + await p.textContent('#x')); await b.close(); console.log('site ' + (await fetch(process.argv[1])).status); })()"
          ".catch(e => { console.error(String(e).slice(0, 300)); process.exit(1); })")

def tools(cfg, system):
    """#6174 -> [(piece, ok, detail)] as the Codex user. The browser starts inside Codex's own sandbox, as in a run."""
    if not cfg.get("linux"): return [("browser", False, "tester runs need a Linux machine")]
    out = []
    def go(line, cwd=None):
        rc, so, se, late = launch(cfg, system, line, line[0], cwd=cwd, timeout=CHECK_S)
        return (rc if not late else -1), so, (se or so).strip()[-300:]
    rc, so, said = go(["git", "--version"]); out.append(("git", rc == 0, said))
    rc, so, said = go(["node", "--version"]); v = re.match(r"v(\d+)\.", so); out.append(("node", rc == 0 and bool(v) and int(v[1]) >= 22, said))
    probe = Path(cfg["work"]) / "ws" / "probe-tools"
    shutil.rmtree(probe, ignore_errors=True); probe.mkdir(parents=True)
    try: rc, so, said = go([cfg["codex"], "sandbox", "-c", "sandbox_mode=workspace-write", "-c", NET, "--", "/usr/bin/env", *(f"{k}={v}" for k, v in BROWSER_ENV.items()), "node", "-e", BROWSE, SITE], probe)
    finally: shutil.rmtree(probe, ignore_errors=True)
    lines = so.splitlines()
    return [*out, ("browser", "browser 42" in lines, said), ("preview site", "site 200" in lines, said)]

def install_rules(cfg, system):
    """#5061 -> (name, ok, detail): the hard-stop rules (codex_task.RULES) in the Codex user's own ~/.codex/rules, written again before every run and
    compared. There, not in the task folder: a task cannot write outside its folder, so it cannot change them."""
    import codex_task
    src = Path(cfg["work"]) / "ws" / "hardstops.rules"
    src.parent.mkdir(parents=True, exist_ok=True); src.write_bytes(codex_task.rules(cfg.get("linux")).encode())
    if cfg.get("linux"):
        rc, so, se, late = launch(cfg, system, sh('d="$HOME/.codex/rules"; mkdir -p "$d" && cp "$1" "$d/hardstops.rules" && cmp -s "$1" "$d/hardstops.rules"', src), "/bin/sh", timeout=CHECK_S)
        return "the hard stops are denied by its rules", rc == 0 and not late, f"rc={rc} late={late}"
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
    linux = False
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

# ---------------------------------------------------------------- the real Linux (#5324)
class LinuxSystem(System):
    """The same on Linux. The owner's setup lets the factory's user start programs as the Codex user (sudo, no password); nothing is stored here.
    The tests replace account() and popen()."""
    linux = True
    def account(self, user):
        """-> (user number, home folder), or None when there is no such user."""
        import pwd
        try: p = pwd.getpwnam(user)
        except KeyError: return None
        return p.pw_uid, p.pw_dir

    def home(self, user):
        """The Codex user's home. Refuses a missing user, root, the factory's own user and a user with no home."""
        got = self.account(user)
        if not got: raise Refused("the Codex user of the settings does not exist on this machine (run the owner setup first)")
        if got[0] in (0, os.getuid()): raise Refused("the Codex user of the settings is root or the factory's own user: refused")
        if not os.path.isabs(got[1] or ""): raise Refused("the Codex user has no home folder")
        return got[1]

    def popen(self, argv, cwd):
        """The one place that starts a process. Its own session (no terminal of the factory) and a fixed environment, for sudo too."""
        try: return subprocess.Popen(argv, cwd=cwd, env={"PATH": LINUX_PATH, "LANG": "C.UTF-8"}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     start_new_session=True, creationflags=0)
        except OSError as e: raise Refused(f"sudo could not be started in the work folder ({type(e).__name__})")

    def run_as(self, user, password, line, app, cwd, stdin, timeout, echo=None):
        """-> (rc, out bytes, err bytes, timed_out). `env -i`: the program gets these five values and nothing else. At the end, also a normal one,
        the session of this start is ended as the Codex user (the factory's user may not signal it)."""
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
            raise Refused(f"the Codex user could not start the program: {why[-1][:200] if why else 'no answer from sudo'}")
        return (1 if p.returncode is None else p.returncode), bytes(out), bytes(err[:mark.start()] + err[mark.end():]), late

def here(os_name=None):
    """The launcher of this machine."""
    return System() if (os_name or os.name) == "nt" else LinuxSystem()

def main(argv=None, system=None, settings=None, say=print):
    ap = argparse.ArgumentParser(prog="codex_launch.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("mode", choices=("login", "logout", "check", "tools"))
    a = ap.parse_args(argv)
    system = system or here()
    try:
        cfg = load_settings(settings, system.linux)
        with one_at_a_time(system):
            if a.mode == "login": return 0 if login(cfg, system, say) == 0 else 1
            if a.mode == "logout": return 0 if logout(cfg, system) == 0 else 1
            if a.mode == "tools":
                rows = tools(cfg, system)
                for n, ok, d in rows: say(f"PASS {n}" if ok else f"FAIL {n}: {' '.join(d.split())}")
                return 0 if all(ok for _, ok, _ in rows) else 1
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

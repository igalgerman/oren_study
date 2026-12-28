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
The user, its start and the closed-folder checks are the shared safety box (safety_box.py, #6182); here is what only Codex has: its settings, login,
Python, code mode host, sandbox and rules file. Every machine call goes through System; the tests replace it. One run at a time (a lock file that the
OS frees when the process ends).
On Linux (#5324) LinuxSystem starts the program with `sudo -n -u <user>` and an empty environment: no password, so the settings need no
credential, no sandbox and no python (docs/agents/codex.md, "On Linux"). `cfg["linux"]` picks the commands; the Windows ones are untouched."""
import argparse, contextlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import localcfg, scrub
import safety_box as B
from safety_box import (ADMIN_GROUPS, CHECK_S, CMD_MAX, LINUX_PATH, PKILL, READABLE, SUDO, TOPS, WRAP, Refused, cmd_line, inside, kill_all, launch,
                        open_at_top, settle, sh, system32)      # also read as codex_launch.<name> by codex_task.py, tool_update.py and the tests

SETTINGS, LOCK, CHECK_LOG = "codex.json", "codex.lock", "codex_check.log"
NEED = ("user", "credential", "codex", "work", "sandbox", "deny")
NEED_LINUX = ("user", "codex", "work", "deny")
SANDBOX = "unelevated"               # "elevated" runs commands as machine-wide accounts that reach the owner's folders (#3742)
# always off (#3709 step 1: account connectors, plugins, browser, computer use load even without the user config); settings only add
OFF = ("apps", "plugins", "remote_plugin", "plugin_sharing", "browser_use", "browser_use_external", "computer_use", "in_app_browser",
       "skill_mcp_dependency_install", "tool_suggest", "hooks", "image_generation", "multi_agent")
LOGIN_S = 900
AUTH_FILE = ["-c", "cli_auth_credentials_store=file"]      # the login is a file of that user, so the push check can read its values

class System(B.System): harness = "Codex"
class LinuxSystem(B.LinuxSystem): harness = "Codex"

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

def one_at_a_time(system, path=None): return B.one_at_a_time(system, path or scrub.HOME / LOCK, "Codex")

def login(cfg, system, say=print):
    """Device-code login as the Codex user: its lines (address and code) are shown to the owner, nothing is kept."""
    argv = [cfg["codex"], "login", "--device-auth", *AUTH_FILE]
    rc, _, _, late = launch(cfg, system, *direct(cfg, argv), timeout=LOGIN_S, echo=say)
    return 1 if late else rc

def logout(cfg, system):
    argv = [cfg["codex"], "logout", *AUTH_FILE]
    rc, _, _, late = launch(cfg, system, *direct(cfg, argv), timeout=CHECK_S)
    return 1 if late else rc

def checks(cfg, system):
    """-> [(name, ok, detail)]. Detail never holds a secret: exit codes, the user name and Codex's own messages."""
    if cfg.get("linux"): return linux_checks(cfg, system)
    work = Path(cfg["work"])
    out = B.user_checks(cfg, system)
    def go(name, line, app, ok, timeout=CHECK_S):
        rc, so, se, late = launch(cfg, system, line, app, timeout=timeout)
        out.append((name, bool(not late and ok(rc, so)), f"rc={rc} late={late} {(se or so).strip()[-300:]}"))
    argv = [cfg["codex"], "login", "status", *AUTH_FILE]
    go("codex login", subprocess.list2cmdline(argv), cfg["codex"], lambda rc, so: rc == 0)
    py = cfg.get("python")
    if not py: out.append(("codex python", False, "python: not set in the settings (run the owner Python setup, #4149)"))
    elif not system.exists(py): out.append(("codex python", False, f"{py}: not found (run the owner Python setup, #4149)"))
    else: go("codex python", with_python(cfg, TINY), system32("cmd.exe"), lambda rc, so: rc == 0 and so.strip() == TINY_OUT)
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
    """#5324 the same questions on Linux. Codex has no line that says which sandbox a run selected here, so its own sandbox command is asked for both
    halves: it writes in the folder, and not outside it."""
    out, probe = B.user_checks(cfg, system), Path(cfg["work"]) / "ws" / "probe"
    def go(name, line, ok, cwd=None):
        rc, so, se, late = launch(cfg, system, line, line[0], cwd=cwd, timeout=CHECK_S)
        out.append((name, bool(not late and ok(rc, so)), f"rc={rc} late={late} {(se or so).strip()[-300:]}"))
    go("codex login", [cfg["codex"], "login", "status", *AUTH_FILE], lambda rc, so: rc == 0)
    go(HOST_CHECK, host_line(cfg["codex"]), lambda rc, so: rc == 0)
    go("codex python", codex_cmd(cfg, ["python3", *TINY_ARGS])[0], lambda rc, so: rc == 0 and so.strip() == TINY_OUT)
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
BROWSER_DIR = localcfg.load()["codex_browser_dir"]
NET = "sandbox_workspace_write.network_access=true"      # the tester's sandbox only: it serves and plays the PR's local preview (#6163)
BROWSER_ENV = {"NODE_PATH": f"{BROWSER_DIR}/node_modules", "PLAYWRIGHT_BROWSERS_PATH": f"{BROWSER_DIR}/browsers"}
# the preview a tester plays is its own local server (local_preview.js: http on localhost + node:sqlite), so the check serves and opens a page the same way
BROWSE = ("(async () => { require('node:sqlite'); const s = require('http').createServer((q, r) => r.end('<b id=x>42</b>')); "
          "await new Promise((ok, no) => s.once('error', no).listen(0, 'localhost', ok)); const b = await require('playwright').chromium.launch(); const p = await b.newPage(); "
          "const r = await p.goto('http://localhost:' + s.address().port); console.log('browser ' + await p.textContent('#x')); console.log('site ' + r.status()); await b.close(); s.close(); })()"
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
    try: rc, so, said = go([cfg["codex"], "sandbox", "-c", "sandbox_mode=workspace-write", "-c", NET, "--", "/usr/bin/env", *(f"{k}={v}" for k, v in BROWSER_ENV.items()), "node", "-e", BROWSE], probe)
    finally: shutil.rmtree(probe, ignore_errors=True)
    lines = so.splitlines()
    return [*out, ("browser", "browser 42" in lines, said), ("preview site", "site 200" in lines, said)]

READY = ("codex login", HOST_CHECK, "codex python")      # these say whether Codex can work, not whether it is safe: a run refuses them itself, as a login or an error

def hard_stops(system=None, settings=None):
    """#6182 the check behind harness.start: -> the names of the hard stops that do not hold, [] = all hold. No model call. Refused (Busy) = not checked."""
    system = system or here(); cfg = load_settings(settings, system.linux)
    with one_at_a_time(system): return [name for name, ok, _ in checks(cfg, system) if not ok and name not in READY]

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

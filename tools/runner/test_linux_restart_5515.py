"""#5515: Linux reboot and restart gaps: the real boot time (old locks go), a watchdog self-restart that survives its terminal,
a unit PATH from a short shell, the Claude update as the factory user. Linux only. Run: python3 tools/runner/test_linux_restart_5515.py"""
import os, stat, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5515-")
os.environ.setdefault("OREN_HOME", tempfile.mkdtemp(prefix="home-5515-"))
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
if not sys.platform.startswith("linux"): print("skipped: Linux only"); sys.exit(0)
import recover

# ---- 1. the real boot time; a lock older than it goes even when its process id is in use again
btime = int(next(l for l in Path("/proc/stat").read_text().splitlines() if l.startswith("btime ")).split()[1])
assert recover.boot_time() == btime, recover.boot_time()
runs = Path(tempfile.mkdtemp(prefix="locks-5515-"))
(runs / "watchdog.lock").write_text(f"{os.getpid()}\nwatchdog loop\n{btime - 100}")
(runs / "issue-7.lock").write_text(f"{os.getpid()}\nrun\n{time.time():.0f}")
assert recover.stale_locks(runs, lambda pid: True, recover.boot_time()) == ["watchdog.lock"] and (runs / "issue-7.lock").exists()
print("ok boot time")

# ---- 2. watchdog self-restart from a process that owns a pseudo terminal: the new one survives the old one's exit
import pty, signal
d = Path(tempfile.mkdtemp(prefix="pty-5515-")); seen = d / "new-alive"
(d / "watchdog.py").write_text(f"import sys, time\nif __name__ == '__main__':      # #5689: the old one imports this first\n    time.sleep(1.5)\n    print('new watchdog', file=sys.stderr, flush=True)\n    open({str(seen)!r}, 'w').write('alive')\n")
(d / "mainsync.py").write_text("")
OLD = f"""import os, signal, sys
from pathlib import Path
signal.signal(signal.SIGHUP, signal.SIG_DFL)
sys.path.insert(0, {str(HERE)!r})
import testguard, watchdog as W, runner as R
testguard.popen = lambda what: None      # the watchdog.py started here is the fake in {str(d)!r}
W.log = lambda m: None
R.HERE = Path({str(d)!r}); R.RUNS = Path({str(d / 'runs')!r}); R.MAIN_CHECKOUT = {str(d)!r}; R.RUNS.mkdir()
err = R.RUNS / "watchdog_restart.err"
err.write_bytes(b"old error\\n" * 200_000 + b"recent error\\n")
import journal_events; journal_events.on_restart = lambda *a: None
assert W.restart_self() is True
"""
pid, fd = pty.fork()
if pid == 0: os.execv(sys.executable, [sys.executable, "-c", OLD])
said = b""
while True:
    try: chunk = os.read(fd, 4096)
    except OSError: break      # the terminal is gone with the old watchdog
    if not chunk: break
    said += chunk
status = os.waitpid(pid, 0)[1]
os.close(fd)      # the terminal tool drops the window
assert status == 0, said.decode("utf-8", "replace")
end = time.time() + 15
while not seen.exists() and time.time() < end: time.sleep(0.05)
assert seen.exists(), "the new watchdog ended with the old one's terminal"
err = (d / "runs" / "watchdog_restart.err").read_bytes()
assert len(err) == 1024 ** 2 + len(b"new watchdog\n"), len(err)
assert err.endswith(b"recent error\nnew watchdog\n"), err[-60:]
print("ok watchdog restart")

# ---- 3. units written from a short PATH (ssh) still find claude, gh and hc
import shutil, linux_units as LU
def program(f): f.parent.mkdir(parents=True, exist_ok=True); f.write_text("#!/bin/sh\n"); f.chmod(f.stat().st_mode | stat.S_IEXEC); return f
home = Path(tempfile.mkdtemp(prefix="user-5515-")); tools = Path(tempfile.mkdtemp(prefix="opt-5515-"))
for f in (home / ".local/bin/claude", home / "bin/gh", tools / "hc"): program(f)
units = Path(tempfile.mkdtemp(prefix="units-5515-"))
LU.write(units, "factory-x", "x", sys.executable, "x.py", "OnStartupSec=1min", env={"PATH": "/usr/sbin:/sbin", "HOME": str(home)}, hc=str(tools / "hc"))
line = next(l for l in (units / "factory-x.service").read_text().splitlines() if l.startswith("Environment="))
path = line.split("PATH=", 1)[1].rstrip('"')
assert [shutil.which(n, path=path) for n in ("claude", "gh", "hc")] == [str(home / ".local/bin/claude"), str(home / "bin/gh"), str(tools / "hc")], path
assert path.split(":")[0] == str(home / ".local/bin") and "/usr/sbin:/sbin" in path, path
# the Claude folder of the user is there before the first install into it
new = Path(tempfile.mkdtemp(prefix="new-5515-"))
assert LU.user_path({"PATH": "/usr/bin", "HOME": str(new)}, hc="") == f"{new}/.local/bin:/usr/bin"
print("ok unit PATH")

# ---- 4. the Claude update as the factory user: the system folder is root's, the update goes into the user's own ~/.local
import tool_update as TU
top = Path(tempfile.mkdtemp(prefix="upd-5515-")); system = top / "system"; home = top / "home"; home.mkdir()
def script(f, body): program(f).write_text(f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\na = sys.argv[1:]\n{body}\n")
script(system / "claude", "print('1.0.0 (Claude Code)')")      # what `sudo npm install -g` of setup left
script(system / "npm", f"""if a[0] == 'view': print('1.1.0'); sys.exit(0)
if a[:3] != ['install', '-g', '--prefix'] or not a[3].startswith({str(home / '.local')!r}): print('npm error code EACCES', file=sys.stderr); sys.exit(243)
f = Path(a[3]) / 'bin' / 'claude'; f.parent.mkdir(parents=True, exist_ok=True)
f.write_text('#!/bin/sh\\necho ' + a[4].rsplit('@', 1)[1] + '\\n'); f.chmod(0o755)""")
class Idle(TU.Sys):
    def busy(self, i): return False
old = os.environ["HOME"], os.environ["PATH"]
os.environ["HOME"], os.environ["PATH"] = str(home), f"{system}:/usr/bin:/bin"
try:
    alarms = []
    st = TU.tick(time.time(), Idle(), lambda *a: alarms.append(a), lambda m: None, installs=[{"name": "owner-claude", "tool": "claude"}], state={}, force=True)
finally: os.environ["HOME"], os.environ["PATH"] = old
assert st["owner-claude"]["result"] == "updated 1.0.0 -> 1.1.0" and not alarms, (st, alarms)
print("ok claude update")

# ---- 5. the switch invokes recover in a short SSH environment
from unittest.mock import patch
import gitid, runner as R

def launched(path):
    calls = []
    with patch.dict(os.environ, {"HOME": str(home), "PATH": path}), \
         patch.object(gitid, "set_email"), patch.object(recover, "not_here", return_value=""), \
         patch.object(recover, "write_start_pack", return_value=None), \
         patch.object(R, "hc", side_effect=lambda *a, **k: (calls.append(a) or 0, "")):
        assert recover.start_control(R, "orchestrator", "") == 0
    return calls[0]

local = home / ".local/bin/claude"
assert str(local) in launched("/usr/bin:/bin"), "short SSH PATH missed the user's Claude"
assert str(local) in launched(f"{system}:{local.parent}:/usr/bin:/bin"), "system Claude shadowed the updated copy"
assert subprocess.check_output([local, "--version"], text=True).strip() == "1.1.0"
print("ok SSH Claude launch")

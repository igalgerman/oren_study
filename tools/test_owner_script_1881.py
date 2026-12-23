"""#1881: the owner script restarts watchdog, runner and Slack bridge: --check changes nothing, refuses a dirty / behind checkout or an
unidentifiable live pid (nothing changed), stops only the pid named in the state files, backs up first, prints start times after the main commit.
Run: python3 tools/test_owner_script_1881.py"""
import importlib.util, os, subprocess, sys, tempfile, time, json
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1881", HERE / "owner_scripts" / "1881_restart_all.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
def repo():
    t = Path(tempfile.mkdtemp(prefix="t1881-")); g(t, "init", "-q", "-b", "main"); g(t, "config", "user.email", "t@example.invalid"); g(t, "config", "user.name", "t")
    (t / "a.txt").write_text("1"); g(t, "add", "."); g(t, "commit", "-qm", "i"); return t, g(t, "rev-parse", "HEAD")
def snap(t): return {p.relative_to(t).as_posix(): p.read_bytes() for p in sorted(t.rglob("*")) if p.is_file() and ".git" not in p.relative_to(t).parts}
def fakeproc(script):
    """a real live process whose command line names `script` (a sleep started with the script name as an argument)."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", script])

t, head = repo(); runs = Path(tempfile.mkdtemp(prefix="runs1881-")); bk = Path(tempfile.mkdtemp(prefix="bk1881-")) / "b"
calls = []
st = lambda root, name: calls.append(("start", name)) or 4242
# nothing running + clean + at main: --check changes nothing; real run starts all three, backup made, start times after the main commit
before = snap(t)
assert S.main(check=True, root=t, runs=runs, backup_dir=bk, remote=head, starter=st) == 0 and snap(t) == before and not bk.exists() and not calls
assert S.main(root=t, runs=runs, backup_dir=bk, remote=head, starter=st, clock=lambda: time.time() + 5) == 0 and bk.is_dir()
assert [c[1] for c in calls] == ["watchdog", "runner", "slack bridge"], calls
# refusal cases change nothing
# #2432: an untracked generated tsconfig.json does not block; a tracked edit refuses and names the file
(t / "tsconfig.json").write_text("{}"); assert not S.survey(t, runs, remote=head)[0], "untracked file must not block"; (t / "tsconfig.json").unlink()
(t / "a.txt").write_text("dirty"); assert any("a.txt" in b for b in S.survey(t, runs, remote=head)[0]), "dirty names the file"
calls.clear(); assert S.main(root=t, runs=runs, backup_dir=bk.parent / "x", remote=head, starter=st) == 1 and not calls and not (bk.parent / "x").exists(), "dirty"
g(t, "checkout", "--", "a.txt")
assert S.main(root=t, runs=runs, backup_dir=bk.parent / "x", remote="f" * 40, starter=st) == 1 and not calls, "behind: origin main not in HEAD"
assert S.main(root=t, runs=runs, backup_dir=bk.parent / "x", remote="", starter=st, check=True) == 1, "origin main unreadable"
# a live pid that is NOT the named process (a plain sleep) -> cannot be identified, nothing stopped
other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
try:
    (runs / "watchdog.lock").write_text(f"{other.pid}\nwatchdog loop\n1")
    assert S.main(root=t, runs=runs, backup_dir=bk.parent / "x", remote=head, starter=st) == 1 and other.poll() is None and not calls, "unidentified pid left alone"
finally: other.kill()
# the named process: identified, stopped by pid; ONLY it (a bystander with another name survives); the new one is started
if Path("/proc/self/cmdline").exists():
    wd, by = fakeproc("watchdog.py"), fakeproc("something_else.py")
    try:
        (runs / "watchdog.lock").write_text(f"{wd.pid}\nwatchdog loop\n1"); (runs / "slack_bridge.beat").write_text(json.dumps({"pid": 99999999}))
        calls.clear(); b2 = bk.parent / "b2"
        assert S.main(check=True, root=t, runs=runs, backup_dir=b2, remote=head, starter=st) == 0 and wd.poll() is None and not b2.exists()
        def sp(pid):
            S.os.kill(pid, 15); wd.wait(timeout=10); return True      # the test is the parent, so it reaps (a zombie still counts as alive)
        assert S.main(root=t, runs=runs, backup_dir=b2, remote=head, starter=st, stopper=sp) == 0
        wd.wait(timeout=10); assert by.poll() is None, "only the named process is stopped"
        assert (b2 / "watchdog.lock").read_text().startswith(str(wd.pid)), "backup holds the old state"
        assert [c[1] for c in calls] == ["watchdog", "runner", "slack bridge"]
    finally: wd.kill(); by.kill()
# the real script: unknown flag = exit 2, --check on a fresh dirty temp repo changes nothing
r = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "1881_restart_all.py"), "--nope"], cwd=t, capture_output=True, text=True); assert r.returncode == 2 and "unknown flag" in r.stdout.lower()   # #4123: unknown flag = exit 2 even when held; #4113: 1881 is held (registry blocked): it refuses in every mode, flags included
r = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "1881_restart_all.py"), "--check"], cwd=t, capture_output=True, text=True, env={**os.environ, "RUNNER_RUNS": str(runs)})
assert r.returncode in (0, 1) and ("Nothing changed" in r.stdout or "nothing changed" in r.stdout), r.stdout + r.stderr
# Windows path (the owner's PC), walked on Linux with fake tools: --check calls NO kill and no taskkill; identify via powershell; stop = taskkill /T; start = detached flags
t2, head2 = repo(); runs2 = Path(tempfile.mkdtemp(prefix="runs1881w-")); wlog = []
(runs2 / "watchdog.lock").write_text("777\nwatchdog loop\n1"); (runs2 / "lanes.json").write_text(json.dumps({"pid": 888}))
def fake_run(cmd, timeout=30):
    wlog.append(list(cmd))
    if cmd[0] == "tasklist": return 0, "python.exe   %s Console  1  10 K" % cmd[2].split()[-1] if cmd[2].split()[-1] in ("777", "888") and not stopped else ""
    if cmd[0] == "powershell": return 0, ("C:\\py\\python.exe C:\\r\\watchdog.py\n" if "ProcessId=777" in cmd[-1] else "C:\\py\\python.exe C:\\r\\other.py\n")
    if cmd[0] == "taskkill": stopped.append(cmd); return 0, ""
    return 1, ""
stopped = []
def no_kill(*a): raise AssertionError("os.kill must never be called on Windows: " + repr(a))
old = (S.IS_NT, S._run, S.os.kill); S.IS_NT, S._run, S.os.kill = True, fake_run, no_kill
try:
    assert S.main(check=True, root=t2, runs=runs2, backup_dir=bk.parent / "w1", remote=head2, starter=st) == 1, "runner pid 888 is 'other.py': cannot be identified -> refuse"
    assert not any(c[0] == "taskkill" for c in wlog) and not (bk.parent / "w1").exists(), "--check kills nothing"
    (runs2 / "lanes.json").unlink()
    wlog.clear(); assert S.main(check=True, root=t2, runs=runs2, backup_dir=bk.parent / "w1", remote=head2, starter=st) == 0
    assert any(c[0] == "tasklist" for c in wlog) and any(c[0] == "powershell" for c in wlog) and not stopped and not (bk.parent / "w1").exists()
    calls.clear(); assert S.main(root=t2, runs=runs2, backup_dir=bk.parent / "w2", remote=head2, starter=st, stopper=lambda pid: S.stop(pid) or True) == 0
    assert stopped and stopped[0] == ["taskkill", "/F", "/T", "/PID", "777"], stopped
    seen = {}
    class FakePopen:
        pid = 5
        def __init__(self, cmd, **kw): seen.update(kw)
    op = S.subprocess.Popen; S.subprocess.Popen = FakePopen
    try: os.environ["RUNNER_RUNS"] = str(runs2); S.start(t2, "runner")
    finally: S.subprocess.Popen = op; os.environ.pop("RUNNER_RUNS", None)
    assert seen.get("creationflags") == 0x08000200 and "start_new_session" not in seen, seen
finally: S.IS_NT, S._run, S.os.kill = old
# #2432: .gitignore names the generated tsconfig files
root = HERE.parent
for f in ("tools/mods/oren-model/tsconfig.json", "tools/mods/oren-lanes/tsconfig.json"):
    assert subprocess.run(["git", "check-ignore", "-q", f], cwd=root).returncode == 0, f + " not ignored"
print("ok #1881 restart_all")

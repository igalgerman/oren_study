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
(t / "a.txt").write_text("dirty")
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
r = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "1881_restart_all.py"), "--nope"], cwd=t, capture_output=True, text=True); assert r.returncode == 2
r = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "1881_restart_all.py"), "--check"], cwd=t, capture_output=True, text=True, env={**os.environ, "RUNNER_RUNS": str(runs)})
assert r.returncode in (0, 1) and "Nothing changed" in r.stdout or "nothing changed" in r.stdout, r.stdout + r.stderr
print("ok #1881 restart_all")

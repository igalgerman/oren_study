"""#5317: a Linux machine starts the factory by itself: the user service + timer twins of the two Windows tasks (recover.py, beatcheck.py),
the .sh twins of the four .cmd launchers, and a dry run of recover.py with a fake terminal tool. No real task, unit or terminal is touched.
Run: python3 tools/runner/test_linux_start.py"""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = os.environ.get("RUNNER_RUNS") or tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(HERE))

def drive(t, args):
    """In a child process: the real recover.main() with every outside command answered here (nothing is started, no network)."""
    import localcfg, urllib.request
    localcfg.load = lambda here=None: localcfg.load_file(t / "config.toml")
    def fake(cmd, **kw):
        c = list(map(str, cmd)); me = re.split(r"[/\\\\]", c[0])[-1].removesuffix(".exe"); out = ""
        with open(t / "log", "a", encoding="utf-8") as f: f.write(json.dumps([me, *c[1:]]) + "\n")
        if me == "herdr-app": out = json.dumps({"spaces": [{"name": "sw-factory", "id": "c1"}, {"name": "sw-factory workers", "id": "w1"}]})
        elif me == "hc" and c[1] == "ls": out = '{"terminals": []}'
        elif me == "gh": out = "[]"
        return subprocess.CompletedProcess(c, 0, out, "")
    def no_net(*a, **k): raise OSError("no network in this test")
    subprocess.run, urllib.request.urlopen = fake, no_net
    import recover
    sys.argv = ["recover.py", *args]; return recover.main()

if "--drive" in sys.argv:
    k = sys.argv.index("--drive"); sys.exit(drive(Path(sys.argv[k + 1]), sys.argv[k + 2:]))

import beatcheck as B, recover as RC

class Fake:
    """The command runner of runner.py: records every command; `fail` = first words that return 1."""
    def __init__(self, fail=()): self.calls, self.fail = [], tuple(fail)
    def run(self, cmd, **kw):
        self.calls.append(list(map(str, cmd)))
        return (1, "refused") if any(" ".join(self.calls[-1]).startswith(f) for f in self.fail) else (0, "")

def key(text, k): return [l.split("=", 1)[1] for l in text.splitlines() if l.startswith(k + "=")]

# ---- 1. install: Windows as before, Linux = a user service + timer; write only; remove ----
for mod, tail in ((RC, "recover.py"), (B, "beatcheck.py")):
    f = Fake(); d = Path(tempfile.mkdtemp(prefix="units-"))
    assert mod.install(f, os_name="nt", unit_dir=d) == 0
    assert f.calls[0][:2] == ["schtasks", "/Create"] and tail in f.calls[0][-1] and not list(d.iterdir()), f.calls
    assert not any("systemctl" in c for c in f.calls)
for flags in (dict(write_only=True), dict(remove=True)):      # the new switches are Linux only: on Windows nothing runs
    f = Fake(); assert RC.install(f, os_name="nt", **flags) == 2 and B.install(f, os_name="nt", **flags) == 2 and f.calls == []

ENV = {"PATH": "/home/u/50%/bin:/usr/bin"}
for mod, unit, script, when in ((RC, "factory-recover", "recover.py", ("OnStartupSec", "1min")),      # at start, 1 min delay = ONLOGON /DELAY 0001:00
                                (B, "factory-beatcheck", "beatcheck.py", ("OnCalendar", "*:0/5"))):   # every 5 min = MINUTE /MO 5
    d = Path(tempfile.mkdtemp(prefix="units-")) / "systemd" / "user"
    f = Fake(); assert mod.install(f, os_name="posix", unit_dir=d, env=ENV, write_only=True) == 0
    assert f.calls == [], "write only switches nothing on"
    assert sorted(p.name for p in d.iterdir()) == [f"{unit}.service", f"{unit}.timer"]
    svc, tim = ((d / f"{unit}.{x}").read_bytes().decode("utf-8") for x in ("service", "timer"))
    assert "\r" not in svc + tim
    assert key(svc, "ExecStart") == [f'"{sys.executable}" "{HERE / script}"'], svc
    assert key(svc, "Type") == ["oneshot"] and key(svc, "KillMode") == ["process"], "what the job started must outlive it"
    assert key(svc, "Environment") == ['"PATH=/home/u/50%%/bin:/usr/bin"', '"TZ=Asia/Jerusalem"'], "the user's own PATH (claude, gh), % escaped; Israel time (#5688)"
    assert key(tim, when[0]) == [when[1]] and key(tim, "WantedBy") == ["timers.target"], tim
    f = Fake(); assert mod.install(f, os_name="posix", unit_dir=d, env=ENV) == 0      # again, now switched on
    assert f.calls[0] == ["systemctl", "--user", "daemon-reload"] and any(c[:3] == ["systemctl", "--user", "enable"] and c[-1] == f"{unit}.timer" for c in f.calls), f.calls
    f = Fake(fail=["systemctl --user enable"]); assert mod.install(f, os_name="posix", unit_dir=d, env=ENV) != 0
    wants = d / "timers.target.wants"; wants.mkdir(); (wants / f"{unit}.timer").symlink_to(d / f"{unit}.timer"); (d / "other.service").write_text("x")
    f = Fake(); assert mod.install(f, os_name="posix", unit_dir=d, remove=True) == 0
    assert f.calls == [["systemctl", "--user", "disable", "--now", f"{unit}.timer"], ["systemctl", "--user", "daemon-reload"]], f.calls
    assert sorted(p.name for p in d.iterdir()) == ["other.service", "timers.target.wants"] and not list(wants.iterdir()), "only our own files go"
    assert mod.install(Fake(), os_name="posix", unit_dir=d, remove=True) == 0, "nothing there: fine"
# recover starts at the next start, never at once; without lingering a user timer waits for a login, so the install turns that on too
f = Fake(); d = Path(tempfile.mkdtemp(prefix="units-")); RC.install(f, os_name="posix", unit_dir=d, env=ENV)
assert not any("--now" in c for c in f.calls) and ["loginctl", "enable-linger"] in f.calls, f.calls
f = Fake(); B.install(f, os_name="posix", unit_dir=d, env=ENV); assert any("--now" in c for c in f.calls), f.calls
f = Fake(fail=["loginctl"]); assert RC.install(f, os_name="posix", unit_dir=d, env=ENV) == 0, "said, not fatal (as the battery setting on Windows)"
print("ok install: both systems")

# ---- 2. the four launchers ----
def spy_dir():
    """A copy of the launchers next to scripts that print their arguments, plus a settings file whose terminal tool does the same."""
    t = Path(tempfile.mkdtemp(prefix="sh-")) / "a b" / "tools"; (t / "runner").mkdir(parents=True)
    for s in ("recover.sh", "orchestrator.sh", "freeze.sh", "runner/run.sh"): shutil.copy(TOOLS / s, t / s)
    for s in ("recover.py", "runner.py"): (t / "runner" / s).write_text("import json, os, sys; print(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:]]))\n", encoding="utf-8")
    shutil.copy(HERE / "localcfg.py", t / "runner")
    hc = t / "hc tool"; hc.write_text('#!/bin/sh\necho "[\\"hc\\", \\"$1\\", \\"$2\\"]"\n', encoding="utf-8", newline="\n"); hc.chmod(0o755)
    (t / "runner" / "config.toml").write_text(f'hc = "{hc.as_posix()}"\n', encoding="utf-8")
    return t
for twin in ("recover.sh", "orchestrator.sh", "freeze.sh", "runner/run.sh"):
    raw = (TOOLS / twin).read_bytes()
    assert (TOOLS / twin).with_suffix(".cmd").exists() and raw.startswith(b"#!/") and b"\r" not in raw, twin
    eol = subprocess.run(["git", "check-attr", "eol", "--", str(TOOLS / twin)], cwd=TOOLS, capture_output=True, text=True).stdout
    assert eol.strip().endswith("eol: lf"), eol
if os.name != "nt":
    t = spy_dir()
    def sh(s, *a):
        p = subprocess.run([str(t / s), *a], cwd="/", capture_output=True, text=True, timeout=30); assert p.returncode == 0, p.stderr
        return [json.loads(l) for l in p.stdout.splitlines()]
    assert sh("recover.sh", "--install", "--write-only") == [["recover.py", "--install", "--write-only"]] and sh("recover.sh") == [["recover.py"]]
    assert sh("freeze.sh", "--unfreeze", "a b") == [["runner.py", "--freeze", "--unfreeze", "a b"]]
    assert sh("runner/run.sh", "42", "--dry-run") == [["runner.py", "42", "--dry-run"]]
    assert sh("orchestrator.sh") == [["recover.py", "--open"], ["hc", "attach", "orchestrator"]]
print("ok launchers")

# ---- 3 + 4. recover.py as a whole with a fake terminal tool: the same roles as with the Windows settings, Linux command lines ----
def dry_run(linux, *args):
    """-> (the commands recover.py gave, the folder). Own home, settings, state folder and main checkout; see drive() for the fakes."""
    t = Path(tempfile.mkdtemp(prefix="dry-"))
    for d in ("bin", "main", "home", "runs"): (t / d).mkdir()
    p = t / "bin" / "claude"; p.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8"); p.chmod(0o755)      # only looked up, never run
    (t / "config.toml").write_text((HERE / "config.toml").read_text(encoding="utf-8"), encoding="utf-8")
    if linux: (t / "config.local.toml").write_text("\n".join(f'{k} = "{v}"' for k, v in dict(hc="/usr/local/bin/hc", herdr_app="/usr/local/bin/herdr-app", extra_path=t / "bin",
        main_checkout=t / "main", worktree_prefix=f"{t}/wt-", inspector_handoff=t / "INSPECTOR_HANDOFF.md", executor_queue=t / "q.md", bash="/bin/bash",
        owner_python="/usr/bin/python3", shots_dir=t / "shots", reports_dir=t / "reports", system_root="", github_app_key=t / "none.pem").items()), encoding="utf-8")
    env = {**{k: v for k, v in os.environ.items() if k not in ("XDG_CONFIG_HOME", "HERDR_CONFIG_PATH", "APPDATA")}, "HOME": str(t / "home"), "RUNNER_RUNS": str(t / "runs"),
           "PATH": f"{t / 'bin'}{os.pathsep}{os.environ['PATH']}", "OREN_NO_APP_MINT": "1"}
    p = subprocess.run([sys.executable, __file__, "--drive", str(t), *args], cwd=t, env=env, capture_output=True, text=True, timeout=50)
    assert p.returncode == 0, p.stdout + p.stderr
    return [json.loads(l) for l in (t / "log").read_text(encoding="utf-8").splitlines()], t
def started(calls):
    """-> [(role, space, argv of the program)] in start order."""
    out = []
    for c in calls:
        if c[:2] != ["hc", "run"]: continue
        i = c.index("--cwd") + 2; space = ""
        if c[i] == "--label": space = c[i + 1]; i += 2
        out.append((c[c.index("--name") + 1], space, c[i:]))
    return out
# the plan on every system: the 4 control roles, then the watchdog; only the inspector gets a tab (#5510 show_sessions), the rest run in the background
PLAN = [("orchestrator", ""), ("inbox", ""), ("inspector", "herdr.space=c1"), ("executor", ""), ("watchdog", "")]
if os.name != "nt":
    for args in ((), ("--open",)):
        calls, t = dry_run(True, *args); st = started(calls)
        assert [(r, s) for r, s, _ in st] == PLAN == [(r, s) for r, s, _ in started(dry_run(False, *args)[0])], (args, st)
        for role, _, argv in st:
            assert Path(argv[0]).is_absolute() and os.access(argv[0], os.X_OK), argv[0]
            line = "\n".join(argv)
            bad = re.search(r"\.exe\b|\.cmd\b|pythonw|creationflags|\b[A-Za-z]:[/\\]|\\\\|97254", line, re.I)
            assert not bad, f"{role}: Windows-only text in the command line: ...{line[max(0, bad.start() - 60):bad.end() + 40]}..."
        assert st[-1][2] == [sys.executable, str(HERE / "watchdog.py")], st[-1]
        assert all(a[0] == str(t / "bin" / "claude") and "--remote-control" in a for _, _, a in st[:4])
        units = t / "home" / ".config" / "systemd" / "user"
        assert (units / "factory-beatcheck.timer").exists() == (args == ()), "a full recover installs the watchdog check, as on Windows"
print("ok recover dry run")
print("test_linux_start: all ok")

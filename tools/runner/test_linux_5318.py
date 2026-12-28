"""#5318: the runner and watchdog on Linux: process checks and stops, locks, PC load, popups and sounds, the worker window, Codex off.
Real processes and /proc where the machine is Linux; the Windows branch with a fake command runner. Run: python3 tools/runner/test_linux_5318.py"""
import json, os, stat, subprocess, sys, tempfile, time, types
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5318-")
os.environ.setdefault("OREN_HOME", tempfile.mkdtemp(prefix="home-5318-"))
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import procs

LINUX = sys.platform.startswith("linux")
def until(ok, secs=10):
    end = time.time() + secs
    while time.time() < end:
        if ok(): return True
        time.sleep(0.05)
    return False
def sleeper(**k): return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **k)

# ---- 1. processes, Windows branch: tasklist / taskkill by pid only, never os.kill
class Win:
    """The os module as Windows shows it: os.kill must not be used there (it ends the process)."""
    name = "nt"
    def __getattr__(self, k):
        if k == "kill": raise AssertionError("os.kill on Windows")
        return getattr(os, k)
cmds = []
def fake_run(cmd, **k):
    cmds.append(cmd)
    if cmd[0] == "tasklist": return types.SimpleNamespace(returncode=0, stdout="python.exe   4242 Console 1 10 K\n" if "4242" in cmd[2] else "INFO: No tasks\n")
    return types.SimpleNamespace(returncode=0, stdout="")
real_os, real_run = procs.os, subprocess.run
procs.os, subprocess.run = Win(), fake_run
try:
    assert procs.alive(4242) is True and procs.alive(999) is False and procs.alive("junk") is False
    cmds.clear(); assert procs.stop(4242) is True and procs.stop(4242, tree=True) is True
    assert cmds == [["taskkill", "/F", "/PID", "4242"], ["taskkill", "/F", "/T", "/PID", "4242"]], cmds
    cmds.clear()
    for bad in (0, -1, 1, "junk", None, os.getpid()): assert procs.stop(bad) is False, bad
    assert cmds == [], "nothing is started for a bad pid or our own"
finally: procs.os, subprocess.run = real_os, real_run

if LINUX:
    # ---- 2. processes, Linux branch, with real processes
    p = sleeper()
    assert procs.alive(p.pid) and procs.alive(os.getpid())
    assert not procs.alive(0) and not procs.alive(-1) and not procs.alive("junk"), "0 and -1 mean process groups, never a process"
    row = next(r for r in procs.table() if r["pid"] == p.pid)
    assert row["ppid"] == os.getpid() and row["name"].startswith("python") and "time.sleep(60)" in row["cmd"] and row["rss"] > 0, row
    assert abs(procs.started(p.pid) - time.time()) < 30, procs.started(p.pid)
    other = sleeper()
    assert procs.stop(p.pid) and until(lambda: not procs.alive(p.pid)), "an ended child nobody waited for (a zombie) is dead"
    assert p.returncode is None and other.poll() is None and procs.alive(other.pid), "only the given pid is stopped"
    p.wait(); assert procs.stop(p.pid) is False and procs.started(p.pid) is None, "already gone: said, not raised"
    # tree: the children go too, a child that was detached (own session) stays
    code = ("import subprocess, sys, time\nc = [sys.executable, '-c', 'import time; time.sleep(60)']\n"
            "a = subprocess.Popen(c); b = subprocess.Popen(c, start_new_session=True)\nprint(a.pid, b.pid, flush=True); time.sleep(60)")
    top = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    kid, detached = map(int, top.stdout.readline().split())
    assert procs.stop(top.pid, tree=True) and until(lambda: not procs.alive(top.pid) and not procs.alive(kid)), "the tree is stopped"
    assert procs.alive(detached), "a detached process is not part of the tree"
    procs.stop(detached); top.wait(); procs.stop(other.pid); other.wait()

    # ---- 3. every caller uses it: a zombie holder frees the lock, the lane, the core wait
    import credit_lane, lane_count, lanes, remote, runner as R, slack_io, sos, watchdog as W
    R.RUNS.mkdir(parents=True, exist_ok=True)
    z = sleeper(); (R.RUNS / "7").mkdir()
    (R.RUNS / "issue-7.lock").write_text(f"{z.pid}\nrun\n{time.time():.0f}"); (R.RUNS / "7" / "core_wait").write_text(str(z.pid))
    (R.RUNS / "credit-review.lock").write_text(f"{z.pid}\nreview #7\n")
    checks = {"runner": lambda: R.pid_alive(z.pid), "lanes": lambda: lanes._alive(z.pid), "lane_count": lambda: lane_count.run_alive(R.RUNS, 7),
              "remote": lambda: remote.waiting_core(7, R.RUNS), "lock": lambda: R.FileLock("issue-7").held_by_other(),
              "credit_lane": lambda: credit_lane.holder(R.RUNS) == 7}
    for k, f in checks.items(): assert f(), f"{k}: live"
    try: R.FileLock("issue-7").__enter__(); raise SystemExit("a held lock was taken")
    except R.Blocked: pass
    sos.kill(z.pid); assert until(lambda: not procs.alive(z.pid))
    for k, f in checks.items(): assert not f(), f"{k}: an ended process still counts as live"
    with R.FileLock("issue-7") as lk: assert lk.info()[0] == os.getpid(), "a stale lock is taken over"
    assert not (R.RUNS / "issue-7.lock").exists(); z.wait()
    for name, stop in (("watchdog", lambda pid: W._kill_pid(pid)), ("slack", lambda pid: slack_io.stop({"pid": pid}))):
        q = sleeper(); stop(q.pid); assert until(lambda: not procs.alive(q.pid)), name; q.wait()

    # ---- 4. the PC load reading: no PowerShell, no extra package
    import pcload
    def no_cmd(*a, **k): raise AssertionError(f"a command was started: {a}")
    subprocess.run = no_cmd; sys.modules["psutil"] = None
    try: s = pcload.collect()
    finally: subprocess.run = real_run; sys.modules.pop("psutil", None)
    assert s and 0 <= s["cpu"] <= 100 and 0 < s["ram_free"] < 100 and s["ram_total"] > s["ram_avail"] > 2 ** 20, s
    assert any(x["pid"] == os.getpid() and pcload.kind(x["name"]) == "python" for x in s["procs"]), "our own python is counted"
    d = tempfile.mkdtemp(prefix="pc-5318-")
    pcload.tick([], lambda m: None, lambda m: None, runs=d, st={}, sample=s); assert pcload.load(d)["text"].startswith("PC: CPU ")
    # Linux cuts a process name to 15 letters: the full name comes from the command line
    exe = Path(tempfile.mkdtemp(prefix="chrome-5318-")) / "chrome-headless-shell"
    exe.symlink_to(sys.executable); c = subprocess.Popen([str(exe), "-c", "import time; time.sleep(60)"])      # not a copy of `sleep`: on newer Ubuntu that is one program for all coreutils and refuses another name
    assert until(lambda: pcload.counts(procs.table())["chrome-headless-shell"] >= 1); c.kill(); c.wait()

    # ---- 5. the inspector check walks the real parent chain
    import qwin
    assert qwin.chain_pids()[:2] == [os.getpid(), os.getppid()], qwin.chain_pids()

# ---- 6. no desktop: popups and sounds do nothing and log ONE line
import quiet, sounds, recover, runner as R, watchdog as W
assert quiet.has_desktop({}, "nt") and not quiet.has_desktop({}, "posix", "linux") and quiet.has_desktop({}, "posix", "darwin")
assert quiet.has_desktop({"DISPLAY": ":0"}, "posix", "linux") and quiet.has_desktop({"WAYLAND_DISPLAY": "wayland-0"}, "posix", "linux")
real_has, real_rrun, real_app, real_log = quiet.has_desktop, R.run, R.HERDR_APP, W.log
said, ran = [], []
cfgfile = Path(tempfile.mkdtemp()) / "config.toml"; os.environ["HERDR_CONFIG_PATH"] = str(cfgfile)
try:
    quiet.has_desktop = lambda *a, **k: False; quiet._said.clear()
    R.run, R.HERDR_APP, W.log = (lambda c, **k: (ran.append(c), (0, ""))[1]), sys.executable, said.append
    for _ in range(3): W.pin({"address": "t:1"}, True)
    assert ran == [] and len(said) == 1 and "no desktop" in said[0], (ran, said)
    out = []
    for _ in range(2): assert sounds.apply(log=out.append) is False
    assert not cfgfile.exists() and len(out) == 1 and "no desktop" in out[0], out
    quiet.has_desktop = lambda *a, **k: True
    W.pin({"address": "t:1"}, True); assert len(ran) == 1 and "terminal.pin" in ran[0]
    assert sounds.apply(log=out.append) is True and cfgfile.exists() and len(out) == 1
finally:
    quiet.has_desktop, R.run, R.HERDR_APP, W.log = real_has, real_rrun, real_app, real_log; os.environ.pop("HERDR_CONFIG_PATH")

# ---- 7. a local worker window: the command line runs as it is on Linux (a fake terminal tool starts its program, a fake claude writes its argv)
if LINUX:
    b = Path(tempfile.mkdtemp(prefix="bin 5318-")); seen = b / "argv.json"
    def script(name, body): f = b / name; f.write_text(f"#!{sys.executable}\nimport json, os, subprocess, sys\n{body}\n"); f.chmod(f.stat().st_mode | stat.S_IEXEC); return str(f)
    script("claude", f"json.dump({{'argv': sys.argv[1:], 'cwd': os.getcwd(), 'path': os.environ['PATH']}}, open({str(seen)!r}, 'w'))")
    hc = script("hc", f"""a = sys.argv[1:]
if a[0] == 'run':
    one = {{'--bg', '--outlive-parent', '--no-notify', '--no-parent'}}; i = 1; opt = {{}}
    while a[i].startswith('--'):
        if a[i] in one: i += 1
        else: opt[a[i]] = a[i + 1]; i += 2
    sys.exit(subprocess.run(a[i:], cwd=opt['--cwd']).returncode)
if a[0] == 'read': print('RESULT: DONE https://x/pull/1')
if a[0] in ('get', 'wait'): print(json.dumps({{'state': 'finished' if os.path.exists({str(seen)!r}) else 'none', 'status': 'done'}}))""")
    keep = {k: getattr(R, k) for k in ("HC", "BASH", "USE_HERDR", "_SPACE")}; extra, path = R.CFG["extra_path"], os.environ["PATH"]
    wt = tempfile.mkdtemp(prefix="wt 5318-")
    try:
        R.HC, R.BASH, R.USE_HERDR, R._SPACE = hc, "/bin/bash", True, ""; R.CFG["extra_path"] = str(b); os.environ["PATH"] = f"{b}:{path}"
        import testguard; hold = testguard.run; testguard.run = lambda w: None      # the hc here is the fake above
        prompt = "Fix #7: it's \"quoted\" $HOME & done"
        try: screen, last = R.agent("issue-7", prompt, wt, ["Read", "Edit"], str(R.RUNS / "7" / "w.log"), "RESULT:", 7, "worker")
        finally: testguard.run = hold
    finally:
        for k, v in keep.items(): setattr(R, k, v)
        R.CFG["extra_path"] = extra; os.environ["PATH"] = path
    got = json.loads(seen.read_text())
    assert last.startswith("RESULT: DONE") and os.path.realpath(got["cwd"]) == os.path.realpath(wt) and got["path"].split(":")[0] == str(b), got
    assert got["argv"][0] == "--model" and got["argv"][-2:] == ["--", R.argv_prompt("issue-7", prompt + R.INTERACTIVE_NOTE)], got["argv"][-2:]
    note = got["argv"][-1].removeprefix("Read ").removesuffix(" and follow it exactly."); assert prompt in Path(note).read_text(encoding="utf-8"), "the window's prompt file holds the whole prompt"
    assert not any(x.lower().endswith((".exe", ".cmd")) for x in R.worker_run_cmd("w", wt, 7, "worker")[1:] + [R.pythonw()]), "no Windows program in it"

# ---- 8. Codex is off on Linux while its settings file is missing (#5324): no pick, no reading, no run, no alarm (with the file: test_codex_linux.py)
os.environ["CODEX_SETTINGS"] = str(Path(tempfile.mkdtemp()) / "none.json")
import codex_auto, providers as P, tool_update as TU
conf = {"providers": {"codex": {"enabled": True, "local": True}, "claude": {"enabled": True, "online": True}}}
off = P.for_machine(conf, "posix")
assert off["providers"]["codex"]["enabled"] is False and off["providers"]["claude"]["enabled"] is True and conf["providers"]["codex"]["enabled"] is True
assert P.for_machine(conf, "nt") == conf and P.for_machine({}, "posix") == {}
inst = Path(tempfile.mkdtemp()) / "i.json"
inst.write_text(json.dumps([{"name": "codex (its user)", "tool": "codex", "codex_user": True}, {"name": "claude", "tool": "claude"}]))
assert [i["name"] for i in TU.load_installs(inst, "posix")] == ["claude"] and len(TU.load_installs(inst, "nt")) == 2, "its update check never alarms"
if os.name != "nt":
    assert R.CFG["providers"]["codex"]["enabled"] is False and P.cfg()["providers"]["codex"]["enabled"] is False
    assert P.gated(R.CFG) == {} and not any(e["provider"] == "codex" for e in P.entries(R.CFG))
    ap = Path(tempfile.mkdtemp()); (ap / ".runs" / "codex").mkdir(parents=True); (ap / ".runs" / "codex" / "approved-5.json").write_text("{}")
    here, codex_auto.HERE = codex_auto.HERE, ap
    try: assert codex_auto.run_tick() == [] and not (ap / ".runs" / "codex" / "auto.lock").exists(), "an approved task moved from the PC starts nothing"
    finally: codex_auto.HERE = here
print("ok #5318 linux")

"""#5638: a slow / abandoned watchdog step line says where the time went: seconds and count per kind (gh, git fetch, other git, hc, http, lock), and own code.
Run: python3 tools/runner/test_5638_step_breakdown.py"""
import os, re, sys, tempfile, threading, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R, ghcache as G, pr_list, credit_cap, remote as M

lines = []
W.log = lines.append
W.STEP_SLOW_S = 0.0

def part(line, kind):
    m = re.search(r"[:,] " + kind + r" (\d+\.\d) s \((\d+)\)", line)
    assert m, (kind, line)
    return float(m[1]), int(m[2])

def step_line(name, fn, **k):
    lines.clear(); W.step(name, fn, **k)
    got = [x for x in lines if x.startswith(f"step {name} ")]
    assert got, lines
    return got[0]

def own(line):
    m = re.search(r"own code (\d+\.\d) s", line)
    assert m, line
    return float(m[1])

# the command's kind, from its full argv
assert G.kind_of(["gh", "api", "x"]) == "gh"
assert G.kind_of(["/usr/bin/git", "-C", "/x", "fetch", "-q"]) == "git fetch"
assert G.kind_of(["git", "-c", "a=b", "status"]) == "other git"
assert G.kind_of(["/opt/h/herdr", "ls"], hc="/opt/h/herdr") == "hc"
assert G.kind_of(["claude", "-p"]) == ""

# 1. a slow step: seconds and count per kind; the rest is own code
def slow():
    for label in ("gh api a", "gh api b", "git fetch -q", "git status", "http GET x", "lock recover"):
        with G.waiting(label): time.sleep(0.1)
    with G.waiting("hc ls", kind="hc"): time.sleep(0.1)
    time.sleep(0.3)
line = step_line("slow_one", slow)
for kind, n in (("gh", 2), ("git fetch", 1), ("other git", 1), ("hc", 1), ("http", 1), ("lock", 1)):
    s, got = part(line, kind)
    assert got == n and n * 0.09 <= s < n * 0.1 + 0.25, (kind, s, got, line)
assert 0.25 <= own(line) < 0.7, line

# 2. abandoned mid-call: the still-running call counts in its kind
gate = threading.Event()
def stuck():
    with G.waiting("git fetch -q origin"): gate.wait(10)
line = step_line("stuck_one", stuck, limit=0.5)
assert "abandoned" in line, line
s, n = part(line, "git fetch")
assert n == 1 and s >= 0.4, line
assert own(line) < 0.3, line
gate.set(); W._abandoned.pop("stuck_one")[0].join(5)

# 3. the step's own threads count in that step, never in another one. Two steps run side by side.
def call(label):
    with G.waiting(label): time.sleep(0.1)
def threaded():
    ts = [threading.Thread(target=G.carry(call), args=("http GET y",)) for _ in range(3)]
    for t in ts: t.start()
    for t in ts: t.join()
    time.sleep(0.2)
def other():
    time.sleep(0.05)
    with G.waiting("gh api z"): time.sleep(0.4)
lines.clear()
a = threading.Thread(target=W.step, args=("threaded", threaded)); b = threading.Thread(target=W.step, args=("other", other))
a.start(); b.start(); a.join(); b.join()
la = next(x for x in lines if x.startswith("step threaded ")); lb = next(x for x in lines if x.startswith("step other "))
assert part(la, "http")[1] == 3 and part(la, "gh")[1] == 0, la
assert part(lb, "gh")[1] == 1 and part(lb, "http")[1] == 0, lb
assert own(la) >= 0.15, la          # calls side by side count their wall time once

# the PR readers' pool threads (pr_list) carry the step's counters
def pooled():
    install = pr_list._context()
    def one():
        install()
        with G.waiting("gh pr view 1"): pass
    t = threading.Thread(target=one); t.start(); t.join()
assert part(step_line("pooled", pooled), "gh")[1] == 1

# real waiting places: a held FileLock and the credit cap's lock
def filelock():
    (R.RUNS / "t5638.lock").parent.mkdir(parents=True, exist_ok=True)
    (R.RUNS / "t5638.lock").write_text(f"{os.getpid()}\n\n0")
    real = R.time.sleep
    R.time.sleep = lambda s: (R.RUNS / "t5638.lock").unlink()
    try:
        with R.FileLock("t5638", wait=True): pass
    finally: R.time.sleep = real
assert part(step_line("filelock", filelock), "lock")[1] == 1

def capped():
    (R.RUNS / "credit_cap.lock").write_text("")
    t = threading.Timer(0.2, (R.RUNS / "credit_cap.lock").unlink); t.start()
    with credit_cap._Lock(R.RUNS): pass
s, n = part(step_line("capped", capped), "lock")
assert n == 1 and s >= 0.15, (s, n)

# runner.run names the kind from the whole argv (git -C <dir> fetch)
def real_run(): R.run(["git", "-C", str(R.ROOT), "--version"])
assert part(step_line("real_run", real_run), "other git")[1] == 1

# remote.sh (watchdog's cloud list and comment reads) times its gh calls too
def remote_sh():
    real = M.subprocess.run
    def stub(cmd, **k):
        time.sleep(0.2)
        return M.subprocess.CompletedProcess(cmd, 0, "[]", "")
    M.subprocess.run = stub
    try: assert M.sh(["gh", "api", "repos/x/y/t5638"])[0] == 0
    finally: M.subprocess.run = real
line = step_line("remote_sh", remote_sh)
s, n = part(line, "gh")
assert n == 1 and s >= 0.19, line

print("ok #5638 step lines: time per kind")

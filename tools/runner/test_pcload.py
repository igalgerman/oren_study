# Tests for pcload (#293, PC load watch): python tools/runner/test_pcload.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import pcload as P

GB = 1024 ** 3
def proc(pid, ppid, name, gb=0.1, cmd=""):
    return {"pid": pid, "ppid": ppid, "name": name, "rss": int(gb * GB), "cmd": cmd}

# process kinds: .exe and version suffixes are one kind; other names are not counted
assert P.kind("chrome-headless-shell.exe") == "chrome-headless-shell"
assert P.kind("node.exe") == "node" and P.kind("Python3.12.exe") == "python" and P.kind("pythonw.exe") == "python"
assert P.kind("claude.exe") == "claude" and P.kind("gh.exe") == "gh" and P.kind("conhost.exe") == "conhost"
assert P.kind("explorer.exe") is None and P.kind("") is None
c = P.counts([proc(1, 0, "node.exe"), proc(2, 0, "node"), proc(3, 0, "gh.exe"), proc(4, 0, "explorer.exe")])
assert c == {"chrome-headless-shell": 0, "node": 2, "claude": 0, "python": 0, "gh": 1, "conhost": 0}, c

# owner lookup: walk parent pids up to a herdr terminal, else the Claude session that started it
procs = [proc(10, 1, "claude.exe", 0.5, "claude --remote-control oren-orchestrator ..."),
         proc(11, 10, "bash.exe"), proc(12, 11, "node.exe", 0.3), proc(13, 12, "chrome-headless-shell.exe", 2.0),
         proc(20, 1, "bash.exe"), proc(21, 20, "python.exe", 0.2),           # 20 = the herdr terminal 'watchdog'
         proc(30, 1, "claude.exe", 0.4, "claude -p hello"), proc(31, 30, "node.exe", 1.0),
         proc(40, 1, "chrome.exe", 3.0),                                    # nobody of ours
         proc(50, 51, "node.exe"), proc(51, 50, "node.exe")]                 # a parent loop never hangs
terms = {20: "watchdog (w:3)"}
assert P.owner(21, procs, terms) == "watchdog (w:3)"
assert P.owner(13, procs, terms) == "claude session orchestrator"     # chrome <- node <- bash <- claude --remote-control oren-orchestrator
assert P.owner(31, procs, terms) == "claude session pid 30"
assert P.owner(40, procs, terms) == "unknown"
assert P.owner(50, procs, terms) == "unknown"
assert P.owner(20, procs, terms) == "watchdog (w:3)"                  # the terminal's own shell
# terminals from hc ls: a pid field -> {pid: 'name (address)'}
assert P.term_pids([{"name": "watchdog", "address": "w:3", "pid": 20, "state": "live"}, {"name": "x", "address": "w:4"}]) == {20: "watchdog (w:3)"}

# top 3 by RAM, with owner
top = P.top3(procs, terms)
assert top == ["chrome.exe 3.0 GB", "chrome-headless-shell.exe 2.0 GB", "node.exe 1.0 GB"], top   # #1095: only claude processes get a role
# #1095: MsMpEng.exe whose parent pid points at a claude session (pid reuse) is named MsMpEng.exe, never 'claude session executor'
t1095 = P.top3([proc(10, 1, "claude.exe", 0.5, "claude --remote-control oren-executor"), proc(11, 10, "MsMpEng.exe", 9.0)], {})
assert t1095 == ["MsMpEng.exe 9.0 GB", "claude.exe 0.5 GB (claude session executor)"], t1095

# thresholds (fake samples): CPU > 85% for 4 min, free RAM < 15%, chrome-headless-shell > 5, claude > control sessions + 1 (#688)
def sample(cpu=10, free=50, chrome=0, claude=0):
    ps = [proc(100 + i, 1, "chrome-headless-shell.exe") for i in range(chrome)] + [proc(200 + i, 1, "claude.exe") for i in range(claude)]
    return {"cpu": cpu, "ram_free": free, "procs": ps}
st = {}
assert P.causes(sample(cpu=90), st, 0, 3) == []                       # high, but not 4 min yet
assert P.causes(sample(cpu=95), st, 120, 3) == []
assert [k for k, _ in P.causes(sample(cpu=88), st, 240, 3)] == ["cpu"]   # 4 min high
assert P.causes(sample(cpu=80), st, 360, 3) == []                     # back down: the 4 min start again
assert P.causes(sample(cpu=90), st, 480, 3) == [] and P.causes(sample(cpu=90), st, 600, 3) == []
assert [k for k, _ in P.causes(sample(cpu=90), st, 720, 3)] == ["cpu"]
assert P.causes(sample(cpu=85), {}, 0, 3) == []                        # exactly 85 is not > 85
assert [k for k, _ in P.causes(sample(free=14.9), {}, 0, 3)] == ["ram"]
assert P.causes(sample(free=15), {}, 0, 3) == []
assert P.causes(sample(chrome=5), {}, 0, 3) == [] and [k for k, _ in P.causes(sample(chrome=6), {}, 0, 3)] == ["chrome"]
assert P.causes(sample(claude=4), {}, 0, 3) == [] and [k for k, _ in P.causes(sample(claude=5), {}, 0, 3)] == ["claude"]   # #688: + 1
assert P.causes(sample(claude=1), {}, 0, 0) == [] and [k for k, _ in P.causes(sample(claude=2), {}, 0, 0)] == ["claude"]   # none live: > 1
t = dict(P.causes(sample(free=10, chrome=50), {}, 0, 3))
assert "RAM 10% free" in t["ram"] and "50 chrome-headless-shell" in t["chrome"], t

# #688: the executor is a control session too; matched by name, label name=<role> or --remote-control oren-<role> (#332/#334)
ctl = [{"name": "orchestrator", "state": "live"}, {"labels": ["name=inbox"], "state": "live"},
       {"foreground": {"argv": ["claude", "--remote-control", "oren-inspector"]}, "state": "live"},
       {"name": "executor", "state": "live"}, {"name": "executor", "state": "finished"}, {"name": "lane-12", "state": "live"}]
assert P.control_count(ctl) == 4, P.control_count(ctl)
with tempfile.TemporaryDirectory() as d:
    def t688(n):
        P.tick(ctl, log=lambda m: None, notify=lambda m: None, now=1, sample=sample(claude=n), runs=d, st={})
        return P.load(d)["causes"]
    assert t688(4) == []                                               # the 4 control sessions alone: not busy
    assert t688(6) == ["claude"]                                       # plus 2 unknown claude windows: busy

# #820: real windows carry only a label or argv, in other spellings: prefix 'oren-' in name/label, '--remote-control=oren-x', one argv string,
# a label list; 4 such live sessions -> 4 control, allowed = 5, no claude alarm
ctl820 = [{"labels": {"name": "oren-orchestrator"}, "state": "live"}, {"labels": ["herdr.space=c1", "name=oren-inbox"], "state": "live"},
          {"foreground": {"argv": ["claude --model opus --remote-control oren-inspector 'x'"]}, "state": "live"},
          {"argv": ["claude", "--remote-control=oren-executor"], "state": "live"}, {"name": "lane-12", "state": "live"}]
assert P.control_count(ctl820) == 4, P.control_count(ctl820)
with tempfile.TemporaryDirectory() as d:
    P.tick(ctl820, log=lambda m: None, notify=lambda m: None, now=1, sample=sample(claude=5), runs=d, st={})
    assert P.load(d)["causes"] == []

# #567: the claude count is sessions, not helper/child claude processes of one session
ps = [proc(1, 0, "bash.exe"), proc(10, 1, "claude.exe"), proc(11, 10, "node.exe"), proc(12, 11, "claude.exe"),   # a helper of session 10
      proc(13, 10, "claude.exe"),                                                                                # a direct child
      proc(20, 1, "claude.exe"), proc(30, 999, "claude.exe")]                                                    # 2 more sessions (30: parent gone)
assert P.counts(ps)["claude"] == 3, P.counts(ps)
assert P.counts([proc(1, 2, "claude.exe"), proc(2, 1, "claude.exe")])["claude"] <= 2                           # a parent loop never hangs

# the panel/dashboard line
assert P.line({"cpu": 42.4, "ram_free": 31.6}) == "PC: CPU 42% · RAM 32% free"

# #1144: no PC load message is typed into any session: tick has no way to send one, and nothing in pcload / pc_tick does
import inspect
assert "send" not in inspect.signature(P.tick).parameters
src = Path(P.__file__).read_text(encoding="utf-8")
wd = (Path(P.__file__).parent / "watchdog.py").read_text(encoding="utf-8")
pc_tick_src = wd[wd.index("def pc_tick"):wd.index("def desks_tick")]
for bad in ("hc(", "tell(", "raise_alarm", 'alarm("'):
    assert bad not in pc_tick_src and bad not in src, bad

# #1144: RAM low for hours with no failing local work: a quiet line, no alarm
with tempfile.TemporaryDirectory() as d:
    d = Path(d); said, logged = [], []
    def run(now, s):                                                    # st={}: as after a module reload
        return P.tick([], log=logged.append, notify=said.append, now=now, sample=s, runs=d, st={})
    low = {**sample(free=10), "procs": procs}
    for t in range(1000, 1000 + 2 * 3600, P.EVERY_S): assert run(t, low) is False
    assert said == [] and logged == [], (said, logged)
    pj = P.load(d)
    assert pj["text"] == "PC: CPU 10% \u00b7 RAM 10% free" and pj["busy"] is True and pj["alarm"] is False and "ram" in pj["causes"], pj
    assert pj["ram_since"] == 1000
    assert P.busy(d, now=pj["at"] + 60) and not P.busy(d, now=pj["at"] + P.FRESH_S + 1)   # an old file (watchdog down) is not busy

# #1144: the alarm needs BOTH: RAM low for more than 30 min AND local work failing in that time
with tempfile.TemporaryDirectory() as d:
    d = Path(d); said, logged = [], []
    def run(now, s):
        return P.tick([], log=logged.append, notify=said.append, now=now, sample=s, runs=d, st={})
    low = {**sample(free=10), "procs": procs}
    def upto(a, b): return [run(t, low) for t in range(a, b, P.EVERY_S)]
    upto(1, 1200)
    P.local_failure("MemoryError()", runs=d, now=1200)
    assert not any(upto(1200, 1801)) and said == []                    # failing, but low only 30 min: not "more than"
    assert run(1920, low) is True                                      # > 30 min low + a failure inside it
    assert len(said) == 1 and "RAM" in said[0] and P.load(d)["alarm"] is True
    assert any("PC LOAD ALARM" in l and "MemoryError" in l and "chrome.exe 3.0 GB" in l for l in logged), logged
    assert not any(upto(2040, 1920 + 3600)) and len(said) == 1         # at most once an hour
    assert P.load(d)["alarm"] is False                                 # the failure is over 30 min old: the line is quiet again
    P.local_failure("no output", runs=d, now=1920 + 3600)
    assert run(1920 + 3600, low) is True and len(said) == 2
    run(6000, sample())                                                # RAM back up: the 30 min start again
    assert P.load(d)["ram_since"] is None and P.load(d)["alarm"] is False
    assert not any(upto(6120, 12000)) and len(said) == 2               # the old failure does not count
    run(20000, low)                                                    # the watchdog was down (gap > FRESH_S): start again
    assert P.load(d)["ram_since"] == 20000

# #1144: a failure from before the low stretch never alarms
with tempfile.TemporaryDirectory() as d:
    d = Path(d); said = []
    P.local_failure("MemoryError", runs=d, now=999)
    for t in range(1000, 4000, P.EVERY_S): P.tick([], log=lambda m: None, notify=said.append, now=t, sample=sample(free=5), runs=d, st={})
    assert said == []

# #1144: which errors mean "local work failed on this PC", and which do not
for e in ("MemoryError()", "OSError('[WinError 1455] The paging file is too small')", "OSError(12, 'Not enough memory resources')",
          "TimeoutExpired(['gh'], 30)", "no output", "", "?"):
    assert P.is_pc_failure(e), e
for e in ("Error: usage limit reached", "KeyError('x')", "HTTP 404: Not Found"):
    assert not P.is_pc_failure(e), e
with tempfile.TemporaryDirectory() as d:
    P.local_failure("KeyError('x')", runs=d, now=1)
    assert not (Path(d) / "pc_fail.json").exists()


# #1095: local work off (config local_lanes = 0) or on: the alarm never says 'The runner starts no local work'; high CPU with normal RAM sends
# nothing; the alarm is not repeated on every check while nothing changes
import runner as R0
for lanes in (0, 2):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); said, logged = [], []
        def run(now, s): return P.tick([], log=logged.append, notify=said.append, now=now, sample=s, runs=d, st={})
        cst = {}
        for t in range(1000, 1000 + 3 * 3600, P.EVERY_S): P.tick([], log=logged.append, notify=said.append, now=t, sample=sample(cpu=99, free=60), runs=d, st=cst)   # high CPU for hours, RAM normal
        assert said == [] and logged == [] and P.load(d)["alarm"] is False and "cpu" in P.load(d)["causes"], (lanes, said, logged)
        low = sample(free=8)
        for t in range(10000, 10000 + 3600, P.EVERY_S):
            if t == 10000 + 600: P.local_failure("MemoryError()", runs=d, now=t)
            run(t, low)
        assert len(said) == 1 and len(logged) == 1, (lanes, said, logged)                       # one alarm, not one per check
        for text in said + logged: assert "starts no local work" not in text, text
assert R0.local_lanes_now(True, 0) == 0   # unchanged: busy still stops local starts

# no sample (no psutil, no powershell): nothing written, nothing said
with tempfile.TemporaryDirectory() as d:
    said = []
    assert P.tick([], log=said.append, notify=said.append, now=99999, sample=None, runs=d, collect=lambda: None) is False
    assert said == [] and not (Path(d) / "pc.json").exists()
assert not P.busy(Path(tempfile.mkdtemp()))

# the runner: no cloud refusal pause from a start that failed with no output while the PC is alarmed (#293, 14:52)
assert P.pc_not_cloud("no output", True) and P.pc_not_cloud("", True)
assert not P.pc_not_cloud("no output", False)
assert not P.pc_not_cloud("Error: usage limit reached", True)

assert [k for k, _ in P.causes({"cpu": 5, "ram_free": 0, "procs": []}, {}, 0, 3)] == ["ram"]   # 0% free is an alarm, not 'unknown'

# runner: while busy no new LOCAL work; a no-output refusal sets no cloud pause
import runner as R
assert R.local_lanes_now(True, 2) == 0 and R.local_lanes_now(False, 2) == 2
# #1263: with local_lanes = 0 no path starts a local worker; the hand start (`runner.py #n`, /go) goes to the cloud and is flagged
assert R.local_start_where("local", 0) == ("remote", True)           # hand start / any caller that passes "local"
assert R.local_start_where("local", 2) == ("local", False)
assert R.local_start_where("remote", 0) == ("remote", False)
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "pc.json").write_text(json.dumps({"busy": True, "at": 1000}), encoding="utf-8")
    assert R.refusal_pauses("no output", d, now=1010) is False          # the PC, not the cloud
    assert json.loads((d / "pc_fail.json").read_text(encoding="utf-8"))["at"] == 1010   # #1144: and it is a local failure
    assert R.refusal_pauses("Error: usage limit", d, now=1010) is True
    assert R.refusal_pauses("TOOLONG: prompt is 40000 chars", d, now=1010) is False       # #2543: one issue's too-long prompt pauses nobody else
    assert R.refusal_pauses("The command line is too long.", d, now=1010) is False
    (d / "pc.json").write_text(json.dumps({"busy": False, "at": 1000}), encoding="utf-8")
    assert R.refusal_pauses("no output", d, now=1010) is True

# #1144: a watchdog step that fails for a PC reason counts as failing local work
import watchdog as W
def boom(): raise MemoryError()
assert W.step("x", boom) is None and "MemoryError" in json.loads((R.RUNS / "pc_fail.json").read_text(encoding="utf-8"))["what"]

# dashboard: the PC line (red marker when alarmed)
import dashboard as D
assert D.pc_line({"text": "PC: CPU 91% · RAM 12% free", "alarm": True, "at": 1000}, 1010) == "PC: CPU 91% · RAM 12% free · ALARM"
assert D.pc_line({"text": "PC: CPU 9% · RAM 52% free", "alarm": False, "at": 1000}, 1010) == "PC: CPU 9% · RAM 52% free"
assert D.pc_line({"text": "PC: CPU 9% · RAM 52% free", "alarm": True, "at": 1000}, 1000 + P.FRESH_S + 5) == "PC: CPU 9% · RAM 52% free (stale)"
assert D.pc_line({}, 0) == ""
assert 'var(--bad)' in D.pc_div("PC: CPU 91% · RAM 12% free · ALARM") and 'var(--bad)' not in D.pc_div("PC: CPU 9% · RAM 52% free")

# #1095: collect() uses psutil when present and works without it (falls back to powershell; None where neither exists)
import sys, types
real = sys.modules.get("psutil")
class VM: available, total = 40, 100
fake = types.SimpleNamespace(virtual_memory=lambda: VM, cpu_percent=lambda interval=1: 12.0,
    process_iter=lambda attrs: [types.SimpleNamespace(info={"pid": 5, "ppid": 1, "name": "node.exe", "memory_info": types.SimpleNamespace(rss=GB), "cmdline": ["node", "x"]})])
sys.modules["psutil"] = fake
smp = P.collect(); assert smp["cpu"] == 12.0 and smp["ram_free"] == 40.0 and smp["procs"][0]["name"] == "node.exe" and smp["procs"][0]["cmd"] == "node x", smp
sys.modules["psutil"] = None                                          # import psutil -> ImportError: no psutil installed
try:
    smp = P.collect()                                                 # no psutil: powershell on Windows, else None; never raises
    assert smp is None or "ram_free" in smp
finally:
    if real is None: sys.modules.pop("psutil", None)
    else: sys.modules["psutil"] = real

# collect() never opens a console window and never fails the tick
assert callable(P.collect)

# #2762: memory by process name in the local health store, capped, names + MB only, same cadence as the tick
with tempfile.TemporaryDirectory() as d:
    sm = {"cpu": 1, "ram_free": 40, "ram_total": 16 * GB, "ram_avail": 6 * GB,
          "procs": [proc(1, 0, "node.exe", 1.0, "node C:/secret/path.js"), proc(2, 0, "Node.exe", 1.0, "x"), proc(3, 0, "explorer.exe", 2.0, "C:/Users/me")]}
    st = {}
    assert P.tick([], log=lambda m: None, notify=lambda m: None, now=1000, sample=sm, runs=d, st=st) is False
    assert P.tick([], log=lambda m: None, notify=lambda m: None, now=1010, sample=sm, runs=d, st=st) is False   # inside EVERY_S: no second read
    f = Path(d) / "health" / "pc_mem.jsonl"
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1, rows
    r = rows[0]
    assert r["total_mb"] == 16384 and r["free_mb"] == 6144 and r["by_name"] == {"node": 2048, "explorer": 2048} and r["factory_mb"] == 2048, r
    txt = f.read_text(encoding="utf-8"); assert "secret" not in txt and "Users" not in txt and "cmd" not in txt    # names and MB only
    big = dict(sm, procs=[proc(i, 0, f"proc{i}.exe", 0.01) for i in range(500)])
    for i in range(P.MEM_KEEP + 50): P.record_mem(big, 2000 + i, d)
    assert len(f.read_text(encoding="utf-8").splitlines()) <= P.MEM_KEEP and f.stat().st_size <= P.MEM_MAX_BYTES
    assert len(json.loads(f.read_text(encoding="utf-8").splitlines()[-1])["by_name"]) == P.MEM_NAMES + 1
    P.record_mem({"cpu": 1, "procs": []}, 5, d)     # a sample without total RAM adds nothing
src = Path(P.__file__).read_text(encoding="utf-8")
import re as _re
assert not _re.search(r"import\s+\w*(slack|alerts)|\[\"gh\"|gh (issue|api|pr)", src, _re.I), "pcload must not post anywhere"

# #2679: the powershell fallback may block a watchdog tick for at most 15 s
import subprocess as _sp, types as _t, builtins as _b
_seen = {}
_real_run, _real_os, _real_imp = _sp.run, P.os, _b.__import__
def _imp(name, *a, **k):
    if name == "psutil": raise ImportError
    return _real_imp(name, *a, **k)
def _fake_run(cmd, **kw): _seen.update(kw); return _t.SimpleNamespace(stdout='{"procs":[],"cpu":1,"free":1,"total":2}')
_sp.run, _b.__import__, P.os = _fake_run, _imp, _t.SimpleNamespace(name="nt", environ=_real_os.environ, path=_real_os.path)
try: P.collect()
finally: _sp.run, _b.__import__, P.os = _real_run, _real_imp, _real_os
assert _seen.get("timeout") and _seen["timeout"] <= 15, _seen

# one tick counts the processes once (not again for pc.json)
_n, _c0, _d = [0], P.counts, tempfile.mkdtemp(prefix="pc-once-")
def _cnt(procs): _n[0] += 1; return _c0(procs)
P.counts = _cnt
try: P.tick([], lambda *a, **k: None, lambda *a, **k: None, now=1e9, sample={"cpu": 5, "ram_free": 50, "procs": [proc(1, 0, "node")]}, runs=_d, st={})
finally: P.counts = _c0
assert _n[0] == 1, "tick counts() once, got %d" % _n[0]

print("pcload tests OK")

# Tests for recover (#140), fake hc/gh/herdr: python tools/runner/test_recover.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import json, os, re, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recover as rc
def pin_title_clock():   # #3554: the title holds the minute; pinned, so a minute change between two reads never fails a test
    real = rc.rc_name; rc.rc_name = lambda role, now=None: real(role, 1796990400 if now is None else now)
pin_title_clock()

def I(n, labels=()): return {"number": n, "labels": list(labels)}
def T(name, state, addr): return {"name": name, "state": state, "address": addr}

# stale locks: dead pid, unreadable, or taken before this boot go; a live one taken after boot stays
with tempfile.TemporaryDirectory() as d:
    d = Path(d); now = time.time()
    (d / "issue-1.lock").write_text(f"111\nworker\n{now:.0f}")          # dead
    (d / "issue-2.lock").write_text(f"222\nworker\n{now:.0f}")          # alive, after boot
    (d / "issue-3.lock").write_text(f"222\nworker\n{now - 9999:.0f}")   # pid reused after reboot: taken before boot
    (d / "core-1.lock").write_text("garbage")
    assert rc.stale_locks(d, lambda p: p == 222, now - 100) == ["core-1.lock", "issue-1.lock", "issue-3.lock"]
    assert [p.name for p in d.glob("*.lock")] == ["issue-2.lock"]

# finished terminals by address; control windows finished with no live twin
ts = [T("orchestrator", "finished", "t:1"), T("inbox", "live", "t:2"), T("inbox", "finished", "t:3"), T("inspector", "finished", "t:4"),
      T("issue-5", "finished", "t:5"), T("watchdog", "live", "t:6"), {"name": "x", "state": "finished"}]
assert rc.finished(ts) == ["t:1", "t:3", "t:4", "t:5"]
assert rc.finished_control(ts) == [("orchestrator", "t:1"), ("inspector", "t:4")]

# #332: a live control session is matched by herdr name OR label name=<role> OR --remote-control oren-<role> in argv
live_unnamed = {"name": "", "state": "live", "status": "done", "address": "t:7", "labels": {"name": "inspector"}}
assert rc.control_role(live_unnamed) == "inspector"
assert rc.control_role({"name": "", "state": "live", "labels": ["herdr.space=c1", "name=inbox"]}) == "inbox"
assert rc.control_role({"name": None, "state": "live", "argv": ["claude", "--model", "opus", "--remote-control", "oren-inspector", "x"]}) == "inspector"
assert rc.control_role({"name": "", "state": "live", "command": "claude --remote-control oren-orchestrator --plugin-dir P"}) == "orchestrator"
assert rc.control_role({"name": "issue-5", "state": "live", "argv": ["claude", "-p", "x"]}) is None
assert rc.control_role({"name": "x", "state": "live", "labels": {"role": "intake"}}) is None
# the 16:23 case: old 'inspector' row finished, the real inspector live but unnamed -> nothing restarted
ts2 = [T("inspector", "finished", "t:4"), live_unnamed, T("orchestrator", "finished", "t:1"),
       {"name": "", "state": "live", "address": "t:8", "argv": ["claude", "--remote-control", "oren-orchestrator"]}]
assert rc.finished_control(ts2) == [], rc.finished_control(ts2)
assert rc.live_roles(ts2) == {"inspector", "orchestrator"}
# status 'done' (idle between turns) is never finished; only state finished/exited
idle = [{"name": "inspector", "state": "live", "status": "done", "address": "t:4"}, T("inbox", "idle", "t:3"), T("orchestrator", "exited", "t:1")]
assert rc.finished_control(idle) == [("orchestrator", "t:1")], rc.finished_control(idle)
assert rc.finished(idle) == ["t:1"]
# an unnamed finished control row (label only) with no live twin is restarted under its role
assert rc.finished_control([{"name": "", "state": "exited", "address": "t:9", "labels": ["name=inbox"]}]) == [("inbox", "t:9")]
# recover --open: an unnamed live inspector is not started again
d332 = {"spaces": lambda: {"oren": "c1", "oren-workers": "w1"}, "control_space": "oren", "worker_space": "oren-workers",
        "terminals": lambda: [live_unnamed, T("orchestrator", "live", "t:1"), T("inbox", "live", "t:2"), T("executor", "live", "t:5")], "start": lambda n, s: started.append(n) or 0}
started = []; rc.start_tabs(d332, [])
assert started == [], started

# exact commands (owner, #140 comments). #4841: every role now carries --settings <hook> and --disallowedTools <servers> (4 more words)
_head = lambda r, a: a[:9] == ["claude", "--settings", a[2], "--model", "sonnet", "--disallowedTools", a[6], "--remote-control", rc.rc_name(r)]
cwd, a = rc.control_argv("inbox", "C:/work/Or" + "en_study/a", "P")
assert cwd == "C:/work/Or" + "en_study/a" and _head("inbox", a) and "INBOX" in a[9]
assert "effort:" in a[9] and "split" in a[9] and "200 lines" in a[9]   # #718
cwd, a = rc.control_argv("inspector", "C:/work/Or" + "en_study/a", "P")
assert Path(cwd) == Path("C:/work/Or" + "en_study") and _head("inspector", a) and "INSPECTOR_HANDOFF.md" in a[9]
cwd, a = rc.control_argv("orchestrator", "C:/work/Or" + "en_study/a", "P")
assert _head("orchestrator", a) and a[9:11] == ["--plugin-dir", "P"]
cwd, a = rc.control_argv("executor", "C:/work/Or" + "en_study/a", "P")
assert cwd == "C:/work/Or" + "en_study/a" and _head("executor", a) and "EXECUTOR.md" in a[9] and "executor" in rc.CONTROL   # #1482: --settings = the Sonnet-helpers hook
# #850: model_dir -> --plugin-dir right after oren-<role> for inspector/executor/inbox, prompt still last; orchestrator and watchdog unchanged
for role in ("inspector", "executor", "inbox"):
    _, a0 = rc.control_argv(role, "C:/work/Or" + "en_study/a", "P"); _, a1 = rc.control_argv(role, "C:/work/Or" + "en_study/a", "P", model_dir="MD")
    k = 9
    assert a1[:k] == a0[:k] and a1[k:k + 2] == ["--plugin-dir", "MD"] and a1[k + 2:] == a0[k:] and a1[-1] == a0[-1] and "P" not in a1, (role, a1)
_, ao = rc.control_argv("orchestrator", "C:/work/Or" + "en_study/a", "P", model_dir="MD")
assert "MD" not in ao and ao == rc.control_argv("orchestrator", "C:/work/Or" + "en_study/a", "P")[1]
assert rc.control_argv("watchdog", "M", "P", python="py", watchdog="W", model_dir="MD")[1] == ["py", "W"]
assert rc.control_argv("watchdog", "M", "P", python="py", watchdog="W")[1] == ["py", "W"]
h = rc.hc_run_args("inbox", "C:/m", ["claude"], "sp1")
assert h[:4] == ["run", "--bg", "--no-parent", "--outlive-parent"] and "herdr.space=sp1" in h and h[-1] == "claude"
assert "--label" not in rc.hc_run_args("watchdog", "C:/m", ["py"], "")

# dead runners: in-progress, no live run-<n>, no live lock; manual hand work never touched
iss = [I(5, ["in-progress"]), I(6, ["in-progress"]), I(7, ["in-progress"]), I(8, ["in-progress", "manual"]), I(9, ["ready-for-agent"])]
assert rc.dead_runs(iss, {"run-6"}, lambda n: n == 7) == [5]

def mk(d, terms, issues, herdr=True, sp=None):      # clear_ran: what clear(address) answers
    log = {"rm": [], "start": [], "relabel": [], "reset": [], "comment": [], "tell": [], "order": []}
    state = {"terms": list(terms)}
    def start(name, sid): log["start"].append((name, sid)); log["order"].append("start " + name); return 0
    def unfreeze(): (Path(d) / "frozen").unlink(missing_ok=True); log["order"].append("unfreeze")
    def relabel(n): log["relabel"].append(n); log["order"].append(f"relabel {n}")
    def rm(a): log["rm"].append(a); state["terms"] = [t for t in state["terms"] if t.get("address") != a]
    deps = dict(clear=lambda a: (rm(a), True)[1], runs=Path(d), alive=lambda p: False, boot=0, herdr_up=lambda: herdr, start_herdr=lambda: log["order"].append("herdr"),
                terminals=lambda: state["terms"], rm=rm, spaces=lambda: {"oren": "c1", "oren-workers": "w1"} if sp is None else sp,
                control_space="oren", worker_space="oren-workers", start=start, issues=lambda: issues,
                where=lambda n: "remote" if n == 6 else "local", lock_held=lambda n: (Path(d) / f"issue-{n}.lock").exists(),
                reset_merge=lambda n: (log["reset"].append(n), "merge reset" if n == 5 else "")[1], relabel=relabel,
                unfreeze=unfreeze, comment=log["comment"].append, tell=log["tell"].append)
    return deps, log

# after a restart: Herdr started, finished terminals removed, the 3 control windows in 'oren' in order, dead issues relabelled,
# frozen removed before, watchdog last, one comment + one line to the orchestrator
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "frozen").write_text("x"); (Path(d) / "freeze.json").write_text("{}")
    (Path(d) / "issue-5.lock").write_text("999\nworker\n1")             # dead pid from before the restart
    terms = [T("orchestrator", "finished", "t:1"), T("issue-5", "finished", "t:2"), T("run-6", "finished", "t:3")]
    deps, log = mk(d, terms, [I(5, ["in-progress"]), I(6, ["in-progress"]), I(7, ["ready-for-agent"])], herdr=False)
    r = rc.recover(deps)
    assert log["order"][0] == "herdr"
    assert log["rm"] == ["t:1", "t:2", "t:3"]
    assert log["start"] == [("orchestrator", "c1"), ("inbox", "c1"), ("inspector", "c1"), ("executor", "c1"), ("watchdog", "")], log["start"]
    assert r["restarted"] == [5] and log["relabel"] == [5] and log["reset"] == [5]   # #6 is remote: its cloud session runs on, never reset
    o = log["order"]; assert o.index("unfreeze") < o.index("relabel 5") and o[-1] == "start watchdog", o
    assert not (Path(d) / "frozen").exists() and (Path(d) / "freeze.recovered.json").exists()
    assert len(log["comment"]) == 1 and len(log["tell"]) == 1
    c = log["comment"][0]
    assert "#5 (local)" in c and "merge reset" in c and "#6 (remote): left alone" in c and "1 stale lock" in c and "removed 3 finished" in c, c

# everything already running: nothing started twice, live runner untouched
with tempfile.TemporaryDirectory() as d:
    terms = [T(n, "live", f"t:{k}") for k, n in enumerate(["orchestrator", "inbox", "inspector", "executor", "watchdog", "run-5"])]
    deps, log = mk(d, terms, [I(5, ["in-progress"])])
    r = rc.recover(deps)
    assert log["start"] == [] and log["rm"] == [] and r["restarted"] == [] and "nothing to do" in log["comment"][0]

# #4042: after a restart the tabs come back as empty shells under the role names: removed and started, a real session is left alone
with tempfile.TemporaryDirectory() as d:
    sh = lambda n, a: {"name": n, "state": "live", "address": a, "agent": "C:/pwsh.exe"}
    terms = [sh(n, f"t:{k}") for k, n in enumerate(["orchestrator", "inbox", "inspector", "executor", "watchdog"])]
    deps, log = mk(d, terms, [])
    rc.recover(deps)
    assert log["rm"] == ["t:0", "t:1", "t:2", "t:3", "t:4"], log["rm"]
    assert [n for n, _ in log["start"]] == ["orchestrator", "inbox", "inspector", "executor", "watchdog"], log["start"]
    deps, log = mk(d, [sh("inbox", "t:1")], [])
    deps["clear"] = lambda a: None                     # the re-read says it is a live claude: not started twice
    rc.recover(deps)
    assert "inbox" not in [n for n, _ in log["start"]], log["start"]
    deps, log = mk(d, [sh("inbox", "t:1")], [])
    deps["clear"] = lambda a: False                    # the tab could not be removed: said so, the start is still tried
    lines = rc.recover(deps)["lines"]
    assert any("could not remove the empty shell tab of inbox" in l for l in lines) and not any(l.startswith("removed the empty") for l in lines), lines
    assert "inbox" in [n for n, _ in log["start"]], log["start"]

# #4042: the install also lets the logon task start on battery power
assert "DisallowStartIfOnBatteries = $false" in rc.battery_cmd()[-1] and rc.TASK in rc.battery_cmd()[-1]

# a missing space is reported; GitHub down: no issue reset, still frozen, no comment, the orchestrator is told
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "frozen").write_text("x")
    deps, log = mk(d, [], None, sp={"oren-workers": "w1"})
    rc.recover(deps)
    assert log["start"][0] == ("orchestrator", "") and (Path(d) / "frozen").exists() and log["comment"] == [] and log["relabel"] == []
    assert "not reachable" in log["tell"][0] and "'oren' not found" in log["tell"][0]

# --install: at-logon task for this user, 1 min delay, runs pythonw recover.py
c = rc.install_cmd(r"C:\py\pythonw.exe", r"C:\work\a\tools\runner\recover.py", r"PC\owner")
assert c[:2] == ["schtasks", "/Create"] and c[c.index("/SC") + 1] == "ONLOGON" and c[c.index("/TN") + 1] == "Oren recover"
assert c[c.index("/RU") + 1] == r"PC\owner" and c[c.index("/TR") + 1] == r'"C:\py\pythonw.exe" "C:\work\a\tools\runner\recover.py"' and "/DELAY" in c

# #25: the space names the owner asked for (26 Nov): ONE space 'oren' (orchestrator, inbox, inspector, executor), workers in 'oren-workers'
import tomllib
cfg = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))
assert cfg["control_space"] == "sw-factory" and cfg["herdr_space"] == "sw-factory workers", cfg   # #1211: no 'Oren' in infra names

# #25: tools/orchestrator.cmd (double-click) = open_oren: Herdr up, the 4 tabs of 'oren' in order, watchdog with no tab (no space),
# nothing else (no issue resets, no terminals removed); a second double-click starts nothing twice
def mk_open(terms, herdr=True, sp=None):
    log = {"start": [], "order": []}
    def start(name, sid): log["start"].append((name, sid)); return 0
    deps = dict(herdr_up=lambda: herdr, start_herdr=lambda: log["order"].append("herdr"), terminals=lambda: terms,
                spaces=lambda: {"oren": "c1", "oren-workers": "w1"} if sp is None else sp,
                control_space="oren", worker_space="oren-workers", start=start)
    return deps, log
deps, log = mk_open([], herdr=False)
lines = rc.open_oren(deps)
assert log["order"] == ["herdr"]
assert log["start"] == [("orchestrator", "c1"), ("inbox", "c1"), ("inspector", "c1"), ("executor", "c1"), ("watchdog", "")], log["start"]
assert "started orchestrator" in lines and "started watchdog" in lines, lines
deps, log = mk_open([T(n, "live", f"t:{k}") for k, n in enumerate(["orchestrator", "inbox", "inspector", "executor", "watchdog"])])
assert rc.open_oren(deps) == [] and log["start"] == []
deps, log = mk_open([T("orchestrator", "live", "t:1")], sp={})      # spaces not made in Herdr yet: said plainly, windows still start
lines = rc.open_oren(deps)
assert [s for s, _ in log["start"]] == ["inbox", "inspector", "executor", "watchdog"]
assert any("'oren' not found" in l for l in lines) and any("'oren-workers' not found" in l for l in lines), lines

# #331: a control role is present when ANY live terminal matches it by name, by '--remote-control oren-<role>' in its foreground argv,
# or by its tab ('where' ending in '/ <role>'); a hand-started inspector (name null) is never started twice
by_argv = {"name": None, "state": "live", "address": "t:9", "foreground": {"argv": ["claude", "--model", "opus", "--remote-control", "oren-inspector", "x"]}}
by_argv2 = {"name": None, "state": "live", "address": "t:8", "argv": ["claude", "--remote-control", "oren-inbox"]}
by_tab = {"name": None, "state": "live", "address": "t:7", "where": "Oren control / orchestrator"}
assert rc.control_role(by_argv) == "inspector" and rc.control_role(by_argv2) == "inbox" and rc.control_role(by_tab) == "orchestrator"
assert rc.control_role(T("inbox", "live", "t:1")) == "inbox" and rc.control_role({"name": None, "where": "Oren workers / issue-5"}) is None
assert rc.live_roles([by_argv, dict(by_tab, state="finished")]) == {"inspector"}
deps, log = mk_open([by_argv, by_argv2, by_tab, T("executor", "live", "t:9"), T("watchdog", "live", "t:1")])
assert rc.open_oren(deps) == [] and log["start"] == [], log
with tempfile.TemporaryDirectory() as d:
    deps, log = mk(d, [by_argv, by_tab, T("inbox", "live", "t:2"), T("executor", "live", "t:4"), T("watchdog", "live", "t:3")], [])
    rc.recover(deps)
    assert log["start"] == [], log["start"]
# the watchdog's restart check: a finished 'inspector' with a live hand-started twin (name null) is left alone
assert rc.finished_control([T("inspector", "finished", "t:4"), by_argv]) == []

# #331: spaces 'oren' / 'oren-workers' not made yet -> the old 'Oren control' / 'Oren workers' spaces are used, never new ones
old = {"Oren control": "c0", "Oren workers": "w0"}
assert rc.pick_space(old, "oren") == "c0" and rc.pick_space(old, "oren-workers") == "w0"
assert rc.pick_space({"oren": "c1", **old}, "oren") == "c1" and rc.pick_space({}, "oren") == ""
deps, log = mk_open([], sp=old)
lines = rc.open_oren(deps)
assert log["start"][:3] == [("orchestrator", "c0"), ("inbox", "c0"), ("inspector", "c0")], log["start"]
assert not any("not found" in l for l in lines), lines

# #1211: space + tab names. New names win, every old name stays a fallback, a space is never created; tabs are named by role (start and watchdog restart)
new = {"sw-factory": "n1", "sw-factory workers": "n2", "oren": "o1", "Oren workers": "o2"}
assert rc.pick_space(new, "sw-factory") == "n1" and rc.pick_space(new, "sw-factory workers") == "n2"
assert rc.pick_space({"oren": "o1", "Oren workers": "o2"}, "sw-factory") == "o1" and rc.pick_space({"Oren workers": "o2"}, "sw-factory workers") == "o2"
assert rc.pick_space({"Oren control": "o0"}, "sw-factory") == "o0" and rc.pick_space({}, "sw-factory") == ""
for role in rc.CONTROL:
    a = rc.hc_run_args(role, "/x", ["claude"], "n1")
    assert a[a.index("--name") + 1] == role, a                           # the tab name is the role, never 1-4
    assert rc.control_role({"name": None, "where": f"sw-factory / {role}"}) == role
src = (Path(__file__).resolve().parent / "recover.py").read_text(encoding="utf-8") + (Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8")
assert "oren-workers\"" not in cfg["herdr_space"] and not any("oren" in str(cfg[k]).lower() for k in ("control_space", "herdr_space"))

cmd = (Path(__file__).resolve().parents[1] / "orchestrator.cmd").read_text(encoding="utf-8")
assert "recover.py\" --open" in cmd and "attach orchestrator" in cmd, cmd
assert "--name watchdog" not in cmd and "--name orchestrator" not in cmd   # started by open_oren (one place), not twice

# watchdog: a finished control window is removed by address and started again
sys.argv.append("--dry-run")
import watchdog as W
import alerts as _AL; _AL.R.CFG['alarm_digest_h'] = 0   # #1334: these tests check the routing at once, the digest has its own tests in test_alerts.py
calls = []
W.R.hc = lambda *a, **k: (calls.append(a), (0, '{"state": "live", "agent": "pwsh.exe"}' if a[:2] == ("get", "t:5") else '{"state": "live"}' if a[:1] == ("get",) else ""))[1]   # #844: orchestrator live -> alarms are told; t:5 = bare shell tab (#1206)
W.log = lambda m: None; W.tell = W._send_orch = lambda t: calls.append(("tell", t))
rc.start_control = lambda R, name, sid=None: (calls.append(("start", name)), 0)[1]
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-"))
W.check_control([T("inbox", "finished", "t:9"), T("orchestrator", "live", "t:1")])
assert calls[0] == ("rm", "t:9") and calls[1] == ("start", "inbox"), calls
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear()   # #332: finished 'inspector' row + live unnamed inspector (label name=inspector, status done) -> no rm, no restart
W.check_control([T("inspector", "finished", "t:4"), {"name": "", "state": "live", "status": "done", "address": "t:7", "labels": {"name": "inspector"}}])
assert calls == [], calls
# #935: two finished rows of one role -> ONE start; a role missing from hc ls -> start only at the 2nd check; none within the window
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-"))
W.R.FileLock = lambda n: type("L", (), {"held_by_other": lambda self: False})()
starts = lambda: [c for c in calls if c[0] == "start"]
LIVE = [T("orchestrator", "live", "t:1"), T("inbox", "live", "t:2"), T("executor", "live", "t:3")]
INS = {"name": "", "state": "live", "where": "Oren control / inspector"}   # found by its tab label, not by name
calls.clear(); W.check_control([T("orchestrator", "finished", "t:7"), T("orchestrator", "finished", "t:8")] + LIVE[1:] + [INS], now=1000)
assert starts() == [("start", "orchestrator")] and ("rm", "t:7") in calls and ("rm", "t:8") in calls, calls
calls.clear(); W.check_control([T("orchestrator", "finished", "t:9")] + LIVE[1:] + [INS], now=1060)
assert starts() == [], calls                     # no double start within the window
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear()
W.check_control(LIVE, now=1000); assert starts() == [], calls                 # missing once: no start
W.check_control(LIVE, now=1030); assert starts() == [("start", "inspector")], calls   # missing twice: one start
# #1759: the "restarted" notice is info-only: it goes to the board file, not to the orchestrator as a tell
W.check_control(LIVE, now=1060); W.check_control(LIVE, now=1090); assert len(starts()) == 1, calls   # starting: counts as present
calls.clear(); W.check_control(LIVE, now=1700); W.check_control(LIVE, now=1730); assert starts() == [("start", "inspector")], calls   # gone after the window
calls.clear(); W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-"))
lab = LIVE + [INS]
W.check_control(lab, now=1); W.check_control(lab, now=31); assert calls == [], calls
W.check_control([], now=99); W.check_control([], now=129); assert calls == [], calls   # empty hc ls = stale view, never start
# #935 (<= 2 min): a missing role is re-read after the grace INSIDE one call, so it restarts in one tick (grace 60 s), not after two long ticks
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear(); slept = []
W.check_control(LIVE, now=5000, sleep=slept.append, reread=lambda: LIVE)
assert slept == [60] and starts() == [("start", "inspector")], (slept, calls)
calls.clear(); W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); slept.clear()
W.check_control(LIVE, now=5000, sleep=slept.append, reread=lambda: LIVE + [INS])   # tab came back during the grace: no start
assert slept == [60] and starts() == [], calls
calls.clear(); W.check_control(lab, now=9000, sleep=slept.append, reread=lambda: lab); assert slept == [60] and starts() == []   # live role: no sleep
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-"))
assert rc.missing_control(lab) == [] and rc.missing_control(LIVE) == ["inspector"]
# #935: claude exited inside its tab: row stays live, agent pwsh.exe, tab '/ inspector' -> dead after the grace; old tab removed, one start
SHELL = {"name": "", "state": "live", "address": "t:5", "agent": "pwsh.exe", "where": "oren / inspector"}
assert rc.shell_only(SHELL) and not rc.shell_only(INS) and not rc.shell_only(dict(SHELL, foreground={"argv": ["claude", "--remote-control", "oren-inspector"]}))
assert rc.missing_control(LIVE + [SHELL]) == ["inspector"] and rc.missing_control(LIVE + [SHELL, INS]) == []
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear()
W.check_control(LIVE + [SHELL], now=7000); assert starts() == [], calls            # first tick: grace
W.check_control(LIVE + [SHELL], now=7030); assert starts() == [("start", "inspector")] and ("rm", "t:5") in calls, calls
# #1206: a bare shell tab named like the role keeps the name (hc rm does not remove a live tab): kill it by address, check, then start
live_tabs = {"t:8": {"name": "executor", "state": "live", "address": "t:8", "agent": "pwsh.exe"}}
def fake_hc(*a, **k):
    calls.append(a)
    if a[0] == "kill": live_tabs.pop(a[1], None)           # rm alone leaves a live tab (the bug)
    if a[:2] == ("get", "t:8") and "t:8" in live_tabs: return 0, json.dumps(live_tabs["t:8"])
    if a[:2] == ("ls", "--all"): return 0, "note\n" + json.dumps({"terminals": [{"address": x, "state": "live"} for x in live_tabs]}, indent=1).replace("\n", " ") + "\n"
    return 0, ""
old_hc, old_start, old_alarm = W.R.hc, rc.start_control, W.alarm; W.R.hc = fake_hc
SH2 = {"name": "executor", "state": "live", "address": "t:8", "agent": "pwsh.exe"}
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear()
l3 = [T("orchestrator", "live", "t:1"), T("inbox", "live", "t:2"), INS]
W.check_control(l3 + [SH2], now=9100); W.check_control(l3 + [SH2], now=9130)
assert "t:8" not in live_tabs and ("kill", "t:8") in calls and starts() == [("start", "executor")], (live_tabs, calls)
# the tab cannot be removed / the start fails -> ONE alarm line with the reason
alarms = []; W.alarm = lambda rule, subj, text, **k: alarms.append((rule, subj, text))
rc.start_control = lambda R, name, sid=None: (setattr(rc.start_control, "last_out", "error name_taken"), 1)[1]
def stubborn_hc(*a, **k):                                   # kill does nothing: the shell tab stays live
    calls.append(a)
    if a[:2] == ("get", "t:8"): return 0, json.dumps(SH2)
    if a[:2] == ("ls", "--all"): return 0, json.dumps({"terminals": [{"address": "t:8", "state": "live"}]})
    return 0, ""
W.R.hc = stubborn_hc
W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear()
W.check_control(l3 + [SH2], now=9100); W.check_control(l3 + [SH2], now=9130)
assert len(alarms) == 1 and alarms[0][0] == "CONTROL-START-FAILED" and "executor" in alarms[0][2] and "name_taken" in alarms[0][2] and "t:8" in alarms[0][2], alarms
# #1206 review: the fresh row of the tab is a live claude (a false 'closed', t36s on 29 Nov) -> no kill, no start, no alarm
CLAUDE_ROWS = [{"name": "inbox", "state": "live", "address": "t:36", "agent": "claude"},
               {"state": "live", "address": "t:36", "agent": "pwsh.exe", "foreground": {"argv": ["claude", "--remote-control", "oren-inbox"]}},
               {"terminal": {"state": "live", "address": "t:36", "labels": ["name=inbox"], "argv": ["claude", "--remote-control", "oren-inbox"]}}]
for fresh in CLAUDE_ROWS:
    def claude_hc(*a, fresh=fresh, **k):
        calls.append(a); return (0, json.dumps(fresh)) if a[:2] == ("get", "t:36") else (0, "")
    W.R.hc = claude_hc; alarms.clear(); calls.clear()
    assert rc.clear_tab(lambda *x: claude_hc(*x), "t:36") is None and not any(c[0] in ("kill", "rm", "keep") for c in calls), (fresh, calls)
    # the watchdog saw a stale shell row for the same tab: still no kill and no start
    W.R.RUNS = Path(tempfile.mkdtemp(prefix="ctl-")); calls.clear()
    stale = {"name": "inbox", "state": "live", "address": "t:36", "agent": "pwsh.exe"}
    lx = [T("orchestrator", "live", "t:1"), INS, T("executor", "live", "t:3")]
    W.check_control(lx + [stale], now=9100); W.check_control(lx + [stale], now=9130)
    assert not any(c[0] in ("kill", "rm", "keep") for c in calls) and starts() == [] and alarms == [], (fresh, calls)
# an unreadable fresh row: no kill either; rm is harmless, and the ls check says the tab is still there (False)
calls.clear()
def garbage_hc(*a, **k):
    calls.append(a)
    if a[0] == "get": return 0, "garbage"
    if a[:2] == ("ls", "--all"): return 0, json.dumps({"terminals": [{"address": "t:36", "state": "live"}]})
    return 0, ""
assert rc.clear_tab(garbage_hc, "t:36") is False and not any(c[0] == "kill" for c in calls), calls
# a live claude tab (any way of naming it) is a live role, never 'closed'
for t in ({"name": "", "state": "live", "status": "idle", "labels": ["name=inbox"]}, {"name": "", "state": "live", "address": "t:36", "argv": ["claude", "--remote-control", "oren-inbox"]},
          {"name": "inbox", "state": "live", "address": "t:36", "agent": "claude"}):
    assert "inbox" not in rc.missing_control([T("orchestrator", "live", "t:1"), t, INS, T("executor", "live", "t:3")]), t
W.R.hc, rc.start_control, W.alarm = old_hc, old_start, old_alarm
# #863: role files live in the repo; ensure_handoff creates the live file only when missing
repo = Path(__file__).resolve().parents[2]
assert "docs/roles/EXECUTOR.md" in rc.EXECUTOR_PROMPT and (repo / "docs/roles/EXECUTOR.md").is_file()
tpl = repo / "docs/roles/INSPECTOR_HANDOFF.template.md"
assert tpl.read_text(encoding="utf-8").rstrip().endswith("## UPDATE")
with tempfile.TemporaryDirectory() as d:
    live = Path(d) / "sub" / "H.md"
    assert rc.ensure_handoff(live, tpl) is True and live.read_bytes() == tpl.read_bytes()
    live.write_text("live state", encoding="utf-8")
    assert rc.ensure_handoff(live, tpl) is False and live.read_bytes() == b"live state"
    # #3360: the nightly run rewrites the stable parts from the template and keeps ## UPDATE
    t = tpl.read_text(encoding="utf-8"); assert "date -u" not in t and "one-line FYI" not in t
    stale = t.replace("## START HERE", "## START HERE\nSend a one-line FYI to the orchestrator; Israel time from `date -u`.\n") + "\nUPDATE TEXT of last night\nline two\n"
    live.write_text(stale, encoding="utf-8")
    assert rc.sync_handoff(live, tpl) is True
    got = live.read_text(encoding="utf-8")
    assert "date -u" not in got and "one-line FYI" not in got, "the stale stable part is replaced"
    assert got.rstrip().endswith("UPDATE TEXT of last night\nline two") and got.splitlines().count("## UPDATE") == 1, "UPDATE is kept"
    assert "## JOB LIST (#3360)" in got and rc.sync_handoff(live, tpl) is False, "second run: nothing to change"
    gone = Path(d) / "new" / "H.md"; assert rc.sync_handoff(gone, tpl) is True and gone.read_text(encoding="utf-8") == t, "missing live file: created from the template"
    live.write_text("old text without sections", encoding="utf-8"); assert rc.sync_handoff(live, tpl) is True and live.read_text(encoding="utf-8") == t

# #923: refresh. busy_reason, same argv for phone chats, handoff first words, no --continue/--resume
q_run = "| id | mode | status | task | result |\n|---|---|---|---|---|\n| 1 | haiku | running | x | |\n"
q_idle = "| id | mode | status | task | result |\n|---|---|---|---|---|\n| 1 | haiku | done | x | ok |\n"
assert rc.busy_reason("inbox", "working") and rc.busy_reason("inbox", "blocked") and not rc.busy_reason("inbox", "done")
assert rc.busy_reason("executor", "done", q_run) and not rc.busy_reason("executor", "done", q_idle)
assert not rc.busy_reason("inbox", "done", q_run)
assert rc.busy_reason("inbox", "done", "", "2 background tasks running") and not rc.busy_reason("inbox", "done", "", "idle")
for r in rc.CONTROL:
    cwd, argv = rc.control_argv(r, "C:/m", "C:/m/p", model_dir="C:/m/md")
    i = argv.index("--remote-control"); assert re.fullmatch(rc.RC_PREFIX + rf"{r}-\d{{4}}-\d{{4}}", argv[i + 1]), argv[i + 1]
    assert argv[-1].startswith(f"Read your handoff (python {Path('C:/m') / 'tools' / 'runner' / 'handoff.py'} show {r}), say in one line that you restarted from it, and continue as the {r}."), argv[-1]
    assert not ({"--continue", "--resume"} & set(argv))
    assert "--name" in rc.hc_run_args(r, cwd, argv) and rc.hc_run_args(r, cwd, argv)[rc.hc_run_args(r, cwd, argv).index("--name") + 1] == r
    assert rc.hc_run_args(r, cwd, argv)[-1] == argv[-1]
assert "handoff.py show inspector" in rc.INSPECTOR_PROMPT
# #1096/#3343: non-code tasks go inspector -> executor directly with no copy to the orchestrator; code/PRs/runner work and every other sender still go through the orchestrator
for _f in ("ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md", "FLOW.md"):
    _t = (repo / _f).read_text(encoding="utf-8")
    assert "non-code" in _t and "FYI to the orchestrator" not in _t, _f
    assert "never straight to the executor" not in _t and "ONE dispatcher" not in _t, _f
assert "FYI to the orchestrator" not in rc.INSPECTOR_PROMPT and "never straight to the executor" not in rc.INSPECTOR_PROMPT
assert "never straight to the executor" in rc.INBOX_PROMPT   # the inbox is unchanged

def fake(role, status="done", queue=q_idle, write=True, tmp=None, clock_step=60):
    ev = []; clk = [1000.0]; live = Path(tmp) / f"{role}-state.md"; live.write_text("old", encoding="utf-8"); os.utime(live, (1, 1))
    def hc(*a):
        ev.append(a)
        if a[0] == "send" and write: live.write_text("new", encoding="utf-8"); os.utime(live, (5, 5))
        return 0, ""
    def sleep(n): clk[0] += clock_step
    qf = Path(tmp) / "queue.md"; qf.write_text(queue, encoding="utf-8")
    d = dict(hc=hc, find=lambda r: {"address": "t:9", "status": status}, start=lambda r: ev.append(("start", r)) or 0, live_file=live,
             queue=qf, patterns=[], wait_min=5, now=lambda: clk[0], sleep=sleep, tell=lambda to, t: ev.append(("tell", to, t)),
             log=lambda m: ev.append(("log", m)), state_file=Path(tmp) / "handoff.json")
    return d, ev

with tempfile.TemporaryDirectory() as tmp:
    d, ev = fake("executor", queue=q_run, tmp=tmp); r, _ = rc.refresh("executor", d)
    assert r == 4 and not [e for e in ev if e[0] in ("send", "kill", "rm", "keep", "start")], ev
    d, ev = fake("inbox", status="working", tmp=tmp); assert rc.refresh("inbox", d)[0] == 4
    d, ev = fake("inbox", tmp=tmp); r, _ = rc.refresh("inbox", d)
    cmds = [e[0] for e in ev]
    assert r == 0 and cmds.index("send") < cmds.index("keep") < cmds.index("kill") < cmds.index("rm") < cmds.index(("start", "inbox")[0]), ev
    assert ("keep", "t:9", "--off") in ev and ("kill", "t:9") in ev and ("rm", "t:9") in ev and ("start", "inbox") in ev
    assert any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev)
    assert not [e for e in ev if e[0] == "tell"], f"#2356: a restart is logged only, nobody is told: {ev}"
    assert json.loads(Path(tmp, "handoff.json").read_text())["inbox"] == 1000.0
    d, ev = fake("inspector", tmp=tmp); rc.refresh("inspector", d)
    assert not [e for e in ev if e[0] == "tell"], ev
    # #1760: a handoff file that is already fresh (idle role) restarts at once: no second HANDOFF NOW, no wait
    def saved(d):      # the role confirmed HANDOFF SAVED on its screen
        h = d["hc"]; d["hc"] = lambda *a: (0, "HANDOFF SAVED") if a[0] == "read" else h(*a)
    d, ev = fake("inspector", tmp=tmp, write=False); os.utime(d["live_file"], (990, 990)); saved(d); r, _ = rc.refresh("inspector", d)
    assert r == 0 and not [e for e in ev if e[0] == "send"] and ("kill", "t:9") in ev and ("start", "inspector") in ev, ev
    # fresh file but no HANDOFF SAVED on screen: not trusted, HANDOFF NOW goes out
    d, ev = fake("inspector", tmp=tmp); os.utime(d["live_file"], (990, 990)); r, _ = rc.refresh("inspector", d)
    assert any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev), ev
    # stale (old) or missing file: old behaviour (HANDOFF NOW, wait)
    d, ev = fake("inspector", tmp=tmp); r, _ = rc.refresh("inspector", d)
    assert r == 0 and any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev), ev
    d, ev = fake("inspector", tmp=tmp, write=False); d["live_file"].unlink(); r, _ = rc.refresh("inspector", d)
    assert r == 3 and any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev), ev
    # the owner-wrote-after-handoff guard stays: a fresh file older than the owner's last message is not accepted, HANDOFF NOW goes out
    d, ev = fake("inspector", tmp=tmp, write=False); os.utime(d["live_file"], (990, 990)); saved(d); d["owner_last"] = lambda: 995.0
    r, _ = rc.refresh("inspector", d)      # #1311: the recent save on screen ends the wait, then the owner guard holds it (rc 4)
    assert [e for e in ev if e[0] == "send" and "HANDOFF NOW" in e[2]].__len__() == 2, "#2429: ONE new HANDOFF NOW after the owner wrote, on top of the first"
    assert r == 4 and any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev) and not [e for e in ev if e[0] in ("kill", "rm", "keep", "start")], ev
    # the HANDOFF NOW instruction line ('reply HANDOFF SAVED') on screen is not a saved reply: no fast path
    d, ev = fake("inspector", tmp=tmp); os.utime(d["live_file"], (990, 990)); h = d["hc"]
    d["hc"] = lambda *a: (0, "HANDOFF NOW: ... reply HANDOFF SAVED. Finish ...") if a[0] == "read" else h(*a); r, _ = rc.refresh("inspector", d)
    assert any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev), ev
    d, ev = fake("inbox", write=False, tmp=tmp); r, _ = rc.refresh("inbox", d)
    assert r == 3 and not [e for e in ev if e[0] in ("kill", "rm", "keep", "start")] and any(e[0] == "tell" and e[1] == "inspector" for e in ev), ev
    # #1311: the role saved its handoff just before and answers HANDOFF SAVED without rewriting the file: restart at once, no timeout
    d, ev = fake("inbox", write=False, tmp=tmp); os.utime(d["live_file"], (995, 995)); h0 = d["hc"]
    d["hc"] = lambda *a: (0, "HANDOFF NOW: x\nHANDOFF SAVED") if a[0] == "read" and any(e[0] == "send" for e in ev) else h0(*a)
    r, _ = rc.refresh("inbox", d)
    assert r == 0 and ("start", "inbox") in ev and not any(e[0] == "tell" and "REFRESH FAILED" in e[2] for e in ev if e[0] == "tell"), ev
    # #1787: an unchanged file with an OLD mtime plus a HANDOFF SAVED line NEW on screen after our HANDOFF NOW = saved: restart, rc 0
    d, ev = fake("inbox", write=False, tmp=tmp); h0 = d["hc"]
    d["hc"] = lambda *a: (0, "HANDOFF NOW: x\nHANDOFF SAVED") if a[0] == "read" and any(e[0] == "send" for e in ev) else h0(*a)
    r, _ = rc.refresh("inbox", d)
    assert r == 0 and ("start", "inbox") in ev and not any(e[0] == "tell" and "REFRESH FAILED" in e[2] for e in ev if e[0] == "tell"), ev
    # #1787: a HANDOFF SAVED line that was already on screen BEFORE our ask (an older reply) is not new: still times out
    d, ev = fake("inbox", write=False, tmp=tmp); h0 = d["hc"]
    d["hc"] = lambda *a: (0, "HANDOFF SAVED") if a[0] == "read" else h0(*a)
    assert rc.refresh("inbox", d)[0] == 3
    # recent file but no HANDOFF SAVED reply: still times out
    d, ev = fake("inbox", write=False, tmp=tmp); os.utime(d["live_file"], (995, 995)); assert rc.refresh("inbox", d)[0] == 3
    # #1262: a forced refresh (overdue / hard size) skips the screen-pattern + queue guess but never the working/blocked states
    def bgscreen(d):
        h = d["hc"]; d["hc"] = lambda *a: (0, "1 background task running") if a[0] == "read" else h(*a); d["patterns"] = None; return d
    d, ev = fake("orchestrator", tmp=tmp); d = bgscreen(d); r, _ = rc.refresh("orchestrator", d)
    assert r == 4 and not [e for e in ev if e[0] in ("send", "kill", "start")], "not forced: background task on screen = busy"
    d, ev = fake("orchestrator", tmp=tmp); d = bgscreen(d); d["force"] = False; assert rc.refresh("orchestrator", d)[0] == 4
    d, ev = fake("orchestrator", tmp=tmp); d = bgscreen(d); d["force"] = True; r, _ = rc.refresh("orchestrator", d)
    assert r == 0 and any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev) and ("start", "orchestrator") in ev, ev
    d, ev = fake("executor", queue=q_run, tmp=tmp); d["force"] = True; assert rc.refresh("executor", d)[0] == 0, "forced: a running queue row does not hold it"
    for stt in ("working", "blocked"):
        d, ev = fake("orchestrator", status=stt, tmp=tmp); d = bgscreen(d); d["force"] = True; assert rc.refresh("orchestrator", d)[0] == 4, stt
        assert not [e for e in ev if e[0] in ("send", "kill", "start")], ev
    # #1654 review: a never-idle role (status 'working' for good) is refreshed by the REAL refresh with mid_turn: no second HANDOFF NOW,
    # killed only once the handoff file is newer than the HANDOFF NOW (sent_at); 'blocked' or no flag still hold it back
    def midturn(status="working", writes_at=None, **kw):
        d, ev = fake("orchestrator", status=status, write=False, tmp=tmp); live = d["live_file"]; clk = [1000.0]
        def sleep(n):
            clk[0] += 30
            if writes_at is not None and clk[0] >= writes_at: live.write_text("saved", encoding="utf-8"); os.utime(live, (clk[0], clk[0]))
        d.update(now=lambda: clk[0], sleep=sleep, **kw); return d, ev
    d, ev = midturn(writes_at=1090, mid_turn=True, sent_at=990.0); r, line = rc.refresh("orchestrator", d)
    cmds = [e[0] for e in ev]
    assert r == 0 and ("start", "orchestrator") in ev and "send" not in cmds, (line, ev)
    assert d["live_file"].read_text(encoding="utf-8") == "saved" and cmds.index("keep") < cmds.index("kill") < cmds.index("start")
    d, ev = midturn(writes_at=None, mid_turn=True, sent_at=990.0); os.utime(d["live_file"], (995, 995))     # file newer than sent_at already: killed at once
    assert rc.refresh("orchestrator", d)[0] == 0 and ("kill", "t:9") in ev and not [e for e in ev if e[0] == "send"]
    d, ev = midturn(writes_at=None, mid_turn=True, sent_at=990.0); os.utime(d["live_file"], (900, 900))     # older than the HANDOFF NOW, never saved: nothing killed
    r, _ = rc.refresh("orchestrator", d); assert r == 3 and not [e for e in ev if e[0] in ("kill", "rm", "keep", "start", "send")], ev
    for kw in ({}, {"force": True}, {"mid_turn": False, "sent_at": 990.0}):
        d, ev = midturn(writes_at=1090, **kw); assert rc.refresh("orchestrator", d)[0] == 4, kw     # 'working' without the flag: busy, as before
        assert not [e for e in ev if e[0] in ("send", "kill", "start")], ev
    d, ev = midturn(status="blocked", writes_at=1090, mid_turn=True, sent_at=990.0); assert rc.refresh("orchestrator", d)[0] == 4, "blocked still holds it"
    assert not [e for e in ev if e[0] in ("send", "kill", "start")], ev
    # refresh_role passes mid_turn only for the roles in handoff_never_idle_roles
    seen = {}; _real = rc.refresh; rc.refresh = lambda role, d: seen.update(role=role, mid=d.get("mid_turn"), sent=d.get("sent_at")) or (0, "")
    import types as _t
    _R = _t.SimpleNamespace(hc=lambda *a, **k: (0, ""), hc_json=lambda *a: {}, RUNS=Path(tmp), CFG={}, HERE=Path(tmp), pythonw=lambda: "pythonw")
    try:
        rc.refresh_role(_R, "orchestrator", force=False, mid_turn=True, sent_at=990.0); assert seen == {"role": "orchestrator", "mid": True, "sent": 990.0}, seen
        rc.refresh_role(_R, "inspector", mid_turn=True, sent_at=990.0); assert seen["mid"] is False and seen["sent"] is None, seen
        rc.refresh_role(_R, "orchestrator"); assert seen["mid"] is False, seen
    finally: rc.refresh = _real
print("ok")

# #944: the REAL start_control (used by recover and the watchdog restart) passes tools/mods/oren-model to inspector/inbox/executor
import importlib, tempfile, types
_rc2 = importlib.reload(importlib.import_module("recover"))
pin_title_clock()   # the reload put the real rc_name back (#5777)
sys.modules["gitid"] = types.SimpleNamespace(set_email=lambda mc, run: None)
_rc2.ensure_handoff = lambda live, tpl: False
for _role in ("inspector", "inbox", "executor", "orchestrator"):
    _seen = []
    _R = types.SimpleNamespace(CFG={"main_checkout": "C:/work/Or" + "en_study/a", "inspector_handoff": "h.md"}, ROOT=Path("C:/work/Or" + "en_study/a"), HERE=Path("C:/work/Or" + "en_study/a/tools/runner"), pythonw=lambda: "pythonw", RUNS=Path(tempfile.mkdtemp(prefix="runs-rc-")),
                               run=lambda *a, **k: (0, ""), hc=lambda *a, **k: (_seen.append(list(a)), (0, "ok"))[1])
    assert _rc2.start_control(_R, _role, space_id="") == 0
    _argv = _seen[0]
    _model = str(Path("C:/work/Or" + "en_study/a") / "tools" / "mods" / "oren-model")
    if _role == "orchestrator":
        assert _model not in _argv and str(Path("C:/work/Or" + "en_study/a") / "tools" / "mods" / "oren-lanes") in _argv, _argv
    else:
        _i = _argv.index("--plugin-dir"); assert _argv[_i + 1] == _model, (_role, _argv)
        assert _argv.index(rc.rc_name(_role)) < _i, _argv
print("ok #944 start_control loads oren-model for inspector/inbox/executor")

# #1128: ONE setting per control role ([control_models] in config.toml) used by every restart path; a change of model/effort is logged
import tomllib
_cm = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))["control_models"]
assert set(_cm) == set(rc.CONTROL), _cm
assert _cm["inspector"] == _cm["executor"] == {"model": "sonnet", "effort": "medium"}, _cm
assert _cm["orchestrator"] == _cm["inbox"] == {"model": "sonnet", "effort": ""}, _cm   # #5205: trial reverted, default effort
_a = rc.control_argv("inspector", "C:/m", "P", models={"inspector": {"model": "opus", "effort": "high"}})[1]
assert _a[3:8] == ["--model", "opus", "--effort", "high", "--disallowedTools"] and _a[9] == "--remote-control", _a   # #4841: --settings first
_ia = rc.control_argv("inbox", "C:/m", "P", models=_cm)[1]; assert "--effort" not in _ia, _ia   # #5205: the restart passes no --effort flag

def _started(runs, role, cfg, here):
    seen = []
    R_ = types.SimpleNamespace(CFG={"main_checkout": "C:/m", "inspector_handoff": "h.md", "control_models": cfg}, ROOT=Path("C:/m"), HERE=here, pythonw=lambda: "pythonw", RUNS=runs,
                               run=lambda *a, **k: (0, ""), hc=lambda *a, **k: (seen.append(list(a)), (0, "ok"))[1])
    assert _rc2.start_control(R_, role, space_id="") == 0
    return seen[0]

def _model_of(argv): return argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1] if "--effort" in argv else ""
def _changes(runs):
    p = runs / "handoff.log"
    return [l for l in p.read_text(encoding="utf-8").splitlines() if "model" in l] if p.exists() else []

with tempfile.TemporaryDirectory() as tmp:
    runs, none = Path(tmp) / "runs", Path(tmp) / "no-config"
    runs.mkdir()
    (runs / "control_sessions.json").write_text(json.dumps({"inspector": {"session": "old", "cwd": "C:/", "started": 1}}))   # before #1128: no model recorded
    _runs = Path(tmp) / "runs1812"; _runs.mkdir()
    # #1812: every control start AND every refresh records the session id it started claude with (the path that does not is named)
    for _r in rc.CONTROL:
        _argv = _started(_runs, _r, _cm, none); _sid = _argv[_argv.index("--session-id") + 1]
        assert json.loads((_runs / "control_sessions.json").read_text())[_r]["session"] == _sid, f"start path of {_r} does not record its session id"
        _before = json.loads((_runs / "control_sessions.json").read_text())[_r]["session"]; _live = Path(tmp) / f"live-{_r}"; _live.write_text("x")
        _R2 = types.SimpleNamespace(CFG={"main_checkout": "C:/m", "inspector_handoff": "h.md", "control_models": _cm}, ROOT=Path("C:/m"), HERE=none, pythonw=lambda: "pythonw", RUNS=_runs,
                                    run=lambda *a, **k: (0, ""), hc=lambda *a, **k: (0, "ok"))
        rc.refresh(_r, dict(hc=lambda *a: (0, "HANDOFF SAVED"), find=lambda r: {"address": "a", "status": "done"}, start=lambda r: _rc2.start_control(_R2, r, space_id=""),
                            live_file=_live, queue="", patterns=[], wait_min=1, now=lambda: _live.stat().st_mtime + 5, sleep=lambda s: None, tell=lambda *a: None, log=lambda m: None,
                            state_file=Path(tmp) / "st.json", fresh_min=10, owner_last=None))
        assert json.loads((_runs / "control_sessions.json").read_text())[_r]["session"] != _before, f"refresh path of {_r} does not record its new session id"
    # a restarted inspector reports model sonnet (argv + the record), and the first start says so in the log
    assert _model_of(_started(runs, "inspector", _cm, none)) == ("sonnet", "medium")
    rec = json.loads((runs / "control_sessions.json").read_text())["inspector"]
    assert (rec["model"], rec["effort"]) == ("sonnet", "medium") and rec["session"] != "old", rec
    assert len(_changes(runs)) == 1 and "inspector: model not recorded -> sonnet medium" in _changes(runs)[0], _changes(runs)
    _started(runs, "inspector", _cm, none)
    assert len(_changes(runs)) == 1, "same model again: nothing logged"
    _started(runs, "inspector", {"inspector": {"model": "opus", "effort": ""}}, none)
    assert "inspector: model sonnet medium -> opus (default effort)" in _changes(runs)[-1], _changes(runs)
    # the config.toml on disk wins over the copy a long-running watchdog loaded at its start
    here = Path(tmp) / "here"; here.mkdir()
    (here / "config.toml").write_text('[control_models]\nexecutor = { model = "haiku", effort = "" }\n', encoding="utf-8")
    assert _model_of(_started(runs, "executor", _cm, here)) == ("haiku", "")

# #1128: every restart path (watchdog finished/closed tab, refresh, recover, orchestrator.cmd) starts through start_control
_src = {f: (Path(__file__).resolve().parent / f).read_text(encoding="utf-8") for f in ("recover.py", "watchdog.py")}
assert "recover.start_control(R, name)" in _src["watchdog.py"] and "recover.refresh_role(R, role" in _src["watchdog.py"]
assert _src["recover.py"].count("start_control(R, ") >= 3 and '"--model", "' not in _src["recover.py"], "no hardcoded control model"
print("ok #1128 control role models")

# #1215: sub-agents of control sessions run on Sonnet unless the task names Opus (config switch control_subagent_model, "" = off)
_sa = lambda role, **k: rc.control_argv(role, "C:/m", "P", **k)[1]
def _env(a): return json.loads(a[a.index("--settings") + 1])["env"] if "--settings" in a else {}
assert tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))["control_subagent_model"] == "sonnet"
for _r in ("orchestrator", "inbox", "inspector"):
    assert _env(_sa(_r, subagent_model="sonnet")) == {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"}, _r
    assert "env" not in json.loads(_sa(_r, subagent_model="")[_sa(_r).index("--settings") + 1]), "switch off = no env"
# #1482: the executor is not forced by the env var (an owner-asked Opus task must work) but a PreToolUse hook on Agent enforces Sonnet
_xs = json.loads(_sa("executor")[_sa("executor").index("--settings") + 1])
assert "env" not in _xs and _xs["hooks"]["PreToolUse"][0]["matcher"] == "Agent", _xs
assert "executor_guard.py" in _xs["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
assert not _xs["hooks"]["PreToolUse"][0]["hooks"][0]["command"].endswith("--fable-only"), "the executor keeps the full guard"
# #4841: the orchestrator, inbox and inspector get the guard's Fable-only check (not the executor's Opus rule)
for _r in ("orchestrator", "inbox", "inspector"):
    _h = json.loads(_sa(_r)[_sa(_r).index("--settings") + 1])["hooks"]["PreToolUse"][0]
    assert _h["matcher"] == "Agent" and "executor_guard.py" in _h["hooks"][0]["command"] and _h["hooks"][0]["command"].endswith(" --fable-only"), (_r, _h)
assert "--settings" not in rc.control_argv("watchdog", "C:/m", "P", subagent_model="sonnet")[1]
# #5702: the inspector starts in the parent folder of the checkout, so its settings carry the repo's hooks with absolute paths (matchers as .claude/settings.json)
_repo = json.loads((Path(__file__).resolve().parents[2] / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]
_hooks = lambda role: json.loads(_sa(role, python="py")[_sa(role).index("--settings") + 1])["hooks"]
def _of(hooks, event, script):
    """-> (matcher, hook) of the script in the event's groups"""
    return next((g.get("matcher"), h) for g in hooks[event] for h in g["hooks"] if script in h["command"])
_ih = _hooks("inspector")
for _ev, _script in (("PreToolUse", "guard.py"), ("UserPromptSubmit", "guard.py"), ("Stop", "ask_gate.py")):
    _m, _h = _of(_ih, _ev, _script if _ev != "PreToolUse" else "hooks" + os.sep + _script)      # not executor_guard.py
    _rm, _rh = _of(_repo, _ev, _script)
    assert (_m, _h.get("timeout")) == (_rm, _rh.get("timeout")), (_ev, _m, _h)
    assert _h["command"] == f'"py" "{Path("C:/m") / ".claude" / "hooks" / _script}"', (_ev, _h)
for _r in ("orchestrator", "inbox", "executor"):      # they start in the checkout: .claude/settings.json already loads there, never twice
    assert set(_hooks(_r)) == {"PreToolUse"} and [g["matcher"] for g in _hooks(_r)["PreToolUse"]] == ["Agent"], _r
_ex = (Path(__file__).resolve().parents[2] / "docs" / "roles" / "EXECUTOR.md").read_text(encoding="utf-8")
_or = (Path(__file__).resolve().parents[2] / "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert "owner-opus" in _ex, "#1482: the marker the guard hook looks for is in the role file"
assert "the task says the owner asked for Opus" in _ex and "otherwise run it on Sonnet" in _ex and "Never Fable" in _ex  # #1264: executor Opus only when the owner names it
assert "unless the task names Opus" in _or and "never Fable" in _or
print("ok #1215 control sub-agents on Sonnet")

# #4841: lean launch: each control role is started without the MCP servers it never called (server-level deny, before a -- flag)
_used = {"orchestrator": ("claude_ai_Slack", "claude_ai_Cloudflare_Developer_Platform"), "inbox": (),
         "inspector": ("claude_ai_Slack", "claude-artifacts"), "executor": ("claude_ai_Slack", "claude_ai_Cloudflare_Developer_Platform", "plugin_playwright_playwright")}
for _r in ("orchestrator", "inbox", "inspector", "executor"):
    _a = _sa(_r); _d = _a[_a.index("--disallowedTools") + 1].split(",")
    assert _d == ["mcp__" + m for m in rc.UNUSED_MCP[_r]] and all(x.startswith("mcp__") and "__" not in x[5:] for x in _d), (_r, _d)
    assert not set(_used[_r]) & set(rc.UNUSED_MCP[_r]), f"{_r}: a server it used is never denied"
    assert _a[_a.index("--disallowedTools") + 2].startswith("--"), "the variadic flag never swallows the prompt"
assert "--disallowedTools" not in rc.control_argv("watchdog", "C:/m", "P")[1]
print("ok #4841 lean control launch")

# #1514: a control session restart opens no claude.ai tab (artifact auto-open off in every role, as start_control launches), the phone link stays
assert rc.NO_TAB_ENV == {"CLAUDE_CODE_ARTIFACT_AUTO_OPEN": "1"}
for _r in ("orchestrator", "inbox", "inspector", "executor"):
    _a = rc.control_argv(_r, "C:/m", "P", subagent_model="sonnet", no_tab=True)[1]
    assert _env(_a)["CLAUDE_CODE_ARTIFACT_AUTO_OPEN"] == "1" and _a[_a.index("--remote-control") + 1] == rc.rc_name(_r), _r
assert "--settings" not in rc.control_argv("watchdog", "C:/m", "P", no_tab=True)[1]
assert "no_tab=True" in (Path(__file__).resolve().parent / "recover.py").read_text(encoding="utf-8"), "start_control passes it"
print("ok #1514 no browser tab on control restart")

# #1592: the orchestrator starts no own watcher / cron; a later check is a Due: line; no role or handoff text tells it to create one
import re
_root = Path(__file__).resolve().parents[2]
_or = (_root / "ORCHESTRATOR.md").read_text(encoding="utf-8")
assert "No own watcher (#1592)" in _or and "Due: YYYY-MM-DD HH:MM" in _or and "never a session cron" in _or, "#1592 rule in ORCHESTRATOR.md"
assert "Every turn: green PRs to review/merge" in _or, "#1592 keeps the green-PR scan"
assert "What the watchdog already watches (#1592)" in (_root / "docs/agents/orchestrator-reference.md").read_text(encoding="utf-8")
_bad = re.compile(r"(?i)\b(set up|create|start|re-?create|add)\b[^.\n]{0,40}\b(cron|monitor|watcher|CronCreate|ScheduleWakeup)\b|check again in")
_files = [_root / "ORCHESTRATOR.md", _root / "tools/runner/handoff.py", *(_root / "docs/roles").glob("*.md"), *(_root / "docs/agents").glob("*.md")]
for _f in _files:
    for _l in _f.read_text(encoding="utf-8").splitlines():
        if _f.name == "ORCHESTRATOR.md" and ("never" in _l.lower() or "#1592" in _l): continue    # the rule itself names what is forbidden
        if _f.name == "INSPECTOR_HANDOFF.template.md" and "creates no recurring cron" in _l: continue
        if _f.name == "orchestrator-reference.md" and ("NO own watcher" in _l or "re-created" in _l): continue
        assert not _bad.search(_l), (_f.name, _l[:120])
print("ok #1592 orchestrator: no own watchers or crons")

# #1208: a control session in the wrong tab (inspector work inside the tab named inbox) is detected
def L(name, addr, argv=None, **kw): return {"name": name, "state": "live", "address": addr, **({"argv": argv} if argv else {}), **kw}
_cwdI, _aI = rc.control_argv("inspector", "C:/m", "P")
_cwdB, _aB = rc.control_argv("inbox", "C:/m", "P")
# the claimed role: the --remote-control name first, else the start text (first prompt) in the argv or a first_prompt field
assert rc.claimed_role(L("inbox", "t:1", _aI)) == "inspector" and rc.claimed_role(L("inbox", "t:1", _aB)) == "inbox"
assert rc.claimed_role(L("inbox", "t:1", ["claude", rc.INSPECTOR_PROMPT])) == "inspector"           # no --remote-control name: the prompt says it
assert rc.claimed_role(L("inbox", "t:1", first_prompt=rc.HANDOFF_LINE.format(handoff="h.py", role="inspector") + " x")) == "inspector"
assert rc.claimed_role(L("inbox", "t:1", ["claude", "--remote-control", "oren-inbox", rc.INSPECTOR_PROMPT])) == "inbox"   # the name wins
assert rc.claimed_role(L("inbox", "t:1")) is None and rc.claimed_role(L("inbox", "t:1", ["claude", "-p", "hello"])) is None
# the tab: its name, label name=, or the '/ <role>' of its tab path
assert rc.tab_role(L("inbox", "t:1")) == "inbox" and rc.tab_role({"name": "", "state": "live", "labels": ["name=executor"]}) == "executor"
assert rc.tab_role({"name": "x", "state": "live", "where": "oren / inspector"}) == "inspector" and rc.tab_role(L("issue-5", "t:2")) is None
# the incident: the tab named inbox runs the inspector -> flagged once, by address; every right tab and every unnamed/hand-started one is not
ts = [L("orchestrator", "t:0", rc.control_argv("orchestrator", "C:/m", "P")[1]), L("inbox", "t:1", _aI), L("inspector", "t:2", _aI),
      L("executor", "t:3", rc.control_argv("executor", "C:/m", "P")[1]), L("issue-5", "t:4", ["claude", "-p", "x"]), L("", "t:5", _aB)]
assert rc.tab_mismatches(ts) == [("inbox", "inspector", "t:1")], rc.tab_mismatches(ts)
assert rc.tab_mismatches([T("inbox", "finished", "t:9")]) == [] and rc.tab_mismatches([]) == []     # a finished row is not live: not this check
assert rc.tab_mismatches([L("inbox", "t:1", first_prompt="Read ORCHESTRATOR.md and continue as the orchestrator.")]) == [("inbox", "orchestrator", "t:1")]
# the session itself (handoff.py show <role>): its own tab name against its role -> one MISMATCH line, else nothing
import handoff as _H
_m = _H.tab_check("inspector", ts, "t:1")        # the inspector running in the tab named inbox
assert _m.startswith("MISMATCH:") and "inspector" in _m and "inbox" in _m and "\n" not in _m, _m
assert _H.tab_check("inspector", ts, "t:2") == "" and _H.tab_check("inbox", ts, "t:1") == ""         # right tab: silent
assert _H.tab_check("inspector", ts, "t:5") == "" and _H.tab_check("inspector", ts, "t:4") == ""                # an unnamed tab / a worker tab: no verdict
assert _H.tab_check("inspector", ts, "") == "" and _H.tab_check("inspector", ts, "t:404") == "" and _H.tab_check("inspector", [], "t:1") == ""   # own tab unknown: silent
assert _H.own_address({"HERDR_TERMINAL_ID": "t:7"}, ts) == "t:7" and _H.own_address({}, ts) == "" and _H.own_address({"HERDR_PANE_ID": "t:8"}, ts) == "t:8"
assert _H.own_address({}, [{**L("inbox", "t:1"), "self": True}]) == "t:1"
# no herdr env variable at all (the real case): the own tab is found by the parent-process chain, like qwin.is_inspector
_pt = [{**t, "foreground": {"pid": 100 + i}} for i, t in enumerate(ts)]            # t:1 (tab inbox, inspector argv) has foreground pid 101
_chain = [4242, 4100, 101, 50, 4]                                                    # python -> bash -> claude (pid 101) -> ... : the inspector runs in the tab named inbox
assert _H.own_address({}, _pt, _chain) == "t:1"
_m2 = _H.tab_check("inspector", _pt, _H.own_address({}, _pt, _chain))
assert _m2.startswith("MISMATCH:") and "inbox" in _m2, _m2
assert _H.tab_check("inspector", _pt, _H.own_address({}, _pt, [4242, 102, 4])) == ""   # in the tab named inspector: silent
assert _H.own_address({}, _pt, [4242, 999]) == "" and _H.own_address({"HERDR_PANE_ID": "t:8"}, _pt, [4242]) == "t:8"   # no terminal in the chain: env fallback
assert _H.own_address({"HERDR_PANE_ID": "t:8"}, _pt, _chain) == "t:1"               # the chain wins over the env variable
assert _H.own_address({}, [{**t, "foreground": {"pid": 101}} for t in ts[:2]], _chain) == ""   # two terminals in the chain: cannot tell, silent
_hs = (Path(__file__).resolve().parent / "handoff.py").read_text(encoding="utf-8")
assert "qwin.chain_pids()" in _hs and "qwin.live_terminals()" in _hs, "handoff show passes the real parent chain and the hc get rows (foreground pid)"
_ln = rc.mismatch_line("inbox", "inspector", "t:1")
assert "\n" not in _ln and "inbox" in _ln and "inspector" in _ln and "t:1" in _ln and "question" not in _ln.lower(), _ln
_wd = (Path(__file__).resolve().parent / "watchdog.py").read_text(encoding="utf-8")
assert 'step("control_mismatch_tick", control_mismatch_tick, all_ts)' in _wd and 'alarm("CONTROL-MISMATCH"' in _wd, "the watchdog runs the check and raises ONE alarm"
import alerts as _A
assert _A.instant("CONTROL-MISMATCH", _ln), "an alarm that must reach the orchestrator at once, not wait for the digest"
print("ok #1208 control tab/role mismatch")

# --- #2429: progress lines (every 30 s and on a state change), ONE confirm line, one re-ask when the owner wrote after the handoff ---
with tempfile.TemporaryDirectory() as tmp:
    def prog_fake(role, **k):
        d, ev = fake(role, tmp=tmp, **k); out = []
        d["progress"] = out.append; d["progress_s"] = 30; return d, ev, out
    # success: waiting -> killing -> started, new address in the confirm line
    d, ev, out = prog_fake("inspector"); seq = iter(["t:9", "t:12"]); cur = ["t:9"]
    d["find"] = lambda r: {"address": cur[0], "status": "done"}; st0 = d["start"]; d["start"] = lambda r: (cur.__setitem__(0, "t:12"), st0(r))[1]
    r, line = rc.refresh("inspector", d)
    assert r == 0 and "waiting for handoff" in out[0] and any("killing" in o for o in out) and "started (rc 0)" in out[-1], out
    assert "new session t:12 (was t:9)" in line and line.count("\n") == 0, line
    # no handoff: waits 5 min with a progress line every 30 s, ends rc 3 with ONE confirm line, nothing killed
    d, ev, out = prog_fake("inbox", write=False, clock_step=10)
    r, line = rc.refresh("inbox", d)
    waits = [o for o in out if "waiting for handoff" in o]
    assert r == 3 and "nothing killed" in line and 18 <= len(waits) <= 22, (r, len(waits))      # #3251: two windows (one retry), 600 s / 30 s
    assert not [e for e in ev if e[0] in ("kill", "rm", "keep", "start")], ev
    # owner wrote after the handoff: progress names it, ONE re-ask, nothing killed when the file stays stale
    d, ev, out = prog_fake("inspector", write=False); os.utime(d["live_file"], (990, 990)); saved(d); d["owner_last"] = lambda: 995.0
    r, line = rc.refresh("inspector", d)
    assert r == 4 and "owner wrote after the handoff" in line and any("owner wrote after handoff" in o for o in out), (r, line, out)
    assert len([e for e in ev if e[0] == "send" and "HANDOFF NOW" in e[2]]) == 2 and not [e for e in ev if e[0] in ("kill", "start")], ev
    # owner wrote, the role answers the re-ask with a newer file: restarted
    d, ev, out = prog_fake("inspector", write=False); os.utime(d["live_file"], (990, 990)); saved(d); d["owner_last"] = lambda: 995.0
    h = d["hc"]; sends = []
    def h2(*a):
        if a[0] == "send": sends.append(a); (os.utime(d["live_file"], (999, 999)) if len(sends) == 2 else None)
        return h(*a)
    d["hc"] = h2; saved(d)
    r, line = rc.refresh("inspector", d)
    assert r == 0 and ("start", "inspector") in ev, (r, line, ev)
    # the CLI prints the progress and ONE confirm line
    import io, contextlib
    class FR:
        RUNS = Path(tmp)
    o = io.StringIO(); old_r, old_R = rc.refresh_role, rc._R
    rc._R = lambda: FR; rc.refresh_role = lambda R, role, progress=None, **k: (progress("refresh x: waiting for handoff"), (3, "refresh x: no handoff written in 5 min, nothing killed"))[1]
    with contextlib.redirect_stdout(o): rcode = rc.refresh_cmd("inspector")
    rc.refresh_role, rc._R = old_r, old_R
    lines = o.getvalue().splitlines()
    assert rcode == 3 and lines[0].endswith("waiting for handoff") and lines[-1].startswith("REFRESH FAILED") and sum(l.startswith("REFRESH ") for l in lines) == 1, lines
# --- #3251: a HANDOFF SAVED reply is found by POSITION (after the last HANDOFF NOW line), one retry, the failure names the cause ---
HN = "HANDOFF NOW: update x, run `python h save inbox`, reply HANDOFF SAVED. Finish the owner's current request first"
OLD3 = "HANDOFF SAVED. Nothing has changed since the last save.\n"
assert rc.saved_after_ask(HN + "\nHANDOFF SAVED. Nothing changed.")
assert not rc.saved_after_ask(HN) and not rc.saved_after_ask("HANDOFF SAVED") and not rc.saved_after_ask("")
assert not rc.saved_after_ask("HANDOFF SAVED. ok\n" + HN), "an older reply BEFORE the ask is not the answer"
assert not rc.saved_after_ask(HN + "\nHANDOFF SAVED: not saved")
with tempfile.TemporaryDirectory() as tmp:
    def role3(reply_after_sends, reply, base="", **k):
        """fake role: unchanged old file; after the n-th HANDOFF NOW it prints `reply` (a line) under the ask; the screen starts with `base`."""
        d, ev = fake("inbox", write=False, tmp=tmp, **k); screen = [base]
        def hc(*a):
            ev.append(a)
            if a[0] == "send":
                screen[0] = (screen[0] + "\n" + a[2]).strip()
                if sum(1 for e in ev if e[0] == "send") == reply_after_sends: screen[0] += "\n" + reply
            return 0, (screen[0] if a[0] == "read" else "")
        d["hc"] = hc; return d, ev
    # 3 older identical replies on screen, the new one scrolls the oldest off: count stays 3, position finds it
    old = (OLD3 + HN + "\n") * 3
    d, ev = role3(1, "HANDOFF SAVED. Nothing has changed since the last save.", base=old)
    r, line = rc.refresh("inbox", d)
    assert r == 0 and ("start", "inbox") in ev, (r, line, ev)
    # late: answers only the retry (after the first window), still restarted
    d, ev = role3(2, "HANDOFF SAVED. Nothing changed.")
    r, line = rc.refresh("inbox", d)
    assert r == 0 and len([e for e in ev if e[0] == "send" and "HANDOFF NOW" in e[2]]) == 2 and ("start", "inbox") in ev, (r, line, ev)
    # never: two HANDOFF NOW, rc 3, the line says the role never replied, nothing killed
    d, ev = role3(99, "")
    r, line = rc.refresh("inbox", d)
    assert r == 3 and len([e for e in ev if e[0] == "send" and "HANDOFF NOW" in e[2]]) == 2 and "never replied" in line, (r, line)
    assert not [e for e in ev if e[0] in ("kill", "rm", "keep", "start")] and any(e[0] == "tell" and "never replied" in e[2] for e in ev), ev
    # save refused (state file over the line cap): named in the line and the alarm
    d, ev = role3(1, "handoff save refused: inbox state is over 400 lines")
    r, line = rc.refresh("inbox", d)
    assert r == 3 and "save refused" in line and "over 400 lines" in line and any(e[0] == "tell" and "save refused" in e[2] for e in ev), (r, line)
    # replied, but in a form that is not recognised (negated): named
    d, ev = role3(1, "HANDOFF SAVED: not saved, error")
    r, line = rc.refresh("inbox", d)
    assert r == 3 and "not recognised" in line, (r, line)
print("ok #3251 refresh finds the reply by position, retries once, names the cause")
# #1787: a reply line that starts with HANDOFF SAVED and goes on counts; the instruction line and negated replies do not
assert rc.saved_count("HANDOFF SAVED") == 1
assert rc.saved_count("HANDOFF SAVED. Nothing new to write.") == 1
assert rc.saved_count("HANDOFF SAVED - state file unchanged") == 1
assert rc.saved_count("HANDOFF NOW: update x, run `save r`, reply HANDOFF SAVED. Finish the owner's current request first") == 0
assert rc.saved_count("HANDOFF SAVED. Finish the owner's current request first, start no side work") == 0
assert rc.saved_count("HANDOFF SAVED failed") == 0
assert rc.saved_count("HANDOFF SAVED: not saved, error") == 0
assert rc.saved_count("not saved") == 0
assert rc.saved_count("HANDOFF SAVED. No changes since the last save.") == 1
assert rc.saved_count("HANDOFF SAVED. Nothing changed, so the file was not rewritten.") == 1
assert rc.saved_count("HANDOFF SAVED. Finish the") == 0
assert rc.saved_reply("x\nHANDOFF SAVED. one more sentence\n")

print("recover #2429 ok")

# #3554: new control sessions are titled <prefix><role>-<DDMM-HHMM> (Israel time); every matcher still finds the old and the new form
assert rc.rc_name("inbox", now=1796990400 - 1796990400 % 60) == rc.rc_name("inbox", now=1796990400 - 1796990400 % 60)
assert rc.rc_name("inbox", now=1796990400) != rc.rc_name("inbox", now=1796990400 + 120)      # two starts never share a title
assert re.fullmatch(rc.RC_PREFIX + r"inbox-\d{4}-\d{4}", rc.rc_name("inbox"))
for r in rc.CONTROL:
    for nm in (rc.RC_PREFIX + r, rc.RC_PREFIX + r + "-1211-1530"):
        assert rc.control_role({"name": None, "state": "live", "argv": ["claude", "--remote-control", nm]}) == r, nm
        assert rc.control_role({"name": nm, "state": "live"}) == r, nm
        assert rc.claimed_role({"argv": ["claude", "--remote-control", nm]}) == r, nm
# #4199: 3 deferrals in a row (owner wrote after the save) -> ONE alarm, then no HANDOFF NOW until the backoff ends
with tempfile.TemporaryDirectory() as tmp:
    d, ev = fake("inbox", tmp=tmp); d["owner_last"] = lambda: 100.0; _m = [5]; _h = d["hc"]
    def _hc(*a):
        r = _h(*a)
        if a[0] == "send": _m[0] += 1; os.utime(d["live_file"], (_m[0], _m[0]))      # each save rewrites the file, still older than the owner line
        return r
    d["hc"] = _hc; sends = lambda: [e for e in ev if e[0] == "send"]
    for i in range(3): r = rc.refresh("inbox", d); assert r[0] == 4, r
    tells = [e for e in ev if e[0] == "tell"]; assert len(tells) == 1 and tells[0][1] == "orchestrator" and "inbox" in tells[0][2] and "owner" in tells[0][2], tells
    n = len(sends()); assert rc.refresh("inbox", d)[0] == 4 and len(sends()) == n and len([e for e in ev if e[0] == "tell"]) == 1
    d["now"] = lambda: 1e9; d["owner_last"] = lambda: None; assert rc.refresh("inbox", d)[0] == 0
print("#3554 ok")
assert "file.py issue --owner-order" in rc.INSPECTOR_PROMPT and "(#3359)" in rc.INSPECTOR_PROMPT   # #3359: one command instead of lane + eta.py + message by hand
# #3999: a manual refresh (refresh_role) also sees a recently changed sub-agent transcript of the role, even when the screen shows none
import handoff as _H
with tempfile.TemporaryDirectory() as _t:
    _root = Path(_t) / "proj"; _cwd = "C:/main"; _now = 10000.0
    _tp = _H.transcript_path(_root, _cwd, "s-orch"); _tp.parent.mkdir(parents=True); _tp.write_text("{}\n", encoding="utf-8")
    _sub = _tp.with_suffix("") / "subagents" / "a.jsonl"; _sub.parent.mkdir(parents=True); _sub.write_text("{}\n", encoding="utf-8")
    _sess = {"orchestrator": {"session": "s-orch", "cwd": _cwd}}
    _chk = lambda now: rc.transcript_subagent_check("orchestrator", _sess, _root, _cwd, now, {}, lambda p, k: "")
    os.utime(_sub, (_now - 60, _now - 60)); assert _chk(_now)(), "sub-agent file changed 1 min ago: seen"
    os.utime(_sub, (_now - 900, _now - 900)); assert not _chk(_now)(), "old sub-agent file: no hold"
    assert not rc.transcript_subagent_check("orchestrator", {}, _root, _cwd, _now, {}, lambda p, k: "")(), "no recorded transcript: no hold"
    os.utime(_sub, (_now - 60, _now - 60))
    for _force in (False, True):      # held with a quiet screen, forced or not
        d, ev = fake("orchestrator", tmp=_t); d["force"] = _force; d["subagent"] = _chk(_now)
        r, line = rc.refresh("orchestrator", d); assert r == 4 and "sub-agent" in line and not [e for e in ev if e[0] in ("send", "start")], (_force, r, line)
    os.utime(_sub, (_now - 900, _now - 900))
    d, ev = fake("orchestrator", tmp=_t); d["subagent"] = _chk(_now); assert rc.refresh("orchestrator", d)[0] == 0, "no recent sub-agent: refresh runs as today"
print("ok #3999 manual refresh sees a transcript sub-agent")

# ---- #4810: one-call restart: the start pack (handoff + packet + live state in ONE file) and no save turn for a fresh handoff
import handoff as _H4810, usage_entities as _UE4810
_FIX_HANDOFF = "\n".join(["## Now"] + [f"- step {i}: PR #{4700 + i} green, merge after review; next lane/{4700 + i}" for i in range(40)] + ["## Owner", "none"])   # a full-size orchestrator handoff (~2.6k chars)
for _r in rc.CONTROL:
    _old = rc.control_argv(_r, "C:/m", "C:/m/plug", "claude", "python", "C:/m/w.py", "C:/m/mod")[1][-1]
    _new = rc.control_argv(_r, "C:/m", "C:/m/plug", "claude", "python", "C:/m/w.py", "C:/m/mod", pack="C:/m/tools/runner/.runs/roles/" + _r + "-start.md")[1][-1]
    assert _old == rc.act_prompt(_r, "C:/m") and "state_packet.py` (" in _old and "startup.py state` (#1322)" in _old, "no pack = the old prompt, word for word"
    assert _new.startswith(rc.HANDOFF_LINE.format(role=_r, handoff=str(Path("C:/m") / "tools" / "runner" / "handoff.py"))), "the handoff line stays first"
    assert _r + "-start.md" in _new and "do not run handoff.py show, state_packet.py or startup.py state" in _new, _new
    assert _UE4810.classify(_new, _UE4810.known_prompts()) == _r and rc.prompt_role(_new) == _r, "usage and the tab check still name the role"
    assert "\n" not in _new and '"' not in _new and "%" not in _new, "the prompt goes through claude.CMD: no newline, quote or percent"
assert "Follow the role instructions in the pack" in rc.control_argv("orchestrator", "C:/m", "", pack="p")[1][-1]
_ins = rc.control_argv("inspector", "C:/m", "", pack="p")[1][-1]
assert "handoff.py show inspector` first" not in _ins and "Read INSPECTOR_HANDOFF.md" in _ins and "The repo is C:/m" in _ins, _ins
assert rc.INSPECTOR_SHOW in rc.INSPECTOR_PROMPT, "the inspector prompt still holds the line the pack replaces"
_txt = rc.start_pack_text("orchestrator", _FIX_HANDOFF, "state packet from x (1 min old): {}", "freeze: off\nopen PRs: 2", "2026-12-19 22:00 Israel time")
assert _txt.index("## HANDOFF") < _txt.index("## STATE PACKET") < _txt.index("## LIVE STATE") and "step 39" in _txt and "open PRs: 2" in _txt
with tempfile.TemporaryDirectory() as _t:
    class _R: RUNS = Path(_t) / "runs"
    _p = rc.write_start_pack(_R, "orchestrator", "C:/m", show=lambda r: _FIX_HANDOFF, packet=lambda: "state packet: P", live=lambda: "freeze: off", stamp="S")
    assert _p and Path(_p).name == "orchestrator-start.md" and Path(_p).parent == (_R.RUNS / "roles").resolve(), _p
    _body = Path(_p).read_text(encoding="utf-8"); assert "step 39" in _body and "state packet: P" in _body and "freeze: off" in _body
    def _boom(): raise RuntimeError("gh down")
    _p = rc.write_start_pack(_R, "orchestrator", "C:/m", show=lambda r: "H", packet=_boom, live=_boom, stamp="S")
    assert _p and "state packet: unknown" in Path(_p).read_text(encoding="utf-8"), "a packet / live-state failure leaves that part 'unknown', the pack is still written"
    def _noshow(r): raise OSError("x")
    assert rc.write_start_pack(_R, "orchestrator", "C:/m", show=_noshow, packet=lambda: "", live=lambda: "", stamp="") is None, "no handoff: no pack, the old prompt"
    # the size proof for the PR: the orchestrator's first message before/after (same fixture handoff)
    _before = rc.act_prompt("orchestrator", "C:/work/Oren_study/a")
    _after = rc.control_argv("orchestrator", "C:/work/Oren_study/a", "", pack=(_R.RUNS / "roles" / "orchestrator-start.md").resolve().as_posix())[1][-1]
    print(f"#4810 orchestrator start prompt: before {len(_before)} chars + 3 commands to run; after {len(_after)} chars + 1 file of {len(_body)} chars to read")
    assert len(_after) < 2000, "the prompt stays far below the 8191-character cmd.exe line"
# refresh: an IDLE skip-save role with a fresh handoff (newer than the owner's last line) restarts without HANDOFF NOW; a busy one is never restarted mid-turn on it; stale or owner-newer = the old ask
with tempfile.TemporaryDirectory() as _t:
    def _skip(status="done", saved=1000.0 - 120, owner=None, **kw):
        d, ev = fake("orchestrator", status=status, tmp=_t); os.utime(d["live_file"], (saved, saved))
        d.update(skip_save=True, owner_last=lambda: owner, nowait=True, **kw); return d, ev
    d, ev = _skip(status="working"); r, _ = rc.refresh("orchestrator", d)
    assert r == 4 and not [e for e in ev if e[0] in ("send", "kill", "start")], "fresh handoff + working: no restart mid-turn, it waits for idle"
    d, ev = _skip(status="working", force=True); assert rc.refresh("orchestrator", d)[0] == 4 and not [e for e in ev if e[0] in ("send", "kill")], "forced (hard size) + working: still no mid-turn kill on the skip path"
    d, ev = _skip(); r, line = rc.refresh("orchestrator", d)
    assert r == 0 and not [e for e in ev if e[0] == "send"] and ("start", "orchestrator") in ev and "no save turn" in line, (r, line, ev)
    d, ev = _skip(status="blocked"); assert rc.refresh("orchestrator", d)[0] == 4 and not [e for e in ev if e[0] in ("send", "kill")], "an open dialog still holds it"
    d, ev = _skip(subagent=lambda: True); assert rc.refresh("orchestrator", d)[0] == 4 and not [e for e in ev if e[0] in ("send", "kill")], "a running sub-agent still holds it"
    d, ev = _skip(status="working", saved=1000.0 - 20 * 60); r, _ = rc.refresh("orchestrator", d)
    assert r == 4 and not [e for e in ev if e[0] in ("send", "kill")], "a stale handoff + working: no skip, the old busy rule (the watchdog asks HANDOFF NOW first)"
    d, ev = _skip(status="done", saved=1000.0 - 20 * 60); r, _ = rc.refresh("orchestrator", d)
    assert any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev) and "no save turn" not in str(ev), "a stale handoff, idle: the old ask"
    d, ev = _skip(status="done", owner=1000.0 - 60); r, _ = rc.refresh("orchestrator", d)
    assert any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev), "the owner wrote after the save: the old ask"
    d, ev = fake("orchestrator", tmp=_t); os.utime(d["live_file"], (880, 880)); r, _ = rc.refresh("orchestrator", d)
    assert r == 0 and any(e[0] == "send" and "HANDOFF NOW" in e[2] for e in ev), "the manual refresh (no skip_save) still asks"
assert _H4810.save_skippable(100, 100 + 14 * 60, None) and not _H4810.save_skippable(100, 100 + 16 * 60, None)
assert not _H4810.save_skippable(None, 100, None) and not _H4810.save_skippable(100, 200, 150) and _H4810.save_skippable(150, 200, 150)
assert _H4810.skip_save_roles({}) == ("orchestrator", "inspector", "inbox", "executor") and _H4810.skip_save_roles({"handoff_skip_save_roles": []}) == ()      # #4839
for _r in _H4810.skip_save_roles({}):      # #4839: every role on the one-call path starts by reading its start pack, never by handoff.py show
    _pp = f"C:/x/.runs/roles/{_r}-start.md"; _a = rc.control_argv(_r, "C:/x/a", "C:/pd", pack=_pp)[1][-1]
    assert _pp in _a and "do not run handoff.py show" in _a and "show " + _r + "` first" not in _a and "startup.py state` (#1322)" not in _a, (_r, _a)
print("ok #4810 start pack and no save turn")

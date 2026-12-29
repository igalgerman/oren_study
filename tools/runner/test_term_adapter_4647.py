"""#4647: the herdr seam. One thin adapter (term_adapter.py) with 8 verbs (list, read, send, keys, status, run, kill, wait) sits
behind runner.hc / hc_raw / hc_json; herdr is the only backend; the spam gate, the factory marker, the per-tick hc_down skip and the
journal line stay as they were. Part 2: a CI list of the direct hc / hc.exe / herdr-app call sites outside the adapter (allowlist
shrinks with each step-3 group PR).
Run: python3 tools/runner/test_term_adapter_4647.py"""
import os, re, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4647-")
import term_adapter as TA
import ghcache

RUNS = Path(tempfile.mkdtemp(prefix="runs-4647b-"))

class FakeHerdr:
    """A fake backend: records every argv, answers from a table (first word -> (rc, out))."""
    def __init__(self, answers=None): self.calls, self.answers = [], answers or {}
    def call(self, args, timeout=300):
        self.calls.append((tuple(args), timeout))
        return self.answers.get(args[0], (0, ""))

def plain(b):
    """An adapter whose hc goes straight to the backend (the verb mapping alone)."""
    return TA.Terminals(lambda *a, timeout=300: b.call(a, timeout))

# 1 each verb maps to the herdr command it replaced
b = FakeHerdr({"get": (0, 'noise\n{"state": "live", "status": "idle"}\n'), "wait": (0, '{"status": "done"}'), "ls": (0, '{"terminals": []}')})
t = plain(b)
assert t.list() == (0, '{"terminals": []}') and b.calls[-1][0] == ("ls", "--json")
assert t.read("w1", lines=400) == (0, "") and b.calls[-1][0] == ("read", "w1", "--lines", "400")
t.send("w1", "hello"); assert b.calls[-1][0] == ("send", "w1", "hello")
t.keys("w1", "down", "enter"); assert b.calls[-1][0] == ("keys", "w1", "down", "enter")
assert t.status("w1") == {"state": "live", "status": "idle"} and b.calls[-1][0] == ("get", "w1", "--json")
t.run("--bg", "--name", "w2", "claude"); assert b.calls[-1][0] == ("run", "--bg", "--name", "w2", "claude")
t.kill("w1"); assert b.calls[-1][0] == ("kill", "w1")
assert t.wait("w1", timeout_s=120) == {"status": "done"} and b.calls[-1][0] == ("wait", "w1", "--timeout", "120", "--json")
assert set(TA.VERBS) == {"list", "read", "send", "keys", "status", "run", "kill", "wait"}
assert t.status("gone") == {"state": "live", "status": "idle"}      # same parse as the old hc_json: last JSON line wins
assert TA.parse_json("no json here") == {} and TA.parse_json("") == {}

# 2 raw: the factory marker is added to a send, other verbs untouched; the journal line is written for a send
b = FakeHerdr()
assert TA.raw(("send", "inbox", "please look"), b, RUNS) == (0, "")
assert b.calls[-1][0] == ("send", "inbox", "[factory>inbox] please look"), b.calls
TA.raw(("send", "inbox", "[orchestrator>inbox] x"), b, RUNS); assert b.calls[-1][0][2] == "[orchestrator>inbox] x", "a marked text keeps its own marker"
TA.raw(("read", "inbox", "--lines", "40"), b, RUNS); assert b.calls[-1][0] == ("read", "inbox", "--lines", "40")
assert any("message_sent" in p.read_text(encoding="utf-8", errors="replace") for p in RUNS.rglob("*") if p.is_file()), "journal line for a send"

# 3 a timeout (rc 124) in a watchdog tick: the next hc call of the same tick is skipped (one hung hc call per tick)
b = FakeHerdr({"ls": (124, "timed out after 30s")})
ghcache._TICK.cap = 60; ghcache._TICK.hc_down = False
try:
    assert TA.raw(("ls", "--json"), b, RUNS) == (124, "timed out after 30s")
    rc, out = TA.raw(("read", "w1"), b, RUNS)
    assert rc == 124 and out.startswith("skipped") and len(b.calls) == 1, (rc, out, b.calls)
finally:
    ghcache._TICK.cap = None; ghcache._TICK.hc_down = False
b = FakeHerdr({"ls": (124, "timed out after 30s")})        # outside a tick: no skip
TA.raw(("ls",), b, RUNS); TA.raw(("ls",), b, RUNS); assert len(b.calls) == 2

# 4 a missing hc binary: the herdr backend answers rc 127 (no crash)
def no_binary(argv, timeout=None): raise FileNotFoundError(2, "No such file or directory", argv[0])
h = TA.Herdr(lambda: "/no/such/hc", no_binary)
rc, out = h.call(("send", "x", "y"))
assert rc == 127 and "cannot start hc" in out, (rc, out)
def too_long(argv, timeout=None):
    e = FileNotFoundError(2, "The filename or extension is too long"); e.winerror = 206; raise e
assert "too long" in TA.Herdr(lambda: "hc", too_long).call(("send", "x", "y"))[1]
import runner as R
REAL_RUN = R.run
R.USE_HERDR = False
took, hidden = [], []
R.starts.take = lambda n, name: took.append((n, name))
R.claude_hidden = lambda prompt, cwd, tools, log, model=None, effort=None: (hidden.append(prompt), "work\nRESULT: DONE x")[1]
assert R.agent("run-1", "do it", ".", [], "x.log", "RESULT:", 1, "worker") == ("work\nRESULT: DONE x", "RESULT: DONE x")
assert hidden == ["do it"] and took == [(1, "run-1")]

# 5 gated: a send the spam gate drops never reaches the backend and reports rc 0; a delivered one is recorded
sent = []
raw = lambda *a, timeout=300: (sent.append(a), (0, ""))[1]
rc, out = TA.gated(("send", "inspector", "FYI: ROY ACK dt-xyz, no action needed"), raw, RUNS)
assert rc == 0 and "spam gate" in out and not sent, (rc, out, sent)
assert TA.gated(("send", "inspector", "TASK: please run the check"), raw, RUNS)[0] == 0 and len(sent) == 1
assert TA.gated(("ls",), raw, RUNS) == (0, "") and len(sent) == 2, "non-send commands are untouched"

# 6 runner.hc / hc_raw / hc_json call the adapter, same results as before for the same inputs
calls = []
R.run = lambda cmd, **kw: (calls.append((cmd, kw.get("timeout"))), (0, '{"state": "live"}'))[1]
R.HC = "/x/hc"; R.RUNS = RUNS
assert R.hc_raw("send", "orchestrator", "hi", timeout=30) == (0, '{"state": "live"}')
assert calls[-1] == (["/x/hc", "send", "orchestrator", "[factory>orchestrator] hi"], 30), calls[-1]
assert R.hc_json("get", "w1", "--json") == {"state": "live"} and calls[-1] == (["/x/hc", "get", "w1", "--json"], 300)
assert R.hc("send", "inspector", "FYI: ROY ACK dt-abc, no action needed")[0] == 0 and calls[-1][0][1] == "get", "gated in runner.hc"
assert isinstance(R.TERMS, TA.Terminals) and R.TERMS.status("w1") == {"state": "live"}

# 6b (#4995 group a) the dot's send paths: dot_ops task_* and spam_gate.send_via hand a seam argv (term_adapter.CMD) to the dot's
# command runner; dot_ops._run passes it to runner.hc_raw (marker, journal, hc_down skip), never to a subprocess hc
import dot_ops as DO, spam_gate as SG
assert DO.commands("task_orchestrator", {"text": "look"}, "o/r") == [TA.CMD, "send", "orchestrator", "[from the dot] look"]
assert DO.commands("task_executor", {"text": "look"}, "o/r") == [TA.CMD, "send", "executor", "[from the dot] look"]
seen = []
real_hc_raw = R.hc_raw
R.hc_raw = lambda *a, timeout=300: (seen.append((a, timeout)), (0, "sent"))[1]
try:
    assert DO._run([TA.CMD, "send", "orchestrator", "[from the dot] look"]) == (0, "sent")
    assert seen[-1] == (("send", "orchestrator", "[from the dot] look"), 300), seen
    assert SG.send_via(DO._run, "inspector", "please check lane 3", RUNS) == (0, "sent")
    assert seen[-1][0] == ("send", "inspector", "[dot>inspector] please check lane 3"), seen
finally:
    R.hc_raw = real_hc_raw

# 6c (#4998 group d) the watchdog's owner-task restart / close: the argv goes to runner.hc (skip, marker, journal), not to a subprocess hc
import watchdog as W
seen = []
real_hc = R.hc
R.hc = lambda *a, timeout=300: (seen.append((a, timeout)), (7, "x"))[1]
try:
    assert W._seam_run(60)([TA.CMD, "kill", "owner-task-9"]) == 7 and seen == [(("kill", "owner-task-9"), 60)], seen
finally:
    R.hc = real_hc

# 6d (#4996 group b) owner_task (close, spawn, follow-up, move, ls) and gov_agent.talk: the argv goes to runner.hc, herdr-app still to runner.run
import owner_task as OT, gov_agent as GA, fast_path as FP
seen, ran = [], []
real_hc, real_run, real_finish = R.hc, R.run, FP.finish
R.hc = lambda *a, timeout=300: (seen.append((a, timeout)), (0, "owner-task-9"))[1]
R.run = lambda c, **kw: (ran.append(c), (0, ""))[1]
FP.finish = lambda *a, **k: "merged"
try:
    assert OT._run(["herdr-app", "ls"]) == (0, "") and ran == [["herdr-app", "ls"]] and not seen
    assert OT._run(OT.spawn_cmd(TA.CMD, 9, "t", "local", "."))[0] == 0 and seen[-1][0][:2] == ("run", "--bg"), seen
    assert OT._run([TA.CMD, "ls"]) == (0, "owner-task-9") and seen[-1] == (("ls",), 30), seen
    assert OT.main(["follow-up", "9", "--same-task", "more"]) == 0 and seen[-1][0][:2] == ("send", "owner-task-9"), seen
    R.gh = lambda *a, **k: (0, "")
    del seen[:]; assert OT.main(["move", "9", "10"]) == 0 and [a[:2] for a, _ in seen] == [("send", "owner-task-9")], seen
    del seen[:]; OT.end(9, "DONE u", None, "local", "d", "t", [], ".", logpath=str(RUNS / "ot.log"))
    assert seen == [(("kill", "owner-task-9"), 30), (("rm", "owner-task-9"), 30)], seen
    import recover
    recover.spaces = lambda r: []; recover.pick_space = lambda *a: ""; recover.control_space = lambda r: ""
    del seen[:]; assert GA.talk("talk", RUNS, {}, page="PAGE")[0] and seen[0][0][:2] == ("run", "--bg") and "governor" in seen[0][0], seen
finally:
    R.hc, R.run, FP.finish = real_hc, real_run, real_finish
assert ran == [["herdr-app", "ls"]], "no hc call may reach runner.run"

# 6e (#4997 group c) remote.py's cloud start (rm, run, wait, read) through its default command runner: every argv goes to runner.hc
import remote as RM
seen = []
real_hc, real_take = R.hc, RM.starts.take
R.hc = lambda *a, timeout=300: (seen.append(a), (0, "Created cloud session https://claude.ai/code/session_ab" if a[0] == "read" else ""))[1]
RM.starts.take = lambda *a: None
try:
    assert RM.start(9, "t", ".", sleep=lambda s_: None)["session"] == "session_ab"
    assert [a[0] for a in seen] == ["rm", "run", "wait", "read"], seen
    assert seen[0] == ("rm", "remote-9") and seen[1][1] == "--bg" and seen[2] == ("wait", "remote-9", "--timeout", "180", "--json"), seen
finally:
    R.hc, RM.starts.take = real_hc, real_take

# 6f (#4999 group e) the runner's `hc run` command lists (worker window, pass, issue run, lanes poller) are seam argvs: R.run hands
# them to runner.hc_raw (marker, journal, hc_down skip; the spam gate reads only `send`); the log file keeps the real hc line
seen = []
real_hc, real_parent, real_space, fake_run = R.hc_raw, R.parent_args, R._SPACE, R.run
R.run = REAL_RUN
R.hc_raw = lambda *a, timeout=300: (seen.append((a, timeout)), (7, "out"))[1]
R.parent_args, R._SPACE = lambda: [], ""
try:
    cmds = [R.worker_run_cmd("issue-9", ".", 9, "worker"), R.pass_cmd("run-pass-9", ""), R.run_cmd("run-9", ["9"], "")]
    assert all(c[:2] == [TA.CMD, "run"] for c in cmds), cmds
    for c in cmds:
        del seen[:]; assert R.run(c, timeout=60) == (7, "out") and seen == [(tuple(c[1:]), 60)], seen
    log_ = RUNS / "seam.log"; R.run(cmds[0], log=str(log_))
    assert f"$ {R.HC} run --bg" in log_.read_text(encoding="utf-8") and "[exit 7]" in log_.read_text(encoding="utf-8")
finally:
    R.hc_raw, R.parent_args, R._SPACE, R.run = real_hc, real_parent, real_space, fake_run

# 7 CI (#4647 step 3): no direct hc / hc.exe / herdr-app call site outside the adapter, except the allowlist.
# Each step-3 group PR removes its lines; at the end only the herdr-only UI mods (herdr-app do / ls of spaces / app start) stay.
ROOT = HERE.parent.parent
CALL = re.compile(r"""\[\s*(?:\w+\.)?(?:HC|HERDR_APP)\b|\[\s*["']hc(?:\.exe)?["']\s*,|get\(\s*["']HC["']\s*,\s*["']hc["']\s*\)|herdr-app\.exe""")
ALLOW = {      # file: number of direct call sites (group of step 3 that removes it)
    "tools/runner/runner.py": 2,          # (e) done (#4999); herdr-only UI: herdr-app space ls, tab.settle
    "tools/runner/recover.py": 2,         # (c) done (#4997); herdr-only UI: herdr-app space ls, app start
    "tools/runner/watchdog.py": 2,        # (d) done (#4998); herdr-only UI: terminal.pin
}
found, unmarked = {}, []
for p in sorted((ROOT / "tools").rglob("*.py")):
    rel = p.relative_to(ROOT).as_posix()
    if p.name.startswith("test_") or p.name == "term_adapter.py" or "/.runs/" in rel: continue
    for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        code = line.split("  #")[0]
        if CALL.search(code):
            found.setdefault(rel, []).append(f"{rel}:{i}")
            if "herdr-only UI mod" not in line: unmarked.append(f"{rel}:{i}")
over = [s for f, sites in found.items() if len(sites) > ALLOW.get(f, 0) for s in sites]
assert not over, "direct hc / herdr-app call sites outside tools/runner/term_adapter.py (use runner.hc / runner.TERMS):\n" + "\n".join(over)
stale = {f: (n, len(found.get(f, []))) for f, n in ALLOW.items() if len(found.get(f, [])) < n}
assert not stale, f"allowlist larger than the real call sites, shrink it: {stale}"
assert not unmarked, "an allowed site is a herdr-only UI mod and says so on its line ('herdr-only UI mod'):\n" + "\n".join(unmarked)
print("test_term_adapter_4647: ok")

"""#5323 One machine holds each role group: the settings and one shared record must agree, else this machine starts and merges nothing for that group.
Two and three named machines as settings and run folders; the shared record is a fake (no GitHub, no second machine). Run: python3 tools/runner/test_placement_5323.py"""
import base64, contextlib, io, itertools, json, os, subprocess, sys, tempfile, types
from pathlib import Path
os.environ["OREN_TEST"] = "1"
if "--drive" not in sys.argv: os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5323-")
os.environ.pop("OREN_ROLE", None)
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import placement as P

ALL = {"control": "pc", "owner_tasks": "pc", "codex": "pc"}
def cfg(me, groups=ALL, names=("pc", "server"), sessions=None):
    return {"this_machine": me, "machines": {n: {"sessions": (sessions or {}).get(n, [])} for n in names}, "groups": dict(groups)}
def rec(**groups): return lambda: json.dumps({"groups": {**ALL, **groups}})
def none(): raise AssertionError("the record was read")
def unwritten(): raise P.NeverWritten("it was never written")
def state(group, c, read): return P.status(group, c, read)[0]

def drive(prog, args):
    """In a child: the real main() of one start point on the machine PLACED names; every outside command is faked and logged."""
    import time, urllib.request
    c, record = json.loads(os.environ["PLACED"])
    def fake(cmd, **kw):
        a = list(map(str, cmd))
        with open(Path(os.environ["RUNNER_RUNS"]).parent / "calls", "a", encoding="utf-8") as f: f.write(" ".join(a)[:300] + "\n")
        return subprocess.CompletedProcess(a, 0, '{"terminals": []}' if "ls" in a else "[]", "")
    def no_net(*a, **k): raise OSError("no network in this test")
    class Started:
        def __init__(self, cmd, **kw): fake(cmd)
    subprocess.run, subprocess.Popen, urllib.request.urlopen = fake, Started, no_net
    time.sleep = lambda s: None
    def read():
        if record is None: raise OSError("GitHub does not answer")
        return json.dumps(record)
    P.load_cfg, P.read_record = (lambda: c), read
    m = __import__(prog); sys.argv = [f"{prog}.py", *args]
    if prog == "watchdog": m.start_fast = lambda: None; m.tick = lambda: fake(["TICK"])
    return m.main()

if "--drive" in sys.argv:
    k = sys.argv.index("--drive"); sys.exit(drive(sys.argv[k + 1], sys.argv[k + 2:]))

def start(prog, *args, c, record):
    """-> (output, [outside commands], run folder) of one start point in a new process."""
    t = Path(tempfile.mkdtemp(prefix="placed-")); (t / "runs").mkdir()
    env = {**os.environ, "RUNNER_RUNS": str(t / "runs"), "HOME": str(t), "OREN_HOME": str(t / "private"), "PLACED": json.dumps([c, record])}
    p = subprocess.run([sys.executable, __file__, "--drive", prog, *args], env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == (4 if "refresh" in args else 0), (prog, args, p.returncode, (p.stdout + p.stderr)[-900:])
    return p.stdout + p.stderr, (t / "calls").read_text(encoding="utf-8").splitlines() if (t / "calls").exists() else [], t / "runs"

# 1. the settings name the groups and their machine; the control block moves only as a whole
assert set(P.GROUPS) == {"control", "owner_tasks", "codex"}
import localcfg
assert set(localcfg.load(HERE)["groups"]) == set(P.GROUPS), "config.toml names every group"
assert state("control", cfg("pc"), rec()) == "here" and state("control", cfg("server"), rec()) == "away"
split = {**ALL, "owner_tasks": "server"}
assert [state(g, cfg("server", split), rec(owner_tasks="server")) for g in ("control", "owner_tasks", "codex")] == ["away", "here", "away"]
for bad, word in (({**ALL, "inbox": "server"}, "inbox"), ({"control": "pc", "owner_tasks": "pc"}, "codex"), ({**ALL, "control": "vps"}, "vps")):
    st, why = P.status("control", cfg("pc", bad), rec()); assert st == "unknown" and word in why, (bad, st, why)
st, why = P.status("control", cfg("pc", sessions={"server": ["executor"]}), rec())
assert st == "unknown" and "executor" in why, "one role of the control block cannot live elsewhere"
assert state("control", cfg("pc", sessions={"server": ["owner-task-*"], "pc": ["executor"]}), rec()) == "here"
assert state("control", cfg("laptop"), rec()) == "unknown", "a machine that is not in the list holds nothing"

# 2. two instances with conflicting settings: at no moment do both hold the group, and each one raises one alarm
server_cfg = {**ALL, "control": "server"}
for r in (rec(), rec(control="server")):
    got = [state("control", cfg("pc"), r), state("control", cfg("server", server_cfg), r)]
    assert got.count("here") == 1 and got.count("unknown") == 1, got
def broken(): raise OSError("no answer")
for r in (broken, lambda: "{torn", lambda: "[]", lambda: '{"groups": {}}', lambda: '{"groups": []}'):
    assert state("control", cfg("pc"), r) == "unknown" == state("control", cfg("server"), r)
assert state("codex", cfg("pc"), rec(control="server")) == "here", "only the group that disagrees stops"
# names empty here (the split is set on one machine first, or a machine was forgotten, or emptied first): the record decides
empty = {k: "" for k in ALL}
assert state("control", cfg("pc", empty), rec(control="server")) == "unknown"
for c in (cfg("pc", empty), cfg("server", empty), cfg("pc", {}), cfg("vps", empty, ("pc", "server", "vps"))):
    for r in (rec(), rec(control="server"), broken, lambda: "{torn", lambda: "[]", lambda: '{"groups": []}'):
        assert all(state(g, c, r) == "unknown" for g in P.GROUPS), c
    runs, said, clock = Path(tempfile.mkdtemp()), [], itertools.count(0, P.LASTS_S)      # every check is LASTS_S after the one before
    ask = lambda read: P.why_not("control", runs, c, read, lambda g, t: said.append(g) or True, now=next(clock))
    assert "server" in ask(rec(control="server")) and ask(rec(control="server")) and said == ["control"], "one alarm"
    assert not ask(unwritten) and not ask(lambda: json.dumps({"groups": empty})) and ask(broken) and len(said) == 1 and ask(broken) and len(said) == 2
for me, c in (("pc", cfg("pc")), ("server", cfg("server", server_cfg))):
    runs, said, clock = Path(tempfile.mkdtemp()), [], itertools.count(0, P.LASTS_S)
    ask = lambda read: P.why_not("control", runs, c, read, lambda g, t: said.append((g, t)) or True, now=next(clock))
    assert ask(broken) and ask(broken) and ask(broken) and len(said) == 1 and said[0][0] == "control", said
    good = rec(control=c["groups"]["control"])
    assert not ask(good) and len(said) == 1
    assert ask(broken) and len(said) == 1 and ask(broken) and len(said) == 2, "a new fault after a good read is a new alarm"
runs, said = Path(tempfile.mkdtemp()), []
for k, sent in enumerate((False, False, True)):
    P.why_not("control", runs, cfg("pc"), broken, lambda g, t: said.append(t) or sent, now=k * P.LASTS_S)
assert len(said) == 2, "an alarm that did not go out is tried again"
assert P.why_not("control", runs, cfg("server"), rec(), lambda g, t: said.append(t)) and len(said) == 2, "held by the other machine is no fault"

# #6665: one failed or skipped read waits for the next pass; only a read that stays failed alarms, and its text asks for no settings change
def skipped(): return P.read_record(lambda *a: (124, "skipped: no time left for GitHub (quick budget spent)"))
def down502(): return P.read_record(lambda *a: (1, "gh: HTTP 502"))
assert P.LASTS_S >= 10 * 60
for c in (cfg("pc"), cfg("pc", empty)):      # split here, and empty names where the record decides
    runs, said = Path(tempfile.mkdtemp()), []
    ask = lambda read, now: P.why_not("control", runs, c, read, lambda g, t: said.append(t) or True, now=now)
    good = rec() if c["groups"]["control"] else unwritten
    for t, read in ((0, down502), (60, good), (P.LASTS_S + 60, skipped), (P.LASTS_S + 120, good)):      # failed reads with a good one between
        assert bool(ask(read, t)) == (read is not good), "a failed read still holds the start"
    assert not said, ("one failed read is no alarm", said)
    t0 = 10_000
    assert ask(down502, t0) and ask(skipped, t0 + P.LASTS_S - 1) and not said, "not lasting yet"
    assert ask(down502, t0 + P.LASTS_S) and ask(down502, t0 + 2 * P.LASTS_S) and len(said) == 1, ("a lasting failure: one alarm", said)
    assert "cannot be read" in said[0] and "change no setting" in said[0], said[0]
    assert not any(w in said[0] for w in ("placement.py record", "clear", "[groups] in config")), said[0]
# a real disagreement is told at once, also after the alarm of a lasting failure
runs, said = Path(tempfile.mkdtemp()), []
ask = lambda read, now: P.why_not("control", runs, cfg("pc"), read, lambda g, t: said.append(t) or True, now=now)
ask(broken, 0); ask(broken, P.LASTS_S); ask(rec(control="server"), P.LASTS_S + 60)
assert len(said) == 2 and "placement.py record" in said[1], said
runs, said = Path(tempfile.mkdtemp()), []
assert ask(rec(control="server"), 0) and len(said) == 1 and ask(broken, 60) and ask(rec(control="server"), 120) and len(said) == 1, "one failed read does not repeat a told alarm"
for read in (unwritten, lambda: "{torn"):      # GitHub answered: the record itself is wrong, told at once
    runs, said = Path(tempfile.mkdtemp()), []
    assert ask(read, 0) and len(said) == 1 and "placement.py record" in said[0], said
# the record: written from the settings, with the group and machine names only; a name that could carry more is refused
class GitHub:
    """The contents and git calls placement.py makes."""
    def __init__(self): self.text, self.sha, self.calls = None, 0, []
    def __call__(self, *a, body=None):
        self.calls.append(a); path = next(x for x in a if x.startswith("repos/"))
        if "/contents/" in path and "PUT" not in a:
            return (0, json.dumps({"content": base64.b64encode(self.text.encode()).decode(), "sha": str(self.sha)})) if self.text is not None else (1, "gh: Not Found (HTTP 404)")
        if "/contents/" in path:
            if body["sha"] != str(self.sha): return 1, "gh: HTTP 409"
            self.text = base64.b64decode(body["content"]).decode()
        elif path.endswith("/git/trees"): self.new = body["tree"][0]["content"]
        elif path.endswith("/git/refs"): self.text = self.new
        self.sha += 1
        return 0, json.dumps({"sha": "x"})
g = GitHub(); full = {**cfg("pc"), "machines": {"pc": {"open": ["ssh", "secret-host"], "sessions": ["inbox"]}, "server": {}}, "slack_token": "secret"}
assert P.write_record(full, g) == "" and json.loads(g.text) == {"groups": ALL}, "group and machine names, nothing else"
assert P.read_record(g) == g.text and P.write_record(cfg("pc", split), g) == "" and json.loads(g.text)["groups"] == split
assert "machine name" in P.write_record(cfg("pc", {**ALL, "codex": "me@10.0.0.1"}, names=("pc", "me@10.0.0.1")), g) and json.loads(g.text)["groups"] == split
assert P.write_record({"this_machine": "pc", "machines": {"pc": {}}}, g) and json.loads(g.text)["groups"] == split, "nothing to write with one machine"
# the way back to 'not split': clear, only with empty names here; then no machine is held back, and a machine that still has names holds nothing
assert "still names" in P.clear_record(cfg("pc", split), g) and json.loads(g.text)["groups"] == split
assert state("control", cfg("pc", empty), lambda: P.read_record(g)) == "unknown"
assert P.clear_record(cfg("pc", empty), g) == "" and state("control", cfg("pc", empty), lambda: P.read_record(g)) == "here"
assert state("control", cfg("server", server_cfg), lambda: P.read_record(g)) == "unknown"
g0 = GitHub(); assert state("control", cfg("pc", empty), lambda: P.read_record(g0)) == "here", "a real 404 = never written"
assert P.clear_record(cfg("pc", empty), g0) == "" and g0.text is None
assert P.clear_record(cfg("pc", empty), lambda *a, **k: (1, "gh: HTTP 502")) and state("control", cfg("pc", empty), lambda: P.read_record(lambda *a: (1, "gh: HTTP 502"))) == "unknown"

# 6. one machine: as before, the record is never read; several with no holder named and a record that was never written: as before
for c, r in (({"this_machine": "pc", "machines": {"pc": {}}, "groups": ALL}, none), ({}, none), (cfg("pc", {}), unwritten), (cfg("server", empty), unwritten)):
    assert all(P.status(g, c, r) == ("here", "") for g in P.GROUPS), c
assert P.why_not("control", runs) == "", "the settings of this repo: one machine"
# ... but settings that broke after a split are no way back to 'one machine'
runs = Path(tempfile.mkdtemp()); P.why_not("control", runs, cfg("server"), rec())
P.local_error = lambda: "config.local.toml ignored (torn)"
assert "torn" in P.why_not("control", runs, {"this_machine": "pc", "machines": {"pc": {}}}, none, lambda g, t: True)
assert P.why_not("control", Path(tempfile.mkdtemp()), {"this_machine": "pc", "machines": {"pc": {}}}, none) == ""
P.local_error = lambda: ""

# 7. three machines: each group can go to any of them and back, and only the holder has it
names = ("pc", "server", "vps")
for group in P.GROUPS:
    for holder in ("server", "vps", "pc"):
        groups = {**ALL, group: holder}; r = lambda: json.dumps({"groups": groups})
        assert [n for n in names if state(group, cfg(n, groups, names), r) == "here"] == [holder]
        assert [n for n in names if state(group, cfg(n, groups, names), r) == "away"] == [n for n in names if n != holder]

# 3. runner pass, single run, poller, watchdog and recover on a machine that does not hold the control block (the other one has it / the record is not readable)
def started(calls):      # by the file name of each word: the repo's own folder may have such a name in its path
    return [x for x in calls if x.split()[0] in ("gh", "TICK") or any(Path(w).name.startswith(("runner.py", "run-pass", "claude")) for w in x.split())]
cases = [(prog, args, say, cfg("server"), record) for record, say in (({"groups": ALL}, "pc"), (None, "record")) for prog, args in
         (("runner", ()), ("runner", ("42",)), ("runner", ("--lanes",)), ("runner", ("7", "--resolve-pr")), ("watchdog", ("--once",)), ("recover", ("--open",)), ("recover", ("refresh", "inbox")), ("recover", ()))]
# the same starts by the holder do reach GitHub, the terminal tool or the tick, also after a move to the third machine
moved = moved_vps = {**ALL, "control": "vps"}
cases += [(prog, args, "", c, record) for c, record in ((cfg("pc"), {"groups": ALL}), (cfg("vps", moved, names), {"groups": moved})) for prog, args in (("runner", ()), ("watchdog", ("--once",)), ("recover", ()))]
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(4) as pool: results = list(pool.map(lambda k: start(k[0], *k[1], c=k[3], record=k[4]), cases))
for (prog, args, say, c, record), (out, calls, runs) in zip(cases, results):
    if not say: assert started(calls), (prog, c["this_machine"])
    elif (prog, args) == ("recover", ()): assert not started(calls) and any("watchdog.py" in x for x in calls), ("recover starts only the watchdog, which carries the messages", calls)
    else:
        assert not started(calls), (prog, args, record, calls)
        if prog != "watchdog": assert say in out, (prog, args, out[-500:])

# in this process: the machine `me` with a shared record, or without a connection to it
import freeze, recover as RC, runner as R, watchdog as W, owner_task as OT, handoff as H, codex_task as CT, beatcheck as BC, providers as PV, alerts, msg
def on(me, groups=ALL, record=None, names=("pc", "server"), down=False):
    R.RUNS = OT.RUNS = Path(tempfile.mkdtemp(prefix="runs-on-")); P.load_cfg = lambda: cfg(me, groups, names); W._place.clear()
    def read():
        if down: raise OSError("GitHub does not answer")
        return json.dumps({"groups": record or groups})
    P.read_record = read
alarms = []; whole_raise = alerts.raise_alarm; alerts.raise_alarm = lambda rule, subject, text, *a, **k: alarms.append((rule, subject)) or "told"
W.log = lambda m: None

# 3 + 4. the watchdog's restarts and recover: a role of the other machine is not missing, also with the link and GitHub down
starts = []; real_start = RC.start_control; hc_calls = []
R.hc = lambda *a, **k: (hc_calls.append(a), (0, '{"terminals": []}'))[1]
rows = [{"name": "shell", "state": "live", "address": "a1"}]
def check(): starts.clear(); W.check_control(rows, now=1000.0, sleep=lambda s: None, reread=lambda: rows); return list(starts)
RC.start_control = lambda R_, name, sid=None: starts.append(name) or 0
R.CFG = {**R.CFG, "control_health": False}
for kw in (dict(me="server"), dict(me="server", down=True)): on(**kw); assert check() == [] and check() == []
on("pc"); assert set(check()) == set(RC.CONTROL), "the holder does start a missing role"
RC.start_control = real_start
for kw in (dict(me="server"), dict(me="server", down=True)):
    on(**kw); hc_calls.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        assert all(RC.start_control(R, r) for r in RC.CONTROL) and RC.refresh_role(R, "inbox")[0] == 4
    assert not hc_calls, "nothing is asked, killed or started"
# owner workers of another machine: no tab here is no news (never stale, never gone)
seen = []; real = OT.reconcile; W.importlib = types.SimpleNamespace(reload=lambda m: m)
OT.reconcile = lambda ws, terms, now, **k: seen.append(terms) or []; OT.governor_tick = lambda *a, **k: None
import startup; startup._cache = lambda *a: {"open": [], "closed": [], "prs": []}
W.windows = lambda: rows; W.OQ = types.SimpleNamespace(open_list=lambda: [])
for me, known in (("pc", False), ("server", True)):
    on(me, split); W._otask["last"] = 0; W.owner_task_tick(); assert (seen.pop() is not None) == known, me
worker = [{"issue": 5, "where": "local", "state": "running"}]
assert real(worker, None, 0) == [] and real(worker, {}, 0)
# the tick itself: without the control block only the messages, with it all steps; the change needs no restart
ticks, steps = [], []; W.tick = lambda: ticks.append(1); W.step = lambda name, fn, *a, **k: steps.append(name)
on("server"); W.turn(); W.fast_pass(); assert not ticks and steps == ["codex_fix_tick", "jobq_kick"], steps
moved = {**ALL, "control": "server"}; steps.clear()
P.load_cfg, P.read_record = (lambda: cfg("server", moved)), (lambda: json.dumps({"groups": moved}))
W.turn(); W.fast_pass(); assert ticks and "board_tick" in steps
# a machine that holds only the owner-task workers looks after them: their check and their context restart; its alarms go over the link to the orchestrator
ticks.clear(); steps.clear(); real_bg, W.bg_step = W.bg_step, lambda name, fn, *a, **k: steps.append(name)
on("server", split); W.turn(); assert not ticks and steps == ["codex_fix_tick", "ghcache_tick", "owner_task_tick", "stuck_ladder_tick", "windows", "handoff_tick"], steps
over, real_send = [], msg.send; msg.send = lambda frm, to, kind, text, **k: over.append((to, kind)) or {"rc": 0}
real_raise, alerts.raise_alarm = alerts.raise_alarm, lambda *a, **k: over.append(k["orch_state"]) or k["tell"]("x")
hc_calls.clear(); W.alarm("OWNER-WORKER-IDLE", "#9", "idle"); W._send_to("orchestrator", "a failed restart")
assert over == ["live", ("orchestrator", "ALARM"), ("orchestrator", "ALARM")] and not hc_calls, (over, hc_calls)
msg.send, alerts.raise_alarm, W.bg_step = real_send, real_raise, real_bg
# #6061: its stuck ladder is the real one, for its workers only: the first action on an idle worker's tab; what belongs to the control block (PRs, labels, cards, roles, passes) is not even read
import stuck_wire as SW, stuck_ladder as SL
kept_sw, kept_dry = (SW.acts, SW.note_on_item, SW.pr_rows, SW.label_state), R.DRY; R.DRY = False
def ladder():
    """One pass of the real turn's ladder step for an idle worker with open items -> what it read and did."""
    on("server", split); now = __import__("time").time(); did = []
    (R.RUNS / "owner_task.json").write_text(json.dumps({"workers": [{"issue": 9, "where": "local", "state": "running"}]}), encoding="utf-8")
    (R.RUNS / "working.json").write_text(json.dumps({"at": now, "n": 0, "ready": 5, "ready_nums": [], "held": {}}), encoding="utf-8")
    OT.PROGRESS_DIR = str(R.RUNS); Path(OT.progress_path(9)).write_text(PROGRESS, encoding="utf-8")
    startup._cache = lambda *a: {"open": [{"number": 9, "title": "t", "body": "", "labels": [{"name": "owner-worker"}]}], "closed": [], "prs": [], "lanes": {}, "open_complete": True}
    terms = [{"name": "owner-task-9", "state": "live", "status": "idle", "address": "b"}, {"name": "inbox", "state": "live", "status": "blocked", "address": "a", "labels": {"role": "inbox"}}]
    R.hc = lambda *a, **k: (did.append("role read"), (0, "x"))[1] if a[0] == "read" else (0, json.dumps({"terminals": terms}))
    SW.pr_rows = lambda *a, **k: did.append("prs") or []; SW.label_state = lambda *a, **k: did.append("labels")
    SW.acts = lambda W_, now_: {r: (lambda f, r=r: did.append((r, f["item"])) or (True, "ok")) for rungs in SL.LADDER.values() for r in rungs}
    SW.note_on_item = lambda W_: lambda f, line: None
    W._stuckl.update(last=0.0, idle={"owner-task-9": now - 3600}); W.step = lambda name, fn, *a, **k: fn(*a, **k) if name == "stuck_ladder_tick" else None
    W.turn(); return did
PROGRESS = "## Open\n- [ ] a step\n"; assert OT.open_items(PROGRESS)
import owner_q; real_open, owner_q.open_list = owner_q.open_list, lambda *a, **k: []
got = ladder(); assert got == [("continue", "owner-task-9")], got
# ... and when its actions did not help, the ONE alarm is stored for the inspector's machine (the real alarm, message and link code; no tab here is written to); an item of the control block left in the state is not 'resolved' by it
import link
def ladder_again():
    """The next pass, an hour later: the same worker is still idle."""
    f = R.RUNS / SL.STATE; st = json.loads(f.read_text(encoding="utf-8"))
    for e in st["items"].values(): e["first"] -= 3600; e["last"] -= 3600
    st["items"].setdefault("pr_red:77", {"first": 1, "tries": 2, "last": 1, "alarmed": True, "told": False, "log": []})
    f.write_text(json.dumps(st), encoding="utf-8"); W._stuckl["last"] = 0.0; W.turn()
    return json.loads(f.read_text(encoding="utf-8"))["items"]
sent, quiet_hc = [], R.hc; R.hc = lambda *a, **k: sent.append(a) or (1, "no such tab") if a[0] == "send" else quiet_hc(*a, **k)
kept_link, link.load_cfg = link.load_cfg, lambda: cfg("server", split); fake_raise, alerts.raise_alarm = alerts.raise_alarm, whole_raise
os.environ.pop("OREN_TEST")      # msg.send stores nothing under it; every outside channel is faked here
try: items = [ladder_again() for _ in range(3)][-1]
finally: os.environ["OREN_TEST"] = "1"
left = [e for e in link.waiting() if "STUCK owner-task-9" in e["text"]]
assert got == [("continue", "owner-task-9"), ("restart", "owner-task-9")] and not sent, (got, sent)
assert [(e["to"], e["dest"], e["kind"]) for e in left] == [("inspector", "pc", "ALARM")], left
assert items["pr_red:77"]["alarmed"], items
link.load_cfg, alerts.raise_alarm = kept_link, fake_raise
SW.acts, SW.note_on_item, SW.pr_rows, SW.label_state = kept_sw; owner_q.open_list = real_open; R.DRY = kept_dry
R.hc = lambda *a, **k: (hc_calls.append(a), (0, '{"terminals": []}'))[1]
W.step = lambda name, fn, *a, **k: steps.append(name); startup._cache = lambda *a: {"open": [], "closed": [], "prs": []}
# the heartbeat check: the orchestrator of the other machine is not gone, a hung watchdog is still restarted
said = []
def beat(**kw):
    said.clear()
    BC.check({**dict(beat=lambda: 1000, now=lambda: 5000, state={"seen": 1000}, terminals=lambda: [], lock_pid=lambda: None, start=lambda: said.append("start") or 0,
                     tell=lambda t: 0, comment=lambda t: said.append("comment"), log=lambda m: None), **kw}); return list(said)
BC.PD.load = lambda *a: []; BC.PD.up_age = lambda t, now, g: now - t
assert beat(orch_away=True) == ["start"] and beat() == ["start", "comment"]

# 3. a merge: every way to it refuses on a machine that does not hold the control block, before anything of the PR is read or changed; the holder goes on
import merge as M
asked = []; gh = lambda *a, **k: asked.append(a) or (1, "no answer"); R.remote._sleep = lambda s: None
real_run, R.run, R.gh = R.run, (lambda *a, **k: asked.append(a) or (1, "no answer")), gh
def integrate():
    try: R.ci_integrate(5, Path("."), lambda *a: None)
    except R.GateUnreadable as e: return str(e)
    return ""
for kw, word in ((dict(me="server"), "pc"), (dict(me="server", down=True), "record"), (dict(me="server", groups=server_cfg, record=ALL), "record"),
                 (dict(me="pc", groups=moved_vps, names=names), "vps"), (dict(me="server", groups=moved_vps, names=names), "vps")):
    on(**kw); asked.clear(); why = R.merge_block("7")
    assert word in why and R.unreadable_gate(why), ("refused as a wait, never BLOCKED", kw, why)
    rc, line = M.merge_pr("7", gh=gh, sha="a" * 40); assert rc == 1 and word in line, (kw, line)
    assert word in integrate() and not asked, (kw, asked)
for kw in (dict(me="pc"), dict(me="vps", groups=moved_vps, names=names)):
    on(**kw); asked.clear(); M.merge_pr("7", gh=gh, sha="a" * 40)
    assert asked and P.REFUSED not in R.merge_block("7") + integrate(), kw
R.run = real_run

# #6061: a running lanes poller asks again before it takes a pick: moved away = no new pick and no replacement poller, its running lane ends, then it exits and the picks stay queued
import lanes as LN
class Away:
    """One poller run: lane #1 starts, then the block moves and #2 is queued; at `back` (seconds, None = never) it is held here again; lane #1 ends at 300 s."""
    def __init__(self, back=None, restart=False):
        self.runs, self.t, self.asks, self.ran, self.retired, lane1 = Path(tempfile.mkdtemp(prefix="lanes-away-")), 0, [], [], [], []
        LN.queue(self.runs, {"number": 1})
        def start(fn): lane1.append(fn) if self.t == 0 else fn()
        def nap(s):
            self.t += s
            if self.t == 10:
                on("server"); LN.queue(self.runs, {"number": 2})
                if restart: LN.request_restart(self.runs, 77, now=1_000_000 + self.t)
            if back and self.t == back: on("pc")
            if self.t == 300: lane1.pop()()
            assert self.t < 2000, "the poller never ended"
        def placed(): self.asks.append(self.t); return R.not_here()
        on("pc")
        self.served = LN.serve(self.runs, lambda i: self.ran.append((i["number"], self.t)) or "ok", lambda n, r: None, pid=77, alive=lambda p: p == 77, clock=lambda: 1_000_000 + self.t, sleep=nap,
                               start=start, on_retire=lambda: self.retired.append(self.t), placed=placed)
a = Away(); assert a.ran == [(1, 300)] and a.served == 1 and [i["number"] for i in LN.queued(a.runs)] == [2] and a.t <= 310, (a.ran, a.t)
assert len(a.asks) <= 8, ("away: asked once a minute, not at every step", a.asks)
a = Away(back=100); assert [n for n, _ in a.ran] == [2, 1] and not LN.queued(a.runs), a.ran
a = Away(restart=True); assert a.ran == [(1, 300)] and not a.retired and not (a.runs / "lanes_restart").exists(), (a.ran, a.retired)
# ... and the real poller start hands the question over
import procs
kept, given = (LN.serve, sys.argv, R.TERM, R.log_line, procs.long_running, R.DRY), []
LN.serve = lambda *a, **k: given.append(k["placed"]) or 0; sys.argv, R.TERM, R.log_line, procs.long_running, R.DRY = ["runner.py", "--lanes"], "t", lambda *a, **k: None, lambda *a, **k: None, False
on("pc"); assert R.main() == 0 and given[0]() == ""; on("server"); assert "pc" in given[0]()
LN.serve, sys.argv, R.TERM, R.log_line, procs.long_running, R.DRY = kept

# 5. no context restart is decided for a session whose log is on the other machine
decided = []; H.tick = lambda d: decided.append(sorted(d["live"])); H.owner_task_tick = lambda d: decided.append(sorted(d["tabs"]))
both = [{"name": "inbox", "state": "live", "address": "a", "labels": {"role": "inbox"}}, {"name": "owner-task-9", "state": "live", "address": "b", "status": "idle"}]
assert RC.control_role(both[0]) == "inbox"
for me, groups, want in (("pc", ALL, [["inbox"], ["owner-task-9"]]), ("server", ALL, [[], []]), ("pc", split, [["inbox"], []]), ("server", split, [[], ["owner-task-9"]])):
    decided.clear(); on(me, groups); W.handoff_tick(both); assert decided == want, (me, groups, decided)
ran = []
on("pc", split); ok, why = OT.restart_tab("hc", 9, {}, lambda c: ran.append(c) or 0); assert not ok and "server" in why and not ran
with contextlib.redirect_stdout(io.StringIO()) as out: assert OT.main(["start", "--quote", "q", "a task"]) == 2
assert "refused" in out.getvalue() and "server" in out.getvalue()

# Codex: neither a run nor the router's pick on a machine that does not hold it
away = {**ALL, "codex": "server"}; codex = {"providers": {"codex": {"enabled": True}}}
on("pc", away); assert "server" in PV.gated(codex, R.RUNS)["codex"] and PV.refusal(codex, {}, "codex", 0, R.RUNS) == ""
# #6061: the board says that, also when this machine is short of memory; a holder that is not sure is not called 'busy' either; the machine that holds it still says why it is busy
import pcload
shown = lambda: {x["name"]: x for x in PV.view({"providers": {"codex": {"enabled": True, "local": True}}}, R.RUNS, 1000, {"codex": {}})["rows"]}["codex"]
real_block = pcload.codex_block
for low in ("", "RAM 8% free", "CPU 95% for 6 min"):
    pcload.codex_block = lambda *a, **k: low
    on("pc", away); assert shown()["state"] == "blocked" and shown()["why"] == "מוחזק במחשב אחר", (low, shown())
    on("pc", away, down=True); assert shown()["state"] == "blocked" and shown()["why"] == "לא ידוע איזה מחשב מחזיק", (low, shown())
    on("server", away); assert shown()["why"] == {"": "", "RAM 8% free": "זיכרון פנוי 8% בלבד"}.get(low, "המחשב עמוס"), (low, shown())
pcload.codex_block = real_block; on("pc", away)
import codex_launch as L; L.load_settings = lambda *a: {}; L.one_at_a_time = lambda s: contextlib.nullcontext(); CT.run_task = lambda *a, **k: ran.append("codex") or 0
env = types.SimpleNamespace(system=types.SimpleNamespace(linux=True), said=[]); env.say = env.said.append
assert CT.main(["run", "5", "--model", "m", "--effort", "low"], env=env) == 1 and "server" in env.said[-1] and not ran
on("server", away); assert CT.main(["run", "5", "--model", "m", "--effort", "low"], env=env) == 0 and ran == ["codex"]

# the alarm: once, over the link to the orchestrator's machine; with no such machine by the normal alarm route
sent = []; msg.send = lambda frm, to, kind, text, **k: sent.append((to, kind)) or {"rc": 0}
on("server"); P.load_cfg = lambda: cfg("server", sessions={"pc": ["orchestrator"]}); P.read_record = broken; alarms.clear()
lasting = lambda: [P.why_not("control", R.RUNS, now=k * P.LASTS_S) for k in (0, 1, 2)]
assert all(lasting()) and sent == [("orchestrator", "ALARM")] and not alarms
on("pc", down=True); assert all(lasting()) and alarms == [("PLACEMENT", "control")]

# #5326's move of the whole factory is refused while it is split (the target would start nothing)
sys.path.insert(0, str(HERE.parent / "move")); import switch as S
here = types.SimpleNamespace(name="pc", runs=Path(tempfile.mkdtemp())); lines = []
assert S.problems(here, "server", cfg("pc"), None) == [S.SPLIT]
freeze.set_moved(here.runs, "server"); assert S.back(here, cfg("pc"), None, say=lines.append) == 1 and S.SPLIT in lines[0]

# ... and with empty names while the record still names a holder, or cannot be read; both ways
P.read_record = rec(control="server"); lines.clear()
assert "server" in S.problems(here, "server", cfg("pc", empty), None)[0] and S.back(here, cfg("pc", empty), None, say=lines.append) == 1 and "Nothing was changed" in lines[0]

# 6. with one machine: no read, no file, no alarm, full ticks
on("pc"); P.load_cfg = lambda: {"this_machine": "pc", "machines": {"pc": {}}, "groups": {}}; P.read_record = none; alarms.clear(); ticks.clear()
assert not R.not_here() and not RC.not_here(R) and not OT.not_here() and not alarms
W.turn(); assert ticks and not list(R.RUNS.glob("placement*"))
print("test_placement_5323: all ok")

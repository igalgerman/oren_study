#!/usr/bin/env python3
"""#5326: one command moves the whole factory to a named machine, one moves it back; the two are never on together. Three named machines, each a temp folder with a
fake terminal tool; the link between them is a function that passes JSON (no server, no ssh). The start points' own checks: test_moved_mark.py.
Run: python3 tools/move/test_switch.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="switch-"))
os.environ.update(OREN_TEST="1", RUNNER_RUNS=str(T / "none"), OREN_HOME=str(T / "home"), PRIVATE_NAMES="Zorblat")
os.environ.pop("OREN_ROLE", None)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "runner"))
import freeze as F, recover, switch as S

S.placement.read_record = lambda *a: json.dumps({"groups": {}})      # #5323: not split; no GitHub here
ROLES = ("orchestrator", "inbox", "inspector", "executor")
KEY = "ghp_" + "a1B2" * 9

class Fake:
    """One machine: a run folder, the terminal tool's rows and the living process ids. Its recover.py obeys the mark, as the real one does (test_moved_mark.py)."""
    def __init__(self, world, name):
        self.world, self.name, self.runs = world, name, T / f"w{world.n}" / name / "runs"; self.runs.mkdir(parents=True)
        self.files = {"inspector_handoff": self.runs.parent / f"handoff-{name}.md"}
        self.terms, self.pids, self.bad, self.deaf, self.sick = [], set(), [], (), False
    def put(self, **files):
        for rel, text in files.items():
            p = self.runs / rel.replace("__", "/"); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
    def on(self): return bool(self.pids) or any(t["state"] == "live" for t in self.terms)
    def boot(self):
        self.terms = [{"name": r, "state": "live", "status": "idle", "address": f"{self.name}-{r}"} for r in ("watchdog", *ROLES)]
        self.pids = {900001}; (self.runs / "watchdog.lock").write_text("900001\nloop\n1"); (self.runs / "watchdog.beat").write_text("1")
    # what switch.Machine gives
    def terminals(self):
        if self.sick: raise S.Failed("the terminal tool does not answer (hc ls)")
        return [dict(t) for t in self.terms]
    def with_lanes(self, terms): return terms
    def end(self, addr): self.terms = [t for t in self.terms if t["address"] != addr]
    def ask(self, role, addr):
        if role not in self.deaf: self.put(**{f"roles__{role}-state.md": f"{role} saved by {self.name}"}); os.utime(self.runs / f"roles/{role}-state.md", (self.world.now, self.world.now))
    def alive(self, pid): return pid in self.pids
    def stop_pid(self, pid): self.pids.discard(pid)
    def sleep(self, s): self.world.now += s
    def recover(self):
        if not F.moved(self.runs) and self.name not in self.world.dead_on_start: self.boot()
        return ""
    def missing(self): self.optional = ["console.json: owner question cards"]; return list(self.bad)
    def mirror(self): self.mirrored = True
    def hc(self, *a): self.world.hc.append((self.name, a)); return 0, '{"machines": []}' if a == ("machine", "ls") else ""

class World:
    n = 0
    def __init__(self, names=("pc", "server", "laptop")):
        World.n += 1; self.now, self.said, self.log, self.fail, self.cut, self.dead_on_start = 1_800_000_000.0, [], [], None, set(), ()
        self.hc = []
        self.m = {n: Fake(self, n) for n in names}
        self.cfgs = {n: {"this_machine": n, "machines": {k: {"switch": ["to", k], "herdr": k, "open": ["o", k]} for k in names}} for n in names}
        self.m["pc"].boot()
        self.m["pc"].put(**{"roles__inbox-state.md": "old", "governor.json": '{"lanes": 3}', "7__remote.json": '{"session": "s"}'})
        self.m["pc"].files["inspector_handoff"].write_text("the handoff")
    def side(self, name):
        world = self
        class Watched(S.Side):
            def do(self, op, **args):
                world.log.append((self.name, op)); hit = world.fail and world.fail[:2] == (self.name, op)
                if hit and world.fail[2] == "before": world.fail = None; raise S.Failed(f"{op} broke")
                try: out = super().do(op, **args)
                finally: world.look(f"{self.name} {op}")
                if hit: world.fail = None; raise S.Unreachable(f"the answer of {op} was lost")
                return out
        return Watched(name, self.m[name])
    def look(self, at): assert sum(f.on() for f in self.m.values()) <= 1, f"two factories run at once ({at}): {self.log}"
    def remote(self, me):
        def call(argv, request):
            if argv[1] in self.cut: return None
            return json.loads(json.dumps(S.serve(json.loads(json.dumps(request)), self.cfgs[argv[1]], self.side)))
        return lambda n: S.Remote(n, me, self.cfgs[me]["machines"][n]["switch"], call)
    def sleep(self, s): self.now += s
    def kw(self, me, k): return {**dict(say=self.said.append, clock=lambda: self.now, sleep=self.sleep), **k}
    def to(self, name, me="pc", **k): self.said.clear(); return S.to(self.side(me), name, self.cfgs[me], self.remote(me), **self.kw(me, k))
    def back(self, me="pc", **k): self.said.clear(); return S.back(self.side(me), self.cfgs[me], self.remote(me), **self.kw(me, k))
    def on(self): return [n for n, f in self.m.items() if f.on()]
    def text(self): return "\n".join(self.said)
    def tree(self): return {str(p.relative_to(T)): (p.read_bytes(), p.stat().st_mtime) for f in self.m.values() for p in f.runs.parent.rglob("*") if p.is_file()}

# ---- 1. there and back: state and handoffs go along both ways, work done over there comes home, what ended there does not come back to life
w = World(); pc, srv = w.m["pc"], w.m["server"]
assert w.to("server") == 0, w.text()
assert ("pc", ("machine", "add", "server", "--name", "server")) in w.hc, "the server is in the PC's herdr"
assert w.on() == ["server"] and F.moved(pc.runs) == "server" and not F.moved(srv.runs) and not F.is_frozen(srv.runs)
assert (srv.runs / "governor.json").read_text() == '{"lanes": 3}' and (srv.runs / "7/remote.json").exists()
assert (srv.runs / "roles/inbox-state.md").read_text() == "inbox saved by pc", "a fresh handoff, not the old one"
assert srv.files["inspector_handoff"].read_text() == "the handoff", "its own place on each machine"
pc.recover(); assert w.on() == ["server"], "a restart of the PC starts nothing"
assert w.to("laptop") == 1 and "on server" in w.text() and w.on() == ["server"]
srv.put(**{"governor.json": '{"lanes": 5}', "8__where": "remote"}); (srv.runs / "7/remote.json").unlink()
assert w.back() == 0, w.text()
assert w.on() == ["pc"] and not F.moved(pc.runs) and not F.is_frozen(pc.runs) and F.moved(srv.runs) == "pc"
assert (pc.runs / "governor.json").read_text() == '{"lanes": 5}' and (pc.runs / "8/where").exists() and not (pc.runs / "7/remote.json").exists()
assert (pc.runs / "before_move/runs/7/remote.json").exists(), "what the copy replaced is kept once"
srv.recover(); assert w.on() == ["pc"], "a restart of the server starts nothing"

# ---- 1b. #5510: after the move the server restarts while the PC is off: its sessions start by themselves, nothing of the PC is asked
w2 = World(); assert w2.to("server") == 0; s2 = w2.m["server"]; s2.terms, s2.pids = [], set(); w2.log.clear(); s2.recover()
assert w2.on() == ["server"] and not w2.log, w2.log
assert w.back() == 0 and "nothing to do" in w.text()

# ---- 2. three machines: any of them can be the target; a wrong name lists the others; a move that went on is brought back one by one
assert w.to("nowhere") == 1 and "server, laptop" in w.text()
assert w.to("laptop") == 0 and w.on() == ["laptop"], w.text()
assert w.back() == 0 and w.to("server") == 0 and w.to("laptop", me="server") == 0 and w.on() == ["laptop"], w.text()
assert w.back() == 1 and "from server to laptop" in w.text() and w.on() == ["laptop"]
assert w.back(target_is_off=True) == 1 and w.on() == ["laptop"], "the flag does not help against a machine that answers"
assert w.back(me="server") == 0 and w.on() == ["server"] and w.back() == 0 and w.on() == ["pc"], w.text()

# ---- 3. --check: every step and what is missing, nothing changes
w = World(); w.m["server"].bad = ["Claude login: expired", "MISSING gh"]; was = w.tree()
assert w.to("server", check=True) == 1
assert [l[:2] for l in w.said if l[1:2] == "."] == ["1.", "2.", "3.", "4.", "5.", "6."] and "Claude login: expired" in w.text() and "MISSING gh" in w.text()
w.m["server"].bad = []; assert w.to("server", check=True) == 0 and "ready" in w.text()
assert w.tree() == was and w.on() == ["pc"]
assert w.to("server") == 0; was = w.tree(); assert w.back(check=True) == 0 and w.tree() == was and w.on() == ["server"]
w.cut = {"server"}; assert w.back(check=True) == 1 and "--target-is-off" in w.text() and w.tree() == was

# ---- 3b. #5660: a server without the herdr app is no gap any more: its own check (the real Machine.missing) and the move say nothing about show_sessions
import alive
class NoApp:
    HERDR_APP, CFG = str(T / "no-herdr-app"), {"herdr_app": str(T / "no-herdr-app"), "show_sessions": ["inspector"]}
    def run(self, argv, timeout=0): return (1, "") if argv[0] == self.HERDR_APP else (0, "")
    def hc(self, *a, timeout=0): return 0, '{"terminals": []}'
w = World(); srv = w.m["server"]; real = S.Machine.__new__(S.Machine); real.R, real.runs = NoApp(), srv.runs
report, alive.report = alive.report, lambda **k: {"tools": {}}
srv.missing = real.missing
for check in (True, False):
    assert w.to("server", check=check) == 0 and "show_sessions" not in w.text() and "MISSING" not in w.text(), w.text()
assert w.on() == ["server"]; alive.report = report

# ---- 4. refused before anything is touched
for spoil, word in ((lambda w: w.m["server"].bad.append("no hc"), "no hc"), (lambda w: w.cut.add("server"), "does not answer"), (lambda w: w.cfgs["pc"]["machines"].update(server={}), "`switch` command"),
                    (lambda w: w.cfgs["pc"].update(this_machine="typo"), "this_machine"),
                    (lambda w: w.cfgs["server"].update(this_machine="laptop"), "check this_machine")):
    w = World(); spoil(w); was = w.tree(); assert w.to("server") == 1 and word in w.text(), (word, w.text())
    assert w.tree() == was and w.on() == ["pc"]
w = World(); w.look = lambda at: None; w.m["server"].boot(); assert w.to("server") == 1 and "runs there already" in w.text()

# ---- 5. it waits for running work; idle windows and the watchdog's own locks are not work
w = World(); pc = w.m["pc"]; pc.pids.add(77); (pc.runs / "issue-5.lock").write_text("77\n\n1")
pc.terms += [{"name": "run-5", "state": "live", "address": "r5"}, {"name": "issue-6", "state": "live", "status": "idle", "address": "i6"}, {"name": "review-7", "state": "live", "status": "working", "address": "v7"}]
(pc.runs / "note.lock").write_text("900001\n")
assert w.side("pc").do("running") == ["issue-5", "review-7", "run-5"]
assert w.to("server", wait_min=30) == 1 and "after 30 min: issue-5, review-7, run-5" in w.text() and w.on() == ["pc"] and not F.is_frozen(pc.runs)
def ends(s, end=w.now + 600):
    w.now += s
    if w.now > end: pc.end("r5"); pc.end("v7"); pc.pids.discard(77)
pc.end("i6")      # (an open window counts as `on` for the fake world)
assert w.to("server", wait_min=30, sleep=ends) == 0 and w.on() == ["server"], w.text()

# ---- 6. handoffs: a role that does not answer keeps its last one; a role with none at all stops the move
w = World(); w.m["pc"].deaf = ("inbox",); assert w.to("server") == 0 and "inbox wrote no new handoff" in w.text() and (w.m["server"].runs / "roles/inbox-state.md").read_text() == "old"
w = World(); w.m["pc"].deaf = ("executor",); assert w.to("server") == 1 and "no handoff at all from: executor" in w.text() and w.on() == ["pc"]

# ---- 7. the copy: the allow list only, and of it no play data, secret, transcript or word about the child; the receiver checks the list too
w = World(); pc = w.m["pc"]
pc.put(**{"runner.log": "x", "gh_app_token.json": '{"token": "x"}', "7__worker1.log": "said", "7__review1.out": "said", "game_health__state.json": "{}", "watchdog.step": "x", "control_sessions.json": "{}",
          "stats.jsonl": '{"token": "' + KEY + '"}', "topics.json": '{"t": "Zorblat likes it"}', "goals.json": '{"sid": "1", "k": "x", "dur_s": 3}', "mission.json": '{"sessionId": "1", "type": "user", "message": {}}', "asks.json": "{}"})
got = w.side("pc").do("read")
assert set(got["files"]) == {"runs/roles/inbox-state.md", "runs/governor.json", "runs/7/remote.json", "runs/asks.json", "inspector_handoff"}, sorted(got["files"])
assert set(got["left"]) == {"runs/stats.jsonl", "runs/topics.json", "runs/goals.json", "runs/mission.json"}, got["left"]
assert w.to("server") == 0 and KEY not in w.text() and "Zorblat" not in w.text() and not (w.m["server"].runs / "stats.jsonl").exists()
kept = {k: (pc.runs / k).read_text() for k in ("stats.jsonl", "topics.json", "goals.json", "mission.json")}      # left out of the copy: the only live copy is here
for trip in (1, 2):
    if trip == 2: assert w.to("server") == 0, w.text()
    (w.m["server"].runs / "asks.json").unlink(missing_ok=True); assert w.back() == 0, w.text()
    assert {k: (pc.runs / k).read_text() for k in kept if (pc.runs / k).exists()} == kept, f"`back` deleted a file that `to` had left out (trip {trip})"
    assert not (pc.runs / "asks.json").exists(), "a file that went along and ended there still goes"
for key in ("runs/runner.log", "runs/roles/../../x-state.md", "runs/7/8/where", "../x", "runs//etc/x", "executor_queue"):
    try: w.side("laptop").do("write", files={key: ["", 1]}, frm="pc"); raise SystemExit(f"accepted {key}")
    except S.Failed as e: assert "allow list" in str(e)
w = World(); os.environ["PRIVATE_NAMES"] = ""; assert w.to("server") == 1 and "names list is empty" in w.text() and w.on() == ["pc"]; os.environ["PRIVATE_NAMES"] = "Zorblat"

# ---- 8. a failure at any step, before it or with its answer lost: the side that ran runs, the other one is off
def steps(run):
    """The (machine, op) calls of a clean run, each once."""
    w = World(); run(w, True); w.log.clear(); assert run(w, False) == 0; return list(dict.fromkeys(w.log))
go = lambda w, prep: None if prep else w.to("server")
home = lambda w, prep: w.to("server") if prep else w.back()
for run, stays, other in ((go, "pc", "server"), (home, "server", "pc")):
    todo = steps(run); assert {o for _, o in todo} >= {"freeze", "running", "ask", "unsaved", "stop", "read", "write", "leave", "start", "up"}, todo
    for (name, op), when in ((s, x) for s in todo for x in ("before", "lost")):
        w = World(); run(w, True); w.fail = (name, op, when); rc = run(w, False); at = (stays, name, op, when, w.text())
        assert w.fail is None, at
        if op == "up": assert rc == 0 and w.on() == [other], at; continue      # one lost look is no failure: it looks again
        assert rc == 1 and w.on() == [stays], at
        assert not F.is_frozen(w.m[stays].runs), at
        if op in ("leave", "start") or (op, when) == ("write", "lost"): assert F.moved(w.m[other].runs), ("half copied and not marked as off", at)
        if stays == "server": assert F.moved(w.m["pc"].runs) == "server", at
        assert run(w, False) == 0 and w.on() == [other], ("the next try works", at, w.text())
w = World(); w.dead_on_start = ("server",); assert w.to("server") == 1 and "did not come up" in w.text() and w.on() == ["pc"] and F.moved(w.m["server"].runs) == "pc"

# the new side was told to start and does not confirm its stop: nothing is started here, `back` sorts it out
w = World(); w.dead_on_start = ("server",); real = w.m["server"].recover
def gone(): w.cut.add("server"); return real()
w.m["server"].recover = gone; assert w.to("server") == 1 and "NOT started" in w.text() and w.on() == [] and F.moved(w.m["pc"].runs) == "server"
w.cut.clear(); w.dead_on_start = (); w.m["server"].recover = real; assert w.back() == 0 and w.on() == ["pc"], w.text()

# ---- 9. back with a target that cannot be reached: only after the word that it is off
w = World(); assert w.to("server") == 0; w.cut = {"server"}
assert w.back() == 1 and "--target-is-off" in w.text() and w.on() == ["server"] and F.moved(w.m["pc"].runs) == "server"
w.m["server"].terms, w.m["server"].pids = [], set()      # somebody switched it off
assert w.back(target_is_off=True) == 0 and w.on() == ["pc"] and "KEEP server OFF" in w.text(), w.text()
w = World(); assert w.to("server") == 0; w.m["server"].sick = True; w.m["server"].pids = set()      # it answers, but cannot say what runs: it is not off
assert w.back(target_is_off=True) == 1 and w.on() == ["server"], w.text()

# ---- 10. the PC died in the middle: before the other side was asked to start, `back` starts the PC with its own state
w = World(); w.side("pc").do("stop", to="server", phase="leaving"); w.cut = {"server"}; assert w.on() == []
assert w.back() == 0 and w.on() == ["pc"] and (w.m["pc"].runs / "governor.json").read_text() == '{"lanes": 3}', w.text()

# ---- 11. the real terminal calls, with a fake runner; and the command line
class R:
    RUNS, HERE, CFG, calls, out = T / "real", T, {"inspector_handoff": "x"}, [], '{"terminals": [{"name": "inbox", "state": "live", "address": "a1"}]}'
    def hc(self, *a, timeout=0): self.calls.append(a); return (0, self.out) if self.out else (1, "down")
m = object.__new__(S.Machine); m.R, m.runs, m.files = R(), R.RUNS, {}
assert [t["name"] for t in m.terminals()] == ["inbox"]
m.end("a1"); assert R.calls[-3:] == [("keep", "a1", "--off"), ("kill", "a1"), ("rm", "a1")]
m.ask("inbox", "a1"); assert R.calls[-2][:2] == ("send", "a1") and "HANDOFF NOW" in R.calls[-2][2]
R.out = ""
try: m.terminals(); raise SystemExit("no answer must not read as `nothing runs`")
except S.Failed: pass
def cli(*a, text="", **env):
    p = subprocess.run([sys.executable, str(HERE / "switch.py"), *a], input=text, capture_output=True, text=True, encoding="utf-8", timeout=120, env={**os.environ, "RUNNER_RUNS": str(T / "cli"), **env})
    return p.returncode, p.stdout
rc, out = cli("serve", text=json.dumps({"from": "x", "to": "y", "op": "stop"})); assert rc == 0 and "failed" in json.loads(out)
assert cli("to")[0] == cli("back", "--force")[0] == 2
rc, out = cli("to", "server", OREN_ROLE="inbox"); assert rc == 1 and "plain terminal" in out
rc, out = cli("to", "server"); assert rc == 1 and "nothing was changed" in out, out
rc, out = cli("back"); assert rc == 0 and "nothing to do" in out, out

# ---- 12. #5489: private state outside .runs goes along too: private notes, Claude memory, work-folder notes and reports. No key, play data or secret
import re
def private(f):
    """A machine's private places, each at its own path: Claude names a memory folder after the checkout's path."""
    top = f.runs.parent; f.home, f.claude, f.work = top / f"private-{f.name}", top / f"claude-{f.name}", top / f"work-{f.name}"; f.reports = f.work / "reports"
def mem(f, suffix="-a"): return f.claude / "projects" / (re.sub(r"[^A-Za-z0-9]", "-", str(f.work)) + suffix) / "memory"
def put(p, text, at=1000): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); os.utime(p, (at, at))
w = World(); pc, srv = w.m["pc"], w.m["server"]; private(pc); private(srv); private(w.m["laptop"])
goes = {("home", "roles/inbox-private.md"): "my note", ("home", "relay/records.jsonl"): "{}", ("home", "reports/usage/week.md"): "w",
        ("home", "ask_ledger.json"): '{"items": []}', ("home", "intake_trace.json"): "{}", ("home", "dot_reminders.json"): "{}",
        ("home", "relay/askback.json"): "{}", ("home", "audit/actions.jsonl"): "{}", ("home", "audit/dot_ops.jsonl"): "{}",
        ("work", "NOTES.md"): "n", ("reports", "vps-move.md"): "r", ("reports", "sub/a.txt"): "a"}
stays = {("home", "app.pem"): "k", ("home", "anthropic_key"): "k", ("home", "cf_read.token"): "k", ("home", "console.json"): "{}", ("home", "diag.key"): "k",
         ("home", "private_names.txt"): "Zorblat", ("home", "playlog/2026-01-01.json"): "[]", ("home", "digest/d.txt"): "d", ("home", "slack/bot_token"): "x",
         ("work", "other.bin"): "b", ("work", "a/x.md"): "a checkout's file", ("reports", "shot.png"): "png", ("reports", "kid/day.md"): "d",
         ("reports", "key.md"): KEY, ("reports", "named.md"): "Zorblat played",
         ("home", "reports/game-retro-2026-01-01.md"): "about play", ("home", "reports/game-health-2026-01-01.md"): "about play"}
for (area, rel), text in {**goes, **stays}.items(): put(getattr(pc, area) / rel, text)
put(mem(pc) / "MEMORY.md", "remember"); put(mem(pc, "") / "root.md", "root"); put(pc.claude / ".credentials.json", "{}"); put(pc.claude / "projects" / "other" / "memory" / "o.md", "o")
put(srv.work / "only-there.md", "kept")
assert w.to("server") == 0, w.text()
for (area, rel), text in goes.items(): assert (getattr(srv, area) / rel).read_text() == text, (area, rel)
for area, rel in stays: assert not (getattr(srv, area) / rel).exists(), (area, rel)
assert (mem(srv) / "MEMORY.md").read_text() == "remember" and (mem(srv, "") / "root.md").read_text() == "root", "under the other machine's folder name"
assert not (srv.claude / ".credentials.json").exists() and not (srv.claude / "projects" / "other").exists()
assert (srv.work / "only-there.md").read_text() == "kept" and "Zorblat" not in w.text() and KEY not in w.text()
# back: a newer file comes home, an older one does not replace a newer one, nothing private is deleted
put(mem(srv) / "MEMORY.md", "learned there", 3000); put(pc.work / "NOTES.md", "edited on the PC meanwhile", 4000); (srv.reports / "vps-move.md").unlink()
assert w.back() == 0, w.text()
assert (mem(pc) / "MEMORY.md").read_text() == "learned there" and (pc.work / "NOTES.md").read_text() == "edited on the PC meanwhile"
assert (pc.reports / "vps-move.md").read_text() == "r" and (pc.runs / "before_move/memory/@-a/MEMORY.md").read_text() == "remember"
# the receiver checks the list too, and writes nothing into a git checkout
for key in ("home/app.pem", "home/playlog/x.json", "reports/../x.md", "reports/a.png", "work/a/x.md", "memory/@-a/../x.md", "memory/x/a.md", "memory/@/../../a.md", "claude/settings.json"):
    try: w.side("laptop").do("write", files={key: ["", 1]}, frm="pc"); raise SystemExit(f"accepted {key}")
    except S.Failed as e: assert "allow list" in str(e)
(w.m["laptop"].reports / ".git").mkdir(parents=True)
try: w.side("laptop").do("write", files={"reports/x.md": ["", 1]}, frm="pc"); raise SystemExit("wrote into a checkout")
except S.Failed as e: assert "git checkout" in str(e)

# ---- 13. #5516: `back` from a checkout older than the server's: it updates first, then accepts the newer list; the checks stay
def lists():
    """The server's copy list has a file that the PC's old checkout does not know."""
    w = World(); pc, srv = w.m["pc"], w.m["server"]; assert w.to("server") == 0, w.text()
    pc.allow, srv.allow = S.ALLOW, S.ALLOW + ("runs/new_state.json",); srv.put(**{"new_state.json": "{}"})
    return w, pc, srv
w, pc, srv = lists(); assert w.back() == 1 and "not on the allow list: runs/new_state.json" in w.text() and w.on() == ["server"], w.text()
w, pc, srv = lists()
def update(): pc.allow = srv.allow; return "new"
pc.update = update
assert S.update_first(w.side("pc"), False, lambda: w.back(), w.said.append) == 0, w.text()
assert w.on() == ["pc"] and (pc.runs / "new_state.json").exists(), w.text()
assert S.update_first(w.side("pc"), False, lambda: 1 / 0, w.said.append) is None, "not away: nothing to update"
w, pc, srv = lists(); pc.update = lambda: "same"
assert S.update_first(w.side("pc"), False, lambda: 1 / 0, w.said.append) is None, "up to date: go on"
def broken(): raise S.Failed("git says no")
pc.update = broken; said = []; was = w.tree()
assert S.update_first(w.side("pc"), False, lambda: 1 / 0, said.append) == 1 and "git says no" in said[0] and "Nothing was changed" in said[0] and w.tree() == was
said = []; assert S.update_first(w.side("pc"), True, lambda: 1 / 0, said.append) is None and "git says no" in said[0], "the other side is off: nothing is copied"
# the real update, on real git checkouts
def git(*a, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main", *a], cwd=str(cwd), check=True, capture_output=True)
def commit(repo, name, text): (repo / name).write_text(text); git("add", "-A", cwd=repo); git("commit", "-qm", name, cwd=repo)
up, old = T / "git-server", T / "git-pc"; up.mkdir(); git("init", "-q", cwd=up); commit(up, "a", "1"); git("clone", "-q", str(up), str(old), cwd=T)
class Git:
    def run(self, argv, timeout=0):
        p = subprocess.run(argv, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
m = object.__new__(S.Machine); m.R, m.checkout = Git(), old
assert m.update() == "same"
commit(up, "switch_list", "newer"); assert m.update() == "new" and (old / "switch_list").read_text() == "newer" and m.update() == "same"
commit(up, "a", "2"); (old / "a").write_text("my edit")
try: m.update(); raise SystemExit("a checkout with its own edit of that file must not count as updated")
except S.Failed: assert (old / "a").read_text() == "my edit"

# ---- 14. #5551: the owner's approval files go with the factory, and the machine that ran decides: a rule turned off there stays off
w = World(); pc, srv, lap = w.m["pc"], w.m["server"], w.m["laptop"]; private(pc); private(srv); private(lap)
words = ("owner_auto/approved.json", "owner_auto/self_managed.json")
for rel in words: put(pc.home / rel, '{"at": 1}')
assert w.to("server") == 0, w.text()
for rel in words: assert (srv.home / rel).read_text() == '{"at": 1}', rel
for rel in words: (srv.home / rel).unlink()
assert w.back() == 0, w.text()
for rel in words: assert not (pc.home / rel).exists() and (pc.runs / "before_move/home" / rel).exists(), rel
for rel in words: put(lap.home / rel, "left over", 9000)
put(pc.home / words[0], "as on the PC", 2000); assert w.to("laptop") == 0, w.text()
assert (lap.home / words[0]).read_text() == "as on the PC", "an older word of the running machine beats a newer leftover"
assert not (lap.home / words[1]).exists(), "a rule that is off where the factory ran is off where it goes"
# ---- 14. #5604: a file that disappears while it is read (a job that was just done) is not sent, and the dry run goes on
w = World(); pc = w.m["pc"]; pc.put(**{"jobq__3.json": "{}", "codex__auto.lock": "1"})
real = Path.read_bytes, Path.stat
def vanishing(f, name):
    def call(self, *a, **k):
        if self.name == name: self.unlink(missing_ok=True)
        return f(self, *a, **k)
    return call
Path.read_bytes = vanishing(real[0], "3.json")
try: assert w.to("server", check=True) == 0 and "ready; nothing was changed" in w.said, w.text()
finally: Path.read_bytes = real[0]
assert not (pc.runs / "jobq/3.json").exists()
def stat(self, *a, **k):      # gone between the look whether it is there and the look at its age
    if self.name == "auto.lock" and sys._getframe(1).f_code.co_name == "op_running": os.unlink(self)
    return real[1](self, *a, **k)
Path.stat = stat
try: assert w.side("pc").do("running") == []
finally: Path.stat = real[1]

# ---- 15. #5604: the dry run is not `ready` when the herdr app's machine list fails or cannot be read
for answer in ((1, "down"), (0, "No server added yet."), (0, '{"terminals": []}')):
    w = World(); w.m["pc"].hc = lambda *a: answer; was = w.tree()
    assert w.to("server", check=True) == 1 and "not ready; nothing was changed" in w.said and "ready; nothing was changed" not in w.said, (answer, w.text())
    assert any(l.startswith("MISSING: server: `hc machine ls` failed") for l in w.said) and w.tree() == was, (answer, w.text())
w = World(); assert w.to("server", check=True) == 0 and any(l.startswith("the move will do it: server: not in the herdr app yet") for l in w.said), w.text()

# ---- 16. #5604, owner's decision: the named working files and notes go along although the name check marks them; nothing else does, and every other check stays
listed = {"executor_queue", "runs/owner_todo.json", "memory/@-a/no-remotetrigger.md", "memory/@-a/recover-open-duplicates-inspector.md",
          *(f"memory/@/{n}.md" for n in ("MEMORY", "dot-channels-factory-prefix", "executor-sonnet-default", "infra-no-redesign", "inspector-delegates",
                                         "inspector-no-timers", "one-pr-path", "plan-table-replies", "quality-over-usage", "talk-in-english"))}
assert S.NAME_OK == listed | {"work/executor_queue.md"}, "exact keys only"      # the queue's key when the settings do not name it
w = World(); pc, srv = w.m["pc"], w.m["server"]
for f in (pc, srv, w.m["laptop"]): private(f); f.files["executor_queue"] = f.work / "executor_queue.md"
def place(f, key):
    if key == "executor_queue": return f.files[key]
    area, rel = key.split("/", 1)
    if area == "runs": return f.runs / rel
    if area == "work": return f.work / rel
    suffix, rel = rel.split("/", 1); return mem(f, suffix[1:]) / rel
unlisted = ("runs/owner_round.json", "memory/@-a/MEMORY.md", "memory/@/no-remotetrigger.md", "memory/@-b/no-remotetrigger.md", "work/NOTES.md")
for key in (*listed, *unlisted): put(place(pc, key), "about Zorblat")
for trip, (src, dst) in enumerate(((pc, srv), (srv, pc))):
    if trip:
        for key in listed: put(place(src, key), "Zorblat again", 5000)
    assert (w.back() if trip else w.to("server")) == 0, w.text()
    for key in listed: assert place(dst, key).read_text() == ("Zorblat again" if trip else "about Zorblat"), (trip, key)
    if not trip:
        for key in unlisted: assert not place(dst, key).exists(), key
    assert "Zorblat" not in w.text()
# a secret, the shape of a play event, of a session transcript, and bytes that are no text still keep a listed file at home
for text in (KEY, '{"sid": "1", "k": "x"}', '{"sessionId": "1", "type": "user", "message": {}}', "a\0b"):
    w = World(); pc = w.m["pc"]; private(pc); pc.put(**{"owner_todo.json": text}); put(mem(pc, "") / "MEMORY.md", text)
    got = w.side("pc").do("read")
    assert {"runs/owner_todo.json", "memory/@/MEMORY.md"} <= set(got["left"]) and not {"runs/owner_todo.json", "memory/@/MEMORY.md"} & set(got["files"]), (text, got["left"])

# ---- 17. #5585: the owner_apply approval goes with the factory, from and to where owner_apply.py keeps it (the data folder, not .runs)
import owner_apply as A
w = World(); pc, srv = w.m["pc"], w.m["server"]; private(pc); private(srv); private(w.m["laptop"])
allow = {"kinds": {"k": ["1_a.py"]}}
assert A.approve(allow, home=pc.home, gate_open=True)
put(pc.home / "owner_apply/changed.json", '{"at": 7}')
assert w.to("server") == 0, w.text()
assert A.approved(allow, home=srv.home) and A.last_notice(srv.home / "owner_apply/changed.json") == 7
(srv.home / "owner_apply/approved.json").unlink()      # the machine that ran decides: no approval there, none left here (#5551)
assert w.back() == 0, w.text()
assert not A.ever_approved(home=pc.home) and (pc.runs / "before_move/home/owner_apply/approved.json").exists()
# ---- 18. #5755: the Codex task records go along; the machine's own provider routing does not, and the dry run and the move say so
w = World(); pc, srv = w.m["pc"], w.m["server"]; pc.conf_dir = pc.runs.parent / "conf"; pc.conf_dir.mkdir()
(pc.conf_dir / "config.local.toml").write_text('[role_routing]\nworker = "router"\n', encoding="utf-8")
records = ("approved-7.json", "fixrounds-7.json", "fixstop-7.json", "fixwait-7.json", "tested-7-abc.json", "sessions/7.json", "toclaude-7.json")
for rel in (*records, "7-0101-000000/events.json"): pc.put(**{"codex__" + rel.replace("/", "__"): "{}"})
assert w.to("server", check=True) == 0 and 'worker="router"' in w.text() and "[role_routing]" in w.text(), w.text()
assert w.to("server") == 0 and 'worker="router"' in w.text(), w.text()
for rel in records: assert (srv.runs / "codex" / rel).exists(), rel
assert not (srv.runs / "codex/7-0101-000000").exists() and not S.allowed("runs/codex/auto.lock")
assert w.back() == 0 and "[role_routing]" not in w.text(), "the server has none of its own"
# ---- 19. #5260: every name the runner gives a lanes poller counts as the factory: seen as active, ended by the stop
import runner as RR
for name in RR.POLLER_NAMES:
    w = World(); pc = w.m["pc"]; pc.pids = set(); pc.terms = [{"name": name, "state": "live", "address": "p1"}, {"name": "lanes-view", "state": "live", "address": "v1"}]
    assert w.side("pc").do("state")["active"], name
    w.side("pc").do("stop", to="server"); assert [t["address"] for t in pc.terms] == ["v1"], (name, pc.terms)

# ---- 20. #5260: a freeze from before the move is said, by the dry run too, on the way there and back
says = "was frozen before the move"
w = World(); pc = w.m["pc"]; assert w.to("server", check=True) == 0 and says not in w.text()
pc.put(frozen=""); was = w.tree(); assert w.to("server", check=True) == 0 and says in w.text() and w.tree() == was, w.text()
pc.deaf = ROLES; (pc.runs / "roles/inbox-state.md").unlink(); assert w.to("server") == 1 and says in w.text(), w.text()      # a move that fails lifts it too
pc.deaf = (); assert w.to("server") == 0 and says not in w.text(), w.text()
w.m["server"].put(frozen=""); assert w.back(check=True) == 0 and says in w.text(), w.text()
assert w.back() == 0 and says in w.text(), w.text()

# ---- 21. #5260: a file that went along and only then may not be copied back: the older copy here stays; the owner's word does not
w = World(); pc, srv = w.m["pc"], w.m["server"]; private(pc); private(srv); pc.put(**{"topics.json": '{"t": 1}'})
put(pc.home / words[0], '{"at": 1}'); assert w.to("server") == 0 and (srv.runs / "topics.json").exists(), w.text()
srv.put(**{"topics.json": '{"t": "Zorblat"}'}); put(srv.home / words[0], '{"at": "Zorblat"}', 2000)
assert w.back() == 0 and "left out" in w.text(), w.text()
assert (pc.runs / "topics.json").read_text() == '{"t": 1}', "the only copy the PC has"
assert not (pc.home / words[0]).exists(), "an approval that could not be compared is not kept"

# ---- 22. #5260: the dry run names the optional private files that are not there (not a reason to refuse) and a reports or work folder that is a checkout
w = World(); assert w.to("server", check=True) == 0 and "NOTE server: console.json: owner question cards" in w.said, w.text()
m = object.__new__(S.Machine); m.runs = T; m.terminals = lambda: []
m.R = type("R", (), {"run": staticmethod(lambda *a, **k: (0, "OK      git\nPrivate files not here:\n  optional slack/bot_token: Slack bridge\n"))})
old = sys.modules.get("alive"); sys.modules["alive"] = type("A", (), {"report": staticmethod(lambda runs: {"tools": {}})})
try: assert m.missing() == [] and m.optional == ["slack/bot_token: Slack bridge"], m.optional
finally: sys.modules.pop("alive"); old and sys.modules.update(alive=old)
for area in ("reports", "work"):
    w = World(); private(w.m["server"]); (getattr(w.m["server"], area) / ".git").mkdir(parents=True)
    assert w.to("server", check=True) == 1 and "is a git checkout" in w.text() and w.on() == ["pc"], (area, w.text())
    w.log.clear(); assert w.to("server") == 1 and ("pc", "freeze") not in w.log, "refused before the factory is stopped"

# ---- 23. #5260: Windows refuses a file that is being deleted: gone at the second look = nothing to copy; still refused = an error, never a silent gap
for gone in (True, False):
    w = World(); pc = w.m["pc"]; pc.put(**{"jobq__3.json": "{}"}); looks = []
    def denied(self, *a, **k):
        if self.name != "3.json": return real[0](self, *a, **k)
        looks.append(1)
        if gone and len(looks) > 1: raise FileNotFoundError(2, "gone")
        raise PermissionError(13, "being deleted")
    Path.read_bytes = denied
    try: got = w.side("pc").do("read")
    except PermissionError: got = None
    finally: Path.read_bytes = real[0]
    assert len(looks) == 2 and ((got is not None and "runs/jobq/3.json" not in {**got["files"], **got["left"]}) if gone else got is None), (gone, got)

# ---- 24. #5260: why the other side left something out of its view reaches this side's log; what else its ssh prints does not
import contextlib, io
code = "import sys; print('banner', file=sys.stderr); print('view: cloud.json: timed out', file=sys.stderr); print('{\"ok\": 1}')"
err = io.StringIO()
import testguard; guard, testguard.run = testguard.run, lambda *a: None
try:
    with contextlib.redirect_stderr(err): assert S._call([sys.executable, "-c", code], {"op": "view"}) == {"ok": 1}
finally: testguard.run = guard
assert "view: cloud.json: timed out" in err.getvalue() and "banner" not in err.getvalue(), err.getvalue()

# ---- 26. #5661: the owner-asks ledger goes along. A token the owner pasted in a message is replaced in the COPY (and only there), so the ledger is not left behind;
# a real secret never crosses, and every other file with one is still left at home
w = World(); pc, srv = w.m["pc"], w.m["server"]; private(pc); private(srv); private(w.m["laptop"])
ledger = json.dumps({"items": [{"id": "a1", "words": "make the clock bigger"}, {"id": "a2", "words": f"use {KEY} for it"}, {"id": "a3", "words": "x", "answer": "sk-ant-api03-" + "q" * 30}]})
put(pc.home / "ask_ledger.json", ledger); pc.put(**{"ask_ledger.json": ledger, "owner_todo.json": KEY})
got = w.side("pc").do("read")
assert {"home/ask_ledger.json", "runs/ask_ledger.json"} <= set(got["files"]) and "runs/owner_todo.json" in got["left"], got["left"]
assert any("home/ask_ledger.json" in n and "a2, a3" in n for n in got["notes"]) and KEY not in json.dumps(got["notes"]), got["notes"]
assert w.to("server") == 0 and KEY not in w.text(), w.text()
for f in (srv.home / "ask_ledger.json", srv.runs / "ask_ledger.json"):
    items = json.loads(f.read_text(encoding="utf-8"))["items"]
    assert [i["id"] for i in items] == ["a1", "a2", "a3"] and items[0]["words"] == "make the clock bigger", items
    assert KEY not in f.read_text() and "a1B2" not in f.read_text() and "qqqq" not in f.read_text() and items[1]["words"].startswith("use [") , items
assert (pc.home / "ask_ledger.json").read_text() == ledger, "the original is not touched"
# a private key is more than one token: the ledger with one stays at home, as every other file
w = World(); pc = w.m["pc"]; private(pc)
put(pc.home / "ask_ledger.json", json.dumps({"items": [{"id": "a1", "words": "-----BEGIN RSA PRIVATE KEY-----"}]}))
assert "home/ask_ledger.json" in w.side("pc").do("read")["left"]

# ---- 25. #5260: every state file the tools write goes along (switch.py: ALLOW, PRIVATE_HOME, OWNER_WORD) or is listed here with why it stays (one line each, in its sorted place).
# A new one that holds a guard mark or an `already told` mark belongs on the copy list: without it the other machine repeats the alarm or the work.
# why a state file stays on its machine
MACHINE = "this machine's own: its checkout, disk, load, processes, terminals, sessions, logins and installed tools"
BACKUP = "the backup of this machine: its own login, archive list and file counts"
CACHE = "a cache, or written new at every pass or reload"
HISTORY = "history and logs, no guard reads them"
JOURNAL = "the factory journal stays with its machine, its marks too"
PLAY = "play data or its jobs: they have their own user on a server (data_user.py)"
OWNER_KEYS = "keys and the owner's switches in the private folder: put there by him"
OWNER_SCRIPTS = "the owner scripts' and one-time tools' records and backups"
NOT_STATE = "not state: a file of the repo, of Claude Code or agy, or a name in a text"
GAMEFRONT = "the game's server copy (tools/gamefront): its own data folder, not the factory's state"
STAYS = {      # one file per line, sorted: the merge step keeps both sides' added lines (mechsync.LIST_FILES, #5931)
    "ci_queue.json": CACHE,
    # sorted-list: start
    ".claude.json": MACHINE,
    ".credentials.json": MACHINE,
    ".factory-hook.jsonl": NOT_STATE,
    ".meta.json": NOT_STATE,
    "3319_signin_after_update.json": OWNER_SCRIPTS,
    "3381.json": OWNER_SCRIPTS,
    "3732_console_login.json": OWNER_SCRIPTS,
    "5699_undo.json": OWNER_SCRIPTS,
    "actions_health.json": CACHE,
    "agy-enable-before.json": OWNER_SCRIPTS,
    "agy.json": MACHINE,
    "agy_login.json": MACHINE,
    "agy_proof.json": MACHINE,
    "agy_trial.json": MACHINE,
    "agy_usage.json": MACHINE,
    "alive.json": MACHINE,
    "answerer_profile.json": OWNER_KEYS,
    "area_done.json": CACHE,
    "away_care.json": MACHINE,
    "backup_drive.json": BACKUP,
    "beat.json": MACHINE,
    "beatcheck.json": MACHINE,
    "bench_issues.json": NOT_STATE,
    "board.json": CACHE,
    "card.json": CACHE,
    "cases.json": NOT_STATE,
    "churn.jsonl": HISTORY,
    "ci_signals.json": CACHE,
    "cloud.json": CACHE,
    "codex.json": MACHINE,
    "codex_role.json": MACHINE,
    "conclusions.json": PLAY,
    "config.json": NOT_STATE,
    "conflict_skips.json": CACHE,
    "console.json": OWNER_KEYS,
    "console_fresh.json": CACHE,
    "console_key_store.json": OWNER_KEYS,
    "control_health.json": MACHINE,
    "control_sessions.json": MACHINE,
    "control_state.json": MACHINE,
    "control_usage.jsonl": HISTORY,
    "counts.json": OWNER_SCRIPTS,
    "coverage.json": PLAY,
    "d1_budget.json": NOT_STATE,
    "desks.json": CACHE,
    "disk.json": MACHINE,
    "disk_check.json": MACHINE,
    "disk_stops.jsonl": HISTORY,
    "doublework.jsonl": HISTORY,
    "drive_token.json": BACKUP,
    "due_skip.json": CACHE,
    "ev_cache.json": PLAY,
    "events.jsonl": HISTORY,
    "fable_guard_cache.json": CACHE,
    "factory-agy-setup.json": OWNER_SCRIPTS,
    "factory-codex-setup.json": OWNER_SCRIPTS,
    "file-timing.jsonl": HISTORY,
    "filler_facts.json": CACHE,
    "firebase.json": OWNER_SCRIPTS,
    "freeze.json": MACHINE,
    "freeze.recovered.json": MACHINE,
    "game_canary_day.json": PLAY,
    "game_health_weekly.json": PLAY,
    "game_retro.json": PLAY,
    "gate_refused.json": OWNER_SCRIPTS,
    "gate_refused_hash.json": OWNER_SCRIPTS,
    "gh_app_token.json": MACHINE,
    "gh_budget.json": CACHE,
    "gh_cache.json": CACHE,
    "gh_cache_error.json": CACHE,
    "gh_closed.json": CACHE,
    "gitid_alarm.json": MACHINE,
    "guess_files_would.json": CACHE,
    "handoff.json": MACHINE,
    "harden_watch.json": MACHINE,
    "headless_starts.jsonl": HISTORY,
    "held_prs.json": CACHE,
    "hooks.json": NOT_STATE,
    "idle_lanes.jsonl": HISTORY,
    "inspector_mod.json": CACHE,
    "installed_plugins.json": MACHINE,
    "items.json": JOURNAL,
    "journal_merges.json": JOURNAL,
    "journal_state.json": JOURNAL,
    "journal_view.json": CACHE,
    "lanes.json": CACHE,
    "login_days.json": MACHINE,
    "login_revoked.json": MACHINE,
    "loop_gate_log.jsonl": HISTORY,
    "main_ci.json": CACHE,
    "mainsync.json": MACHINE,
    "manifest.json": OWNER_SCRIPTS,
    "map.json": OWNER_SCRIPTS,
    "mem_restarts.json": MACHINE,
    "mergegap_prs.json": CACHE,
    "mergegap_why.json": CACHE,
    "meta.json": CACHE,
    "metrics.jsonl": HISTORY,
    "mod.json": CACHE,
    "moved_away.json": MACHINE,
    "names.json": OWNER_SCRIPTS,
    "newest.json": JOURNAL,
    "note.json": OWNER_SCRIPTS,
    "now.json": GAMEFRONT,
    "orphans_seen.json": MACHINE,
    "owner_apply_allow.json": NOT_STATE,
    "owner_notice_seed.json": NOT_STATE,
    "owner_q_comments.json": CACHE,
    "owner_run_alarm.json": OWNER_SCRIPTS,
    "owner_run_state.json": OWNER_SCRIPTS,
    "owner_task_homes.json": MACHINE,
    "owner_task_idle.json": MACHINE,
    "owner_task_looks.json": CACHE,
    "owner_task_orphans.json": MACHINE,
    "owner_todo_seed.json": NOT_STATE,
    "owner_todo_waits.json": NOT_STATE,
    "package.json": NOT_STATE,
    "page.json": PLAY,
    "parent_actions.json": NOT_STATE,
    "pass.json": CACHE,
    "pass_holds.json": CACHE,
    "pass_start.json": CACHE,
    "pc.json": MACHINE,
    "pc_alarm.json": MACHINE,
    "pc_down.json": MACHINE,
    "pc_fail.json": MACHINE,
    "pc_mem.jsonl": HISTORY,
    "placement.json": MACHINE,
    "pr_conflicts.json": CACHE,
    "pr_numbers.json": CACHE,
    "presence.json": PLAY,
    "prestart_rules_log.jsonl": HISTORY,
    "privacy_cleanup_plan.json": OWNER_SCRIPTS,
    "push_no_tool.json": MACHINE,
    "push_state.json": MACHINE,
    "questions.json": CACHE,
    "queue.json": CACHE,
    "refresh_defer.json": MACHINE,
    "refresh_pending.json": MACHINE,
    "refreshes.jsonl": HISTORY,
    "refreshing.json": MACHINE,
    "registry.json": NOT_STATE,
    "relay_owner_order_pending.json": OWNER_KEYS,
    "relay_owner_order_verified.json": OWNER_KEYS,
    "rename_backup.json": OWNER_SCRIPTS,
    "result.json": HISTORY,
    "reviewer_eval_cases.json": NOT_STATE,
    "role_answer.json": MACHINE,
    "rollup.jsonl": PLAY,
    "script_gate.jsonl": HISTORY,
    "selfcheck.json": MACHINE,
    "sessions.jsonl": PLAY,
    "settings.json": NOT_STATE,
    "settings.local.json": NOT_STATE,
    "show_sessions.json": CACHE,
    "silence.jsonl": HISTORY,
    "skill_usage.jsonl": HISTORY,
    "slack_allow.json": NOT_STATE,
    "slack_bridge_watch.json": MACHINE,
    "slack_delivery.jsonl": HISTORY,
    "sos_starts.json": MACHINE,
    "sos_ticks.jsonl": HISTORY,
    "spam_dropped.jsonl": HISTORY,
    "state-before.json": OWNER_SCRIPTS,
    "state.json": PLAY,
    "state_packet.json": CACHE,
    "status_comment_log.jsonl": HISTORY,
    "step_budget.json": NOT_STATE,
    "stuck_lanes.json": CACHE,
    "tap_cards.json": OWNER_SCRIPTS,
    "task_watch.json": NOT_STATE,
    "temp_overrides.json": MACHINE,
    "tick.json": PLAY,
    "tiers.json": NOT_STATE,
    "todos.json": CACHE,
    "tool_update.json": MACHINE,
    "tool_update_installs.json": MACHINE,
    "tree_state.json": CACHE,
    "trial_conclusions.json": PLAY,
    "trials.json": NOT_STATE,
    "trim.json": JOURNAL,
    "unblock_priority.jsonl": HISTORY,
    "undone.json": OWNER_SCRIPTS,
    "universe.json": NOT_STATE,
    "unread_picks.json": CACHE,
    "usage_by_entity.json": CACHE,
    "usage_headless.jsonl": HISTORY,
    "usage_sessions.jsonl": HISTORY,
    "vapid_backup.json": OWNER_KEYS,
    "wait.json": OWNER_SCRIPTS,
    "watchdog_self_restart.json": MACHINE,
    "windows.json": CACHE,
    "wording_gate.jsonl": HISTORY,
    "working.json": CACHE,
    # sorted-list: end
}
import fnmatch, re
def state_names():
    """{file name: where} of every .json / .jsonl name in quotes in the tools' sources."""
    out = {}
    for p in sorted(HERE.parent.rglob("*.py")):
        if p.name.startswith("test_") or {"tests", "testdata"} & set(p.parts): continue
        for n in re.findall(r"""["'](?:[\w.{}-]+/)*([\w.-]+\.jsonl?)["']""", p.read_text(encoding="utf-8", errors="replace")): out.setdefault(n, p.name)
    return out
goes_along = [k.rsplit("/", 1)[-1] for k in (*S.ALLOW, *S.PRIVATE_HOME, *S.OWNER_WORD) if not k.endswith(("/*.jsonl", "/[0-9]*.json"))] + "actions.jsonl dot_ops.jsonl dot_do.jsonl task_requests.jsonl".split()      # audit/
def copied(n): return any(fnmatch.fnmatchcase(n, g) for g in goes_along)
stays_here = set(STAYS); found = state_names()
lost = [f"{n} ({w})" for n, w in sorted(found.items()) if not copied(n) and n not in stays_here]
assert not lost, f"put each on the copy list of tools/move/switch.py, or in STAYS here with the reason: {lost}"
both = [n for n in stays_here if copied(n)]; assert not both, f"on both lists: {both}"
w = World(); pc, srv = w.m["pc"], w.m["server"]
marks = ("mirror.json", "split_flip.json", "usage_alarms.json", "alerts.json", "main_red.json", "use_it_owner.json")
pc.put(**{**{n: "{}" for n in marks}, "health__act.json": "{}", "observer.last": "1", "reports__week.read": "1"}); assert w.to("server") == 0, w.text()
for n in (*marks, "health/act.json", "observer.last", "reports/week.read"): assert (srv.runs / n).exists(), n
print("test_switch: all ok")

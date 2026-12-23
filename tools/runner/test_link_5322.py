"""#5322 Sessions on several named machines message each other with the same msg.py: two or three temp run folders and a fake link (no server, no ssh).
The real link (ssh) is not tested here: there is no second machine yet. Run: python3 tools/runner/test_link_5322.py"""
import os, sys, json, tempfile, subprocess
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-link5322-"); os.environ.pop("OREN_ROLE", None)
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import jobq as Q, link as L, msg as M, factory_journal as FJ

PC, SRV, VPS = "pc", "server", "vps"
SESSIONS = {PC: ["orchestrator", "inspector"], SRV: ["executor", "owner-task-*"], VPS: ["inbox"]}
T = 1_797_674_400.0

class World:
    """Machines as run folders. opens: {machine: [machines it can open]}; via: {machine: {destination: relay}}."""
    def __init__(self, names, opens, via=None):
        self.runs = {n: Path(tempfile.mkdtemp(prefix=f"runs-{n}-")) for n in names}
        self.cfg = {n: {"this_machine": n, "machines": {m: {"sessions": SESSIONS[m], **({"open": ["ssh", m]} if m in opens.get(n, []) else {}),
                    **({"via": via[n][m]} if m in (via or {}).get(n, {}) else {})} for m in names}} for n in names}
        self.off, self.typed, self.lose_answer, self.alarms, self.now = set(), {n: [] for n in names}, 0, [], T
    def hc(self, n): return lambda *a, **k: (self.typed[n].append((a[1], a[2])), (0, ""))[1]
    def send(self, n, frm, to, kind, text, now=T, **k): return M.send(frm, to, kind, text, runs=self.runs[n], hc=self.hc(n), now=now, cfg=self.cfg[n], **k)
    def call(self, argv, request):
        """The fake link: the request reaches the other machine as text, the answer comes back as text; None = no connection."""
        n = argv[1]
        if n in self.off: return None
        answer = json.dumps(L.serve(json.loads(json.dumps(request)), runs=self.runs[n], cfg=self.cfg[n], now=self.now))
        if self.lose_answer: self.lose_answer -= 1; return None      # stored there, but the connection dropped before the answer
        return json.loads(answer)
    def step(self, now=T, times=1):
        """What the watchdog of each machine that is on does every 20 s: the link, then its queue."""
        self.now = now
        for _ in range(times):
            for n in self.runs:
                if n in self.off: continue
                L.tick(self.runs[n], self.cfg[n], call=self.call, now=now, wait=0)
                Q.drain(lambda j: Q.post(j, self.runs[n], hc=self.hc(n)), lambda j: self.alarms.append(j) or True, runs=self.runs[n])
    def waiting(self, n): return [w["id"] for w in L.waiting(self.runs[n])]
    def open(self, n): return set(M.load(self.runs[n])["open"])
    def alarm(self, now):
        got = []
        for n in self.runs:
            if n not in self.off: M.tick(self.runs[n], lambda who, mid, text: got.append((n, who, mid, text)) or True, now=now)
        return got

def two(): return World([PC, SRV], {PC: [SRV]})      # only the PC can open the connection (acceptance 4) in every two-machine case below

# 1 + 4: a message to a named session on the other machine, and the reply back; both ways; the server never opens anything
w = two()
a = w.send(PC, "orchestrator", "executor", "ASK", "how many lanes?")
assert a["rc"] == 0 and a["waiting"] == SRV and not w.typed[PC], a
w.step()
assert w.typed[SRV] == [("executor", f"{a['header']} how many lanes?")], w.typed
r = w.send(SRV, "executor", "orchestrator", "ANSWER", "six", re=a["id"], now=T + 60)
assert r["waiting"] == PC and w.open(SRV) == set() and w.open(PC) == {a["id"]}, "the ask closes at home when the reply arrives there"
w.step(T + 60, times=2)
assert w.typed[PC] == [("orchestrator", f"{r['header']} six")] and w.open(PC) == set() and f"re={a['id']}" in r["header"], w.typed
b = w.send(SRV, "executor", "inspector", "TASK", "from there"); w.step(times=2)
assert w.typed[PC][-1] == ("inspector", f"{b['header']} from there")
c = w.send(PC, "inspector", "executor", "RESULT", "done"); w.step()      # no --re: the one open ask of the pair, and its id travels along
assert c["closed"] == [b["id"]] and w.open(SRV) == set() and f"re={b['id']}" in w.typed[SRV][-1][1], (c, w.typed)
# a session no list names: the reply finds its way back through the open ask
d = w.send(SRV, "issue-7", "orchestrator", "ASK", "which one?"); w.step(times=2)
e = w.send(PC, "orchestrator", "issue-7", "ANSWER", "this one"); w.step()
assert e["waiting"] == SRV and w.typed[SRV][-1] == ("issue-7", f"{e['header']} this one") and w.open(SRV) == set()
# a task of a watchdog (a script, no window) is closed on the watchdog's own machine
f = w.send(PC, "watchdog", "executor", "TASK", "report"); w.step()
n_typed = len(w.typed[PC]); w.send(SRV, "executor", "watchdog", "RESULT", "ok", re=f["id"]); w.step(times=2)
assert w.open(PC) == set() and len(w.typed[PC]) == n_typed
assert all(not w.waiting(n) for n in (PC, SRV))
# a reply that could not be stored (disk full) is told at once and closes nothing
g = w.send(SRV, "executor", "orchestrator", "ASK", "q"); w.step(times=2); keep_put = L.put
def full(*a, **k): raise OSError("disk full")
L.put = full; h = w.send(PC, "orchestrator", "executor", "ANSWER", "a"); L.put = keep_put
assert h["rc"] == 1 and "closed" not in h and "waiting" not in h and g["id"] in w.open(PC), h

# 2 waiting until the other side has stored it; stored is enough, its watchdog may type it later
w = two(); w.off.add(SRV)
a = w.send(PC, "orchestrator", "executor", "ASK", "q"); w.step(times=3)
assert w.waiting(PC) == [a["id"]] and "waiting" in L.lines(w.runs[PC], now=T + 300)[0] and "5 min" in L.lines(w.runs[PC], now=T + 300)[0]
ev = lambda n, name: [e["detail"]["id"] for e in FJ.read(source="messages", event=name, runs=w.runs[n], since=0)]
assert ev(PC, "msg_delivered") == []
w.off.clear(); L.tick(w.runs[PC], w.cfg[PC], call=w.call, now=T, wait=0)
assert w.waiting(PC) == [] and ev(PC, "msg_delivered") == [a["id"]] and w.typed[SRV] == [], "stored there, not typed yet"
w.step(); assert len(w.typed[SRV]) == 1
assert not list((w.runs[PC] / "link" / "out").glob("*")), "the text is gone here once it is stored there"

# 3 the other side is off, both ways; nothing is lost, each arrives exactly once, in order, also when an answer of the link is lost
w = two(); w.off.add(SRV)
out = [w.send(PC, "orchestrator", "executor", "RESULT", f"to {i}", now=T + i)["id"] for i in range(5)]
back = [w.send(SRV, "executor", "orchestrator", "RESULT", f"back {i}", now=T + i)["id"] for i in range(5)]
w.step(times=4); assert not w.typed[SRV] and not w.typed[PC]
w.off.clear(); w.lose_answer = 3; w.step(times=8)
assert [t.split("] ")[1] for _, t in w.typed[SRV]] == [f"to {i}" for i in range(5)], w.typed[SRV]
assert [t.split("] ")[1] for _, t in w.typed[PC]] == [f"back {i}" for i in range(5)], w.typed[PC]
assert not w.waiting(PC) and not w.waiting(SRV) and not w.alarms
# a restart between "handed to the local queue" and "noted as handed": still once
again = [{"id": back[0], "origin": SRV, "dest": PC, "from": "executor", "to": "orchestrator", "kind": "RESULT", "text": "back 0", "at": T, "re": None}]
(w.runs[PC] / "link" / "seen" / back[0]).unlink(); assert L.store(again, SRV, w.runs[PC], w.cfg[PC]) == [back[0]]; w.step(times=2); assert len(w.typed[PC]) == 5

# a repeat of a message whose job a person dropped from the queue here (jobq.py drop) does not come back
w = two(); a = w.send(PC, "orchestrator", "executor", "RESULT", "x"); L.tick(w.runs[PC], w.cfg[PC], call=w.call, now=T, wait=0)
rep = json.loads((w.runs[SRV] / "link" / "in" / f"{a['id']}.json").read_text(encoding="utf-8"))
L.tick(w.runs[SRV], w.cfg[SRV], call=w.call, now=T, wait=0); assert Q.drop(a["id"], runs=w.runs[SRV])
assert L.store([rep], PC, w.runs[SRV], w.cfg[SRV]) == [a["id"]]; w.step(times=2); assert not w.typed[SRV]

# 5 no text in any journal or left-over file, and no process (gh, git, ...) is started by a message
SECRET = "secret-text-5322"
def no_process(*a, **k): raise AssertionError(f"a process was started: {a}")
w = two(); keep = (subprocess.Popen, subprocess.run); subprocess.Popen = subprocess.run = no_process
try:
    a = w.send(PC, "orchestrator", "executor", "ASK", SECRET); w.step(times=2)
    w.send(SRV, "executor", "orchestrator", "ANSWER", SECRET, re=a["id"]); w.step(times=3)
finally: subprocess.Popen, subprocess.run = keep
assert SECRET in w.typed[SRV][0][1] and SECRET in w.typed[PC][0][1]
for n in w.runs:
    for f in w.runs[n].rglob("*"):
        assert not f.is_file() or SECRET not in f.read_text(encoding="utf-8"), f"text left in {f}"
src = (HERE / "link.py").read_text(encoding="utf-8"); assert "import file" not in src and "ghcache" not in src

# 6 an unanswered ask: ONE alarm, at the sender's machine, whether it arrived or still waits
w = two(); a = w.send(PC, "orchestrator", "executor", "ASK", "q"); w.step()
assert a["id"] in w.open(SRV) and w.alarm(T + 29 * 60) == []
got = w.alarm(T + 31 * 60) + w.alarm(T + 50 * 60)
assert len(got) == 1 and got[0][:3] == (PC, "orchestrator", a["id"]) and "not arrived" not in got[0][3], got
w = two(); w.off.add(SRV); a = w.send(PC, "orchestrator", "executor", "ASK", "q"); w.step()
got = w.alarm(T + 31 * 60); assert len(got) == 1 and "has not arrived on machine server" in got[0][3], got
w.off.clear(); w.step(T + 32 * 60); assert w.typed[SRV] and w.alarm(T + 70 * 60) == []

# 7 one machine in the list (the tracked settings) or none: as before, nothing of the link is written
import localcfg
tracked = localcfg.load_file(HERE / "config.toml"); assert list(tracked["machines"]) == [tracked["this_machine"]] == ["pc"]
for cfg in (tracked, {}, {"this_machine": "typo", "machines": {PC: {}, SRV: {"sessions": ["executor"]}}}):
    runs = Path(tempfile.mkdtemp(prefix="runs-one-")); typed = []
    r = M.send("orchestrator", "executor", "ASK", "x", runs=runs, hc=lambda *a, **k: (typed.append(a), (0, ""))[1], now=T, cfg=cfg)
    assert typed == [("send", "executor", f"{r['header']} x")] and set(r) == {"id", "header", "rc"} and len(r["id"]) == 7, r
    assert M.load(runs)["open"] == {r["id"]: {"from": "orchestrator", "to": "executor", "kind": "ASK", "at": T, "alarmed": False}}
    assert L.tick(runs, cfg, call=no_process, now=T, wait=0) == [] and not (runs / "link").exists()

# 8 three machines: any two of them, both ways; the servers cannot open each other, the PC carries between them. Adding one = settings only
w = World([PC, SRV, VPS], {PC: [SRV, VPS]}, via={SRV: {VPS: PC}, VPS: {SRV: PC}})
who = {PC: "orchestrator", SRV: "executor", VPS: "inbox"}
for x in who:
    for y in who:
        if x == y: continue
        a = w.send(x, who[x], who[y], "ASK", f"{x} asks {y}")
        w.step(times=1 if x == PC else 3); assert w.typed[y][-1] == (who[y], f"{a['header']} {x} asks {y}"), (x, y, w.typed)
        r = w.send(y, who[y], who[x], "ANSWER", f"{y} answers {x}", re=a["id"]); w.step(times=4)
        assert w.typed[x][-1] == (who[x], f"{r['header']} {y} answers {x}") and not w.open(x) and not w.open(y), (x, y)
assert sum(map(len, w.typed.values())) == 12 and not any(w.waiting(n) for n in who)
# carried by a third machine: still waiting until the last one has stored it; a lost copy on the way is sent again
w.off.add(VPS); a = w.send(SRV, "executor", "inbox", "RESULT", "via"); w.step(times=3)
assert w.waiting(SRV) == [a["id"]], "the PC has it, the vps does not"
for f in (w.runs[PC] / "link" / "out").glob("*"): f.unlink()
w.off.clear(); w.step(times=2); assert not w.typed[VPS][4:]
w.step(T + L.RESEND_S + 1, times=4); assert w.typed[VPS][-1][1].endswith("via") and len(w.typed[VPS]) == 5 and not w.waiting(SRV)

# 9 a wrong machine on the other end (both think they are "pc"), an unknown sender or a bad id: nothing is stored, the message keeps waiting
w = two(); w.cfg[SRV]["this_machine"] = PC; a = w.send(PC, "orchestrator", "executor", "TASK", "x"); w.step()
assert w.waiting(PC) == [a["id"]] and not (w.runs[SRV] / "link" / "in").exists()
w.cfg[SRV]["this_machine"] = SRV
assert "error" in L.serve({"from": PC, "to": VPS, "give": [], "got": []}, runs=w.runs[SRV], cfg=w.cfg[SRV]), "the call was meant for another machine"
assert "error" in L.serve({"from": "stranger", "to": SRV, "give": [], "got": []}, runs=w.runs[SRV], cfg=w.cfg[SRV])
assert L.serve({"from": PC, "to": SRV, "give": [{"id": "../x", "dest": SRV, "origin": PC}, "junk", {"id": "m12345678"}], "got": ["../x"]}, runs=w.runs[SRV], cfg=w.cfg[SRV])["stored"] == []

# 10 the real command of the other side: one JSON in, one JSON line out; `jobq.py list` names what waits
env = {**os.environ, "RUNNER_RUNS": str(w.runs[PC])}
p = subprocess.run([sys.executable, str(HERE / "link.py"), "serve"], input=json.dumps({"from": "stranger", "to": "pc", "give": [], "got": []}), env=env, capture_output=True, text=True, encoding="utf-8")
assert p.returncode == 0 and "error" in json.loads(p.stdout.splitlines()[-1]), (p.stdout, p.stderr)
p = subprocess.run([sys.executable, str(HERE / "jobq.py"), "list"], env=env, capture_output=True, text=True, encoding="utf-8")
assert a["id"] in p.stdout and "waiting" in p.stdout, (p.stdout, p.stderr)
assert subprocess.run([sys.executable, str(HERE / "link.py"), "nope"], env=env, capture_output=True).returncode == 2

# 11 the watchdog runs the link in the fast pass
import watchdog as W
seen = []; W.fast_bg = lambda name, fn: seen.append(name); W.R.RUNS = Path(tempfile.mkdtemp()); W.jobq_kick()
assert seen == ["link_tick", "jobq_tick"], seen
print("ok test_link_5322")

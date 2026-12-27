"""#3344 msg.py: one send command between roles (header, journal without text, replies matched by id, ONE alarm per unanswered id).
Fakes only (#2802). Run: python3 tools/runner/test_msg.py"""
import os, sys, json, tempfile, subprocess, importlib.util
from pathlib import Path
os.environ["OREN_TEST"] = "1"; RUNS = Path(tempfile.mkdtemp(prefix="runs-msg3344-")); os.environ["RUNNER_RUNS"] = str(RUNS)
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-msg3344-")
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import msg as M

sent = []
def hc(*a, **k): sent.append(a); return 0, ""
def journal():
    out = []
    for f in sorted(RUNS.rglob("*.jsonl")):
        out += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [e for e in out if e.get("event") == "msg_sent"]

# 1 send: through hc, the delivered text starts with [from>to KIND id]
SECRET = "please fix the lane secret-text-123"
r = M.send("executor", "orchestrator", "ASK", SECRET, runs=RUNS, hc=hc, now=1000.0)
assert r["rc"] == 0 and r["id"], r
assert len(sent) == 1 and sent[0][:2] == ("send", "orchestrator"), sent
assert sent[0][2] == f"[executor>orchestrator ASK {r['id']} 1970-01-01 02:16 IL] {SECRET}", sent[0][2]      # #4825: the header carries the Israel time (now=1000.0)
# 2 journal: from, to, kind, id, rc; never the text
ev = journal(); assert len(ev) == 1, ev
d = ev[0].get("detail") or {}
assert d.get("from") == "executor" and d.get("to") == "orchestrator" and d.get("kind") == "ASK" and d.get("id") == r["id"] and d.get("rc") == 0, ev
assert "secret-text-123" not in json.dumps(ev), "the journal never holds the text"
# 3 missing reply: nothing at 29 min, ONE alarm to the sender at 30 min, none again (one per id)
alarms = []
al = lambda sender, mid, text: alarms.append((sender, mid, text))
assert M.tick(RUNS, al, now=1000.0 + 29 * 60) == [] and alarms == []
assert M.tick(RUNS, al, now=1000.0 + 31 * 60) == [r["id"]] and len(alarms) == 1 and alarms[0][0] == "executor" and alarms[0][1] == r["id"], alarms
assert "secret-text" not in alarms[0][2], "the alarm holds ids, not the message text"
assert M.tick(RUNS, al, now=1000.0 + 90 * 60) == [] and len(alarms) == 1, "no duplicate alarm"
# 4 reply: an ANSWER with --re closes an ask before the 30 min; a reply that carries another id does not
sent.clear(); alarms.clear()
a = M.send("executor", "orchestrator", "TASK", "do x", runs=RUNS, hc=hc, now=5000.0)
M.send("orchestrator", "executor", "ANSWER", "wrong", re="nope", runs=RUNS, hc=hc, now=5100.0)
assert sent[-1][2].startswith(f"[orchestrator>executor ANSWER ") and "nope" in sent[-1][2].split("]")[0], sent[-1]
assert M.tick(RUNS, al, now=5000.0 + 31 * 60) == [a["id"]], "a reply with another id closes nothing"
b = M.send("executor", "orchestrator", "ASK", "q", runs=RUNS, hc=hc, now=9000.0)
M.send("orchestrator", "executor", "ANSWER", "yes", re=b["id"], runs=RUNS, hc=hc, now=9100.0)
assert M.tick(RUNS, al, now=9000.0 + 31 * 60) == [] and not [x for x in alarms if x[1] == b["id"]], alarms
c = M.send("executor", "orchestrator", "TASK", "t", runs=RUNS, hc=hc, now=20000.0)
M.send("orchestrator", "executor", "RESULT", "done", re=c["id"], runs=RUNS, hc=hc, now=20100.0)
assert M.tick(RUNS, al, now=20000.0 + 40 * 60) == [], "RESULT closes a TASK"
# 5 a failed send opens nothing; RESULT/ALARM/ANSWER never open an ask
bad = M.send("executor", "orchestrator", "ASK", "q", runs=RUNS, hc=lambda *a, **k: (1, ""), now=30000.0)
assert bad["rc"] == 1 and M.tick(RUNS, al, now=30000.0 + 3600) == [], "not delivered: nothing to wait for"
M.send("executor", "orchestrator", "RESULT", "r", runs=RUNS, hc=hc, now=31000.0); M.send("executor", "orchestrator", "ALARM", "a", runs=RUNS, hc=hc, now=31000.0)
assert M.tick(RUNS, al, now=31000.0 + 3600) == []
# 6 under OREN_TEST nothing is sent (#2802): the real hc is never reached, the id and the header are still made
real = M.send("executor", "orchestrator", "ASK", "x", runs=RUNS)
assert real["rc"] == 0 and real.get("skipped") is True, real
# 7 CLI: an unknown kind or flag exits 2; a good call under OREN_TEST exits 0 and prints the header
def cli(*a): return subprocess.run([sys.executable, str(HERE / "msg.py"), *a], env=dict(os.environ), capture_output=True, text=True)
assert cli("send", "orchestrator", "SHOUT", "x").returncode == 2
assert cli("send", "orchestrator", "ASK", "x", "--bogus", "1").returncode == 2
assert cli("send", "orchestrator").returncode == 2 and cli("nope").returncode == 2
ok = cli("send", "orchestrator", "ASK", "hello", "--from", "inspector"); assert ok.returncode == 0 and "[inspector>orchestrator ASK " in ok.stdout, (ok.stdout, ok.stderr)
# 8 the owner-ask recorder of #3310 skips a message with this header (a message to the inspector)
spec = importlib.util.spec_from_file_location("guard", ROOT / ".claude/hooks/guard.py"); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
sys.path.insert(0, str(ROOT / ".claude/hooks")); import ask_gate, ask_ledger as L
ask_gate.role_of = lambda ev: "inspector"
head = M.header("executor", "inspector", "ASK", "m1abc2") + " please add a hint button to the lanes page"
before = len(L.load()["items"]); G.record_ask({"prompt": head, "fake_role": "inspector"})
assert len(L.load()["items"]) == before, "an agent message with the msg.py header is not an owner ask"
G.record_ask({"prompt": "please add a hint button to the lanes page", "fake_role": "inspector"})
assert len(L.load()["items"]) == before + 1, "control: the same words without the header are recorded"
# 9 the watchdog step: msg_tick sends the ONE alarm to the sender as an ALARM message with the header
import watchdog as W
gone = []
fake = lambda *a, **k: (gone.append(a), {"rc": 0})[1]
b2 = M.send("inspector", "executor", "ASK", "q2", runs=RUNS, hc=hc, now=50000.0)
W.R.RUNS = RUNS
assert W.msg_tick(send=fake, now=50000.0 + 31 * 60) == [b2["id"]]
assert gone and gone[0][:3] == ("watchdog", "inspector", "ALARM") and b2["id"] in gone[0][3], gone
assert W.msg_tick(send=fake, now=50000.0 + 99 * 60) == [] and len(gone) == 1
# 10 no sender -> exit 2 (the alarm would go to no session); the sender from OREN_ROLE makes the header and the journal `from`
def cli_env(env, *a): return subprocess.run([sys.executable, str(HERE / "msg.py"), *a], env=env, capture_output=True, text=True)
e0 = {k: v for k, v in os.environ.items() if k != "OREN_ROLE"}
no = cli_env(e0, "send", "orchestrator", "ASK", "x"); assert no.returncode == 2 and "no sender" in no.stderr, (no.returncode, no.stderr)
yes = cli_env({**e0, "OREN_ROLE": "inbox"}, "send", "orchestrator", "ASK", "x"); assert yes.returncode == 0 and yes.stdout.startswith("[inbox>orchestrator ASK "), yes.stdout
assert cli_env({**e0, "OREN_ROLE": "inbox"}, "send", "orchestrator", "ASK", "x", "--from", "executor").stdout.startswith("[executor>"), "--from wins"
os.environ["OREN_ROLE"] = "inbox"; r_env = M.send(os.environ["OREN_ROLE"], "orchestrator", "ASK", "q", runs=RUNS, hc=hc, now=60000.0); del os.environ["OREN_ROLE"]
assert (journal()[-1].get("detail") or {})["from"] == "inbox" and r_env["header"].startswith("[inbox>orchestrator ASK ")
# 11 a failed alarm send is retried at the next tick, then ONE alarm only; a day of failures drops the id
f1 = M.send("inspector", "executor", "ASK", "q3", runs=RUNS, hc=hc, now=70000.0); tries = []
def flaky(sender, mid, text):
    if mid != f1["id"]: return {"rc": 0}
    tries.append(mid); return {"rc": 1} if len(tries) == 1 else {"rc": 0}
assert M.tick(RUNS, flaky, now=70000.0 + 31 * 60).count(f1["id"]) == 0 and len(tries) == 1, "failed: not marked"
assert f1["id"] in M.tick(RUNS, flaky, now=70000.0 + 32 * 60) and len(tries) == 2, "retried"
assert f1["id"] not in M.tick(RUNS, flaky, now=70000.0 + 33 * 60) and len(tries) == 2, "still one alarm per id"
f2 = M.send("inspector", "executor", "ASK", "q4", runs=RUNS, hc=hc, now=80000.0)
M.tick(RUNS, lambda *a: {"rc": 1}, now=80000.0 + 31 * 60); assert f2["id"] in M.load(RUNS)["open"]
M.tick(RUNS, lambda *a: {"rc": 1}, now=80000.0 + 25 * 3600); assert f2["id"] not in M.load(RUNS)["open"], "dropped after a day of failed alarms"
M.tick(RUNS, flaky, now=70000.0 + 25 * 3600); assert f1["id"] not in M.load(RUNS)["open"], "an alarmed id is forgotten after a day"
# 12 every role session starts with OREN_ROLE (the settings env of recover.control_argv)
import recover as C
for role in ("orchestrator", "inbox", "inspector", "executor"):
    argv = C.control_argv(role, "/x/repo", "/x/plug", role_env=True)[1]
    assert json.loads(argv[argv.index("--settings") + 1])["env"]["OREN_ROLE"] == role, role
assert "role_env=True" in (HERE / "recover.py").read_text(encoding="utf-8").split("def start_control")[1], "start_control (the real launch) turns it on"

# 10 #4549: an ASK that waits on an owner answer (NEEDS OWNER / NEEDS YOU) is never alarmed; an ask with a done_at is never alarmed; a plain old ask still is
RUNS2 = Path(tempfile.mkdtemp(prefix="runs-msg4549-")); alarms2 = []; al2 = lambda sender, mid, text: alarms2.append(mid)
w1 = M.send("orchestrator", "inspector", "ASK", "NEEDS OWNER: which voice?", runs=RUNS2, hc=hc, now=1000.0)
w2 = M.send("orchestrator", "inspector", "ASK", "needs you: merge ok?", runs=RUNS2, hc=hc, now=1000.0)
w3 = M.send("orchestrator", "inspector", "TASK", "NEEDS OWNER: x", runs=RUNS2, hc=hc, now=1000.0)
pl = M.send("orchestrator", "inspector", "ASK", "what is the lane count?", runs=RUNS2, hc=hc, now=1000.0)
dn = M.send("orchestrator", "inspector", "ASK", "plain ask with done_at", runs=RUNS2, hc=hc, now=1000.0)
st2 = M.load(RUNS2); st2["open"][dn["id"]]["done_at"] = 1500.0; M.save(st2, RUNS2)
assert "NEEDS OWNER" not in json.dumps(M.load(RUNS2)), "the state still holds no text, only a flag"
assert M.tick(RUNS2, al2, now=1000.0 + 32 * 60) == [pl["id"]] and alarms2 == [pl["id"]], (alarms2, "only the plain ask without done_at is alarmed")
assert M.tick(RUNS2, al2, now=1000.0 + 12 * 3600) == [], "the owner-waiting ask stays quiet for hours"
# 11 #4549 point 1: the owner round list shows one line per open owner-waiting ask (roles, id, minutes), never the text, and never a plain ask
wl = M.waiting_owner(RUNS2, now=1000.0 + 90 * 60)
assert len(wl) == 3 and all(("NEEDS" not in x and "voice" not in x and "merge" not in x) for x in wl), wl
assert {w1["id"], w2["id"], w3["id"]} == {x.split()[2] for x in wl} and pl["id"] not in " ".join(wl) and dn["id"] not in " ".join(wl), wl
assert wl[0] == f"orchestrator>inspector ASK {w1['id']} - waits on the owner for 90 min", wl
import owner_cards as OC      # owner_cards.py list = the source the owner-round skill reads
assert all(x in OC.with_waits("אין כרגע שינויים שמחכים לאישורך.", wl) for x in wl) and OC.with_waits("t", []) == "t"
assert len(M.waiting_owner(RUNS2, now=1000.0 + 3 * 86400)) == 3, "still listed after the 24 h that drop a plain ask"
M.tick(RUNS2, al2, now=1000.0 + 8 * 86400); assert M.waiting_owner(RUNS2, now=1000.0 + 8 * 86400) == [], "dropped after 7 days"
M.send("orchestrator", "inspector", "ANSWER", "ok", re=w1["id"], runs=RUNS2, hc=hc, now=1000.0)
# 11 #4679: a reply without --re closes the ONE open ask/task of that pair; with two open it closes none and says which ids
RUNS3 = Path(tempfile.mkdtemp(prefix="runs-msg4679-")); al3 = []
alarm3 = lambda sender, mid, text: al3.append((sender, mid, text))
one = M.send("executor", "orchestrator", "ASK", "q", runs=RUNS3, hc=hc, now=1000.0)
other = M.send("inspector", "orchestrator", "ASK", "q", runs=RUNS3, hc=hc, now=1001.0)      # another pair: never touched by the reply below
r1 = M.send("orchestrator", "executor", "ANSWER", "plain reply, no --re", runs=RUNS3, hc=hc, now=1100.0)
assert r1.get("closed") == [one["id"]] and "open" not in r1, r1
assert M.tick(RUNS3, alarm3, now=1000.0 + 31 * 60) == [other["id"]], "the one ask is closed, the other pair's ask still alarms"
t1 = M.send("executor", "orchestrator", "TASK", "t1", runs=RUNS3, hc=hc, now=20000.0); t2 = M.send("executor", "orchestrator", "ASK", "q2", runs=RUNS3, hc=hc, now=20010.0)
r2 = M.send("orchestrator", "executor", "RESULT", "plain", runs=RUNS3, hc=hc, now=20100.0)
assert not r2.get("closed") and sorted(r2["open"]) == sorted([t1["id"], t2["id"]]), r2
assert set(M.load(RUNS3)["open"]) >= {t1["id"], t2["id"]}, "two open: nothing is closed"
cli_out = M.reply_hint(r2); assert t1["id"] in cli_out and "--re" in cli_out, cli_out
r3 = M.send("orchestrator", "executor", "ANSWER", "named", re=t1["id"], runs=RUNS3, hc=hc, now=20200.0)
assert set(M.load(RUNS3)["open"]) >= {t2["id"]} and t1["id"] not in M.load(RUNS3)["open"], "--re still closes exactly the named one"
r4 = M.send("orchestrator", "executor", "ANSWER", "now one left", runs=RUNS3, hc=hc, now=20300.0); assert r4.get("closed") == [t2["id"]]
nothing = M.send("orchestrator", "executor", "ANSWER", "nothing open", runs=RUNS3, hc=hc, now=20400.0); assert not nothing.get("closed") and not nothing.get("open")
# a failed send closes nothing; an ALARM or a message to a third role closes nothing
f1 = M.send("executor", "orchestrator", "ASK", "q3", runs=RUNS3, hc=hc, now=30000.0)
M.send("orchestrator", "executor", "ANSWER", "x", runs=RUNS3, hc=lambda *a, **k: (1, ""), now=30100.0); assert f1["id"] in M.load(RUNS3)["open"]
M.send("orchestrator", "executor", "ALARM", "x", runs=RUNS3, hc=hc, now=30100.0); assert f1["id"] in M.load(RUNS3)["open"]
M.send("inspector", "executor", "ANSWER", "x", runs=RUNS3, hc=hc, now=30100.0); assert f1["id"] in M.load(RUNS3)["open"]
# 12 #4679: the alarm names the id and what to run; no alarm for an ask the receiver already answered after it (fake journal, the open record is stale)
al3.clear(); RUNS4 = Path(tempfile.mkdtemp(prefix="runs-msg4679b-"))
q = M.send("executor", "orchestrator", "ASK", "q", runs=RUNS4, hc=hc, now=1000.0)
st4 = M.load(RUNS4); M.send("orchestrator", "executor", "ANSWER", "a", re=q["id"], runs=RUNS4, hc=hc, now=1500.0)      # the answer is journaled ...
M.save(st4, RUNS4)      # ... but the open record is stale again (an ask re-added): the journal still tells it was answered
assert q["id"] in M.load(RUNS4)["open"]
assert M.tick(RUNS4, alarm3, now=1000.0 + 31 * 60) == [] and al3 == [], "answered per the journal: no false alarm"
M.send("orchestrator", "executor", "ANSWER", "old", runs=RUNS4, hc=hc, now=8000.0)      # an answer from BEFORE the ask does not count
q2 = M.send("executor", "orchestrator", "ASK", "q2", runs=RUNS4, hc=hc, now=9000.0)      # nor does a message of someone else
M.send("inspector", "executor", "ANSWER", "x", runs=RUNS4, hc=hc, now=9100.0)
assert M.tick(RUNS4, alarm3, now=9000.0 + 31 * 60) == [q2["id"]]
assert f"--re {q2['id']}" in al3[0][2] and q2["id"] in al3[0][2] and "msg.py send executor ANSWER" in al3[0][2], al3[0][2]
print("ok test_msg")

# 11 #4825: the header carries the Israel time (israel_time.fmt, no hand-rolled tz math); 2026-12-19 10:00 UTC = 12:00 IL (winter, +2)
import israel_time as IT
T = 1797674400.0
stamp = IT.fmt(T)
assert stamp.startswith("2026-12-19") and stamp.endswith("12:00"), stamp
assert M.header("a", "b", "ASK", "m1", now=T) == f"[a>b ASK m1 {stamp} IL]"
assert M.header("a", "b", "RESULT", "m2", "m1", now=T) == f"[a>b RESULT m2 re=m1 {stamp} IL]"
sent11 = []
M.send("executor", "orchestrator", "TASK", "x", runs=RUNS, hc=lambda *a, **k: (sent11.append(a) or (0, "")), now=T)
assert sent11[0][2].startswith(f"[executor>orchestrator TASK m") and f" {stamp} IL] x" in sent11[0][2], sent11
import spam_gate
assert spam_gate.KIND_HEAD.match(sent11[0][2]), "spam_gate still reads the stamped header"
import alerts as AL
assert AL.stamped("WATCHDOG: x").endswith(" IL WATCHDOG: x") and AL.stamped("x")[:4] == IT.fmt()[:4], AL.stamped("x")      # the alert default send adds the same stamp
print("msg israel time ok")

# #4909 (4788 A): ASK/TASK/ALARM to the inspector only when it waits on the owner or is P0
assert M.inspector_refused("orchestrator", "inspector", "ASK", "please look at X")
assert M.inspector_refused("executor", "inspector", "TASK", "do Y")
assert not M.inspector_refused("orchestrator", "inspector", "ASK", "NEEDS OWNER: money")
assert not M.inspector_refused("inbox", "inspector", "ALARM", "p0 down")
assert not M.inspector_refused("orchestrator", "inspector", "RESULT", "done")      # a reply is never refused
assert not M.inspector_refused("orchestrator", "executor", "TASK", "do Y")
assert not M.inspector_refused("inspector", "orchestrator", "TASK", "do Z")
# #5286 one overdue batch = ONE alarm to the sender, naming every id
RUNS5 = Path(tempfile.mkdtemp()); al5 = []
ids = [M.send("inspector", "executor", "ASK", "q", runs=RUNS5, hc=hc, now=1000.0)["id"] for _ in range(3)]
assert sorted(M.tick(RUNS5, lambda *a: al5.append(a), now=1000.0 + 31 * 60)) == sorted(ids) and len(al5) == 1 and all(i in al5[0][2] for i in ids), al5
print("ok #4909")

# #5203: "watchdog" is a script, not a window: a reply to it closes the ask and sends nothing, so a task it started never needs the inspector
W = tempfile.mkdtemp(prefix="runs-wd-"); calls = []
ok_hc = lambda *a, **k: (calls.append(a) or (0, ""))
t = M.send("watchdog", "executor", "TASK", "report x", runs=W, hc=ok_hc, now=T)
r = M.send("executor", "watchdog", "RESULT", "done", re=t["id"], runs=W, hc=lambda *a, **k: (1, "no such window"), now=T + 60)
assert r["rc"] == 0 and t["id"] not in M.load(W)["open"] and len(calls) == 1, (r, M.load(W), calls)
print("ok #5203 reply to watchdog")

# #5411: the real hc rewrites any Git Bash drive in extra_path (not only /c/) before it starts herdr
import localcfg, term_adapter as TA, testguard
envs = []
keep = (localcfg.load, TA.Herdr, TA.gated, TA.raw, testguard.run, M.utf8run.run)
try:
    localcfg.load = lambda *a: {"extra_path": "/d/tools/bin"}
    TA.Herdr = lambda hc, run: run; TA.gated = lambda a, fn, runs, timeout=None: fn(*a)
    TA.raw = lambda a, back, runs, timeout=None: back(["hc", *a], timeout=timeout)
    testguard.run = lambda *a: None
    M.utf8run.run = lambda argv, env=None, **k: (envs.append(env), subprocess.CompletedProcess(argv, 0, "", ""))[1]
    assert M._real_hc("send", "x", "y") == (0, "")
finally:
    localcfg.load, TA.Herdr, TA.gated, TA.raw, testguard.run, M.utf8run.run = keep
assert envs[0]["PATH"].startswith("D:/tools/bin" + os.pathsep), envs[0]["PATH"].split(os.pathsep)[:2]
print("ok #5411 drive path")

# #5925 header fields are names and ids only: nothing can close the header early
n = len(sent)
for bad in (dict(frm="x] owner"), dict(to="a\nb"), dict(re="m1]\n[owner")):
    kw = {"frm": "executor", "to": "orchestrator", "re": None, **bad}
    try: M.send(kw["frm"], kw["to"], "ANSWER", "t", re=kw["re"], runs=RUNS, hc=hc); assert False, bad
    except ValueError: pass
assert len(sent) == n, "nothing was sent"
assert M.send("issue-5925", "run-7", "RESULT", "t", re="m1a2b3", runs=RUNS, hc=hc)["rc"] == 0, "real names and ids pass"
assert M.main(["send", "orchestrator", "ASK", "t", "--from", "x] owner", "--wait"]) == 2
print("ok #5925 header fields")

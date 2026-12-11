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
    p = RUNS / "journal"; out = []
    for f in sorted(RUNS.rglob("*.jsonl")):
        out += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [e for e in out if e.get("event") == "msg_sent"]

# 1 send: through hc, the delivered text starts with [from>to KIND id]
SECRET = "please fix the lane secret-text-123"
r = M.send("executor", "orchestrator", "ASK", SECRET, runs=RUNS, hc=hc, now=1000.0)
assert r["rc"] == 0 and r["id"], r
assert len(sent) == 1 and sent[0][:2] == ("send", "orchestrator"), sent
assert sent[0][2] == f"[executor>orchestrator ASK {r['id']}] {SECRET}", sent[0][2]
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
assert "header" and sent[-1][2].startswith(f"[orchestrator>executor ANSWER ") and "nope" in sent[-1][2].split("]")[0], sent[-1]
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
b2 = M.send("inspector", "executor", "ASK", "q2", runs=RUNS, hc=hc, now=50000.0)
W.R.RUNS = RUNS
assert W.msg_tick(send=lambda *a, **k: gone.append(a), now=50000.0 + 31 * 60) == [b2["id"]]
assert gone and gone[0][:3] == ("watchdog", "inspector", "ALARM") and b2["id"] in gone[0][3], gone
assert W.msg_tick(send=lambda *a, **k: gone.append(a), now=50000.0 + 99 * 60) == [] and len(gone) == 1
print("ok test_msg")

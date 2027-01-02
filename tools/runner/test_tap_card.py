"""#6506: an owner script becomes a card of the one-tap approval service (`tapctl`), with a FAKE tapctl only: no test offers a real card. Run: python3 tools/runner/test_tap_card.py"""
import contextlib, io, json, os, subprocess, sys, tempfile, time
from pathlib import Path
t = Path(tempfile.mkdtemp(prefix="t6506-"))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = str(t / "runs"); os.environ["OREN_HOME"] = str(t / "bak")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import owner_run as R
import tap_card as T

# ---------- the fake service: it refuses what the real one refuses ----------
bin_ = t / "bin"; bin_.mkdir(); FAKE = bin_ / "tapctl"; SVC = t / "svc.json"
FAKE.write_text(f"""#!{sys.executable}
import json, sys, time
p = {str(SVC)!r}; s = json.load(open(p))
def save(): json.dump(s, open(p, "w"))
def no(why): print("NOT DONE: " + why, file=sys.stderr); sys.exit(1)
s.setdefault("calls", []).append(sys.argv[1:]); save()
if s.get("down"): raise ConnectionRefusedError("service down")
if sys.argv[1:] == ["list"]: print(json.dumps({{"off": s.get("off", False), "phones": 1, "cards": s["cards"], "installed": "x", "url": "https://private.invalid/"}})); sys.exit(0)
assert sys.argv[1] == "offer" and len(sys.argv) == 3
if s.get("slow"): time.sleep(5)      # no answer and no card
raw = open(sys.argv[2], "rb").read()
if len(raw) > 20000: no("too big")
d = json.loads(raw)
if s.get("kind_off"): no("factory commands are not switched on")
if d.get("kind") != "factory" or not str(d.get("script", "")).isdigit(): no("bad kind or script")
for k in ("title", "what", "risk", "undo", "review"):
    if not isinstance(d.get(k), str) or not d[k].strip() or len(d[k]) > (120 if k == "title" else 1500): no("bad field " + k)
if any(c["state"] in ("testing", "open", "running") for c in s["cards"]): no("one factory card is open")
seq = p + ".seq"      # ids are never used again, as in the real service
try: n = int(open(seq).read()) + 1
except OSError: n = 1
open(seq, "w").write(str(n))
s["sent"] = d; cid = "c%d" % n
s["cards"].insert(0, {{"id": cid, "kind": "factory", "title": d["title"], "state": "testing", "at": int(time.time()), "result": "", "steps": []}}); save()
if s.get("hang"): time.sleep(5)      # the card is made, the answer does not come
print("card " + cid + " testing https://private.invalid/card/secret-link")
""", encoding="utf-8")
FAKE.chmod(0o755); os.environ["PATH"] = str(bin_) + os.pathsep + os.environ["PATH"]

def svc(**k): SVC.write_text(json.dumps(dict({"cards": []}, **k)), encoding="utf-8")
def now(): return json.loads(SVC.read_text(encoding="utf-8"))
def offers(): return [c for c in now().get("calls", []) if c[0] == "offer"]
def state(sid, s):
    d = now(); d["cards"][0]["state"] = s; SVC.write_text(json.dumps(d), encoding="utf-8")

sd = t / "scripts"; sd.mkdir()
E = lambda i, **k: dict({"id": i, "file": f"{i}_x.py", "status": "pending", "kind": "owner-only", "reason": "settings", "added": "2026-12-06T00:00:00Z"}, **k)
reg = sd / "registry.json"
reg.write_text(json.dumps({"scripts": [E(str(i)) for i in range(1, 20)] + [E("20", kind="agent"), E("21", pc_only=True)]}), encoding="utf-8")
CFG = {"this_machine": "server", "owner_python": "python3"}
CARD = t / "card.json"
TEXT = {"title": "כותרת", "what": "מה זה עושה", "risk": "הסיכון", "undo": "איך מבטלים", "review": "מי בדק"}
CARD.write_text(json.dumps(TEXT, ensure_ascii=False), encoding="utf-8")

def cmd(sid, card=CARD, inspector=True, tapctl=str(FAKE), **k):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = R.give(sid, registry=reg, backup_root=t / "bak", cfg=CFG, clip=lambda x: True, card=card, inspector=lambda: inspector, tapctl=tapctl, **k)
    return rc, out.getvalue()
def command(out, sid): return f"owner_run.py --only {sid}" in out

alarms, closed, logs = [], [], []
def tick(later=0): T.tick(lambda *a, **k: alarms.append(a), t / "bak", tapctl=str(FAKE), close=closed.append, now=time.time() + later, log=logs.append)
def rec(sid): return T.read(t / "bak")[sid]

# 1. one card, no command, no private link; the service gets the kind, the number and the five texts
svc(); rc, out = cmd("1")
assert rc == 0 and not command(out, "1") and "c1" in out and "private.invalid" not in out, out
assert now()["sent"] == dict(TEXT, kind="factory", script="1"), now()["sent"]
# asked again while the card waits: no second card, and no command that would run it twice
rc, out = cmd("1"); assert rc == 0 and not command(out, "1") and len(offers()) == 1, out
tick(); assert not alarms and not closed
# 2. done closes the to-do item, once
state("1", "done"); tick(); assert closed == ["1"] and not alarms and "1" in R.read_state(t / "bak"), (closed, alarms)
tick(); assert closed == ["1"]
rc, out = cmd("1"); assert rc == 1 and "nothing for the owner" in out, out

# failed (or unsure) and refused: ONE alarm each; never offered again by itself: the one command
for sid, bad in (("2", "failed"), ("3", "refused")):
    svc(); cmd(sid); state(sid, bad); n = len(alarms); tick(); tick()
    assert len(alarms) == n + 1 and alarms[-1][0] == "OWNER-TAP-FAILED" and sid in alarms[-1][2] and bad in alarms[-1][2] and "private.invalid" not in alarms[-1][2], alarms
    rc, out = cmd(sid); assert command(out, sid) and len(offers()) == 1, out
# declined or not answered: nothing ran, no alarm, not offered again
for sid, st in (("4", "no"), ("5", "old")):
    svc(); cmd(sid); state(sid, st); n = len(alarms); tick()
    assert len(alarms) == n and sid not in R.read_state(t / "bak"); rc, out = cmd(sid); assert command(out, sid) and len(offers()) == 1, out
# a card that is no longer listed is unknown, not done; a list that cannot be read changes nothing
svc(); cmd("6"); d = now(); d["down"] = True; SVC.write_text(json.dumps(d), encoding="utf-8"); n = len(alarms); tick(); assert len(alarms) == n and "6" in logs[-1], logs
# ...and neither does a short service fault: the record is checked first, with or without a card file
for card in (CARD, None):
    rc, out = cmd("6", card=card); assert rc == 0 and not command(out, "6") and "already offered" in out, out
# the list stays unreadable: ONE alarm, the card stays open
tick(later=T.UNREAD_S + 1); tick(later=T.UNREAD_S + 2)
assert len(alarms) == n + 1 and "may have run" in alarms[-1][2] and not rec("6")["closed"], alarms
svc(); tick(); assert len(alarms) == n + 2 and "unknown" in alarms[-1][2] and "may have run" in alarms[-1][2] and "6" not in R.read_state(t / "bak") and "6" not in closed
# a state outside the known ones is alarmed too
svc(); cmd("12"); state("12", "undone"); n = len(alarms); tick(); assert len(alarms) == n + 1 and "undone" in alarms[-1][2], alarms
# a plain --cmd gives no command next to a live card
svc(); cmd("13"); rc, out = cmd("13", card=None); assert not command(out, "13") and "already offered" in out, out
state("13", "no"); tick()

# 3. service off, factory kind off, service down, tapctl missing: the one command as today (and a later try may offer)
for k in ({"off": True}, {"kind_off": True}, {"down": True}):
    svc(**k); rc, out = cmd("7"); assert rc == 0 and command(out, "7") and not now()["cards"], (k, out)
rc, out = cmd("7", tapctl=str(t / "no-such-tapctl")); assert rc == 0 and command(out, "7"), out
# a refusal of the service (here: a title over its limit) gives the command too
long = t / "long.json"; long.write_text(json.dumps(dict(TEXT, title="א" * 121), ensure_ascii=False), encoding="utf-8")
svc(); rc, out = cmd("7", card=long); assert command(out, "7") and "bad field title" in out, out
svc(); rc, out = cmd("7"); assert not command(out, "7") and len(now()["cards"]) == 1, out
state("7", "done"); tick()
# a card file that cannot be read: said, nothing offered
svc(); rc, out = cmd("8", card=t / "missing.json"); assert rc == 1 and not offers() and not command(out, "8"), out

# 4. only the inspector offers (#5286); without a card file, today's flow; agent and PC-only scripts are never offered
svc(); rc, out = cmd("8", inspector=False); assert command(out, "8") and not now().get("calls"), out
rc, out = cmd("8", card=None); assert command(out, "8") and not now().get("calls"), out
rc, out = cmd("20"); assert rc == 1 and "not the owner's" in out and not now().get("calls"), out
rc, out = cmd("21"); assert "runs on the PC" in out and not now().get("calls"), out

# 5. an offer that does not answer in time and lists no card: a card may exist, so no command; waited for, then unsure -> alarm
svc(slow=True); T.OFFER_S = 1; rc, out = cmd("9"); assert not command(out, "9") and rc == 0, out
n = len(alarms); svc(); tick(); assert len(alarms) == n and not rec("9")["closed"], alarms
tick(later=T.OFFER_S + T.LATE_S + 1); assert len(alarms) == n + 1 and "9" in alarms[-1][2] and "may have run" in alarms[-1][2], alarms
# a timed-out offer whose card stays listed: matched by kind, title and time, then done closes the to-do item
svc(hang=True); rc, out = cmd("14"); assert not command(out, "14") and rec("14")["card"] == "", out
d = now(); d["cards"] += [dict(d["cards"][0], id="older", at=1), dict(d["cards"][0], id="other-kind", kind="x"), dict(d["cards"][0], id="other-title", title="אחר")]
SVC.write_text(json.dumps(d), encoding="utf-8")
n = len(alarms); tick(later=T.OFFER_S + T.LATE_S + 1); assert len(alarms) == n and rec("14")["card"] == now()["cards"][0]["id"] and not rec("14")["closed"], (alarms, rec("14"))
rc, out = cmd("14", card=None); assert not command(out, "14"), out
state("14", "done"); tick(); assert closed[-1] == "14" and "14" in R.read_state(t / "bak") and len(alarms) == n
T.OFFER_S = 600

# a caller killed during the offer: the record is there already, the card is read back
svc(hang=True)
child = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(HERE)!r}); import tap_card as T; T.offer('15', {str(CARD)!r}, {str(t / 'bak')!r}, tapctl={str(FAKE)!r})"])
for _ in range(200):
    try:
        if now()["cards"]: break
    except ValueError: pass      # the fake is writing
    time.sleep(0.1)
child.kill(); child.wait()
assert now()["cards"] and not rec("15")["closed"], "no record of a killed offer"
rc, out = cmd("15", card=None); assert not command(out, "15") and "already offered" in out, out
n = len(alarms); tick(); assert rec("15")["card"] == now()["cards"][0]["id"] and len(alarms) == n
state("15", "done"); tick(); assert closed[-1] == "15" and "15" in R.read_state(t / "bak") and len(alarms) == n

# two processes writing records at once lose nothing
kids = [subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(HERE)!r}); import tap_card as T\nfor i in range(30):\n    with T._records({str(t / 'lk')!r}) as d: d['{k}-%d' % i] = {{'closed': True}}"]) for k in "ab"]
assert [k.wait() for k in kids] == [0, 0] and len(T.read(t / "lk")) == 60, len(T.read(t / "lk"))

# the inspector check is the chat answers' one (qwin): an inspector on Codex does not offer
import qwin
was = qwin._on_codex, qwin.is_inspector, qwin.live_terminals
qwin.is_inspector, qwin.live_terminals = lambda *a: True, lambda: []
qwin._on_codex = lambda: True; assert not T.inspector_now()
qwin._on_codex = lambda: False; assert T.inspector_now()
qwin._on_codex, qwin.is_inspector, qwin.live_terminals = was

# 6. the real path: the watchdog's owner_run_tick reads the card back
svc(); cmd("10"); state("10", "done")
import watchdog as W
W._orun["last"] = 0.0; W.alarm = lambda *a, **k: alarms.append(a); W.owner_run_tick()
assert "10" in R.read_state(t / "bak"), "the watchdog tick did not read the card back"
print("ok one-tap card for owner scripts (#6506)")

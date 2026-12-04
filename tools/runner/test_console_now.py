"""#880 console 'עכשיו' / 'משימות' / 'שליטה': the watchdog pushes ONE small json (<= 10 KB) built from dashboard.model, and pulls the owner's commands
(queued in D1 by the answer key): mode fast|normal|save, stop, continue, undo. A pulled command runs ONCE (freeze is started once, even when the
acknowledgement fails). Fake console API, fake freeze/hc. Run: python3 tools/runner/test_console_now.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json
import console_now as CN, dashboard as D, runner as R

NOW = 1_800_000_000
CONF = {"url": "https://x.test", "push_key": "pk", "read_key": "rk"}

def issue(n, labels, title=None, body=""):
    return {"number": n, "title": title or f"משימה {n} " + "x" * 90, "state": "OPEN", "labels": labels, "body": body,
            "createdAt": "2026-12-01T10:00:00Z", "closedAt": None}

def model(n_each=60):
    iss = []
    k = 1
    for labels in (["in-progress", "P1"], ["blocked", "P2"], ["ready-for-agent", "P2"], ["ready-for-human"], ["ready-for-agent", "P3"]):
        for _ in range(n_each): iss.append(issue(k, labels)); k += 1
    return D.model(iss, [], [{"ts": NOW - 100, "event": "deploy", "ok": True, "issue": 0}], NOW)

# ---- the payload: the shape, and ALWAYS inside 10 KB (even with hundreds of issues and long titles)
m = model(60)
body = CN.payload("o/x", m, "local 1/3 · cloud 0/2 · rule: ok", frozen=False, mode="fast until 21:00")
s = body["state"]
size = len(json.dumps(s, ensure_ascii=False).encode("utf-8"))
assert size <= CN.MAX_BYTES, size
assert body["project"] == "now" and body["repo"] == "o/x"
assert s["governor"].startswith("local 1/3") and s["mode"].startswith("fast") and s["frozen"] is False
assert s["deploy"] == {"at": NOW - 100, "ok": True}
assert s["running"] and all(set(r) >= {"n", "t", "step"} for r in s["running"])
assert s["blocked"] and s["tasks"] and len(s["tasks"]) <= CN.MAX_TASKS
assert {t["s"] for t in s["tasks"]} <= {"needs_you", "ready", "waiting"}      # running + blocked have their own lists
assert s["counts"]["running"] == 60 and s["counts"]["blocked"] == 60
big = CN.payload("o/x", model(400), "g" * 1000, frozen=True, mode="m" * 500)
assert len(json.dumps(big["state"], ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES, "cut to fit"
assert big["state"]["frozen"] is True and len(big["state"]["governor"]) <= 300 and len(big["state"]["mode"]) <= 60
# #1982 the factory-dot sync is ONE neutral line in the pushed state (cut to 160, '' when there is none)
dl = CN.payload("o/x", m, "g", frozen=False, mode="", dot_sync="Dot sync: last sync 3 min ago, acked")["state"]["dot_sync"]
assert dl == "Dot sync: last sync 3 min ago, acked", "dot sync line pushed"
assert len(CN.payload("o/x", m, "g", False, "", dot_sync="x" * 500)["state"]["dot_sync"]) <= 160 and CN.payload("o/x", m, "g", False, "")["state"]["dot_sync"] == "", "cut, and empty by default"
empty = CN.payload("o/x", D.model([], [], [], NOW), "", False, "")
assert empty["state"]["running"] == [] and empty["state"]["deploy"] is None

# ---- push: when something changed, and at least every 10 min
class API:
    def __init__(s): s.calls, s.cmds, s.fail = [], [], set()
    def http(s, method, url, key, body=None):
        p = url.split("/api/console/")[1]; s.calls.append((method, p, key, body))
        if p in s.fail: return 0, {}
        if p == "state": return 200, {"ok": True}
        if p.startswith("cmds"):                                 # like the real worker: plain = the last 20 of ANY status; ?queued=1 = queued only
            rows = [dict(c) for c in s.cmds if c["status"] == "queued"][:20] if p == "cmds?queued=1" else [dict(c) for c in s.cmds][-20:]
            return 200, {"cmds": rows}
        if p == "cmd-done":
            for c in s.cmds:
                if c["id"] == body["id"] and c["status"] == "queued": c["status"] = "failed" if body.get("ok") is False else "done"; c["result"] = body.get("result")
            return 200, {"ok": True}
        raise AssertionError(p)
    def n(s, p): return len([c for c in s.calls if c[1] == p])

class Ctl:
    """fake local side: freeze flag, override file, hc; every action counted."""
    def __init__(s): s.frozen, s.freeze_started, s.unfrozen, s.sent, s.override, s.down = False, 0, 0, [], None, False
    def spawn_freeze(s): s.freeze_started += 1; s.frozen = True
    def unfreeze(s): s.unfrozen += 1; s.frozen = False
    def hc(s, *a, **k):
        if s.down: return 1, "unreachable"
        s.sent.append(a); return 0, "ok"

api, ctl = API(), Ctl()
mod = lambda: m
def tick(now, **kw):
    return CN.tick(now=now, c=CONF, http=api.http, model_fn=mod, gov_fn=lambda: "gov", repo="o/x", ctl=ctl, **kw)
for f in ("console_now.json",):
    p = os.path.join(TMP, f)
    if os.path.exists(p): os.remove(p)
assert tick(NOW) is False
assert api.n("state") == 1 and api.calls[0][2] == "pk" and api.calls[0][0] == "POST"
assert tick(NOW + 60) is False and api.n("state") == 1, "unchanged and < 10 min: no second push"
ctl.frozen = True
assert tick(NOW + 120) is False and api.n("state") == 2, "frozen flag changed: pushed at once"
assert tick(NOW + 120 + 601) is False and api.n("state") == 3, "10 min passed: pushed again"
api.fail.add("state")
assert tick(NOW + 5000) is True, "a failed push is reported to the caller (backoff) and retried"
api.fail.discard("state")

# ---- commands: pulled each tick, run once
def queue(i, cmd, arg=None, at=None, **kw): api.cmds.append({"id": i, "cmd": cmd, "arg": arg, "status": "queued", "created_at": (at or NOW + 6000) * 1000, **kw})
ctl.frozen = False
queue(1, "freeze")
assert tick(NOW + 6000) is False
assert ctl.freeze_started == 1 and api.n("cmd-done") == 1 and api.cmds[0]["status"] == "done"
queue(2, "freeze"); api.cmds[1]["id"] = 1                      # the same id again (an ack that was lost)
api.cmds[0]["status"] = "queued"
api.fail.add("cmd-done")
assert tick(NOW + 6100) is True
assert ctl.freeze_started == 1, "a command that was already run is never run twice, even when its ack failed"
api.fail.discard("cmd-done")
queue(3, "unfreeze"); tick(NOW + 6200); assert ctl.unfrozen == 1
queue(4, "mode", "fast"); tick(NOW + 6300)
ov = json.load(open(os.path.join(TMP, "override.json")))
assert ov["mode"] == "fast" and ov["until"] > NOW, ov
queue(5, "mode", "banana"); tick(NOW + 6400)
assert json.load(open(os.path.join(TMP, "override.json")))["mode"] == "fast", "a bad mode changes nothing"
assert api.cmds[-1]["status"] == "failed", "and is still acknowledged (never retried forever), as not done"
queue(6, "undo", confirm=False); tick(NOW + 6500)
assert ctl.sent == [], "undo without the double confirm never reaches a session"
queue(7, "undo", confirm=True); tick(NOW + 6600)
assert len(ctl.sent) == 1 and ctl.sent[0][0] == "send" and ctl.sent[0][1] == "orchestrator" and "/undo" in ctl.sent[0][2]
queue(8, "release"); tick(NOW + 6700)
assert len(ctl.sent) == 1 and ctl.freeze_started == 1, "there is no release command: an unknown command does nothing"
assert all(c["status"] in ("done", "failed") for c in api.cmds) and api.cmds[-1]["status"] == "failed"

# ---- the 7th command (and later) runs too: the read list also holds done rows (review RED 1)
unf = ctl.unfrozen
for i in range(9, 16): queue(i, "unfreeze", at=NOW + 7000)
tick(NOW + 7000); tick(NOW + 7060)
assert ctl.unfrozen == unf + 7 and all(c["status"] == "done" for c in api.cmds[-7:]), (ctl.unfrozen, [c["status"] for c in api.cmds[-7:]])
queue(16, "freeze", at=NOW + 7100); tick(NOW + 7100)
assert ctl.freeze_started == 2 and api.cmds[-1]["status"] == "done", "a new tap after many done ones is still pulled"

# ---- a failed undo (orchestrator unreachable) is NOT shown as done: it stays queued, sent on a later tick (review RED 2)
ctl.down = True; queue(17, "undo", at=NOW + 7200, confirm=True)
assert tick(NOW + 7200) is True, "reported as failed to the caller"
assert api.cmds[-1]["status"] == "queued" and ctl.sent[1:] == [], "not acknowledged, not marked as run"
ctl.down = False; tick(NOW + 7260)
assert len(ctl.sent) == 2 and "/undo" in ctl.sent[1][2] and api.cmds[-1]["status"] == "done", "sent on the next tick"
ctl.down = True; queue(18, "undo", at=NOW + 7300, confirm=True); tick(NOW + 7300)
ctl.down = False; tick(NOW + 7300 + CN.MAX_AGE_S + 60)
assert len(ctl.sent) == 2 and api.cmds[-1]["status"] == "failed" and api.cmds[-1]["result"].startswith("too old"), "an old undo never runs: 'לא בוצעה'"
queue(19, "freeze", at=NOW); tick(NOW + 8000)
assert ctl.freeze_started == 2 and api.cmds[-1]["status"] == "failed", "a command queued while the PC was off long ago does nothing"

# ---- no console.json: nothing happens, never raises
assert CN.tick(now=NOW, c=None, http=api.http, ctl=ctl) is False
print("ok: console_now")

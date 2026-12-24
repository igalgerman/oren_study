#!/usr/bin/env python3
"""#5510: the PC herdr is the window on the server. Fake hc, fake link: no real herdr, no real server.
Run: python3 tools/move/test_window.py"""
import json, os, sys, tempfile
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="window-"))
os.environ.update(OREN_TEST="1", RUNNER_RUNS=str(T / "runs"), OREN_HOME=str(T / "home"))
os.environ.pop("OREN_ROLE", None)
HERE = Path(__file__).resolve().parent
for d in (HERE, HERE.parent / "runner"): sys.path.insert(0, str(d))
import freeze as F, link, msg as M, recover, term_adapter as TA, window as W

CFG = {"this_machine": "pc", "machines": {"pc": {"sessions": []}, "server": {"switch": ["x"], "open": ["y"], "herdr": "factory"}}}

class Hc:
    def __init__(self, listed="", rc=0): self.calls, self.listed, self.rc = [], listed, rc
    def __call__(self, *a):
        self.calls.append(a)
        if a[:2] == ("machine", "list"): return 0, self.listed
        return self.rc, ""

# ---- 1. register: add once; the dry run says what is missing and changes nothing
hc, said = Hc(), []
assert W.register(CFG, hc, said.append, check=True) == ["server: not in the herdr app yet: hc machine add factory --label server"] and hc.calls == [("machine", "list")]
hc = Hc(); assert W.register(CFG, hc, said.append) == [] and hc.calls[-1] == ("machine", "add", "factory", "--label", "server")
hc = Hc(listed="server  factory  connected"); assert W.register(CFG, hc, said.append) == [] and hc.calls == [("machine", "list")]
for text in ("No server added yet.", "server-2  other  connected", "NAME  HOST\nold  server.lan  connected"):      # the name in a sentence or inside a longer word is not a row
    hc = Hc(listed=text); assert W.register(CFG, hc, said.append) == [] and hc.calls[-1][:2] == ("machine", "add"), text
    assert W.register(CFG, Hc(listed=text), said.append, check=True), text
for text in ("server\tfactory", "\u2502 server \u2502 factory \u2502", "NAME    HOST\nserver  factory"):
    assert W.listed("server", text), text
assert "failed" in W.register(CFG, Hc(rc=1), said.append)[0]
bare = {"this_machine": "pc", "machines": {"pc": {}, "server": {"switch": ["x"]}}}
assert len(W.missing(bare)) == 2 and "herdr" in W.missing(bare)[0] and "open" in W.missing(bare)[1]
assert W.register({"this_machine": "pc", "machines": {"pc": {}}}, Hc(), said.append) == []

# ---- 2. msg.py after the move: a role lives where the factory is; PC session -> server role and the reply
runs, srv = T / "pc-runs", T / "srv-runs"; runs.mkdir(); srv.mkdir()
assert link.where("inbox", "owner-task-1", None, {}, CFG, runs) == ""
F.set_moved(runs, "server")
assert link.where("inbox", "owner-task-1", None, {}, CFG, runs) == "server" and link.where("owner-task-1", "inbox", None, {}, CFG, runs) == ""
SCFG = {"this_machine": "server", "machines": {"pc": {}, "server": {}}}
assert link.where("inbox", "orchestrator", None, {}, SCFG, srv) == "", "role to role on the server stays on the server"
typed = []
def hc_at(where): return lambda *a, **k: (typed.append((where, a[1], a[2])), (0, ""))[1]
r = M.send("owner-task-1", "inbox", "ASK", "hello", runs=runs, hc=hc_at("pc"), cfg=CFG)
assert r["waiting"] == "server" and not typed
def call(argv, request): return link.serve(json.loads(json.dumps(request)), srv, SCFG)
def pc_tick(): link.tick(runs, CFG, call=call, deliver=W.deliver(runs, hc=hc_at("pc")))
link._down.clear(); pc_tick()
link._deliver(srv, 2_000_000_000)
import jobq as Q
for _, j in Q.jobs(srv): assert Q.post(j, srv, hc=hc_at("server"))[0]
assert typed[-1][:2] == ("server", "inbox") and "hello" in typed[-1][2]
back = M.send("inbox", "owner-task-1", "ANSWER", "hi back", re=r["id"], runs=srv, hc=hc_at("server"), cfg=SCFG)
assert back["waiting"] == "pc"
pc_tick()      # the PC collects: the server never has to reach the PC
assert typed[-1][:2] == ("pc", "owner-task-1") and "hi back" in typed[-1][2] and r["id"] not in M.load(runs)["open"]
n = len(typed); pc_tick(); assert len(typed) == n, "typed once"

# ---- 3. sounds of server sessions play on the PC: only on a change, never at the first look
def rows(**st): return [{"name": n, "state": "live", "status": s} for n, s in st.items()]
ev, seen = W.changes(None, rows(inbox="blocked", executor="working"))
assert ev == []
ev, seen = W.changes(seen, rows(inbox="blocked", executor="done"))
assert ev == [("executor", "done")]
ev, seen = W.changes(seen, rows(inbox="working", executor="done")); assert ev == []
ev, seen = W.changes(seen, rows(inbox="blocked", executor="done")); assert ev == [("inbox", "request")]
view = runs / "away_view"; view.mkdir()
def look(**st): (view / "windows.json").write_text(json.dumps({"terminals": rows(**st)}))
hc = Hc(); look(inbox="working"); W.relay(runs, hc, "server"); look(inbox="blocked"); W.relay(runs, hc, "server")
assert hc.calls == [("notification", "show", "server: inbox", "--sound", "request")]

# ---- 4. which sessions show: default only the inspector
assert recover.shown("inspector", {}) and not recover.shown("orchestrator", {}) and not recover.shown("run-5", {})
assert recover.shown("run-5", {"show_sessions": ["run-*"]})
import localcfg
assert localcfg.load(HERE.parent / "runner")["show_sessions"] == ["inspector"]

# ---- 5. a server with no herdr window app: recover sees the terminal tool up without spaces, and says nothing about spaces
assert recover.herdr_ready(lambda: 0, lambda: {}, desktop=False) and not recover.herdr_ready(lambda: 1, lambda: {}, desktop=False)
assert not recover.herdr_ready(lambda: 0, lambda: {}, desktop=True)
lines, started = [], []
d = dict(spaces=lambda: {}, control_space="ctl", worker_space="wrk", terminals=lambda: [], start=lambda n, s: started.append((n, s)) or 0, no_spaces=True)
recover.start_watchdog(d, recover.start_tabs(d, lines), lines)      # after a server restart: every role and the watchdog start by themselves
assert [n for n, _ in started] == [*recover.CONTROL, "watchdog"] and not any("space" in l for l in lines), lines

# ---- 6. the PC herdr lists an added machine's terminals: the factory here leaves them out
class Back:
    def call(self, args, timeout=0):
        rows = [("inbox", None), ("inspector", "server"), ("x", "local"), ("mine", "pc"), ("other", "unknown"), ("by-host", "factory")]
        return 0, json.dumps({"terminals": [{"name": n, "state": "live", **({"machine": m} if m else {})} for n, m in rows]})
link.load_cfg = lambda: CFG
rc, out = TA.raw(("ls", "--all", "--json"), Back(), T / "runs")
assert [t["name"] for t in TA.parse_json(out)["terminals"]] == ["inbox", "x", "mine", "other"]      # only rows that name another machine of the settings go
print("test_window: all ok")

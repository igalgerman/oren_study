#!/usr/bin/env python3
"""#5510: the PC herdr is the window on the server. Fake hc, fake link: no real herdr, no real server.
Run: python3 tools/move/test_window.py"""
import io, json, os, sys, tempfile
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="window-"))
os.environ.update(OREN_TEST="1", RUNNER_RUNS=str(T / "runs"), OREN_HOME=str(T / "home"))
os.environ.pop("OREN_ROLE", None)
HERE = Path(__file__).resolve().parent
for d in (HERE, HERE.parent / "runner"): sys.path.insert(0, str(d))
import freeze as F, link, msg as M, recover, term_adapter as TA, window as W

CFG = {"this_machine": "pc", "machines": {"pc": {"sessions": []}, "server": {"switch": ["x"], "open": ["y"], "herdr": "factory"}}}

def ls(*names):      # `hc machine ls` as herdr 0.1.23 prints it when captured (schema/hc.openrpc.json: MachineListResult of MachineView)
    return json.dumps({"machines": [{"name": n, "target": "factory", "id": "m1", "host": "box", "version": "0.1.23", "state": "connected"} for n in names]})

class Hc:
    """herdr 0.1.23: only these commands and flags; anything else is rejected, as the real one does."""
    def __init__(self, listed=None, rc=0): self.calls, self.listed, self.rc = [], ls() if listed is None else listed, rc
    def __call__(self, *a):
        self.calls.append(a)
        if a == ("machine", "ls"): return 0, self.listed
        if len(a) == 5 and a[:2] == ("machine", "add") and a[3] == "--name": return self.rc, ""
        return 2, f"error: unrecognized subcommand or argument: {' '.join(a)}"

# ---- 1. register: add once; the dry run says what is missing and changes nothing
hc, said = Hc(), []
assert W.register(CFG, hc, said.append, check=True) == ([], ["server: not in the herdr app yet: hc machine add factory --name server"]) and hc.calls == [("machine", "ls")]
hc = Hc(); assert W.register(CFG, hc, said.append) == ([], []) and hc.calls[-1] == ("machine", "add", "factory", "--name", "server")
for text in (ls("server"), json.dumps(json.loads(ls("other", "server")), indent=2), "warning: old core\n" + ls("server")):
    hc = Hc(listed=text); assert W.register(CFG, hc, said.append) == ([], []) and hc.calls == [("machine", "ls")], text
for text in (ls(), ls("server-2"), ls("factory")):      # another name, or only the ssh host: not this server
    hc = Hc(listed=text); assert W.register(CFG, hc, said.append) == ([], []) and hc.calls[-1][:2] == ("machine", "add"), text
for text in ("", "No server added yet.", '{"terminals": []}', '{"machines": [{"id": 1}]}', '{"machines": ["server"]}'):      # not the list: say so, never add blindly
    hc = Hc(listed=text); bad, todo = W.register(CFG, hc, said.append, check=text != "")
    assert not todo and len(bad) == 1 and "hc machine ls" in bad[0] and hc.calls == [("machine", "ls")], text
assert "failed" in W.register(CFG, lambda *a: (1, "down"), said.append)[0][0]
assert "failed" in W.register(CFG, Hc(rc=1), said.append)[0][0]
bare = {"this_machine": "pc", "machines": {"pc": {}, "server": {"switch": ["x"]}}}
assert len(W.missing(bare)) == 2 and "herdr" in W.missing(bare)[0] and "open" in W.missing(bare)[1]
assert W.register({"this_machine": "pc", "machines": {"pc": {}}}, Hc(), said.append) == ([], [])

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

# ---- 3. #5303: a server session that is blocked or done sounds here, with the sounds of tools/herdr/sounds; never through hc (0.1.23 has no command for it)
import sounds
view = runs / "away_view"; view.mkdir()
def rows(**st): return [{"name": n.replace("_", "-"), "state": "live", "status": s} for n, s in st.items()]
def look(shown=("inspector", "inbox"), **st):
    """One round of the away loop after the server's data came in -> the sounds played."""
    (view / "windows.json").write_text(json.dumps({"terminals": rows(**st)}))
    (view / "show_sessions.json").write_text(json.dumps(list(shown)))
    played.clear(); W.while_away(runs, CFG); return list(played)
played, hc = [], Hc()
old = W._hc, link.tick, sounds.play; W._hc, link.tick, sounds.play = hc, lambda *a, **k: [], lambda which, **k: played.append(which)
W._seen.clear()
assert look(inspector="blocked", inbox="working") == [], "the first look only learns"
assert look(inspector="blocked", inbox="done") == ["done"]
assert look(inspector="blocked", inbox="done") == [], "once per change"
assert look(inspector="working", inbox="working") == []
assert look(inspector="blocked", inbox="working") == ["blocked"]
assert look(inspector="working", inbox="working") == [] and look(inspector="idle", inbox="working") == ["done"], "ended while its window was open"
assert look(inspector="working", inbox="working") == [] and look(inspector="blocked", inbox="done") == ["blocked"], "two at once: one sound, the one that needs him"
assert look(inspector="blocked", inbox="done", issue_7="working") == [] and look(inspector="blocked", inbox="done", issue_7="done") == [], "a background session is silent"
assert look(("issue-*",), inspector="working", issue_7="working") == [] and look(("issue-*",), inspector="blocked", issue_7="done") == ["done"], "the server's own show_sessions decides"
(view / "windows.json").write_text("{torn"); played.clear(); W.while_away(runs, CFG); assert played == []
(view / "windows.json").write_text(json.dumps({"terminals": [None, {"state": "live"}]})); W.while_away(runs, CFG); assert played == []
def broken(which, **k): raise OSError("no sound device")
look(inspector="working"); sounds.play = broken; look(inspector="blocked")      # the loop goes on: messages and the board still come
sounds.play = lambda which, **k: played.append(which); look(inspector="working")
F.clear_moved(runs); assert not F.moved(runs) and look(inspector="blocked") == [], "the factory is here: herdr plays its own sounds"
F.set_moved(runs, "server")
W._hc, link.tick, sounds.play = old
assert hc.calls == []

# the player: Windows' own (no window, no program started); a machine without it plays nothing and says so once
sent, said = [], []
assert sounds.play("blocked", mci=lambda c: sent.append(c) or 0, log=said.append) is True and said == []
assert sent[0].startswith('open "') and "blocked.mp3" in sent[0] and [c.split()[0] for c in sent] == ["open", "play", "close"] and sent[1].endswith(" wait")
sent.clear(); assert sounds.play("done", mci=lambda c: sent.append(c) or 263, log=said.append) is False and len(sent) == 1 and "263" in said[0]
if os.name != "nt":
    said.clear(); sounds._said_none = False
    assert sounds.play("done", log=said.append) is False and sounds.play("done", log=said.append) is False and len(said) == 1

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
# ---- 7. #5660: a server without the herdr app has no spaces: a shown session gets one fixed herdr.space label, so the PC and phone list it; the rest get none
import handoff, runner as R
import placement; placement.read_record = lambda *a: json.dumps({"groups": {}})      # #5323: not split; no GitHub here
ran, live = [], []
def fake_hc(*a, **k):
    if a[0] == "run": ran.append(a)
    if a[0] == "ls": return 0, json.dumps({"terminals": live})
    return 0, ""
mc = T / "main"; mc.mkdir()
spaces_out = [""]                                   # what the herdr app prints: nothing, there is no app
R.hc, R.run = fake_hc, lambda argv, **k: (0, spaces_out[0])
app = T / "herdr-app"                            # not there yet: a server without the herdr app
R.CFG.update(herdr_app=str(app), main_checkout=str(mc), inspector_handoff=str(T / "INSPECTOR_HANDOFF.md"), show_sessions=["inspector", "intake-*"])
def label(run):
    got = [x for x in run if x.startswith("herdr.space=")]
    return got[0] if got else ""
def labels_of(*roles):
    ran.clear()
    for role in roles: assert recover.start_control(R, role, "") == 0      # "" as recover's own start passes it when there is no space
    return {r[r.index("--name") + 1]: label(r) for r in ran}
def named(name): R._SPACE = None; return R.space_args(name)

assert recover.space_label("c1") == ["--label", "herdr.space=c1"] and recover.space_label("") == []      # #5672
assert labels_of("inspector", "orchestrator", "watchdog") == {"inspector": "herdr.space=factory", "orchestrator": "", "watchdog": ""}
assert named("intake-7") == ["--label", "herdr.space=factory"] and named("run-7") == [] and named("") == []

# the restart by handoff (the context is full) goes through the same start: the label is not lost
live.append({"name": "inspector", "state": "live", "status": "idle", "address": "s/1"})
note = handoff.live_path("inspector", R.RUNS); note.parent.mkdir(parents=True, exist_ok=True); note.write_text("handoff")
R.CFG["handoff_skip_save_roles"] = ["inspector"]; ran.clear()
recover.refresh_role(R, "inspector", skip_save=True)
assert [label(r) for r in ran] == ["herdr.space=factory"], ran

# a machine with the herdr app keeps its behaviour, with or without a display: the real space, or no label at all, never the fixed id
app.write_text("")
assert labels_of("inspector") == {"inspector": ""} and named("intake-7") == []
spaces_out[0] = json.dumps({"spaces": [{"name": R.CFG["control_space"], "id": "c1"}, {"name": R.CFG["herdr_space"], "id": "w1"}]})
for installed in (True, False):      # where the herdr app has spaces, they win
    if not installed: app.unlink()
    ran.clear(); assert recover.start_control(R, "inspector") == 0 and label(ran[0]) == "herdr.space=c1"
    assert named("intake-7") == ["--label", "herdr.space=w1"]
# #5660: the server doc says where a background session is opened; the first-day item for the tab label is gone (proven live)
doc = (Path(__file__).resolve().parents[2] / "docs" / "agents" / "two-machines.md").read_text(encoding="utf-8")
first_day = doc.split("## First day", 1)[1].split("\n## ", 1)[0]
assert "hc attach <name>" in doc and "does not work yet on a server" not in doc and "Which sessions show" not in first_day
# #5672: the top of the doc does not deny what was seen on the real server
top = doc.split("\n## ", 1)[0]
assert "there is none yet" not in top and "Nothing here was tried" not in top and "seen on the real server" in top and "seen on the real server, herdr" in doc and "fakes" in top, top
# #5303: the stages, each with its test and its way back, and the phone app
stages = [[c.strip() for c in l.strip("|\n ").split("|")] for l in doc.split("\n## Move in stages", 1)[1].split("\n## ", 1)[0].splitlines() if l.startswith("| ")][1:]
assert [r[0] for r in stages] == ["0", "1", "2", "3"] and all(len(r) == 5 and all(r) for r in stages), stages
assert "move-to" in stages[1][2] + stages[1][4] and "switch.py back" in stages[3][4] and "PC off" in stages[3][3]
assert "dev.herdr.app" in doc.split("\n## The phone", 1)[1].split("\n## ", 1)[0] and "no blocked or done sounds" not in doc
print("test_window: all ok")

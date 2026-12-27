#!/usr/bin/env python3
"""#5327: while the factory is on another machine, the PC's board and panel files hold that machine's data; with the link down they hold the time of the
last data and say so. A fake remote: the real switch.Side over a temp folder with a fake terminal tool; the link is a function that passes JSON.
Run: python3 tools/herdr/factory-board/test_away_view.py"""
import json, os, re, sys, tempfile, time
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="away-"))
os.environ.update(OREN_TEST="1", RUNNER_RUNS=str(T / "none"), OREN_HOME=str(T / "home"))
HERE = Path(__file__).resolve().parent; TOOLS = HERE.parents[1]
for p in (HERE, TOOLS / "move", TOOLS / "runner"): sys.path.insert(0, str(p))
import away_view as A, freeze as F, switch as S

CFG = {"this_machine": "pc", "machines": {"pc": {"switch": ["to", "pc"]}, "server": {"switch": ["to", "server"]}}}
AT = int(time.time()) - 30

class Io:
    def __init__(self, runs): self.runs, self.files, self.conf_dir = runs, {}, runs.parent
    def terminals(self): return [{"name": "run-7", "state": "live"}]
    def cli(self, *args):
        return {"remote.py": '[{"number": 7, "title": "there"}]', "owner_q.py": "0123456789ab  run-7  a question  https://x\n"}[args[0]]

def put(d, **files):
    for name, text in files.items():
        p = d / name.replace("__", "/").replace("_DOT_", "."); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")

pc, srv = T / "pc" / "runs", T / "server" / "runs"; pc.mkdir(parents=True); srv.mkdir(parents=True)
# what the PC had before the move, and what the other machine has now
put(pc, board_DOT_json=json.dumps({"at": AT - 9000, "open_prs": 111}), panel__board_DOT_json=json.dumps({"at": AT - 9000, "open_prs": 111}))
put(srv, board_DOT_json=json.dumps({"at": AT, "at_local": "03:00", "open_prs": 5}), gh_cache_DOT_json='{"ts": 1}', stats_DOT_jsonl="".join(f'{{"n": {i}}}\n' for i in range(5000)),
    governor_DOT_json='{"text": "g"}', owner_q_DOT_json='{"issue": 205, "questions": {"k": "private words"}}', **{"7__where": "cloud"})
put(srv.parent, config_DOT_toml='local_lanes = 4\nrepo = "o/r"\nshow_sessions = ["inspector", "issue-*"]\n', config_DOT_local_DOT_toml='max_core = 2\nhc = "/secret/path"\n')

def remote(argv, request): return json.loads(json.dumps(S.serve(json.loads(json.dumps(request)), {**CFG, "this_machine": argv[1]}, lambda n: S.Side(n, Io(srv)))))
def down(argv, request): return None
def board(rel="board.json"): return json.loads((pc / rel).read_text(encoding="utf-8"))
def view(name): return (pc / A.VIEW / name).read_text(encoding="utf-8")

# factory here: nothing is fetched and nothing changes
assert A.pull(pc, CFG, remote) == "off" and board()["open_prs"] == 111 and not (pc / A.VIEW).exists()

# 1. moved away: the files the board view reads and the files the panel reads are the other machine's
F.set_moved(pc, "server")
assert A.pull(pc, CFG, remote) == "ok"
for rel in ("board.json", "panel/board.json"):
    b = board(rel); assert b["open_prs"] == 5 and b["at"] == AT and not b.get("link_down"), b
    assert b["at_local"] == time.strftime("%H:%M", time.localtime(AT)), "the time is said in this machine's zone"
meta = json.loads(view("meta.json")); assert meta == {"to": "server", "ok": True, "at": AT}, meta
assert view("gh_cache.json") == '{"ts": 1}' and view("governor.json") == '{"text": "g"}' and view("7/where") == "cloud"
assert len(view("stats.jsonl").splitlines()) == S.VIEW_TAIL and view("stats.jsonl").splitlines()[-1] == '{"n": 4999}'
assert json.loads(view("owner_q.json")) == {"issue": 205} and json.loads(view("questions.json")) == 1
assert json.loads(view("windows.json"))["terminals"][0]["name"] == "run-7" and json.loads(view("cloud.json"))[0]["title"] == "there"
assert json.loads(view("show_sessions.json")) == ["inspector", "issue-*"], "#5303: which sessions may sound on the PC"
assert view("lanes.toml") == "local_lanes = 4\nmax_core = 2\n", "only the lane numbers travel, the local file's over the tracked one"

# #5925 a file name from the other machine never leaves the view folder
def hostile(argv, request):
    got = remote(argv, request)
    if isinstance(got, dict):
        def walk(d):
            if "files" in d: d["files"].update({"..\\..\\evil.txt": "x", "../evil2.txt": "x", str(T / "evil3.txt"): "x", "C:evil4.txt": "x", "sub/ok.txt": "fine"})
            else: [walk(v) for v in d.values() if isinstance(v, dict)]
        walk(got)
    return got
assert A.pull(pc, CFG, hostile) == "ok" and view("sub/ok.txt") == "fine"
assert not list(T.rglob("*evil*")), list(T.rglob("*evil*"))

# 2. #5749: a short gap: one missed fetch while the data is a few minutes old marks nothing (the panel keeps it, with its age; the pane too)
for age in (30, 120, 300):
    assert A.pull(pc, CFG, down, clock=lambda: AT + age) == "down"
    for rel in ("board.json", "panel/board.json"):
        b = board(rel); assert not b.get("link_down") and b["at"] == AT and b["open_prs"] == 5, (age, b)
    assert json.loads(view("meta.json")) == {"to": "server", "ok": True, "at": AT}, age

# 3. a real outage (older than a few minutes): the last data stays with its own time and is marked, never as current
assert A.pull(pc, CFG, down, clock=lambda: AT + 301) == "down"
for rel in ("board.json", "panel/board.json"):
    b = board(rel); assert b["link_down"] == "server" and b["at"] == AT and b["open_prs"] == 5, b
meta = json.loads(view("meta.json")); assert meta == {"to": "server", "ok": False, "at": AT}, meta
assert A.pull(pc, CFG, remote) == "ok" and not board().get("link_down")

# the link was never up: what this machine had before the move is not shown as the other machine's data
put(pc, board_DOT_json=json.dumps({"at": AT, "open_prs": 111}))
import shutil; shutil.rmtree(pc / A.VIEW)
assert A.pull(pc, CFG, down) == "down"
assert board() == {"at": 0, "from_machine": "server", "link_down": "server"}, board()
assert json.loads(view("meta.json")) == {"to": "server", "ok": False, "at": 0}
# no `switch` command for that machine = no link
assert A.pull(pc, {"this_machine": "pc", "machines": {"pc": {}, "server": {}}}, remote) == "down"

# a fetch that ends after `back` writes nothing: the factory is here again
def back_meanwhile(argv, request): F.clear_moved(pc); return remote(argv, request)
F.set_moved(pc, "server"); put(pc, board_DOT_json=json.dumps({"at": AT, "open_prs": 111}))
assert A.pull(pc, CFG, back_meanwhile) == "off" and board()["open_prs"] == 111

# the loop: one start only while the factory is away and there is a link; it ends by itself after `back`
started = []
A.ensure(pc, CFG, started.append); assert started == []
F.set_moved(pc, "server")
A.ensure(pc, {}, started.append); assert started == []
A.ensure(pc, CFG, started.append); assert started == [pc]
(pc / "away_view.lock").write_text(f"{os.getpid()}\nloop\n1"); A.ensure(pc, CFG, started.append, alive=lambda pid: True); assert started == [pc]
pulls = []
def one_pull(*a, **k):
    pulls.append(1)
    if len(pulls) == 3: F.clear_moved(pc)
    return "ok"
A.loop(pc, CFG, pull_=one_pull, sleep=lambda s: None); assert len(pulls) == 3

# the mirror's own lock is not "work still running": it never holds up `back` or a next move
(pc / "away_view.lock").write_text("900009\nloop\n1")
io = Io(pc); io.alive = lambda pid: True; io.with_lanes = lambda t: []; io.terminals = lambda: []
assert S.Side("pc", io).do("running") == []
# #5749: one slow or failed side command of the server never loses the board or the other files, and the file left out keeps its last copy here
import contextlib, io as _io, subprocess, types, testguard, utf8run
def slow(*a, **k): raise subprocess.TimeoutExpired("cmd", 30)
def side(**over):
    io = Io(srv); vars(io).update(over)
    return lambda argv, request: json.loads(json.dumps(S.serve(request, {**CFG, "this_machine": argv[1]}, lambda n: S.Side(n, io))))
F.set_moved(pc, "server")
put(srv, board_DOT_json=json.dumps({"at": AT, "open_prs": 5}))
assert A.pull(pc, CFG, remote) == "ok"
kept = {n: view(n) for n in ("cloud.json", "questions.json", "windows.json")}
one = lambda bad, how: lambda script, *a: how() if script == bad else Io(srv).cli(script, *a)
for n, over in (("cloud.json", {"cli": one("remote.py", slow)}), ("cloud.json", {"cli": one("remote.py", lambda: None)}),
                ("questions.json", {"cli": one("owner_q.py", slow)}), ("windows.json", {"terminals": slow})):
    put(srv, board_DOT_json=json.dumps({"at": AT + 7, "open_prs": 6})); put(pc, board_DOT_json=json.dumps({"at": AT - 9000}))
    with contextlib.redirect_stderr(_io.StringIO()) as err: assert A.pull(pc, CFG, side(**over)) == "ok", n
    assert re.search(rf"away_view: .*old copy kept: {re.escape(n)}$", err.getvalue(), re.M), (n, err.getvalue())      # #5260: the PC's log says which file is old
    assert board()["open_prs"] == 6 and board()["at"] == AT + 7 and not board().get("link_down"), n
    assert view(n) == kept[n], n
    assert view("governor.json") == '{"text": "g"}' and all((pc / A.VIEW / k).exists() for k in kept), n
# a file that is simply gone on the server still goes here
(srv / "governor.json").unlink(); assert A.pull(pc, CFG, remote) == "ok" and not (pc / A.VIEW / "governor.json").exists()

# #5749: the log names why a fetch got no answer: too slow, or the command's exit code and last error line (a dropped link)
real = utf8run.run, testguard.run
testguard.run = lambda *a, **k: None
for run, want in ((slow, "no answer in 150 s"),
                  (lambda argv, **k: types.SimpleNamespace(returncode=255, stdout="", stderr="x\nssh: connection timed out\n"), "exit 255: ssh: connection timed out"),
                  (lambda argv, **k: types.SimpleNamespace(returncode=0, stdout="Welcome", stderr=""), "the answer is not readable")):
    utf8run.run, err = run, _io.StringIO()
    with contextlib.redirect_stderr(err): assert S._call(["ssh", "factory"], {}, timeout=150) is None
    assert want in err.getvalue(), (want, err.getvalue())
utf8run.run, testguard.run = real
# 5849: the heartbeat check (a fresh process) also brings the installed panel up to the checkout, so nobody has to do it by hand
app = T / "app" / "mods" / "factory-board"; app.mkdir(parents=True)
(app / "main.js").write_text(f'const BOARD = "{(pc / "panel" / "board.json").as_posix()}";\n// old view\n', encoding="utf-8")
os.environ["HERDR_APP_HOME"] = str(T / "app")
F.set_moved(pc, "server"); A.ensure(pc, CFG, lambda r: None, alive=lambda pid: True)
assert (app / "board.js").read_text(encoding="utf-8") == (HERE / "board.js").read_text(encoding="utf-8").replace("\r\n", "\n"), "the panel copy is refreshed"
print("test_away_view: all ok")

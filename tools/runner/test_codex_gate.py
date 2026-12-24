"""#5346: Codex got no work. Root cause: a live Claude fix round (no in-progress label) took the extra slot's only lane, so no later pass tried Codex after its block
expired. Plus: the Codex RAM floor (10%, a setting; other local work 15%), one Codex task at a time, the refusal on the board and ONE alarm after 30 min with ready work."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import copy, json, sys, time, tomllib, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import providers as P, provider_run as X, pcload, codex_launch as L
import runner as REAL

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

C = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
ON = copy.deepcopy(C); ON["role_routing"] = {r: "router" for r in P.ROLES}
NOW = time.time()
USE = {"claude": {"pct": 30, "reset": NOW + 3.5 * 86400}, "codex": {"pct": 4, "reset": NOW + 3.5 * 86400}}
OPUS = ["pack", "model:opus", "effort:medium"]
def tmp(): return Path(tempfile.mkdtemp())
def iss(n, *l): return {"number": n, "labels": ["ready-for-agent", *(l or OPUS)], "title": "t", "body": "## Acceptance\n1. it works", "createdAt": f"2026-01-01T00:00:{n % 60:02d}Z"}

def pc(runs, ram, causes=(), now=NOW, why=None):
    (Path(runs) / "pc.json").write_text(json.dumps({"at": now, "ram_free": ram, "causes": list(causes), "busy": bool(causes), "why": why or {}}), encoding="utf-8")

# ---- root cause: after the block expired, a live Claude fix round kept the extra slot without a lane
runs = REAL.RUNS = tmp(); REAL.CANARY_SLOT = 0; REAL.find_pr = lambda n: None; REAL.pending_answer = lambda n: None
(runs / "fixlock").mkdir()
(runs / "fixlock" / "99-nohead.json").write_text(json.dumps({"at": NOW, "started": True}), encoding="utf-8")
P.note_block("codex", "local", "pc", "the PC is busy", runs, NOW - 3600)      # expired long ago
P.note_block("claude", "online", "governor", "stop", runs, NOW, until=NOW + 3600)
I = [iss(5), {**iss(99), "labels": OPUS}]      # #99: its Claude fix round runs, no in-progress label
gv = {"stop": True, "week_pct": 30, "lanes": 0}
got = X.pass_pick(I, [], gv, "", ON, X._choose(REAL, None), runs, NOW, USE)
check([i["number"] for i, _ in got] == [5], f"a live fix round must not stop the extra slot: {got}")

# ---- the two RAM floors, the other causes and their names
r = tmp(); pc(r, 11, ["ram"])
check(pcload.busy(r, NOW), "other local work keeps the 15% floor")
check(C["codex_limits"]["ram_min_pct"] == 10, "the setting")
check(pcload.codex_block(r, NOW, 10) == "", "11% free: Codex may start at the 10% floor")
check("RAM 11% free" in pcload.codex_block(r, NOW, 15), "the floor back at 15% refuses")
pc(r, 9, ["ram"]); check("RAM 9% free" in pcload.codex_block(r, NOW, 10), "9% free refuses")
pc(r, 40, ["cpu"], why={"cpu": "CPU 95% for 6 min"}); check(pcload.codex_block(r, NOW, 10) == "CPU 95% for 6 min", "CPU still refuses, named")
# #5399: the claude process count is not Codex's cause (owner 23 Dec); it stays for Claude lanes and other local work
pc(r, 40, ["claude"], why={"claude": "7 claude processes"}); check(pcload.codex_block(r, NOW, 10) == "", "claude count does not refuse Codex")
check(pcload.busy(r, NOW), "claude count still stops other local work")
pc(r, 40, ["chrome", "claude"], why={"chrome": "6 chrome-headless-shell", "claude": "7 claude processes"}); check(pcload.codex_block(r, NOW, 10) == "6 chrome-headless-shell", "chrome still refuses, named")
many = [{"pid": i, "ppid": 0, "name": "claude.exe"} for i in range(1, 8)]
s = tmp(); pcload.tick([], log=print, notify=print, now=NOW, sample={"cpu": 1, "ram_free": 40, "procs": many}, runs=s, st={})
check(pcload.busy(s, NOW) and "claude" in pcload.load(s)["causes"] and pcload.codex_block(s, NOW, 10) == "", "the watchdog's own sample: claude count")
pc(r, 5, ["ram"], now=NOW - 3600); check(pcload.codex_block(r, NOW, 10) == "", "a stale sample refuses nothing")
s = tmp(); pcload.tick([], log=print, notify=print, now=NOW, sample={"cpu": 1, "ram_free": 11, "procs": []}, runs=s, st={})
check(pcload.codex_block(s, NOW, 10) == "" and "RAM 11% free" in pcload.codex_block(s, NOW, 15) and "RAM" in json.loads((s / "pc.json").read_text())["why"]["ram"], "the watchdog's own sample")

# ---- one Codex task at a time
held = types.SimpleNamespace(lock=lambda p: None, unlock=lambda f: None)
try:
    with L.one_at_a_time(held): check(False, "a second Codex run started")
except L.Refused as e: check("another Codex run is going" in str(e), str(e))
r = tmp(); X.begin_extra(4, r)
check(X.extra_pick([iss(5)], [], gv, True, ON, lambda i, g: [(i[0], "remote")], r, NOW, USE)[0] is None, "one extra run at a time")

pc(r, 40, ["claude"], why={"claude": "7 claude processes"})      # #5399: many claude processes open the gate, never a second Codex task
check(X.extra_pick([iss(5)], [], gv, True, ON, lambda i, g: [(i[0], "remote")], r, NOW, USE)[0] is None, "one Codex run at a time, whatever the claude count")

# ---- the gate in the router: nothing is tried or blocked while it refuses; the next pass tries Codex once it is clear
def one(issues, g): return [(i, "remote") for i in issues if "ready-for-agent" in i["labels"] and "in-progress" not in i["labels"]][:1]
r = tmp(); pc(r, 8, ["ram"])
check(X.pass_pick([iss(5)], [], gv, "", ON, one, r, NOW, USE) == [] and "codex/local" not in (P.state(r).get("blocks") or {}), "gate closed: no try, no block")
pc(r, 11, ["ram"])
check([i["number"] for i, _ in X.pass_pick([iss(5)], [], gv, "", ON, one, r, NOW, USE)] == [5], "gate clear at 11%: Codex is tried")
check(X.kind_of(1, "RESULT: FAILED the PC is busy (RAM 8% free): try later")[0] == "pc", "a PC refusal is its own kind, not 'another run'")

# ---- the board: a refused Codex says why
def row(r, now=NOW): return {x["name"]: x for x in P.view(ON, r, now, USE)["rows"]}["codex"]
r = tmp(); pc(r, 8, ["ram"])
check(row(r)["state"] == "blocked" and "8%" in row(r)["why"], f"RAM gate on the board: {row(r)}")
pc(r, 40); check(row(r)["state"] == "working" and not row(r)["why"], f"clear: {row(r)}")
P.note_block("codex", "local", "login", "x", r, NOW); check(row(r)["state"] == "blocked" and row(r)["why"], f"a block on the board: {row(r)}")
P.clear_block("codex", "local", r); P.note_block("codex", "local", "busy", "another Codex run", r, NOW)
check(row(r)["state"] == "working" and not row(r)["why"], "busy with another task is work, not a refusal")
r = tmp(); pc(r, 8, ["ram"]); X.begin_extra(4, r); check(row(r)["state"] == "working", "its own running task may fill the RAM")

# ---- ONE alarm: refused over 30 min with ready work
said = []
R = types.SimpleNamespace(CFG=ON, RUNS=tmp(), lane_of=lambda l: "pack", fast_ok=lambda l: False, log_line=lambda t: None, now=lambda: "")
def watch(at, ram=8, issues=None):
    pc(R.RUNS, ram, ["ram"], now=at); X.refusal_watch(R, [iss(5)] if issues is None else issues, said.append, at, USE)
watch(NOW); watch(NOW + 29 * 60); check(not said, "not before 30 min")
watch(NOW + 31 * 60); watch(NOW + 90 * 60); check(len(said) == 1 and "RAM 8% free" in said[0], f"one alarm, with the reason: {said}")
watch(NOW + 91 * 60, ram=40); watch(NOW + 92 * 60); check(len(said) == 1, "a short gap is the same episode")
watch(NOW + 100 * 60, ram=40); watch(NOW + 120 * 60, ram=40); watch(NOW + 121 * 60); watch(NOW + 152 * 60); check(len(said) == 2, f"a new episode alarms again: {len(said)}")
R.RUNS = tmp(); said.clear()
watch(NOW, issues=[]); watch(NOW + 40 * 60, issues=[]); check(not said, "no ready work: no alarm")

print("test_codex_gate:", "FAILED" if fails else "ok"); sys.exit(1 if fails else 0)

"""Shared fixture for the #5325 owner-task tests.

The test process is pc. Server and vps each answer link.py requests in a
separate process with their own run folder, progress files and fake terminal.
"""
import contextlib, io, json, os, subprocess, sys, tempfile, time, types
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ.pop("OREN_ROLE", None)
CHILD = sys.argv[2:4] if sys.argv[1:2] == ["--machine"] else None
ROOT = Path(CHILD[1] if CHILD else tempfile.mkdtemp(prefix="workers-5325-")); ME = CHILD[0] if CHILD else "pc"
NAMES = ("pc", "server", "vps")
for n in NAMES: (ROOT / n / "runs").mkdir(parents=True, exist_ok=True)
os.environ["RUNNER_RUNS"] = str(ROOT / ME / "runs")
HERE = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(HERE))
import handoff as H, link as L, msg as M, owner_task as OT, placement as P, recover, runner as R, worker_place as WP
ALL = {"control": "pc", "owner_tasks": "pc", "codex": "pc"}
SETTINGS = {"worker_machines": ["server", "vps"], "groups": {}, "record": None}      # record None = never written

def settings(): return json.loads((ROOT / "settings.json").read_text()) if (ROOT / "settings.json").exists() else SETTINGS
def configure(**k): (ROOT / "settings.json").write_text(json.dumps({**SETTINGS, **k}))
def cfg(me=ME):
    opens = {n: {"open": [sys.executable, str(Path(__file__).resolve()), "--machine", n, str(ROOT)]} if me == "pc" and n != "pc" else {} for n in NAMES}
    return {**L.localcfg.load(HERE), "this_machine": me, "machines": {n: {"sessions": [], **opens[n]} for n in NAMES}, "worker_machines": settings()["worker_machines"], "groups": settings()["groups"]}
def record():
    if settings()["record"] is None: raise P.NeverWritten("never")
    return json.dumps({"groups": settings()["record"]})

# ---------- the fake terminal tool of one machine: a file with its terminals ----------
def terms(me=ME): return json.loads((ROOT / me / "terms.json").read_text()) if (ROOT / me / "terms.json").exists() else {}
def save(t, me=ME): (ROOT / me / "terms.json").write_text(json.dumps(t))
def said(me): return (ROOT / me / "calls").read_text().splitlines() if (ROOT / me / "calls").exists() else []
def hc(*a, timeout=None):
    with open(ROOT / ME / "calls", "a") as f: f.write(json.dumps(a) + "\n")
    t = terms()
    if (ROOT / ME / "broken").exists() and a[0] == (ROOT / ME / "broken").read_text(): return 1, "the tool is broken"
    if a[0] == "run":
        name = a[a.index("--name") + 1]; assert name not in t, "a second terminal of the same name"
        t[name] = {"name": name, "state": "live", "status": "working", "address": "@" + name, "argv": list(a[a.index("claude"):])}; save(t); return 0, "{}"
    if a[0] == "ls": return 0, json.dumps({"terminals": list(t.values())}) if "--json" in a else "\n".join(t)
    row = t.get(str(a[1]).lstrip("@"))
    if not row: return 1, "no such terminal"
    if a[0] == "get": return 0, json.dumps(row)
    if a[0] in ("kill", "rm"):
        if a[0] == "rm": t.pop(row["name"]); save(t)
        return 0, ""
    return 0, "ok"

R.hc = hc; L.load_cfg = P.load_cfg = cfg; P.read_record = record
recover.spaces = lambda R_: {}; OT.PROGRESS_DIR = str(ROOT / ME / "reports"); Path(OT.PROGRESS_DIR).mkdir(exist_ok=True)
WP.unsaved.__defaults__ = (ROOT / ME / "repo",)
OT._transcript = lambda name, now, **k: p if (p := ROOT / ME / f"{name}.jsonl").exists() else None
OT.TAB_SECONDS = 1
if CHILD: sys.exit(L.main(["serve"]))

# ---------- pc ----------
real_run, down, lose, drop = subprocess.run, set(), [], []
def run(cmd, **k):
    """The link: a machine that is off gives no answer; `lose`: it did the order, but the answer was lost; `drop`: the order never reached it."""
    if "--machine" in cmd:
        name = cmd[cmd.index("--machine") + 1]; asked.append((name, (json.loads(k["input"]).get("order") or {}).get("do", "messages")))
        if name in down: return subprocess.CompletedProcess(cmd, 255, "", "ssh: no route")
        if drop and drop[0] == asked[-1][1]: drop.pop(); return subprocess.CompletedProcess(cmd, 255, "", "connection lost")
        p = real_run(cmd, **k); assert p.returncode == 0, p.stderr
        if lose and lose[0] == asked[-1][1]: lose.pop(); return subprocess.CompletedProcess(cmd, 255, "", "connection lost")
        return p
    return real_run(cmd, **k)
subprocess.run = run
asked, issues, labels = [], [], {}
def git(me, *a): return real_run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=ROOT / me / "repo", capture_output=True, text=True, check=True).stdout
real_run(["git", "init", "-q", "--bare", str(ROOT / "origin.git")], check=True)
for n in NAMES:
    real_run(["git", "init", "-q", "-b", "main", str(ROOT / n / "repo")], check=True); git(n, "commit", "-q", "--allow-empty", "-m", "x"); git(n, "remote", "add", "origin", str(ROOT / "origin.git"))
def make(title, body, ls): issues.append((title, body, ls)); return 100 + len(issues)
def label(n, add): labels.setdefault(n, []).extend(add)
def start(where, **k):
    return OT.start("tidy the notes", "tidy my notes", where, {"via": "chat"}, "U", make, lambda c: hc(*c[1:]), label=label, ls=lambda: hc("ls")[1], request=OT.request_from_args("opus", "medium", "", "t"), **k)
def cli(*a):
    with contextlib.redirect_stdout(io.StringIO()) as out: rc = OT.main(list(a))
    return rc, out.getvalue().strip()
def tab(n, me, **k): t = terms(me); t[f"owner-task-{n}"].update(k); save(t, me)
def runs_on(n): return [m for m in NAMES if f"owner-task-{n}" in terms(m)]
def progress(n, me, text=None):
    p = ROOT / me / "reports" / f"owner-task-{n}-progress.md"
    if text is not None: p.write_text(text)
    return p.read_text() if p.exists() else None
T0 = time.time()
import startup, watchdog as W
W.importlib = types.SimpleNamespace(reload=lambda m: m); W.log = lambda m: None; W.OQ = types.SimpleNamespace(open_list=lambda: [])
alarms = []; W.alarm = lambda rule, subject, text, *a, **k: alarms.append((rule, subject))
def gh(**state):
    """The watchdog's GitHub cache: the open and closed issues of our workers."""
    rows = {"open": [], "closed": [], "prs": []}
    for key, st in state.items(): rows["closed" if st == "CLOSED" else "open"].append({"number": int(key[1:]), "title": "Owner task: t", "state": st, "body": "", "comments": [], "labels": [{"name": "owner-worker"}]})
    startup._cache = lambda *a: rows
def tick(at):
    """One pass of the pc's watchdog at T0 + at seconds: the looks (in handoff_tick), then the owner-task step. -> {issue: worker}"""
    real, time.time = time.time, lambda: T0 + at
    try: W.handoff_tick([]); W._otask["last"] = 0; W.owner_task_tick()
    finally: time.time = real
    return {w["issue"]: w for w in OT._load(R.RUNS)["workers"]}
H.tick = lambda d: ""      # the control roles are not part of this


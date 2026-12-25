"""#5325 Owner-task workers on other machines: this process is `pc`; `server` and `vps` are processes of their own (link.py serve) with their own run folder, progress files
and a fake terminal tool. The real link, herdr and a real second machine are not tested here: there is none yet. Run: python3 tools/runner/test_workers_5325.py"""
import contextlib, io, json, os, subprocess, sys, tempfile, time, types
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ.pop("OREN_ROLE", None)
CHILD = sys.argv[2:4] if sys.argv[1:2] == ["--machine"] else None
ROOT = Path(CHILD[1] if CHILD else tempfile.mkdtemp(prefix="workers-5325-")); ME = CHILD[0] if CHILD else "pc"
NAMES = ("pc", "server", "vps")
for n in NAMES: (ROOT / n / "runs").mkdir(parents=True, exist_ok=True)
os.environ["RUNNER_RUNS"] = str(ROOT / ME / "runs")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import handoff as H, link as L, msg as M, owner_task as OT, placement as P, recover, runner as R, worker_place as WP
ALL = {"control": "pc", "owner_tasks": "pc", "codex": "pc"}
SETTINGS = {"worker_machines": ["server", "vps"], "groups": {}, "record": None}      # record None = never written

def settings(): return json.loads((ROOT / "settings.json").read_text()) if (ROOT / "settings.json").exists() else SETTINGS
def configure(**k): (ROOT / "settings.json").write_text(json.dumps({**SETTINGS, **k}))
def cfg(me=ME):
    opens = {n: {"open": [sys.executable, str(HERE / "test_workers_5325.py"), "--machine", n, str(ROOT)]} if me == "pc" and n != "pc" else {} for n in NAMES}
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

# 7. the one setting: with worker_machines empty (the default of the repo) all is as before: refused before an issue is made, no call, no file, the default place
assert L.localcfg.load(HERE)["worker_machines"] == [] and OT.DEFAULT_WHERE == "local"
configure(worker_machines=[])
ok, line = start("server"); assert not ok and "worker_machines" in line and not issues and not asked, line
assert cli("move-to", "101", "server")[0] == 2
assert not OT.start("t", "q", "nowhere", {"via": "chat"}, "U", make)[0] and not issues
ok, line = start("local"); assert ok and runs_on(101) == ["pc"], line
gh(n101="OPEN"); w = tick(0)[101]
assert w["where"] == "local" and w["state"] == "running" and not asked and not list(R.RUNS.glob("owner_task_[phl]*")), (w, asked)
assert OT.panel_rows([w])[0]["title"] == "Owner task: t"
configure()

# 1. start, follow-up, close and resume on each of the two other machines; the owner's words, model and effort arrive there; nothing starts here
for where in ("server", "vps"):
    ok, line = start(where); n = 100 + len(issues); assert ok and where in line and runs_on(n) == [where], line
    argv = terms(where)[f"owner-task-{n}"]["argv"]
    assert "tidy the notes" in argv[-1] and str(ROOT / where / "reports") in argv[-1] and argv[argv.index("--effort") + 1] == "medium" and "opus" in argv[argv.index("--model") + 1], argv
    assert OT.NL.HAND in labels[n] and WP.place(n) == where, "no lane takes the same issue"
    rc, out = cli("follow-up", str(n), "--same-task", "also", "the", "photos"); assert (rc, out) == (0, "sent")
    sent = json.loads(said(where)[-1]); assert sent[:2] == ["send", f"owner-task-{n}"] and sent[2].startswith("also the photos") and sent[2].count("Keep going until") == 1
    # resume: a fresh start in the same place, from its progress file; the model and effort stay
    tab(n, where, status="idle"); progress(n, where, "## Next\n- photos\n")
    rc, out = cli("move-to", str(n), where); argv = terms(where)[f"owner-task-{n}"]["argv"]
    assert rc == 0 and runs_on(n) == [where] and "resume of issue" in argv[-1] and "opus" in argv[argv.index("--model") + 1] and argv[argv.index("--effort") + 1] == "medium", out
    # close: what the runner calls at the end of a task
    assert OT.end(n, "DONE", "#7", "local", "t", "-", [], None, finish=lambda *a: "merged") == "merged" and not runs_on(n) and not WP.place(n)
    assert f"where={where}" in (R.RUNS / OT.LOG).read_text().splitlines()[-1]
rc, out = cli("start", "--where", "mars", "--quote", "q", "t"); assert rc == 2 and "mars" in out
# a start that the machine refuses starts nothing, and the issue stays free for a lane
(ROOT / "server" / "broken").write_text("run"); ok, line = start("server"); n = 100 + len(issues); (ROOT / "server" / "broken").unlink()
assert not ok and "broken" in line and not runs_on(n) and n not in labels and not WP.place(n), line
# an order comes only from the holder of the group; a message exchange of the link is untouched
configure(groups={**ALL, "owner_tasks": "vps"}, record={**ALL, "owner_tasks": "vps"})
a = WP.order("server", "start", issue=900, task="t", model="opus", effort="low"); assert not a["ok"] and "vps" in a["why"] and not runs_on(900)
assert cli("start", "--where", "server", "--quote", "q", "t")[0] == 2 and cli("move-to", "101", "server")[0] == 2
configure(groups=ALL, record=ALL); assert WP.cannot("server") == ""; configure()
assert "stored" in L.serve({"from": "server", "to": "pc", "give": [], "got": []}, runs=R.RUNS, cfg=cfg())

# 2. a worker moves from one named machine to another and back; it never runs twice and nothing of it is lost
n = 101; tab(n, "pc", status="working")
rc, out = cli("move-to", "101", "server"); assert rc == 2 and "middle of a turn" in out and runs_on(n) == ["pc"], out
tab(n, "pc", status="idle")
rc, out = cli("move-to", "101", "server"); assert rc == 2 and "progress file" in out and runs_on(n) == ["pc"], out
progress(n, "pc", "step 1 done")
git("pc", "branch", "lane/101"); git("pc", "checkout", "-q", "lane/101"); git("pc", "commit", "-q", "--allow-empty", "-m", "work")
rc, out = cli("move-to", "101", "server"); assert rc == 2 and "not pushed" in out and runs_on(n) == ["pc"], out
git("pc", "push", "-q", "origin", "lane/101"); (ROOT / "pc" / "repo" / "new.txt").write_text("x")
rc, out = cli("move-to", "101", "server"); assert rc == 2 and "uncommitted" in out and runs_on(n) == ["pc"], out
(ROOT / "pc" / "repo" / "new.txt").unlink()
down.add("server"); rc, out = cli("move-to", "101", "server"); down.clear(); assert rc == 2 and "does not answer" in out and runs_on(n) == ["pc"], out
for frm, to in (("pc", "server"), ("server", "vps"), ("vps", "server"), ("server", "local")):
    rc, out = cli("move-to", "101", to); there = "pc" if to == "local" else to
    assert rc == 0 and runs_on(n) == [there] and WP.place(n) == ("" if to == "local" else to), (frm, to, out)
    assert progress(n, there).startswith("step 1 done"), "the progress file travels along"
    argv = terms(there)["owner-task-101"]["argv"]; assert "fetch your branch" in argv[-1] and "opus" in argv[argv.index("--model") + 1]
    tab(n, there, status="idle"); progress(n, there, f"step 1 done, then on {there}")
assert progress(n, "pc").endswith("on pc") and progress(n, "server").endswith("on server")
# the new machine refuses the start: it goes on where it was
(ROOT / "vps" / "broken").write_text("run"); rc, out = cli("move-to", "101", "vps"); (ROOT / "vps" / "broken").unlink()
assert rc == 2 and "again" in out and runs_on(n) == ["pc"] and not WP.place(n), out

# the start request never arrives: the hand-over stays on the pc, and the next move starts from it, not from the older file on that machine
def pick(n, me): argv = terms(me)[f"owner-task-{n}"]["argv"]; return argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1]
kept = lambda n: WP._read(WP.MOVES, R.RUNS).get(str(n))
def lost(n, frm, to, text):
    """Move the worker with the newest progress `text`; the start is dropped."""
    tab(n, frm, status="idle"); progress(n, frm, text); was = pick(n, frm); drop.append("start")
    rc, out = cli("move-to", str(n), to); assert rc == 2 and "not known" in out and "kept here" in out and not runs_on(n) and not drop, out
    assert (kept(n)["progress"], WP.place(n)) == (text, to); return was
def landed(n, to, text, was):
    rc, out = cli("move-to", str(n), to); there = "pc" if to == "local" else to
    assert rc == 0 and runs_on(n) == [there] and progress(n, there) == text and pick(n, there) == was and not kept(n), (out, progress(n, there))
assert progress(n, "server") != "newest 1"; landed(n, "local", "newest 1", lost(n, "pc", "server", "newest 1"))      # the server has an old file
landed(n, "server", "newest 2", lost(n, "pc", "server", "newest 2"))
was = lost(n, "server", "vps", "newest 3"); drop.append("start"); assert cli("move-to", "101", "server")[0] == 2 and kept(n)["progress"] == "newest 3"; landed(n, "local", "newest 3", was)      # lost twice
(ROOT / "vps" / "reports" / "owner-task-101-progress.md").unlink(); landed(n, "local", "newest 4", lost(n, "pc", "vps", "newest 4"))      # the vps never had a file
# only the answer was lost: the worker ran there, so its own newer file counts, also when its tab is gone and when the answer to `leave` is lost too
tab(n, "pc", status="idle"); progress(n, "pc", "older"); was = pick(n, "pc"); lose.append("start"); assert cli("move-to", "101", "vps")[0] == 2 and runs_on(n) == ["vps"] and kept(n)
progress(n, "vps", "newer there"); save({}, "vps"); lose.append("leave"); assert cli("move-to", "101", "local")[0] == 2 and not runs_on(n)
landed(n, "local", "newer there", was)
# a look that finds the tab confirms the start; a move that is refused everywhere keeps the hand-over
tab(n, "pc", status="idle"); lose.append("start"); assert cli("move-to", "101", "server")[0] == 2 and kept(n); tick(500); assert not kept(n) and runs_on(n) == ["server"]
tab(n, "server", status="idle"); progress(n, "server", "newest 5"); was = pick(n, "server")
for me in ("server", "vps"): (ROOT / me / "broken").write_text("run")
rc, out = cli("move-to", "101", "vps"); assert rc == 2 and "does NOT run" in out and not runs_on(n), out
for me in ("server", "vps"): (ROOT / me / "broken").unlink()
landed(n, "local", "newest 5", was)

# 5. the link goes down: the worker keeps running, the pc shows it as unreachable, closes / restarts / starts nothing for it
tab(n, "pc", status="idle"); assert cli("move-to", "101", "server")[0] == 0
w = tick(1000)[101]; assert w["where"] == "server" and w["state"] == "running" and "unreachable" not in w, w
assert OT.panel_rows([w])[0]["title"].endswith("[server]")
down.add("server"); before = (len(issues), len(said("server"))); alarms.clear()
w = tick(1060)[101]; assert w["state"] == "running" and w["unreachable"] == 60, w
d = OT._load(R.RUNS); assert "unreachable: server gave no answer" in d["state_line"] and "[server: unreachable]" in d["panel_rows"][0]["title"] and not alarms
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board")); import server_status as SS
assert [(r["n"], r["bad"]) for r in SS._tasks(R.RUNS, T0 + 1060, [], d["panel_rows"], {})] == [(101, True)], "the board's server page"
import lane_count
assert 101 not in lane_count.stale_owner(R.RUNS, T0 + 1061), "still counted as running"
w = tick(1700)[101]; assert w["state"] == "running" and w["unreachable"] == 700 and ("OWNER-WORKER-UNREACHABLE", "#101") in alarms and not [a for a in alarms if "STALE" in a[0]], alarms
gh(n101="CLOSED"); tick(1900); assert WP.place(n) == "server", "not closed blindly"; gh(n101="OPEN")
rc, out = cli("move-to", "101", "local"); assert rc == 2 and "nothing was started" in out, out
rc, out = cli("follow-up", "101", "--same-task", "hello"); assert rc == 2 and "does not answer" in out
ok, line = start("server"); assert not ok and len(issues) == before[0], "refused before an issue is made"
assert runs_on(n) == ["server"] and len(said("server")) == before[1], "nothing reached it, it runs on"
down.clear(); w = tick(2100)[101]; assert "unreachable" not in w and w["state"] == "running", "it answers again"
assert SS._tasks(R.RUNS, T0 + 2100, [], OT._load(R.RUNS)["panel_rows"], {})[0]["bad"] is False
# the answer of a start is lost: not known, so it is not started a second time, neither there nor by a lane
lose.append("start"); ok, line = start("vps"); m = 100 + len(issues)
assert not ok and "not known" in line and OT.NL.HAND in labels[m] and WP.place(m) == "vps" and runs_on(m) == ["vps"], line
assert WP.start("vps", m, task="t", model="opus", effort="low") == (True, "") and runs_on(m) == ["vps"] and sum('"run"' in x and f"owner-task-{m}" in x for x in said("vps")) == 1
# a worker started between two looks is not judged by the look that did not ask about it
gh(n101="OPEN"); tick(2110); alarms.clear(); ok, line = start("server"); k = 100 + len(issues); assert ok, line
gh(n101="OPEN", **{f"n{k}": "OPEN"}); w = tick(2115); assert w[k]["state"] == "running" and not alarms, (w[k], alarms)
w = tick(2170); assert w[k]["state"] == "running" and not alarms; assert WP.close("server", k, R.RUNS)
# a tab that is gone there (that machine restarted): said, not started again by itself
save({}, "vps"); alarms.clear(); gh(n101="OPEN", **{f"n{m}": "OPEN"}); w = tick(2230); assert w[m]["state"] == "gone" and ("OWNER-WORKER-STALE", f"#{m}") in alarms and not runs_on(m)

# 3. auto-close there: only a finished, quiet worker with no open items; its idle clock runs on its own machine
def transcript(n, me, tokens, *texts):
    rows = [{"type": "assistant", "timestamp": "2026-01-01T00:00:00Z", "message": {"id": f"a{i}", "role": "assistant", "content": [{"type": "text", "text": t}], "usage": {"input_tokens": tokens, "output_tokens": 1}}} for i, t in enumerate(texts)]
    f = ROOT / me / f"owner-task-{n}.jsonl"; f.write_text("\n".join(map(json.dumps, rows))); os.utime(f, (T0 - 9000,) * 2)
def idle_since(n, me, ago): (ROOT / me / "runs" / "owner_task_idle.json").write_text(json.dumps({f"owner-task-{n}": time.time() - ago}))
transcript(n, "server", 1000, "RESULT: DONE"); tab(n, "server", status="idle"); idle_since(n, "server", 700); progress(n, "server", "## Next\n- one more\n")
gh(n101="CLOSED"); tick(2300); assert runs_on(n) == ["server"], "open items"
progress(n, "server", "all done"); tab(n, "server", status="working"); tick(2400); assert runs_on(n) == ["server"], "working"
tab(n, "server", status="idle"); idle_since(n, "server", 60); tick(2500); assert runs_on(n) == ["server"], "quiet for a minute only"
idle_since(n, "server", 700); tick(2600); assert not runs_on(n) and not WP.place(n)
assert "where=server" in (R.RUNS / OT.LOG).read_text().splitlines()[-1] and "close_finished" in (R.RUNS / OT.LOG).read_text().splitlines()[-1]

# 3. the context check there: a notice at ~120k; a restart only after the progress file was saved after it (never blind)
ok, line = start("server"); n = 100 + len(issues); assert ok; gh(**{f"n{n}": "OPEN"})
transcript(n, "server", 130000, "working on it"); tab(n, "server", status="idle"); progress(n, "server", "old"); os.utime(ROOT / "server" / "reports" / f"owner-task-{n}-progress.md", (T0 - 5000,) * 2)
starts = lambda: sum('"run"' in x and f"owner-task-{n}" in x for x in said("server"))
tick(3000); assert any("Context notice: 130k" in x for x in said("server")) and starts() == 1
tick(3100); assert starts() == 1, "the file was not saved after the notice: no restart"
progress(n, "server", "saved now"); os.utime(ROOT / "server" / "reports" / f"owner-task-{n}-progress.md", (time.time() + 5,) * 2)
tick(3200); argv = terms("server")[f"owner-task-{n}"]["argv"]; assert starts() == 2 and "restarted at about 120k" in argv[-1] and runs_on(n) == ["server"], argv
assert WP.home(n, ROOT / "server" / "runs", cfg("server")) == "pc", "the restarted worker still answers the pc"
assert f"msg.py send inspector RESULT '<one line>' --from owner-task-{n}" in argv[-1], "the restarted worker still tells the role that asked"
# the role that asked stays the same over every move, also through the pc; on the pc itself no line is needed
os.environ["OREN_ROLE"] = "orchestrator"; ok, line = start("server"); q = 100 + len(issues); assert ok, line
os.environ["OREN_ROLE"] = "executor"; first = lambda me: terms(me)[f"owner-task-{q}"]["argv"][-1]
for frm, to in (("server", "vps"), ("vps", "local"), ("pc", "server")):
    tab(q, frm, status="idle"); progress(q, frm, "x"); assert cli("move-to", str(q), to)[0] == 0; WP.look_all(R.RUNS, T0 + 3210)
    assert ("msg.py send" not in first("pc")) if to == "local" else f"msg.py send orchestrator RESULT '<one line>' --from owner-task-{q}" in first(to), first("pc" if to == "local" else to)
del os.environ["OREN_ROLE"]; assert WP.close("server", q, R.RUNS)

# 4. its result reaches the role that asked, though no list of the server names that role; the text goes only over the link
assert f"msg.py send inspector RESULT '<one line>' --from owner-task-{m}" in " ".join(json.loads(next(x for x in said("vps") if '"run"' in x and f"owner-task-{m}" in x)))
typed = []; type_ = lambda *a, **k: typed.append(a[1:]) or (0, "")
r = M.send(f"owner-task-{n}", "inspector", "RESULT", "the notes are tidy", runs=ROOT / "server" / "runs", cfg=cfg("server"), hc=lambda *a, **k: 1 / 0)
assert r["rc"] == 0 and r["waiting"] == "pc", r
import jobq as Q
def carry():
    for _ in range(2): L._down.clear(); L.tick(R.RUNS, cfg(), now=T0)
    Q.drain(lambda j: Q.post(j, R.RUNS, hc=type_), lambda j: True, runs=R.RUNS)
carry(); assert typed and typed[0][0] == "inspector" and typed[0][1].endswith("the notes are tidy"), typed
# ... a message to the worker finds its machine, both from the pc and there
assert L.where(f"owner-task-{n}", "inspector", None, {}, cfg(), R.RUNS) == "server" and L.where(f"owner-task-{n}", "x", None, {}, cfg("server"), ROOT / "server" / "runs") == ""
# ... with the groups split, a worker the server holds itself reaches the control roles where the control block is
split = {**ALL, "owner_tasks": "server"}; configure(groups=split, record=split)
assert L.where("inspector", "owner-task-77", None, {}, cfg("server"), ROOT / "server" / "runs") == "pc" and L.where("inspector", "owner-task-77", None, {}, cfg(), R.RUNS) == ""
configure()
# its PR reaches the machine that holds merging: card_now there asks and starts nothing, it hands the PR to the orchestrator on the pc
import card_now
sweeps = []; R.merge_ok_sweep = lambda *a, **k: sweeps.append(1) or []
pr = {"number": 55, "headRefName": f"lane/{n}", "headRefOid": "a" * 40, "body": ""}; R.gh = lambda *a, **k: (0, json.dumps(pr))
keep = R.RUNS, P.load_cfg, L.load_cfg, os.environ["RUNNER_RUNS"], M.send
R.RUNS = ROOT / "server" / "runs"; P.load_cfg = L.load_cfg = lambda: cfg("server"); M.send = lambda *a, **k: keep[4](*a, **{**k, "hc": lambda *x, **y: 1 / 0})
rc, line = card_now.ask(55); assert rc == 0 and "machine pc" in line and not sweeps, line
configure(groups=split, record=split); pr["headRefName"] = "lane/77"; rc, line = card_now.ask(55); assert rc == 0 and "machine pc" in line and not sweeps, line; configure()
R.RUNS, P.load_cfg, L.load_cfg, _, M.send = keep
typed.clear(); carry(); assert len(typed) == 2 and all(t[0] == "orchestrator" and "card_now.py 55" in t[1] for t in typed), typed
R._approver_code = lambda *a, **k: None; assert card_now.ask(55)[0] == 0 and sweeps, "the pc asks the card itself"

# 7. the setting is emptied again while a worker is there: no new one goes there, this one is still looked after and can come home; then nothing is asked any more
configure(worker_machines=[]); assert not start("server")[0] and tick(4000)[n]["where"] == "server"
tab(n, "server", status="idle"); assert cli("move-to", str(n), "local")[0] == 0 and runs_on(n) == ["pc"]
WP.forget(m, R.RUNS); asked.clear(); assert tick(4100)[n]["where"] == "local" and tick(4200)[n]["where"] == "local" and not asked

# 6. cloud against per-machine lane runs, from the runner's own event lines
import stats
day = 86400; E = []
def lane(i, where, minutes, review, tokens, machine=None, t=T0 - day):
    E.append({"ts": t + i, "issue": i, "event": "start", "where": where, **({"machine": machine} if machine else {})})
    E.append({"ts": t + i + minutes * 60, "issue": i, "event": "worker_done", "input": tokens, "output": 0, "cache_read": 999999})
    E.extend({"ts": t + i + minutes * 60 + 60 + k, "issue": i, "event": ev} for k, ev in enumerate(review))
lane(1, "remote", 30, ["review_pass"], 1000); lane(2, "remote", 50, ["review_fix", "review_pass"], 3000); lane(3, "remote", 40, ["review_pass"], 0)
lane(4, "local", 20, ["review_fix"], 0, "server"); lane(5, "local", 10, ["review_pass"], 700, "vps"); lane(6, "remote", 5, ["review_pass"], 5, t=T0 - 40 * day)
lane(7, "remote", 15, ["review_pass"], 0); E[-2].update(where="local", machine="pc")      # refused by the cloud, ran here
(R.RUNS / "stats.jsonl").write_text("\n".join(map(json.dumps, E)))
out = real_run([sys.executable, str(HERE / "stats.py"), "--machines"], capture_output=True, text=True, check=True).stdout
got = {ln.split()[0]: ln.split()[1:] for ln in out.splitlines()[2:]}
assert got == {"cloud": "3 66% (2 of 3) 40 2000 (2 of 3 runs)".split(), "server": "1 0% (0 of 1) 20 -".split(), "vps": "1 100% (1 of 1) 10 700 (1 of 1 runs)".split(), "pc": "1 100% (1 of 1) 15 -".split()}, out
src = (HERE / "runner.py").read_text(encoding="utf-8"); assert 'where=where, **({"machine": CFG.get("this_machine", "")} if where == "local" else {})' in src, "the start line names the machine"
assert src.count('**({"machine": CFG.get("this_machine", "")} if where == "local" else {})') == 2, "... and the end line: a refused cloud start ran here"
print("test_workers_5325: all ok")

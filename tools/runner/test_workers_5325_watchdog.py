"""#5325 Owner-task workers on other machines: watchdog, messages and stats."""
import json
import os
import sys
import time
from pathlib import Path

os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent / "testdata"))
from workers_5325_fixture import (
    ALL, HERE, L, M, OT, P, R, ROOT, T0, WP, alarms, asked, cfg, cli, configure, down,
    gh, issues, labels, lose, progress, real_run, runs_on, said, save, start, tab,
    terms, tick,
)

# Give this run its own local worker with saved progress to move.
n = 101
ok, line = start("local")
assert ok and runs_on(n) == ["pc"], line
progress(n, "pc", "step 1 done")
gh(n101="OPEN")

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
print("test_workers_5325_watchdog: all ok")

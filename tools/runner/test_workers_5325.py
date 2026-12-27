"""#5325 Owner-task workers on other machines: settings, starts and moves."""
import json
import os
import sys
from pathlib import Path

os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent / "testdata"))
from workers_5325_fixture import (
    ALL, HERE, L, OT, R, ROOT, WP, asked, cfg, cli, configure, down, drop, gh, git,
    issues, labels, lose, make, progress, runs_on, said, save, start, tab, terms, tick,
)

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

print("test_workers_5325: all ok")

#!/usr/bin/env python3
"""#5715 the PC after the server move: code fast-forward at most hourly, tool check daily, never two at once, hard time limit that ends the
children too, one alarm when the checkout cannot be updated, local changes never overwritten. Run: python3 tools/runner/test_away_care.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import away_care as C, runner as R, freeze, beatcheck

def check(c, msg):
    if not c: print("FAIL:", msg); sys.exit(1)

runs = Path(tempfile.mkdtemp(prefix="care-"))
T0 = 1_800_000_000
ran, sent, answer = [], [], {}
def job(kind):
    ran.append(kind)
    return answer.get(kind) or ({"rc": 0, "out": {"act": "none"} if kind == "code" else {"alarms": []}, "s": 1.0, "cpu": 0.5, "left": 0})
def send(text): sent.append(text); return 0
def tick(at, send=send): ran.clear(); C.tick(runs, at, job, send, lambda m: None)

# the hourly and daily limits
tick(T0); check(ran == ["code", "tools"], f"first run does both {ran}")
tick(T0 + 300); check(ran == [], f"5 minutes later: nothing {ran}")
tick(T0 + 3599); check(ran == [], f"under an hour: nothing {ran}")
tick(T0 + 3600); check(ran == ["code"], f"hourly: the code only {ran}")
tick(T0 + 86399); check(ran == ["code"], f"tools not before a day {ran}")
tick(T0 + 86400 + 3600); check(ran == ["code", "tools"], f"tools once a day {ran}")
check("code: rc 0" in (runs / "away_care.log").read_text(encoding="utf-8") and "0.5 CPU s" in (runs / "away_care.log").read_text(encoding="utf-8"), "time and CPU logged")

# cannot update: ONE alarm, again only after it worked in between
dirty = {"rc": 0, "out": {"act": "skip", "behind": 3, "why": "main checkout has uncommitted changes", "dirty": ["a.py"]}}
runs = Path(tempfile.mkdtemp(prefix="care-")); answer["code"] = dirty; sent.clear()
for h in range(5): tick(T0 + h * 3600)
check(len(sent) == 1 and "a.py" in sent[0] and "3" in sent[0], f"one alarm {sent}")
answer["code"] = {"rc": 0, "out": {"act": "pull", "behind": 3}}; tick(T0 + 6 * 3600); check(len(sent) == 1, "no alarm on success")
answer["code"] = dirty; tick(T0 + 7 * 3600); check(len(sent) == 2, "a new problem alarms again")
# offline: only the third failure in a row
runs = Path(tempfile.mkdtemp(prefix="care-")); answer["code"] = {"rc": 0, "out": {"act": "net", "why": "fetch rc 128"}}; sent.clear()
tick(T0); tick(T0 + 3600); check(not sent, "two network failures: quiet")
tick(T0 + 7200); tick(T0 + 10800); check(len(sent) == 1, f"third: one alarm {sent}")
# a time limit hit (or a crash) is "cannot update" too; the tool check the same
runs = Path(tempfile.mkdtemp(prefix="care-")); answer.update(code={"rc": 124, "out": None}, tools={"rc": 1, "out": None}); sent.clear()
tick(T0); check(len(sent) == 2, f"both say so {sent}")
tick(T0 + 86400); check(len(sent) == 2, "once")
# the tool job's own alarms are passed on; an alarm that cannot be delivered waits and is sent later, not lost
runs = Path(tempfile.mkdtemp(prefix="care-")); answer.clear(); answer["tools"] = {"rc": 0, "out": {"alarms": ["TOOL UPDATE: x is behind"]}}; sent.clear()
tick(T0, send=lambda t: 1)
tick(T0 + 300); check(sent == ["TOOL UPDATE: x is behind"], f"delivered at the next run {sent}")
tick(T0 + 600); check(len(sent) == 1, "once")

# a tool alarm keeps its rule: counted, a removed rule sends nothing, a failed send is retried
import alerts
told, rcs = [], [1, 0]
def msg_send(frm, to, kind, text): told.append(text); return {"rc": rcs.pop(0)}
one = ["HERDR-NOT-UPDATED", "herdr-core", "TOOL UPDATE: y"]
check(C.deliver(one, msg_send) == 1 and C.deliver(one, msg_send) == 0 and len(told) == 2, f"a failed send is sent again {told}")
check(alerts.load().get("counts", {}).get("HERDR-NOT-UPDATED"), "counted per rule")
check(C.deliver([next(iter(alerts.REMOVED_RULES)), "s", "x"], msg_send) == 0 and len(told) == 2, "a removed rule sends nothing")

# never two at once: a live holder of the lock = nothing runs
ran.clear()
with R.FileLock(C.LOCK): C.locked(R, job, send)
check(ran == [], "second copy does nothing")

# the hard time limit ends the job's children too, and nothing is left after a normal end
if os.name != "nt":
    d = Path(tempfile.mkdtemp(prefix="kill-"))
    def alive(pid):
        try: return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1][0] != "Z"
        except OSError: return False
    spawn = "import subprocess,sys,time; p=subprocess.Popen(['sleep','60']); open(sys.argv[1],'w').write(str(p.pid)); "
    for tail, limit, rc in (("time.sleep(60)", 2, 124), ("print('CARE ' + '{\"act\": \"none\"}')", 20, 0)):
        pf = d / f"pid{rc}"; t = time.monotonic()
        r = C.run_job([sys.executable, "-c", spawn + tail, str(pf)], limit)
        child = int(pf.read_text())
        for _ in range(50):
            if not alive(child): break
            time.sleep(0.1)
        check(r["rc"] == rc and time.monotonic() - t < 15 and not alive(child), f"limit {limit}: rc {r} child alive {alive(child)}")
        check(rc != 0 or r["out"] == {"act": "none"}, f"the answer line is read {r}")
    r = C.run_job([sys.executable, "-c", "import os; print('noise 7'); print('CARE ' + str(os.nice(0)))"], 20)
    check(r["out"] == 10, f"below normal priority; only the CARE line is read {r}")
check(C.spawn_flags("nt")["creationflags"] == 0x08000000 | 0x00004000, "Windows: hidden and below normal")
check(C.LIMITS["code"] <= 300 and C.LIMITS["tools"] <= 3600, "hard limits")

# the code job on a real repo: fast-forward; a local change is never overwritten
base = Path(tempfile.mkdtemp(prefix="git-"))
def git(cwd, *a): return subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True, text=True, encoding="utf-8").stdout
origin, pc = base / "origin", base / "pc"
subprocess.run(["git", "init", "-q", "-b", "main", str(origin)], check=True)
for k, v in (("user.email", "t@example.com"), ("user.name", "t")): git(origin, "config", k, v)
(origin / "f").write_text("1\n"); git(origin, "add", "f"); git(origin, "commit", "-qm", "1")
subprocess.run(["git", "clone", "-q", str(origin), str(pc)], check=True)
(origin / "f").write_text("2\n"); git(origin, "commit", "-qam", "2")
info = C.code_job(R, checkout=pc)
check(info["act"] == "pull" and (pc / "f").read_text() == "2\n", f"fast-forwarded {info}")
(origin / "f").write_text("3\n"); git(origin, "commit", "-qam", "3"); (pc / "f").write_text("mine\n")
info = C.code_job(R, checkout=pc)
check(info["act"] == "skip" and info["behind"] == 1 and (pc / "f").read_text() == "mine\n", f"local change kept {info}")

# a code check with nothing new (the owner's limit: under 5 CPU seconds): answered without runner.py and without a fetch; anything else = the full check
git(pc, "checkout", "-q", "--", "f"); git(pc, "pull", "-q", "--ff-only")
class Fake: MAIN_CHECKOUT, REMOTE, BRANCH = pc, "origin", "main"
seen = []; real_run = C.run_job; C.run_job = lambda argv, limit: seen.append(argv) or real_run(argv, limit)
r = C.child(Fake)("code"); C.run_job = real_run
check(r["out"] == {"act": "none", "behind": 0} and r["cpu"] < 5, f"nothing new {r}")
probe = "import sys; sys.argv = sys.argv[1:]; sys.path.insert(0, %r); import away_care as C; C.main(sys.argv[1:]); print('CARE ' + str(int('runner' in sys.modules)))" % str(Path(C.__file__).parent)
check(C.run_job([sys.executable, "-c", probe, *seen[0][1:]], 60)["out"] == 0, "nothing new: runner.py is not imported")
check(C.unchanged(pc, "origin", "main"), "same commit")
git(pc, "checkout", "-q", "--detach"); check(not C.unchanged(pc, "origin", "main"), "a detached checkout goes to the full check"); git(pc, "checkout", "-q", "main")
(origin / "f").write_text("4\n"); git(origin, "commit", "-qam", "4"); check(not C.unchanged(pc, "origin", "main"), "main moved: the full check")
check(not C.unchanged(pc, "no-such-remote", "main"), "no answer: the full check decides (and counts the network failure)")

# beatcheck calls it only when the factory has moved away, and starts nothing else (no watchdog, no runner pass)
calls = []
C.run = lambda R_: calls.append("care")
import recover
recover.start_control = lambda *a, **k: calls.append("watchdog") or 0
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "herdr" / "factory-board")); import away_view
away_view.ensure = lambda *a: None
freeze.set_moved(R.RUNS, "server"); beatcheck.main(); check(calls == ["care"], f"moved: the care only {calls}")
freeze.clear_moved(R.RUNS); calls.clear()
R.hc_json = lambda *a: {"terminals": []}; R.hc = lambda *a, **k: (0, ""); R.gh = lambda *a, **k: (0, "")
beatcheck.main(); check("care" not in calls, f"here: the watchdog does it {calls}")
print("PASS")

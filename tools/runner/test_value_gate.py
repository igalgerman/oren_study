"""#5716 value gate for tasks the factory opens itself. Run: python3 tools/runner/test_value_gate.py
No gh, no model, no owner channel (OREN_TEST); fixture data only."""
import contextlib, io, json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
TMP = Path(tempfile.mkdtemp(prefix="vg-"))
import value_gate as VG, hygiene_flags, file as F

fails = []
def check(name, cond, info=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  {info!r}"))
    if not cond: fails.append(name)

NOW = 1_800_000_000.0
FAC = ["area:factory", "creator:agent", "P2"]
BASE = "Problem: the watchdog restarts lanes\nGain: speed, fewer lost runs\nMeasured: 4 failed runs in the log\n"
GAIN = BASE + "Repeated: 4 times\nTarget: 0 failed runs a day\nCheck date: 2099-01-01\n"

def v(body, title="Lanes restart twice", labels=FAC, creator="agent", used=0):
    return VG.judge(title, body, labels, creator, used=used, now=NOW)

# the three lines are required: no value shown = dropped
for miss in ("Problem", "Gain", "Measured"):
    body = "\n".join(l for l in GAIN.split("\n") if not l.startswith(miss))
    r = v(body); check(f"no {miss} line = dropped, and the reason names it", r["verdict"] == "dropped" and miss in r["why"], r)
check("a Gain that names neither quality nor speed = dropped", v(GAIN.replace("Gain: speed, fewer lost runs", "Gain: nicer"))["verdict"] == "dropped")
check("a Measured line with no log, count or incident number = dropped", v(GAIN.replace("4 failed runs in the log", "it feels slow"))["verdict"] == "dropped")

# tiers, placed by the script from the facts, never from the filer's own word for the tier
r = v(GAIN); check("3+ times with target and check date = proven gain, accepted", (r["verdict"], r["tier"]) == ("accepted", "gain"), r)
r = v(GAIN.replace("Repeated: 4 times", "Repeated: 2 times")); check("twice only = nice to have, parked", (r["verdict"], r["tier"]) == ("parked", "nice"), r)
r = v(GAIN.replace("Target: 0 failed runs a day", "Target: better")); check("a target with no number = parked", r["verdict"] == "parked", r)
r = v(GAIN.replace("2099-01-01", "2001-01-01")); check("a check date in the past = parked", r["verdict"] == "parked", r)
r = v(GAIN.replace("2099-01-01", "soon")); check("no check date = parked", r["verdict"] == "parked", r)
r = v(BASE + "Stopper: no lane can start\n"); check("a stopper line with a measured sign = stopper, accepted", (r["verdict"], r["tier"]) == ("accepted", "stopper"), r)
r = v(BASE, labels=[*FAC, "P0"]); check("P0 = stopper", r["tier"] == "stopper", r)
r = v(BASE + "Tier: proven gain\n"); check("a self-declared tier is ignored", r["verdict"] == "parked", r)

# "there is none" is no stopper; a real one that starts with "no" stays one
for line in ("Stopper: none", "Stopper: no", "Stopper: No.", "- **Stopper:** n/a", "Stopper: none (a nice one)", "Stopper: nothing stands still", "Stopper: <what stands still>", "Stopper: -"):
    r = v(BASE + line + "\n", used=99); check(f"'{line}' = parked", (r["verdict"], r["tier"]) == ("parked", "nice"), r)
for line in ("Stopper: no lane can start", "Stopper: nothing can merge", "Stopper: no-one can deploy"):
    check(f"'{line}' = stopper", v(BASE + line + "\n")["tier"] == "stopper")

# the count is the number before times / x, not a date or an issue number
for val in ("since 2026-12-01, twice", "#5716 once", "#5716 times out", "3 lanes"):
    check(f"'Repeated: {val}' = parked", v(GAIN.replace("4 times", val))["verdict"] == "parked")
for val in ("3+ times", "5x", "seen 4 times this week"):
    check(f"'Repeated: {val}' = accepted", v(GAIN.replace("4 times", val))["verdict"] == "accepted")

# added complexity: a stopper is weighed too, `none` is no reason, `create` and the body count
TITLE = "Create an alarm for lanes"
check("a stopper that adds an alarm is weighed", v(BASE + "Stopper: main is stuck\n", title=TITLE)["verdict"] == "parked")
check("P0 is never held", v(BASE, title=TITLE, labels=[*FAC, "P0"])["verdict"] == "accepted")
check("'Why not remove: none' is no reason", v(GAIN + "Why not remove: none\n", title=TITLE)["verdict"] == "parked")
check("an addition named only in the body is seen", v(GAIN + "We will add a new alarm.\n")["verdict"] == "parked")
check("'do not add a setting' is no addition", v(GAIN + "Do not add a setting.\n")["verdict"] == "accepted")

# at most 5 a day; a stopper is counted but never parked
check("the 6th proven gain of the day is parked", v(GAIN, used=5)["verdict"] == "parked")
check("the 5th is accepted", v(GAIN, used=4)["verdict"] == "accepted")
check("a stopper over the cap still starts", v(BASE + "Stopper: main is stuck\n", used=9)["verdict"] == "accepted")

# added complexity is weighed, removing is preferred
for title in ("Add a new alarm for stale lanes", "New setting for the lane count", "Fix the broken stuck alarm", "The canary step is noisy"):
    r = v(GAIN, title=title); check(f"'{title}' without 'Why not remove' is parked", r["verdict"] == "parked" and "remove" in r["why"], r)
    check(f"'{title}' with 'Why not remove' is accepted", v(GAIN + "Why not remove: it is the only sign of a dead lane\n", title=title)["verdict"] == "accepted")
check("an `Adds:` line counts as added complexity", v(GAIN + "Adds: a new workflow step\n")["verdict"] == "parked")
check("`Adds: nothing` does not", v(GAIN + "Adds: nothing\n")["verdict"] == "accepted")
check("removing is preferred: a removal needs no extra line", v(GAIN, title="Remove the noisy canary alarm")["verdict"] == "accepted")

# not gated: owner orders, game tasks, machine creators, hands-off
for lab in ("owner-order", "owner-reported", "owner-now", "game", "area:game", "core", "needs-triage", "rolling-list"):
    check(f"{lab} is not gated", v("nothing", labels=[*FAC, lab]) is None, lab)
for who in ("owner", "alarm", "health", "canary", "main-red", "diagnosis", "groom", "groomer"):
    check(f"creator {who} is not gated", v("nothing", creator=who, labels=["area:factory", "creator:" + who]) is None, who)
for who in ("agent", "retro", "followup"):
    check(f"creator {who} is gated", v("nothing", creator=who)["verdict"] == "dropped", who)
check("every factory area is gated, not only area:factory", v("nothing", labels=["area:credit", "creator:agent"]) is not None)
check("a money task is never gated", v("nothing", labels=[*FAC, "money"], title="Paid API cap") is None)

# the weekly number
runs = TMP / "runs"
for verdict, age in (("accepted", 1), ("accepted", 2), ("parked", 3), ("dropped", 6), ("dropped", 8)):
    VG.record(verdict, "x", now=NOW - age * 86400, runs=runs)
check("weekly: the last 7 days counted by verdict", VG.weekly_line(now=NOW, runs=runs) == "VALUE GATE (7 days): accepted 2, parked 1, dropped 1", VG.weekly_line(now=NOW, runs=runs))
check("weekly: nothing recorded = zeros", VG.weekly_line(now=NOW, runs=TMP / "empty").endswith("accepted 0, parked 0, dropped 0"))

# ---------- the real path: tools/file.py
os.environ["HYGIENE_INTAKE_RULES"] = "off"; os.environ["HYGIENE_INTAKE_CAP"] = "off"; os.environ.pop("HYGIENE_VALUE_GATE", None)
F.queue = lambda payload, wait: ""
F.eta_line = lambda n: f"#{n}: no data (test) -> no time given"      # the owner order's ETA reads GitHub
VG.runs_dir = lambda: TMP / "file"
def run_file(body, title="Lanes restart twice", pool=(), extra=()):
    calls = []
    def g(args, **kw):
        calls.append(list(args)); a = " ".join(args)
        out = json.dumps({"number": 56, "html_url": "https://x/issues/56"}) if "POST" in args else ("[]" if "rolling-list" in a else json.dumps(list(pool)))
        return subprocess.CompletedProcess(args, 0, out, "")
    F.gh = g
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
        rc = F.main(["issue", "--title", title, "--body", body + "\n## Acceptance\n- [ ] it works", "--area", "factory", "--label", "P2", "--wait", *extra])
    return rc, [c for c in calls if "POST" in c], out.getvalue() + err.getvalue()

check("the flag lands on", hygiene_flags.FLAGS.get("value-gate") == "on")
rc, posts, txt = run_file("no value here")
check("file.py: dropped = exit 2, nothing written, the lines are named", rc == 2 and not posts and "Problem" in txt, (rc, posts, txt))
rc, posts, txt = run_file(BASE)
check("file.py: parked = a line on the rolling list, no task", rc == 0 and len(posts) == 1 and "title=Rolling list: agent" in posts[0] and "labels[]=rolling-list" in posts[0]
      and "labels[]=ready-for-agent" not in posts[0] and "parked" in txt, (rc, posts, txt))
rc, posts, txt = run_file(GAIN)
check("file.py: accepted = filed with its tier label", rc == 0 and "labels[]=value:gain" in posts[-1], (rc, posts, txt))
check("file.py: each verdict is counted", VG.weekly_line(runs=TMP / "file") == "VALUE GATE (7 days): accepted 1, parked 1, dropped 1", VG.weekly_line(runs=TMP / "file"))
today = __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())
five = [{"number": i, "title": f"t{i}", "state": "open", "created_at": today, "labels": [{"name": "value:gain"}]} for i in range(1, 6)]
rc, posts, txt = run_file(GAIN, title="Another slow run", pool=five)
check("file.py: 5 accepted today on GitHub (another machine) = the next is parked", rc == 0 and "title=Rolling list: agent" in posts[0], (rc, posts, txt))
rc, posts, txt = run_file("no value here", title="Owner wants it", extra=("--owner-order", "C", "--quote", "do it"))
check("file.py: an owner order is not gated", any("labels[]=owner-order" in p for p in posts), (rc, posts, txt))
import intake_cap
_real = intake_cap.gh_append_line
intake_cap.gh_append_line = lambda repo, run: (lambda creator, line: None)
rc, posts, txt = run_file(BASE, title="List is unwritable", extra=("--label", "ready-for-agent"))
intake_cap.gh_append_line = _real
check("file.py: a parked task whose list cannot be written is filed not ready, never lost", rc == 0 and len(posts) == 1 and "title=List is unwritable" in posts[0] and "labels[]=ready-for-agent" not in posts[0], (rc, posts, txt))
n = len(VG._events(TMP / "file"))
os.environ["HYGIENE_INTAKE_RULES"] = "on"
rc, posts, txt = run_file(GAIN, title="Refused by stage one")
check("file.py: a task stage 1 refuses is not counted as accepted", rc == 2 and not posts and len(VG._events(TMP / "file")) == n, (rc, posts, txt))
rc, posts, txt = run_file(GAIN + "If never done: runs keep failing\n", title="Stage one keeps the tier label")
check("file.py: the tier label survives the stage 1 re-plan", rc == 0 and "labels[]=value:gain" in posts[-1], (rc, posts, txt))
os.environ["HYGIENE_INTAKE_RULES"] = "off"
n = len(VG._events(TMP / "file"))
rc, posts, txt = run_file(BASE, title="Dry run", extra=("--dry-run",))
check("file.py: a dry run writes and counts nothing, and still reports", rc == 0 and not posts and '"id": "dry-' in txt and len(VG._events(TMP / "file")) == n, (rc, txt))
os.environ["HYGIENE_VALUE_GATE"] = "off"
rc, posts, txt = run_file("Measured: 3 runs failed", title="Flag off case")
check("file.py: switch off = filed as before", rc == 0 and posts and not any("value:" in x for x in posts[-1]), (rc, posts, txt))

# the other filers of factory splits are not dropped by the gate
import split_plan, run_cap
seen = []
split_plan.subprocess.run = lambda cmd, **kw: (seen.append(cmd), subprocess.CompletedProcess(cmd, 0, "https://x/issues/7", ""))[1]
split_plan._file_via_tool("part", "body")
check("split_plan files its parts as creator groomer (a part of an accepted task is not a new one)", "--creator" in seen[0] and seen[0][seen[0].index("--creator") + 1] == "groomer", seen)
import usage_review
check("the usage review files with an ungated creator and an Acceptance heading", "--creator health" in usage_review.PROMPT and "## Acceptance" in usage_review.PROMPT and "health" not in VG.GATED_CREATORS)
check("the run-cap planner is told the same", "--creator groomer" in run_cap._prompt(5, 6, "4 runs"))

# the nightly report carries the weekly number
import nightly
check("nightly calls the weekly line", "value_gate.weekly_line" in (HERE / "nightly.py").read_text(encoding="utf-8"))

print(f"{len(fails)} failed"); sys.exit(1 if fails else 0)

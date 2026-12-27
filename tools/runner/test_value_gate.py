"""#5716 value gate for tasks the factory opens itself. Run: python3 tools/runner/test_value_gate.py
No gh, no model, no owner channel (OREN_TEST); fixture data only."""
import contextlib, io, json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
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

# #5712: the verdict sets the rung of the ladder (#5720) with the labels that exist
import express_cap, prio_ladder as PL, runner as R
VG.runs_dir = lambda: TMP / "rungs"      # its own day count
def filed(body, title, *extra, unwritable=False):
    """File one task on the real path -> (labels, body) of the created issue."""
    if unwritable: intake_cap.gh_append_line = lambda repo, run: (lambda creator, line: None)
    try: rc, posts, txt = run_file(body, title=title, extra=extra)
    finally: intake_cap.gh_append_line = _real
    post = next((c for c in posts if f"title={title}" in c), [])
    if not post: print(txt)
    return [x[9:] for x in post if x.startswith("labels[]=")], next((x[5:] for x in post if x.startswith("body=")), "")
P_OF = lambda labels: [l for l in labels if l in ("P0", "P1", "P2", "P3")]
READY = ("--label", "ready-for-agent")
STOP = BASE + "Stopper: no lane can start\n"
stop, stop_body = filed(STOP, "Lanes cannot start", *READY)
check("rung: a stopper gets showstopper and the Reason line the express cap needs", "showstopper" in stop and PL.rung_of(stop) == 1 and express_cap.reason_of(stop_body) == "no lane can start", (stop, stop_body))
got, body = filed(STOP + "Reason: my own words\n", "Lanes cannot start again", *READY)
check("rung: a Reason line the filer wrote is kept, not doubled", express_cap.reason_of(body) == "my own words" and body.count("Reason:") == 1, body)
got, body = filed(BASE, "Main is broken", "--label", "P0")
check("rung: a P0 stopper is on rung 1 already: no second mark", PL.rung_of(got) == 1 and "P0" in got and "showstopper" not in got and "Reason:" not in body, (got, body))
gain, _ = filed(GAIN, "Lanes restart too often", *READY)
check("rung: a proven gain keeps its P2", P_OF(gain) == ["P2"] and PL.rung_of(gain) == 4, gain)
nice, _ = filed(BASE, "A nicer log line", *READY, unwritable=True)
check("rung: no measurable target = P3, never P1 / P2", P_OF(nice) == ["P3"] and PL.rung_of(nice) == 5, nice)
got, _ = filed(BASE, "A nicer page", "--label", "showstopper", "--label", "P1", unwritable=True)
check("rung: a showstopper or P1 the filer gave to a nice to have is taken off", P_OF(got) == ["P3"] and PL.rung_of(got) == 5, got)
for given, want in ((["P1"], ["P1"]), (["P2"], ["P2"]), (["P3"], ["P2"]), ([], ["P2"]), (["showstopper", "P1"], ["P1"])):
    check(f"rung: a gain filed with {given} ends with {want}", VG.rung_labels([*given, "pack"], "gain", "Slow lanes") == ["pack", *want], VG.rung_labels([*given, "pack"], "gain", "Slow lanes"))
check("rung: a gain with no P-level that is a bug = P1", "P1" in VG.rung_labels(["bug"], "gain", "Slow lanes"))
os.environ["HYGIENE_INTAKE_RULES"] = "on"
got, body = filed(STOP + "If never done: nothing runs at night, and every order of the evening waits until the morning pass, when someone looks\n", "No lane starts at night", *READY)
check("rung: showstopper and Reason survive the stage 1 re-plan", "showstopper" in got and express_cap.reason_of(body) == "no lane can start", (got, body))
os.environ["HYGIENE_INTAKE_RULES"] = "off"

# the docs say the same rung per kind, and FLOW.md names the real factory cap
import re, localcfg
ROOT = HERE.parents[1]
triage = (ROOT / "docs/agents/triage-labels.md").read_text(encoding="utf-8"); flow = (ROOT / "FLOW.md").read_text(encoding="utf-8")
for kind, words in (("Stopper", ("rung 1", "`showstopper`", "`Reason:`")), ("Proven gain", ("rung 4", "`P1`", "`P2`")), ("Nice to have", ("rung 5", "`P3`"))):
    line = next((l for l in triage.split("\n") if l.startswith(f"- **{kind}**")), "")
    check(f"triage doc: {kind} names its rung", all(w in line for w in words), line)
check("FLOW.md: the rung of each kind of agent-opened factory task", "stopper = rung 1, proven gain = rung 4, nice to have = rung 5" in flow)
cap = re.search(r"`factory_max_pct` % \(config\.toml, (\d+)", flow)
check("FLOW.md: the real factory cap", bool(cap) and int(cap[1]) == localcfg.load(HERE)["factory_max_pct"], cap)

# one task of each kind against an owner order; the nice one is made ready by hand, so only its rung keeps it back
order, _ = filed("no value here", "The owner asks", "--owner-order", "C", "--quote", "do it")
def issue(n, labels): return {"number": n, "title": f"t{n}", "body": "", "state": "OPEN", "createdAt": f"2026-12-0{n}T00:00:00Z", "labels": sorted({*labels, "ready-for-agent"})}
R.RUNS = TMP / "runs"
pool = [issue(1, nice), issue(2, gain), issue(3, order), issue(4, stop)]       # the oldest has the lowest rung, so age cannot fake the order
check("start order: stopper, owner order, proven gain; nice to have never starts", R.queue_order(pool) == [4, 3, 2], R.queue_order(pool))
VG.runs_dir = lambda: TMP / "file"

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

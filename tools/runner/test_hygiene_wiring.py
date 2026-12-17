"""#4344 part 2D: the wiring. Run: python3 tools/runner/test_hygiene_wiring.py
runner.py carries hook calls and prompt lines only (under 60 lines); the done lines, the severity lines and the flag holds are present and switched off; the config
values of design section 13 rows 11 and 12 are set; the three stats events exist; the HYGIENE line shows the skeptic."""
import json, os, re, sys, tempfile
RUNS = tempfile.mkdtemp(prefix="runs-test-")
os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import runner as R, hygiene_hooks as HH, hygiene_flags as HF, skeptic as SK, world_map as WM

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

src = (HERE / "runner.py").read_text(encoding="utf-8").splitlines()
mine = [l for l in src if "#4344" in l]
check("runner.py: fewer than 60 lines carry the #4344 hooks", 0 < len(mine) < 60, len(mine))
check("runner.py: every #4344 line is a hook call or a prompt line (it calls hygiene_hooks, no logic of its own)", all("HH." in l or "hygiene_hooks" in l or "HH" in l for l in mine), [l for l in mine if "hygiene_hooks" not in l and "HH" not in l])
check("runner.py: the hook that can refuse a start is the one start-refusal entry", sum('REFUSED[n] = "start-gate"' in l for l in src) == 1)
check("runner.py holds no model call of the skeptic", not any("skeptic" in l and "claude" in l for l in src))

# the switches land off or log: nothing changes until the orchestrator switches a part on
check("done lines land off", HF.FLAGS["done-lines"] == "off")
check("severity lines land off", HF.FLAGS["severity-levels"] == "off")
check("flag holds land off", HF.FLAGS["flag-holds"] == "off")
check("the skeptic lands off, the gate lands in log mode", HF.FLAGS["skeptic"] == "off" and HF.FLAGS["start-gate"] == "log")
check("the lines are present in the module", all(x in HH.DONE_WORKER + HH.DONE_REVIEW + HH.SEVERITY for x in ("Done line", "S5 nit", "no round 3")))

# config rows 11 and 12 of section 13
check("row 12: the canary runs once a day", R.CFG.get("canary_minutes") == 1440, R.CFG.get("canary_minutes"))
check("row 11: one polish list per lane per week", R.CFG.get("polish_list_days") == 7, R.CFG.get("polish_list_days"))
import parked, canary
check("parked reads the config value", parked.WEEK_S == 7 * 86400 and canary.GAP_MIN == 1440)

# prompts: nothing changes while the gate is not on; on, both worker prompts carry step 0
base_local = R.worker_prompt(77, "pack", labels=["pack"])
base_cloud = R.remote_worker_prompt(77, "pack", labels=["pack"])
check("not on: no step 0 in either prompt", "Step 0" not in base_local and "Step 0" not in base_cloud)
os.environ["HYGIENE_START_GATE"] = "on"
for name, p in (("local", R.worker_prompt(77, "pack", labels=["pack"])), ("cloud", R.remote_worker_prompt(77, "pack", labels=["pack"]))):
    check(f"{name} worker prompt: three questions, NOT-NEEDED, NEEDS-UPDATE, SCOPE", all(w in p for w in ("still there on main", "already done, or in an open PR", "built as written", "RESULT: NOT-NEEDED", "RESULT: NEEDS-UPDATE", "SCOPE: skipped")), name)
check("the reviewer prompt carries the SCOPE rule", "SCOPE: skipped" in R.review_prompt(77, 5) and "SCOPE: skipped" in R.remote_review_prompt(77, 5))
os.environ.pop("HYGIENE_START_GATE")
check("off again: the review prompt is as before", "SCOPE: skipped" not in R.review_prompt(77, 5))
os.environ["HYGIENE_DONE_LINES"] = "on"; os.environ["HYGIENE_SEVERITY_LEVELS"] = "on"
check("done and severity lines reach the prompts when switched on", "Done line" in R.worker_prompt(77, "pack", labels=["pack"]) and "Done line" in R.review_prompt(77, 5) and "S1 blocker" in R.remote_review_prompt(77, 5))
os.environ.pop("HYGIENE_DONE_LINES"); os.environ.pop("HYGIENE_SEVERITY_LEVELS")

# the refusal list: a start-gate refusal gets its own reason code
import reason
check("reason code START-GATE", reason.classify({"lanes": 3}, 1, {5: "start-gate"}, [], "", "", "", False, False, busy=0)["code"] == "START-GATE")

# the HYGIENE line shows the skeptic: calls, tokens, pass and flag counts, flags on owner tasks
os.environ["HYGIENE_SKEPTIC"] = "on"
now = 1_800_000_000
(Path(RUNS) / SK.LOG).write_text("\n".join(json.dumps(d) for d in (
    {"ts": now - 60, "call": True, "n": 2, "ok": True, "secs": 4.0, "owner": False},
    {"ts": now - 60, "issue": 1, "group": "ordinary", "result": "PASS", "code": "", "text": "ok", "fp": "a"},
    {"ts": now - 60, "issue": 2, "group": "owner", "result": "FLAG", "code": "Q2", "text": "x", "fp": "b"})) + "\n")
nums = {"headline": {"open": 1, "first_review_pass": 50, "tokens_after_first_fix": 10, "started_closed": 0, "waiting_on_blocker": 0, "blocked_over_2h": 0, "fix2": 0, "machine_per_day": 1}, "waste": {}}
line = WM.line(nums) + WM._gate_note(now, Path(RUNS))
check("the HYGIENE line carries the skeptic numbers", line.startswith("HYGIENE:") and "skeptic" in line and "1 calls" in line and "1 pass" in line and "1 flag" in line and "1 flags on owner tasks" in line, line)
os.environ.pop("HYGIENE_SKEPTIC")

# stats events: the three events are written through stat() with their names, and stats.compute ignores them
import stats
ev = [{"ts": 1, "issue": 5, "event": "start"}, {"ts": 2, "issue": 5, "event": "skip_start"}, {"ts": 3, "issue": 5, "event": "not_needed"}, {"ts": 4, "issue": 5, "event": "needs_update"}]
check("stats.compute reads the new events without failing", stats.compute(ev, 10)["issues"][0]["issue"] == 5)
logged = []
HH.IO.clear(); HH.IO.update({"runs": RUNS, "gh": lambda *a, **k: (0, ""), "stat": lambda n, lane, event, **k: logged.append(event), "set_labels": lambda *a, **k: True, "tell": lambda t: None,
                              "root": lambda: Path(RUNS), "log": lambda t: None, "merged": lambda k: True, "close_windows": lambda n: None})
os.environ["HYGIENE_START_GATE"] = "on"
o = {"number": 5, "title": "Follow-up: x", "body": "", "labels": ["creator:followup", "pack"]}
HH.worker_result(o, "RESULT: NOT-NEEDED PR #9 merged"); HH.worker_result({**o, "number": 6}, "RESULT: NEEDS-UPDATE a b")
check("not_needed and needs_update events are written", "not_needed" in logged and "needs_update" in logged, logged)
check("the skip_start event name is used by the gate", "skip_start" in (HERE / "hygiene_hooks.py").read_text(encoding="utf-8"))
os.environ.pop("HYGIENE_START_GATE")

# the watchdog has the skeptic step, frozen-aware, and calls nothing in the owner channel
w = (HERE / "watchdog.py").read_text(encoding="utf-8")
check("watchdog: a skeptic_tick step, listed and frozen-aware", w.count('("skeptic_tick", skeptic_tick)') == 1 and w.count('"skeptic_tick"') >= 2)

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")

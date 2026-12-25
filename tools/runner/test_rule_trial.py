"""#5907: the monthly "is this rule still needed" trial. Run: python3 tools/runner/test_rule_trial.py"""
import json, os, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for k in [k for k in os.environ if k.startswith("HYGIENE_")]: del os.environ[k]
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="rule-trial-runs-")
import hygiene_flags as HF, rule_trial as T

DAY, H = 86400, 3600
NOW = 1_800_000_000.0

def tmp(): return Path(tempfile.mkdtemp(prefix="rule-trial-"))
def put(d, name, rows): (d / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

# ---- 1. the list: every hygiene flag and every true/false switch of config.toml, with its acts of the last 30 days
d = tmp()
put(d, "groom_log.jsonl", [{"ts": NOW - DAY, "source": "parked", "why": "batch: struck closed member(s) #1"},
                           {"ts": NOW - DAY, "source": "parked", "why": "batch with no open member closed"},
                           {"ts": NOW - DAY, "source": "parked", "why": "twin polish list merged into #2"},
                           {"ts": NOW - 31 * DAY, "source": "crash_issue", "why": "old"},
                           {"ts": NOW - DAY, "immune": 5}])
put(d, "stats.jsonl", [{"ts": NOW - DAY, "event": "review_skip", "issue": 1}])
HF.acted("measured", now=NOW - DAY, runs=d)
rows = {r["name"]: r for r in T.listing(d, NOW, {"review_cut": True, "pregen": False, "credit_cap": {"enabled": True}, "poll": 5})}
assert set(HF.FLAGS) - set(T.UNWIRED) <= set(rows), "every hygiene flag is listed"
assert {"review_cut", "credit_cap.enabled"} <= set(rows) and "poll" not in rows, "config switches (true/false) are listed, numbers are not"
assert (rows["batch"]["acted"], rows["polish"]["acted"], rows["bug-reports"]["acted"]) == (2, 1, 0), rows
assert rows["measured"]["acted"] == 1 and rows["review_cut"]["acted"] == 1, rows
assert "pregen" not in rows and "marking" not in rows, "a plain setting and a flag no code reads are not rules"
rows["x.new"] = {r["name"]: r for r in T.listing(d, NOW, {"x": {"new": False}})}["x.new"]
assert rows["x.new"]["acted"] is None, "no trace = not recorded, never 0, also when off"
assert "not recorded" in T.text(rows.values()) and "batch" in T.text(rows.values())

# 1a. a rule counted through rule_acts.jsonl: unknown (not 0) until the trace covers the 30 days
def one(d, name): return {r["name"]: r for r in T.listing(d, NOW, {})}[name]["acted"]
d = tmp()
assert one(d, "canary") == "unknown", "no trace file yet"
HF.acted("measured", now=NOW - DAY, runs=d)
assert (one(d, "canary"), one(d, "measured")) == ("unknown", 1) and "| unknown |" in T.text(T.listing(d, NOW, {}))
d = tmp(); HF.acted("measured", now=NOW - 31 * DAY, runs=d)
assert (one(d, "canary"), one(d, "measured")) == (0, 0), "the trace covers the 30 days: 0 is a real count"

# 1b. the real config: every listed rule has a count (on or off), and every name counted through rule_acts.jsonl is really recorded by some code
import localcfg, re
missing = [r["name"] for r in T.listing(tmp(), NOW, localcfg.load()) if r["acted"] is None]
assert not missing, f"not recorded (call hygiene_flags.acted() where the rule acts, or name a plain setting in rule_trial.SETTINGS): {missing}"
code = "".join(p.read_text(encoding="utf-8") for p in [*HERE.glob("*.py"), HERE.parent / "file.py"] if not p.name.startswith("test_") and p.name != "rule_trial.py")
called = set(re.findall(r"""acted(?:['"]\))?\(['"]([\w.-]+)['"]""", code))
for rules in re.findall(r"for rule, \w+ in \((.*)\):", code): called |= set(re.findall(r'"([\w-]+)"', rules))
assert set(T.RECORDED) <= called, f"listed as recorded, but no code records it: {sorted(set(T.RECORDED) - called)}"
d = tmp(); HF.acted("canary", runs=d, key=1); HF.acted("canary", runs=d, key=1); HF.acted("canary", runs=d, key=2)
assert len((d / HF.ACTS).read_text(encoding="utf-8").splitlines()) == 2, "one case counts once"

# ---- 2. never on trial: only the named low-risk rules; nothing of privacy, secrets, money, merge gate, guard, kid safety
assert set(T.LOW_RISK) == {"batch", "polish", "bug-reports"}, "a new candidate needs a review of the never-on-trial rule"
assert set(T.LOW_RISK) <= set(HF.FLAGS) and all(HF.FLAGS[n] == "on" for n in T.LOW_RISK)
assert not set(T.LOW_RISK) & {"main-red", "canary", "loop-gate", "measured", "value-gate", "intake-cap", "start-gate", "marking", "owner-rules", "groom", "health", "diagnosis"}

# ---- 3. the trial: one low-risk rule off for 7 days, the least acting one first; once a month
def ev(lo, hi, merges, fixes=0, passes=10, escapes=0):
    out, step = [], (hi - lo) / (merges + 1)
    for i in range(merges):
        t, n = lo + i * step, int(lo) % 100000 * 1000 + i
        out.append({"ts": t, "event": "merged", "issue": n})
        if i < escapes: out.append({"ts": t + H, "event": "start", "issue": n})
    out += [{"ts": lo + 1, "event": "review_fix", "issue": -1}] * fixes + [{"ts": lo + 1, "event": "review_pass", "issue": -1}] * passes
    return out

def run(d, now, events, filed=None, fail=False):
    said = []
    def file_task(title, body):
        if filed is not None: filed.append((title, body))
        return not fail
    put(d, "stats.jsonl", events)
    T.tick(now, d, file_task, said.append)
    return said

def flags(d):
    try: return json.loads((d / "hygiene_flags.json").read_text(encoding="utf-8"))
    except OSError: return {}
def st(name, d, now): return HF.state(name, d / "hygiene_flags.json", now=now)

base = ev(NOW - 7 * DAY, NOW, 70, fixes=2, passes=8)
d = tmp()
put(d, "groom_log.jsonl", [{"ts": NOW - DAY, "source": s, "why": w} for s, w in (("parked", "batch: x"), ("parked", "twin polish"), ("diagnosis_rule", "x"))])
said = run(d, NOW, base)
assert st("bug-reports", d, NOW + H) == "off", "the rule that acted least goes off"
assert [n for n in T.LOW_RISK if st(n, d, NOW + H) == "off"] == ["bug-reports"], "ONE rule"
assert said and "bug-reports" in said[0]
assert st("bug-reports", d, NOW + 7 * DAY + 1) == "on", "it goes back on by itself, even with no watchdog"
assert not run(d, NOW + 3 * DAY, base), "nothing happens in the middle of the 7 days"

# 3a. not worse -> a task to delete the code, and the rule stays off
good = base + ev(NOW, NOW + 7 * DAY, 70, fixes=2, passes=8)
filed = []
said = run(d, NOW + 7 * DAY, good, filed)
assert len(filed) == 1 and "bug-reports" in filed[0][0] and "## Acceptance" in filed[0][1], filed
assert st("bug-reports", d, NOW + 30 * DAY) == "off" and "delete" in said[0].lower()
assert not run(d, NOW + 8 * DAY, good, filed) and len(filed) == 1, "the same month: no second trial"
said = run(d, NOW + 40 * DAY, ev(NOW + 33 * DAY, NOW + 40 * DAY, 70))
assert said and st("batch", d, NOW + 40 * DAY + H) == "off", ("the next month takes another rule", said, flags(d))

# 3a2. a switch somebody sets while the task is being filed is kept
d = tmp(); run(d, NOW, base); put(d, "stats.jsonl", good)
def slow(title, body): (d / "hygiene_flags.json").write_text(json.dumps({**flags(d), "groom": "shadow"}), encoding="utf-8"); return True
T.tick(NOW + 7 * DAY, d, slow, lambda s: None)
assert flags(d).get("groom") == "shadow" and "_trial" not in flags(d), flags(d)

# 3b. each measure on its own puts the rule back
for name, after in (("fix rate", dict(merges=70, fixes=5, passes=5)), ("escapes", dict(merges=70, fixes=2, passes=8, escapes=20)),
                    ("merges per hour", dict(merges=30, fixes=2, passes=8)), ("not enough data", dict(merges=0, fixes=0, passes=0))):
    d = tmp(); run(d, NOW, base); rule = [n for n in T.LOW_RISK if st(n, d, NOW + H) == "off"][0]
    filed = []
    said = run(d, NOW + 7 * DAY, base + ev(NOW, NOW + 7 * DAY, **after), filed)
    assert not filed and st(rule, d, NOW + 7 * DAY + 1) == "on" and name in said[0], (name, said)

# 3c. a task that cannot be filed: the rule is on meanwhile, the next tick files it
d = tmp(); run(d, NOW, base); filed = []
assert not run(d, NOW + 7 * DAY, good, filed, fail=True) and st("batch", d, NOW + 7 * DAY + 1) == "on"
run(d, NOW + 7 * DAY + H, good, filed)
rule = filed[-1][0]
assert len(filed) == 2 and [n for n in T.LOW_RISK if st(n, d, NOW + 30 * DAY) == "off" and n in rule], filed

# 3d. a rule somebody set by hand is not tried, and a hand setting during a trial wins and ends it
d = tmp(); (d / "hygiene_flags.json").write_text(json.dumps({n: "on" for n in T.LOW_RISK if n != "polish"}), encoding="utf-8")
run(d, NOW, base); assert st("polish", d, NOW + H) == "off"
(d / "hygiene_flags.json").write_text(json.dumps({**flags(d), "polish": "on"}), encoding="utf-8")
assert st("polish", d, NOW + H) == "on"
filed = []; run(d, NOW + 7 * DAY, good, filed); assert not filed and st("polish", d, NOW + 30 * DAY) == "on"
d = tmp(); (d / "hygiene_flags.json").write_text("not json", encoding="utf-8")
assert not run(d, NOW, base) and (d / "hygiene_flags.json").read_text(encoding="utf-8") == "not json", "an unreadable flags file is left alone"

# ---- 4. the real path: the watchdog tick calls it, and it has a D1 budget line
import watchdog as W
assert "rule_trial_tick" in [n for n, _ in W._tail_steps()]
assert json.loads((HERE / "d1_budget.json").read_text(encoding="utf-8"))["steps"]["rule_trial_tick"] == 0
print("ok")

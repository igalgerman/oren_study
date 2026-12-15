#!/usr/bin/env python3
"""#4081 agent alarm names shown to the owner are Hebrew: every rule the code raises has a Hebrew name; an unknown rule reads generic Hebrew, never the English key."""
import os, re, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import alarm_names as AN

LATIN = re.compile(r"[A-Za-z]")
# 1. every literal rule that the code raises (alarm("RULE", ... / raise_alarm("RULE", ...) has a Hebrew entry (an automatic walk: it fails with the LIST of rules that break the rule)
rules = set()
for f in sorted((HERE.parent).rglob("*.py")):
    if f.name.startswith("test_") or f.name == "alarm_names.py": continue
    for m in re.finditer(r"\b(?:raise_alarm|alarm)\(\s*\"([A-Za-z][A-Za-z0-9_-]*)\"", f.read_text(encoding="utf-8", errors="replace")): rules.add(m.group(1))
rules.discard("X")      # a placeholder used in a docstring example
assert len(rules) > 40, f"the walk found only {len(rules)} rules: the pattern is broken"
missing = sorted(r for r in rules if AN.name_he(r) == AN.GENERIC)
assert not missing, "alarm rules with no Hebrew name in tools/runner/alarm_names.py: " + ", ".join(missing)
# 2. every name is Hebrew only (digits and # allowed), and no name hides the English key
for k, v in AN.RULE_HE.items():
    assert not LATIN.search(v.replace("GitHub", "").replace("GraphQL", "").replace("API", "")), (k, v)
    assert re.search(r"[א-ת]", v), (k, v)
# 3. the shape: the subject is kept only as a plain number; a window name or a long text never shows
assert AN.name_he("STUCK|issue-77") == AN.RULE_HE["STUCK"], "a window name is dropped"
assert AN.name_he("GOAL|#4081") == AN.RULE_HE["GOAL"] + " #4081"
assert AN.name_he("USAGE-OVERUSE|week") == AN.RULE_HE["USAGE-OVERUSE"]
assert AN.name_he("USAGE-SOMETHING-NEW|x") == AN.RULE_HE["USAGE-"], "a new USAGE-* rule reads as usage"
assert AN.name_he("a-rule-nobody-named|x") == AN.GENERIC and AN.name_he("") == AN.GENERIC and AN.name_he(None) == AN.GENERIC
assert not LATIN.search(AN.GENERIC)
# 4. the board hands the owner the Hebrew name, never the key
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import board as BD, tempfile, json
runs = Path(tempfile.mkdtemp()); NOW = 1_800_000_000
(runs / "journal_state.json").write_text(json.dumps({"incidents": {"STARVE|nowork": {"kind": "alarm", "opened": NOW - 600, "last": NOW - 100, "owner": "orchestrator"},
                                                                    "BRAND-NEW-RULE|x": {"kind": "alarm", "opened": NOW - 600, "last": NOW - 100, "owner": "orchestrator"}}}), encoding="utf-8")
a = BD._agent_alarms(runs, NOW)
assert a["count"] == 2 and sorted(i["name"] for i in a["items"]) == sorted([AN.RULE_HE["STARVE"], AN.GENERIC]), a
assert not any(LATIN.search(i["name"]) for i in a["items"]), a
print("ok: alarm_names")

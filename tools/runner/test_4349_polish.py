"""#4349 polish list, first batch: the testable notes. Run: python3 tools/runner/test_4349_polish.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
from pathlib import Path
import runner as R, mergegap as MG, actions_health as AH, alarm_names as AN

H = "c" * 40
# --- PR #4188, #5299: the cap-refused alarm says no owner card is made, when the head is asked again, and the faster way (a raised cap and a push)
row = {"pr": 7, "n": 5, "sha": H, "held": "tier-r", "untested": False, "since": 1.0, "body": "Fixes #5", "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False}
told = []
MG.tier_r_step([dict(row)], {}, lambda k: (0, ""), lambda rule, subj, text: told.append(text), 2_000_000_000.0, card=lambda r: "", gate=lambda r: "closed",
               rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "", first=lambda r: "slack-notify", stuck=lambda r: "refused", approved=lambda r: False)
t = next((x for x in told if "#4004" in x), "")
assert "no owner card" in t and "asked again after 6 h" in t and "raise the cap for the issue and push" in t, told

# --- PR #4188: a non-cap start failure is named in the wait text (not only in the log)
R.MERGE_OK = lambda *a: "closed"; R.BEHIND_BY = lambda pr, sha: 0
R.model_gate_cleared = lambda *a: False
R.APPROVER_STUCK = lambda *a: ""
R.approver_silent_step = lambda pr, sha, issues, stuck, d, log=None: stuck
R._approver_code = lambda pr, head, issues: ""                       # no running approver for this head
R.APPROVER_ASK = lambda pr, sha, issues, d, log=None: R._approver_note(pr, sha, issues, log, "the start was refused: week brake") and False
R.MERGE_OK_POST = lambda *a, **k: None
try: R.model_gate_wait(50, H, {"title": "t", "labels": []}, [50]); raise SystemExit("must wait")
except R.MergeOkWaiting as e: assert "week brake" in str(e), str(e)

# --- PR #4278: the ACTIONS-DOWN name does not claim the whole test system is down (one head can raise it)
assert AN.RULE_HE["ACTIONS-DOWN"] and "לא עונה" not in AN.RULE_HE["ACTIONS-DOWN"], AN.RULE_HE["ACTIONS-DOWN"]

# --- PR #4278: the told heads survive a watchdog restart
runs = Path(tempfile.mkdtemp(prefix="ah-"))
told = AH.load_told(runs); assert told == set()
assert AH.new_heads([4], {"4": "aaa"}, told) == [4]; AH.save_told(told, runs)
again = AH.load_told(runs)                                            # a new process: reads the file
assert AH.new_heads([4], {"4": "aaa"}, again) == [], "same head: no second alarm after a restart"
assert AH.new_heads([4], {"4": "bbb"}, again) == [4], "a new head still alarms"
(runs / "actions_told.json").write_text("not json"); assert AH.load_told(runs) == set(), "a torn file never raises"

# --- PR #4333: the inspector template keeps the dropped lines and stays under its size cap
tpl = (Path(__file__).resolve().parents[2] / "docs/roles/INSPECTOR_HANDOFF.template.md").read_text(encoding="utf-8")
assert "Open over 10 min = alarm to the orchestrator" in tpl and "Off switch: revert this section" in tpl and "never as an empty promise" in tpl
assert len(tpl) <= 5000, len(tpl)
print("test_4349_polish: ok")

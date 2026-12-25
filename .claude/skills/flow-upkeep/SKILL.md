---
name: flow-upkeep
description: Upkeep rules moved out of FLOW.md: owner scripts and owner steps (#1667, #3972), backlog upkeep (#3293), state file formats (#2488). Use when you add or change a state file, an owner script, an owner-action line or backlog_upkeep.py.
---
# flow-upkeep (moved from FLOW.md, #4909; text unchanged)

## Owner scripts and owner steps (#1667, #3972)
Agents run owner scripts themselves (`tools/runner/script_gate.py`) wherever the hard stops allow; what stays his is ONE ready command, never manual steps. A merged PR that leaves a step only he can do needs a line `OWNER-ACTION: <step>` or the label `owner-action`, plus `OWNER-KEEP: <kind>` (#5668). Details: `docs/agents/owner-apply.md`.

Usage deep dives (#1336): only the daily report line (`usage_report.py`, a script, no model); deeper looks only on a governor issue, on Sonnet; owner work never limited. Off: revert this.

## Backlog upkeep (#3293)
- The watchdog runs `tools/runner/backlog_upkeep.py` once a day (07:00, no model): needs-triage > 1 h goes to the inbox; an open issue is closed with a comment only on evidence (a PR merged > 24 h ago with `Fixes #n`, or an exact duplicate title), never an owner-order / owner-decision / ready-for-human / in-progress / core / game / `area:game` issue, never one `task_class.classify` calls hands-off or owner, never one an undo made immune (#5704); each close first writes a snapshot line to `.runs/groom_log.jsonl` (no line = no close), undo: `python3 tools/runner/groom_apply.py undo <n>`; ready work below 2 per lane goes to the orchestrator as a note; one `BACKLOG UPKEEP:` line in watchdog.log; no run for 26 h = alarm `BACKLOG-UPKEEP-IDLE`. State: `upkeep_*` keys in `nightly.state.json`. Test: `tools/runner/test_backlog_upkeep.py`. AI groomer: #4345.

## State files (#2488)
- A change of a state file format (anything under `.runs`, e.g. `gh_limited.json`) must keep reading the old format: add the old shape as a fixture in `tools/runner/testdata/state/<name>` and keep its case in `tools/runner/test_state_formats.py` green. A new state file needs a fixture and a case there, or the test fails with its name (#2304).
- Before every push the push guard (`GIT_PUSH`) runs `tools/pre_push_rules.py` when the diff touches `tools/`, `docs/` or a root `.md` (#2027, #3985): the repo-rule tests a PR's own CI fails most (its list `RULE_TESTS`: state files without a fixture, size caps, hard-coded repo names, the runner.py line ceiling and more). A new repo-rule test that fails in a PR's own CI is added to the list. A failure names the test; fix it before the push, not after a red CI run.

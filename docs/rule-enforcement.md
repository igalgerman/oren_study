# Which rules can code enforce? (#3600)

Idea: a rule that code can check should be a test, gate or lint, not a line every prompt pays for. A prose rule stays only when no deterministic check can decide it.
`Code?` = yes (a deterministic check can decide it) or no (judgement, owner decision or a live system). `Check` = the file that fails when the rule is broken;
`new` marks the checks added by #3600. `Prose` = what happens to the CLAUDE.md text: `removed` (owner script `3600_rules_to_checks.py`), `keep` (the rule text is also the how-to).
`tools/test_rule_enforcement_list.py` fails when a `yes` row names no check or a named file is missing.

| Source | Rule | Code? | Check | Prose |
|---|---|---|---|---|
| CLAUDE.md Be proactive | never wait idle, fix what you find, close the loop, ask only the owner's | no | role judgement; the orchestrator scan (`tools/runner/alerts.py`) only nudges | keep |
| CLAUDE.md Owner load | only KEEP kinds reach the owner | yes | `tools/runner/owner_q.py` refuses a question with no KEEP kind (`tools/runner/test_owner_q.py`) | keep |
| CLAUDE.md Owner load | every manual owner step is one to-do item with a done check | yes | `tools/runner/test_owner_todo.py` | keep |
| CLAUDE.md Owner load | owner scripts: `--check`, unknown flag exit 2, registered, template | yes | `tools/test_owner_scripts_flags.py`, `tools/test_owner_run.py` | keep (pending owner script 4119 edits the same sentence) |
| CLAUDE.md Owner load | agents run owner scripts only via the gate after an Opus approver | yes | `tools/runner/script_gate.py` (the runner calls only it) | keep |
| CLAUDE.md Owner load | tests of the question channel never ask the real owner | no | test hygiene, reviewer | keep |
| CLAUDE.md Estimates | time from `israel_time.py`, ETA from `eta.py`, with the basis | no | the tools exist; using them is judgement | keep |
| CLAUDE.md Simplicity | few buttons, one main action, ask when unsure | no | reviewer (GREEN/BLUE/PURPLE/RED) | keep |
| CLAUDE.md Every screen | an issue about an every-screen rule has the walk-test Acceptance point | no | `oren2/tests/walk.js` is the helper; the Acceptance line is triage | keep |
| CLAUDE.md Play data | play data never goes to GitHub | yes | `tools/test_no_playdata_to_github.py` | keep (also a privacy rule) |
| CLAUDE.md Language | talk English; kid text Hebrew with nikud | yes (kid text) | `oren2/tests/kidtext.test.js`, `oren2/tests/hebrew-only.test.js` | keep |
| CLAUDE.md Content | original characters and art only | partly | `oren2/ci/test_no_brands.py` (new: a denylist floor; the rest is review) | keep |
| CLAUDE.md Layout | `index.html` is a build output, built copies equal a fresh build | yes | `oren2/ci/buildcheck.py` (`oren2/ci/test_buildcheck.py`) | keep (the how-to) |
| CLAUDE.md Layout | the kid's name is never in the source; tokens | yes | `.github/workflows/kidname.yml`, `tools/name_guard.py` | keep (the how-to) |
| CLAUDE.md Layout | tests run in CI and cloud sessions only | yes | `oren2/tests/localguard.test.sh` (run.sh refuses on the owner's PC) | keep |
| CLAUDE.md Layout | the committed built copies are the dummy build | yes | `oren2/ci/test_kidname.py` | keep |
| CLAUDE.md Layout | game voice is Kore at 0.9 | yes | `oren2/ci/test_game_voice.py` (new) | removed |
| CLAUDE.md Layout | after missions change: pregen, then voicecheck | no | needs a deploy and the live site | keep |
| CLAUDE.md One backlog | one source of truth, no duplicates, `Blocked by` on overlap | yes | `tools/file.py` (duplicate check, `Blocked by`), `tools/test_file.py` | keep |
| CLAUDE.md One backlog | a worker does only its own issue | no | reviewer (Spec axis) | keep |
| CLAUDE.md One backlog | groomer limits (never closes money, privacy, secrets, kid safety) | yes | `tools/runner/test_groom.py` | keep |
| CLAUDE.md Where things go | no hard-coded repo names in tools | yes | `tools/test_projects.py` | keep |
| CLAUDE.md Where things go | file through `tools/file.py`, no raw `gh issue create -R` | yes | `tools/test_no_raw_issue_create.py` (new) | removed |
| FLOW.md worker | never merge, never push main, never force-push | yes | `tools/runner/test_guard.py` | keep |
| FLOW.md worker | built copies committed after `build_talents.py` | yes | `oren2/ci/buildcheck.py` | keep |
| FLOW.md worker | the kid's name never in a commit | yes | `tools/name_guard.py` | keep |
| FLOW.md | rule files within their size caps | yes | `tools/runner/startup.py` (`check`), `tools/test_owner_scripts_caps_3537.py` | keep |
| FLOW.md | every issue has an Acceptance section | yes | the runner does not start one without it (`tools/runner/test_groom.py`) | keep |
| FLOW.md reviewer | one colour verdict, a TEST level line | yes | `tools/runner/tester.py` `parse_level` | keep |
| ORCHESTRATOR.md | merge only with `merge.py`, never `gh pr merge` | yes | `tools/runner/test_guard.py` | keep |
| ORCHESTRATOR.md | sub-agents on Sonnet, never Fable | yes | `tools/runner/test_recover.py` (config `control_subagent_model`) | keep |
| ORCHESTRATOR.md | one owner question per decision, pinned issue only | yes | `tools/runner/test_owner_q.py` | keep |
| ORCHESTRATOR.md | no own watcher, no polling | no | judgement; the guard blocks only some commands | keep |
| EXECUTOR.md | tests of the full suite never on the PC | yes | `oren2/tests/localguard.test.sh` | keep |
| EXECUTOR.md | report one line to the sender | no | judgement | keep |

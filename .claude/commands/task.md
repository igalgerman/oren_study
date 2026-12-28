---
description: A clear task → issue in the backlog, then start the runner
argument-hint: "the task"
---
First follow "One backlog, no duplicates" in CLAUDE.md (check open AND closed issues; comment instead of duplicating; `Blocked by` only for a real dependency).
Triage (#29): follow the `mp-triage` skill (.claude/skills/mp-triage) on every new issue: labels per docs/agents/triage-labels.md, a P-level (P0-P3), the Acceptance list, one lane label, `Blocked by: #n` lines.
If the task is fuzzy (you'd need to ask more than one question), say so and suggest `/idea` instead.
Otherwise file it: $ARGUMENTS
- Command: `python3 tools/file.py issue --wait --title '<title>' --body '<the task, with the sections below>' --path <file> --label ready-for-agent --label <lane> --label <P0-P3> --area <key> --creator owner`. Repeat `--label` and `--path` as needed; an apostrophe inside the quotes is `'\''`; no file known: `--project <name>` (projects.toml) instead of `--path`. `--creator owner` = the owner's own words; leave it out for a finding of your own (a factory one then needs the value lines, docs/agents/triage-labels.md, Value gate). If it says duplicate, comment there and file nothing.
- Body: the task + an `## Acceptance` section (3-7 checkable points + the tests that prove them, and `Out of scope`; the runner refuses an issue without it, #186).
- Labels: `ready-for-agent` + one lane (`core` / `pack` / `review`, see FLOW.md). Priority `P0`-`P3` picks the rung of the ladder (#5720, docs/agents/triage-labels.md): factory `P3` = nice to have, no worker starts it; unsure -> `P2`. Add `Blocked by: #n` if it depends on an open issue. Add exactly one `area:<key>` label and, where that project has sub-projects, one `sub:<slug>` label; a new project or sub-project is only proposed to the owner (docs/agents/triage-labels.md, Area labels). The body gets one line of its own: `שם בעברית: <short Hebrew title in plain words>`.
- Start the runner: `tools/runner/run.sh` (Windows: `tools/runner/run.cmd`) (one pass over the ready queue).
Answer the owner in one line: issue number + the rung with a one-line reason + what's running now.

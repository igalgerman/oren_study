---
description: Report a bug → issue in the backlog (goes first), then start the runner
argument-hint: "what's wrong, where"
---
First follow "One backlog, no duplicates" in CLAUDE.md (check open AND closed issues; comment instead of duplicating; `Blocked by` only for a real dependency).
Triage (#29): follow the `mp-triage` skill (.claude/skills/mp-triage) on every new issue: labels per docs/agents/triage-labels.md, a P-level (P0-P3), the Acceptance list, one lane label, `Blocked by: #n` lines.
File this bug: $ARGUMENTS
- Command: `python3 tools/file.py issue --wait --title '<title>' --body '<what happens, with the sections below>' --path <file> --label bug --label ready-for-agent --label <lane> --label <P0-P3> --area <key> --creator owner`. Repeat `--label` and `--path` as needed; an apostrophe inside the quotes is `'\''`; no file known: `--project <name>` (projects.toml) instead of `--path`. `--creator owner` = the owner's own words; leave it out for a finding of your own (a factory one then needs the value lines, docs/agents/triage-labels.md, Value gate). If it says duplicate, comment there and file nothing.
- Title: short. Body: what happens, where (screen), expected, and an `## Acceptance` section (3-7 checkable points + the tests that prove them, and `Out of scope`; the runner refuses an issue without it, #186). Labels: `bug`, `ready-for-agent`, and a lane (`core` if it touches a core file listed in FLOW.md 'Lanes', else `pack`; `index.html` is a build output, not a core file). Add exactly one `area:<key>` label and, where that project has sub-projects, one `sub:<slug>` label; a new project or sub-project is only proposed to the owner (docs/agents/triage-labels.md, Area labels). The body gets one line of its own: `שם בעברית: <short Hebrew title in plain words>`.
- Then start the runner from the main checkout (setting `main_checkout`, (tools/runner/config.toml, this machine's config.local.toml over it)): `tools/runner/run.sh` (Windows: `tools/runner/run.cmd`), one pass over the ready queue. Give no issue number: a number starts that issue at once, past the queue and the parallel cap.
Answer the owner in one line: issue number + what's running now.

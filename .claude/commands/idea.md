---
description: New idea → open the intake window (grill-me, then to-tickets into the backlog)
argument-hint: "the idea in a few words"
---
First follow "One backlog, no duplicates" in CLAUDE.md (check open AND closed issues; comment instead of duplicating; `Blocked by` only for a real dependency).
Triage (#29): follow the `mp-triage` skill (.claude/skills/mp-triage) on every new issue: labels per docs/agents/triage-labels.md, a P-level (P0-P3), the Acceptance list, one lane label, `Blocked by: #n` lines.
Open a herdr window where the owner talks the idea through, so it stays out of this context (`<hc>` and `<main_checkout>` = the settings `hc` and `main_checkout`, (tools/runner/config.toml, this machine's config.local.toml over it)):
`"<hc>" run --bg --name intake-$(date +%H%M) --cwd "<main_checkout>" claude --model sonnet --effort medium $(python3 tools/runner/lean_start.py flags intake) "/grill-me $ARGUMENTS. When it's clear, run /to-tickets (a skill only a person can start: if you cannot start /to-tickets, follow docs/agents/skills/to-tickets.md) into igalgerman/oren_study with a lane label (core/pack/review), a priority P0-P3 (the rung of the ladder, docs/agents/triage-labels.md: factory P3 = nice to have, no worker starts it; unsure = P2; say the rung and a one-line reason for each issue), an '## Acceptance' section (3-7 checkable points + tests, and 'Out of scope'), one area: label and, where that project has sub-projects, one sub: label; check whether a new project or sub-project is needed and only propose it to the owner (docs/agents/triage-labels.md, Area labels), one body line שם בעברית: <short Hebrew title in plain words>, ready-for-agent, and 'Blocked by: #n' lines."`
Model pin (#5110): in the command above, replace `sonnet` with what `python3 tools/runner/model_pins.py sonnet` prints (the same word when unpinned).
A plan with several steps -> follow docs/agents/skills/to-tickets.md (small end-to-end tickets, Blocked by only for real dependencies, each with an Acceptance list).
Every new issue is written the way docs/agents/skills/writing-for-agents.md says.
Tell the owner in one line: the window name, and that issues appear in the backlog when it's done.

Questions to the owner: in Hebrew, one round at a time, through the console card or the inspector chat (#875: no browser page); never ask in the terminal when the owner prefers Hebrew.

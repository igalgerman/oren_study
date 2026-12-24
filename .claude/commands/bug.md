---
description: Report a bug → issue in the backlog (goes first), then start the runner
argument-hint: "what's wrong, where"
---
First follow "One backlog, no duplicates" in CLAUDE.md (check open AND closed issues; comment instead of duplicating; `Blocked by` only for a real dependency).
Triage (#29): run the mp-triage skill steps on every new issue: labels per docs/agents/triage-labels.md, a P-level (P0-P3), the Acceptance list, one lane label, `Blocked by: #n` lines.
Create a GitHub issue in igalgerman/oren_study for this bug: $ARGUMENTS
- Title: short. Body: what happens, where (screen), expected, and an `## Acceptance` section (3-7 checkable points + the tests that prove them, and `Out of scope`; the runner refuses an issue without it, #186). Labels: `bug`, `ready-for-agent`, and a lane (`core` if it's in index.html/talents.js/reading.js core, else `pack`). Add exactly one `area:<key>` label and, where that project has sub-projects, one `sub:<slug>` label; a new project or sub-project is only proposed to the owner (docs/agents/triage-labels.md, Area labels). The body gets one line of its own: `שם בעברית: <short Hebrew title in plain words>`.
- Then start the runner from the main checkout (setting `main_checkout`, (tools/runner/config.toml, this machine's config.local.toml over it)): `tools/runner/run.sh` (Windows: `tools/runner/run.cmd`), one pass over the ready queue. Give no issue number: a number starts that issue at once, past the queue and the parallel cap.
Answer the owner in one line: issue number + what's running now.

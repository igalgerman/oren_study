# Skills: where each one is used (#1597)

Every skill copy in this folder and every plugin skill we rely on is wired into ONE named step, or listed under "Removed / not used" with the reason.
`tools/runner/test_skill_usage.py` fails when a copy here is missing from the table, the table names a file that does not exist, or a copy is not referenced by any file outside this README.
Usage is checked by `tools/runner/skill_usage.py`: a local session by its transcript (Stop hook), a cloud session by its own `SKILLS-USED:` / `SKILL-LOAD-FAILED:` comment lines (the runner reads them with the RESULT / VERDICT comment). Both write `.runs/skill_usage.jsonl` (one row per session, last wins); the watchdog alarms when a session ended without a required skill.

## Loadable in cloud sessions
The four plugin skills used in prompts also exist as project skills `.claude/skills/mp-tdd`, `mp-pr`, `mp-code-review`, `mp-triage` (copies of mattpocock-skills 1.3.2, MIT notice inside). Cloud (remote) worker and reviewer prompts name the project copy `mp-<name>` first and never the plugin name (`SKILL_NOTE_CLOUD`, #3329; the plugin cannot load there); local sessions keep the plugin name first and fall back to `mp-<name>`; both count as `<name>` in the usage check. `.claude/settings.json` keeps `enabledPlugins` for the plugin. Control sessions and owner-task windows start with that plugin and the program's built-in skills off (#5717, `tools/runner/lean_start.py`), so their prompts, `.claude/commands` and `FLOW.md` name the `mp-<name>` copy only; intake windows keep the plugin (`/grill-me`), and a session kind that used a plugin skill with no project copy in the last 30 days keeps it too. The cloud bug prompt (`remote_worker_prompt` with `bug=True`) also loads the project skill `mp-diagnosing-bugs`.

| Skill | Source | Step that uses it | Required (checked) |
|---|---|---|---|
| `mattpocock-skills:tdd` | plugin; copy `mp-tdd` | worker prompts (`worker_prompt`, `remote_worker_prompt`) | worker |
| `mattpocock-skills:pr` | plugin; copy `mp-pr` | worker prompts: PR body shape | worker |
| `mattpocock-skills:code-review` | plugin; copy `mp-code-review` | reviewer prompts (`review_prompt`, `remote_review_prompt`, `api_review_prompt`); skipped only for the light docs-only review (#1478) | reviewer |
| `mattpocock-skills:triage` | plugin; copy `mp-triage` | inbox prompt (`recover.INBOX_PROMPT`, names `mp-triage`) | - |
| `diagnosing-bugs` | `diagnosing-bugs.md` | worker prompts for bug issues | worker-bug |
| `implement-spec` | `implement-spec.md` | worker prompts for `Batch:` / `spec` issues | - |
| `writing-for-agents` | `writing-for-agents.md` | inbox: every new issue | - |
| `to-tickets` | `to-tickets.md` | inbox `/idea`, `/batch` | - |
| `to-questionnaire` | `to-questionnaire.md` | orchestrator owner questions: `ORCHESTRATOR.md` and `docs/agents/orchestrator-reference.md` ("Owner questions") tell it to write them this way | - |
| `handoff` | `handoff.md` | nightly run (`nightly.py`) | - |
| `retro` | `retro.md` | owner `/retro` | - |
| `groom` | project skill `.claude/skills/groom` | the inbox role's groom runs, started by the watchdog (`groom.py` proposer and `groom_review.py` reviewer prompts name it; schedule D3, #4345) | - |

## Load failure is visible
Order for every worker/reviewer (the `SKILL_NOTE` in the runner prompts): plugin skill, then the project copy `mp-<name>`, then by hand with the line `SKILL-LOAD-FAILED: <name>` in the comment. Every comment also carries `SKILLS-USED: <names>`; a cloud comment without it counts as "used nothing" (a worker ended by the quiet-PR rule is read after the grace for its last comment, and with no comment at all it gets no row, #4630), so a required skill shows up as `missing` in `.runs/skill_usage.jsonl` and the alarm.
`tdd` is required only when the run wrote code commits, fix rounds included (#5233: local = `git commit` in the transcript; cloud = a non-merge commit on its PR since the session started); `pr` only when the run opened a new PR (#3836). An unreadable PR counts as required.
Roles: `worker`, `worker-bug`, `reviewer` have required skills; `worker-review` (read-only review issue) and `reviewer-light` (docs-only review, #1478, or a one-context review, #5615) have none.

## Removed / not used
None removed in #1597: every copy above has a step.

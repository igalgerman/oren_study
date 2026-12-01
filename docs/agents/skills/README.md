# Skills: where each one is used (#1597)

Every skill copy in this folder and every plugin skill we rely on is wired into ONE named step, or listed under "Removed / not used" with the reason.
`tools/runner/test_skill_usage.py` fails when a copy here is missing from the table, or the table names a file that does not exist.
Usage is checked by `tools/runner/skill_usage.py` (Stop hook records names only; the watchdog alarms when a session ended without a required skill).

| Skill | Source | Step that uses it | Required (checked) |
|---|---|---|---|
| `mattpocock-skills:tdd` | plugin | worker prompts (`worker_prompt`, `remote_worker_prompt`) | worker |
| `mattpocock-skills:pr` | plugin | worker prompts: PR body shape | worker |
| `mattpocock-skills:code-review` | plugin | reviewer prompts (`review_prompt`, `remote_review_prompt`, `api_review_prompt`); skipped only for the light docs-only review (#1478) | reviewer |
| `mattpocock-skills:triage` | plugin | inbox prompt (`recover.INBOX_PROMPT`) | - |
| `diagnosing-bugs` | `diagnosing-bugs.md` | worker prompts for bug issues | worker-bug |
| `implement-spec` | `implement-spec.md` | worker prompts for `Batch:` / `spec` issues | - |
| `writing-for-agents` | `writing-for-agents.md` | inbox: every new issue | - |
| `to-tickets` | `to-tickets.md` | inbox `/idea`, `/batch` | - |
| `to-questionnaire` | `to-questionnaire.md` | orchestrator owner questions | - |
| `handoff` | `handoff.md` | nightly run (`nightly.py`) | - |
| `retro` | `retro.md` | owner `/retro` | - |

## Load failure is visible
A cloud session that cannot load a plugin skill writes `SKILL-LOAD-FAILED: <name>` in its comment and does the step by hand from the copy in this folder (when there is one). A copy of `code-review` is not kept: the plugin is required for reviews and its absence shows up as `SKILL-LOAD-FAILED` plus the usage alarm (`missing` in `.runs/skill_usage.jsonl`).

## Removed / not used
None removed in #1597: every copy above has a step.

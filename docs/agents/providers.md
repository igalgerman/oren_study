# Provider lanes (#5061)

Which provider, model and effort does a step: worker, reviewer, tester. Code: `tools/runner/providers.py` (the choice), `tools/runner/provider_run.py` (the runner's side). Settings: `config.toml` `[providers.*]`, `[role_routing]`, `[grades]`; the owner's overrides go in `config.local.toml`.

| what | command |
|---|---|
| each provider now: mode, week percent, state | `python tools/runner/providers.py show` |
| workers to the router (`--off` = Claude only, `--check` = dry run) | `python tools/owner_scripts/5061_role_routing.py` |
| the last weekly grade proposal; `--approve` applies it (the owner's OK) | `python tools/runner/providers.py grades` |
| prove that Codex runs without a question (one tiny real call) | `python tools/runner/codex_task.py dry --model gpt-6.3-astra` |

## The choice
1. The role is on `claude` (the shipped default): the old rules, nothing here runs. On `router`:
2. Needed grade = the tier (`tier:small`, `tier:standard`, `tier:strong` = 40, 60, 80; the old labels `model:haiku`, `model:sonnet`, `model:opus` mean the same three) plus the effort (`high` +5, `xhigh` +8).
3. Of the models that can do the role now: the lowest grade that is enough. Grades within 3 points count as equal, and the provider furthest behind its week pace goes first.
4. `provider:<name>` puts that provider first while it can work. Fable is only the owner's (`model:fable`). Haiku never does a task. A review on Claude is always Opus. A reviewer from another provider than the implementer goes first.
5. A retry that stepped up the ladder (`models.md`) keeps its higher model and effort as the need.

## When a provider cannot work
A limit, error, outage, login problem or timeout blocks the provider for a while (`BLOCK_MIN`), and the same run picks the next one: the same need or stronger first, on any provider. None: one tier weaker, only for a worker task that is not strong (`weaker` in the task's record). Else the task waits, with one alarm, and starts by itself later.

While Claude itself may start nothing (week used, governor stop, cloud paused), a pass gives one ready task to another provider. A failure of the task itself (nothing changed, a refused check) moves only that task and blocks nobody.

## Permissions: no provider may stop on a question
`permissions` names the unattended setup of each mode; `providers.PERMISSIONS` is what the launchers really pass (a test compares them). A mode that is on without the right setup is not used, with one alarm.

| provider, mode | setup | hard stops are denied by |
|---|---|---|
| Claude online | `bypassPermissions` in the cloud machine (#778) | `.claude/hooks/guard.py` |
| Claude local (off) | `auto` | `guard.py` and the auto-mode rules |
| Codex local | `approval_policy=never`, sandbox `workspace-write`, its own Windows user | the rules file `codex_task.RULES` in that user's `~/.codex/rules`, written again before every run |
| Codex online (off) | none yet (#5064) | not used |

## Record and grades
- `.runs/<n>/record.json`: implementer, `reviewers`, tester (provider, mode, model, effort); earlier implementers in `moves`.
- Start grades: the total of aicodingdaily.com/leaderboard (21 Dec 2026).
- Once a week the night report proposes changes from merged tasks (first review pass, fix rounds, tester): at least 10 tasks per model on a tier, at most 5 points a week, never more than 15 from the start. Models in `frozen` never move. Cost is not in the measure yet. Nothing changes before `--approve`.

## Add a provider
Fill its table (`enabled`, `local` / `online`, the week lines, `roles`, `models`, `permissions`), add its grades, its launcher to `provider_run.RUN` and its real permission setup to `providers.PERMISSIONS`. `agy` and `opencode` are empty stubs.

# Provider lanes (#5061)

Which provider, model and effort does a step: worker, reviewer, tester. Code: `tools/runner/providers.py` (the choice), `tools/runner/provider_run.py` (the runner's side). Settings: `config.toml` `[providers.*]`, `[role_routing]`, `[grades]`; the owner's overrides go in `config.local.toml`.

| what | command |
|---|---|
| each provider now: mode, week percent, state | `python tools/runner/providers.py show` |
| workers to the router (`--off` = Claude only, `--check` = dry run) | `python tools/owner_scripts/5061_role_routing.py` |
| the last weekly grade proposal; `--approve` applies it (agents decide and report it in one line; CLAUDE.md 'Self-managed') | `python tools/runner/providers.py grades` |
| prove that Codex runs without a question (one tiny real call) | `python tools/runner/codex_task.py dry --model gpt-6.3-astra` |

## Codex worker starts (#5098, #6176)
- With worker routing on, `[providers.codex].worker_share_pct` defaults to 25% of suitable normal starts, sampled by issue number. The offer needs a Codex model that meets the task's grade. A current usage reading must be behind the 50% week aim's pace; with an old or missing reading (Codex idle, or its week reset) the task is offered too, and `codex_task.py` reads the plan again and checks the 50% stop before it starts. Core tasks and issues that name protected files are excluded. Explicit provider labels bypass share sampling. Protected-file exclusions apply to those labels too. The worker slot is held so Claude can start in the same attempt if Codex cannot take the offer.
- Codex uses its own plan budget. New starts stop at 50% and running work stops at 60%. After the normal picks a pass gives at most ONE more ready task to the extra slot (`provider_run.extra_pick`); one extra run at a time. A `provider:<name>` task that Claude picked moves to it, and Claude picks again for the freed lane. A pick the pass drops (closed, open PR, fresh work) frees the slot at once (#5113).
- An extra run holds the label `hand`, not `in-progress`, so no lane count sees it; `.runs/<n>/extra_lane` marks it. If it does not work out, the task goes back to the queue, never to Claude above the governor's number. A task Codex could not do is Claude's for 6 hours (`extra_skip`). A dead run that had already opened its PR keeps `hand` and is recorded as Codex's, so the executor does not get it (#5113).
- While Claude may start, the extra slot takes no `core` task (it would hold the core slot). Reports, the fast path, `model:fable` and tasks with an open PR are never for it.

## The choice
1. The role is on `claude` (the shipped default): the old rules, nothing here runs. On `router`:
2. Needed grade = the tier (`tier:small`, `tier:standard`, `tier:strong` = 40, 60, 80; the old labels `model:haiku`, `model:sonnet`, `model:opus` mean the same three) plus the effort (`high` +5, `xhigh` +8).
3. Of the models that can do the role now: the lowest grade that is enough. A retry the runner stepped up keeps the runner's own model and effort while Claude may start. Grades within 3 points count as equal, and the provider furthest behind its week pace goes first. When Claude can start, a sampled worker can use a qualifying Codex model. Other normal starts use Claude models, and the extra slot picks from its own providers. While `smart_until` (config.toml) runs, a Claude worker still starts at least on Opus, with the task's own effort (#5857).
4. `provider:<name>` puts that provider first while it can work: such a task goes to the extra slot when it is free. Fable is only the owner's (`model:fable`). Haiku never does a task. A review on Claude is always Opus. A reviewer from another provider than the implementer goes first.
5. A retry that stepped up the ladder (`models.md`) keeps its higher model and effort as the need.

## When a provider cannot work
A limit, error, outage, login problem or timeout blocks the provider for a while (`BLOCK_MIN`), and the same run picks the next one: the same need or stronger first, on any provider. None: one tier weaker, only for a worker task that is not strong (`weaker` in the task's record). Else the task waits, with one alarm, and starts by itself later.

While Claude itself may start nothing (week used, governor stop, cloud paused), the extra slot goes on: one ready task at a time runs on another provider. A failure of the task itself (nothing changed, a refused check) moves only that task and blocks nobody.

## The PC gate and a refused Codex (#5346)
- A Codex start needs `[codex_limits] ram_min_pct` free RAM (10, owner 22 Dec; set it to 15 if the PC lags or freezes; `config.local.toml` wins). All other local work keeps 15%. CPU and chrome-count causes refuse as before; the refusal names the cause. The claude process count does not refuse a local Codex run (owner 23 Dec, #5399; still one Codex task at a time).
- One Codex run at a time (its lock, and one extra run at a time).
- While the gate refuses, no try is made and nothing is blocked; the next pass after it clears tries Codex. A live Claude fix round takes no lane from the extra slot.
- A refused Codex (gate or block) shows on the board as blocked with its reason; over 30 minutes with ready work: one alarm to the orchestrator.

## Permissions: no provider may stop on a question
`permissions` names the unattended setup of each mode; `providers.PERMISSIONS` is what the launchers really pass (a test compares them). A mode that is on without the right setup is not used, with one alarm.

| provider, mode | setup | hard stops are denied by |
|---|---|---|
| Claude online | `bypassPermissions` in the cloud machine (#778) | `.claude/hooks/guard.py` |
| Claude local (off) | `auto` | `guard.py` and the auto-mode rules |
| Codex local | `approval_policy=never`, sandbox `workspace-write`, its own user (Windows or Linux) | the rules file `codex_task.rules()` in that user's `~/.codex/rules`, written again before every run |
| Codex online (off) | none yet (#5064) | not used |

## Record and grades
- `.runs/<n>/record.json`: implementer, `reviewers`, tester (provider, mode, model, effort); earlier implementers in `moves`.
- Start grades: the total of aicodingdaily.com/leaderboard (21 Dec 2026; `opus` and `sonnet`: the 5.6 scores, read 24 Dec 2026).
- Once a week the night report proposes changes from merged tasks (first review pass, fix rounds, tester): at least 10 tasks per model on a tier, at most 5 points a week, never more than 15 from the start. Models in `frozen` never move. Cost is not in the measure yet. Nothing changes before `--approve`.

## Add a provider
Fill its table (`enabled`, `local` / `online`, the week lines, `roles`, `models`, `permissions`), add its grades, its launcher to `provider_run.RUN` and its real permission setup to `providers.PERMISSIONS`. `agy` and `opencode` are empty stubs.

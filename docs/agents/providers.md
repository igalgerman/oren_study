# Provider lanes (#5061)

Which provider, model and effort does a step, the steps that ask a model once too ("One model call"). Code: `tools/runner/role_switch.py` (the owner's rows, all ten steps), `tools/runner/providers.py` (the choice for worker, reviewer, tester), `tools/runner/harness.py` (one adapter per harness, the tool that runs a model), `tools/runner/provider_run.py` (the runner's side). Settings: `config.toml` `[providers.*]`, `[role_routing]`, `[grades]`; the owner's overrides go in `config.local.toml`, except `[role_routing]` ("The owner's switch").

| what | command |
|---|---|
| each provider now: mode, week percent, state | `python tools/runner/providers.py show` |
| which tool runs each step now | `python tools/runner/role_switch.py show` |
| the owner's switch, any step, as root (`--check` = dry run, `--undo` = back) | `ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/6177_role_switch.py worker=codex` |
| the older switch, only while the owner's file is not there: workers to the router (`--off` = Claude only, `--check` = dry run) | `python tools/owner_scripts/5061_role_routing.py` |
| the last weekly grade proposal; `--approve` applies it (agents decide and report it in one line; CLAUDE.md 'Self-managed') | `python tools/runner/providers.py grades` |
| prove that Codex runs without a question (one tiny real call) | `python tools/runner/codex_task.py dry --model gpt-6.3-astra` |

## The owner's switch (#6177)
**Every step of the factory has one row, and only the owner changes it.** Steps: inspector, orchestrator, inbox, executor (they stay); worker, reviewer, tester (one run per task); approver, groomer, checkers (one model call).
- Values: `claude`, `codex`, `codex:<model>`, `codex:<model>:<effort>`, `claude:<model>`, and `router` for worker, reviewer and tester (the choice below). The board shows every row in the budget part.
- The rows live in `/etc/factory-routing.toml`, a file of root, read after `config.toml` and `config.local.toml` (`localcfg.owner_last`). A file there that is not root's own, or that others can write, does not count. While it is missing, a `[role_routing]` row of `config.local.toml` counts only as `router` for worker, reviewer or tester (the older switch); any other value there is `claude`.
- The switch refuses a step whose hard stops are not proven on that tool, says what is missing and changes nothing. Back to `claude` always works. Refused today: inspector, orchestrator, inbox and executor on Codex (`codex.md`, 'A role that stays, on Codex').
- Claude is the backup: when the tool cannot run (off, plan week at its line, proof failed), Claude does the step. For a step that stays, the board says why.
- A worker, reviewer or tester row that names a tool puts it first while it can work; "Codex only adds" below still holds. A label `provider:<name>` on a task wins over the row.
- A step that stays moves by itself at its next quiet moment, through its normal hand-off. How it runs on Codex: `codex.md`, "A role that stays, on Codex".

## Codex only adds (#5098)
**While Claude may start, every lane of the governor's number stays Claude's, except the sampled share below; else Codex takes only a task past them, on its own plan budget (no new task from 75%, a run ends at 80%).**
- With worker routing on, `[providers.codex].worker_share_pct` defaults to 25% of suitable normal starts, sampled by issue number. The offer needs a Codex model that meets the task's grade. A current usage reading must be behind the 75% week aim's pace; with an old or missing reading (Codex idle, or its week reset) the task is offered too, and `codex_task.py` reads the plan again and checks the 75% stop before it starts. Core tasks and issues that name protected files are excluded. So is a task whose open Acceptance points all need a live reading, GitHub, server logs or a browser (#6755, `provider_run.reading_only`); with code left too, Codex gets the code, its PR says `Refs` + `LIVE-PROOF:` and the reading stays. Explicit provider labels bypass share sampling. Protected-file and reading exclusions apply to those labels too. The worker slot is held so Claude can start in the same attempt if Codex cannot take the offer.
- A normal pick runs on Claude, whatever the pace of the other provider, unless the task is in the sampled share. After the normal picks a pass gives at most ONE more ready task to the extra slot (`provider_run.extra_pick`); one extra run at a time. A `provider:<name>` task that Claude picked moves to it, and Claude picks again for the freed lane. A pick the pass drops (closed, open PR, fresh work) frees the slot at once (#5113).
- An extra run holds the label `hand`, not `in-progress`, so no lane count sees it; `.runs/<n>/extra_lane` marks it. If it does not work out, the task goes back to the queue, never to Claude above the governor's number. A task Codex could not do is Claude's for 6 hours (`extra_skip`). A dead run that had already opened its PR keeps `hand` and is recorded as Codex's, so the executor does not get it (#5113).
- While Claude may start, the extra slot takes no `core` task (it would hold the core slot). Reports, the fast path, `model:fable` and tasks with an open PR are never for it.

## The choice
1. The role is on `claude` (the shipped default): the old rules, nothing here runs. On `router`, or on a named tool (which then goes first):
2. Needed grade = the tier (`tier:small`, `tier:standard`, `tier:strong` = 40, 60, 80; the old labels `model:haiku`, `model:sonnet`, `model:opus` mean the same three) plus the effort (`high` +5, `xhigh` +8).
3. Of the models that can do the role now and whose grade is enough: the cheapest per merged task on this tier (#6188, "Cost" below). A retry the runner stepped up keeps the runner's own model and effort while Claude may start. Costs within 10% count as equal (so do all of them while nothing is known), and the provider furthest behind its week pace goes first, then the lower grade. All providers are compared only while Claude cannot start; else a sampled worker can use a qualifying Codex model (#6176), other normal starts use Claude models, and the extra slot picks from its own providers. While `smart_until` (config.toml) runs, a Claude worker still starts at least on Opus, with the task's own effort (#5857).
4. `provider:<name>` puts that provider first while it can work: such a task goes to the extra slot when it is free. Fable is only the owner's (`model:fable`). Haiku never does a task. A review on Claude is always Opus. A reviewer from another provider than the implementer goes first. With `reviewer` or `tester` on `router` or `codex` (a `claude:<model>` row stays with Claude), Codex takes a review or test when it can start now and its model's grade is not lower than that of the Claude model it replaces, never one of its own PRs; else Claude does it (#6174, `codex.md` "Reviews and tester runs").
5. A retry that stepped up the ladder (`models.md`) keeps its higher model and effort as the need.

## When a provider cannot work
A limit, error, outage, login problem or timeout blocks the provider for a while (`BLOCK_MIN`), and the same run picks the next one: the same need or stronger first, on any provider. None: one tier weaker, only for a worker task that is not strong (`weaker` in the task's record). Else the task waits, with one alarm, and starts by itself later.

While Claude itself may start nothing (week used, governor stop, cloud paused), the extra slot goes on: one ready task at a time runs on another provider. A failure of the task itself (nothing changed, a refused check) moves only that task and blocks nobody.

**Claude is the backup (#6179).** A step whose chosen harness cannot run it (it failed, it broke, it is refused now, it has no adapter) runs on Claude, with one journal line (`provider_moved`: from, to, why). A failed run on the extra slot goes back to Claude's queue, with the same one line.

## One model call (#6180)
**Every step that asks a model once goes through one function, `model_call.ask` (`tools/runner/model_call.py`); the row of `[role_routing]` says which harness answers.** `test_model_call.py` walks `tools/` and fails on a `claude -p` start anywhere else.

| row | the steps on it |
|---|---|
| `approver` | the script gate, the wording gate |
| `groomer` | the task cleaner's proposer and its reviewer |
| `checkers` | the skeptic, the governor agent; and with private data: the observer, the daily retro, the game retro, the weekly game health, the Hebrew version of an owner question |
| no row, always Claude | the Dot answerer (the owner's profile names its model), the reviewer test set (it measures Claude's reviewer) |

- A row: `claude` (shipped: the model and effort each step names itself), `claude:<model>[:<effort>]`, `<harness>`, `<harness>:<model>[:<effort>]`. A harness with no model named: its lowest grade that is as good as the Claude model it stands in for, else its strongest.
- The harness must have the `one-shot` shape, the step in its `roles`, and pass the usual checks (setup, block, week lines, PC gate).
- **Claude is the backup:** the harness cannot, fails or gives no whole answer = the same call runs on Claude, with one journal line. So a call can take a bit over twice its time limit.
- **Only a whole answer counts:** exit code 0, a finished run, not cut off, not empty. A gate gets nothing else, so it refuses.
- **What can move to Codex today:** both gates, both groomer steps, the governor agent (`codex.md`, "One model call"). The skeptic's 60 s limit is too short for Codex, and the other `checkers` steps see private data: with that row on Codex they stay on Claude, one journal line per call.
- **Private data:** each step says whether it sees private data. A harness with no `private_ok = True` never gets such a prompt, nor one with a private name in it; Claude does it.
- A new step: call `model_call.ask` with its row, its default model and effort, `private` and `needs` (`text`, `repo` or `commands`), and add its line to the table in `test_model_call.py`.
- Not here: a whole task run (worker, review, test) and the reviews on the paid credit (`credit_review.py`, the Agent SDK).

Antigravity is the exception to "unknown usage = not over": with no fresh reading it takes no task (#6186, `antigravity.md`, "Usage and limit lines"). It also has a five-hour line (`five_hour_limit`), which applies only when the plan has a five-hour window.

## The PC gate and a refused Codex (#5346)
- A Codex start needs `[codex_limits] ram_min_pct` free RAM (10, owner 22 Dec; set it to 15 if the PC lags or freezes; `config.local.toml` wins). All other local work keeps 15%. CPU and chrome-count causes refuse as before; the refusal names the cause. The claude process count does not refuse a local Codex run (owner 23 Dec, #5399; still one Codex task at a time).
- One Codex run at a time (its lock, and one extra run at a time).
- While the gate refuses, no try is made and nothing is blocked; the next pass after it clears tries Codex. A live Claude fix round takes no lane from the extra slot.
- A refused Codex (gate or block) shows on the board as blocked with its reason; over 30 minutes with ready work: one alarm to the orchestrator.

## Permissions: no provider may stop on a question
`permissions` names the unattended setup of each mode; `permissions` in the adapter (`harness.py`; `providers.PERMISSIONS` lists them) is what the launchers really pass (a test compares them). A mode that is on without the right setup is not used, with one alarm.

| provider, mode | setup | hard stops are denied by |
|---|---|---|
| Claude online | `bypassPermissions` in the cloud machine (#778) | `.claude/hooks/guard.py` |
| Claude local (off) | `auto` | `guard.py` and the auto-mode rules |
| Codex local | `approval_policy=never`, sandbox `workspace-write`, its own user (Windows or Linux) | the rules file `codex_task.rules()` in that user's `~/.codex/rules`, written again before every run |
| Antigravity local (off) | `proceed-in-sandbox`: always `--sandbox`, its own user, a tool nobody approved is refused, never asked | the hook and the locked rules (`antigravity.md`) |
| Codex online (off) | none yet (#5064) | not used |

## The safety box (#6182)
Every harness that is not Claude runs in one shared box, `tools/runner/safety_box.py`; its own launcher adds only what is special to it (Codex: login, sandbox, rules file).

| part | what it does |
|---|---|
| `System` / `LinuxSystem`, `launch` | starts the program as its own OS user with a fixed, empty environment: no token of the factory; root and the factory's own user are refused |
| `user_checks` | that user is in no admin group, its processes can be ended, the private folders and every other folder at the top are closed to it |
| `Box` | hands in a plain copy with no `.git`; hands back only plain files: a protected file (`.github/`, `.githooks/`, `.claude/`, `CLAUDE.md`, `AGENTS.md`), a `.git` entry, a link or a path outside refuses everything |
| `push_checks`, `guarded` | the name guard, the known secrets, and `guard.py` on every git and gh command the factory runs for it |

**The gate:** the router (worker, review and test starts), Codex's automatic fix rounds and every one-shot call (`model_call.py`) ask the harness's `hard_stops` before every start (`harness.unsafe`). It names a failure, breaks or gives no answer = the harness is not started, is blocked for an hour (`unsafe`), Claude does the work, and the orchestrator gets ONE alarm until the check passes again. A lost login is not a hard stop: the run refuses it as before.

## Record and grades
- `.runs/<n>/record.json`: implementer, `reviewers`, tester (provider, mode, model, effort); earlier implementers in `moves`.
- Start grades: the total of aicodingdaily.com/leaderboard (21 Dec 2026; `opus` and `sonnet`: the 5.6 scores, read 24 Dec 2026). `agy`: our own careful guess, not the site's.
- Once a week the night report proposes changes from merged tasks (first review pass, fix rounds, tester): at least 10 tasks per model on a tier, at most 5 points a week, never more than 15 from the start. Models in `frozen` never move. Nothing changes before `--approve`.

## Cost (#6188)
- Cost = weighted tokens (`usage_entities` weights) per merged task, per tier, over 4 weeks (`providers.costs`). Every run of a task counts for the model it started on: failed tries, fixes, reviews, a step up; a task given up on adds cost and no merge.
- From 10 merged tasks on the tier the measured cost decides. Before that the site's usage per effort is a first guess, brought to our scale; a model with neither counts as the middle one. The site's usage never sets a stop line: those are only `stop_pct` / `limit_pct` and the plan's own reading.
- Google (`agy`, worker tasks): after 10 merged tasks on a tier it goes first there when it is cheaper than the cheapest measured model of the others and its first-pass review rate is within 10 points; dearer or worse, it leaves that tier (a `provider:agy` label still wins). Old tasks age out after 4 weeks, then it competes again.

## Weekly read of the grades site (#6188)
`tools/runner/site_grades.py`, started by the watchdog. **Off until the site's author gave a written OK** (its terms forbid taking its data): then, on the owner's word only, `author_ok = "<date>"` in `[site_grades]`. Off = no request, and `config.toml` alone decides.
- Once a week, only through the site's MCP server: fixed requests, a generic client name, nothing of ours. The tool and field names (`GRADES`, `USAGE`) are assumed, not seen live: check them when it is switched on; a wrong one changes nothing.
- Grade = the site's score + our own measured adjustment (the approved weekly changes above). Only models in `[providers.*]`, matched by model, effort and harness; a new model is reported, not added.
- `config.toml` is the fallback and the override: a model in `frozen`, or a start value changed since the read, wins over the site.
- Nothing changes on: a bad row, a score outside 0-100, a model we use missing, over 20% fewer rows, a move over 5 points a week or 15 from the start value. An error keeps the last good values; 14 days without a good read = one alarm (`SITE-GRADES`).
- A read that changes which model a tier picks waits for one independent Opus check and is reported in one line; `python3 tools/runner/site_grades.py undo` goes back to the read before (`show` = the grades in use).
- The numbers stay in `.runs/site_grades.json`; never put them in an issue, a PR or a commit.

## Add a harness
A harness is the tool that runs a model (Claude Code, Codex). A new one = one adapter in `harness.ADAPTERS` (`tools/runner/harness.py`) + its config table. `providers.py` and the start in `provider_run.py` ask only the adapter.

1. **The adapter**: every item below. One missing or empty item and the harness is never picked. An item is `"module:function"`, several in a tuple, or plain data; the six that are called (`start`, `ask`, `result`, `error_class`, `usage`, `hard_stops`) are one function each.

| item | what it must provide |
|---|---|
| `start` | `(n, entry, cfg)` -> `(exit code, output)`: an unattended run of issue n that never waits on a question; exit code None = it did not end in time |
| `ask` | only for the shape `one-shot`: `(prompt, **call)` -> `(kind, text, tokens, detail)`: one model call; kind `ok` = a whole answer, else a kind of `error_class` |
| `result` | `(exit code, output)` -> the PR of a run that really finished, else None (a zero exit code alone is no proof) |
| `error_class` | `(exit code, output)` -> `(kind, why)`: `limit`, `error`, `outage`, `login`, `timeout`, `busy`, `pc` block the provider for a while; `task` = only this task |
| `usage` | `(runs folder)` -> `{pct, at, reset}` of its plan week; pct None = unknown; it never raises |
| `hard_stops` | `()` -> the names of the hard stops that do not hold now, `[]` = all hold: no merge, force push, delete or secret gets through. No model call. Asked before every start and every one-shot call (see "The safety box"). Claude's is its guard hook, which runs inside the session |
| `permissions` | per mode (`online`, `local`) the unattended setup its start really passes; the config table names the same, else the mode is refused with one alarm |
| `instructions` | what hands it the task and the repo's rules (`CLAUDE.md`, skills) |
| `record` | what reads model, effort and tokens of a run for the run log |
| `upkeep` | install, update and login check |
| `private_ok` | True or False: may it see private data. Today only Claude may; tasks that need private data never reach the router |
| `shapes` | which step shapes it can run: `one-shot` (one model call), `task` (one issue from start to RESULT), `resident` (a session that stays open, a role). Worker, reviewer and tester need `task`; approver, groomer and checkers `one-shot` |

2. **The box**: its launcher and task script use `safety_box.py` (a `Box` with its name, a `LinuxSystem` with its name), never a copy of it.
3. **The config table** `[providers.<name>]`: `enabled`, `local` / `online`, the week lines, `roles`, `models`, `permissions`; and its grades. `opencode` is an empty stub with no adapter. `agy` has its adapter and its full table (#6185) and stays off; what is left before it is switched on is in `antigravity.md`. Until it is set up on a machine its row counts as off there.
4. **Enabled without a full adapter** = refused, one alarm to the orchestrator that names what is missing (the watchdog's check, `provider_run.adapter_watch`), and never treated as Claude.

Claude is the backup and its tasks are started by the runner itself, so its `start`, `result` and `error_class` name the runner's functions and the router never calls them.
Still written for Codex only: the PC gate (`providers.gated`), the refusal alarm, the not-set-up check and the fix rounds of its PRs (`codex_auto.py`). The PR of any other harness goes to a Claude lane for review, fixes and merge (`provider_run.pr_open`).

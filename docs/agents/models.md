# Which model and effort build a task (guideline)

Every issue gets ONE `model:` label and ONE `effort:` label before it runs. The inbox picks both from the table below, task by task, after splitting big tasks. Do not leave it to the default: a missing label is a triage miss (the default `model:sonnet` / `effort:medium` that `tools/file.py` adds is only a safety net). The owner can override. The runner starts the worker with that model.

Scope: the factory's own steps (workers, fixers, resolvers, testers, reviewers, the approver, control sub-agents). The owner picks the model of his own sessions himself.

## Why this table (#4789, 19 Dec 2026)

- Anthropic's own coding numbers, approximate, read from the docs on 19 Dec (SWE-bench Pro subset, cost per solved task): Sonnet 5.5 high 87.6% at $0.11; Opus 5.5 low 87.4% at $0.12; Opus 5.5 medium 92.8% at $0.22; Opus 5.5 high 95.5% at $0.30; Opus 5.5 xhigh 96.5% at $0.75; Fable 5.2 high 96.3% at $1.39. Anthropic: "tuning effort often works better than switching models"; Sonnet 5.5 for well-specified tasks at medium; Opus 5.5 for complex, cross-cutting work, and medium is its recommended start. Sources: platform.claude.com docs "Choosing a model", "Effort", "Optimizing for cost and intelligence".
- Our data (stats.jsonl, issues started 7 Dec - 19 Dec, all reviewed by Opus): Sonnet medium 65% first-pass at 0.83 units per merged issue; Sonnet high 56% at 2.52; Opus high 56% at 5.71 (harder tasks, so not a clean comparison). Same-size factory tasks: Sonnet high passed first time only ~5 points more often than Sonnet medium, at 1.8-2.5x the cost; a Sonnet-high fix run used ~3x the tokens of an Opus-high fix run (5.9M vs 2.1M raw, 28k vs 8k output).
- So: Sonnet medium for well-specified work, Opus medium when the task needs judgment, Opus high only where a miss is costly. Sonnet high has no row: if Sonnet medium is not enough, the task goes to Opus medium.
- Above ~500 changed lines every model failed the first review most of the time (20-33% first-pass), so size is fixed first.

## Labels

| Label | Model | Notes |
|---|---|---|
| `model:haiku` | Haiku 5.5 | only status/summary steps, never code |
| `model:sonnet` | Sonnet 5.5 | well-specified code, content, tooling, tests |
| `model:opus` | Opus 5.5 | work that needs judgment across modules, tricky bugs, kid game UI, security/save/sync |
| `model:fable` | Fable 5.2 (`claude-fable-5-2`) | ONLY when the owner names it for that task; effort high |

Effort labels: `effort:medium`, `effort:high`, `effort:xhigh`. There is no `effort:low`.

**Model version (#5110):** `sonnet`, `opus` and `haiku` mean the newest version the CLI knows, unless `tools/runner/config.toml` `[model_pins]` names a full model id (one line pins, `""` unpins; `config.local.toml` wins; read at every start, a running session keeps its model). Local starts get the full id in `--model` plus `ANTHROPIC_DEFAULT_*_MODEL` for their sub-agents; a new local start path goes through `model_pins.pin()` (test: `test_5110_model_pins.py`). Cloud starts get the full id in `--model`; the variables do not reach the cloud machine, so a cloud session's own sub-agents are **not** pinned. The full id of a run is `model_id` in `stats.jsonl` and `review_log.jsonl`.

**48 h check of the move to 5.6 (#5111):** `tools/runner/move_check.py` sends the orchestrator and the inspector one KEEP or PIN BACK message 48 h after 21 Dec 20:00 UTC; it changes nothing. PIN BACK = a quality measure (first-review pass, fix rounds, tester fails) clearly worse, or both merges per hour and week % per merge.

**Model weights (decided 22 Dec, #5111):** sonnet 1, opus 2 (`runner.MODEL_W`, `usage_entities.WEIGHTS`) stay unless measured numbers show a clear change (measured opus/sonnet burn above 3 or under 1.33). None are measured yet; the 48 h message carries the measured ratio.

## Table: task type -> model, effort

| Task type | Model | Effort |
|---|---|---|
| Typo, label, text, one-line config (Haiku only for status/summary steps, never code) | Sonnet | medium |
| Docs, guides, tests only, small tooling (<= 3 files, under ~150 lines) | Sonnet | medium |
| Pack content (missions, questions, Hebrew with nikud) | Sonnet | medium |
| Core bug with a clear repro, <= 3 files | Sonnet | medium |
| Owner-console and factory screens (`area:console`, `area:factory`, routine UI; not the kid's game) | Sonnet | medium |
| Nikud or pronunciation correctness | Opus | medium |
| Runner/watchdog logic with locks, merges, governor or concurrency | Opus | medium |
| Factory change of ~150-500 lines, or one that spans several modules | Opus | medium |
| Retro, audit or plan (reading logs, listing findings, a design note) | Opus | medium |
| Tricky bug (timing, sync/save, cross-device, no repro, failed earlier try) | Opus | high |
| Security, family data, save/sync | Opus | high |
| Kid game UI/UX, kid screens, story, game design, teaching logic (owner rule) | Opus | high |
| Only when the owner names it for that task | Fable | high |

`effort:xhigh` is not a starting choice: only the failure ladder or the owner sets it.

## Size rule

Every new task gets one line `Size: ~N lines` in its body: the expected changed lines, from the files and the Acceptance list, no extra model run (#6814). Small ready tasks of one area are joined up to about 150 lines (`batch_plan.py`); without the line a task counts as 50. A task with two unrelated goals is split into one task per goal, whatever its size. An estimate above ~150 changed lines, or a batch of more than 5 items, is split before it gets a model, at plan or filing time (#4340): into parts of at most ~150 changed lines each (a task expected to change more than 10 files is split too, `--files N`, or gets one line `Cannot split: <why>`, #5282), in order, part k with `Blocked by: #<part k-1>`, the Acceptance points dealt out in their order (`python3 tools/runner/split_plan.py plan --title T --est N --point ... [--after-first] [--file]`; when the later parts only need the first one, put the shared part first and use `--after-first`: they then wait only for part 1 and run in parallel; if a later part is refused it prints the numbers already filed). A task that cannot be split says why in one line on the issue: `Cannot split: <why>`. A finished, reviewed PR is never refused for its size. A bigger model does not rescue a too-big task. Why 150 (#6814): sent back for a fix, 183 small tasks of 27-31 Dec 2026: 24% under 50 lines, 28% for 50-150, 49% for 150-400, 83% above. The older reading: first-pass rate by PR size was 72% under 50 lines, 57% for 50-150, 56% for 150-300, 41% for 300-600, 0 of 3 above 600. Measure after 14 days: `python3 tools/runner/split_plan.py measure` (first-pass by size: a first review PASS, PASS-NOTES or PURPLE; share of PRs above 150).

## Fable

Only the owner chooses Fable, and only for a task he names. A session never picks it on its own judgment and never writes the `owner-fable` marker without his order for that task.

## Helpers and reviewers

Helpers (sub-agents): a worker MAY start its own helpers for independent read-only work (search, screenshots, a content check), Haiku or Sonnet, never more expensive than the worker, at most 2 at a time, only when it saves real time. Writing code stays with the worker. Control roles (orchestrator, inspector, inbox, executor): a read-only look-up or summary sub-agent (find a file, read a log, summarise a thread) is Haiku 5.5 (#4909).

Reviewers: always Opus, medium by default (#4339); high only for a Tier R file, `runner.py` or `config.toml` (or the `no-automerge` / `owner-merge` label) and the `core`, `money` and `security` labels; never below medium. The rule lives in ONE place, `config.toml` `[review_effort]` (`review_effort.py`); the runner log and the review log row name the effort and why. `tiered = false`, or the quality guard (fix verdicts down more than 5 points over 50 reviews, or escapes up), brings back the previous rule (the issue's effort: `effort:high` -> high, via `runner.floors()`, #714). A failed review or test climbs the ladder (#716), and work where the owner named Opus stays on Opus.

Check: the nightly `MODELS:` line (#3068) counts, per model and effort, issues that needed more (UNDER) or less (OVER) than they got; 3+ hits in a week names the row to change, and the inbox changes it.

Cost rule: a redo costs more than a stronger first try; split big tasks first, then pick the table's model.

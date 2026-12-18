# Governor: log and knobs (#2414)

**Log:** `tools/runner/.runs/governor.log` (one JSON line per decision, at least every 5 min; an extra `change` line whenever the allowed lanes change, with old, new and the rule).
**Read it in plain words:** `python3 tools/runner/governor.py log --last 2h` (spans like `30m`, `2h`, `1d`; no GitHub access needed).
Each line: week % used, hours left, needed %/h, measured cost per busy lane-hour (and its source: measured / fit / prior), lanes the formula wants, active cap + its expiry, CI/merge gate, lanes allowed, lanes running (numbers, and by type new / review / fix / express), and why allowed differs from the formula.
Running lanes are split by type from the lane's own stage: a cloud review, fix or resolve step writes `.runs/stage-<n>` while it runs (review / fix); an express label counts as express; the rest are new. The change line names the step that moved the count (CI gate, behind, pace, owner override, floor); "formula" is the count before those steps.

**Knobs (owner override, `tools/runner/config.toml`):** `governor_floor` (lowest lanes while work is ready), `governor_ceiling` (highest), `usage_pace_daily` (the target, points of the week meter per day).
A manual cap (`override.json`: lanes N / fast / save) always has an expiry (`until`, `until_reset` or `until_merged`); the log prints "NO EXPIRY" if one lacks it.
The hourly lanes line (Slack + Dot, `governor hourly:`) is built from this log: allowed, running, reason, week projection.

**Talking to the governor (#2411, inspector):** `python3 tools/runner/governor.py status` prints lanes allowed/running, the cap with its expiry, week %, hours left, the %/h needed for 99 %, and the reason (its first line is the hourly lanes line). `governor.py ask "<text>" --quote "<owner words>"` is only logged. `governor.py cap <n> --for <hours> --reason "<why>" --quote "<owner words>"` writes a lane cap with an expiry; the inspector runs ask/cap ONLY with an exact owner quote; no quote is refused. Bounds: `governor_floor`..`governor_ceiling` and `governor_cap_max_h` (default 24 h) in config.toml. Every call is one `ask` line in `.runs/governor.log` with its answer (applied, or refused and why). No paid API, no settings edit.

## Running above allowed, burn by role, version stamp (#2461)
- **Alarm** `GOVERNOR-OVER-ALLOWED` (watchdog, Slack and Dot, no Telegram): running work above allowed lanes plus the express lanes in use for 15 min; lists what runs; once per hour. The governor still only gates new starts.
- **Decision log** fields: `burn_by_role` (week %, last 24 h, from usage_entities; control sessions and reviewers included), `over_p0` ("over allowed by P0 rule: n of the extra lanes (express_lanes), these issues"). Express runs count in `running`.
- **State line** ends with `governor <commit> loaded HH:MM` (which hot-reloaded copy decides).
- A manual cap with no expiry cannot raise lanes above the formula (the state line says it is ignored).
- Open: whether reviewers and control sessions also obey the pace (point 4) is a decision, not built here.

## One forecast, rules, and the governor agent (#2875)
**Forecast** (`forecast.py`): the week meter says how much the last 24 h burned, the usage table says by whom (work, review, control sessions, owner workers, background, other). `base` (burns also with 0 lanes) and `cost` (one busy lane-hour, reviews included) give both the daily lanes and the week end, so the two views agree. A young week keeps the last good numbers up to 7 days.

**Time-limited rules** (`gov_rules.py`, the last step of the pass): `cap` = at most N lanes, `boost` = at least N lanes. Each has a start, an end (at most `governor_cap_max_h`), a reason and an author, and shows in `governor.py status`. A boost never lifts a stop, the pace brake, the ready-work limit or the owner's cap. Only new starts are gated: running work, express slots and the queue order are untouched; no model or effort ever changes.
```
python3 tools/runner/governor.py rule cap 1 --for 6 --reason "..." [--quote "<owner words>"]
python3 tools/runner/governor.py rule remove <id> [--quote "<owner words>"]
python3 tools/runner/governor.py param set day_max 14 --for 24 --reason "..."      # also: reserve, step, base_scale, cost_scale, orch_notes_minutes
python3 tools/runner/governor.py param reset day_max
```
With `--quote` it is the owner's rule (the agent cannot undo it, and cannot set a rule the owner removed again before its old end). Without it, it is the governor's own; every other role uses these commands only with an owner quote.

**Your busy days** (`owner_days.py`, config `[owner_margin]`): the factory keeps points of the week free for your Friday and Saturday. The history of your own use per day sizes them, today's use raises today's margin from noon, and the agent may set `margin_scale` (0.5 to 2). What you do not use goes back to the factory hour by hour.
**Goal: 100 % comes first** (`auto_week_goal = 100`, `auto_week_reserve = 0`). Until the last hours the week stop (`governor_week_stop`: 97 in config.toml, your local file may raise it) and the reserve released over the last 12 h hold; in the last `week_end_free_h` (3) hours nothing holds below 100. Your busy-day margin is released early while you are not using the plan, and is never held longer than the factory could still burn it before the reset.

**Agent** (`gov_agent.py`, config `[governor_agent]`): a short Opus (medium or higher) run with no tools. A script writes one page (forecast, options, burn by cause, reviews on the credit, alarms, rules, earlier decisions) and the agent may only set rules and parameters or send a note. Every decision records what it expects; the script checks it next time. Applied actions go to the orchestrator.
**Hooks** that wake it: `schedule`, `behind_goal`, `owner_day`, `week_started`, `week_ending`, `usage_alarm`, `forecast_change`, `credit_stalled` (not while the daily credit cap is simply used up, #3024). Add one: a function in `gov_agent.py` and its line in `HOOKS`. At most one run per hour and 8 a day; alarm `GOVERNOR-AGENT-SILENT` after 24 h without a good run.
**Talk to it:** `python3 tools/runner/gov_agent.py talk --quote "<owner words>"` opens the tab `governor` (the inspector runs it when the owner asks). Also `gov_agent.py brief | run | decisions`. Off: `enabled = false`. The headless `run` has no tools and starts with `--strict-mcp-config` (no MCP server of the machine). The talk tab keeps its tools but starts with a deny list as launch flags (`--disallowedTools`, #2966): no Edit, Write or NotebookEdit of `.claude`, any `CLAUDE.md` / `CLAUDE.local.md`, `tools/runner/config.toml` or `config.local.toml`. It can still read the page and run the `governor.py` commands its prompt names. **What the list does not stop:** a shell command (`sed -i`, `echo >`, `git checkout`, a script) can still change those files, because shell commands are not filtered by file; there the limit is the prompt and the permission mode. Nothing on disk (settings, permission files) is changed: the limit is only in the launch command.

## Workers off for a day (#3994)
`gov_agent.tick` (watchdog) starts a clock when no worker may run (budget 0 or 0 lanes, not the owner's own cap or a stop) while the week is under its target, and sends ONE `GOV-WORKERS-OFF` alarm to the orchestrator after 24 h (`off_alarm_h`), again at most once a day. The orchestrator then tunes the pacing dials (`ORCHESTRATOR.md`, 'Budget pacing'): `on_share` 0.05-0.70 and `off_share` 0.03-0.50 (stop below start), at most 48 h, a reason, a log line. A cost with source default (0.7 per hour assumed after a carried cost expires, not measured) can on purpose start a 1 h budget 0, after which the floor worker runs. The week stop, the owner's share, the end-of-week target and paid spend are no dial and cannot be set (test: `test_gov_rules.py`, `test_gov_agent.py`).
Every dial change is listed in the weekly owner round as a notice he can override (an override is a new issue). The orchestrator may not change the model or effort either (KEEP).

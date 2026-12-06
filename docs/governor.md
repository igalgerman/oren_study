# Governor: log and knobs (#2414)

**Log:** `tools/runner/.runs/governor.log` (one JSON line per decision, at least every 5 min; an extra `change` line whenever the allowed lanes change, with old, new and the rule).
**Read it in plain words:** `python3 tools/runner/governor.py log --last 2h` (spans like `30m`, `2h`, `1d`; no GitHub access needed).
Each line: week % used, hours left, needed %/h, measured cost per busy lane-hour (and its source: measured / fit / prior), lanes the formula wants, active cap + its expiry, CI/merge gate, lanes allowed, lanes running (numbers, and by type new / review / fix / express), and why allowed differs from the formula.
Running lanes are split by type from the lane's own stage: a cloud review, fix or resolve step writes `.runs/stage-<n>` while it runs (review / fix); an express label counts as express; the rest are new. The change line names the step that moved the count (CI gate, behind, pace, use it or lose it, owner override, floor); "formula" is the count before those steps.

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

# Orchestrator wake-ups (#4290)

Every message to the orchestrator is a model turn. This lists the sources, how to count them, and the rule for each.

## Count them (last 24 h)
Run on the factory machine (the watchdog log is private runtime data, not in the repo):

    python3 tools/runner/alerts.py report 24

It prints the alarms per rule and outcome (`told` = a wake-up, `suppressed` / `digested` = none). Post only the conclusion line to GitHub, never the raw log.

## Sources and rules
| Source (alarm rule) | Wakes the orchestrator when | Rule |
|---|---|---|
| WAITING-REVIEW (idle nudge, #225) | a green PR waits and the orchestrator is idle | Once per PR and head (#2885). Not sent when the PR only waits for the owner (owner-merge label, merge-OK card, Tier R PASS), for a FIX, is held on a gate, belongs to a live run, **or a review window `review-<n>` is already running (#4290)**. |
| WAITING-FIX | a FIX verdict has no queued fix | Once per PR and head. |
| REVIEW-GAP (#1093) | a green PR has no review after 5 min | Starts the cloud review itself; once per head. |
| Worker / remote exit notes | a run ends | None (`--no-notify`, #2885). |
| Dot alarms, usage alarms, restarts | various | 3 h digest, first usage alarm of the day only (#2885). |
| Board notes | batched | `orch_notes_minutes` (already at its 90 min maximum). |

## Counts (read 16 Dec, alarms that reached a session in 24 h: about 39 of 2082)
By count: LANES-COUNT 17, WAITING-REVIEW 7, STARVE 6, the rest fewer. Refresh with the command above (conclusion line only on GitHub).

## Lane-count wake-ups (#4290)
LANES-COUNT is the biggest source. Only the over-cap WARN needs action and stays instant. The `CHANGED ... limiting factor` and `CLEARED` lines only report that a state moved: they now go to the 3 h digest (`alerts.instant`). Test: `tools/runner/test_lane_wake_4290.py` (also: a real action message passes the spam gate, a no-action note is dropped).

## One command per alarm (#5674)
An alarm with a standard action ends with `Do: python3 tools/runner/alarm_do.py <RULE> <subject>`. That one call reads the state and does the action (merge, review or fix round per PR; a runner pass; one line to a stopped window) and prints one short line per item, so the wake-up is the call and the answer. ALL-PICKS-REFUSED has no safe action by itself: it prints each refused pick with its rule. A refused start exits 1 and does not count as acted. An alarm held for the 3 h digest keeps its `Do:` line there. The rules and actions are the table `RULES` in `alarm_do.py`; every action keeps its own guards.
Short output: `lookup.py <n>`, `journal_events.py task <n>` and `notes.py delta` print one line per item (`--full` for everything).

## Measure the four control sessions (#5674)
`python3 tools/runner/control_usage.py`: per role %/h of the week, model steps, wake-ups and steps per source, context per step, starts, the commands called most and the size of their output. The daily usage report saves one row (`.runs/control_usage.jsonl`); `--at "<YYYY-MM-DD HH:MM>" --save` adds an earlier 24 h window from the transcripts, `compare` prints the first row against the newest.
`own-background` in `woken by` = the session was woken by its own finished background command.

## Restart at the hard size (#5674)
`handoff_hard_min_gap_min` is 10 (was 20). Merges per hour are saved with the daily row, and `control_usage.py compare` prints them before and after: look 48 h after the merge (a `Due:` line on #5674); a drop = set it back to 20 in config.toml.

## Not built here
The smaller restart size (about 120k), the delta board and the "anything to do?" script are in #4353. The message gate of #4162 is built and closed (`spam_gate.py`).

## Measure after one day
After the first full day with this change, run the report again and write the orchestrator share of the week (governor line) in the issue. That check needs the live factory, so it is a follow-up for the orchestrator.

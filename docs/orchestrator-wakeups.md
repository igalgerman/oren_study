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

## Not built here
The smaller restart size (about 120k), the delta board and the "anything to do?" script are in #4353. The message gate of #4162 (wake only on a real new message) is its own issue.

## Measure after one day
After the first full day with this change, run the report again and write the orchestrator share of the week (governor line) in the issue. That check needs the live factory, so it is a follow-up for the orchestrator.

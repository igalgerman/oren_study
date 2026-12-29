# Orchestrator wake-ups (#4290)

Each delivered factory message can start a model turn. Transcript counts include wakes from the orchestrator’s own background commands. The watchdog report counts alarm outcomes.

## Count them (last 24 h)
Run on the factory machine (the watchdog log is private runtime data, not in the repo):

    python3 tools/runner/alerts.py report 24

It prints alarm outcomes per rule. `told` is an immediate wake, `board` and `suppressed` are silent, and `digested` is queued for a shared wake. Post only the conclusion line to GitHub.

## Sources and rules
| Source (alarm rule) | Wakes the orchestrator when | Rule |
|---|---|---|
| WAITING-REVIEW (idle nudge, #225) | a green PR waits and the orchestrator is idle | Once per PR and head (#2885). Not sent when the PR only waits for the owner (owner-merge label, merge-OK card, Tier R PASS), for a FIX, is held on a gate, belongs to a live run, **or a review window `review-<n>` is already running (#4290)**. |
| WAITING-FIX | a FIX verdict has no queued fix | Once per PR and head. |
| REVIEW-GAP (#1093) | a green PR has no review after 5 min | Starts the cloud review itself; once per head. |
| Worker / remote exit notes | a run ends | None (`--no-notify`, #2885). |
| Dot alarms, usage alarms, restarts | various | 3 h digest, first usage alarm of the day only (#2885). |
| STUCK run | a run first stalls or stalls again after making progress | The unchanged 30-minute update goes to the board. The stuck running-lane count still updates. Unresolved STUCK ISSUES from the issue sweep retain their digest route. |
| WEEK FILL | forecast and recovery go to the board | Low stock still triggers a replenishment request to the inbox. |
| Due reminders | the orchestrator has due work or must fix an unreadable Due line | The issue keeps its Due receipt. Executor work uses the task trigger, and owner reminders use the owner question channel. Orchestrator actions use the watchdog alarm retry and fallback route. |
| Numbered task lines | a decision or intervention is needed | The runner marks action lines `NEEDS YOU`. An automatic resume goes to the board. |
| Board notes | read during an existing turn | The watchdog collects informational notes on the board. |

## Latest supplied measurement (28 Dec 2026)

| Orchestrator metric | 24-hour baseline |
|---|---:|
| Model steps | 1,257 |
| Wake-ups | 212 |
| Starts | 21 |
| Average context per step | About 99k |
| Median first turn after restart | 14 steps |
| Share of the week per 24 h | About 1.45% |

The latest available per-rule alarm breakdown is from 16 Dec. About 39 of 2,082 alarms reached a session in 24 h. LANES-COUNT accounted for 17, WAITING-REVIEW for 7, and STARVE for 6.

## Lane-count wake-ups (#4290)
LANES-COUNT is the biggest source. Only the over-cap WARN needs action and stays instant. The `CHANGED ... limiting factor` and `CLEARED` lines only report that a state moved: they now go to the 3 h digest (`alerts.instant`). Test: `tools/runner/test_lane_wake_4290.py` (also: a real action message passes the spam gate, a no-action note is dropped).

## One command per alarm (#5674)
An alarm with a standard action ends with `Do: python3 tools/runner/alarm_do.py <RULE> <subject>`. That one call reads the state and does the action (merge, review or fix round per PR; a runner pass; one line to a stopped window) and prints one short line per item, so the wake-up is the call and the answer. ALL-PICKS-REFUSED has no safe action by itself: it prints each refused pick with its rule. A refused start exits 1 and does not count as acted. An alarm held for the 3 h digest keeps its `Do:` line there. The rules and actions are the table `RULES` in `alarm_do.py`; every action keeps its own guards.
Short output: `lookup.py <n>`, `journal_events.py task <n>` and `notes.py delta` print one line per item (`--full` for everything).

## Measure the four control sessions (#5674)
`python3 tools/runner/control_usage.py`: per role %/h of the week, model steps, wake-ups and steps per source, context per step, starts, the commands called most and the size of their output. The daily usage report saves one row (`.runs/control_usage.jsonl`); `--at "<YYYY-MM-DD HH:MM>" --save` adds an earlier 24 h window from the transcripts, `compare` prints the first row against the newest.
`own-background` in `woken by` = the session was woken by its own finished background command. Factory headers with and without spaces are recognized. Known alarms, due work and numbered task lines have named categories. Messages without a named category use the sender when available.

The restart section counts model steps from the launch prompt through the first turn and lists commands and file reads with their output sizes. The earlier launch prompt asked for a separate role-file read after the start pack. The standing instructions pointed to separate PR and factory status commands. Recover now places those instructions and local snapshots in the same start pack. Missing or stale snapshots show as unknown. Compare the median for completed restart turns against 14 steps using the live transcripts.

## Restart at the hard size (#5674)
`handoff_hard_min_gap_min` is 10 (was 20). Merges per hour are saved with the daily row, and `control_usage.py compare` prints them before and after: look 48 h after the merge (a `Due:` line on #5674); a drop = set it back to 20 in config.toml.

## Related work
The smaller restart size (about 120k), the delta board and the "anything to do?" script are in #4353. The message gate of #4162 is built and closed (`spam_gate.py`).

## Measure 24 hours after #6525 merges

The live factory owns this check. Use its existing Due reminder for the first full day after merge. Run `python3 tools/runner/control_usage.py --at "YYYY-MM-DD HH:MM"` with the end of that window in factory local time. Post the `orchestrator share` result to #4290 and say whether it is below 1.5% of the week per 24 h. Include the completed restart-turn count and median if available. The worker copy has no live transcripts or issue access, so the 28 Dec figures are the baseline.

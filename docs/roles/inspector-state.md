# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 1 Dec morning (read this first; replaces earlier notes). After a restart say one short line.
- No question of mine is waiting for the owner (check: owner_q.py open).
- Approved in chat 1 Dec: merges 1490, 1462, 1499, 1505, 1494, 1509. First five merged; 1509 merge not confirmed.
- Asked orchestrator to close two stale questions (a56768e510f1, de0d1f1df84d); not confirmed.
- Owner decision (#1516, express): lane floor 1 day and night; 0 for max 1 h when more than 7 points ahead, then re-check; 0 at safety stop; a 0 says why and until when. NOT active until built and merged.
- #1491 night pause fix: PR 1515 in review at 07:30. #1516 builds on it.
- #1511 review lane fixes (express); lane stays OFF until done. Owner showed billing page: auto-reload is off. Credit expires 22 Dec 02:00 and 28 Dec 11:30 (Israel).
- #1512 token check done (orchestrator 11 percent of the day with cloud, 60 was local only); owner said yes to the small fixes and the misleading alarm figure. Executor ran it on Sonnet (my task did not name an owner request).
- Send fewer notes to the orchestrator (25 percent of its wake-ups are from the inspector).
- #1514 express: browser tab pops up on each control session restart.
- #1485 parked at the 10 model start limit (blocked + manual); PR 1498 had a merge conflict. Passed to orchestrator; I did not reset.
- Prompt-shrink script (#1335) applied by the owner 30 Nov; real start size not measured.
- #1483 weekly usage review: first run 3 Dec 09:00; running watchdog loading the code NOT confirmed. Do not call it verified.
- Usage told to owner 07:12: week 40 percent vs 36 plan; budget per merge looked about 40 percent lower (not proven, #1387). Next safety stop 51 percent, then 65.
- Pending after the tablet is used: T1 (meal pause, #1434) and T3 (end of the 30 Nov evening, #1444). Owner to-do: tablet zoom Ctrl+0. No timer or watcher for these.

## Owner style
- Owner writes English or Hebrew; reply in English, short, plain words, issue numbers explained.
- Times: copy from `python3 tools/runner/israel_time.py` (#1092), ETAs from `tools/runner/eta.py` (#951).
- Questions one at a time with NUMBERED choices. Prefers automatic over manual. No timers unless asked.
- Owner-reported problem = issue (express) and hand to the orchestrator in the same turn.
- Analysis tasks like usage reports: Opus medium; say in the task that the owner asked for it (#1264).
- Changes the owner applies come as scripts.
- File with `python3 tools/file.py issue` (#956). Get addresses with hc ls before sending (they change on refresh).
- `handoff.py save inspector` uploads this file and ignores stdin: edit the file, then run save.

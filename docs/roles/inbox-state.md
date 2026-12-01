# inbox state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now (2026-12-01 20:15)
- Idle, nothing in progress or pending. CLAUDE.md re-read after #326 (owner changes come as ready scripts, #1486).
- Retro 1449 filed as #1472-#1476.
- /batch made: #1484 (pack: #1448 #1453 #1475 #1476), #1485 (core: #1451 #1452 #1455 #1456), #1489 (pack: #542 #1454 #1488), #1546 (pack: #1504 #1507 #1523).
- Last /batch run: nothing to group. Repeated /batch requests are the bug #1507 (in #1546): until it merges, list candidates and expect little.
- #1564: model fixed to sonnet/medium and the body made neutral (#783); the old text stays in the GitHub edit history (the user was told).

## Earlier, still open
- Owner question 20cdd5a5e906 (where the API-credit checker runs, #1460): push failed here, the orchestrator was told; not re-checked since.
- Push failures are #1419 (in #1429): no PushNotification in this session; report PUSH-RESULT failed and tell the orchestrator.
- Repo move: #1369-#1381 filed; yes/no proposals on #787 and #790; clean-up lists, import, switch, settings and rename are not covered by the owner yes.
- Factory faults #1383-#1389 filed.
- #978 reopened (P1): polish promotion cascade. #1043 (inbox prompt sent as source).
- The owner's "show more each time" remark on #673 is unclear: no issue covers it.
- Inbox choices the owner may override: #1024 (sticker replaces only the day-end diamond reward), #1009 (one growing place with #391).

## Decisions
- File through `python3 tools/file.py` with PYTHONUTF8=1 (`--label` per label, add the lane label yourself). For core game issues remove an auto `pack` label.
- Reach the others with `hc send orchestrator ...`; the inspector has no terminal name, find it with `hc ls`.

## Next
- Nothing pending. Last orchestrator batch task done: #1599 (blocked by #1484), #1605 (blocked by #1599), reported.

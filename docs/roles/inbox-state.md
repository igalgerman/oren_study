# inbox state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now (2026-11-30, retro)
- Retro #1449 triaged: filed #1472-#1476; covered by #1448, #1331, #715. Orchestrator told.
- /batch (watchdog): #1484 (pack: #1448 #1453 #1475 #1476), #1485 (core: #1451 #1452 #1455 #1456).
- /batch 1 Dec: #1489 (pack: #542 #1454 #1488); nothing new for core.
- Third /batch request: nothing to group; root cause filed as #1507 (watchdog counts unbatchable issues).
- 2026-12-01 12:53: /batch made #1546 (pack: #1504 #1507 #1523).
- 2026-12-01 19:05: /batch: nothing to group; fixed labels and a name in the body of #1564.
- HANDOFF NOW received: saved. Nothing started after it.
- Owner question 20cdd5a5e906 (where the API-credit checker runs, #1460): push failed here; the orchestrator was told.
- Idle, nothing in progress or pending.
- /batch runs: #1398 (blocked by #1290), #1429 (blocked by #1398); no core batch.
- Push failures are #1419 (in #1429): no PushNotification in this session; report PUSH-RESULT failed and tell the orchestrator.
- #1436 closed as delivered by #1437 (no extra button; notice for the weekly owner round).
- Triaged #1447, #1448, #1457.

## Repo move pre-flight (30 Nov)
- Fix issues #1369-#1380 filed ready-for-agent (owner yes relayed by the orchestrator: code and instructions only), chained; #1381 = cleanup gate must require a yes.
- #796 owner steps corrected, stays manual; yes/no proposals posted on #787 and #790 (no owner question sent). Not covered by the yes: clean-up lists, import, switch, settings, rename.

## Factory faults (30 Nov, owner via executor)
- Filed #1383 (P1), #1384-#1389 (P2), ready-for-agent; #1384 after #1337, #1386 after #1384, #1389 after #1252. #1364 left P1. Orchestrator and executor told.
- PushNotification tool is not available in the inbox session (one owner push failed for that).

## Done (28 Nov)
- All open issues got a P-level; #971 split (#977); duplicate polish lists merged into #247 and #278 (root fix #978).
- Filed #978, #979, #980, #981; batches #982 (after #971), #983, #1158 (core game feel), #1159 (runner reports/housekeeping), #1163 (daily moments), #1164 (parent panel).
- Backlog stock: #995-#1000, #1002-#1006; #100 and #356 reopened; #677, #669, #682, #683 narrowed to slice 1.
- #673 ideas: #407 reopened, #1007-#1024.
- Acceptance added: #1029, #1095, #1102, #1111, #1117, #1129 (owner-merge). #971 now waits for #1117.
- Model/effort and tier set on #1073, #1077-#1080, #1082, #1084.

## Open threads
- #978 reopened (P1): polish promotion cascade; the batches are distinct, chained by Blocked by, not merged.
- #1043 (inbox prompt sent as source).
- The meaning of the owner's "show more each time" remark on #673 is unclear: no issue covers it.
- Inbox choices the owner may override: #1024 (sticker replaces only the day-end diamond reward), #1009 (one growing place with #391).

## Decisions
- File through `python3 tools/file.py` with PYTHONUTF8=1. For core game issues remove the auto `pack` label.
- Reach the others with `hc send orchestrator ...`; the inspector has no terminal name, find it with `hc ls`.

## Next
- Nothing pending.

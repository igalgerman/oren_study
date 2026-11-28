# inbox state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now
- Idle, waiting for the owner or the orchestrator. All tasks received so far are done and reported.

## Done (28 Nov)
- All open issues got a P-level; #971 split (#977); duplicate polish lists merged into #247 and #278 (root fix #978).
- Filed #978, #979, #980, #981; batches #982 (after #971) and #983.
- Backlog stock: #995-#1000, #1002-#1006; #100 and #356 reopened; #677, #669, #682, #683 narrowed to slice 1.
- #673 ideas: #407 reopened, #1007-#1024. No new issue for ideas 6 (#685), 11 (#410), 12 (#661), 17 (already built).

## Open threads
- #978 reopened (P1): polish promotion cascades (#278, #1038, #1040, #1042, then #1050). The four batches are distinct, chained by Blocked by, not merged; told the orchestrator.
- Filed #1043 (inbox prompt sent as source).
- Waiting on blockers: #792 chain; #677 slices and its followers; #994 before #1016.
- The meaning of the owner's "show more each time" remark on #673 is unclear: no issue covers it.
- Inbox choices the owner may override: #1024 (sticker replaces only the day-end diamond reward), #1009 (one growing place with #391).

## Decisions
- File through `python3 tools/file.py` with PYTHONUTF8=1 (until #981 is merged and checked). For core game issues remove the auto `pack` label.
- Reach the others with `hc send orchestrator ...`; the inspector has no terminal name, find it with `hc ls`.

## Next
- Nothing pending.

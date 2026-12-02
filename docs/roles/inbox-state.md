# inbox state (rolling handoff, #923)

Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most `handoff_max_lines` (80) lines.

## Now (2026-12-02 20:08)
- Idle, nothing in progress. CLAUDE.md re-read (owner scripts need --check, #1673).
- /batch made: #1599 (runner/review: 1472 1473 1474 1591 1592; blocked by #1484), #1605 (docs: 980 1129 1471; blocked by #1599; owner-merge), #1629 (cloud fixes: 1609 1625 1626 1593; blocked by #1605). Older: #1484 #1485 #1489 #1546.
- Last /batch run: no area has 3 ready unbatched issues (1736 1708 1701 1363 run alone).
- Acceptance lists written: 1654, 1662, 1679, 1673, 1736, 1701 (stale blocker removed).
- Owner bug filed: #1666 (typing rain game, letters not hit; core, opus/high).
- Phone pushes (owner-q 520a5fd2e2e1, a3df879399ab, a774efa2ded1): PUSH-RESULT failed, no PushNotification tool (#1419); the orchestrator said do not retry, the inspector asks the owner.

## Earlier, still open
- Repo move: #1369-#1381 filed; clean-up lists, import, switch, settings and rename are not covered by the owner yes.
- #978 reopened (P1): polish promotion cascade. #1043 (inbox prompt sent as source).
- Inbox choices the owner may override: #1024 (sticker replaces only the day-end diamond reward), #1009 (one growing place with #391).

## Decisions
- File through `python3 tools/file.py` with PYTHONUTF8=1 (`--label` per label, add the lane label yourself). For core game issues remove an auto `pack` label.
- Reach the others with `hc send orchestrator ...`; the inspector has no terminal name, find it with `hc ls`.

## Next
- Nothing pending.

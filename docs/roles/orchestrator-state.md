# orchestrator state (rolling handoff, #923; older history: orchestrator-state.full-*.bak)

## HANDOFF 2026-12-02 03:30 (read this first)
- PRIVATE item #1614: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md first. Nothing about it goes here. Save sitting Thu 3 Dec evening; inspector puts it on the owner to-do list. PR 2/3 only on my go to t584.
- Owner merge-OK cards (inspector asks one round): PR 1623 (#1607) 528dd77905d7, PR 1630 (#1619) 88fdb2cdcd13, PR 1628 (#1577, head 68235cf4), PR 1641, PR 1651 (#1576), PR 1647 (#1586: after merge send the owner the script). Stale, never ask: 670bab1b4cd7, ea3263dcfe10, d580dffe2161. After each OK: merge.py N (PR body needs 'Refs #n').
- PR 1645 (#1635): cloud fix round started (test_repos.py, test_no_gh_bypass.py). PR 1646 (#1603): fix round (kidcmd test). PR 1656 (#1618): review FIX, runner handles. PR 1562/1574: wait for the T2 tester (governor 1 lane): known false alarm #542.
- Filed/picked: #1654 (usage alarm 131% vs real ~106%) labelled ready P1. #1322 started. Chain #1336..#1342/#1285 stays chained (decided).
- Usage RED/OVERUSE; my context is over the limit: restart fresh. Crons are session-only: 3 Dec 16:07 reminder lost; #1483 usage review 3 Dec 09:00 has no check.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop; governor-limited lanes are intended.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.

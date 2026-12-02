# orchestrator state (rolling handoff, #923; older history: orchestrator-state.full-*.bak)

## HANDOFF 2026-12-02 ~08:55 (read this first)
- Due: 2026-12-03 09:00 send t584 "push" for PR 2 (it is ready locally, review clean). PRIVATE #1614: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md first. Owner FIXED the sitting Thu 3 Dec 19:00-22:00 (no earlier). t584 writes PR 2 locally, reports when its local review is clean. Due: 2026-12-03 18:00 ask t584 for status (no cron).
- #787 DONE 2 Dec ~08:50 (without deletes): 50 done, 383 already clean, 0 failed, 3 manual (GitHub UI: delete revision history), 280 held (deletes). Result file ~/.oren/privacy_cleanup_result.txt. Inspector told. Old text: PR 1676 (#1674 --skip-deletes) merged. Apply running in background (task bzmlxguwl; first try failed closed = encoding bug #1679, re-run with PYTHONUTF8=1). Read ~/.oren result file tally (counts only) and tell the inspector. 279 deletes stay HELD until he reads the masked sample C:/Users/97254/.oren/privacy_cleanup_sample_masked.txt.
- Open PRs: 1675 (#1672 fix round), 1671 (#1666 typing rain; review running), 1678 (#1677 device class; review running; body has Refs), 1656 (#1618; auto-merge armed). Merged today: 1623,1630,1628,1651,1647,1641,1645,1663,1665,1668,1676. Pending owner round: none known; ask the inspector.
- Filed: #1658 done, #1662 (starts burnt by waiting + closed issues), #1664 done, #1673 (owner scripts --check), #1679 (yes_gate cp1255), #1654 (usage alarm math). PR 1562/1574 wait for the T2 tester (governor 1 lane).
- Usage RED/OVERUSE, context over limit: restart fresh.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.

## Update 2026-12-02 ~09:10
- #1666 PR 1671 merged (needs LIVE line before close). #1672 and #1677 runs started again by the runner; #1662 started. #787 apply done (see above). Credit retest cap and 3 Dec 09:00 push Due line to t584 stand.

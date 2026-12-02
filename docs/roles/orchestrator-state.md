# orchestrator state (rolling handoff, #923)

## HANDOFF 2 Dec evening (read this first; restart fresh)
- Due: 2026-12-03 09:00 send t584 "push" for PR 2 (private #1614: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md). Due: 2026-12-03 18:00 ask t584 for status. Owner sitting Thu 3 Dec 19:00-22:00.
- Owner said yes to all merge cards. Merged: 1687,1688,1695,1696,1700,1706,1710,1717,1735 and earlier. Open: 1704, 1705, 1713 (auto-merge armed, wait for checks), 1690 (no merge-OK card for its head yet; FLOW.md cap 26052/26000 depends on it). Check with `python tools/runner/startup.py state`.
- Cloud-watch (#860): owner chose every 10 min, off if repo private. Variable CLOUD_WATCH=true is his one step (to-do item, no auto check). Config + first run + private guard: #1741. #1722 (narrow workflow_sensitive) set express by owner order.
- Credit lane: retest failed, fix issue #1744 (P1, ready). After it merges the executor retests (cap), then the owner runs credit-lane-check.ps1 (to-do item; #1669 ready-for-human).
- #787 done (280 deletes, export kept in ~/.oren/privacy_export_787). 3 manual history items: issues 1561, 971, 276 (file ~/.oren/privacy_manual_3.txt), with the inspector/owner.
- Filed: #1708 (watchdog false idle alarms + blocked label not auto-removed; ready), #1724 (code-review skill not loadable in cloud), #1736 (test flakes, ready), #1741. Chains by hand: #1223 -> #1224 (blocked), #1340 -> #1342, #1285 blocked; remove blocked when the blocker closes. #1701 unblocked.
- Owner decision 2 Dec: usage alarm: keep everything running, no cuts, risk accepted until Sat 5 Dec 17:00. PushNotification does not exist in inbox or here (#1419).
- Alarms known: FLOW.md over cap, inspector/executor state files over cap (their roles), executor sub-agent usage soft alarm, skills alarm (#1724), PC load.
- Context over limit: restart fresh.

## Decisions (standing)
- Never hand-merge a head newer than its review; T1+ needs TEST: PASS. no-automerge/owner-merge labels stay. Never edit owner_q.json or governor state.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Never touch the safety stop.
- Never label batch members blocked. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Owner (30 Nov): usage savings first; owner-applied changes come as a ready script.

## Update 2026-12-02 ~09:10

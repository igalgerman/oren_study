# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-01 19:16 (read this first)
- Cron (session-only, RE-CREATE if lost): e8162c6f, one-shot 2 Dec 00:13: #1332 step 5, 24 h check of #1335 (Due line in its body) -> close, unblock #1322.
- INSPECTOR now asks the owner the remaining merge OKs one by one (1544 next, then 1543, 1551, 1552): do NOT ask them here. Merge only with tools/runner/merge.py after owner_q.py gate says OPEN. 1552 head changed (55d81e1f): check its review/card.
- PR 1536 merged (owner OK on record); #1372 closed; review notes = #1576; #796 now Blocked by #1576.
- Still for the owner after the merges: GitHub edit history of #1558/#1559/#1564 still holds the child name (gap filed #1568).
- Credit compare RUN 1 Dec: both DIFFERENT (api PASS-NOTES vs PASS), api lacked tools -> lane stays OFF; fix filed #1577; after it merges the owner re-runs a compare script. PR 1544 merged, #1540 closed.
- #1563 (trio) merged ~18:00; deploy/LIVE not checked. #1562 waits for the T2 tester (1 lane only). #1558 starts reset once; no second reset without a new reason.
- Usage: OVERUSE alarm (week 46%, projected 102%): one-line replies to routine notices, no extra checks.
- Known false alarm: WATCHDOG 'PRs wait for review' / idle escalation for owner-merge PRs (#542).
- Not verified: #1483 weekly usage review runs 3 Dec 09:00 (no check exists).
- No PushNotification tool. Owner asked for a plan table in replies; he opens /lanes himself.

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- no-automerge / owner-merge: do not remove labels. Do not edit owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. NEVER change or probe the safety stop; lanes limited by the governor are intended.
- Never label batch members blocked. Send the inspector a summary after owner decisions.
- Owner (30 Nov): usage savings first; limit only SELF-STARTED work; owner-applied changes come as a ready script.
- Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Older history: orchestrator-state.full-20261201-0712.bak, orchestrator-state.full-20261201-1925.bak

## 2026-12-01 19:22
- Merged on owner OK: 1536, 1544, 1551. 1543: refused (new commit 3ea6e67a after review + verify check failing): needs fix/review/new card. 1552: head 8106aa9a = merge main only; when green, post card (runner.merge_ok_post_if_green), close old cards, send inspector the key. Monitor by04s61fa (30 min).
- TASK 1568 DONE: 1564->1582, 1558->1583 (closed), 1559->1584 (PR 1562 Fixes #1584, branch lane/1559). 1571/1579 relinked, 1582+1584 released.
- Filed #1576 (#796 blocked by it), #1577, #1578.

## 2026-12-01 19:36
- 1543: cloud-fix sent (private-name word on FLOW.md line 111); needs review + new owner card. 1552: cancelled shard rerun; when green post card. Sent inspector the repo-move dated table. Trio rename #1580; lost-question bug #1579.

## 2026-12-01 19:44 (context over 150k: refresh is fine now)
- Open for the owner via inspector: PR 1575 card fcbe77777278; 1552 (review started 19:5x for new head, card after green+PASS); 1543 (cloud-fix running, then review + card). 1567 script written, owner runs it. Usage fixes: #1587, #542 in #1489 (P1). Filed #1586.
- Usage RED 116%: lanes at floor, non-urgent already waits; did NOT switch lanes-mode save. No new monitors (report 1512).

## 2026-12-01 19:58
- PR 1575 merged; #1586 (two push keys script, P1): send owner the script via inspector once merged. PR 1585 card 34dc161e0d00 with inspector. Repo-move dates approved, on #796. 1567: owner added the cloud secret; check runs at cloud session start (401 reopens #1567), not verified.

## 2026-12-01 19:59
- HOLD the #787 yes/no until executor TASK 787 plan (child name in public INFRA) is in (inspector). It may move the 2 Dec repo-move step. PR 1585 merged.

## 2026-12-01 20:02
- 1379 starts reset ONCE (reason: conflict with #1575); no second reset. #1586 Blocked by #1379. 1552 card -> inspector at once when review PASS+green. HOLD asking PR 1589 (#977) until 1552 merged. #1594 express run started (run-1594).

## 2026-12-01 20:05
- PR 1543 merged, #1378 closed. Repo-move step 1 left: #1379 (PR 1552, resolving), #1576. #1594 and #1595 express runs started.

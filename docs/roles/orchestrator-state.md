# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-01 21:40 (read this first)
- PRIVATE item: read C:/Users/97254/.oren/reports/orchestrator-private-1614.md first (local file; it holds the open work and the pending one-shot reminders, re-create them if lost). Nothing about it goes into this file.
- Other crons (session-only, RE-CREATE if lost): 2 Dec 00:13 one-shot: #1332 step 5, 24 h check of #1335 -> close, unblock #1322.
- Merged today: PR 1552 (#1379 closed), 1596 (#1594 closed), 1600 (#1588 P0); #1602 DONE 21:35 (deploy running; close needs a LIVE line). Express/P0: #1608 (PR 1612 in a FIX round, CI red, runner handles), #1613 (rest of save, Blocked by #1608), #1601 started.
- Filed: #1606 (fresh public repo plan replaces the rename; notes on #796/#797, #797 Blocked by #1606), #1609 (handoff save fails), #1610 (slow mode stalls merges; 1596/1600 merged by hand), #1607 (agent approves Tier R; needs the owner's OK itself), batches #1599/#1605.
- PR 1589 (#977): cloud review started (head 49c9eb49, T1 PASS). After a PASS: card via runner.merge_ok_post_if_green, send the inspector the key.
- PR 1574 (#1557) tester session 'waiting on a human'; PR 1562 waits for the T2 tester; the watchdog 'PRs wait for review' for them is the known false alarm #542.
- Still open: #1576 then #796 step 1; #1586 owner script (send to the owner when merged). #787 text clean-up 2 Dec (owner approves the list first); old repo 'a' is private.
- Usage: RED, 1 lane, express items ignore it. Not verified: #1483 weekly usage review 3 Dec 09:00 (no check exists).

## Update 2026-12-01 20:16 (after restart)
- Cron 00:13 re-created (95f58f39, session-only).
- PR 1552 head 1ec8f215 CI red (budget names moved console suites; infra-no-game-tree test; shards). Cloud fix started 20:1x. All #1379 merge cards so far are stale; inspector told not to ask them.
- P0 #1588 started 20:13. Inbox asked to batch small ready issues.

- Owner (via inspector, 1 Dec): #1601 + #1602 express. #1602 started (run-1602); #1601 after #1594/PR 1596 merges. Batches #1599, #1605 (owner-merge) filed.

- Owner (via inspector, 1 Dec): #787 text clean-up 2 Dec, owner approves the list before any change; executor makes old repo 'a' private; fresh-INFRA-repo question still unanswered.

- Owner (1 Dec): end of move = FRESH public tools/backlog repo, old INFRA private archive, NO rename. Filed #1606 (plan+tasks); notes on #796/#797; #797 Blocked by #1606. Old repo 'a' is private now.

- 20:34 PR 1552 MERGED on owner OK, #1379 closed. Next: #1586 script (send owner when merged), #1576 (blocks #796), then PR 1589 (#977) may be asked.

- 20:44 Owner URGENT: log (#1602 P0) and save (#1608 P0), both express, both running (run-1602, run-1608). PR 1596 merged, #1594 closed; #1601 left to the runner (express). #1607 queued (no-automerge). #1609 filed (handoff push fails). #1557 tester session waits on a human; requeued.

- 20:52 PR 1600 (#1588 P0) merged. #1610 filed (slow mode stalls merges). PR 1612 (#1608) covers part only; rest = #1613 (P0 express, Blocked by #1608). PR 1611 (#1602) in review. Executor 1608 report has a private finding the inspector handles; never put it on GitHub.





## HANDOFF 2026-12-01 20:11 (read this first)
- Cron (session-only, RE-CREATE): was e8162c6f, one-shot 2 Dec 00:13: #1332 step 5, 24 h check of #1335 (Due line in its body) -> close, unblock #1322.
- INSPECTOR asks the owner all merge OKs one at a time; send it the card key. Merge only with merge.py after owner_q.py gate = OPEN. A new head needs review + a new card; no card for a held green PR -> runner.merge_ok_post_if_green.
- Merged today on owner OK: 1536, 1544, 1551, 1575, 1585, 1543. No merge OK waits now.
- Repo-move dates APPROVED (recorded on #796). Left of step 1: #1379 (PR 1552 conflicting with #1575; starts reset ONCE, no second reset; ask owner at once when its card exists) and #1576 (#796 blocked by it). #1586 (push-keys ready script, P1) Blocked by #1379; send owner the script when merged. Do NOT ask PR 1589 (#977) before 1552 merges.
- HOLD the #787 yes/no until executor TASK 787 plan (child name in public INFRA) is in.
- #1588 P0 (live tour: read-question help not spoken) set ready,pack,opus: live = c0859fd, already has #1544. Not yet seen started.
- Express runs started: #1594 (finished things repeat), #1595 (play-review skill). Queued: #1597 (skills; folds #1476, removed from batch #1484), #1580 (trio names בּוֹנִי/גַּלִּי), #1577 (credit reviewer tools; lane stays OFF; then owner re-runs compare), #1579, #1587, #1578, #1582.
- PR 1562 (#1584) waits T2 tester (1 lane); PR 1574 (#1557) needs re-test. Hold reasons noted on both.
- #1567: owner added cloud secret; cloud sessions check at start (401 reopens it); not verified.
- Chain #1336..#1342, #1285: keep chained (decided; #1340 stays too).
- Usage: RED (116%% projected), 1 lane, lanes-mode save NOT set. One-line replies to routine notices, no own monitors (report executor-1512).
- Known false alarm: WATCHDOG 'PRs wait for review' for PRs waiting on owner/tester (#542, fix in batch #1489).
- No PushNotification tool. Owner asked for a plan table in replies; he opens /lanes himself.
- Still for the owner later: GitHub edit history cleanup is done by delete+refile (#1582-#1584 replace #1564/#1558/#1559); #1568 gap filed.
- Not verified: #1483 weekly usage review 3 Dec 09:00 (no check exists).

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- no-automerge / owner-merge: do not remove labels. Do not edit owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. NEVER change or probe the safety stop; lanes limited by the governor are intended.
- Never label batch members blocked. Send the inspector a summary after owner decisions.
- Owner (30 Nov): usage savings first; limit only SELF-STARTED work; owner-applied changes come as a ready script.
- Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Older history: orchestrator-state.full-*.bak

## Update 2026-12-01 21:50
- PR 1616 (#1614 part 1) MERGED 21:45 (PR body needed 'Refs #1614' for the card gate). local-1614 (t584) writes the key-rotation script; tell inspector when ready. PR 2/3 only on my go.
- Open PRs: 1612 (#1608), 1615 (#1601), 1589 (#977 cloud review), 1574/1562 (tester). #1568 labelled ready-for-agent,P1,pack.
- Usage OVERUSE alarm 125%: lanes at floor; orchestrator context 196k (biggest control burn): keep replies short, no own polling, restart fresh.
- Crons: 00:13 #1335 check (verify exists), 3 Dec 16:07 reminder, #1483 3 Dec 09:00 has no check.

## Update 2026-12-02 00:51 (2 Dec, read first)
- Merged tonight: 1616 (#1614 part 1), 1612 (#1608), 1615 (#1601), 1589 (#977), 1622, 1627 (#1610). Rotate-keys to-do closed. #1335 closed, #1322 unblocked.
- Waiting for owner merge OK (inspector asks one round): PR 1623 (#1607, ask card 528dd77905d7 only), PR 1628 (#1577, card 670bab1b4cd7), #1619 card 88fdb2cdcd13. After OK: merge.py N, then #1618 unblocks after #1601 LIVE check.
- Running: #1619, #1617 (PR 1631), #1613 (PR 1620 fix round), #1577. Testers wait (1 lane): PR 1562, 1574 (#1624 fixes). #1610 merged.
- PRIVATE 1614: see C:/Users/97254/.oren/reports/orchestrator-private-1614.md. PR 2/3 only on my go to t584 (save sitting Thu 3 Dec evening).
- Filed: #1624 (tester without lane), #1625, #1626, batch #1629; #1568, #1593 ready. Retro 1621 processed.
- Usage RED/OVERUSE (140%, base burn 1%/h, 0 lanes): orchestrator context huge, asked for restart. Not verified: #1483 usage review 3 Dec 09:00; crons session-only (3 Dec 16:07 reminder: re-create).

## HANDOFF 2026-12-02 01:16 (final, read this first)
- Everything in the "2 Dec, read first" block above still holds. Since then: runner started #1606, #1557 (tester for PR 1574), #1597, #1624; #1607 started again (PR 1623 head b3e126a4).
- Owner cards waiting (inspector asks one round): #1607 PR 1623 card 528dd77905d7 (ignore ea3263dcfe10, d580dffe2161), #1577 PR 1628 card 670bab1b4cd7, #1619 card 88fdb2cdcd13. After each OK: merge.py N (PR body needs 'Refs #n' for the gate).
- PR 1562 / 1574 wait for T2 tester TEST: PASS for the current head; merge only then.
- Check LIVE of #1601 (merged 1615) then #1618 unblocks. Console fixes #1617 (PR 1631) / #1619 in flight.
- Usage OVERUSE 140%: orchestrator context huge; this restart is the fix.

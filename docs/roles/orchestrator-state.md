# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-01 07:12 (read this first)
- Crons (session-only, RE-CREATE if lost): 2 Dec 00:13 (id 54623894): #1332 step 5, the 24 h check of #1335 (applied 30 Nov 23:58; first call ~53.7k, commented). Daily report line passes -> close #1335, unblock #1322. Chain #1336..#1342 and #1285 wait by rule.
- Owner: NO merge-OK question open. Merged 1 Dec ~07:04-07:11 with his OK: PRs 1490, 1462, 1499, 1505, 1494, 1509. Stale cards closed (not owner answers).
- API credit lane stays OFF until #1511 (express, review notes) merges. Then: credit_review.py compare on a few reviewed PRs, enable (owner showed auto-reload is OFF at 07:08, so autoreload_off_confirmed may be set), console balance check on the first real run. Credit expires 22 Dec. Key in ~/.oren, never print; amounts never on GitHub.
- Night pause cause = night floor 0 on old lane burn + stale governor.json; fix is #1491 (express, ready-for-agent P1).
- Token waste: #1513 filed (owner yes). Meanwhile: batch reads, time in the same command, few self-made crons, short turns.
- Open work: #1485 (PR 1498) fix/CI; #1375 running.
- NOT verified: that the PC checkout and running watchdog/runner loaded the merged code; that the watchdog runs the #1483 weekly review (first 3 Dec 09:00, look for the 'Usage review' issue).

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS. Merge only with tools/runner/merge.py.
- no-automerge / owner-merge: do not remove labels. Do not edit owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. NEVER change or probe the safety stop; lanes limited by the governor are intended, never force them.
- Plan table in owner replies; send the inspector a summary after owner decisions.
- Owner (30 Nov): usage savings first; limit only SELF-STARTED work; owner-applied changes come as a ready script.
- WATCHDOG 'PRs wait for review' on owner-merge PRs is false (#542, batch #1489). Held owner-merge PR with no card: post with runner.merge_ok_post_if_green (head reviewed and green only). Seen twice 1 Dec (1505, 1509).
- No PushNotification tool in this session. Observer 'merge now' lines: never merge without TEST: PASS / owner OK.
- Older history: orchestrator-state.full-20261201-0712.bak

## 2026-12-01 07:17
- #1485 parked at 10 starts. Cause found and commented; left: deploy.sh conflict + review + test. Decided: NO reset today; combined into new cron (2 Dec 00:13, replaces 54623894): #1335 check + one reset of #1485.

- #1516 (express, owner lane-floor rule) set ready, P1, Blocked by #1491 (PR 1515, building): same governor code, run one after the other.

## 2026-12-01 07:4x
- MY MISTAKE: `blocked` on batch members -> auto-resume started a sonnet resolve of PR 1498 under #1451 (07:40, left running: start already spent). Members back to no ready-for-agent/blocked (never label members blocked). Bug filed. New cron 00:13 2 Dec replaces 47f6a5be (#1335 check + PR 1498).
- #1491 merged 07:36; #1516 started.

## 2026-12-01 08:34
- Restarted from handoff. Cron re-created: e0281043, 2 Dec 00:13 (#1335 check; PR 1498 merged, #1485 closed, nothing left there).
- API credit compare: the auto mode classifier DENIED running it from this session; do not retry. Script for the owner: tools/runner/.runs/credit_compare.py (owner to-do added, #1460). After both lines come back SAME: switch on in config.toml.
- Batch check: nothing groupable (runner issues chained 1472->1473->1474; #1507 fixes the repeat nudge).

## HANDOFF 2026-12-01 13:49 (read this with the notes above)
- OWNER, open, ask ONE at a time (cards posted in the questions list; 1 = approve, 2 = not now; recommended approve):
  1) PR 1536 (#1372 repo-move switch safety checks; merging does not run the move; PASS-NOTES, 3 rare-case notes to handle before the move runs). ASKED in chat, no answer yet.
  2) PR 1544 (#1540 live tour waits longer for voice clips; rerun on live passed twice).
  3) PR 1543 (#1378 INFRA tools/CI stop depending on the game folder; PASS-NOTES).
  4) credit compare: owner runs  ! /c/Users/97254/miniforge3/python.exe tools/runner/.runs/credit_compare.py  (classifier denied it to agents; do not retry). Both SAME -> switch [credit_review] on. Credit: notes say expires 22 Dec, owner screenshot shows only next credit 29 Dec: unverified.
  Merge with tools/runner/merge.py only after his OK. WATCHDOG 'PRs wait for review' / idle escalation for these three is false (#542).
- Cron (session-only, re-create if lost): e0281043, 2 Dec 00:13: #1335 24 h check (also Due line 00:15 in the #1335 body) -> close, unblock #1322.
- 12:11 live tour fail: automatic undo reverted #1376 (tooling, not the cause); #1376 restarted. #1541 (undo blames wrong merge) running; #1540 live failure did not repeat.
- Today also: #1531 queue split fix merged; filed #1523 (in batch #1546 with #1504, #1507); #1512 closed; parked dates on #1035/#1103/#1332.
- Usage: orchestrator share ~65% (fix #1513 ready, not started); week 42%, governor 1 lane. Keep replies short, no needless checks.
- Not verified: #1483 weekly usage review runs 3 Dec 09:00 (no check exists).
- No PushNotification tool. Owner asked for plan table in replies; he opens /lanes himself.

## 2026-12-01 13:51
- Restarted from handoff. Cron re-created: 405e2870, 2 Dec 00:13 (#1335 check; replaces e0281043).
- Owner gates for 1372/1540/1378 (PRs 1536/1544/1543) still CLOSED; asking one at a time, 1536 first.
- PRs 1551 (PASS T0) and 1552 are with the runner; no manual review needed. Batch check: nothing groupable.

## 2026-12-01 15:44
- Owner merge-OK waiting, ask one at a time: 1536 (asked), 1544, 1543, 1551, 1552 (new card for head 272a0d60; old card stale); then credit compare script; then privacy: GitHub edit history of #1558/#1559 still holds the name (name removed from live text; gap filed #1568).
- #1559 design changed after PR 1562 was built: cloud-fix sent.
- Watchdog hung ~15:08-15:41, restarted; no PushNotification tool, told owner in chat.

## 2026-12-01 16:54
- 1558: starts reset ONCE (inspector note, express P0); if parked again, do not reset again without a new reason.
- cloud-fix sent for 1561 (PR 1570) and 1558. PR 1569 merged (1565), deploy ok; no LIVE line seen yet. Owner push reminders (#1372, #1540): no push tool.

## HANDOFF 2026-12-01 17:37 (read this first)
- Cron (session-only, RE-CREATE): was 405e2870, one-shot 2 Dec 00:13: #1332 step 5, 24 h check of #1335 (Due line in its body) -> close, unblock #1322.
- OWNER, ask ONE at a time (7): 1) PR 1536 (asked, unanswered) 2) PR 1544 3) PR 1543 4) PR 1551 5) PR 1552 (use the NEW card, head 272a0d60) 6) he runs  ! /c/Users/97254/miniforge3/python.exe tools/runner/.runs/credit_compare.py  (agents denied; do not retry) 7) GitHub edit history of #1558/#1559 still holds the child name (live text cleaned; gap filed #1568). Merge only with merge.py after his OK. WATCHDOG PR/idle alarms for these are false (#542).
- Open: PR 1562 (1559, redesigned) waits for T2 tester; PR 1563 (1558, express P0) conflicting, starts reset ONCE, in queue (no second reset without new reason); PR 1570 (1561) tester fix sent to cloud, needs re-review/test.
- Merged: 1569 (#1565, deploy ok, no LIVE line seen), 1572 (#1567, merge ok, deploy not checked).
- Watchdog hung ~15:08-15:41, restarted, console sync recovered. No PushNotification tool (owner push reminders #1372/#1540/#1378 not sent).
- Usage: OVERUSE alarm, base burn; keep replies short. Owner asked for a plan table in replies; he opens /lanes himself.

## 2026-12-01 17:38
- Restarted from the 17:37 handoff. Cron re-created: e8162c6f, 2 Dec 00:13 (#1335 check; replaces 405e2870).
- Batch check: nothing groupable (only 1564, 1542, 247 unblocked, different areas). Owner asked about PR 1536 again (1 of 7).

## 2026-12-01 19:05
- Owner question 7 (edit history holds the name) now also covers #1564 (inbox cleaned live text). #1563 merged; deploy/LIVE not checked. #1562 waits T2 tester; #1552 new head 55d81e1f (check card/review before asking). Question 1 (PR 1536) still unanswered.

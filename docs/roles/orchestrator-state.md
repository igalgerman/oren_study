# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-01 01:40 (HANDOFF NOW) read this first
- RE-CREATE cron (session-only, lost on restart): 1 Dec 05:37, #1007: the owner allowed exactly ONE tester start after 05:30 (PR 1443, review PASS-NOTES, no TEST PASS for its head; ignore the AI observer 'tester passed'). Merge only with merge.py after TEST: PASS. No other starts for #1007.
- Morning, one by one: 1) merge-OK PR 1462 (#1460 API review lane; recommend yes; head moved to 05fb09f) 2) merge-OK PR 1490 (#1482 usage findings). Both owner-merge: watchdog 'waiting review' nudges for them are false (#542, batch #1489).
- After 1462 merges: run credit_review.py compare on a few reviewed PRs, then switch on, with a console balance check on the first real run. API key saved in ~/.oren (never print). Amounts never on GitHub.
- Merged tonight: #1383 #1334 #1466 #1444 #1331 #1450 #1352 #653 #1483, PR 1481 (#1478), PR 1480 (#1337 pace target). Since 00:35 pace 'ahead +4.6' and 0 lanes: likely intended; do not force lanes.
- Safety stop: the owner raised it himself to 45% until 05:30. NEVER change or probe it (permission denied twice tonight on that and on the watchdog process).
- #1483 weekly review: first run 3 Dec 09:00; NOT verified that the running watchdog loaded it; look for the 'Usage review' issue that day.
- Owner applied the #1335 script; measure the real start-up prompt size after a refresh and comment on #1335.
- run-pass failed and recovered more than once tonight, cause unknown; file if it repeats after the slowdown.

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS. Merge only with tools/runner/merge.py.
- no-automerge / owner-merge: do not remove labels. Do not edit owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Never run recover.py without refresh/--open/--install. Plan table in owner replies; send the inspector a summary after owner decisions.
- Owner (30 Nov): usage savings first; limit only SELF-STARTED work; owner-applied changes come as a ready script.
- Older history: orchestrator-state.full-20261130-2350.bak

## 2026-12-01 ~01:50 after restart
- Done: #1007 tester cron re-created (558fde06, 1 Dec 05:37, session-only). Merge-OK questions on the card: PR 1490 (a56768e510f1), PR 1462 (de0d1f1df84d, posted now). Background watcher booax12mu waits for an answer; then merge with merge.py.
- Batch check: no new batch (the free small ones are chained #1472 -> #1473 or share no area).

## 2026-12-01 ~03:05
- #1335: measured ~53.7k first call (commented). 24 h check due after 1 Dec 23:58; cron a6537488 (2 Dec 00:13, session-only): pass -> close #1335, unblock #1322. Chain #1336..#1342, #1285 waits by the #1332 rule, not stuck.
- Executor refreshed by recover.py refresh (was 173k).

## 2026-12-01 ~05:20
- PR 1462 head now 98ba994 (PASS-NOTES, 11 checks pass). New merge-OK question 9ed43bbf8750; the old de0d1f1df84d is stale (noted on #1389). PR 1490 question a56768e510f1 unchanged. No answer watcher (stopped for low memory).

## 2026-12-01 05:38
- #1007: the ONE allowed tester started 05:37 (session test-1007, T2, head 41c429a). Never start another. Result = TEST: line on PR 1443; PASS -> merge.py 1443. Check cron set for 06:23.

## 2026-12-01 05:42
- PR 1443 MERGED 05:40 (TEST: PASS), notes added to #1463. Cron e547ad81 06:08: deploy of a3a4f29 + the re-run on PR 1494.
- #1424 reopened as P1 (family-sync flake, maybe time of day). Merge-OKs waiting: 1462, 1490, 1499 (newest cards), 1494 once green.

## 2026-12-01 06:09
- PR 1443 live (deploy 031ef62, production tour passed ~05:56). PR 1494: re-run red, branch updated from main; cron 06:27 checks it. #1485 auto-resumed (8/10 starts); if parked, decide by hand.

## HANDOFF NOW (read this first; replaces earlier 1 Dec notes)
- RE-CREATE one-shot crons (session-only, lost on restart):
  a) 1 Dec 06:27: check PR 1494 once (updated from main 06:08). Green -> merge-OK card for the current head (runner.merge_ok_post_if_green only if reviewed, or later commits only merge main). Red on family-sync -> one line on #1424, start nothing.
  b) 2 Dec 00:13: #1332 step 5 24 h check (#1335, applied 30 Nov 23:58; measured ~53.7k first call, commented). Pass (daily report line) -> close #1335, unblock #1322. Chain #1336..#1342, #1285 waits by rule.
- Done: PR 1443 (#1007) merged and live (deploy 031ef62, production tour passed ~05:56). The one allowed tester for #1007 is used; never start another.
- Owner merge-OKs waiting, ask ONE by one (answer only on the console card, NEWEST card per PR): 1) 1462 (API review lane, head 98ba994; recommend yes) 2) 1490 (usage savings, newer head 72e1ceb; recommend yes) 3) 1499 (#1381 cleanup needs a real yes) 4) 1494 once green. Old cards for 1462/1490 are stale (noted on #1389).
- After 1462 merges: credit_review.py compare on a few PRs, then enable with a console balance check on the first real run. Key in ~/.oren, never print; amounts never on GitHub.
- No answer watcher (stopped for low memory; do not restart unasked). When the owner says they answered: merge.py <pr>.
- #1485 (PR 1498): runner auto-resumed at fix 06:06 (do not start a second fix). 8/10 model starts used by then; if parked, decide by hand.
- #1424 reopened as P1 (family-sync flake, 5 PRs). Filed #1504 (run-pass fails without cause). WATCHDOG 'PRs wait for review' on owner-merge PRs is false (#542, batch #1489).
- Observer 'merge now' lines: never merge without TEST: PASS / owner OK. No PushNotification tool in this session.
- Lanes limited by the governor (week ahead of pace): intended; never change or probe the safety stop.

## 2026-12-01 06:12 after restart
- Crons re-created (session-only): 3c98ad0c (1 Dec 06:27, PR 1494), 54623894 (2 Dec 00:13, #1335). Both from the list above.
- Merge-OKs still unanswered (1462, 1490, 1499); asked the owner one by one, starting with 1462. No answer watcher.
- #1485 auto-resumed at fix 06:06; do not start a second. PR 1505 (#1377) in the runner review. No new batch (free small ones are chained or no shared area).

## 2026-12-01 06:27
- PR 1494 green + PASS-NOTES: card cc92a6ca3180 posted; cron 3c98ad0c done (deleted). PR 1505 (#1377) card c6de88718dd3 posted. Only cron left: 54623894.
- Merge-OK queue for the owner, one by one: 1462, 1490, 1499, 1505, 1494. No answer watcher.
- 06:25 alarm digest: old or already explained; nothing forced. #1485 fix not yet running (only #1424 building): check lanes next turn.

## 2026-12-01 07:04
- Owner OK for PR 1490 (relayed by inspector): merged 07:04 with merge.py, #1482 closed. NOT verified that the running watchdog/runner loaded it. Queue left: 1462, 1499, 1505, 1494.

## 2026-12-01 07:1x
- Owner OKs relayed by inspector: 1462, 1499, 1505 merged ~07:05. Only 1494 waits (card cc92a6ca3180).
- 1462 lane stays OFF until #1511 (review notes, filed) is merged, then compare run + owner to-do (compare + auto-reload flags, #895) + console balance check on the first real run.
- Night pause cause: night floor 0 (see #1491, extended into the express fix, ready-for-agent P1).

## 2026-12-01 07:07
- PR 1494 merged 07:06. No owner merge-OK waiting. Open: #1485 (PR 1498) fix, #1511, #1491 express. Verify later that the PC checkout/watchdog run the merged code (not verified).

## 2026-12-01 07:1x
- #1511 now express (credit expires 22 Dec). Owner showed the billing page 07:08 (via inspector): auto-reload is OFF, so autoreload_off_confirmed may be set when the lane is turned on after #1511 (no separate ask). Then compare run first, console balance check on first real run.

## 2026-12-01 07:2x
- #1512 findings queued as #1513 (owner yes, via inspector). Meanwhile: batch reads, get time in the same command, fewer self-made crons.

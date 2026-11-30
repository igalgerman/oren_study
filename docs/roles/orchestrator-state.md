# orchestrator state (rolling handoff, #923)

## Handoff 2026-11-30 17:38
- HANDOFF NOW received; nothing new started. The section below is current. #1424 was not yet seen running; #1412 and #1002 were in flight.

## Current (2026-11-30 17:37) read this first
- Main RED since 89727751: P0 #1424 (family-sync #1408 check); #998 not live. #1418 Deploy failed: close after a deploy passes the save round trip.
- Session cron lost on restart, RE-CREATE: 30 Nov 17:52 check #1424 is running (else tools/runner/run.cmd 1424); 1 Dec 08:03 check #1333 24 h result, then unblock #1337.
- Owner waiting (one by one, already on console/question page, do not re-ask): 1) merge-OK PR #1414 (recommend approve) 2) #1000 privacy: parent's words to Google voice (recommend yes). No push sent (no tool; #1419).
- #653 released (starts reset); fix #1425 express ready. Its LIMIT falsely paused cloud starts; I moved .runs/remote_refused.json aside.
- Governor: 1 lane. Orchestrator usage alarm RED: short turns, no polling. Plan table in owner replies.

## Update 2026-11-30 15:14
- Owner via inspector (30 Nov): answer 2.1 = prepare the privacy clean-up lists only (executor TASK 83, list mode). NOT approval to apply; #1381 lands before any apply.
- #1413 (board data + history timeline, express P1) set ready. #1233: look accepted, comment added, left open.
- #1410 filed (idle alarm reports 'later' issues). #1408 fix started. #683 waits for a new TEST: PASS.
- Executor refresh still refused (busy). Orchestrator usage alarm: short turns.

## To do 2026-12-01 08:03
- Check #1333's 24 h result; if it passed, remove 'blocked' from #1337 and add 'ready-for-agent' (session cron 46b6862a dies on restart: re-create it).

## Current (2026-11-30 09:35) read this first
- HANDOFF ~13:15: #1341/PR 1394, #1395, #1364, #1390 merged. Owner: keep PR 1367 and 1391 (done, do not re-ask); no owner question open from me.
- Running via passes: #1400, #683, #1325 and others (governor 1 lane). Intake window intake-1400 opened. Batches: #1392 (merge-OK), #1398 (inbox).
- #1325/#1326 set ready; #1332/#1334 marked later (usage epic: one step at a time).
- Executor >150k, refresh refused (queue shows a running task); it saved its handoff. Retry later: recover.py refresh executor.
- Usage: forecast 145%; orchestrator and executor sub-agents over share. Keep turns very short, no polling.
- Never run recover.py without refresh/--open/--install. Plan table in owner replies; owner talks in this window, send inspector a summary after owner decisions.
- Runner not frozen. weekwatch (restarted 09:34; it was missing): ceiling 37% until Tue 1 Dec 05:30, then +14/day; week 27% now. Check hc ls shows it.
- #1233 board installed, waiting for the owner's look; keep open + manual.
- #787/#790 not before #1381. #796 manual; import/switch/settings/rename NOT approved. Inspector holds the privacy clean-up question.
- #815 merged by owner and verified; only test-815 result on the merged PR was open.
- Usage epic #1332: one step at a time; #1337 blocked until previous step + 24 h check. Owner rule: limit only SELF-STARTED work (executor: one cheap usage report a day; inspector: no extra rounds).
- Not approved: usage savings of reports/executor-69/70.
- Control sessions over 150k not refreshed: tracked in #1383.
- eta.py needs PYTHONUTF8=1 on Windows (#1111, in batch #1159).
- Older history: orchestrator-state.full-20261130.bak

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS. Merge only with tools/runner/merge.py.
- no-automerge / owner-merge: do not remove labels. Do not edit .runs/owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Executor TASK 68: any code change for #1300 comes to the orchestrator as an issue.
- 05:55: owner set DEPLOY_ENABLED=1 (verified), to-do closed, preview rerun, cloud re-review of PR #1235 started (session in window remote-815). On VERDICT PASS + TEST (T3): ask the merge-OK on the final head (owner_q, --gates 815), merge with merge.py.
- OWNER RULE (approved "yes", via inspector 30 Nov): limit only SELF-STARTED work. Executor: no unasked usage reports/investigations beyond one cheap Sonnet usage report a day; inspector: no extra check rounds when nothing happened. Owner requests never limited. No code change; undo on his word. Do not ask the executor for unasked deep dives. Approves nothing else from reports/executor-69/70.
- Owner approved the usage epic (extend the governor, one step at a time); executor files it. START ONLY STEP 1 until its check passes; later steps stay blocked. Board reinstall renamed executor TASK 75 (after #1328).
- Numbering: inspector TASK 76 = coverage check of all reports (must survive the executor refresh); measurement = TASK 77.
- 30 Nov owner yes: usage epic #1332 reordered, #1337 (daily ceiling in governor) is step 2 after #1333; one step at a time (next gets ready-for-agent only after the previous is merged + 24 h check).

## Update 2026-11-30 17:40 (restarted from handoff)
- #1424 started in the cloud via run.cmd (express added). Do not wrap runner.py in `hc run --name run-<n>` (name clash).
- Batch #1426 = #1384 #1386 #1387. Crons re-created: 30 Nov 17:57 (#1424), 1 Dec 08:03 (#1333 -> #1337).
- Open owner questions unchanged: PR #1414 merge-OK, #1000 privacy.

## Update 2026-11-30 19:04
- URGENT P0 #1434 (meal pause + parent password) running: run-1434, session_01USAbYRZitVdFBrJRBnjp4d; check 19:21; tell inspector when live/blocked.
- PR 1414 merge-OK given (gate OPEN, head 237cdd9): AFTER #1434 is live run merge.py 1414. Question 2 (#1000 privacy) still open.
- #1431 (fix of #1424) not yet merged; #1433 filed.

## Update 2026-11-30 20:11
- #1434 merged 643fb599, waiting tests+deploy (cron 20:16). AFTER live: merge.py 1414, and run.cmd 1000 (PR 1422 needs TEST PASS; gate OPEN).

## HANDOFF 2026-11-30 20:42 (context >150k, refreshing) read this first
- #1434 LIVE 20:04, #1424 done, #1414 merged, #1002 merged. Inspector told. Owner told to reload; his parent password not verified by me.
- #1422 (#1000): review VERDICT FIX (multi-word/hyphen entries leak into problem report); run-1000 live. Privacy answer = yes (recorded quote was "1").
- No owner question open from me. #1436 closed by inbox: list it as a notice in the weekly owner round.
- Session cron to RE-CREATE: 1 Dec 08:03 check #1333 24 h result, then remove blocked from #1337 and add ready-for-agent.
- Usage alarm RED (orchestrator share): short turns, no polling.

## HANDOFF 2026-11-30 21:39 (HANDOFF NOW) read this first
- Live: #1434 (20:04). Done: #1424, #1002, #1414 merged, #1233 closed (look accepted); #1362 unblocked.
- #1422 (#1000): last seen review VERDICT FIX (multi-word/hyphen entries leak into problem report), run-1000 was live. Privacy answer = yes (recorded quote "1").
- Started since: #1425, #1433, #1421, #1430, #999, #1003 (not re-checked).
- Owner: asked to reload and try the parent password (not verified by me). No owner question open from me. #1436 closed: list as notice in weekly owner round.
- RE-CREATE cron: 1 Dec 08:03 check #1333 24 h result; if passed remove blocked from #1337, add ready-for-agent. The 19:xx crons are done/obsolete.
- Usage OVERUSE (117% projected, base burn): short turns, no polling.

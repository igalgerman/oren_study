# orchestrator state (rolling handoff, #923)

## Current (2026-11-30 09:35) read this first
- ~13:06: #1341 / PR 1394 merged (tester T3 posted 11:58). Orchestrator refresh started. New: intake-1400 window (voice end event bug).
- LATEST: #1395 merged. #1341 tester retried once (run-1341); if no TEST line again: park, investigate tester. Orchestrator >150k: refresh after run-1341 ends (it is a child window of the old orchestrator). weekwatch now started detached. Executor over 150k, busy.
- 11:30: #1395 express running (owner "yes fix it"). Owner keeps 1 lane unless they say. Inspector given a summary of the owner chat.
- 11:25: owner said keep for both PR #1367 and #1391 (merged without OK); no owner question open from me. #1390 merged; manual removed from the held issues.
- PR #1394 (#1341) waits for TEST (T3, test-1341); runner times out ~11:35 -> blocked. Never merge without TEST: PASS. #1395 (P1, lane held after PASS), #1396 filed.
- Runner not frozen. weekwatch (restarted 09:34; it was missing): ceiling 37% until Tue 1 Dec 05:30, then +14/day; week 27% now. Check hc ls shows it.
- Batched #1252 #1389 #1359 into #1392 (owner-merge).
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

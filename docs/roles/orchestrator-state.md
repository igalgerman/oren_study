# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-11-30 23:44 (context >150k) read this first
- RE-CREATE cron: 1 Dec 05:37: #1007 owner allowed exactly ONE tester start after Tue 05:30 (PR 1443, review PASS-NOTES on 41c429a, no TEST PASS; ignore AI observer 'tester passed'). Merge only with merge.py after TEST: PASS. No other starts / no starts.py reset beyond that one.
- 08:03 check for #1333/#1337 is obsolete (owner unblocked #1337, #1331).
- Savings first (owner): #1383, #1466, #653 merged; #1334 (PR 1469) running; runs started #1478 (4 savings, owner yes), #1337, #1331. #1460 after them: blocked+manual, run stopped, PR 1462 waits for owner merge-OK (head 947ced0); no model starts on it before the savings. Then #1464, #1465.
- API key saved (~/.oren/anthropic_key, never print). Switch on only after #1460 merged; first real run: console balance check. Grants in ~/.oren/api_credit.json (amounts never on GitHub). #1352 merged, off by default.
- Safety stop: owner raised it himself to 45% until Tue 05:30. NEVER change it myself (permission denied tonight).
- #1444 merged and done (live not checked); #1450 merged (live not checked). Executor refreshed; TASK 89 running.
- Owner to-do items added this evening: two. No other open question from me.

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
- Older history: orchestrator-state.full-20261130-2350.bak

## Update 2026-11-30 23:53 (supersedes older run status above)
- Owner: tonight priority = fixes, usage saving first, within the safety stop; no owner questions that can wait for morning.
- Done: #1383 #1334 #1466 #1444 #653. #1460 unblocked and running (PR 1462, owner merge-OK needed). Runs started: #1478 #1337 #1331 (PR 1479) #1482 #1483 (tell inspector only when the weekly schedule really exists).
- #1335: executor TASK 90 prepares a ready script (owner runs it, agents never); add owner to-do when ready. #1486 CLAUDE.md script rule (owner-merge). Inbox batches #1484 #1485.
- #1007: still the one tester start after 05:30 (cron to re-create after any restart).
- 23:58: owner applied the #1335 script (16 files). To do: measure the real first-call prompt size after the next window refresh, comment it on #1335 (below-40k target expected unmet).
- #1460: PR 1462 PASS-NOTES on 19712278; waits owner merge-OK (morning). Before switching it on: run credit_review.py compare on a few reviewed PRs, then console balance check.

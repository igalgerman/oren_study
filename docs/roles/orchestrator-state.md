# orchestrator state (rolling handoff, #923)

## PC RESTART (saved 2026-11-30 06:11, week 24%
week 23%) — read first
- Owner moved the old CLAUDE_CODE_OAUTH_TOKEN aside and restarts the PC. Check (do not print values) that new herdr terminals no longer inherit it.
- Runner NOT frozen. recover.py at logon reopens control tabs. After restart: `hc ls` must show watchdog and weekwatch (missing weekwatch = hc run --bg --name weekwatch --cwd C:\work\Oren_study C:/Users/97254/miniforge3/python.exe C:/work/Oren_study/a/tools/runner/.runs/week_watch.py). The lanes window starts by itself with a runner pass.
- OPEN: executor TASK 75 (board reinstall + on-screen check, #1233); TASK 77 measurement needs a NEW baseline (week % and time) AFTER the restart, old baseline 06:04/24% is void. The relogin script refreshed the executor (06:1x) and sent it TASK 76/75/77, then was stopped (inspector and orchestrator not refreshed; the restart does it). Ask the executor what is still open before resending.
- Check runs after restart: #1329 (run-1329), #669 (cloud), #815 PR #1235 re-review/TEST then merge-OK.

## UNFROZEN 30 Nov 06:04 (owner "yes", after signing in again: planTier max_20x)
- 1 lane, ceiling 37% until Tue 05:30; weekwatch + lanes windows running; owner_hold removed, recover.py restored. "We need to work during the measurement."
- MEASUREMENT baseline: 06:04 Israel, week 24%. Measure over >= 4 week points: work per 1% vs the old 5x week (method reports/executor-71.md); executor does it, cheap.
- Login caveat: new herdr terminals inherit CLAUDE_CODE_OAUTH_TOKEN (setup-token); do not delete it. Cloud starts strip it (remote.py).
- #1329 started (owner yes; #1331 keeps epic order). #744 answered yes -> #1343 (P1). Executor TASK 75 (board) + TASK 76 (measurement) are sent by .runs/refresh_after_login.py (window `relogin`: refreshes executor, inspector, orchestrator); check its output if a task never arrived. #815 PR #1235: re-review/TEST, then merge-OK.

## READ FIRST (saved 30 Nov ~05:51)
- Owner (via inspector, 30 Nov): NO 24%/25% safety point. Daily allowance 14 week-points: ceiling 37% until Tue 1 Dec 05:30 Israel, then 51, 65, ... 1 lane until reset. `weekwatch` window enforces it (hc ls must show it; missing = hc run --bg --name weekwatch --cwd C:\work\Oren_study C:/Users/97254/miniforge3/python.exe C:/work/Oren_study/a/tools/runner/.runs/week_watch.py).
- #815 / PR #1235: owner approved --init (1A) and favours the merge (4 approve; ask merge-OK on the final head). --init was REFUSED (App 403 on Actions variables): not worked around. To-do item added (owner sets DEPLOY_ENABLED=1). After it is set: re-review, then merge-OK question. PR comment has the code gap (init never reaches the to-do fallback).
- #1328 running (run-1328). AFTER IT MERGES: send executor a task to reinstall the factory board and check on screen that it is docked (owner does not see it). #1233 reopened, blocked by #1328, #1327.
- executor TASK 73: #1300 checks and close. #1329 filed (owner questions stay unposted, re-translated every tick, P1).
- #1295 (#1219) merged; real-run check open. #1317, #1324 merged. #1325, #1326 filed (after #1088 / PR #1321, needs T3 test).
- Not approved: usage savings 1-4 of reports/executor-69.md. #1310 is NOT a duplicate of #1088: keep.

## State
- #834 PR #1302 / merge gate #1299, #1301 (P1) queued.
- Pause rules: issue hits start limit twice; main red; real P0; control session >150k for 60 min. Week limit = the daily ceiling above.
- False alarms noted on #1288/#1290 (freeze-time idle/usage, canary overlap #1296, #1035 stuck, AI governor hour gap).
- Talk to inspector/executor with hc send. No PushNotification tool. Usage alarm on orchestrator: very short turns.
- Owner wants the plan table with status in every reply, issue numbers in plain words.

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

## After restart (2026-11-30 06:18)
- Restarted from handoff. Runner not frozen, 1 lane; weekwatch restarted. New terminal has no CLAUDE_CODE_OAUTH_TOKEN.
- Executor told: go TASK 75 + 77. Inspector told: nothing to unfreeze.
- run-669 re-attached (PR #1345, needs review/TEST). remote-815: new cloud re-review of PR #1235; on PASS + TEST ask merge-OK on that head.
- Watchdog 06:15: console failing, backoff: check if it persists.

## 2026-11-30 06:32
- Owner (via inspector): lane override removed, governor 2 lanes; #1333 then #1337 express. week_watch stays.
- #815 PR #1235: merge-ok question key 8bd568108add; cloud test-815 (T3) running, watcher in this session. Merge only with gate open AND TEST: PASS.
- #1233 board restyle: held (blocked, needs-orchestrator) until executor TASK 78 posts DESIGN SPEC; then unblock + run. Reopen if auto-closed before owner confirms the look.
- #1346 follow-up filed.

## 2026-11-30 06:37
- Owner merged PR #1235 (#815) by hand 04:36 UTC (043ffbe4) before a TEST line; question closed as moot. Background task waits for the first deploy; then check watchdog ticks (commit status 403?) and read the test-815 result on the merged PR; report to inspector.

## 2026-11-30 06:43
- #815 post-merge verified (deploy + tour green, watchdog reads statuses). Open only: test-815 result on merged PR (no watcher).

## Current (2026-11-30 06:49) — read this first
- Waiting on owner: merge-OK PR #1347 (#1299), key 7adba34e061b, posted by hand (bug #1349). After gate OPEN: merge.py 1347.
- #1233: PR #1348 merged, issue reopened + label manual; executor TASK 80 installs + compares screenshot; then ask owner to confirm look; never close before.
- Running: #669, #1333 (express), #1299 held. #1337 after #1333 + 24 h. Lane override removed; weekwatch on.
- No background watchers left. Orchestrator usage alarm: very short turns, no polling.

## HANDOFF (2026-11-30 07:05) — newest, read first
- Context >150k: stopped for a refresh. Owner open: merge-OK PR #1347 (#1299, key 7adba34e061b); merge with merge.py once the gate is open.
- #1233: fix round running (run-1233, 5 faults). After merge: reopen if closed, executor installs + screenshot compare, owner confirms look.
- Running #669, #1333; #1337 after #1333 + 24 h. #1349 filed. Inspector told HANDOFF NOW.

## HANDOFF (2026-11-30 09:13) — newest
- Open owner question: none from me. Inspector holds privacy clean-up question. #787/#790 must not run before #1381.
- #1233 fix round running: after merge reopen if closed, label manual, executor reinstalls + checks, then ask owner.
- Repo move: pre-flight fixes released (owner yes verified); #796 manual; import/switch/settings/rename NOT approved.
- Inbox files executor list (refresh, forecasts, AI summary, usage report, merge question after merge). #1364 express.
- Lesson: before posting a merge question check the PR is open.

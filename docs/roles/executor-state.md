# Executor state (handoff, 2026-11-30 06:00)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- OWNER rule (30 Nov, via inspector, owner's exact word 'yes'): limit only work the system starts BY ITSELF: the executor starts no usage reports or investigations nobody asked for, beyond ONE cheap Sonnet usage report a day; the inspector does no extra check rounds when nothing happened. Anything the owner asks for is never limited. No code change; undone on the owner's word. It approves nothing else from reports/executor-69.md or 70.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers. The owner continues in the inspector.
- Orchestrator 30 Nov ~05:52: my sub-agents took 14% of today (limit 10%): no new sub-agents unless TASK 73 needs one. Fresh context after TASK 73 (I was at 137k/150k).

## Running now
- No sub-agent running. Runner being frozen; owner signs out/in (30 Nov ~06:00). Start no new sub-agents.
- TASK 73 (mirror backs off hourly after the 403s: next try ~06:01; background wait b1co82rn8 may be lost; just re-run the card check: GET /api/console/questions?state=open with M.conf() read key, plus watchdog.log console lines) (orchestrator + inspector, same task): #1300 checks after #1324. So far: console.json has all 3 fields (pass); owner_todo.py list works (pass); console answers 200, 'console_msgs recovered' 05:48:59. Left: one mirror push of the open question 1740ec3897cf (merge OK PR #1283) must appear on the console card (GET /api/console/questions?state=open, read key) with no new 403 after 05:48:42. All pass = close #1300 with a 'LIVE:' line; report to BOTH.
- After 73: orchestrator TASK 75 (= the board reinstall first called TASK 74, below). If the sign-out breaks gh/claude, report it.

## Done 30 Nov
- Inspector TASK 74 (usage epic) DONE and reported: epic #1332; steps #1333 (only ready-for-agent), #1331, #1329, #1334, #1335, #1322, #1336, #1337, #1338, #1339, #1340, #1285 (batch #1290, not blocked), #1342. Asked whether #1329 (P1) should run now. Account-label check / support case deliberately not on GitHub.
- TASK 68 (#1300 cause: Cloudflare 1010 on Python User-Agent; #1323 merged), 69, 70 (reports executor-68/69/70.md), 72 (executor-72.md; filed #1328, #1327), ORC-3 (orchestrator refreshed).
- Filed on owner yes: #1331 (observer backup hourly / 3 h task silent). owner_q loop was already #1329 (evidence added). Nothing else from 69/70 may be filed without a new yes.
- NEXT (orchestrator TASK 75 [check], do AFTER TASK 73, in the fresh context): #1328 merged and synced. Reinstall the factory board with `tools/herdr/factory-board/install.sh`, check on screen that it is docked (screenshot, never upload it; the owner does not see the board). Report to orchestrator AND inspector. If it works: 'LIVE:' line on #1233 but leave it open while #1327 is open. Background: reports/executor-72.md.

## Open (not mine unless tasked)
- recover.py refresh can time out if the role saved just before without rewriting its state file.
- Screenshots (terminal text; never upload) left in an old session scratchpad; deleting was denied.
- TASK 64: setting console secrets was DENIED by the permission check; do not retry without the owner's direct permission. TASK 72: listing Claude process command lines was DENIED; not worked around.

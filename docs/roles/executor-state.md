# Executor state (handoff, 2026-11-30 06:11; owner is restarting the PC)

## Rules in force
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes to the orchestrator as issues.
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- OWNER rule (30 Nov, via inspector, owner's exact word 'yes'): limit only work the system starts BY ITSELF: the executor starts no usage reports or investigations nobody asked for, beyond ONE cheap Sonnet usage report a day; the inspector does no extra check rounds when nothing happened. Anything the owner asks for is never limited. No code change; undone on the owner's word. It approves nothing else from reports/executor-69.md or 70.
- Models: Sonnet by default; Haiku for very simple tasks; Opus only when the OWNER names it; never Fable (#1264).
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc; send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers. The owner continues in the inspector.
- Orchestrator 30 Nov ~05:52: my sub-agents took 14% of today (limit 10%): no new sub-agents.
- Freeze of ~06:02 was lifted 06:04 (owner, via orchestrator). Then HANDOFF NOW at 06:10 for a PC restart: start nothing until tasked after the restart.

## Tasks open (orchestrator, 30 Nov 06:04)
- TASK 75 [check] OPEN, not done: reinstall the factory board (tools/herdr/factory-board/install.sh, #1328 merged), check on screen that it is docked; 'LIVE:' line on #1233, leave it open while #1327 is open. Report to orchestrator AND inspector.
  - First try 06:10: install.sh exit 1 "no working Python found (tried python3, python, py -3); nothing was changed". Next try: `BOARD_PYTHON=/c/Users/97254/miniforge3/python.exe sh tools/herdr/factory-board/install.sh`, then `herdr-app check ~/.config/herdr-app/mods/factory-board`, `herdr-app status` / `herdr-app shot` (shot shows terminals: never upload). Note: the layouts folder had main/oren/terminals/win98, no `factory` layout yet. Main checkout was in sync with origin/main at 06:10.
- TASK 77 [cheap, Sonnet] OPEN, nothing measured: work per 1 week percent on new max_20x vs old max_5x week, method of reports/executor-71.md (section 3; weights = API list prices in executor-71-notes.md; de-duplicated local transcript scan; before: 21-27 Nov $5.5/pt). The 06:04 baseline (week 24%) is VOID after the restart: take a NEW baseline after it, wait until >= 4 week points passed (no busy waiting; no watcher exists yet), then send the result to the inspector and the orchestrator. Week % source: tools/runner/.runs/usage.json (week_pct), history usage_hist.jsonl. Caveat: cloud tokens are not in local data (#1285).

## Done 30 Nov
- TASK 76 (inspector coverage check) DELIVERED to inspector: reports/executor-76.md.
- TASK 73 done (06:01, #1300 closed). Inspector TASK 74 usage epic: #1332 with steps #1333 etc. TASK 68, 69, 70, 71, 72, ORC-3 done (reports executor-68..72.md).
- Filed on owner yes: #1331. Nothing else from reports 69/70 may be filed without a new yes.

## Open (not mine unless tasked)
- recover.py refresh can time out if the role saved just before without rewriting its state file.
- Open points from TASK 76 awaiting owner/orchestrator: run #1329 now? (a run-1329 window was open at 06:09) move #1337 up? stale owner question 1740ec3897cf (PR #1283 merged; asked orchestrator to drop it).
- Screenshots (terminal text; never upload) left in an old session scratchpad; deleting was denied.
- TASK 64: setting console secrets was DENIED by the permission check; do not retry without the owner's direct permission. TASK 72: listing Claude process command lines was DENIED; not worked around.
